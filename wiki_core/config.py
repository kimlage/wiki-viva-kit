from __future__ import annotations


import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# The config drives the honesty gates, so it is parsed with PyYAML (the same
# engine as every other YAML in the toolkit) and then a STRICT validation layer
# (language/contexts/booleans) runs on top. Malformed values in those key fields
# FAIL LOUD instead of silently disabling verification.

_BOOL_TRUE = {"true", "yes", "on", "1"}
_BOOL_FALSE = {"false", "no", "off", "0"}
SUPPORTED_LANGUAGES = frozenset({"en", "es", "pt"})
_CONTEXT_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION = "v4"

# Admin surface vocabulary (god-mode plan §17.4): closed sets, parsed strictly.
_ADMIN_ADAPTERS = frozenset({"startup_code"})
_ADMIN_ROLES = frozenset(
    {"observer", "operator", "maintainer", "publisher", "admin", "rescue_admin"}
)
# Fail closed on secrets: these key names must never appear anywhere in the
# config file (plan §17.1 — no admin_password/admin_token/github_token).
_FORBIDDEN_SECRET_KEYS = frozenset({"admin_password", "admin_token", "github_token"})


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    """Load the config file as a mapping via ``yaml.safe_load``.

    Replaces the former home-grown ``_simple_yaml``. PyYAML natively handles the
    shapes the hand-rolled parser supported (inline comments outside quotes,
    single/double quotes, YAML lists, nested maps, case-insensitive booleans and
    integers) and more, while the strict layer below keeps the gate-critical
    fields honest.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _as_bool(value: Any, *, field_name: str) -> bool:
    """Convert a config value into bool, failing LOUD if ambiguous.

    Never uses bool(str) — 'False'/'no'/'"false"' silently became True and
    disabled strict PII mode without the owner noticing.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        low = value.strip().strip("\"'").lower()
        if low in _BOOL_TRUE:
            return True
        if low in _BOOL_FALSE:
            return False
    raise ValueError(
        f"config: invalid boolean field {field_name!r}: {value!r} "
        f"(use true/false/yes/no/on/off)"
    )


def _parse_contexts(raw_value: Any) -> tuple[str, ...]:
    """Accept a YAML list OR a comma-separated string; validate each slug.

    Rejects garbage like '{}' (symptom of the old discarded-list bug) instead of
    silently requiring '<memory_root>/{}/index.md' in the auditor.
    """
    if isinstance(raw_value, (list, tuple)):
        items = [str(c).strip() for c in raw_value]
    elif isinstance(raw_value, str):
        items = [c.strip() for c in raw_value.split(",")]
    elif raw_value in (None, {}):
        items = []
    else:
        raise ValueError(
            f"config: invalid 'contexts': {raw_value!r} "
            f"(use a YAML list or comma-separated values)"
        )
    contexts = tuple(c for c in items if c)
    for c in contexts:
        if not _CONTEXT_SLUG_RE.fullmatch(c):
            raise ValueError(
                f"config: invalid context: {c!r} "
                f"(expected lowercase slug [a-z0-9-], e.g. finance)"
            )
    return contexts


