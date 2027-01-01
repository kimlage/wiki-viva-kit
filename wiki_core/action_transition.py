"""Fail-closed mutation boundary for canonical action lifecycle changes.

The read side remains deliberately permissive through
``wiki_core.action_state.resolve_action_state``: old ``state``/``status`` and
body ``State:`` lines can still be understood.  The write side in this module
is stricter:

* the requested target is an exact canonical ``action_state`` value;
* every state change follows ``ACTION_STATE_TRANSITIONS``;
* legacy sources are canonicalized once, without deleting the legacy field;
* terminal/blocking contract fields are present before the atomic write;
* only lifecycle edges append state receipts, binding the terminal facts;
* diagnostics never echo page contents, reasons, receipts or absolute paths.

The local operator endpoint ``/api/actions/transition`` is the first real
writer backed by this boundary. ``wiki_audit.py`` validates its receipt chain
against the PR base, so a hand edit or agent edit cannot silently bypass the
state machine.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

import yaml

try:  # POSIX operator deployments (macOS/Linux) get cross-process locking.
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - expected on Windows.
    _fcntl = None

try:  # Windows uses the standard CRT byte-range lock on the same lock file.
    import msvcrt as _msvcrt
except ImportError:  # pragma: no cover - expected on POSIX.
    _msvcrt = None

from wiki_core.action_state import (
    ACTION_STATE_TRANSITIONS,
    CANONICAL_ACTION_STATES,
    NON_TERMINAL_ACTION_STATES,
    legacy_action_state_from_body,
    resolve_action_state,
    valid_action_transition,
)
from wiki_core.config import load_config
from wiki_core.detectors import scan_text
from wiki_core.frontmatter import FRONTMATTER_RE, parse_yaml_block
from wiki_core.git_env import git_tree_blobs, local_git_tree, read_git_blobs
from wiki_core.git_safety import GitSafetyError


ACTION_TRANSITION_RECEIPT_VERSION = "wiki_action_transition_receipt.v4"
_PAGE_EDIT_RECEIPT_VERSION = "wiki_action_transition_receipt.v5"
_CALENDAR_RECEIPT_VERSION = "wiki_action_transition_receipt.v6"
_EOL_RECEIPT_VERSION = "wiki_action_transition_receipt.v7"
_STATE_RECEIPT_VERSION = "wiki_action_transition_receipt.v8"
_PAGE_EDIT_FIELDS = ("title", "owner_kind", "owner_ref", "body")
_PAGE_EDIT_HASH_FIELDS = ("title_sha256", "owner_kind_sha256", "owner_ref_sha256", "body_revision")
_V3_ACTION_TRANSITION_RECEIPT_VERSION = "wiki_action_transition_receipt.v3"
_V2_ACTION_TRANSITION_RECEIPT_VERSION = "wiki_action_transition_receipt.v2"
_LEGACY_ACTION_TRANSITION_RECEIPT_VERSION = "wiki_action_transition_receipt.v1"
_CONTENT_RECEIPT_SCHEMAS = frozenset({
    _PAGE_EDIT_RECEIPT_VERSION, _CALENDAR_RECEIPT_VERSION, _EOL_RECEIPT_VERSION,
    _STATE_RECEIPT_VERSION,
})
_RECEIPT_SCHEMAS = _CONTENT_RECEIPT_SCHEMAS | {
    _LEGACY_ACTION_TRANSITION_RECEIPT_VERSION, _V2_ACTION_TRANSITION_RECEIPT_VERSION,
    _V3_ACTION_TRANSITION_RECEIPT_VERSION, ACTION_TRANSITION_RECEIPT_VERSION,
}
_RECEIPT_ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_INSTANT_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)
_SUPPORT_FIELDS_V1 = (
    "next_action",
    "blocker_reason",
    "completion_receipt",
    "cancellation_receipt",
)
_SUPPORT_FIELDS_V2 = (
    "next_action",
    "blocked_by",
    "blocker_reason",
    "completed_at",
    "completion_receipt",
    "cancellation_receipt",
)
_SUPPORT_FIELDS_V3 = (*_SUPPORT_FIELDS_V2, "priority")
_SUPPORT_FIELDS = (*_SUPPORT_FIELDS_V3, "action_dialogue")
_V2_ONLY_SUPPORT_FIELDS = frozenset(set(_SUPPORT_FIELDS_V2) - set(_SUPPORT_FIELDS_V1))
_IMMUTABLE_RECEIPT_FIELDS = frozenset({"completion_receipt", "cancellation_receipt"})
_IMMUTABLE_TERMINAL_FIELDS = frozenset(
    {"completed_at", "completion_receipt", "cancellation_receipt"}
)
_HISTORY_FIELD = "action_state_history"
_MAX_REASON_CHARS = 500
_MAX_SUPPORT_FIELD_CHARS = 2_000
_TRANSITION_LOCK = threading.RLock()
_LOCK_ROOT = Path("data/derived/action-transition-locks")


@dataclass
class ActionTransitionError(ValueError):
    """Safe structured refusal from the action mutation boundary."""

    code: str
    current_state: str = ""
    next_state: str = ""
    allowed_next_states: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def __str__(self) -> str:
        return f"action transition refused ({self.code})"

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": False,
            "error": "action transition refused",
            "error_code": self.code,
        }
        if self.current_state:
            payload["current_state"] = self.current_state
        if self.next_state:
            payload["next_state"] = self.next_state
        if self.allowed_next_states:
            payload["allowed_next_states"] = list(self.allowed_next_states)
        if self.warnings:
            payload["warnings"] = list(self.warnings)
        return payload


@dataclass(frozen=True)
class ActionTransitionReceipt:
    """Public-safe result of one transition attempt."""

    receipt_id: str
    page_id: str
    page_ref: str
    previous_state: str
    next_state: str
    state_source: str
    changed: bool
    idempotent: bool
    canonicalized_legacy: bool
    reason_recorded: bool
    before_sha256: str
    after_sha256: str
    recorded_at: str
    warnings: tuple[str, ...] = ()
    schema_version: str = ACTION_TRANSITION_RECEIPT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ok": True,
            "receipt_id": self.receipt_id,
            "page_id": self.page_id,
            "page_ref": self.page_ref,
            "previous_state": self.previous_state,
            "next_state": self.next_state,
            "state_source": self.state_source,
            "changed": self.changed,
            "idempotent": self.idempotent,
            "canonicalized_legacy": self.canonicalized_legacy,
            "reason_recorded": self.reason_recorded,
            "before_sha256": self.before_sha256,
            "after_sha256": self.after_sha256,
            "recorded_at": self.recorded_at,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class ActionTransitionDiagnostic:
    """One safe audit finding for a changed action document."""

    code: str
    message: str


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _revision_sha256(text: str) -> str:
    """Git-readable revision hash insensitive only to terminal newlines.

    The audit helper reads the base blob through a command wrapper that strips
    terminal newlines.  This secondary hash binds the receipt to that base
    without weakening ``before_sha256``, which remains the exact file hash used
    by optimistic-concurrency callers.
    """

    return _sha256_text(text.rstrip("\r\n"))


def _logical_eol(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _logical_revision_sha256(text: str) -> str:
    """Bind textual content across Git line-ending conversion; never use for CAS."""
    return _revision_sha256(_logical_eol(text))


def _receipt_id(entry: Mapping[str, Any]) -> str:
    canonical = {
        str(key): value for key, value in entry.items() if str(key) != "receipt_id"
    }
    encoded = json.dumps(
        canonical,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return f"sha256:{_sha256_text(encoded)}"


def _parse_document(text: str) -> tuple[dict[str, Any], str]:
    match = FRONTMATTER_RE.match(text)
    if match is None:
        raise ActionTransitionError("missing_frontmatter")
    try:
        loaded = parse_yaml_block(match.group(1))
    except (yaml.YAMLError, RecursionError, ValueError, OverflowError) as exc:
        raise ActionTransitionError("invalid_frontmatter") from exc
    if not isinstance(loaded, dict):
        raise ActionTransitionError("invalid_frontmatter")
    return dict(loaded), text[match.end() :]


class _AuditCompatibleSafeDumper(yaml.SafeDumper):
    """Emit canonical YAML that both frontmatter parsers can consume.

    PyYAML's default indentless sequences are valid YAML, but the wiki's
    load-bearing flat parser intentionally accepts only indented list items.
    Likewise, automatic scalar wrapping creates continuation lines that the
    flat parser cannot assign to a key. The action writer must remain inside
    the intersection of both contracts because every written page is audited
    immediately afterward.
    """

    def increase_indent(self, flow: bool = False, indentless: bool = False):
        return super().increase_indent(flow, indentless=False)


def _dump_header(frontmatter: Mapping[str, Any], written: yaml.Node | None = None) -> str:
    dumper = _AuditCompatibleSafeDumper(io.StringIO(), sort_keys=False, default_flow_style=False)
    node = dumper.represent_data(dict(frontmatter))
    _keep_spelling(node, written, set())
    return yaml.serialize(
        node,
        Dumper=_AuditCompatibleSafeDumper,
        allow_unicode=True,
        indent=2,
        width=1_000_000,
    )


_RESPELLED_TAGS = frozenset(f"tag:yaml.org,2002:{name}" for name in ("int", "float", "bool", "timestamp"))


def _scalar_value(node: yaml.Node) -> tuple[str, str]:
    """What a scalar means, however it is spelled."""
    return node.tag, repr(yaml.safe_load(node.value)) if node.tag in _RESPELLED_TAGS else str(node.value)


def _keep_spelling(node: yaml.Node, written: yaml.Node | None, seen: set[tuple[int, int]]) -> None:
    """Give a number, a date, a yes or a no that did not change the text it had.

    YAML reads the phone number ``02071234567`` as an octal number and ``12:30``
    as 750, so writing back what was read would replace them.
    """
    if (id(node), id(written)) in seen:
        return  # YAML aliases can share nodes or form a cycle.
    seen.add((id(node), id(written)))
    if isinstance(node, yaml.ScalarNode) and isinstance(written, yaml.ScalarNode):
        if node.tag in _RESPELLED_TAGS and node.value != written.value and _scalar_value(node) == _scalar_value(written):
            node.value = written.value
    elif isinstance(node, yaml.SequenceNode) and isinstance(written, yaml.SequenceNode):
        for item, old in zip(node.value, written.value):
            _keep_spelling(item, old, seen)
    elif isinstance(node, yaml.MappingNode) and isinstance(written, yaml.MappingNode):
        fields = {_scalar_value(key): (key, value) for key, value in written.value}
        for key, value in node.value:
            old_key, old_value = fields.get(_scalar_value(key), (None, None))
            _keep_spelling(key, old_key, seen)
            _keep_spelling(value, old_value, seen)


def _render_document(frontmatter: Mapping[str, Any], body: str, written: str = "") -> str:
    """``written`` is the page that the new text replaces."""
    header = FRONTMATTER_RE.match(written)
    node = None
    if header:
        try:
            node = yaml.compose(header[1], Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        except yaml.YAMLError:  # The reference reader accepts more.
            node = yaml.compose(header[1], Loader=yaml.SafeLoader)
    return f"---\n{_dump_header(frontmatter, node)}---\n{body}"


def _contained_action_path(root: Path, page: Path | str) -> tuple[Path, str]:
    root_resolved = Path(root).resolve()
    supplied = Path(page)
    candidate = supplied if supplied.is_absolute() else root_resolved / supplied
    lexical = Path(os.path.abspath(candidate))
    try:
        relative = lexical.relative_to(root_resolved)
    except ValueError as exc:
        raise ActionTransitionError("path_outside_repo") from exc
    if not relative.parts or lexical.suffix.lower() != ".md":
        raise ActionTransitionError("invalid_action_path")

    current = root_resolved
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise ActionTransitionError("symlink_action_path")
    try:
        resolved = lexical.resolve(strict=True)
    except OSError as exc:
        raise ActionTransitionError("action_not_found") from exc
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ActionTransitionError("path_outside_repo") from exc
    if not resolved.is_file():
        raise ActionTransitionError("action_not_found")
    return resolved, relative.as_posix()


def _contained_lock_directory(root: Path) -> Path:
    """Create the ignored lock directory without following a symlink escape."""

    root_resolved = Path(root).resolve()
    current = root_resolved
    for part in _LOCK_ROOT.parts:
        current /= part
        if current.is_symlink():
            raise ActionTransitionError("action_lock_symlink")
    try:
        current.mkdir(parents=True, exist_ok=True, mode=0o700)
        resolved = current.resolve(strict=True)
        resolved.relative_to(root_resolved)
    except (OSError, ValueError) as exc:
        raise ActionTransitionError("action_lock_failed") from exc
    # Recheck every component after mkdir; this also catches a pre-existing
    # in-repo symlink whose resolved target happens to remain inside the repo.
    walk = root_resolved
    for part in _LOCK_ROOT.parts:
        walk /= part
        if walk.is_symlink():
            raise ActionTransitionError("action_lock_symlink")
    return resolved


@contextmanager
def _action_file_lock(root: Path, page_ref: str) -> Iterator[None]:
    """Serialize one action across operator processes with a path-hiding lock."""

    if _fcntl is None and _msvcrt is None:
        raise ActionTransitionError("action_lock_backend_unavailable")
    directory = _contained_lock_directory(root)
    lock_name = f"{_sha256_text(page_ref)}.lock"
    lock_path = directory / lock_name
    if lock_path.is_symlink():
        raise ActionTransitionError("action_lock_symlink")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise ActionTransitionError("action_lock_failed") from exc
    try:
        lock_state = os.fstat(descriptor)
        if not stat.S_ISREG(lock_state.st_mode):
            raise ActionTransitionError("action_lock_failed")
        if lock_state.st_nlink != 1:
            raise ActionTransitionError("action_lock_hardlink")
        if _fcntl is not None:
            try:
                _fcntl.flock(descriptor, _fcntl.LOCK_EX)
            except OSError as exc:
                raise ActionTransitionError("action_lock_failed") from exc
        elif _msvcrt is not None:  # pragma: no cover - exercised on Windows CI.
            try:
                if os.fstat(descriptor).st_size == 0:
                    os.write(descriptor, b"\0")
                    os.fsync(descriptor)
                os.lseek(descriptor, 0, os.SEEK_SET)
                _msvcrt.locking(descriptor, _msvcrt.LK_LOCK, 1)
            except OSError as exc:
                raise ActionTransitionError("action_lock_failed") from exc
        yield
    finally:
        if _fcntl is not None:
            try:
                _fcntl.flock(descriptor, _fcntl.LOCK_UN)
            except OSError:
                pass
        elif _msvcrt is not None:  # pragma: no cover - exercised on Windows CI.
            try:
                os.lseek(descriptor, 0, os.SEEK_SET)
                _msvcrt.locking(descriptor, _msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        os.close(descriptor)


def _safe_text(value: Any, *, field: str, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        raise ActionTransitionError(f"{field}_too_long")
    return text



def validate_page_edit(value: Any) -> dict[str, str]:
    """A small operator edit, never arbitrary frontmatter or authority."""
    if not isinstance(value, dict) or not value or set(value) - set(_PAGE_EDIT_FIELDS):
        raise ActionTransitionError("invalid_page_edit")
    result: dict[str, str] = {}
    for field, text in value.items():
        if not isinstance(text, str) or "\x00" in text:
            raise ActionTransitionError("invalid_page_edit")
        limit = 128_000 if field == "body" else 500
        if len(text) > limit:
            raise ActionTransitionError(f"{field}_too_long")
        if field != "body" and any(ord(c) < 32 for c in text):
            raise ActionTransitionError("invalid_page_edit")
        result[field] = text if field == "body" else text.strip()
    if "title" in result and not result["title"]:
        raise ActionTransitionError("missing_title")
    if ("owner_kind" in result) != ("owner_ref" in result):
        raise ActionTransitionError("owner_pair_required")
    if "owner_kind" in result:
        kind, ref = result["owner_kind"], result["owner_ref"]
        if kind not in {"human", "agent", "system", "other", "unassigned"}:
            raise ActionTransitionError("invalid_owner_kind")
        if (kind == "unassigned" and ref) or (kind != "unassigned" and not ref):
            raise ActionTransitionError("invalid_owner_ref")
    _assert_no_secrets(json.dumps(result, ensure_ascii=False))
    return result


def _page_edit_projection(fm: Mapping[str, Any], body: str, *, logical_eol: bool = False) -> dict[str, str]:
    revision = _logical_revision_sha256 if logical_eol else _revision_sha256
    return {**{key + "_sha256": _sha256_text(str(fm.get(key) or "")) for key in _PAGE_EDIT_FIELDS if key != "body"},
            "body_revision": revision(body)}

def _assert_no_secrets(text: str) -> None:
    if any(finding.category == "secret" for finding in scan_text(text)):
        raise ActionTransitionError("secret_blocked")


def _history(frontmatter: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = frontmatter.get(_HISTORY_FIELD)
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise ActionTransitionError("invalid_action_state_history")
    return [dict(item) for item in raw]


def _last_receipt_id(history: list[dict[str, Any]]) -> str:
    for entry in reversed(history):
        receipt_id = str(entry.get("receipt_id") or "")
        if _RECEIPT_ID_RE.fullmatch(receipt_id):
            return receipt_id
    return ""


def _governed_support_value(frontmatter: Mapping[str, Any], field: str) -> Any:
    value = frontmatter.get(field)
    if field == "action_dialogue":
        return [] if value is None else value
    if field == "blocked_by":
        if value in (None, ""):
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
    return str(value or "").strip()


def _support_fields_for_version(schema_version: str) -> tuple[str, ...]:
    if schema_version == _LEGACY_ACTION_TRANSITION_RECEIPT_VERSION:
        return _SUPPORT_FIELDS_V1
    if schema_version == _V2_ACTION_TRANSITION_RECEIPT_VERSION:
        return _SUPPORT_FIELDS_V2
    if schema_version == _V3_ACTION_TRANSITION_RECEIPT_VERSION:
        return _SUPPORT_FIELDS_V3
    return _SUPPORT_FIELDS


def _state_revision(fm: Mapping[str, Any], state: str) -> str:
    """Stable across ordinary edits before the first transition in a PR.

    The chain separately verifies every prior receipt. The file lock and
    before_sha256 still cover the exact bytes read by the writer.
    """
    return _sha256_text(json.dumps([fm.get("page_id"), state, _last_receipt_id(_history(fm))]))


def _governed_support(
    frontmatter: Mapping[str, Any],
    *,
    schema_version: str = ACTION_TRANSITION_RECEIPT_VERSION,
) -> dict[str, Any]:
    return {
        field: _governed_support_value(frontmatter, field)
        for field in _support_fields_for_version(schema_version)
        if schema_version != _STATE_RECEIPT_VERSION or field in _IMMUTABLE_TERMINAL_FIELDS or field == "action_dialogue"
    }


def _governed_support_sha256(
    frontmatter: Mapping[str, Any],
    *,
    schema_version: str = ACTION_TRANSITION_RECEIPT_VERSION,
) -> str:
    return _sha256_text(
        json.dumps(
            _governed_support(frontmatter, schema_version=schema_version),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    )


def _lifecycle_contract_error(frontmatter: Mapping[str, Any], state: str) -> str:
    """Return one safe code when lifecycle fields contradict canonical state."""

    next_action = str(frontmatter.get("next_action") or "").strip()
    blocker_reason = str(frontmatter.get("blocker_reason") or "").strip()
    raw_blocked_by = frontmatter.get("blocked_by")
    if raw_blocked_by not in (None, []) and not isinstance(raw_blocked_by, list):
        return "invalid_blocked_by"
    blocked_by = [
        str(item).strip()
        for item in (raw_blocked_by if isinstance(raw_blocked_by, list) else [])
        if str(item).strip()
    ]
    completed_at = str(frontmatter.get("completed_at") or "").strip()
    completion_receipt = str(frontmatter.get("completion_receipt") or "").strip()
    cancellation_receipt = str(frontmatter.get("cancellation_receipt") or "").strip()

    if (
        state in NON_TERMINAL_ACTION_STATES
        and not next_action
    ):
        return "missing_next_action"
    if state in {"done", "cancelled"} and next_action:
        return "next_action_not_allowed"
    if state == "blocked" and not blocker_reason:
        return "missing_blocker_reason"
    if state != "blocked" and blocker_reason:
        return "blocker_reason_not_allowed"
    if state != "blocked" and blocked_by:
        return "blocked_by_not_allowed"
    if state == "done" and not completion_receipt:
        return "missing_completion_receipt"
    if state != "done" and completion_receipt:
        return "completion_receipt_not_allowed"
    if state == "cancelled" and not cancellation_receipt:
        return "missing_cancellation_receipt"
    if state != "cancelled" and cancellation_receipt:
        return "cancellation_receipt_not_allowed"
    if state in {"done", "cancelled"} and not completed_at:
        return "missing_completed_at"
    if state in NON_TERMINAL_ACTION_STATES and completed_at:
        return "completed_at_not_allowed"
    return ""


def _safe_blocked_by(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        raise ActionTransitionError("blocked_by_must_be_list")
    if len(value) > 128:
        raise ActionTransitionError("blocked_by_too_many")
    output: list[str] = []
    for raw in value:
        if not isinstance(raw, str) or not raw.strip():
            raise ActionTransitionError("blocked_by_invalid_ref")
        ref = _safe_text(raw, field="blocked_by_ref", limit=_MAX_SUPPORT_FIELD_CHARS)
        if ref not in output:
            output.append(ref)
    return output


def _transition_instant(recorded_at: str | None) -> tuple[str, datetime]:
    value = recorded_at or datetime.now(timezone.utc).isoformat(
        timespec="microseconds"
    ).replace("+00:00", "Z")
    if not _INSTANT_RE.fullmatch(value):
        raise ActionTransitionError("invalid_recorded_at")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ActionTransitionError("invalid_recorded_at") from exc
    if parsed.tzinfo is None:
        raise ActionTransitionError("invalid_recorded_at")
    return value, parsed


def _parsed_transition_instant(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not _INSTANT_RE.fullmatch(raw):
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _local_calendar_offset_minutes(instant: datetime) -> int:
    """Capture the operator calendar without changing the recorded instant.

    Freshness defaults to the operator's local calendar. Persist its offset so
    receipt replay never depends on the auditor's host timezone.
    """
    offset = instant.astimezone().utcoffset()
    seconds = offset.total_seconds() if offset is not None else 0
    if seconds % 60 or abs(seconds) > 14 * 3600:
        raise ActionTransitionError("unsupported_calendar_offset")
    return int(seconds // 60)


def _calendar_date(instant: datetime, offset: int) -> date:
    return instant.astimezone(timezone(timedelta(minutes=offset))).date()


def _receipt_calendar_date(entry: Mapping[str, Any]) -> date | None:
    instant = _parsed_transition_instant(entry.get("at"))
    if instant is None:
        return None
    offset = entry.get("calendar_utc_offset_minutes")
    if (entry.get("schema_version") in {_CALENDAR_RECEIPT_VERSION, _STATE_RECEIPT_VERSION}
            or (entry.get("schema_version") == _EOL_RECEIPT_VERSION
                and entry.get("kind") not in {"comment", "body_consolidation"})):
        if type(offset) is not int or not -840 <= offset <= 840:
            return None
    else:
        offset = 0  # Historical v1-v5 dates keep their UTC interpretation.
    return _calendar_date(instant, offset)


def _prior_calendar_date(frontmatter: Mapping[str, Any], history: list[dict], offset: int,
                         current_day: date, *, preserve_date: bool = False) -> date | None:
    """Keep date monotonicity, except a proved legacy UTC-future correction.

    Editorial writes preserve the date. Once its factual receipt proves it,
    strict instant monotonicity is sufficient, even after a timezone change.
    """
    previous = _frontmatter_date(frontmatter.get("updated_at"))
    factual = [e for e in history if e.get("kind") not in {"comment", "body_consolidation"}]
    bound = (factual and previous is not None
             and _receipt_calendar_date(factual[-1]) == previous
             and factual[-1].get("receipt_id") == _receipt_id(factual[-1]))
    if bound and preserve_date:
        return None
    if (bound and previous > current_day and factual[-1].get("schema_version") in {
            _LEGACY_ACTION_TRANSITION_RECEIPT_VERSION, _V2_ACTION_TRANSITION_RECEIPT_VERSION,
            _V3_ACTION_TRANSITION_RECEIPT_VERSION, ACTION_TRANSITION_RECEIPT_VERSION,
            _PAGE_EDIT_RECEIPT_VERSION,
    }):
        instant = _parsed_transition_instant(factual[-1].get("at"))
        if instant is not None:
            return _calendar_date(instant, offset)
    return previous


def _history_last_instant(history: list[dict[str, Any]]) -> datetime | None:
    previous: datetime | None = None
    for entry in history:
        schema_version = str(entry.get("schema_version") or "")
        if schema_version not in _RECEIPT_SCHEMAS:
            raise ActionTransitionError("invalid_action_state_history")
        current = _parsed_transition_instant(entry.get("at"))
        if current is None:
            raise ActionTransitionError("invalid_action_state_history")
        if previous is not None and (
            current < previous
            or (
                schema_version != _LEGACY_ACTION_TRANSITION_RECEIPT_VERSION
                and current == previous
            )
        ):
            raise ActionTransitionError("non_monotonic_action_history")
        previous = current
    return previous


def _frontmatter_date(value: Any) -> date | None:
    raw = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _atomic_write(path: Path, text: str) -> bool:
    """Replace one file atomically; return whether its directory was fsynced."""

    mode = stat.S_IMODE(path.stat().st_mode)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
        temporary_path = None
    except OSError as exc:
        raise ActionTransitionError("action_write_failed") from exc
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass

    if os.name == "nt":
        # Python/Windows has no portable directory-fsync primitive. The file
        # itself was flushed and os.replace is atomic, but the receipt reports
        # the narrower crash-durability guarantee.
        return False
    directory_fd: int | None = None
    try:
        directory_fd = os.open(
            path.parent,
            os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
        )
        # The temp file was fsynced before replace; syncing the containing
        # directory makes the atomic rename durable across a crash.
        os.fsync(directory_fd)
    except OSError:
        # The atomic replace has already committed. Report the narrower
        # durability guarantee on the successful receipt; never return a
        # refusal that falsely implies rollback and invites a stale reattempt.
        return False
    finally:
        if directory_fd is not None:
            os.close(directory_fd)
    return True


def _check_pending_legacy_edit(root: Path, page_id: str, history: list[dict]) -> None:
    """Only the old writer can extend a pending v6/v7 history."""
    from wiki_core.action_queue import base_actions

    legacy = [e for e in history if e.get("schema_version") in {_CALENDAR_RECEIPT_VERSION, _EOL_RECEIPT_VERSION}]
    if not legacy or not any((folder / ".git").exists() for folder in (root, *root.parents)):
        return
    try:
        refs = set(local_git_tree(root, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes").decode().split())
        named = load_config(root).approval.get("default_branch")
        approved = next((ref for name in ([str(named)] if named else ["main", "master"])
                         for ref in (f"refs/remotes/origin/{name}", f"refs/heads/{name}") if ref in refs), None)
        if approved is None:
            current = local_git_tree(root, "symbolic-ref", "--quiet", "HEAD").decode().strip()
            if not refs:  # Nothing was committed yet.
                return
            if named or refs != {current}:
                raise ActionTransitionError("action_base_unavailable")
            approved = "HEAD"  # A wiki made here, with one branch and no other name declared.
        base = local_git_tree(root, "merge-base", "HEAD", approved).decode().strip()
    except (OSError, GitSafetyError) as exc:
        raise ActionTransitionError("action_base_unavailable") from exc
    actions, errors = base_actions(root, base)
    if actions is None:
        raise ActionTransitionError("action_base_unavailable")
    prior = _history(actions[page_id][1]) if page_id in actions else []
    if errors or any(entry not in prior for entry in legacy):
        raise ActionTransitionError("pending_legacy_receipt")


def _transition_action_page_locked(
    root: Path,
    page: Path | str,
    next_state: str,
    *,
    reason: str | None = None,
    next_action: str | None = None,
    blocked_by: list[str] | tuple[str, ...] | None = None,
    blocker_reason: str | None = None,
    completion_receipt: str | None = None,
    cancellation_receipt: str | None = None,
    priority: str | None = None,
    dialogue_event: dict[str, Any] | None = None,
    dialogue_actor: str = "operator",
    page_edit: dict[str, Any] | None = None,
    board_proof: bool = False,
    require_transition_reason: bool = False,
    expected_sha256: str | None = None,
    recorded_at: str | None = None,
) -> ActionTransitionReceipt:
    """Apply one canonical action transition and return a safe receipt.

    ``expected_sha256`` is required by the operator adapter and optional for a
    trusted in-process caller. The caller supplies only state-contract fields;
    this is not a generic frontmatter patch API.
    """

    target = str(next_state or "").strip()
    if target not in CANONICAL_ACTION_STATES:
        raise ActionTransitionError("invalid_target_state", next_state=target)
    path, page_ref = _contained_action_path(root, page)
    try:
        before_bytes = path.read_bytes()
        before_text = before_bytes.decode("utf-8")
    except OSError as exc:
        raise ActionTransitionError("action_read_failed") from exc
    before_sha256 = hashlib.sha256(before_bytes).hexdigest()
    logical_eol = "\r" in before_text
    expected = str(expected_sha256 or "").strip()
    if expected:
        if not _SHA256_RE.fullmatch(expected):
            raise ActionTransitionError("invalid_expected_sha256")
        if expected != before_sha256:
            raise ActionTransitionError("stale_action_revision")

    frontmatter, body = _parse_document(before_text)
    if str(frontmatter.get("page_type") or "").strip() != "action":
        raise ActionTransitionError("page_type_not_action")
    page_id = str(frontmatter.get("page_id") or "").strip()
    if not page_id:
        raise ActionTransitionError("missing_page_id")

    resolution = resolve_action_state(
        frontmatter,
        legacy_state=legacy_action_state_from_body(body),
    )
    if not resolution.valid:
        raise ActionTransitionError(
            "invalid_current_state",
            next_state=target,
            warnings=resolution.warnings,
        )
    current = resolution.state
    allowed = tuple(sorted(ACTION_STATE_TRANSITIONS.get(current, frozenset())))
    if not valid_action_transition(current, target):
        raise ActionTransitionError(
            "invalid_transition",
            current_state=current,
            next_state=target,
            allowed_next_states=allowed,
            warnings=resolution.warnings,
        )

    reason_text = _safe_text(reason, field="reason", limit=_MAX_REASON_CHARS)
    if require_transition_reason and not reason_text and (current != target or target in {"done", "cancelled"}):
        raise ActionTransitionError("missing_transition_reason")
    supplied: dict[str, Any] = {}
    for field, value in (
        ("next_action", next_action),
        ("blocker_reason", blocker_reason),
        ("completion_receipt", completion_receipt),
        ("cancellation_receipt", cancellation_receipt),
    ):
        if value is not None:
            supplied[field] = _safe_text(
                value,
                field=field,
                limit=_MAX_SUPPORT_FIELD_CHARS,
            )
    if priority is not None:
        if not isinstance(priority, str) or priority not in {"low", "normal", "high", "urgent"}:
            raise ActionTransitionError("invalid_priority")
        supplied["priority"] = priority
    if blocked_by is not None:
        supplied["blocked_by"] = _safe_blocked_by(blocked_by)
    for field, required_state in (
        ("blocked_by", "blocked"),
        ("blocker_reason", "blocked"),
        ("completion_receipt", "done"),
        ("cancellation_receipt", "cancelled"),
    ):
        if field in supplied and target != required_state:
            raise ActionTransitionError(
                f"{field}_not_allowed",
                current_state=current,
                next_state=target,
            )
    _assert_no_secrets(
        yaml.safe_dump(
            {"reason": reason_text, **supplied},
            sort_keys=True,
            allow_unicode=True,
        )
    )
    at, parsed_at = _transition_instant(recorded_at)

    if dialogue_event is not None:
        from wiki_core.action_dialogue import append_event
        supplied["action_dialogue"] = append_event(frontmatter.get("action_dialogue"), dialogue_event,
            actor=dialogue_actor, at=at, before_sha256=before_sha256,
            terminal=current in {"done", "cancelled"} or target in {"done", "cancelled"})
        if dialogue_event.get("kind") == "direction" and supplied.get("next_action") != dialogue_event["text"].strip():
            raise ActionTransitionError("direction_next_action_mismatch")

    updated = dict(frontmatter)
    edited_body = body
    edit_binding = None
    if page_edit is not None:
        edit = validate_page_edit(page_edit)
        if current in {"done", "cancelled"}:
            raise ActionTransitionError("terminal_page_read_only")
        edited_body = edit.pop("body", body)
        logical_eol = logical_eol or "\r" in edited_body
        updated.update(edit)
        if edit.get("owner_kind") == "unassigned":
            updated.pop("owner_ref", None)
        before_projection = _page_edit_projection(frontmatter, body, logical_eol=logical_eol)
        after_projection = _page_edit_projection(updated, edited_body, logical_eol=logical_eol)
        edited_fields = [key for key in before_projection if before_projection[key] != after_projection[key]]
        # Git-base audit projections deliberately ignore terminal newlines;
        # submitted text and the write/no-op decision must preserve exact bytes.
        body_bytes = {"before_sha256": _sha256_text(body), "after_sha256": _sha256_text(edited_body)}
        body_changed = body_bytes["before_sha256"] != body_bytes["after_sha256"]
        if body_changed:
            edited_fields.append("body_bytes")
        if edited_fields:
            edit_binding = {"fields": sorted(edited_fields), "before": before_projection, "after": after_projection}
            if body_changed:
                edit_binding["body_bytes"] = body_bytes
    for field, value in supplied.items():
        existing = _governed_support_value(updated, field)
        if field in _IMMUTABLE_RECEIPT_FIELDS and existing and existing != value:
            raise ActionTransitionError(
                "immutable_receipt_conflict",
                current_state=current,
                next_state=target,
            )
        updated[field] = value
    updated["action_state"] = target
    if target in {"done", "cancelled"}:
        # Terminal states are historical facts, not still-actionable work.
        # Bind the terminal instant to the same clock used by the receipt and
        # remove every field owned by a different lifecycle state.
        if current != target or not str(updated.get("completed_at") or "").strip():
            updated["completed_at"] = at
        updated.pop("next_action", None)
        updated.pop("blocker_reason", None)
        updated.pop("blocked_by", None)
        opposite_receipt = (
            "cancellation_receipt" if target == "done" else "completion_receipt"
        )
        updated.pop(opposite_receipt, None)
    else:
        updated.pop("completed_at", None)
        updated.pop("completion_receipt", None)
        updated.pop("cancellation_receipt", None)
        if target != "blocked":
            # A prior blocker describes the old state and must not leak into
            # the newly actionable contract. Both blocker fields are governed
            # so the transition receipt proves their removal.
            updated.pop("blocker_reason", None)
            updated.pop("blocked_by", None)

    # A same-state comment must not silently normalize otherwise valid empty
    # lifecycle fields: their removal is a factual delta, not communication.
    # Restore the original representation only if it yields a valid contract
    # and every non-dialogue field is unchanged. Actual transitions, edits and
    # cleanup of contradictory nonempty fields retain the normal behavior.
    if (current == target and resolution.source == "action_state"
            and edit_binding is None and dialogue_event is not None
            and dialogue_event.get("kind") == "comment"):
        candidate = dict(updated)
        for field in ("next_action", "blocker_reason", "blocked_by", "completed_at",
                      "completion_receipt", "cancellation_receipt"):
            if field in frontmatter and field not in candidate:
                candidate[field] = frontmatter[field]
        if (not _lifecycle_contract_error(candidate, target)
                and {k: v for k, v in candidate.items() if k != "action_dialogue"}
                == {k: v for k, v in frontmatter.items() if k != "action_dialogue"}):
            updated = candidate

    contract_error = _lifecycle_contract_error(updated, target)
    if contract_error:
        raise ActionTransitionError(
            contract_error,
            current_state=current,
            next_state=target,
        )

    history = _history(frontmatter)
    last_history_instant = _history_last_instant(history)
    canonicalized_legacy = resolution.source != "action_state"
    state_changed = current != target or canonicalized_legacy
    support_fields = sorted(
        field
        for field in _SUPPORT_FIELDS
        if _governed_support_value(frontmatter, field)
        != _governed_support_value(updated, field)
    )
    support_changed = bool(support_fields)
    changed = state_changed or support_changed or edit_binding is not None
    # Communication is not incorporation of a fact. Keep its real timestamp
    # in the event/receipt without refreshing the action's factual content.
    # Compare every other field: lifecycle cleanup or a simultaneous edit must
    # take the ordinary documentary path.
    comment_only = (
        not state_changed and edit_binding is None
        and dialogue_event is not None and dialogue_event.get("kind") == "comment"
        and support_fields == ["action_dialogue"]
        and {k: v for k, v in updated.items() if k != "action_dialogue"}
        == {k: v for k, v in frontmatter.items() if k != "action_dialogue"}
    )

    if changed:
        if last_history_instant is not None and parsed_at <= last_history_instant:
            raise ActionTransitionError(
                "non_monotonic_recorded_at",
                current_state=current,
                next_state=target,
            )
        calendar_offset = _local_calendar_offset_minutes(parsed_at)
        prior_updated_at = _prior_calendar_date(frontmatter, history, calendar_offset,
            _calendar_date(parsed_at, calendar_offset), preserve_date=comment_only)
        transition_date = _calendar_date(parsed_at, calendar_offset)
        if prior_updated_at is not None and transition_date < prior_updated_at:
            raise ActionTransitionError(
                "recorded_at_before_updated_at",
                current_state=current,
                next_state=target,
            )

    if not changed:
        if reason_text:
            raise ActionTransitionError(
                "reason_without_change",
                current_state=current,
                next_state=target,
            )
        _assert_no_secrets(before_text)
        prior_id = _last_receipt_id(history)
        if not prior_id:
            prior_id = _receipt_id(
                {
                    "schema_version": ACTION_TRANSITION_RECEIPT_VERSION,
                    "kind": "idempotent_noop",
                    "page_id": page_id,
                    "from": current,
                    "to": target,
                    "before_sha256": before_sha256,
                }
            )
        recorded = ""
        if history:
            recorded = str(history[-1].get("at") or "")
        return ActionTransitionReceipt(
            receipt_id=prior_id,
            page_id=page_id,
            page_ref=page_ref,
            previous_state=current,
            next_state=target,
            state_source=resolution.source,
            changed=False,
            idempotent=True,
            canonicalized_legacy=False,
            reason_recorded=False,
            before_sha256=before_sha256,
            after_sha256=before_sha256,
            recorded_at=recorded,
            warnings=resolution.warnings,
        )

    # Board proposals, dialogue and reviewed contributions have independent
    # proof consumers. Keep their original formats until those readers migrate.
    board_proof = board_proof or dialogue_event is not None
    if not board_proof:
        _check_pending_legacy_edit(root, page_id, history)
    state_receipt = current != target and not board_proof
    terminal_fact = bool(_IMMUTABLE_TERMINAL_FIELDS.intersection(support_fields))
    entry: dict[str, Any] = {}
    if state_receipt or board_proof or terminal_fact:
        if comment_only:
            kind = "comment"
        elif current != target:
            kind = "transition"
        elif canonicalized_legacy:
            kind = "legacy_canonicalization"
        else:
            kind = "contract_update"
        support_payload = {
            field: _governed_support_value(updated, field) for field in support_fields
        }
        payload_sha256 = _sha256_text(
            json.dumps(
                {"reason": reason_text, "support": support_payload},
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )
        )
        entry = {
            "schema_version": (_STATE_RECEIPT_VERSION if state_receipt else
                               _EOL_RECEIPT_VERSION if logical_eol else
                               ACTION_TRANSITION_RECEIPT_VERSION if comment_only else _CALENDAR_RECEIPT_VERSION),
            "kind": kind,
            "page_id": page_id,
            "from": current,
            "to": target,
            "at": at,
            "state_source": resolution.source,
            "before_sha256": before_sha256,
            "before_revision": (_state_revision(frontmatter, current) if state_receipt else
                                _logical_revision_sha256(before_text) if logical_eol else _revision_sha256(before_text)),
            "payload_sha256": payload_sha256,
            "support_fields": support_fields,
            "governed_support_sha256": _governed_support_sha256(
                updated, schema_version=_STATE_RECEIPT_VERSION if state_receipt else ACTION_TRANSITION_RECEIPT_VERSION
            ),
            "prior_receipt_id": _last_receipt_id(history),
            "reason_recorded": bool(reason_text),
        }
        if edit_binding and not state_receipt:
            entry["page_edit"] = edit_binding
        if not comment_only:
            entry["calendar_utc_offset_minutes"] = calendar_offset
        if reason_text:
            entry["reason"] = reason_text
        entry["receipt_id"] = _receipt_id(entry)
        history.append(entry)
        updated[_HISTORY_FIELD] = history
    if not comment_only:
        updated["updated_at"] = _calendar_date(parsed_at, calendar_offset).isoformat()
    after_text = _render_document(updated, edited_body, before_text)
    _assert_no_secrets(after_text)
    directory_synced = _atomic_write(path, after_text)
    after_sha256 = _sha256_text(after_text)

    warnings = list(resolution.warnings)
    if canonicalized_legacy:
        warnings.append("legacy_action_state_canonicalized")
    if not directory_synced:
        warnings.append("directory_fsync_unavailable")
    return ActionTransitionReceipt(
        receipt_id=str(entry.get("receipt_id", "")),
        page_id=page_id,
        page_ref=page_ref,
        previous_state=current,
        next_state=target,
        state_source=resolution.source,
        changed=True,
        idempotent=False,
        canonicalized_legacy=canonicalized_legacy,
        reason_recorded=bool(entry and reason_text),
        before_sha256=before_sha256,
        after_sha256=after_sha256,
        recorded_at=at,
        warnings=tuple(warnings),
        schema_version=str(entry.get("schema_version", "")),
    )


def transition_action_page(
    root: Path,
    page: Path | str,
    next_state: str,
    *,
    reason: str | None = None,
    next_action: str | None = None,
    blocked_by: list[str] | tuple[str, ...] | None = None,
    blocker_reason: str | None = None,
    completion_receipt: str | None = None,
    cancellation_receipt: str | None = None,
    priority: str | None = None,
    dialogue_event: dict[str, Any] | None = None,
    dialogue_actor: str = "operator",
    page_edit: dict[str, Any] | None = None,
    board_proof: bool = False,
    require_transition_reason: bool = False,
    expected_sha256: str | None = None,
    recorded_at: str | None = None,
) -> ActionTransitionReceipt:
    """Serialize the full read/check/write transaction by action and process."""

    if os.name == "nt":
        raise ActionTransitionError("action_writes_unsupported_on_windows")
    resolved_page, page_ref = _contained_action_path(root, page)
    with _TRANSITION_LOCK:
        with _action_file_lock(root, page_ref):
            return _transition_action_page_locked(
                root,
                resolved_page,
                next_state,
                reason=reason,
                next_action=next_action,
                blocked_by=blocked_by,
                blocker_reason=blocker_reason,
                completion_receipt=completion_receipt,
                cancellation_receipt=cancellation_receipt,
                priority=priority,
                dialogue_event=dialogue_event,
                dialogue_actor=dialogue_actor,
                page_edit=page_edit,
                board_proof=board_proof,
                require_transition_reason=require_transition_reason,
                expected_sha256=expected_sha256,
                recorded_at=recorded_at,
            )





def contribution_log_text(before: str, action_ref: str, log_ref: str,
                          material: str, recorded_at: str, *, legacy: bool = False) -> str:
    """Deterministic annotation in the consumer's existing memory log."""
    from wiki_core.markdown_link_roles import declare_link_role

    link = Path(os.path.relpath(action_ref, Path(log_ref).parent)).as_posix()
    destination = "[the action](" + link + ")"
    # The destination names the object of this exact receipt, not its current
    # factual contents. A material-bound heading remains unique across several
    # contributions on the same day. Legacy bytes remain readable for recovery.
    if not legacy:
        destination = declare_link_role(destination, "change_target")
    heading = "] Reviewed action body" + ("" if legacy else " " + material)
    return before + ("\n\n## [" + recorded_at[:10] + heading + "\n\n"
        + "- Prepared a reviewed body contribution to " + destination + ". "
        + "Material: `" + material + "`. Execution and served adoption are not implied.\n")


