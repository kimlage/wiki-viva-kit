from __future__ import annotations

import argparse
import mimetypes
import hashlib
import ipaddress
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import secrets
import stat
import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from wiki_core.action_transition import (
    ActionTransitionError,
    transition_action_page,
)
from wiki_core.config import WikiConfig, load_config
from wiki_core.coordination import CoordinationError, coordination_index, profile_packet_migration
from wiki_core.context_selection import strict_json_loads
from wiki_core.coordination_context import (CoordinationBinding, ProtectedCoordinationError, capability as protected_capability, prepare_packet as protected_packet, prepare_preflight as protected_preflight, blocker_response)
from wiki_core.paths import WikiPaths
from wiki_core.web.admin import (
    ADMIN_SESSION_HEADER,
    AdminPlanStore,
    AdminSessionManager,
    admin_capabilities_payload,
    admin_command_spec,
    admin_commands_payload,
    admin_health_summary,
    append_admin_audit_event,
    build_admin_plan,
    execute_admin_plan,
)
from wiki_core.web.briefs import BriefStore, compose_and_save, compose_return_brief
from wiki_core.web.codex_jobs import JobRunner
from wiki_core.web.codex_probe import probe_codex_for
from wiki_core.web.agent_adapters import list_agent_connectors, probe_claude_for
from wiki_core.web.commands import run_action
from wiki_core.web.content import build_page_content
from wiki_core.web.diff import file_diff
from wiki_core.web.gates import run_gate
from wiki_core.web.intake import intake_copy
from wiki_core.web.git_workflows import CHECKOUT_LOCK, run_git_workflow
from wiki_core.web.ingestion_plan import build_ingestion_plan, run_ingestion_step
from wiki_core.web.schemas import (
    SCHEMA_CAPABILITIES,
    WEB_OPERATOR_SECURITY_VERSION,
    WEB_SERVER_VERSION,
    WEB_RUNTIME_OBSERVATIONS_VERSION,
)
from wiki_core.web.snapshot import (
    build_snapshot,
    snapshot_publication_status,
    write_snapshot,
)
from wiki_core.web.source_triage import triage_source
from wiki_core.web.source_operations import (
    apply_source_operation,
    list_source_operation_receipts,
    preview_source_operation,
    preview_source_refresh,
    run_source_refresh,
)
from wiki_core.web.source_groups import (
    apply_source_groups_operation,
    preview_source_groups_operation,
)


OPERATOR_NONCE_HEADER = "X-Wiki-Operator-Nonce"
ATTEMPT_KEY_HEADER = "X-Wiki-Attempt-Key"
MAX_REQUEST_BODY_BYTES = 1_048_576
MAX_ATTEMPT_RECEIPTS = 512
ATTEMPT_RECEIPT_TTL_S = 3_600
ATTEMPT_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
SNAPSHOT_EXTERNAL_FRESHNESS_VERSION = "wiki_snapshot_external_freshness.v1"


def _operator_code_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _source_commit(root: Path) -> str | None:
    try:
        value = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True,
            stderr=subprocess.DEVNULL, timeout=3, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).strip()
        return value if re.fullmatch(r"[a-f0-9]{40,64}", value) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _operator_code_digest(root: Path) -> str | None:
    """Fingerprint operator code, excluding wiki content.

    This records the startup files, not an attestation of Python bytecode or
    a source revision for a separately built frontend. It never reads auth or
    arbitrary repository data, and refuses symlinked code inputs.
    """
    try:
        core = root / "wiki_core"
        files = sorted(core.rglob("*.py"))
        launcher = root / "scripts/wiki_web_server.py"
        if launcher.exists():
            files.append(launcher)
        if not files or core.is_symlink():
            return None
        digest = hashlib.sha256()
        for path in files:
            if any(parent.is_symlink() for parent in (path, *path.parents) if parent != root and root in parent.parents):
                return None
            with path.open("rb") as stream:
                raw = stream.read(4_000_001)
            if len(raw) > 4_000_000:
                return None
            digest.update(path.relative_to(root).as_posix().encode() + b"\0" + raw + b"\0")
        return digest.hexdigest()
    except OSError:
        return None


@dataclass(frozen=True)
class _SnapshotSourceRevision:
    """Opaque repository revision used only to validate the live cache.

    The digest is deliberately never returned by the HTTP API.  Its inputs can
    contain private repository-relative names; health exposes the algorithm and
    outcome, not those names or the resulting fingerprint.
    """

    digest: str
    complete: bool
    write_in_progress: bool
    unsafe_input: bool


@dataclass(frozen=True)
class _SnapshotCacheEntry:
    built_monotonic: float
    revision: str
    payloads: dict[str, dict[str, Any]]


class SnapshotSourceUnstableError(RuntimeError):
    """No coherent live snapshot can be served for the current source write."""


class SnapshotConfigurationChangedError(RuntimeError):
    """The startup-pinned operator config changed and requires a restart."""


class SnapshotSourceUnsafeError(RuntimeError):
    """A snapshot-readable input uses an unsupported symlink boundary."""


def _discover_git_dirs(root: Path) -> tuple[Path | None, Path | None]:
    """Resolve per-worktree and common Git directories without invoking Git."""

    marker = root / ".git"
    if marker.is_dir():
        git_dir = marker
    else:
        try:
            value = marker.read_text(encoding="utf-8").strip()
        except OSError:
            return None, None
        prefix = "gitdir:"
        if not value.lower().startswith(prefix):
            return None, None
        candidate = Path(value[len(prefix) :].strip())
        if not candidate.is_absolute():
            candidate = marker.parent / candidate
        try:
            git_dir = candidate.resolve(strict=True)
        except OSError:
            return None, None
        if not git_dir.is_dir():
            return None, None

    common_dir = git_dir
    commondir_file = git_dir / "commondir"
    try:
        value = commondir_file.read_text(encoding="utf-8").strip()
    except OSError:
        value = ""
    if value:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = git_dir / candidate
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            return git_dir, None
        if not resolved.is_dir():
            return git_dir, None
        common_dir = resolved
    return git_dir, common_dir


def _validated_cors_origin(origin: str) -> str:
    """Return one exact, browser-serializable loopback origin or fail closed."""
    if "*" in origin:
        raise ValueError("wildcards are not allowed")
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("origin must use http:// or https://")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("credentials are not allowed")
    if parsed.path or parsed.params or parsed.query or parsed.fragment:
        raise ValueError("path, params, query and fragment are not allowed")
    try:
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("origin has an invalid host or port") from exc
    if not host:
        raise ValueError("origin must include a host")
    if host != "localhost":
        try:
            address = ipaddress.ip_address(host)
        except ValueError as exc:
            raise ValueError("host must be localhost or a loopback IP address") from exc
        if not address.is_loopback:
            raise ValueError("host must be loopback")

    default_port = (parsed.scheme == "http" and port == 80) or (
        parsed.scheme == "https" and port == 443
    )
    serialized_host = f"[{host}]" if ":" in host else host
    canonical = f"{parsed.scheme}://{serialized_host}"
    if port is not None and not default_port:
        canonical += f":{port}"
    if origin != canonical:
        raise ValueError(f"origin must use its exact canonical form: {canonical}")
    return canonical


def _allowed_cors_origins() -> set[str]:
    configured = os.environ.get("WIKI_COCKPIT_CORS_ORIGINS", "")
    origins: set[str] = set()
    for raw_origin in configured.split(","):
        origin = raw_origin.strip()
        if not origin:
            continue
        try:
            origins.add(_validated_cors_origin(origin))
        except ValueError as exc:
            raise ValueError(
                f"invalid WIKI_COCKPIT_CORS_ORIGINS entry {origin!r}: {exc}"
            ) from exc
    return origins


class _AdminEffectRefused(Exception):
    def __init__(self, result: dict[str, Any]):
        self.result = result


class CockpitServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], root: Path, config: WikiConfig,
                 *, admin_announce: Callable[[str], None] | None = None,
                 start_jobs: bool = True, coordination_binding: CoordinationBinding | None = None) -> None:
        from wiki_core.web import installed_binding
        installed_binding.seal_legacy()
        if installed_binding.enabled() and (config.codex_enabled or config.claude_enabled or config.admin.get("source_review_enabled", False)):
            raise ValueError("installed_job_runner_unavailable")
        # CORS is a startup trust decision. Invalid or remote origins must fail
        # before the operator opens a listening socket, and environment changes
        # only take effect after an intentional restart.
        self.cors_origins = _allowed_cors_origins()
        self.coordination_binding = coordination_binding if coordination_binding is not None else CoordinationBinding.from_environment()
        super().__init__(server_address, CockpitRequestHandler)
        self.frontend_dir: Path | None = None
        self.frame_origins: tuple[str, ...] = ()
        self.root = root
        self.config = config
        self.started_at = datetime.now(timezone.utc).isoformat()
        self._code_root = _operator_code_root()
        self.boot_source_commit = _source_commit(self._code_root)
        self._boot_code_sha256 = _operator_code_digest(self._code_root)
        # Command activation is a startup trust decision. Card text and live
        # policy edits cannot silently replace an enabled local observer.
        try:
            from wiki_core.coordination import POLICY_FILE, _read
            self.answer_observer_policy_sha256 = hashlib.sha256(_read(root, POLICY_FILE)).hexdigest() if (root / POLICY_FILE).exists() else None
        except (OSError, ValueError):
            self.answer_observer_policy_sha256 = None
        self.snapshot_dir = WikiPaths(root, config).derived_root / "web-snapshot"
        self._snapshot_lock = threading.Lock()
        self._snapshot_cache: _SnapshotCacheEntry | None = None
        self._git_dir, self._git_common_dir = _discover_git_dirs(root)
        self._snapshot_health_lock = threading.Lock()
        self._snapshot_last_result = "not_checked"
        self._snapshot_last_observation_finished_ns = 0
        self._mutation_lock = threading.Lock()
        self._active_mutations = 0
        self._mutation_local = threading.local()
        self.operator_nonce = secrets.token_urlsafe(32)
        self._attempt_lock = threading.Lock()
        self._attempt_receipts: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # One serialized Codex job stream per operator process.
        execution_enabled = config.codex_enabled or config.claude_enabled or config.admin.get("source_review_enabled", False)
        self.jobs = JobRunner(root, config, on_change=self.invalidate_snapshot_cache,
                              autostart=start_jobs and execution_enabled,
                              reconcile_retained=start_jobs and execution_enabled)
        # Local admin sessions (god-mode plan §13, PR3). Constructing the
        # manager prints the single-use unlock code to this process's stdout;
        # the in-memory store dies with the process, so a restart revokes
        # every session structurally.
        self.admin_sessions = AdminSessionManager(config, announce=admin_announce)
        # Materialized admin plans (god-mode plan §11, PR4). In-memory and
        # process-bound like the sessions: a restart drops every reviewed
        # plan, so nothing can execute against a reality the operator no
        # longer inhabits.
        self.admin_plans = AdminPlanStore()

    def server_close(self) -> None:
        super().server_close()
        if hasattr(self, "jobs"):  # Not yet, when the address is taken and the server closes while it is made.
            self.jobs.stop()

    def runtime_observations(self) -> dict[str, Any]:
        """Observe operator code, content and served frontend without dispatch."""
        observed_at = datetime.now(timezone.utc).isoformat()
        current_digest = _operator_code_digest(self._code_root)
        try:
            config_changed = load_config(self.root) != self.config
        except Exception:  # noqa: BLE001 - malformed or unavailable startup config is unknown
            config_changed = True
        restart = (True if config_changed else None if current_digest is None or self._boot_code_sha256 is None
                   else current_digest != self._boot_code_sha256)
        frontend = {"status": "not_served", "entry_sha256": None, "source_commit": None}
        if self.frontend_dir is not None:
            frontend["status"] = "unavailable"
            try:
                target = self.frontend_dir / "index.html"
                if not target.is_symlink() and target.resolve().is_relative_to(self.frontend_dir.resolve()):
                    with target.open("rb") as stream:
                        raw = stream.read(4_000_001)
                    if len(raw) <= 4_000_000:
                        frontend.update(status="observed", entry_sha256=hashlib.sha256(raw).hexdigest())
            except OSError:
                pass
        return {"ok": True, "schema_version": WEB_RUNTIME_OBSERVATIONS_VERSION, "observed_at": observed_at,
            "operator": {"started_at": self.started_at, "boot_source_commit": self.boot_source_commit,
                "current_source_commit": _source_commit(self._code_root), "content_source_commit": _source_commit(self.root),
                "boot_code_sha256": self._boot_code_sha256, "current_code_sha256": current_digest,
                "restart_required": restart, "server_version": WEB_SERVER_VERSION, "frontend": frontend}}

    def claim_attempt(self, key: str, path: str, payload_sha256: str) -> tuple[str, dict[str, Any] | None]:
        """Claim a mutating request or return its prior deterministic receipt.

        The key is scoped to the operator process. Reusing it with different
        input fails closed; retrying the same request replays the stored result
        instead of running the mutation twice.
        """
        now = time.monotonic()
        with self._attempt_lock:
            for old_key, receipt in list(self._attempt_receipts.items()):
                # An in-process mutation owns its key until it explicitly
                # finishes. Long gates, ingestion and Git operations must not
                # become claimable again just because wall time passed.
                if receipt["state"] != "complete":
                    continue
                completed_at = float(
                    receipt.get("completed_monotonic", receipt["created_monotonic"])
                )
                if now - completed_at > ATTEMPT_RECEIPT_TTL_S:
                    del self._attempt_receipts[old_key]
            prior = self._attempt_receipts.get(key)
            if prior is not None:
                self._attempt_receipts.move_to_end(key)
                if prior["path"] != path or prior["payload_sha256"] != payload_sha256:
                    return "conflict", None
                if prior["state"] == "in_flight":
                    return "in_flight", None
                return "replay", dict(prior)
            # Capacity pressure may discard replayable completed receipts, but
            # never a live owner. If every slot is active, fail closed and let
            # the caller retry after an operation completes.
            for old_key, receipt in list(self._attempt_receipts.items()):
                if len(self._attempt_receipts) < MAX_ATTEMPT_RECEIPTS:
                    break
                if receipt["state"] == "complete":
                    del self._attempt_receipts[old_key]
            if len(self._attempt_receipts) >= MAX_ATTEMPT_RECEIPTS:
                return "capacity", None

            self._attempt_receipts[key] = {
                "state": "in_flight",
                "path": path,
                "payload_sha256": payload_sha256,
                "created_monotonic": now,
            }
            return "claimed", None

    def finish_attempt(self, key: str, status: int, payload: Any) -> None:
        with self._attempt_lock:
            receipt = self._attempt_receipts.get(key)
            if receipt is None or receipt.get("state") != "in_flight":
                return
            receipt.update(
                {
                    "state": "complete",
                    "status": status,
                    "payload": payload,
                    "completed_monotonic": time.monotonic(),
                }
            )
            self._attempt_receipts.move_to_end(key)

    def fail_attempt_if_in_flight(self, key: str, status: int, payload: Any) -> bool:
        """Close an unexpectedly failed claim without rewriting a sent receipt."""

        with self._attempt_lock:
            receipt = self._attempt_receipts.get(key)
            if receipt is None or receipt.get("state") != "in_flight":
                return False
            receipt.update(
                {
                    "state": "complete",
                    "status": status,
                    "payload": payload,
                    "completed_monotonic": time.monotonic(),
                }
            )
            self._attempt_receipts.move_to_end(key)
            return True

    def begin_mutation(self) -> None:
        with self._mutation_lock:
            self._active_mutations += 1
        self._mutation_local.active = True

    def end_mutation(self) -> None:
        if not bool(getattr(self._mutation_local, "active", False)):
            return
        self._mutation_local.active = False
        with self._mutation_lock:
            self._active_mutations = max(self._active_mutations - 1, 0)

    def mutation_in_progress_elsewhere(self) -> bool:
        owns_mutation = bool(getattr(self._mutation_local, "active", False))
        with self._mutation_lock:
            own_count = 1 if owns_mutation else 0
            return self._active_mutations > own_count

    # Snapshot cache TTL: a live rebuild walks the whole wiki (minutes on a
    # multi-hundred-page repo), so the cache must outlive a browsing session.
    # Correctness does not depend on the TTL. Every read first compares an
    # opaque source revision, and every in-process mutation invalidates after
    # its commit boundary. The TTL is only an upper bound on reuse when a
    # source revision remains unchanged.
    SNAPSHOT_CACHE_TTL_S = 600
    SNAPSHOT_STABLE_BUILD_ATTEMPTS = 5

    @staticmethod
    def _hash_identity(
        digest: Any,
        label: bytes,
        path: Path,
    ) -> tuple[bool, bool, bool]:
        """Hash one lstat identity; return (observed, complete, symlink).

        Device/inode plus ctime make same-size atomic editor replacements and
        mtime restoration visible. We intentionally exclude atime because the
        snapshot builder itself reads these files.
        """

        digest.update(label)
        digest.update(b"\0")
        try:
            info = path.lstat()
        except FileNotFoundError:
            digest.update(b"missing\0")
            return False, True, False
        except OSError:
            digest.update(b"unreadable\0")
            return False, False, False
        identity = (
            info.st_dev,
            info.st_ino,
            info.st_mode,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        )
        digest.update(repr(identity).encode("ascii"))
        digest.update(b"\0")
        if stat.S_ISLNK(info.st_mode):
            try:
                digest.update(os.fsencode(os.readlink(path)))
            except OSError:
                return True, False, True
            digest.update(b"\0")
            return True, True, True
        return True, True, False

    def _hash_tree(
        self,
        digest: Any,
        path: Path,
        label: bytes,
        *,
        detect_git_locks: bool = False,
    ) -> tuple[bool, bool, bool]:
        """Hash a non-following metadata inventory.

        Returns (complete, write_in_progress, unsafe_input). Missing optional
        roots are valid; unreadable directories or symlinks make the revision
        ineligible to bless a newly built cache.
        """

        observed, complete, unsafe_input = self._hash_identity(
            digest, label, path
        )
        if not observed:
            return complete, False, unsafe_input
        if unsafe_input:
            # Snapshot builders follow Markdown/config symlinks in several
            # places. Hashing only link text would miss changes to an external
            # target, so the live operator rejects this boundary entirely.
            return False, False, True
        try:
            info = path.lstat()
        except OSError:
            return False, False, False
        if not stat.S_ISDIR(info.st_mode):
            return complete, False, False
        try:
            with os.scandir(path) as iterator:
                entries = sorted(
                    iterator,
                    key=lambda entry: os.fsencode(entry.name),
                )
        except OSError:
            digest.update(b"scan-error\0")
            return False, False, False

        write_in_progress = False
        for entry in entries:
            entry_name = os.fsencode(entry.name)
            child_complete, child_lock, child_unsafe = self._hash_tree(
                digest,
                Path(entry.path),
                label + b"/" + entry_name,
                detect_git_locks=detect_git_locks,
            )
            complete = complete and child_complete
            write_in_progress = write_in_progress or child_lock
            unsafe_input = unsafe_input or child_unsafe
            if detect_git_locks and entry.name.endswith(".lock"):
                write_in_progress = True
        return complete, write_in_progress, unsafe_input

    @staticmethod
    def _porcelain_paths(output: bytes) -> list[bytes]:
        """Extract both sides of NUL-delimited porcelain v1 rename records."""

        records = output.split(b"\0")
        paths: list[bytes] = []
        index = 0
        while index < len(records):
            record = records[index]
            index += 1
            if not record:
                continue
            if len(record) < 3 or record[2:3] != b" ":
                # This can only be the second pathname of a malformed/partial
                # rename record. Hashing raw output still detects it, but it is
                # not safe to resolve as a repository path.
                continue
            status = record[:2]
            paths.append(record[3:])
            if b"R" in status or b"C" in status:
                if index < len(records) and records[index]:
                    paths.append(records[index])
                    index += 1
        return paths

    def _hash_git_state(self, digest: Any) -> tuple[bool, bool, bool]:
        git_dir = self._git_dir
        common_dir = self._git_common_dir
        if git_dir is None:
            digest.update(b"git:none\0")
            return True, False, False
        if common_dir is None:
            digest.update(b"git-common:unavailable\0")
            return False, False, False

        complete = True
        write_in_progress = False
        unsafe_input = False
        # Branch/HEAD, refs and the index are enough to observe commits,
        # checkouts, staging and branch switches without the heavyweight Git
        # subject collector used by release proofs.
        for name in (
            "HEAD",
            "ORIG_HEAD",
            "MERGE_HEAD",
            "CHERRY_PICK_HEAD",
            "index.lock",
            "HEAD.lock",
            "commondir",
            "config.worktree",
        ):
            observed, item_complete, item_unsafe = self._hash_identity(
                digest,
                b"git/" + name.encode("ascii"),
                git_dir / name,
            )
            complete = complete and item_complete
            unsafe_input = unsafe_input or item_unsafe
            if observed and name.endswith(".lock"):
                write_in_progress = True
        for name in (
            "packed-refs",
            "FETCH_HEAD",
            "config",
            "shallow",
            "packed-refs.lock",
            "config.lock",
            "shallow.lock",
        ):
            observed, item_complete, item_unsafe = self._hash_identity(
                digest,
                b"git-common/" + name.encode("ascii"),
                common_dir / name,
            )
            complete = complete and item_complete
            unsafe_input = unsafe_input or item_unsafe
            if observed and name.endswith(".lock"):
                write_in_progress = True
        for name in ("heads", "remotes"):
            tree_complete, tree_lock, tree_unsafe = self._hash_tree(
                digest,
                common_dir / "refs" / name,
                b"git-common/refs/" + name.encode("ascii"),
                detect_git_locks=True,
            )
            complete = complete and tree_complete
            write_in_progress = write_in_progress or tree_lock
            unsafe_input = unsafe_input or tree_unsafe

        try:
            process = subprocess.run(
                [
                    "git",
                    "status",
                    "--porcelain=v1",
                    "-z",
                    "--untracked-files=all",
                ],
                cwd=self.root,
                capture_output=True,
                check=False,
                env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            digest.update(b"git-status:unavailable\0")
            return False, write_in_progress, unsafe_input
        digest.update(b"git-status\0")
        digest.update(process.stdout)
        digest.update(b"\0")
        if process.returncode != 0:
            return False, write_in_progress, unsafe_input

        # `git status` may refresh index stat data on older Git versions. Hash
        # the index after that observation so one fingerprint never describes
        # the pre-refresh index alongside the post-refresh porcelain result.
        _observed, index_complete, index_unsafe = self._hash_identity(
            digest,
            b"git/index",
            git_dir / "index",
        )
        complete = complete and index_complete
        unsafe_input = unsafe_input or index_unsafe

        seen: set[bytes] = set()
        for raw_path in self._porcelain_paths(process.stdout):
            if not raw_path or raw_path in seen:
                continue
            seen.add(raw_path)
            decoded = os.fsdecode(raw_path)
            relative = Path(decoded)
            if relative.is_absolute() or ".." in relative.parts:
                digest.update(b"dirty-path:invalid\0")
                complete = False
                continue
            _observed, item_complete, _item_unsafe = self._hash_identity(
                digest,
                b"dirty/" + raw_path,
                self.root / relative,
            )
            complete = complete and item_complete
        return complete, write_in_progress, unsafe_input

    def _snapshot_input_roots(self) -> list[tuple[Path, bytes]]:
        paths = WikiPaths(self.root, self.config)
        inputs: list[tuple[Path, bytes]] = [
            (paths.memory_root, b"wiki/memory"),
            (self.root / ".wiki-viva" / "packs", b"wiki/installed-packs"),
            (paths.chunks, b"wiki/derived/chunks"),
            (paths.llm_cache, b"wiki/derived/llm-cache"),
            (paths.source_state, b"wiki/derived/source-state"),
            (paths.derived_root / "gate-receipts", b"wiki/derived/gate-receipts"),
            (paths.derived_root / "score-events.jsonl", b"wiki/derived/score-events"),
            (
                paths.derived_root / "score-events-mirror.jsonl",
                b"wiki/derived/score-events-mirror",
            ),
        ]
        overlays = str((self.config.templates or {}).get("overlays_root") or "").strip()
        if overlays:
            inputs.append((self.root / overlays, b"wiki/template-overlays"))
        try:
            with os.scandir(self.root) as iterator:
                root_entries = sorted(
                    iterator,
                    key=lambda entry: os.fsencode(entry.name),
                )
        except OSError:
            # A missing root will make every mandatory inventory incomplete;
            # this marker also prevents accidental equality with a valid read.
            return [*inputs, (self.root / "wiki.config.yaml", b"wiki/root-scan-error")]
        for entry in root_entries:
            lower = entry.name.lower()
            if lower.startswith("wiki") and lower.endswith((".yaml", ".yml")):
                inputs.append(
                    (
                        Path(entry.path),
                        b"wiki/config/" + os.fsencode(entry.name),
                    )
                )
        return inputs

    def _snapshot_source_revision(self) -> _SnapshotSourceRevision:
        digest = hashlib.sha256()
        complete, write_in_progress, unsafe_input = self._hash_git_state(digest)
        for path, label in self._snapshot_input_roots():
            item_complete, _item_lock, item_unsafe = self._hash_tree(
                digest, path, label
            )
            complete = complete and item_complete
            unsafe_input = unsafe_input or item_unsafe
        return _SnapshotSourceRevision(
            digest=digest.hexdigest(),
            complete=complete,
            write_in_progress=write_in_progress,
            unsafe_input=unsafe_input,
        )

    def _set_snapshot_last_result(self, value: str) -> None:
        with self._snapshot_health_lock:
            self._snapshot_last_result = value

    def snapshot_cache_health(self) -> dict[str, Any]:
        with self._snapshot_health_lock:
            last_result = self._snapshot_last_result
        return {
            "version": SNAPSHOT_EXTERNAL_FRESHNESS_VERSION,
            "checked_on_every_snapshot_read": True,
            "validation": "optimistic_source_revision_before_and_after_build",
            "revision_inputs": [
                "git_head_branch_and_refs",
                "git_index_identity",
                "git_dirty_set_and_path_identity",
                "wiki_memory_config_pack_and_derived_inputs",
            ],
            "file_identity": [
                "device",
                "inode",
                "mode",
                "size",
                "mtime_ns",
                "ctime_ns",
            ],
            "stable_build_attempts": self.SNAPSHOT_STABLE_BUILD_ATTEMPTS,
            "concurrent_read_coalescing": (
                "one_linearizable_revision_observation_per_overlapping_burst"
            ),
            "operator_boot_transport": "single_aggregate_without_temporal_graph",
            "configuration_policy": (
                "startup_pinned_change_requires_operator_restart"
            ),
            "symlink_policy": "snapshot_readable_inputs_fail_closed",
            "local_mutation_behavior": (
                "serve_prior_stable_or_503_until_commit_invalidation"
            ),
            "unstable_source_behavior": "serve_prior_stable_or_503",
            "fingerprint_or_paths_exposed": False,
            "last_result": last_result,
        }

    def snapshot_payloads(self) -> dict[str, dict[str, Any]]:
        request_started_ns = time.monotonic_ns()
        with self._snapshot_lock:
            now = time.monotonic()
            prior = self._snapshot_cache
            if self.mutation_in_progress_elsewhere():
                if prior is not None:
                    self._set_snapshot_last_result(
                        "served_prior_stable_during_local_mutation"
                    )
                    return prior.payloads
                self._set_snapshot_last_result(
                    "local_mutation_in_progress_no_prior_snapshot"
                )
                raise SnapshotSourceUnstableError
            # A parallel request that started before the previous observation
            # completed can linearize at that same observation. This keeps a
            # 25-file cockpit boot to one inventory instead of 25 serialized
            # Git/tree walks, while a later request always performs a new
            # comparison. Local invalidation clears `prior`, so it can never be
            # hidden by burst coalescing.
            if (
                prior is not None
                and self._snapshot_last_observation_finished_ns
                >= request_started_ns
            ):
                self._set_snapshot_last_result(
                    "cache_hit_coalesced_overlapping_revision"
                )
                return prior.payloads
            observed = self._snapshot_source_revision()
            if observed.unsafe_input:
                self._set_snapshot_last_result("unsafe_symlink_input_blocked")
                raise SnapshotSourceUnsafeError
            if (
                prior is not None
                and observed.complete
                and not observed.write_in_progress
                and observed.digest == prior.revision
                and now - prior.built_monotonic < self.SNAPSHOT_CACHE_TTL_S
            ):
                self._snapshot_last_observation_finished_ns = time.monotonic_ns()
                self._set_snapshot_last_result("cache_hit_stable_revision")
                return prior.payloads

            # CORS, paths, job storage and mutation policy are initialized from
            # one startup config. Reloading only the snapshot builder would
            # create a split-brain operator, while continuing with `self.config`
            # would bless stale semantics. Fail closed until a restart loads
            # the new configuration coherently across every subsystem.
            try:
                current_config = load_config(self.root)
            except Exception:  # noqa: BLE001 - malformed config fails closed
                self._set_snapshot_last_result(
                    "configuration_unreadable_restart_required"
                )
                raise SnapshotConfigurationChangedError from None
            if current_config != self.config:
                self._set_snapshot_last_result(
                    "configuration_changed_restart_required"
                )
                raise SnapshotConfigurationChangedError

            for attempt in range(self.SNAPSHOT_STABLE_BUILD_ATTEMPTS):
                before = observed if attempt == 0 else self._snapshot_source_revision()
                if before.unsafe_input:
                    self._set_snapshot_last_result(
                        "unsafe_symlink_input_blocked"
                    )
                    raise SnapshotSourceUnsafeError
                if not before.complete or before.write_in_progress:
                    continue
                try:
                    payloads = build_snapshot(
                        self.root,
                        self.config,
                        mode="local_operator",
                    )
                except Exception:
                    after_failure = self._snapshot_source_revision()
                    if after_failure.unsafe_input:
                        self._set_snapshot_last_result(
                            "unsafe_symlink_input_blocked"
                        )
                        raise SnapshotSourceUnsafeError from None
                    if (
                        not after_failure.complete
                        or after_failure.write_in_progress
                        or after_failure.digest != before.digest
                    ):
                        observed = after_failure
                        continue
                    raise
                after = self._snapshot_source_revision()
                if after.unsafe_input:
                    self._set_snapshot_last_result(
                        "unsafe_symlink_input_blocked"
                    )
                    raise SnapshotSourceUnsafeError
                if (
                    after.complete
                    and not after.write_in_progress
                    and after.digest == before.digest
                ):
                    self._snapshot_cache = _SnapshotCacheEntry(
                        built_monotonic=now,
                        revision=after.digest,
                        payloads=payloads,
                    )
                    self._snapshot_last_observation_finished_ns = (
                        time.monotonic_ns()
                    )
                    self._set_snapshot_last_result("rebuilt_stable_revision")
                    return payloads
                observed = after

            if prior is not None:
                self._snapshot_last_observation_finished_ns = time.monotonic_ns()
                self._set_snapshot_last_result(
                    "served_prior_stable_during_source_change"
                )
                return prior.payloads
            self._snapshot_last_observation_finished_ns = time.monotonic_ns()
            self._set_snapshot_last_result("source_unstable_no_prior_snapshot")
            raise SnapshotSourceUnstableError

    def cached_snapshot_id(self) -> str | None:
        """Return only the cached envelope id, never its source fingerprint."""

        with self._snapshot_lock:
            if self._snapshot_cache is None:
                return None
            value = self._snapshot_cache.payloads.get("manifest.json", {}).get(
                "snapshot_id"
            )
            return str(value) if value else None

    def invalidate_snapshot_cache(self) -> None:
        """Drop the cached snapshot after a mutating action (e.g. a gate run
        writes a receipt), so the very next refetch reflects reality instead of
        the prior stable revision — the UI must never show green rows under a
        red header."""
        with self._snapshot_lock:
            self._snapshot_cache = None
        self._set_snapshot_last_result("invalidated_after_local_mutation")


class CockpitRequestHandler(BaseHTTPRequestHandler):
    server: CockpitServer

    _attempt_key: str | None = None
    _replaying_attempt = False
    _mutation_owned = False

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _cors_origin(self) -> str | None:
        origin = (self.headers.get("Origin") or "").strip()
        if origin in self.server.cors_origins:
            return origin
        return None

    def _send_cors_headers(self) -> None:
        origin = self._cors_origin()
        if not origin:
            return
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header(
            "Access-Control-Allow-Headers",
            f"content-type, {OPERATOR_NONCE_HEADER.lower()}, {ATTEMPT_KEY_HEADER.lower()}, "
            f"{ADMIN_SESSION_HEADER.lower()}",
        )
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _send_json(self, payload: Any, *, status: HTTPStatus = HTTPStatus.OK) -> None:
        status_code = int(status)
        if self._attempt_key and not self._replaying_attempt and isinstance(payload, dict):
            payload = {**payload, "attempt_key": self._attempt_key, "replayed": False}
        # Prove the exact response is standards-compliant and replayable before
        # publishing either the mutation commit boundary or attempt receipt.
        # A future endpoint returning a set/Path/NaN must become one safe 500,
        # never a poisoned complete receipt followed by a dropped socket.
        body = json.dumps(
            payload,
            allow_nan=False,
            indent=2,
            sort_keys=True,
        ).encode("utf-8")
        if self._mutation_owned:
            # The operation and its replay receipt are complete. Publish the
            # cache commit boundary before any success/error bytes become
            # observable to the client; otherwise an immediate refetch can
            # race between wfile.write() and do_POST.finally and receive the
            # prior world after the mutation already reported success.
            self.server.invalidate_snapshot_cache()
            self.server.end_mutation()
            self._mutation_owned = False
        if self._attempt_key and not self._replaying_attempt and isinstance(payload, dict):
            # A replayable success is externally observable too. Publish it
            # only after the cache/mutation commit boundary above, otherwise a
            # concurrent retry can receive success while an immediate GET is
            # still forced onto the prior world.
            self.server.finish_attempt(self._attempt_key, status_code, payload)
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._send_cors_headers()
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, message: str, *, status: HTTPStatus) -> None:
        self._send_json({"ok": False, "error": message}, status=status)

    def _host_is_loopback(self) -> bool:
        raw = (self.headers.get("Host") or "").strip().lower()
        if raw.startswith("["):
            end = raw.find("]")
            host = raw[1:end] if end > 0 else raw
        else:
            host = raw.split(":", 1)[0]
        return host in LOOPBACK_HOSTS

    def _guard_host(self) -> bool:
        if self._host_is_loopback():
            return True
        self._send_error("operator host must be loopback", status=HTTPStatus.FORBIDDEN)
        return False

    def _guard_mutation_origin(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        if not origin or origin in self.server.cors_origins:
            return True
        # Built UI and API share this exact loopback origin. This does not
        # permit other local apps/ports or file:null origins to invoke writes.
        host = (self.headers.get("Host") or "").strip()
        parsed = urlparse(origin)
        try:
            bound_port = (parsed.port or 80) == self.server.server_address[1]
        except ValueError:
            bound_port = False
        if (self.server.frontend_dir is not None and self._host_is_loopback()
                and origin == f"http://{host}" and bound_port):
            return True
        self._send_error("operator origin is not allowlisted", status=HTTPStatus.FORBIDDEN)
        return False

    def do_OPTIONS(self) -> None:  # noqa: N802
        if not self._guard_host():
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        try:
            self._do_GET()
        except SnapshotSourceUnsafeError:
            self._send_json(
                {
                    "ok": False,
                    "error": "live snapshot input boundary is unsupported",
                    "error_code": "snapshot_source_symlink_blocked",
                    "retryable": False,
                },
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            )
        except SnapshotConfigurationChangedError:
            self._send_json(
                {
                    "ok": False,
                    "error": "wiki configuration changed; restart the local operator",
                    "error_code": "snapshot_configuration_restart_required",
                    "retryable": False,
                },
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            )
        except SnapshotSourceUnstableError:
            self._send_json(
                {
                    "ok": False,
                    "error": "live snapshot source is changing; retry",
                    "error_code": "snapshot_source_unstable",
                    "retryable": True,
                },
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            )

    def _serve_frontend(self, path: str) -> bool:
        """Serve only built public UI assets; never resolve repository paths."""
        frontend = self.server.frontend_dir
        if frontend is None or path.startswith("/api/"):
            return False
        if path == "/wiki-cockpit.config.json":
            self._send_json({"api_base": "/api", "snapshot_base": "/api/snapshot",
                             "mode": "local_operator", "language": self.server.config.language})
            return True
        route = path.removeprefix("/demo") if path == "/demo" or path.startswith("/demo/") else path
        spa_roots = ("/w", "/review", "/sources", "/health", "/pages")
        is_spa = (route in {"", "/", "/board", "/board/"}
                  or any(route == base or route.startswith(base + "/") for base in spa_roots)
                  or (path.startswith("/demo/") and route.split("/")[1] in {"world", "genesis"}))
        if is_spa:
            relative = "index.html"
        elif path.startswith(("/assets/", "/source-icons/", "/sample-snapshot/")) or path == "/favicon.svg":
            relative = path.lstrip("/")
        else:
            return False
        target = (frontend / relative).resolve()
        if not target.is_relative_to(frontend) or not target.is_file():
            self._send_error("UI asset not found", status=HTTPStatus.NOT_FOUND)
            return True
        body = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "frame-ancestors 'self' " + " ".join(self.server.frame_origins))
        self.end_headers()
        self.wfile.write(body)
        return True

    def _do_GET(self) -> None:
        if not self._guard_host():
            return
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if self._serve_frontend(path):
            return
        if path == "/api/coordination/protected-capability":
            token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
            session = self.server.admin_sessions.session_for_capabilities(token)
            binding = self.server.coordination_binding if session else None
            self._send_json(protected_capability(self.server.root, binding))
            return
        if path == "/api/runtime/observations":
            self._send_json(self.server.runtime_observations())
            return
        if path == "/api/health":
            self._send_json(
                {
                    "ok": True,
                    "repo": self.server.config.repo_id,
                    "snapshot_dir": self.server.snapshot_dir.relative_to(self.server.root).as_posix(),
                    "snapshot_publication": snapshot_publication_status(
                        self.server.root,
                        self.server.snapshot_dir,
                        repo_id=self.server.config.repo_id,
                    ),
                    "api_snapshot_serving": {
                        "source": "live_repository_build_cache",
                        "uses_published_snapshot_pointer": False,
                        "cache_ttl_seconds": self.server.SNAPSHOT_CACHE_TTL_S,
                        "external_freshness": self.server.snapshot_cache_health(),
                    },
                    "server_version": WEB_SERVER_VERSION,
                    "schema_capabilities": list(SCHEMA_CAPABILITIES),
                    # Non-sensitive admin handshake (god-mode plan §12.6): no
                    # token, code, role detail or policy — discovery only.
                    "admin": admin_health_summary(self.server.config),
                    "operator_security": {
                        "version": WEB_OPERATOR_SECURITY_VERSION,
                        "nonce_header": OPERATOR_NONCE_HEADER,
                        "nonce": self.server.operator_nonce,
                        "attempt_header": ATTEMPT_KEY_HEADER,
                        "max_body_bytes": MAX_REQUEST_BODY_BYTES,
                        "mutations": "post_only",
                        "browser_origin_default": "deny",
                        "hosted_ui_same_origin": self.server.frontend_dir is not None,
                        "cors_opt_in": "exact_loopback_allowlist",
                    },
                    "codex": probe_codex_for(self.server.config, binary=self.server.jobs.codex_cmd[0]),
                    "claude": probe_claude_for(self.server.config),
                }
            )
            return
        if path == "/api/admin/capabilities":
            # Read-only discovery (plan §12.1). Requesting it never authorizes
            # anything: grants appear only when the request carries a session
            # header that the in-memory store validates (touch-free — polling
            # never keeps an idle session alive). Anything else is locked (or
            # unavailable when the config disables admin).
            session_token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
            session, effect_state = self.server.admin_sessions.capability_snapshot(session_token)
            self._send_json(
                admin_capabilities_payload(self.server.config, session=session,
                    effect_state=effect_state)
            )
            return
        if path == "/api/admin/commands":
            # Command-bus catalog (plan §12.2). Like capability discovery, the
            # session token rides touch-free: browsing the catalog never keeps
            # an idle session alive and never grants anything.
            session_token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
            session = self.server.admin_sessions.session_for_capabilities(session_token)
            self._send_json(
                admin_commands_payload(self.server.config, session=session)
            )
            return
        if path.startswith("/api/admin/plans/"):
            # A materialized plan is session-scoped review material: only the
            # session that planned it may read it back.
            plan_id = path[len("/api/admin/plans/") :].strip("/")
            session_token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
            session = self.server.admin_sessions.session_for_capabilities(session_token)
            if session is None:
                self._send_json(
                    {"ok": False, "error_code": "admin_session_invalid"},
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            record = self.server.admin_plans.peek(plan_id)
            if record is None or record["session_id"] != str(session.get("session_id") or ""):
                self._send_error("unknown plan", status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(
                {
                    "ok": True,
                    "plan_id": record["plan_id"],
                    "plan_sha": record["plan_sha"],
                    "status": record["status"],
                    "plan": record["content"],
                }
            )
            return
        if path == "/api/codex/capability":
            self._send_json(probe_codex_for(self.server.config, binary=self.server.jobs.codex_cmd[0]))
            return
        if path == "/api/agents/capability":
            claude_block = getattr(self.server.config, "claude", {}) or {}
            codex_binary = self.server.jobs.codex_cmd[0]
            claude_binary = str(claude_block.get("binary") or "claude")
            with ThreadPoolExecutor(max_workers=4) as pool:
                codex_future = pool.submit(probe_codex_for, self.server.config, binary=codex_binary)
                claude_future = pool.submit(probe_claude_for, self.server.config)
                codex = codex_future.result()
                claude = claude_future.result()
                codex_connectors = pool.submit(list_agent_connectors, "codex", binary=codex_binary) if codex.get("enabled") else None
                claude_connectors = pool.submit(list_agent_connectors, "claude", binary=claude_binary) if claude.get("enabled") else None
                codex["connectors"] = codex_connectors.result() if codex_connectors else []
                claude["connectors"] = claude_connectors.result() if claude_connectors else []
            self._send_json({
                "ok": True,
                "agents": {
                    "codex": codex,
                    "claude": claude,
                },
            })
            return
        if path == "/api/diff/file":
            file_path = (parse_qs(parsed.query).get("path") or [""])[0]
            result = file_diff(self.server.root, self.server.config, file_path)
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        if path == "/api/briefs":
            store = BriefStore(self.server.root, self.server.config)
            self._send_json({"ok": True, "briefs": store.list()})
            return
        if path.startswith("/api/briefs/"):
            brief_id = path[len("/api/briefs/") :].strip("/")
            record = BriefStore(self.server.root, self.server.config).get(brief_id)
            if record is None:
                self._send_error("unknown brief", status=HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True, **record})
            return
        if path == "/api/codex/jobs":
            self._send_json({"ok": True, "jobs": self.server.jobs.list()})
            return
        if path.startswith("/api/codex/jobs/"):
            rest = path[len("/api/codex/jobs/") :].strip("/")
            if rest.endswith("/log"):
                job_id = rest[: -len("/log")].strip("/")
                if self.server.jobs.get(job_id) is None:
                    self._send_error("unknown job", status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"ok": True, "job_id": job_id, "log": self.server.jobs.read_log(job_id)})
                return
            record = self.server.jobs.get(rest)
            if record is None:
                self._send_error("unknown job", status=HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True, **record})
            return
        if path == "/api/sources":
            # Friendlier alias for the rich source read model (also served raw
            # at /api/snapshot/source_entities.json).
            self._send_json(self.server.snapshot_payloads().get("source_entities.json") or {"sources": []})
            return
        if path.startswith("/api/sources/") and path.endswith("/operations"):
            source_id = path[len("/api/sources/") : -len("/operations")].strip("/")
            records = list_source_operation_receipts(self.server.root, self.server.config, source_id)
            self._send_json({"ok": True, "source_id": source_id, "receipts": records})
            return
        if path == "/api/snapshot":
            self._send_json(self.server.snapshot_payloads())
            return
        if path == "/api/actions/create":
            self._send_json({"ok": True, "contexts": list(dict.fromkeys([
                self.server.config.default_context, *self.server.config.contexts])),
                "default_context": self.server.config.default_context})
            return
        if path == "/api/coordination" or path.startswith("/api/coordination/profiles/"):
            try:
                if path == "/api/coordination":
                    payload = coordination_index(self.server.root, self.server.snapshot_payloads())
                else:
                    payload = profile_packet_migration()
                self._send_json(payload)
            except (CoordinationError, OSError) as exc:
                self._send_error(str(exc), status=HTTPStatus.CONFLICT)
            return
        if path == "/api/snapshot/boot":
            # One coherent transport for the cockpit's initial world. Temporal
            # history remains lazy because it can be hundreds of kilobytes and
            # has its own revision-bound endpoint/read contract.
            payloads = dict(self.server.snapshot_payloads())
            payloads.pop("temporal_graph.json", None)
            self._send_json(payloads)
            return
        if path == "/api/snapshot/write":
            self._send_error("snapshot writes are POST-only", status=HTTPStatus.METHOD_NOT_ALLOWED)
            return
        if path.startswith("/api/snapshot/"):
            name = path.rsplit("/", 1)[-1]
            payload = self.server.snapshot_payloads().get(name)
            if payload is None:
                self._send_error("unknown snapshot file", status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(payload)
            return
        if path.startswith("/api/pages/") and path.endswith("/content"):
            page_id = path[len("/api/pages/") : -len("/content")].strip("/")
            if not page_id:
                self._send_error("missing page id", status=HTTPStatus.BAD_REQUEST)
                return
            expected_snapshot_id = str(
                (parse_qs(parsed.query).get("snapshot_id") or [""])[0]
            ).strip()
            if len(expected_snapshot_id) > 512:
                self._send_error(
                    "snapshot_id query exceeds operator limit",
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            prior_snapshot_id = self.server.cached_snapshot_id()
            snapshot = self.server.snapshot_payloads()
            current_snapshot_id = str(
                snapshot.get("manifest.json", {}).get("snapshot_id") or ""
            )
            if (
                expected_snapshot_id
                and current_snapshot_id != expected_snapshot_id
            ):
                self._send_json(
                    {
                        "ok": False,
                        "error": "page changed since snapshot; refresh required",
                        "error_code": "snapshot_revision_mismatch",
                        "page_id": page_id,
                        "snapshot_id": current_snapshot_id,
                        "expected_snapshot_id": expected_snapshot_id,
                    },
                    status=HTTPStatus.CONFLICT,
                )
                return
            if (
                prior_snapshot_id
                and current_snapshot_id
                and current_snapshot_id != prior_snapshot_id
            ):
                # The caller may still render revision A. Tell it to refetch
                # the world before content from freshly observed revision B can
                # enter the reader; the stable B cache stays ready for that
                # refetch.
                self._send_json(
                    {
                        "ok": False,
                        "error": "page changed since snapshot; refresh required",
                        "error_code": "snapshot_revision_mismatch",
                        "page_id": page_id,
                        "snapshot_id": prior_snapshot_id,
                    },
                    status=HTTPStatus.CONFLICT,
                )
                return
            result = build_page_content(
                self.server.root,
                self.server.config,
                page_id,
                snapshot,
                include_information=True,
            )
            if result.get("error_code") in {
                "snapshot_content_hash_missing",
                "snapshot_revision_mismatch",
            }:
                # The next world fetch must obtain the same revision that the
                # reader will use.  This response remains a conflict so the
                # currently rendered old world can never accept newer content.
                self.server.invalidate_snapshot_cache()
                status = HTTPStatus.CONFLICT
            else:
                status = HTTPStatus.OK if result.get("ok") else HTTPStatus.NOT_FOUND
            self._send_json(
                result,
                status=status,
            )
            return
        self._send_error("not found", status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        """Close every claimed attempt and invalidate only after dispatch.

        Invalidating before the mutation let a concurrent GET rebuild and
        cache the old world while the write was still running. The post-action
        ``finally`` is the commit boundary for every synchronous endpoint. An
        unexpected exception is converted to one sanitized, replayable receipt
        instead of dropping the socket with the attempt stuck ``in_flight``.
        """

        self._attempt_key = None
        self._replaying_attempt = False
        self._mutation_owned = False
        try:
            self._do_POST()
        except _AdminEffectRefused as exc:
            if self._mutation_owned:
                self.server.end_mutation()
                self._mutation_owned = False
            self._send_json(exc.result, status=self._admin_command_status(exc.result))
        except Exception:  # noqa: BLE001 - operator boundary must fail closed
            key = self._attempt_key
            safe_payload: dict[str, Any] = {
                "ok": False,
                "error": "operator request failed",
                "error_code": "internal_operator_error",
            }
            if key and self._replaying_attempt:
                # A replay receipt was already complete; never rewrite it.
                self._attempt_key = None
            try:
                self._send_json(
                    safe_payload, status=HTTPStatus.INTERNAL_SERVER_ERROR
                )
            except (BrokenPipeError, ConnectionError, OSError):
                pass
        finally:
            if self._mutation_owned:
                self.server.invalidate_snapshot_cache()
                self.server.end_mutation()
                self._mutation_owned = False

    def _do_POST(self) -> None:
        if not self._guard_host() or not self._guard_mutation_origin():
            return
        parsed = urlparse(self.path)
        supplied_nonce = self.headers.get(OPERATOR_NONCE_HEADER) or ""
        if not supplied_nonce or not secrets.compare_digest(supplied_nonce, self.server.operator_nonce):
            self._send_error("missing or invalid operator nonce", status=HTTPStatus.FORBIDDEN)
            return
        attempt_key = (self.headers.get(ATTEMPT_KEY_HEADER) or "").strip()
        if not ATTEMPT_KEY_RE.fullmatch(attempt_key):
            self._send_error("missing or invalid attempt key", status=HTTPStatus.BAD_REQUEST)
            return
        content_type = (self.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._send_error("content-type must be application/json", status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        try:
            length = int(self.headers.get("content-length") or "0")
        except ValueError:
            self._send_error("invalid content-length", status=HTTPStatus.BAD_REQUEST)
            return
        if length < 0 or length > MAX_REQUEST_BODY_BYTES:
            self._send_error("request body exceeds operator limit", status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        try:
            raw_payload = self.rfile.read(length).decode("utf-8") or "{}"
            loader = strict_json_loads if parsed.path in {"/api/coordination/protected/packet", "/api/coordination/protected/preflight"} else json.loads
            payload = loader(raw_payload)
        except (ValueError, UnicodeDecodeError):
            self._send_error("invalid JSON", status=HTTPStatus.BAD_REQUEST)
            return
        # These bounded reads bypass the attempt receipt store: a replay must
        # never expose an earlier packet after the session or policy expires.
        if parsed.path in {"/api/coordination/protected/packet", "/api/coordination/protected/preflight"}:
            self._handle_protected_coordination(parsed.path, payload)
            return
        payload_sha256 = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).hexdigest()
        claim, receipt = self.server.claim_attempt(attempt_key, parsed.path, payload_sha256)
        if claim == "conflict":
            self._send_error("attempt key was already used for different input", status=HTTPStatus.CONFLICT)
            return
        if claim == "in_flight":
            self._send_error("attempt is already in progress", status=HTTPStatus.CONFLICT)
            return
        if claim == "capacity":
            self._send_json(
                {
                    "ok": False,
                    "error": "operator attempt capacity is fully in use",
                    "error_code": "attempt_capacity_exhausted",
                    "retryable": True,
                },
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            )
            return
        if claim == "replay" and receipt is not None:
            replay_payload = receipt.get("payload")
            if isinstance(replay_payload, dict):
                replay_payload = {**replay_payload, "attempt_key": attempt_key, "replayed": True}
            self._replaying_attempt = True
            self._send_json(replay_payload, status=HTTPStatus(int(receipt["status"])))
            return
        self._attempt_key = attempt_key
        if parsed.path.startswith("/api/admin/session/"):
            # Admin session endpoints (god-mode plan §12.1, §13) run BEHIND
            # the full operator-security contract above (loopback host,
            # origin allowlist, nonce, attempt key, bounded JSON body) — the
            # session header composes with that flow, it never replaces it
            # (threat 13). They mutate only the in-memory session store,
            # never the wiki working tree, so they intentionally skip the
            # mutation gate and snapshot-cache invalidation: renewing a
            # session must not force a multi-minute world rebuild.
            self._handle_admin_session_post(parsed.path, payload)
            return
        if parsed.path in {"/api/admin/commands/plan", "/api/admin/commands/execute"}:
            # Command bus (plan §11, §12.2): same operator-security v2 contract
            # as every mutation, session header composed on top. Planning is a
            # pure read (it materializes a description); execution takes the
            # mutation gate only when the reviewed plan actually writes — the
            # handler owns that decision per plan.
            self._handle_admin_command_post(parsed.path, payload)
            return
        capabilities = {
            "/api/snapshot/write": ("snapshot.rebuild",),
            "/api/intake/copy": ("sources.execute",),
            "/api/ingestion/run": ("sources.execute", "git.propose"),
            "/api/source-groups/apply": ("sources.execute", "git.propose"),
        }.get(parsed.path)
        if parsed.path.startswith("/api/sources/"):
            if parsed.path.endswith(("/operations/apply", "/operations/refresh-run")):
                capabilities = ("sources.execute", "git.propose")
            elif parsed.path.endswith("/operations/refresh-preview"):
                capabilities = ("sources.plan",)
        call = partial(self._dispatch_content_post, parsed, payload)
        if capabilities:
            self._authorized_effect(capabilities, call)
        else:
            call()

    def _handle_protected_coordination(self, path: str, payload: Any) -> None:
        def prepare():
            function = protected_packet if path.endswith("/packet") else protected_preflight
            return function(self.server.root, self.server.coordination_binding, payload)
        try:
            response = self._authorized_effect(("system.inspect",), prepare)
        except _AdminEffectRefused:
            error = ProtectedCoordinationError("coordination_session_required")
            self._send_json(blocker_response(error), status=HTTPStatus.FORBIDDEN)
            return
        except ProtectedCoordinationError as error:
            status = HTTPStatus.FORBIDDEN if error.status == "denied" else HTTPStatus.CONFLICT
            self._send_json(blocker_response(error), status=status)
            return
        self._send_json(response)

    def _dispatch_content_post(self, parsed, payload: dict[str, Any]) -> None:
        self.server.begin_mutation()
        self._mutation_owned = True
        if parsed.path == "/api/snapshot/write":
            written = write_snapshot(
                self.server.root,
                self.server.snapshot_dir,
                self.server.config,
                clean=True,
                mode="local_operator",
            )
            recovery_paths = []
            for recovery in getattr(written, "recovery_paths", ()):
                try:
                    recovery_paths.append(
                        Path(recovery).relative_to(self.server.root).as_posix()
                    )
                except ValueError:
                    recovery_paths.append("contained-recovery-path-unavailable")
            self._send_json(
                {
                    "ok": True,
                    "committed": bool(getattr(written, "committed", True)),
                    "publication": (
                        "immutable_revision_pointer"
                        if hasattr(written, "active_revision")
                        else "flat_build"
                    ),
                    "snapshot_id": getattr(written, "snapshot_id", None),
                    "active_revision": getattr(written, "active_revision", None),
                    "cleanup_warnings": list(
                        getattr(written, "cleanup_warnings", ())
                    ),
                    "recovery_paths": recovery_paths,
                    "files": sorted(written),
                }
            )
            return
        if parsed.path == "/api/briefs" or parsed.path.startswith("/api/briefs/"):
            self._authorized_effect(("git.propose",), partial(self._handle_briefs_post, parsed.path, payload))
            return
        if parsed.path == "/api/codex/jobs" or parsed.path.startswith("/api/codex/jobs/"):
            self._authorized_effect(("agents.execute", "git.propose"), partial(self._handle_codex_post, parsed.path, payload))
            return
        if parsed.path == "/api/gates/run":
            gate_id = str(payload.get("gate_id") or "")
            result = self._authorized_effect(("gates.run",), partial(run_gate, self.server.root, self.server.config, gate_id))
            # A gate that ran may fail with 200; unavailable or unknown gates return 400.
            self._send_json(result, status=HTTPStatus.BAD_REQUEST if result.get("error") else HTTPStatus.OK)
            return
        if parsed.path == "/api/actions/create":
            from wiki_core.page_creation import create_action_page
            allowed = {"title", "context", "next_action", "body", "owner_kind", "owner_ref"}
            if not isinstance(payload, dict) or set(payload) - allowed:
                self._send_json({"ok": False, "error_code": "invalid_action_creation"}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                result = self._authorized_effect(("git.propose",), partial(create_action_page, self.server.root, **payload))
            except ActionTransitionError as exc:
                self._send_json(exc.to_dict(), status=HTTPStatus.CONFLICT if exc.code == "action_already_exists" else HTTPStatus.BAD_REQUEST)
                return
            except (TypeError, ValueError, OSError):
                self._send_json({"ok": False, "error_code": "action_creation_failed"}, status=HTTPStatus.BAD_REQUEST)
                return
            self.server.invalidate_snapshot_cache()
            self._send_json(result, status=HTTPStatus.CREATED)
            return
        if parsed.path == "/api/actions/transition":
            page_ref = str(payload.get("page_ref") or "").strip()
            next_state = str(payload.get("next_state") or "").strip()
            expected_sha256 = str(payload.get("expected_sha256") or "").strip()
            if not page_ref or not next_state or not expected_sha256:
                self._send_error(
                    "page_ref, next_state and expected_sha256 are required",
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if Path(page_ref).is_absolute():
                self._send_error(
                    "page_ref must be repository-relative",
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            dialogue_event = payload.get("dialogue_event")
            if dialogue_event is not None:
                try:
                    from wiki_core.coordination import validate_dialogue_route
                    validate_dialogue_route(self.server.root, page_ref, dialogue_event)
                except CoordinationError as exc:
                    self._send_error(str(exc), status=HTTPStatus.CONFLICT)
                    return
            try:
                receipt = self._authorized_effect(("git.propose",), partial(transition_action_page,
                    self.server.root,
                    page_ref,
                    next_state,
                    reason=(
                        str(payload["reason"])
                        if payload.get("reason") is not None
                        else None
                    ),
                    next_action=(
                        str(payload["next_action"])
                        if payload.get("next_action") is not None
                        else None
                    ),
                    blocked_by=(
                        payload["blocked_by"]
                        if payload.get("blocked_by") is not None
                        else None
                    ),
                    blocker_reason=(
                        str(payload["blocker_reason"])
                        if payload.get("blocker_reason") is not None
                        else None
                    ),
                    completion_receipt=(
                        str(payload["completion_receipt"])
                        if payload.get("completion_receipt") is not None
                        else None
                    ),
                    cancellation_receipt=(
                        str(payload["cancellation_receipt"])
                        if payload.get("cancellation_receipt") is not None
                        else None
                    ),
                    priority=payload.get("priority"),
                    dialogue_event=dialogue_event,
                    dialogue_actor="operator",
                    page_edit=payload.get("page_edit"),
                    expected_sha256=expected_sha256,
                ))
            except ActionTransitionError as exc:
                if exc.code in {
                    "invalid_transition",
                    "stale_action_revision",
                    "immutable_receipt_conflict",
                }:
                    status = HTTPStatus.CONFLICT
                elif exc.code == "action_not_found":
                    status = HTTPStatus.NOT_FOUND
                elif exc.code in {
                    "action_lock_backend_unavailable",
                    "action_lock_failed",
                    "action_read_failed",
                    "action_write_failed",
                }:
                    status = HTTPStatus.SERVICE_UNAVAILABLE
                else:
                    status = HTTPStatus.BAD_REQUEST
                self._send_json(exc.to_dict(), status=status)
                return
            self.server.invalidate_snapshot_cache()
            response = receipt.to_dict()
            if dialogue_event and dialogue_event.get("kind") == "answer" and receipt.changed:
                try:
                    from wiki_core.answer_observation import observe_canonical_answer
                    response["answer_observation"] = observe_canonical_answer(
                        self.server.root, page_ref, dialogue_event["event_id"], receipt.to_dict(),
                        active_policy_sha256=self.server.answer_observer_policy_sha256)
                    # The route knows the write committed even if a later
                    # capture cannot prove current delivery/canonical scope.
                    response["answer_observation"]["answer_committed"] = True
                except Exception:
                    # This boundary is post-commit. An optional consumer must
                    # never replace the successful write receipt with HTTP500.
                    response["answer_observation"] = {
                        "status": "unknown", "answer_committed": True,
                        "event_id": dialogue_event["event_id"],
                        "error": "observer_unavailable", "model_started_by_wiki": False,
                        "authority_created": False}
            self._send_json(response)
            return
        if parsed.path == "/api/intake/copy":
            result = intake_copy(
                self.server.root,
                self.server.config,
                str(payload.get("source_path") or ""),
                str(payload.get("context") or ""),
            )
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        if parsed.path.startswith("/api/sources/") and parsed.path.endswith("/brief"):
            # Anchored BEFORE the allowlist so it does not fall through to the
            # /api/sources/triage handler. Composes an ingestion brief spec from
            # the source's recipe + stale streams (no side effects).
            from wiki_core.web.sources import compose_source_brief_spec

            source_id = parsed.path[len("/api/sources/") : -len("/brief")].strip("/")
            try:
                result = compose_source_brief_spec(self.server.root, self.server.config, source_id)
            except Exception:  # a malformed hand-authored recipe must not leak into a response
                self._send_json(
                    {
                        "ok": False,
                        "error": "source_brief_compose_failed",
                        "error_code": "source_brief_compose_failed",
                    },
                    status=HTTPStatus.OK,
                )
                return
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.NOT_FOUND)
            return
        if parsed.path.startswith("/api/sources/") and (
            parsed.path.endswith("/operations/preview")
            or parsed.path.endswith("/operations/apply")
            or parsed.path.endswith("/operations/refresh-preview")
            or parsed.path.endswith("/operations/refresh-run")
        ):
            suffix = next(
                item for item in (
                    "/operations/refresh-preview",
                    "/operations/refresh-run",
                    "/operations/preview",
                    "/operations/apply",
                ) if parsed.path.endswith(item)
            )
            source_id = parsed.path[len("/api/sources/") : -len(suffix)].strip("/")
            stream_id = str(payload.get("stream_id") or "").strip()
            is_refresh = suffix.startswith("/operations/refresh-")
            if not source_id or (not is_refresh and not stream_id):
                self._send_error(
                    "source_id is required" if is_refresh else "source_id and stream_id are required",
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if is_refresh:
                stream_id = "__source__"
            try:
                if suffix == "/operations/preview":
                    result = preview_source_operation(
                        self.server.root, self.server.config, source_id, stream_id, payload.get("updates")
                    )
                elif suffix == "/operations/apply":
                    result = apply_source_operation(
                        self.server.root,
                        self.server.config,
                        source_id,
                        stream_id,
                        payload.get("updates"),
                        str(payload.get("preview_token") or ""),
                    )
                elif suffix == "/operations/refresh-preview":
                    result = preview_source_refresh(
                        self.server.root,
                        self.server.config,
                        source_id,
                        stream_id,
                        str(payload.get("raw_path") or ""),
                    )
                else:
                    result = run_source_refresh(
                        self.server.root,
                        self.server.config,
                        source_id,
                        stream_id,
                        str(payload.get("raw_path") or ""),
                        str(payload.get("preview_token") or ""),
                        payload.get("selected_external_ids"),
                    )
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        if parsed.path in {"/api/source-groups/preview", "/api/source-groups/apply"}:
            from wiki_core.web.sources import build_sources_payload

            sources = build_sources_payload(self.server.root, self.server.config).get("sources") or []
            try:
                if parsed.path.endswith("/preview"):
                    result = preview_source_groups_operation(
                        self.server.root, self.server.config, payload.get("groups"), sources
                    )
                else:
                    result = apply_source_groups_operation(
                        self.server.root,
                        self.server.config,
                        payload.get("groups"),
                        sources,
                        str(payload.get("preview_token") or ""),
                    )
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(result)
            return
        if parsed.path not in {
            "/api/actions/run",
            "/api/git/workflow",
            "/api/sources/triage",
            "/api/ingestion/plan",
            "/api/ingestion/run",
        }:
            self._send_error("not found", status=HTTPStatus.NOT_FOUND)
            return
        if parsed.path == "/api/actions/run":
            action_id = str(payload.get("action_id") or "")
            if not action_id:
                self._send_error("missing action_id", status=HTTPStatus.BAD_REQUEST)
                return
            dry_run_raw = payload.get("dry_run")
            dry_run = None if dry_run_raw is None else bool(dry_run_raw)
            result = self._authorized_effect(("gates.run", "git.propose"), partial(
                run_action, self.server.root, self.server.config, action_id, dry_run=dry_run))
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        if parsed.path == "/api/git/workflow":
            operation = str(payload.get("operation") or "")
            if not operation:
                self._send_error("missing operation", status=HTTPStatus.BAD_REQUEST)
                return
            dry_run = bool(payload.get("dry_run", True))
            capabilities = {
                "list_proposals": "git.inspect",
                "start_proposal": "git.propose", "switch_proposal": "git.propose",
                "stage_paths": "git.propose", "commit_proposal": "git.propose",
                "prepare_contribution": "git.propose", "reconcile_contribution": "git.publish",
                "publish_proposal": "git.publish", "open_draft_pr": "git.publish",
                "update_draft_pr": "git.publish", "sync_main": "git.publish",
                "publish_contribution": "git.publish", "integrate_contribution": "git.publish",
            }
            capability = capabilities.get(operation)
            if capability is None:
                self._send_json({"ok": False, "error_code": "admin_unknown_command", "error": "unknown Git workflow"}, status=HTTPStatus.BAD_REQUEST)
                return
            call = partial(run_git_workflow, self.server.root, self.server.config, operation, payload, dry_run=dry_run)
            if operation in {"prepare_contribution", "publish_contribution", "integrate_contribution"}:
                def unsupported_port_effect():
                    raise _AdminEffectRefused({"ok": False, "error_code": "admin_plan_required",
                        "error": "Use the revocable normal-proposal adapter; this synchronous route cannot guard every contribution effect."})
                call = unsupported_port_effect
            elif operation in {"publish_proposal", "open_draft_pr", "update_draft_pr"} and not dry_run:
                from wiki_core.web.normal_proposal import publish_proposal
                def fixed_publication():
                    manager = self.server.admin_sessions
                    token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
                    session = manager.validate(token)
                    if not session.get("ok"):
                        raise _AdminEffectRefused(session)
                    try:
                        return publish_proposal(self.server.root, self.server.config,
                            expected_head=str(payload.get("expected_head") or ""), operation=operation,
                            payload={key: payload[key] for key in ("title", "body") if key in payload},
                            manager=manager, token=token, session_id=session["session_id"])
                    except ValueError as exc:
                        raise _AdminEffectRefused({"ok": False, "error_code": "admin_plan_stale",
                            "error": "Refresh and review the current proposal head before publication."}) from exc
                call = fixed_publication
            # Listing proposals is read-only; it is not a nonce-only write path.
            result = call() if operation == "list_proposals" else self._authorized_effect((capability,), call)
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        if parsed.path in {"/api/ingestion/plan", "/api/ingestion/run"}:
            source = str(payload.get("source") or "")
            context = None if payload.get("context") is None else str(payload.get("context"))
            if not source:
                self._send_error("missing source", status=HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/ingestion/plan":
                result = build_ingestion_plan(self.server.root, self.server.config, source, context=context, snapshot=self.server.snapshot_payloads())
                self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
                return
            step_id = str(payload.get("step_id") or "")
            if not step_id:
                self._send_error("missing step_id", status=HTTPStatus.BAD_REQUEST)
                return
            dry_run = bool(payload.get("dry_run", True))
            result = run_ingestion_step(
                self.server.root,
                self.server.config,
                source,
                context or self.server.config.default_context,
                step_id,
                dry_run=dry_run,
            )
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        source = str(payload.get("source") or "")
        context = None if payload.get("context") is None else str(payload.get("context"))
        result = triage_source(self.server.root, self.server.config, source, context=context)
        self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)

    @staticmethod
    def _admin_session_status(result: dict[str, Any]) -> HTTPStatus:
        if result.get("ok"):
            return HTTPStatus.OK
        if result.get("error_code") == "admin_rate_limited":
            return HTTPStatus.TOO_MANY_REQUESTS
        if result.get("error_code") in {"admin_revocation_pending", "admin_effect_outcome_uncertain"}:
            return HTTPStatus.CONFLICT
        return HTTPStatus.FORBIDDEN

    def _audit_session_event(
        self, command_id: str, result: dict[str, Any], summary: str
    ) -> None:
        """Record one session lifecycle event (plan §18).

        Only whitelisted description fields are handed to the audit writer:
        the unlock code and session token can never reach it from here, and
        the writer redacts defensively on top (§18.3).
        """

        session = result.get("session")
        session = session if isinstance(session, dict) else {}
        append_admin_audit_event(
            self.server.root,
            self.server.config,
            {
                "actor": {"id": "local-owner", "adapter": "local_startup_code"},
                "session_id": session.get("session_id") or result.get("session_id"),
                "command_id": command_id,
                "capabilities_checked": ["session.manage"],
                "risk_level": "read",
                "result": "success" if result.get("ok") else "failure",
                "output_summary": summary,
            },
        )

    def _handle_admin_session_post(self, path: str, payload: dict[str, Any]) -> None:
        manager = self.server.admin_sessions
        action = path[len("/api/admin/session/") :].strip("/")
        if action == "challenge":
            # Challenges are inert nonces; issuing one is not an auditable
            # authorization event and carries no secret.
            result = manager.issue_challenge()
            self._send_json(result, status=self._admin_session_status(result))
            return
        if action == "unlock":
            result = manager.unlock(
                code=str(payload.get("code") or ""),
                challenge=str(payload.get("challenge") or ""),
            )
            self._audit_session_event(
                "session.unlock",
                result,
                "session unlocked; startup code consumed"
                if result.get("ok")
                else f"unlock rejected ({result.get('error_code')})",
            )
            self._send_json(result, status=self._admin_session_status(result))
            return
        if action in {"renew", "lock"}:
            token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
            if action == "renew":
                result = manager.renew(token)
                summary = (
                    "session renewed; token rotated"
                    if result.get("ok")
                    else f"renew rejected ({result.get('error_code')})"
                )
            else:
                result = manager.lock(token)
                summary = (
                    "session locked by operator"
                    if result.get("ok")
                    else "session revocation pending; admitted effects have not finished"
                    if result.get("error_code") == "admin_revocation_pending"
                    else f"lock rejected ({result.get('error_code')})"
                )
            self._audit_session_event(f"session.{action}", result, summary)
            self._send_json(result, status=self._admin_session_status(result))
            return
        self._send_error("not found", status=HTTPStatus.NOT_FOUND)

    # Typed refusal -> HTTP status for the command bus. Anything conflicting
    # with reviewed state (stale, tampered sha, consumed plan, busy checkout)
    # is a 409: the cure is a replan, not a retry of the same bytes.
    _ADMIN_COMMAND_STATUS = {
        "admin_unknown_command": HTTPStatus.BAD_REQUEST,
        "admin_invalid_params": HTTPStatus.BAD_REQUEST,
        "admin_confirmation_required": HTTPStatus.BAD_REQUEST,
        "admin_confirmation_mismatch": HTTPStatus.BAD_REQUEST,
        "admin_capability_denied": HTTPStatus.FORBIDDEN,
        "admin_session_invalid": HTTPStatus.FORBIDDEN,
        "admin_session_expired": HTTPStatus.FORBIDDEN,
        "admin_revocation_pending": HTTPStatus.CONFLICT,
        "admin_effect_outcome_uncertain": HTTPStatus.CONFLICT,
        "admin_disabled": HTTPStatus.FORBIDDEN,
        "admin_rate_limited": HTTPStatus.TOO_MANY_REQUESTS,
        "admin_plan_not_found": HTTPStatus.NOT_FOUND,
        "admin_plan_sha_mismatch": HTTPStatus.CONFLICT,
        "admin_plan_stale": HTTPStatus.CONFLICT,
        "admin_plan_required": HTTPStatus.CONFLICT,
        "admin_plan_already_executed": HTTPStatus.CONFLICT,
        "admin_checkout_busy": HTTPStatus.CONFLICT,
        "admin_command_failed": HTTPStatus.BAD_REQUEST,
    }

    def _admin_command_status(self, result: dict[str, Any]) -> HTTPStatus:
        if result.get("ok"):
            return HTTPStatus.OK
        code = str(result.get("error_code") or "")
        return self._ADMIN_COMMAND_STATUS.get(code, HTTPStatus.BAD_REQUEST)

    def _audit_command_event(
        self,
        command_id: str,
        result: dict[str, Any],
        *,
        stage: str,
        plan_id: str | None,
        plan_sha: str | None,
        capabilities: list[str],
        risk_level: str,
        session_id: str | None,
        content: dict[str, Any] | None = None,
    ) -> None:
        """One audit event per bus interaction, linked to its plan (§11.4).

        Whitelisted fields only — outputs were already redacted by the plan
        engine, and the audit writer redacts defensively on top (§18.3).
        """

        summary = (
            f"{stage} ok"
            if result.get("ok")
            else f"{stage} refused ({result.get('error_code') or 'failure'})"
        )
        undo = result.get("undo")
        append_admin_audit_event(
            self.server.root,
            self.server.config,
            {
                "actor": {"id": "local-owner", "adapter": "local_startup_code"},
                "session_id": session_id,
                "command_id": command_id,
                "capabilities_checked": capabilities,
                "risk_level": risk_level,
                "plan_id": plan_id,
                "plan_sha": plan_sha,
                "result": "success" if result.get("ok") else "failure",
                "affected_paths": list(result.get("affected_paths") or ()),
                "branch": result.get("branch"),
                "output_summary": summary,
                "undo": undo if isinstance(undo, dict) else None,
            },
        )

    def _authorized_effect(self, capabilities: tuple[str, ...], effect):
        """The synchronous proposal routes share the live native authority.

        This is not an ACL for arbitrary host code or asynchronous jobs.
        No request can supply this callable or select a different dispatcher.
        """
        manager = self.server.admin_sessions
        token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
        with CHECKOUT_LOCK:
            if not manager.enabled:
                raise _AdminEffectRefused({"ok": False, "error_code": "admin_disabled"})
            session = manager.validate(token)
            if not session.get("ok"):
                raise _AdminEffectRefused(session)
            admitted = manager.execute_current(token, session["session_id"], capabilities, effect)
            if not admitted.get("ok"):
                raise _AdminEffectRefused(admitted)
            return admitted["result"]

    def _handle_admin_command_post(self, path: str, payload: dict[str, Any]) -> None:
        manager = self.server.admin_sessions
        token = (self.headers.get(ADMIN_SESSION_HEADER) or "").strip()
        # Using the bus IS session activity: validation touches the idle timer.
        session = manager.validate(token, touch=True)
        if not session.get("ok"):
            self._send_json(session, status=self._admin_command_status(session))
            return
        session_id = str(session.get("session_id") or "")
        if path == "/api/admin/commands/plan":
            command_id = str(payload.get("command_id") or "")
            spec = admin_command_spec(command_id)
            if spec is None:
                result: dict[str, Any] = {
                    "ok": False,
                    "error_code": "admin_unknown_command",
                }
                self._send_json(result, status=self._admin_command_status(result))
                return
            params = payload.get("params")
            result = build_admin_plan(
                self.server.root,
                self.server.config,
                spec,
                params=params if isinstance(params, dict) else {},
                session=session,
                dry_run=bool(payload.get("dry_run", False)),
            )
            if result.get("ok"):
                self.server.admin_plans.put(
                    str(result["plan_id"]),
                    str(result["plan_sha"]),
                    dict(result["plan"]),
                    session_id,
                )
            self._audit_command_event(
                command_id,
                result,
                stage="plan",
                plan_id=result.get("plan_id"),
                plan_sha=result.get("plan_sha"),
                capabilities=list(spec.capability),
                risk_level=spec.risk_level,
                session_id=session_id,
            )
            self._send_json(result, status=self._admin_command_status(result))
            return
        plan_id = str(payload.get("plan_id") or "")
        plan_sha = str(payload.get("plan_sha") or "")
        confirmation_raw = payload.get("confirmation")
        confirmation = None if confirmation_raw is None else str(confirmation_raw)
        record = self.server.admin_plans.peek(plan_id)
        will_write = False
        command_id = ""
        content = {}
        capabilities: list[str] = []
        risk_level = "read"
        if record is not None:
            content = record.get("content") or {}
            effects = content.get("effects") or {}
            will_write = bool(
                effects.get("files_write") or effects.get("snapshot_invalidated")
            )
            command_id = str(content.get("command_id") or "")
            capabilities = [str(c) for c in content.get("capability") or ()]
            risk_level = str(content.get("risk_level") or "read")
        if will_write:
            # Only a plan that really writes takes the mutation gate (and the
            # snapshot-cache invalidation at the response commit boundary).
            self.server.begin_mutation()
            self._mutation_owned = True
        result = execute_admin_plan(
            self.server.root,
            self.server.config,
            self.server.admin_plans,
            admin_command_spec,
            plan_id=plan_id,
            plan_sha=plan_sha,
            confirmation=confirmation,
            session=session,
            session_manager=manager,
            session_token=token,
            jobs=self.server.jobs,
        )
        if (self._mutation_owned and not result.get("ok")
                and not result.get("affected_paths") and not result.get("snapshot_invalidated")):
            # A refused execution mutated nothing; releasing here avoids an
            # unnecessary multi-minute snapshot rebuild on the next read.
            self.server.end_mutation()
            self._mutation_owned = False
        self._audit_command_event(
            command_id or str(result.get("command_id") or ""),
            result,
            stage="execute",
            plan_id=plan_id or None,
            plan_sha=plan_sha or None,
            capabilities=capabilities,
            risk_level=risk_level,
            session_id=session_id,
            content=content,
        )
        self._send_json(result, status=self._admin_command_status(result))

    def _handle_briefs_post(self, path: str, payload: dict[str, Any]) -> None:
        store = BriefStore(self.server.root, self.server.config)
        if path == "/api/briefs":
            spec = payload.get("spec", payload)
            if isinstance(spec, dict):
                role = spec.get("role", "executor")
                if not isinstance(role, str) or role not in ("executor", "coordinator"):
                    self._send_json({"ok": False, "error": "invalid_brief_role"}, status=HTTPStatus.BAD_REQUEST)
                    return
                if role == "coordinator":
                    self._send_json({"ok": False, "error": "coordinator_requires_protected_host"},
                                    status=HTTPStatus.BAD_REQUEST)
                    return
            record = compose_and_save(
                self.server.root, self.server.config, self.server.snapshot_payloads(), spec=spec
            )
            self._send_json({"ok": True, **record})
            return
        rest = path[len("/api/briefs/") :].strip("/")
        if rest.endswith("/discard"):
            brief_id = rest[: -len("/discard")].strip("/")
            record = store.set_status(brief_id, "discarded")
            if record is None:
                self._send_error("unknown brief", status=HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True, **record})
            return
        brief_id = rest
        result = store.update_text(brief_id, str(payload.get("text") or ""))
        if result is None:
            self._send_error("unknown brief", status=HTTPStatus.NOT_FOUND)
            return
        if result.get("ok") is False:
            self._send_json(result, status=HTTPStatus.BAD_REQUEST)
            return
        self._send_json({"ok": True, **result})

    def _handle_codex_post(self, path: str, payload: dict[str, Any]) -> None:
        jobs = self.server.jobs
        if path == "/api/codex/jobs":
            agent = str(payload.get("agent") or "codex").strip().lower()
            capability = probe_claude_for(self.server.config) if agent == "claude" else probe_codex_for(self.server.config, binary=jobs.codex_cmd[0])
            if not capability.get("usable"):
                self._send_json(
                    {"ok": False, "error": capability.get("reason") or "Codex is not available", "codex": capability},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            brief_id = str(payload.get("brief_id") or "")
            brief_sha = str(payload.get("brief_sha") or "")
            if not brief_id or not brief_sha:
                self._send_error("missing brief_id or brief_sha", status=HTTPStatus.BAD_REQUEST)
                return
            result = jobs.submit(
                brief_id=brief_id,
                brief_sha=brief_sha,
                dry_run=bool(payload.get("dry_run", True)),
                force=bool(payload.get("force", False)),
                parent_job_id=(str(payload["parent_job_id"]) if payload.get("parent_job_id") else None),
                agent=agent,
            )
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        rest = path[len("/api/codex/jobs/") :].strip("/")
        if rest.endswith("/cancel"):
            job_id = rest[: -len("/cancel")].strip("/")
            result = jobs.cancel(job_id)
            if result is None:
                self._send_error("unknown job", status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(result, status=HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
            return
        if rest.endswith("/return"):
            job_id = rest[: -len("/return")].strip("/")
            parent = jobs.get(job_id)
            if parent is None:
                self._send_error("unknown job", status=HTTPStatus.NOT_FOUND)
                return
            if parent.get("kind") == "source_review":
                self._send_json({"ok":False,"error":"source_review_requires_qualified_semantic_reader"}, status=HTTPStatus.BAD_REQUEST)
                return
            role = parent.get("role", "executor")  # Only a missing field is legacy.
            if not isinstance(role, str) or role not in ("executor", "coordinator"):
                self._send_json({"ok": False, "error": "invalid_brief_role"}, status=HTTPStatus.BAD_REQUEST)
                return
            if role == "coordinator":
                self._send_json({"ok": False, "error": "coordinator_requires_protected_host"},
                                status=HTTPStatus.BAD_REQUEST)
                return
            brief = compose_return_brief(
                self.server.root,
                self.server.config,
                self.server.snapshot_payloads(),
                parent_job=parent,
                feedback=str(payload.get("feedback") or "").strip(),
            )
            if brief is None:
                self._send_json({"ok": False, "error": "job has no branch to continue"}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, **brief})
            return
        self._send_error("not found", status=HTTPStatus.NOT_FOUND)


def serve(root: Path, *, host: str = "127.0.0.1", port: int = 8765, frontend: Path | None = None, frame_origins: tuple[str, ...] = (), installed_code: bool = False) -> None:
    if host not in LOOPBACK_HOSTS:
        raise ValueError(
            "the local operator may bind only to 127.0.0.1, localhost or ::1"
        )
    if frontend is not None:
        if installed_code:
            frontend = frontend.absolute()
            if frontend.is_symlink() or frontend.resolve(strict=True) != frontend:
                raise ValueError("installed_frontend_invalid")
            code = _operator_code_root()
            if any(frontend == other or frontend in other.parents or other in frontend.parents for other in (root, code)):
                raise ValueError("installed_frontend_not_distinct")
        else:
            frontend = frontend.resolve()
        if not (frontend / "index.html").is_file():
            raise ValueError("frontend must contain a built index.html")
    checked_origins = tuple("file:" if origin == "file:" else _validated_cors_origin(origin) for origin in frame_origins)
    if installed_code:
        from wiki_core.web import installed_binding
        installed_binding.configure(root)
    config = load_config(root)
    server = CockpitServer((host, port), root, config)
    server.frontend_dir = frontend
    server.frame_origins = checked_origins
    print(f"wiki web server listening on http://{host}:{port}")
    server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local Wiki Viva web cockpit operator server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--root", default=None)
    parser.add_argument("--installed-code", action="store_true", help="Use installed code with an explicit separate content root")
    parser.add_argument("--frontend", type=Path, help="Built cockpit dist directory, served on the operator origin")
    parser.add_argument("--frame-origin", action="append", default=[], help="Explicit loopback embedding origin, or file: for native desktop hosts")
    args = parser.parse_args(argv)
    if args.host not in LOOPBACK_HOSTS:
        parser.error(
            "--host must be 127.0.0.1, localhost or ::1; "
            "the operator has no remote-bind authentication"
        )
    if args.installed_code and args.root is None:
        parser.error("--installed-code requires explicit --root")
    root = Path(args.root).absolute() if args.installed_code else Path(args.root or Path.cwd()).resolve()
    installed_code = args.installed_code or _runs_from_another_folder(root)
    if installed_code and not args.installed_code:
        print("wiki web-server: this wiki has no copy of the kit, so its buttons run the commands of the program "
              "(--installed-code)", flush=True)
    try:
        serve(root, host=args.host, port=args.port, frontend=args.frontend, frame_origins=tuple(args.frame_origin),
              installed_code=installed_code)
    except FileNotFoundError as exc:
        parser.exit(2, f"wiki web-server: there is no {exc.filename or 'such folder'}\n")
    except ValueError as exc:
        parser.exit(2, f"wiki web-server: {_what_to_do(str(exc))}\n")
    return 0


def _runs_from_another_folder(root: Path) -> bool:
    """A wiki without a copy of the kit has no `scripts/` of its own: the buttons must run the program's.

    That is the installed-code mode, which `--installed-code` asks for and which such a wiki gets without it.
    """
    from wiki_core.kit_files import CORE
    code = _operator_code_root()
    return not (root / CORE).is_file() and root != code and code not in root.parents and root not in code.parents


_WHAT_TO_DO = {
    "installed_frontend_not_distinct": (
        "the folder of --frontend is inside the wiki or inside the program of the kit. The `dist` folder that "
        "`npm run build` makes in a clone of the kit is refused: copy it to a folder outside both, and name that one"),
    "installed_frontend_invalid": "the folder of --frontend is a link, or has one on its path: name the real folder",
    "frontend must contain a built index.html": (
        "the folder of --frontend has no index.html: run `npm run build` in apps/wiki-cockpit and name the result"),
    "installed_roots_not_distinct": "the wiki and the program of the kit are in one folder: name a wiki outside it",
    "installed_content_root_invalid": "--root must be an existing folder whose path has no link: name the real folder",
}


def _what_to_do(code: str) -> str:
    """One line that says what to change, in place of the code of a refusal."""
    return _WHAT_TO_DO.get(code, code)


if __name__ == "__main__":
    raise SystemExit(main())