def _reject_secret_keys(value: Any, *, path: str) -> None:
    """Refuse to load a config that carries credential-shaped keys anywhere."""
    if isinstance(value, dict):
        for key, item in value.items():
            key_name = str(key)
            if key_name.strip().lower() in _FORBIDDEN_SECRET_KEYS:
                raise ValueError(
                    f"config: forbidden secret key {key_name!r} under {path!r} — "
                    f"secrets never belong in wiki.config.yaml"
                )
            _reject_secret_keys(item, path=f"{path}.{key_name}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _reject_secret_keys(item, path=f"{path}[{index}]")


def _as_bounded_int(value: Any, *, field_name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        try:
            value = int(str(value).strip())
        except (TypeError, ValueError):
            raise ValueError(
                f"config: invalid integer field {field_name!r}: {value!r}"
            ) from None
    if not low <= value <= high:
        raise ValueError(
            f"config: {field_name!r} must be between {low} and {high}, got {value}"
        )
    return value


def _validated_admin(raw_value: Any) -> dict[str, Any]:
    """Strict `admin:` parsing (god-mode plan §17.4).

    Booleans go through _as_bool, TTLs are positive and bounded, the adapter
    and default role come from closed sets, break-glass defaults OFF and the
    audit retention is bounded. Unknown keys FAIL LOUD: a typo in this block
    must never silently weaken (or pretend to strengthen) the admin surface.
    """
    defaults = WikiConfig().admin
    if raw_value in (None, {}, ""):
        return {k: (dict(v) if isinstance(v, dict) else v) for k, v in defaults.items()}
    if not isinstance(raw_value, dict):
        raise ValueError(f"config: invalid 'admin' section: {raw_value!r} (expected a mapping)")

    known = set(defaults)
    unknown = sorted(set(map(str, raw_value)) - known)
    if unknown:
        raise ValueError(
            f"config: unknown admin key(s) {unknown} (known: {sorted(known)})"
        )

    admin = {k: (dict(v) if isinstance(v, dict) else v) for k, v in defaults.items()}
    for key in ("enabled", "allow_break_glass", "require_plan_sha", "source_review_enabled"):
        if key in raw_value:
            admin[key] = _as_bool(raw_value[key], field_name=f"admin.{key}")
    if "local_unlock" in raw_value:
        adapter = str(raw_value["local_unlock"]).strip().strip("\"'")
        if adapter not in _ADMIN_ADAPTERS:
            raise ValueError(
                f"config: unknown admin.local_unlock adapter {adapter!r} "
                f"(use {sorted(_ADMIN_ADAPTERS)})"
            )
        admin["local_unlock"] = adapter
    if "default_role" in raw_value:
        role = str(raw_value["default_role"]).strip().strip("\"'")
        if role not in _ADMIN_ROLES:
            raise ValueError(
                f"config: unknown admin.default_role {role!r} (use {sorted(_ADMIN_ROLES)})"
            )
        admin["default_role"] = role
    if "session_ttl_minutes" in raw_value:
        admin["session_ttl_minutes"] = _as_bounded_int(
            raw_value["session_ttl_minutes"],
            field_name="admin.session_ttl_minutes",
            low=1,
            high=1440,
        )
    if "idle_lock_minutes" in raw_value:
        admin["idle_lock_minutes"] = _as_bounded_int(
            raw_value["idle_lock_minutes"],
            field_name="admin.idle_lock_minutes",
            low=1,
            high=1440,
        )

    for section, validators in (
        (
            "audit",
            {
                "enabled": "bool",
                "hash_chain": "bool",
                "retain_events": ("int", 1, 1_000_000),
            },
        ),
        (
            "vision_lab",
            {
                "enabled": "bool",
                "allow_recipe_promotion": "bool",
                "discovery_threshold": "unit_float",
            },
        ),
    ):
        raw_section = raw_value.get(section)
        if raw_section in (None, {}, ""):
            continue
        if not isinstance(raw_section, dict):
            raise ValueError(
                f"config: invalid 'admin.{section}' section: {raw_section!r} (expected a mapping)"
            )
        unknown_nested = sorted(set(map(str, raw_section)) - set(validators))
        if unknown_nested:
            raise ValueError(
                f"config: unknown admin.{section} key(s) {unknown_nested} "
                f"(known: {sorted(validators)})"
            )
        for key, kind in validators.items():
            if key not in raw_section:
                continue
            field_name = f"admin.{section}.{key}"
            if kind == "bool":
                admin[section][key] = _as_bool(raw_section[key], field_name=field_name)
            elif kind == "unit_float":
                try:
                    number = float(str(raw_section[key]).strip())
                except (TypeError, ValueError):
                    raise ValueError(
                        f"config: invalid number field {field_name!r}: {raw_section[key]!r}"
                    ) from None
                if not 0.0 <= number <= 1.0:
                    raise ValueError(
                        f"config: {field_name!r} must be between 0 and 1, got {number}"
                    )
                admin[section][key] = number
            else:
                _kind, low, high = kind
                admin[section][key] = _as_bounded_int(
                    raw_section[key], field_name=field_name, low=low, high=high
                )
    return admin


def _validated_features(raw_value: Any) -> dict[str, bool]:
    """Strict `features:` parsing (god-mode plan §17.4).

    Presentation flags only — a feature flag can never grant capability, role
    or session. Every value must be an unambiguous boolean and every key must
    be known, so a typo cannot silently ship a half-enabled feature.
    """
    defaults = dict(WikiConfig().features)
    if raw_value in (None, {}, ""):
        return defaults
    if not isinstance(raw_value, dict):
        raise ValueError(
            f"config: invalid 'features' section: {raw_value!r} (expected a mapping)"
        )
    unknown = sorted(set(map(str, raw_value)) - set(defaults))
    if unknown:
        raise ValueError(
            f"config: unknown feature flag(s) {unknown} (known: {sorted(defaults)})"
        )
    features = defaults
    for key, value in raw_value.items():
        features[str(key)] = _as_bool(value, field_name=f"features.{key}")
    return features


def _validated_check(raw_value: Any) -> dict[str, list[str]]:
    if raw_value is None:
        return WikiConfig().check
    if (not isinstance(raw_value, dict) or set(raw_value) != {"run"} or not isinstance(raw_value["run"], list)
            or any(not isinstance(name, str) or not name.strip() for name in raw_value["run"])):
        raise ValueError("config: invalid check section (expected `run` with a list of names)")
    return {"run": [name.strip() for name in raw_value["run"]]}


def _validated_action_queue(raw_value: Any) -> dict[str, str]:
    """Accept only a safe explicit history-page binding for the derived queue."""
    from wiki_core.validation import safe_path

    if raw_value is None:
        return {}
    if not isinstance(raw_value, dict) or set(raw_value) - {"history_page"}:
        raise ValueError("config: invalid action_queue section")
    if "history_page" not in raw_value:
        return {}
    try:
        path = safe_path(raw_value["history_page"])
    except ValueError:
        raise ValueError("config: invalid action_queue.history_page") from None
    if not path.endswith(".md"):
        raise ValueError("config: invalid action_queue.history_page")
    return {"history_page": path}


def _validated_work(raw_value: Any) -> dict[str, Any]:
    """Strict `work:` parsing (see docs/references/guides/work.md): a typo would leave a part unread."""
    from wiki_core.project_looks import validated_areas, validated_projects
    from wiki_core.work_proposals import REPOSITORY_RE

    work = dict(WikiConfig().work)
    if raw_value in (None, {}, ""):
        return work
    if not isinstance(raw_value, dict):
        raise ValueError(f"config: invalid 'work' section: {raw_value!r} (expected a mapping)")
    unknown = sorted(set(map(str, raw_value)) - set(work))
    if unknown:
        raise ValueError(f"config: unknown work key(s) {unknown} (known: {sorted(work)})")
    for name, known in (("agents", ("off", "t3-code")), ("proposals", ("off", "github"))):
        if raw_value.get(name) is not None:
            # YAML reads a plain ``off`` as false.
            value = "off" if raw_value[name] is False else str(raw_value[name]).strip().lower()
            if value not in known:
                raise ValueError(f"config: invalid work.{name}: {raw_value[name]!r} (use one of {', '.join(known)})")
            work[name] = value
    if "agent_replies" in raw_value:
        enabled = raw_value["agent_replies"]
        if not isinstance(enabled, bool) or enabled and work["agents"] != "t3-code":
            raise ValueError("config: work.agent_replies expects true or false and needs work.agents: t3-code when on")
        work["agent_replies"] = enabled
    if "agent_projects" in raw_value:
        scope = raw_value["agent_projects"]
        if not isinstance(scope, (tuple, list)) or any(
            not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", key)
            for key in scope
        ):
            raise ValueError("config: work.agent_projects expects a list of host project IDs")
        work["agent_projects"] = tuple(dict.fromkeys(scope))
    if "executors" in raw_value:
        names = raw_value["executors"]
        if not isinstance(names, (tuple, list)) or any(name not in ("t3-code",) for name in names):
            raise ValueError("config: work.executors expects a list of installed adapters (t3-code)")
        work["executors"] = tuple(dict.fromkeys(names))
    repositories = raw_value.get("repositories")
    if repositories is not None and not isinstance(repositories, (list, tuple)):
        raise ValueError(f"config: invalid work.repositories: {repositories!r} (use a YAML list)")
    for name in repositories or ():
        if not isinstance(name, str) or not REPOSITORY_RE.fullmatch(name):
            raise ValueError(f"config: invalid work.repositories: {name!r} (use owner/name)")
    work["repositories"] = tuple(dict.fromkeys(repositories or ()))
    for name in ("ready_line", "needs_line"):
        if raw_value.get(name) is not None:
            start = raw_value[name].strip() if isinstance(raw_value[name], str) else ""
            if not re.fullmatch(r"(?=.*[^\W\d_]{2}).{2,40}", start):
                raise ValueError(f"config: invalid work.{name}: {raw_value[name]!r} (use a few words, such as \"For Dana:\")")
            work[name] = start
    if work["ready_line"] and work["ready_line"] == work["needs_line"]:
        raise ValueError("config: work.ready_line and work.needs_line have to be different")
    work["areas"] = validated_areas(raw_value.get("areas"))
    work["projects"] = validated_projects(raw_value.get("projects"), work["areas"])
    return work


def _desk_app(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict) or set(raw) - {"name", "icon", "mark"}:
        raise ValueError("desk_app accepts name, icon and mark")
    name, icon = raw.get("name", "Wiki Viva"), raw.get("icon", "")
    if not isinstance(name, str) or not re.fullmatch(r"[\w][\w .-]{0,63}", name) or not isinstance(icon, str):
        raise ValueError("invalid desk_app name or icon")
    mark = raw.get("mark", "")
    if not isinstance(mark, str) or (mark and not re.fullmatch(r"assets/(?:[\w-]+/)*[\w-]+\.png", mark)):
        raise ValueError("desk_app.mark must be a PNG under assets/")
    return {"name": name, "icon": icon, "mark": mark}


def _validated_today(raw_value: Any) -> dict[str, Any]:
    """Strict `today:` parsing (see docs/references/guides/today.md).

    The section only says where requests to the owner live and how to show them.
    A typo here would hide a request, so unknown keys and unusable values fail.
    """
    from wiki_core.validation import safe_path

    today = dict(WikiConfig().today)
    if raw_value in (None, {}, ""):
        return today
    if not isinstance(raw_value, dict):
        raise ValueError(f"config: invalid 'today' section: {raw_value!r} (expected a mapping)")
    unknown = sorted(set(map(str, raw_value)) - set(today))
    if unknown:
        raise ValueError(f"config: unknown today key(s) {unknown} (known: {sorted(today)})")

    if "max_items" in raw_value:
        today["max_items"] = _as_bounded_int(
            raw_value["max_items"], field_name="today.max_items", low=1, high=100
        )
    timezone = str(raw_value.get("timezone") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_+\-/]*", timezone):
        raise ValueError(
            f"config: invalid today.timezone: {timezone!r} (use a name such as Europe/Madrid)"
        )
    today["timezone"] = timezone

    pages: list[str] = []
    raw_lists = raw_value.get("lists")
    if raw_lists is not None and not isinstance(raw_lists, (list, tuple)):
        raise ValueError(f"config: invalid today.lists: {raw_lists!r} (use a YAML list)")
    for item in raw_lists or ():
        try:
            page = safe_path(item)
        except ValueError:
            raise ValueError(f"config: invalid today.lists page: {item!r}") from None
        if not page.endswith(".md") or page in pages:
            raise ValueError(f"config: invalid or repeated today.lists page: {item!r}")
        pages.append(page)
    today["lists"] = tuple(pages)

    raw_owners = raw_value.get("owner_refs")
    if raw_owners is not None and not isinstance(raw_owners, (list, tuple)):
        raise ValueError(f"config: invalid today.owner_refs: {raw_owners!r} (use a YAML list)")
    owners = tuple(str(item or "").strip() for item in raw_owners or ())
    if not all(owners):
        raise ValueError("config: invalid today.owner_refs: empty reference")
    today["owner_refs"] = owners

    link_base = str(raw_value.get("link_base") or "").strip().rstrip("/")
    # No credentials in a link that is printed in every answer.
    if link_base and not re.fullmatch(r"https?://[^\s/@<>\"]+(?:/[^\s<>\"]*)?", link_base):
        raise ValueError("config: invalid today.link_base (use an http(s) address without credentials)")
    today["link_base"] = link_base
    if raw_value.get("answers") is not None:
        today["answers"] = _as_bool(raw_value["answers"], field_name="today.answers")
    return today


@dataclass(frozen=True)
class WikiConfig:
    repo_id: str = "wiki-repo"
    owner_label: str = "Owner"
    # Project language ("en", "es" or "pt"). Drives the GENERATED output (cockpit,
    # proposals) — the code reads per-language string tables. Default: "en".
    language: str = "en"
    default_visibility: str = "private_self"
    private_sensitive_allowed: bool = True
    # Memory contexts that must have a `<memory_root>/<ctx>/index.md` hub. Drives
    # which context pages the auditor requires -- portable per repo, no hardcode.
    contexts: tuple[str, ...] = ()
    # Context slug used by generators when none is given (--context defaults,
    # cockpit frontmatter, score events). Localized repos pin it (e.g. "sistema").
    default_context: str = "system"
    # Repo layout. English defaults; a repo with localized directory names pins
    # every key it renames. *_dirname keys are single path segments composed by
    # WikiPaths; *_page keys are full repo-relative paths.
    paths: dict[str, str] = field(
        default_factory=lambda: {
            "memory_root": "memories",
            "references_root": "docs/references",
            "raw_root": "data/raw",
            "derived_root": "data/derived/wiki",
            "skills_root": ".skills",
            "system_dirname": "system",
            "ingest_dirname": "ingestion",
            "events_dirname": "events",
            "archive_dirname": "archive",
            "decisions_dirname": "decisions",
            "actions_dirname": "actions",
            "pending_actions_filename": "pending.md",
            "sources_dirname": "sources",
            "operation_page": "memories/operations.md",
            "operational_pass_page": "memories/system/operational-pass.md",
            "command_reference_page": "memories/system/wiki/command-reference.md",
            "wiki_coverage_page": "memories/system/wiki-coverage.md",
            "source_registry_page": "memories/system/source-registry.md",
        }
    )
    action_queue: dict[str, str] = field(default_factory=dict)
    desk_app: dict[str, str] = field(default_factory=lambda: {"name": "Wiki Viva", "icon": "", "mark": ""})
    # What the owner has to answer today (wiki_today.py). Parsed STRICTLY.
    today: dict[str, Any] = field(
        default_factory=lambda: {
            "max_items": 7,
            # IANA name; empty uses the local time of the machine.
            "timezone": "",
            # Pages that keep one request per line, beside the action pages.
            "lists": (),
            # page_id of the owner; empty means every action with owner_kind human.
            "owner_refs": (),
            # Base of page links in the chat; empty deduces it from the Git origin.
            "link_base": "",
            "answers": False,  # the desk records answers in the approved branch (wiki_desk.py)
        }
    )
    # What `wiki work` reads besides the wiki. Parsed STRICTLY.
    work: dict[str, Any] = field(
        default_factory=lambda: {
            # The program that keeps the conversations of the agents on this computer.
            "agents": "off",
            "agent_replies": False,
            # A missing filter keeps the whole host. An explicit empty list allows nothing.
            "agent_projects": None,
            # Starting new work is a separate, explicit opt-in, independent of the reader.
            "executors": (),
            "proposals": "github",
            # ``owner/name`` of the repositories besides the one of the wiki.
            "repositories": (),
            # How the line begins that an agent leaves for the person when it ends, and the one that says what it
            # needs from them. Empty: the words of the language of the wiki, in wiki_core/work_text.py.
            "ready_line": "",
            "needs_line": "",
            # The name, the short name, the color and the figure of each main conversation. See wiki_core/project_looks.py.
            "projects": (),
            "areas": (),
        }
    )
    # Methodology-coverage gate targets (wiki_check_methodology_coverage.py).
    # required_templates are filenames under <references_root>/templates/wiki.
    coverage: dict[str, Any] = field(
        default_factory=lambda: {
            "methodology_source_page": "memories/sources/wiki-viva-methodology-v5.md",
            "coverage_matrix_page": "memories/system/methodology-coverage-v5.md",
            "required_templates": [
                "ingestion-event.md",
                "operation.md",
                "vitality-dashboard.md",
                "subagent-brief.md",
                "gate.md",
            ],
        }
    )
    # What scripts/wiki_check.py runs: groups (``wiki``, ``kit``) or names of
    # wiki_core.check.CHECKS. Secrets and personal data run in any case.
    check: dict[str, list[str]] = field(default_factory=lambda: {"run": ["wiki"]})
    approval: dict[str, Any] = field(
        default_factory=lambda: {
            "gate": "github_pr",
            "branch_prefix": "wiki/",
            "require_operation_update": True,
            "require_log_update": True,
        }
    )
    llm: dict[str, Any] = field(
        default_factory=lambda: {
            "required_context_pass": True,
            "cache_enabled": True,
            "default_model_profile": "deep_context",
            "chunk_target_tokens": 1200,
            "chunk_overlap_tokens": 150,
            "prompt_versions": {
                "manifest_review": "v1",
                "context_deep_read": DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION,
                "quadrant_extraction": "v1",
                "crm_relationships": "v1",
                "operation_compile": "v1",
                "decision_action_synthesis": "v1",
            },
        }
    )
    # Per-context page freshness (stale_after_days). CONTEXT drives the update
    # cadence: a fast-moving context gets a short window, a reference context a
    # long one. `default` applies when a context is not listed; a `type:<page_type>`
    # key (optional) overrides per page type. Generators read this via
    # freshness_for(); localized repos pin their own contexts' windows.
    freshness: dict[str, int] = field(default_factory=lambda: {"default": 30})
    templates: dict[str, Any] = field(
        default_factory=lambda: {
            "overlays_root": "docs/references/templates/overlays",
            "page_type_overrides": {},
        }
    )
    # Optional semantic entry point for repos adopting the integral root model.
    # Existing repos without this block keep the old context/source behavior.
    root_entity: dict[str, Any] = field(
        default_factory=lambda: {
            "page": "",
            "entity_type": "",
            "input_stage_page": "memories/system/input-stage.md",
            "perspective_bundle": {"required": [], "optional": []},
            "default_target_strategy": "root_then_context_hub",
        }
    )
    audit: dict[str, Any] = field(
        default_factory=lambda: {
            # Pages every wiki repo must keep tracked (wiki_audit core gate).
            "core_pages": [
                "memories/index.md",
                "memories/system/log.md",
                "memories/system/docs-review.md",
                "memories/system/operational-wiki-contract.md",
                "memories/system/ingestion-process.md",
                "memories/system/git-approvals.md",
                "memories/system/wiki-coverage.md",
                "memories/system/ingestion/README.md",
                "memories/system/source-registry.md",
            ],
            # Pages allowed to mention retired/legacy paths (e.g. migration docs).
            "allowed_old_path_references": [
                ".github/pull_request_template.md",
                "docs/references/templates/wiki/pr-checklist.md",
            ],
        }
    )
    # Operational karma (gamification layer). Opt-in feature, ENABLED by default
    # in the kit so existing repos keep their cockpit unchanged; a repo turns it
    # off with `karma:\n  enabled: false` in wiki.config.yaml (then wiki_score is a
    # no-op and the cockpit omits the karma/score section).
    karma: dict[str, Any] = field(default_factory=lambda: {"enabled": True})
    # External agent execution is an explicit installation choice.
    codex: dict[str, Any] = field(default_factory=lambda: {"enabled": False, "binary": "codex"})
    claude: dict[str, Any] = field(default_factory=lambda: {"enabled": False, "binary": "claude"})
    # Admin control surface (god-mode plan §17.1). No secret ever lives here:
    # the local unlock is an ephemeral startup code printed by the process,
    # never a configured password/token. Parsed STRICTLY (see _validated_admin).
    admin: dict[str, Any] = field(
        default_factory=lambda: {
            "enabled": True,
            "source_review_enabled": False,
            "local_unlock": "startup_code",
            "session_ttl_minutes": 15,
            "idle_lock_minutes": 5,
            "allow_break_glass": False,
            "require_plan_sha": True,
            "default_role": "admin",
            "audit": {"enabled": True, "hash_chain": True, "retain_events": 10_000},
            "vision_lab": {
                "enabled": True,
                "discovery_threshold": 0.65,
                "allow_recipe_promotion": True,
            },
        }
    )
    # Presentation feature flags (god-mode plan §17.2): how things LOOK only.
    # The companion stays off until its dedicated behavior ships (§15.8).
    features: dict[str, bool] = field(
        default_factory=lambda: {"takezo_easter_egg": True, "takezo_companion": False}
    )

    # Do not carry the old rules or their private paths into reports.
    legacy_denial: bool = False

    @property
    def admin_enabled(self) -> bool:
        value = self.admin.get("enabled", True)
        if isinstance(value, bool):
            return value
        return _as_bool(value, field_name="admin.enabled")

    @property
    def admin_break_glass_allowed(self) -> bool:
        # Break-glass is OFF unless the owner explicitly turned it on (§17.4).
        value = self.admin.get("allow_break_glass", False)
        if isinstance(value, bool):
            return value
        return _as_bool(value, field_name="admin.allow_break_glass")

    @property
    def karma_enabled(self) -> bool:
        value = self.karma.get("enabled", True)
        if isinstance(value, bool):
            return value
        return _as_bool(value, field_name="karma.enabled")

    @property
    def codex_enabled(self) -> bool:
        value = self.codex.get("enabled", False)
        if isinstance(value, bool):
            return value
        return _as_bool(value, field_name="codex.enabled")

    @property
    def claude_enabled(self) -> bool:
        value = self.claude.get("enabled", False)
        if isinstance(value, bool):
            return value
        return _as_bool(value, field_name="claude.enabled")


def _has_denial(context: object) -> bool:
    policy = context.get("policy") if isinstance(context, dict) else None
    deny = policy.get("deny") if isinstance(policy, dict) else None
    return any(deny.values()) if isinstance(deny, dict) else bool(deny)


def _access_denied(access: object) -> bool:
    return isinstance(access, dict) and any(_has_denial(context) for context in access.values())


def _policy_manifests(root: Path) -> list[Path]:
    """Every ``context.yaml`` that can hold this wiki's own rules.

    The old manifests could also live below the root, never behind a link or in
    another repository. A file that the ignore rules of the repository leave out
    is an original or a build output, so it is not opened. One tracked below an
    ignored folder counts.
    """
    from wiki_core.git_env import local_git_tree
    from wiki_core.traversal import wiki_files

    found = [path for path in wiki_files(root, wiki_root=root, suffix="context.yaml") if path.name == "context.yaml"]
    if not found or not os.path.lexists(root / ".git"):
        return found

    def listed(*selection: str) -> set[tuple[int, int]]:
        """The files themselves: Git and the folder can spell one name in two ways."""
        files = set()
        for name in local_git_tree(root, "ls-files", *selection, "--exclude-standard", "-z", "--",
                                   ":(glob)**/context.yaml").split(b"\0")[:-1]:
            try:
                state = os.lstat(root / os.fsdecode(name))
            except (FileNotFoundError, NotADirectoryError):
                continue  # Tracked, and not in this folder.
            files.add((state.st_dev, state.st_ino))
        return files

    left_out = listed("--others", "--ignored") - listed("--cached", "--others")
    return [path for path in found if ((state := os.lstat(path)).st_dev, state.st_ino) not in left_out]


def legacy_access_problem(root: Path, config: WikiConfig) -> tuple[str, str] | None:
    """Stop before ordinary reads. This migration check grants no access."""
    if not config.legacy_denial:
        try:
            if not any(_has_denial(_load_yaml_mapping(path)) for path in _policy_manifests(root)):
                return None
        except (OSError, ValueError, yaml.YAMLError, RecursionError) as exc:
            # Report traversal errors separately. Never include a manifest's
            # path, contents or parser diagnostics in the migration notice.
            if isinstance(exc, PermissionError) and exc.filename and Path(exc.filename).is_dir():
                raise
            return ("A legacy access policy could not be checked safely.",
                    "Verify the policy and isolate restricted data before upgrading.")
    return {
        "en": ("This version cannot enforce legacy denials in context_access or context.yaml.",
               "Before upgrading, move restricted data outside the wiki folder. Remove the denial only after isolation."),
        "pt": ("Esta versão não aplica as restrições antigas de context_access ou context.yaml.",
               "Antes de atualizar, tire os dados restritos da pasta da wiki. Só então remova a regra de negação."),
        "es": ("Esta versión no aplica las restricciones anteriores de context_access o context.yaml.",
               "Antes de actualizar, saque los datos restringidos de la carpeta de la wiki. Solo entonces retire la regla."),
    }[config.language]


def load_config(root: Path) -> WikiConfig:
    path = root / "wiki.config.yaml"
    if not path.exists():
        return WikiConfig()
    from wiki_core.project_looks import ProjectError

    try:
        return config_from_mapping(_load_yaml_mapping(path))
    except ProjectError as error:
        # Only reparse for marks on a rejected configuration.
        node = yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader)
        for key in ("work", error.section):
            node = next((value for name, value in node.value if name.value == key), node)
        if error.index is not None and isinstance(node, yaml.SequenceNode):
            node = node.value[error.index]
            if error.key and isinstance(node, yaml.MappingNode):
                node = next((key for key, value in node.value if key.value == error.key), node)
        raise ValueError(f"{path.name}:{node.start_mark.line + 1}: {error}") from None


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    """An optional section. YAML gives None to one whose keys are all commented out."""
    value = raw.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"config: invalid '{name}' section: {value!r} (expected a mapping)")
    return value