def append_contribution_log(root: Path, log_ref: str, action_ref: str,
                            material: str, recorded_at: str, *, legacy: bool = False) -> None:
    path, ref = _contained_action_path(root, log_ref)
    with _TRANSITION_LOCK, _action_file_lock(root, ref):
        before = path.read_text(encoding="utf-8")
        after = contribution_log_text(before, action_ref, ref, material, recorded_at, legacy=legacy)
        _assert_no_secrets(after)
        _atomic_write(path, after)


def seed_action_proposal(root: Path, page: Path | str, committed: str, current: str) -> None:
    """Carry a proved local canonical suffix into an isolated proposal only."""
    from wiki_core.action_contribution import _reconcile_source
    path, ref = _contained_action_path(root, page)
    with _TRANSITION_LOCK, _action_file_lock(root, ref):
        if _logical_eol(path.read_bytes().decode("utf-8")) != _logical_eol(committed):
            raise ActionTransitionError("stale_proposal_seed")
        _reconcile_source(committed, current, committed)
        _assert_no_secrets(current)
        _atomic_write(path, current)


def _consolidated_body(body: str, records: Any) -> str:
    """Only replace complete duplicated prose paragraphs with sibling links."""
    if not isinstance(records, list) or not 1 <= len(records) <= 8:
        raise ActionTransitionError("invalid_body_consolidation")
    for item in records:
        if not isinstance(item, dict) or set(item) != {"paragraph", "canonical_ref", "canonical_sha256", "label"}:
            raise ActionTransitionError("invalid_body_consolidation")
        paragraph, ref, label = item["paragraph"], item["canonical_ref"], item["label"]
        if (not isinstance(paragraph, str) or not 120 <= len(paragraph) <= 16000
                or paragraph not in [p.strip("\r\n") for p in re.split(r"(?:\r\n|\r(?!\n)|\n)[^\S\r\n]*(?:\r\n|\r(?!\n)|\n)", body)] or body.count(paragraph) != 1
                or any(line.lstrip().startswith(("#", "|", "```", "~~~")) for line in paragraph.splitlines())
                or not isinstance(ref, str) or not re.fullmatch(r"[a-zA-Z0-9_/-]+\.md", ref)
                or ".." in Path(ref).parts
                or not isinstance(label, str) or not 3 <= len(label) <= 160
                or any(c in label for c in "[]()\\\n\r")
                or not _SHA256_RE.fullmatch(str(item["canonical_sha256"]))):
            raise ActionTransitionError("invalid_body_consolidation")
        body = body.replace(paragraph, f"[{label}]({Path(ref).name}).", 1)
    return body


def _verify_consolidation_sources(root: Path, path: Path, records: list[dict]) -> None:
    for item in records:
        target, _ = _contained_action_path(root, item["canonical_ref"])
        if target == path or target.parent != path.parent:
            raise ActionTransitionError("consolidation_requires_distinct_sibling_action")
        raw = target.read_bytes().decode("utf-8")
        fm, body = _parse_document(raw)
        if (_sha256_text(raw) != item["canonical_sha256"] or fm.get("page_type") != "action"
                or item["paragraph"] not in [p.strip("\r\n") for p in re.split(r"(?:\r\n|\r(?!\n)|\n)[^\S\r\n]*(?:\r\n|\r(?!\n)|\n)", body)]):
            raise ActionTransitionError("consolidation_canonical_content_changed")


def integrate_action_body(
    root: Path, page: Path | str, body: str, *, expected_sha256: str,
    contribution: Mapping[str, Any], recorded_at: str | None = None,
    consolidations: list[dict] | None = None,
) -> dict[str, Any]:
    """Adopt one reviewed body inside a proposal, using the canonical writer.

    Trusted local adapters supply the material/review binding. This does not
    approve a PR, run a provider, change lifecycle, or publish canonical main.
    The contribution adapter calls this only in an isolated proposal checkout.
    """
    if os.name == "nt":
        raise ActionTransitionError("action_writes_unsupported_on_windows")
    path, ref = _contained_action_path(root, page)
    with _TRANSITION_LOCK, _action_file_lock(root, ref):
        before_bytes = path.read_bytes()
        before = before_bytes.decode("utf-8")
        if hashlib.sha256(before_bytes).hexdigest() != expected_sha256:
            raise ActionTransitionError("stale_action_revision")
        fm, old_body = _parse_document(before)
        state = resolve_action_state(fm, legacy_state=legacy_action_state_from_body(old_body))
        if fm.get("page_type") != "action" or state.source != "action_state" or not state.valid:
            raise ActionTransitionError("invalid_current_state")
        if state.state not in NON_TERMINAL_ACTION_STATES:
            raise ActionTransitionError("terminal_action_body_immutable")
        if not isinstance(body, str) or not body.strip() or body == old_body:
            raise ActionTransitionError("empty_body_contribution")
        if _lifecycle_contract_error(fm, state.state):
            raise ActionTransitionError("invalid_current_lifecycle_contract")
        history = _history(fm)
        effect_key = contribution.get("effect_key")
        if not effect_key or any(isinstance(e.get("contribution"), dict) and
                e["contribution"].get("effect_key") == effect_key for e in history):
            raise ActionTransitionError("contribution_effect_already_recorded")
        at, instant = _transition_instant(recorded_at)
        last = _history_last_instant(history)
        calendar_offset = _local_calendar_offset_minutes(instant)
        prior_date = _prior_calendar_date(fm, history, calendar_offset,
            _calendar_date(instant, calendar_offset), preserve_date=consolidations is not None)
        if (last and instant <= last) or (prior_date and _calendar_date(instant, calendar_offset) < prior_date):
            raise ActionTransitionError("non_monotonic_recorded_at")
        if "consolidations" in contribution:
            raise ActionTransitionError("consolidation_requires_native_validation")
        if consolidations is not None:
            if _consolidated_body(old_body, consolidations) != body:
                raise ActionTransitionError("consolidation_has_unrelated_body_changes")
            _verify_consolidation_sources(root, path, consolidations)
        metadata = dict(contribution)
        if consolidations is not None:
            metadata["consolidations"] = consolidations
        metadata["before_body_sha256"] = _sha256_text(old_body)
        metadata["after_body_sha256"] = _sha256_text(body)
        logical_eol = "\r" in before or "\r" in body
        revision = _logical_revision_sha256 if logical_eol else _revision_sha256
        metadata["before_body_revision"] = revision(old_body)
        metadata["after_body_revision"] = revision(body)
        entry = {
            "schema_version": (_EOL_RECEIPT_VERSION if logical_eol else
                               ACTION_TRANSITION_RECEIPT_VERSION if consolidations is not None else _CALENDAR_RECEIPT_VERSION),
            "kind": "body_consolidation" if consolidations is not None else "body_integration", "page_id": fm["page_id"],
            "from": state.state, "to": state.state, "at": at,
            "state_source": state.source, "before_sha256": expected_sha256,
            "before_revision": revision(before),
            "payload_sha256": _sha256_text(json.dumps(metadata, sort_keys=True, ensure_ascii=False, separators=(",", ":"))),
            "support_fields": [], "governed_support_sha256": _governed_support_sha256(fm),
            "prior_receipt_id": _last_receipt_id(history), "reason_recorded": False,
            "contribution": metadata,
        }
        if consolidations is None:
            entry["calendar_utc_offset_minutes"] = calendar_offset
        entry["receipt_id"] = _receipt_id(entry)
        fm[_HISTORY_FIELD] = [*history, entry]
        if consolidations is None:
            fm["updated_at"] = _calendar_date(instant, calendar_offset).isoformat()
        after = _render_document(fm, body, before)
        _assert_no_secrets(after)
        if action_transition_diagnostics(before, after):
            raise ActionTransitionError("invalid_body_integration_receipt")
        synced = _atomic_write(path, after)
        return {"receipt_id": entry["receipt_id"], "before_sha256": expected_sha256,
                "after_sha256": _sha256_text(after), "directory_fsynced": synced}