def config_from_mapping(raw: dict[str, Any]) -> WikiConfig:
    """Validate configuration already obtained from a selected authority."""
    if not isinstance(raw, dict):
        raise ValueError('config: expected a mapping')
    _reject_secret_keys(raw, path="wiki.config.yaml")

    language = str(raw.get("language", "en")).strip().strip("\"'")
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(
            f"config: invalid language: {language!r} "
            f"(supported: en, es, pt)"
        )

    contexts = _parse_contexts(raw.get("contexts", ""))

    default_context = str(raw.get("default_context", "system")).strip().strip("\"'")
    if not _CONTEXT_SLUG_RE.fullmatch(default_context):
        raise ValueError(
            f"config: invalid default_context: {default_context!r} "
            f"(expected lowercase slug [a-z0-9-], e.g. system)"
        )

    return WikiConfig(
        repo_id=str(raw.get("repo_id", "wiki-repo")),
        legacy_denial=_access_denied(raw.get("context_access")),
        owner_label=str(raw.get("owner_label", "Owner")),
        language=language,
        default_visibility=str(raw.get("default_visibility", "private_self")),
        private_sensitive_allowed=_as_bool(
            raw.get("private_sensitive_allowed", True),
            field_name="private_sensitive_allowed",
        ),
        contexts=contexts,
        default_context=default_context,
        paths={**WikiConfig().paths, **_section(raw, "paths")},
        action_queue=_validated_action_queue(raw.get("action_queue")),
        desk_app=_desk_app(raw.get("desk_app", {})),
        today=_validated_today(raw.get("today")),
        work=_validated_work(raw.get("work")),
        approval={**WikiConfig().approval, **_section(raw, "approval")},
        llm={**WikiConfig().llm, **_section(raw, "llm")},
        coverage={**WikiConfig().coverage, **_section(raw, "coverage")},
        check=_validated_check(raw.get("check")),
        freshness={
            **WikiConfig().freshness,
            **{str(k): v for k, v in _section(raw, "freshness").items()},
        },
        templates={**WikiConfig().templates, **_section(raw, "templates")},
        root_entity={**WikiConfig().root_entity, **_section(raw, "root_entity")},
        audit={**WikiConfig().audit, **_section(raw, "audit")},
        karma={**WikiConfig().karma, **_section(raw, "karma")},
        codex={**WikiConfig().codex, **_section(raw, "codex")},
        claude={**WikiConfig().claude, **_section(raw, "claude")},
        admin=_validated_admin(raw.get("admin")),
        features=_validated_features(raw.get("features")),
    )


def freshness_for(context: str, page_type: str, config: WikiConfig) -> int:
    """stale_after_days for a page, driven by its CONTEXT (context determines the
    update cadence). A `type:<page_type>` key overrides a context key; `default` is
    the fallback. Always returns a positive int."""
    fr = config.freshness
    for key in (f"type:{page_type}", context, "default"):
        if key in fr:
            try:
                days = int(fr[key])
            except (TypeError, ValueError):
                continue
            if days > 0:
                return days
    return 30