def _document_for_audit(text: str) -> tuple[dict[str, Any], str] | None:
    try:
        return _parse_document(text)
    except ActionTransitionError:
        return None


def _comment_typed_equal(before: Any, after: Any, *, max_nodes: int = 100_000,
                         max_value_bytes: int = 8_000_000) -> bool:
    """Compare loaded values with bounded work; reject cycles and unsupported keys."""
    scalar_key_types = {str, int, float, bool, bytes, type(None), date, datetime}
    pending = [(False, before, after)]
    active: set[tuple[int, int]] = set()
    done: set[tuple[int, int]] = set()
    scalar_done: set[tuple[int, int]] = set()
    visited = 0
    value_bytes = 0

    def charge(size: int) -> None:
        nonlocal value_bytes
        value_bytes += size
        if value_bytes > max_value_bytes:
            raise ValueError("comparison value budget exceeded")

    def typed_key(value: Any) -> tuple:
        value_type = type(value)
        if value_type not in scalar_key_types or value != value:
            raise ValueError("unsupported comparison key")
        # Python equates aware datetimes at the same instant even when their
        # local date/offset differs, and equates negative and positive zero.
        if value_type is datetime:
            return value_type, value.isoformat(), value.fold
        if value_type is date:
            return value_type, value.isoformat()
        if value_type is int:
            # Hash randomized byte strings rather than attacker-selected
            # integer hashes, without a decimal conversion size limit.
            size = max(1, (value.bit_length() + 7) // 8)
            if size > 1_000_000:
                raise ValueError("integer comparison key too large")
            charge(size)
            return value_type, value < 0, abs(value).to_bytes(size, "big")
        if value_type is str:
            # Four bytes per code point is a conservative UTF-8 upper bound;
            # avoid allocating an encoded copy just to check the budget.
            charge(4 * len(value))
        elif value_type is bytes:
            charge(len(value))
        if value_type is float:
            import struct
            return value_type, struct.pack("!d", value)
        return value_type, value

    while pending:
        leaving, left, right = pending.pop()
        pair = (id(left), id(right))
        if leaving:
            active.remove(pair)
            done.add(pair)
            continue
        visited += 1
        if visited > max_nodes or type(left) is not type(right):
            return False
        if isinstance(left, (dict, list, tuple, set, frozenset)):
            if pair in active:
                return False
            if pair in done:
                continue
            # Account for already queued work before expanding another shared
            # collection; aliases must not accumulate an unbounded pending stack.
            if (len(left) != len(right)
                    or visited + len(pending) + len(left) + 1 > max_nodes):
                return False
            active.add(pair)
            pending.append((True, left, right))
            if isinstance(left, dict):
                try:
                    right_values = {typed_key(key): value for key, value in right.items()}
                    for key, value in left.items():
                        other = typed_key(key)
                        if other not in right_values:
                            return False
                        pending.append((False, value, right_values[other]))
                except (TypeError, ValueError):
                    return False
            elif isinstance(left, (set, frozenset)):
                try:
                    if {typed_key(value) for value in left} != {typed_key(value) for value in right}:
                        return False
                except (TypeError, ValueError):
                    return False
            else:
                pending.extend((False, a, b) for a, b in zip(left, right))
        else:
            if pair in scalar_done:
                continue
            try:
                if type(left) is int:
                    charge(max(1, (left.bit_length() + 7) // 8))
                    if left != right:
                        return False
                elif typed_key(left) != typed_key(right):
                    return False
            except (TypeError, ValueError):
                return False
            scalar_done.add(pair)
    return True


def _comment_suffix_preserves_content(previous: dict, current: dict,
                                     previous_body: str, current_body: str) -> bool:
    """Shape check only; callers must also validate the native receipt chain.

    Multiple comments may be audited together, but factual delta qualification
    below deliberately recognizes only one exact preimage-bound append.
    """
    from wiki_core.action_dialogue import validate_history
    if (previous.get("page_type") != "action"
            or previous.get("action_state") not in NON_TERMINAL_ACTION_STATES
            or previous_body != current_body):
        return False
    ignored = {_HISTORY_FIELD, "action_dialogue"}
    if not _comment_typed_equal({k: v for k, v in previous.items() if k not in ignored},
                                {k: v for k, v in current.items() if k not in ignored}):
        return False
    old_events = previous.get("action_dialogue") or []
    new_events = current.get("action_dialogue") or []
    old_history = previous.get(_HISTORY_FIELD) or []
    new_history = current.get(_HISTORY_FIELD) or []
    try:
        validate_history(old_events)
        validate_history(new_events)
    except ValueError:
        return False
    if not isinstance(old_history, list) or not isinstance(new_history, list):
        return False
    if (not _comment_typed_equal(new_history[:len(old_history)], old_history)
            or not _comment_typed_equal(new_events[:len(old_events)], old_events)):
        return False
    events, receipts = new_events[len(old_events):], new_history[len(old_history):]
    if not events or len(events) != len(receipts):
        return False
    state = previous["action_state"]
    return all(isinstance(receipt, dict)
        and receipt.get("schema_version") in {ACTION_TRANSITION_RECEIPT_VERSION, _EOL_RECEIPT_VERSION}
        and receipt.get("kind") == "comment"
        and receipt.get("from") == receipt.get("to") == state
        and receipt.get("state_source") == "action_state"
        and receipt.get("support_fields") == ["action_dialogue"]
        and "page_edit" not in receipt and "contribution" not in receipt
        and event["kind"] == "comment"
        and event["at"] == receipt.get("at")
        and event["before_sha256"] == receipt.get("before_sha256")
        for event, receipt in zip(events, receipts))


def _comment_payload_matches(receipt: Mapping[str, Any], current: Mapping[str, Any]) -> bool:
    payload = {"reason": receipt.get("reason", ""),
               "support": {"action_dialogue": current.get("action_dialogue")}}
    expected = _sha256_text(json.dumps(payload, ensure_ascii=False,
                                     separators=(",", ":"), sort_keys=True))
    return receipt.get("payload_sha256") == expected


def operational_comment_receipt(previous_text: str, current_text: str) -> dict | None:
    """Prove a single native communication append, without factual renewal.

    This is derived from complete input bytes, never a caller-provided flag.
    The returned identity records a received comment, not execution authority
    or incorporation of the result described by its text.
    """
    before = _document_for_audit(previous_text)
    after = _document_for_audit(current_text)
    if before is None or after is None:
        return None
    previous, body = before
    current, new_body = after
    if not _comment_suffix_preserves_content(previous, current, body, new_body):
        return None
    old_history = previous.get(_HISTORY_FIELD) or []
    additions = current[_HISTORY_FIELD][len(old_history):]
    if len(additions) != 1 or action_transition_diagnostics(previous_text, current_text):
        return None
    receipt = additions[0]
    if (receipt["before_sha256"] != _sha256_text(previous_text)
            # Earlier versions did not keep the text of the numbers and dates.
            or current_text not in (_render_document(current, new_body, previous_text),
                                    _render_document(current, new_body))):
        return None
    if not _comment_payload_matches(receipt, current):
        return None
    return {"receipt_id": receipt["receipt_id"],
            "event_id": current["action_dialogue"][-1]["event_id"],
            "before_sha256": receipt["before_sha256"],
            "after_sha256": _sha256_text(current_text), "recorded_at": receipt["at"]}


def _receipt_entry_error(
    entry: Mapping[str, Any],
    *,
    expected_from: str,
    expected_page_id: str,
    expected_prior_receipt_id: str,
    expected_first_revision: str | None,
    expected_prior_at: datetime | None,
) -> str:
    schema_version = str(entry.get("schema_version") or "")
    if schema_version not in _RECEIPT_SCHEMAS:
        return "receipt schema is missing or unsupported"
    if str(entry.get("page_id") or "") != expected_page_id:
        return "receipt page_id does not match the audited action"
    receipt_id = str(entry.get("receipt_id") or "")
    if not _RECEIPT_ID_RE.fullmatch(receipt_id) or receipt_id != _receipt_id(entry):
        return "receipt id is missing or does not match its safe payload"
    if str(entry.get("prior_receipt_id") or "") != expected_prior_receipt_id:
        return "receipt chain does not extend the prior action history"
    previous = str(entry.get("from") or "")
    target = str(entry.get("to") or "")
    if previous != expected_from:
        return "receipt chain starts from a state different from the prior action"
    kind = str(entry.get("kind") or "")
    if previous == target:
        if schema_version == _STATE_RECEIPT_VERSION:
            return "state receipt requires a lifecycle change"
        if kind not in {"legacy_canonicalization", "contract_update", "body_integration", "body_consolidation", "comment"}:
            return "state-preserving receipt has an invalid kind"
    else:
        if not valid_action_transition(previous, target):
            return f"receipt contains invalid transition `{previous}` -> `{target}`"
        if kind != "transition":
            return "state-changing receipt must have kind `transition`"
    if str(entry.get("state_source") or "") not in {
        "action_state",
        "state",
        "status",
        "body_state",
        "default",
    }:
        return "receipt has an invalid prior-state source"
    parsed_at = _parsed_transition_instant(entry.get("at"))
    if parsed_at is None:
        return "receipt has an invalid timestamp"
    if (schema_version in {_CALENDAR_RECEIPT_VERSION, _STATE_RECEIPT_VERSION}
            or (schema_version == _EOL_RECEIPT_VERSION and kind not in {"comment", "body_consolidation"})):
        if ("calendar_utc_offset_minutes" not in entry
                or _receipt_calendar_date(entry) is None
                or kind in {"comment", "body_consolidation"}):
            return "receipt has an invalid factual calendar binding"
    elif "calendar_utc_offset_minutes" in entry:
        return "legacy receipt cannot change its UTC calendar basis"
    if expected_prior_at is not None and (
        parsed_at < expected_prior_at
        or (
            schema_version != _LEGACY_ACTION_TRANSITION_RECEIPT_VERSION
            and parsed_at == expected_prior_at
        )
    ):
        return "receipt timestamps are not causally monotonic"
    reason_recorded = entry.get("reason_recorded")
    if not isinstance(reason_recorded, bool):
        return "receipt reason_recorded flag must be boolean"
    if reason_recorded != bool(str(entry.get("reason") or "").strip()):
        return "receipt reason flag does not match the recorded reason"
    if not _SHA256_RE.fullmatch(str(entry.get("before_sha256") or "")):
        return "receipt is missing its exact pre-write hash"
    if not _SHA256_RE.fullmatch(str(entry.get("before_revision") or "")):
        return "receipt is missing its base-comparable revision hash"
    if (
        expected_first_revision is not None
        and str(entry.get("before_revision") or "") != expected_first_revision
    ):
        return "first receipt is not bound to the audited base action"
    if not _SHA256_RE.fullmatch(str(entry.get("payload_sha256") or "")):
        return "receipt is missing its redacted payload hash"
    support_fields = entry.get("support_fields")
    allowed_support_fields = _support_fields_for_version(schema_version)
    if (
        not isinstance(support_fields, list)
        or any(field not in allowed_support_fields for field in support_fields)
        or support_fields != sorted(set(support_fields))
    ):
        return "receipt governed support fields are invalid"
    if kind == "contract_update" and not support_fields and not entry.get("page_edit"):
        return "contract-update receipt must bind at least one governed support field"
    if kind == "comment" and (
        schema_version not in {ACTION_TRANSITION_RECEIPT_VERSION, _EOL_RECEIPT_VERSION}
        or previous != target or target not in NON_TERMINAL_ACTION_STATES
        or entry.get("state_source") != "action_state"
        or support_fields != ["action_dialogue"]
        or "page_edit" in entry or "contribution" in entry
    ):
        return "comment receipt must preserve lifecycle and bind only dialogue"
    if schema_version == _PAGE_EDIT_RECEIPT_VERSION or (schema_version in {_CALENDAR_RECEIPT_VERSION, _EOL_RECEIPT_VERSION} and "page_edit" in entry):
        edit = entry.get("page_edit")
        required = {"fields", "before", "after"}
        if not isinstance(edit, dict) or not required <= set(edit) or set(edit) - required - {"body_bytes"}:
            return "page edit is missing its field binding"
        for side in ("before", "after"):
            values = edit.get(side)
            if (not isinstance(values, dict) or set(values) != set(_PAGE_EDIT_HASH_FIELDS)
                or any(not isinstance(v, str) or not _SHA256_RE.fullmatch(v) for v in values.values())):
                return "page edit has an invalid projection"
        fields = [key for key in _PAGE_EDIT_HASH_FIELDS if edit["before"][key] != edit["after"][key]]
        if "body_bytes" in edit:
            hashes = edit["body_bytes"]
            if (not isinstance(hashes, dict) or set(hashes) != {"before_sha256", "after_sha256"}
                or any(not isinstance(v, str) or not _SHA256_RE.fullmatch(v) for v in hashes.values())
                or hashes["before_sha256"] == hashes["after_sha256"]):
                return "page edit has an invalid exact body binding"
            fields.append("body_bytes")
        if not fields or edit.get("fields") != sorted(fields):
            return "page edit fields do not match its projection"
    elif "page_edit" in entry:
        return "legacy receipt cannot bind page edits"
    if kind in {"body_integration", "body_consolidation"}:
        material = entry.get("contribution")
        if schema_version not in {ACTION_TRANSITION_RECEIPT_VERSION, _CALENDAR_RECEIPT_VERSION, _EOL_RECEIPT_VERSION} or not isinstance(material, dict):
            return "body integration is missing its material binding"
        for field in ("material_sha256", "before_body_sha256", "after_body_sha256", "before_body_revision", "after_body_revision"):
            if not _SHA256_RE.fullmatch(str(material.get(field) or "")):
                return "body integration has an invalid material hash"
        if not material.get("effect_key") or support_fields:
            return "body integration must preserve governed support fields"
        if kind == "body_consolidation":
            if target not in NON_TERMINAL_ACTION_STATES or previous != target:
                return "consolidation must preserve a nonterminal state"
            if not isinstance(material.get("consolidations"), list):
                return "consolidation is missing its exact replacements"
        elif "consolidations" in material:
            return "factual integration cannot claim editorial consolidation"
        encoded = json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if entry.get("payload_sha256") != _sha256_text(encoded):
            return "body integration payload does not match its material"
    if not _SHA256_RE.fullmatch(str(entry.get("governed_support_sha256") or "")):
        return "receipt is missing its governed support hash"
    return ""


def _compact_history(fm: dict[str, Any]) -> list[dict[str, Any]]:
    """Drop ordinary edits and rebuild only the two chain links of retained entries."""
    from wiki_core.page_types import _action_history_shape_errors

    history = _history(fm)
    state = fm.get("action_state")
    if (fm.get("page_type") != "action" or state not in CANONICAL_ACTION_STATES
            or _lifecycle_contract_error(fm, state)
            or _action_history_shape_errors("action", fm, state)):
        raise ActionTransitionError("invalid_action_state_history")
    kept = []
    for row in history:
        # The contribution writer checks these keys even after integration.
        contribution = row.get("contribution")
        if (row["from"] == row["to"]
                and not (isinstance(contribution, dict) and contribution.get("effect_key"))
                and not _IMMUTABLE_TERMINAL_FIELDS.intersection(row["support_fields"])):
            continue
        entry = dict(row)
        prior = _last_receipt_id(kept)
        if entry.get("prior_receipt_id", "") != prior:
            entry["prior_receipt_id"] = prior
            entry["receipt_id"] = _receipt_id(entry)
        kept.append(entry)
    return kept


def _replace_history(text: str, kept: list[dict[str, Any]]) -> str:
    """Preserve unrelated YAML comments, formatting, line endings and the exact body."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise ActionTransitionError("missing_frontmatter")
    header = match[1]
    document = yaml.compose(header, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    fields = [(key, value) for key, value in document.value if key.value == _HISTORY_FIELD]
    if len(fields) != 1 or document.flow_style:
        raise ActionTransitionError("ambiguous_action_history")
    key, value = fields[0]
    start = match.start(1) + key.start_mark.index
    # A block sequence's end mark can include the comments before the
    # following key. Stop at the last scalar or flow collection instead.
    last = value
    while isinstance(last, yaml.CollectionNode) and not last.flow_style and last.value:
        last = last.value[-1][1] if isinstance(last, yaml.MappingNode) else last.value[-1]
    end = match.start(1) + last.end_mark.index
    end = len(text[:end].rstrip(" \t\r\n"))
    newline = text[3:match.start(1)]
    block = _dump_header({_HISTORY_FIELD: kept}).rstrip("\n").replace("\n", newline)
    return text[:start] + block + text[end:]


class UncommittedActionPages(ValueError):
    """Candidate files without an identical copy in HEAD."""

    def __init__(self, pages: list[str]):
        super().__init__("commit action edits before compacting receipts")
        self.pages = pages


def _require_committed_actions(root: Path, changes: list[tuple[str, bytes, str]]) -> None:
    """Compare the exact preimages with a single tree, independent of the index."""
    if not changes:
        return
    try:
        tree = git_tree_blobs(local_git_tree(root, "ls-tree", "-r", "-z", "HEAD"))
        tracked = [ref for ref, _, _ in changes if ref in tree]
        contents = read_git_blobs(lambda args, data: local_git_tree(root, *args, input_bytes=data),
                                  [tree[ref] for ref in tracked])
        committed = dict(zip(tracked, contents, strict=True))
    except (OSError, GitSafetyError) as exc:
        raise UncommittedActionPages([ref for ref, _, _ in changes]) from exc
    missing = [ref for ref, before, _ in changes if committed.get(ref) != before]
    if missing:
        raise UncommittedActionPages(missing)


def compact_action_receipts(root: Path, pages: list[str], *, dry_run: bool) -> tuple[int, int]:
    """Preflight the entire inventory, then compare and replace under each writer lock."""
    if os.name == "nt" and not dry_run:
        raise ActionTransitionError("action_writes_unsupported_on_windows")
    changes = []
    removed = 0
    for page in pages:
        path, ref = _contained_action_path(root, page)
        before = path.read_bytes()
        text = before.decode("utf-8")
        fm, _ = _parse_document(text)
        if not _history(fm):
            continue
        kept = _compact_history(fm)
        count = len(fm[_HISTORY_FIELD]) - len(kept)
        if not count:
            continue
        after = _replace_history(text, kept)
        if _history(_parse_document(after)[0]) != kept:
            raise ActionTransitionError("invalid_receipt_compaction")
        _assert_no_secrets(after)
        if action_transition_diagnostics(text, after):
            raise ActionTransitionError("invalid_receipt_compaction")
        changes.append((ref, before, after))
        removed += count
    _require_committed_actions(root, changes)
    if not dry_run:
        for ref, before, after in changes:
            with _TRANSITION_LOCK, _action_file_lock(root, ref):
                path, _ = _contained_action_path(root, ref)
                if path.read_bytes() != before:
                    raise ActionTransitionError("stale_action_revision")
                _atomic_write(path, after)
    return len(changes), removed


def action_transition_diagnostics(
    previous_text: str,
    current_text: str,
) -> tuple[ActionTransitionDiagnostic, ...]:
    """Validate the receipt chain for an action changed from a Git base.

    New action creation is validated by the page-type gate, not treated as a
    transition.  This function handles an existing action whose authored
    lifecycle or receipt history changed.
    """

    previous_document = _document_for_audit(previous_text)
    current_document = _document_for_audit(current_text)
    if previous_document is None or current_document is None:
        return ()
    previous, previous_body = previous_document
    current, current_body = current_document
    previous_type = str(previous.get("page_type") or "")
    current_type = str(current.get("page_type") or "")
    if previous_type != "action" and current_type != "action":
        return ()
    if previous_type == "action" and current_type != "action":
        return (
            ActionTransitionDiagnostic(
                "action_page_type_changed",
                "an existing action cannot bypass its lifecycle by changing page_type",
            ),
        )
    if previous_type != "action":
        return ()

    previous_page_id = str(previous.get("page_id") or "").strip()
    current_page_id = str(current.get("page_id") or "").strip()
    if not previous_page_id or current_page_id != previous_page_id:
        return (
            ActionTransitionDiagnostic(
                "action_page_id_changed",
                "an existing action cannot change its immutable page_id",
            ),
        )

    previous_resolution = resolve_action_state(
        previous,
        legacy_state=legacy_action_state_from_body(previous_body),
    )
    current_resolution = resolve_action_state(
        current,
        legacy_state=legacy_action_state_from_body(current_body),
    )
    if not previous_resolution.valid:
        return (
            ActionTransitionDiagnostic(
                "invalid_base_action_state",
                "the audited base action has an invalid canonical lifecycle state",
            ),
        )
    if not current_resolution.valid or current_resolution.source != "action_state":
        return (
            ActionTransitionDiagnostic(
                "invalid_current_action_state",
                "a changed action must author one exact canonical action_state",
            ),
        )

    old_dialogue = previous.get("action_dialogue") or []
    new_dialogue = current.get("action_dialogue") or []
    if (not isinstance(old_dialogue, list) or not isinstance(new_dialogue, list)
        or new_dialogue[:len(old_dialogue)] != old_dialogue):
        return (ActionTransitionDiagnostic("action_dialogue_rewritten", "action dialogue is append-only"),)

    previous_history_raw = previous.get(_HISTORY_FIELD)
    current_history_raw = current.get(_HISTORY_FIELD)
    previous_history = (
        [] if previous_history_raw in (None, []) else previous_history_raw
    )
    current_history = [] if current_history_raw in (None, []) else current_history_raw
    if not isinstance(previous_history, list) or any(
        not isinstance(item, dict) for item in previous_history
    ):
        return (
            ActionTransitionDiagnostic(
                "invalid_base_action_history",
                "the audited base action has malformed action_state_history",
            ),
        )
    if not isinstance(current_history, list) or any(
        not isinstance(item, dict) for item in current_history
    ):
        return (
            ActionTransitionDiagnostic(
                "invalid_current_action_history",
                "the changed action has malformed action_state_history",
            ),
        )
    if current_history[: len(previous_history)] != previous_history:
        # A migration is the exact deterministic projection of the base.
        # No combined content, metadata, state or evidence change is allowed.
        try:
            if (len(current_history) < len(previous_history)
                    and _logical_eol(previous_body).rstrip("\n") == _logical_eol(current_body).rstrip("\n")
                    and _comment_typed_equal({**previous, _HISTORY_FIELD: _compact_history(previous)}, current)):
                return ()
        except (ActionTransitionError, KeyError, TypeError, ValueError):
            pass
        return (
            ActionTransitionDiagnostic(
                "action_history_rewritten",
                "action_state_history is append-only and cannot rewrite its audited base",
            ),
        )

    try:
        expected_prior_at = _history_last_instant(
            [dict(item) for item in previous_history]
        )
    except ActionTransitionError:
        return (
            ActionTransitionDiagnostic(
                "invalid_base_action_history",
                "the audited base action has non-monotonic or malformed receipt time",
            ),
        )

    for field in _IMMUTABLE_TERMINAL_FIELDS:
        prior_value = str(previous.get(field) or "").strip()
        current_value = str(current.get(field) or "").strip()
        field_owned_by_prior_state = (
            field == "completed_at"
            or (field == "completion_receipt" and previous_resolution.state == "done")
            or (
                field == "cancellation_receipt"
                and previous_resolution.state == "cancelled"
            )
        )
        if (
            previous_resolution.state in {"done", "cancelled"}
            and field_owned_by_prior_state
            and prior_value
            and current_value != prior_value
        ):
            return (
                ActionTransitionDiagnostic(
                    "terminal_action_receipt_rewritten",
                    "an authored terminal fact is immutable and cannot be rewritten",
                ),
            )

    current_contract_error = _lifecycle_contract_error(
        current, current_resolution.state
    )
    if current_contract_error:
        return (
            ActionTransitionDiagnostic(
                "invalid_action_lifecycle_contract",
                "the changed action has state-incompatible lifecycle fields "
                f"({current_contract_error})",
            ),
        )

    additions = current_history[len(previous_history) :]
    lifecycle_changed = previous_resolution.state != current_resolution.state
    proof_changed = any(
        _governed_support_value(previous, field) != _governed_support_value(current, field)
        for field in _IMMUTABLE_TERMINAL_FIELDS
    )
    if not additions and (lifecycle_changed or proof_changed or new_dialogue != old_dialogue):
        return (ActionTransitionDiagnostic(
            "missing_action_transition_receipt",
            "action_state changed without a transition receipt" if lifecycle_changed
            else "governed action support changed without a transition receipt",
        ),)
    if not additions:
        return ()

    content_events = [e for e in additions if e.get("page_edit") is not None or e.get("kind") in {"body_integration", "body_consolidation"}]
    if any(e.get("kind") == "body_consolidation" for e in content_events):
        # Preserve exact body proof. A mixed factual body rewrite must be a
        # separate approved change, not hidden in an editorial date exception.
        if any(e.get("kind") != "body_consolidation" for e in content_events):
            return (ActionTransitionDiagnostic("consolidation_mixed_body_changes", "review factual and editorial body changes separately"),)
        logical_eol = False
        rebuilt = previous_body
        try:
            for event in content_events:
                if event.get("schema_version") == _EOL_RECEIPT_VERSION:
                    if not logical_eol:
                        rebuilt = _logical_eol(rebuilt)
                    logical_eol = True
                records = (event.get("contribution") or {}).get("consolidations")
                if event.get("schema_version") == _EOL_RECEIPT_VERSION and isinstance(records, list):
                    records = [{**row, "paragraph": _logical_eol(row["paragraph"])}
                               if isinstance(row, dict) and isinstance(row.get("paragraph"), str) else row
                               for row in records]
                rebuilt = _consolidated_body(rebuilt, records)
        except ActionTransitionError:
            return (ActionTransitionDiagnostic("invalid_body_consolidation", "editorial receipt must bind exact paragraph replacements"),)
        if rebuilt != (_logical_eol(current_body) if logical_eol else current_body):
            return (ActionTransitionDiagnostic("invalid_body_consolidation", "editorial receipt does not preserve the remaining body"),)
    if content_events:
        logical_eol = any(e.get("schema_version") == _EOL_RECEIPT_VERSION for e in content_events)
        projection = _page_edit_projection(previous, previous_body, logical_eol=logical_eol)
        for event in content_events:
            if event.get("kind") in {"body_integration", "body_consolidation"}:
                material = event.get("contribution")
                if not isinstance(material, dict):
                    return (ActionTransitionDiagnostic("invalid_action_transition_receipt",
                            "body integration is missing its material binding"),)
                if material.get("before_body_revision") != projection["body_revision"]:
                    return (ActionTransitionDiagnostic("action_body_integration_mismatch",
                            "body integration does not extend the audited body"),)
                projection["body_revision"] = material.get("after_body_revision")
            else:
                edit = event.get("page_edit")
                if not isinstance(edit, dict) or edit.get("before") != projection or not isinstance(edit.get("after"), dict):
                    return (ActionTransitionDiagnostic("action_page_edit_mismatch",
                            "page edit does not extend the audited page"),)
                projection = dict(edit["after"])
        final_projection = _page_edit_projection(current, current_body, logical_eol=logical_eol)
        has_page_edits = any("page_edit" in e for e in content_events)
        if (projection["body_revision"] != final_projection["body_revision"]
            or (has_page_edits and projection != final_projection)):
            return (ActionTransitionDiagnostic("action_body_integration_mismatch",
                    "content receipts do not bind the audited page"),)
    expected_state = previous_resolution.state
    prior_receipt_id = _last_receipt_id(
        [dict(item) for item in previous_history if isinstance(item, dict)]
    )
    first_revision: str | None = (_state_revision(previous, expected_state)
        if additions[0].get("schema_version") == _STATE_RECEIPT_VERSION else
        _logical_revision_sha256(previous_text)
        if additions[0].get("schema_version") == _EOL_RECEIPT_VERSION else _revision_sha256(previous_text))
    terminal_transition_at = ""
    for raw_entry in additions:
        entry = dict(raw_entry)
        error = _receipt_entry_error(
            entry,
            expected_from=expected_state,
            expected_page_id=current_page_id,
            expected_prior_receipt_id=prior_receipt_id,
            expected_first_revision=first_revision,
            expected_prior_at=expected_prior_at,
        )
        if error:
            return (
                ActionTransitionDiagnostic("invalid_action_transition_receipt", error),
            )
        expected_state = str(entry.get("to") or "")
        entry_at = _parsed_transition_instant(entry.get("at"))
        assert entry_at is not None  # validated by _receipt_entry_error
        expected_prior_at = entry_at
        if (
            expected_state in {"done", "cancelled"}
            and (
                str(entry.get("from") or "") != expected_state
                or "completed_at" in (entry.get("support_fields") or [])
            )
        ):
            terminal_transition_at = str(entry.get("at") or "")
        prior_receipt_id = str(entry.get("receipt_id") or "")
        first_revision = None
    if expected_state != current_resolution.state:
        return (
            ActionTransitionDiagnostic(
                "action_transition_receipt_state_mismatch",
                "transition receipt chain does not end at the authored action_state",
            ),
        )
    previous_updated_at = _frontmatter_date(previous.get("updated_at"))
    current_updated_at = _frontmatter_date(current.get("updated_at"))
    if (
        previous_updated_at is not None
        and current_updated_at is not None
        and current_updated_at < previous_updated_at
    ):
        first_factual = next((e for e in additions if e.get("kind") not in {"comment", "body_consolidation"}), None)
        normalized_previous = (_prior_calendar_date(previous, previous_history, first_factual["calendar_utc_offset_minutes"], _receipt_calendar_date(first_factual))
                               if first_factual and first_factual.get("schema_version") in {_CALENDAR_RECEIPT_VERSION, _EOL_RECEIPT_VERSION, _STATE_RECEIPT_VERSION}
                               else previous_updated_at)
        if normalized_previous is None or current_updated_at < normalized_previous:
            return (
                ActionTransitionDiagnostic(
                    "action_updated_at_regressed",
                    "action updated_at regressed across an audited lifecycle change",
                ),
            )
    if new_dialogue != old_dialogue and not any(
        "action_dialogue" in e["support_fields"] and e["schema_version"] != _STATE_RECEIPT_VERSION
        for e in additions
    ):
        return (ActionTransitionDiagnostic("invalid_action_transition_receipt",
                                           "dialogue requires its own receipt"),)
    comments = [entry for entry in additions if entry.get("kind") == "comment"]
    for entry in comments:
        matches = [event for event in new_dialogue[len(old_dialogue):]
                   if isinstance(event, dict) and event.get("at") == entry.get("at")
                   and event.get("before_sha256") == entry.get("before_sha256")]
        if len(matches) != 1 or matches[0].get("kind") != "comment":
            return (ActionTransitionDiagnostic("invalid_action_transition_receipt",
                    "comment receipt requires its exact appended comment"),)
    if additions and expected_prior_at is not None:
        factual = [entry for entry in additions if entry.get("kind") not in {"comment", "body_consolidation"}]
        receipt_date = (_receipt_calendar_date(factual[-1])
                        if factual else previous_updated_at)
        # A later ordinary edit can advance the date of an active action.
        later_edit = (factual and factual[-1].get("schema_version") == _STATE_RECEIPT_VERSION
                      and expected_state in NON_TERMINAL_ACTION_STATES
                      and current_updated_at and receipt_date and current_updated_at > receipt_date)
        if current_updated_at != receipt_date and not later_edit:
            return (
                ActionTransitionDiagnostic(
                    "action_transition_timestamp_mismatch",
                    "action updated_at does not match the latest transition receipt date",
                ),
            )
    if terminal_transition_at and str(current.get("completed_at") or "").strip() != (
        terminal_transition_at
    ):
        return (
            ActionTransitionDiagnostic(
                "action_terminal_timestamp_mismatch",
                "terminal completed_at does not match its transition receipt instant",
            ),
        )
    last_schema_version = str(additions[-1].get("schema_version") or "")
    unsupported_fields = set(_SUPPORT_FIELDS) - set(_support_fields_for_version(last_schema_version))
    if any(
        _governed_support_value(previous, field)
        != _governed_support_value(current, field)
        for field in unsupported_fields
    ):
        return (
            ActionTransitionDiagnostic(
                "action_transition_receipt_support_mismatch",
                "a legacy receipt cannot bind fields introduced by the current action contract",
            ),
        )
    if str(additions[-1].get("governed_support_sha256") or "") != (
        _governed_support_sha256(
            current,
            schema_version=last_schema_version,
        )
    ):
        return (
            ActionTransitionDiagnostic(
                "action_transition_receipt_support_mismatch",
                "transition receipt chain does not bind the authored governed support fields",
            ),
        )
    return ()


__all__ = [
    "ACTION_TRANSITION_RECEIPT_VERSION",
    "ActionTransitionDiagnostic",
    "ActionTransitionError",
    "ActionTransitionReceipt",
    "action_transition_diagnostics",
    "transition_action_page",
    "integrate_action_body",
]
