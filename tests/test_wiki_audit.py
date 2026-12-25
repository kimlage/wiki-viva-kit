"""Offline tests for pure helpers/constants in scripts/wiki_audit.py.

scripts/ is not a package, so the module is loaded directly from its file path
via importlib.util.spec_from_file_location. wiki_audit.py inserts the repo ROOT
on sys.path at import time, so its own `wiki_core` imports resolve.

No network, no writes outside tmp_path. Production code is not modified.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WIKI_AUDIT_PATH = ROOT / "scripts" / "wiki_audit.py"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wiki_core.config import WikiConfig, load_config  # noqa: E402


def _load_wiki_audit():
    # Ensure ROOT is importable for the module's internal `wiki_core` imports.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location(
        "wiki_audit_under_test", WIKI_AUDIT_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Register before exec so dataclasses / from __future__ resolve cleanly.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def audit():
    return _load_wiki_audit()


@pytest.mark.parametrize(
    ("setting", "required"),
    [("false", False), ("true", True), ("", True), ("null", True), ("0", True), ('"false"', True)],
)
@pytest.mark.parametrize("change_location", ["working", "staged", "committed"])
def test_global_log_requirement_uses_loaded_config_and_real_git_changes(
    tmp_path, monkeypatch, audit, setting, required, change_location
):
    config_text = "paths:\n  memory_root: knowledge\n  system_dirname: operations\n"
    if setting:
        config_text += f"approval:\n  require_log_update: {setting}\n"
    (tmp_path / "wiki.config.yaml").write_text(config_text, encoding="utf-8")
    page = tmp_path / "knowledge/example/page.md"
    page.parent.mkdir(parents=True)
    page.write_text("# Synthetic context\n", encoding="utf-8")

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=Synthetic", "-c", "user.email=test@example.invalid", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )

    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "Synthetic approved base")
    git("switch", "-c", "wiki/context-change")
    page.write_text("# Synthetic context\n\nEvidence remains in this context.\n", encoding="utf-8")
    if change_location in {"staged", "committed"}:
        git("add", ".")
    if change_location == "committed":
        git("commit", "-m", "Synthetic context evidence")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    errors: list[str] = []

    audit.audit_log_changed(errors, load_config(tmp_path))

    assert errors == (
        ["knowledge changed without updating knowledge/operations/log.md"]
        if required else []
    )
    if required:
        log = tmp_path / "knowledge/operations/log.md"
        log.parent.mkdir(parents=True)
        log.write_text("# Synthetic log\n\nRecorded the context change.\n", encoding="utf-8")
        git("add", ".")
        errors = []
        audit.audit_log_changed(errors, load_config(tmp_path))
        assert errors == []


@pytest.mark.parametrize("case", ["ordinary", "multiline", "wrong_actor", "duplicate", "wrong_type"])
def test_shape_audit_keeps_typed_action_dialogue(tmp_path, monkeypatch, audit, case):
    from types import SimpleNamespace
    import yaml
    from wiki_core.action_dialogue import validate_history

    event = dict(event_id="synthetic_result_001", kind="comment", text="One ordinary result; still open.",
                 coordinator="example", actor="operator", reply_to="", at="2026-10-17T12:00:00Z",
                 before_sha256="0" * 64)
    validate_history([event])
    events = [event]
    if case == "multiline":
        event["text"] = "Example result.\n\n```sh\nprintf example\n```\n\nStill open."
    elif case == "wrong_actor":
        event["actor"] = "coordinator:someone_else"
    elif case == "duplicate":
        events.append(dict(event))
    elif case == "wrong_type":
        events = "not a dialogue list"
    page = tmp_path / "memories/actions/example.md"
    page.parent.mkdir(parents=True)
    page.write_text("---\n" + yaml.safe_dump(dict(
        page_id="action-example", page_type="action", action_state="open", next_action="Read approved evidence",
        blocked_by=[], blocker_reason="", action_state_history=[], action_dialogue=events,
    )) + "---\n\n# Example\n")
    (tmp_path / 'wiki.page-types.yaml').write_text('{}\n')
    registry = SimpleNamespace(schema_version=audit.PAGE_TYPES_SCHEMA_VERSION,
                              page_types={"action": {"field_types": {"action_state_history": "list"}}})
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: ["memories/actions/example.md"])
    monkeypatch.setattr(audit, "load_page_type_registry", lambda root: registry)
    monkeypatch.setattr(audit, "template_coverage_error", lambda *args: None)
    errors = []
    audit.audit_page_type_registry(errors, WikiConfig(audit={**WikiConfig().audit, "page_type_registry_check": True}))
    if case in {"ordinary", "multiline"}:
        assert errors == []
    else:
        assert errors == ["memories/actions/example.md: invalid_action_dialogue"]


# ---------------------------------------------------------------------------
# ABSOLUTE_USER_PATH_RE
# ---------------------------------------------------------------------------


def test_absolute_user_path_re_matches_and_stops_at_space(audit):
    text = "/Users/foo/bar/baz.md without link"
    match = audit.ABSOLUTE_USER_PATH_RE.search(text)
    assert match is not None
    matched = match.group(0)
    assert matched == "/Users/foo/bar/baz.md"
    # Regression: the regex must stop at the space and not swallow "without link".
    assert " " not in matched
    assert "without" not in matched


def test_absolute_user_path_re_does_not_match_relative(audit):
    assert audit.ABSOLUTE_USER_PATH_RE.search("memories/finance/index.md") is None


# ---------------------------------------------------------------------------
# HOME_TRAVERSAL_RE
# ---------------------------------------------------------------------------


def test_home_traversal_re_matches_downloads_traversal(audit):
    assert audit.HOME_TRAVERSAL_RE.search("../../../../Downloads/x.pdf") is not None


def test_home_traversal_re_ignores_normal_relative_path(audit):
    # A normal relative path (no repeated parent traversal into Downloads).
    assert audit.HOME_TRAVERSAL_RE.search("memories/system/log.md") is None
    assert audit.HOME_TRAVERSAL_RE.search("../docs/references/note.md") is None


# ---------------------------------------------------------------------------
# QUADRANT_PLACEHOLDERS
# ---------------------------------------------------------------------------


def test_metodologia_is_not_a_placeholder(audit):
    # Regression for the "todo" in "metodologia" bug: real prose must not match.
    content = "metodologia de revisao contextual aplicada".lower()
    assert not any(ph in content for ph in audit.QUADRANT_PLACEHOLDERS)


def test_placeholder_phrase_matches(audit):
    content = "A preencher apos leitura contextual.".lower()
    assert any(ph in content for ph in audit.QUADRANT_PLACEHOLDERS)


# ---------------------------------------------------------------------------
# primary_pages: core + config-driven contexts (portability)
# ---------------------------------------------------------------------------


def test_primary_pages_core_plus_config_contexts(audit):
    pages = audit.primary_pages(WikiConfig(contexts=("alpha", "beta")))
    # Method core (English defaults) always present.
    assert "memories/index.md" in pages
    assert "memories/system/log.md" in pages
    # One hub per context declared in the config (nothing hardcoded).
    assert "memories/alpha/index.md" in pages
    assert "memories/beta/index.md" in pages


def test_primary_pages_no_contexts_is_core_only(audit):
    config = WikiConfig()
    pages = audit.primary_pages(config)
    assert pages == list(config.audit["core_pages"])
    # No personal context or localized layout hardcoded.
    assert not any("financeiro" in p or "memorias" in p for p in pages)


def test_impact_ack_uses_configured_ledger_path(tmp_path, monkeypatch, audit):
    ledger = tmp_path / "memorias/sistema/impact-acks.md"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(
        "- 2026-06-12 | alterada: memorias/a.md | afetada: memorias/b.md | "
        "sem_impacto: frontmatter only\n",
        encoding="utf-8",
    )
    config = WikiConfig(
        paths={
            **WikiConfig().paths,
            "memory_root": "memorias",
            "impact_acks_page": "memorias/sistema/impact-acks.md",
        }
    )

    monkeypatch.setattr(audit, "ROOT", tmp_path)

    assert audit._impact_ack_added(config, "memorias/b.md") is True


def test_impact_ack_uses_current_remote_base_instead_of_stale_local_main(tmp_path, monkeypatch):
    audit = _load_wiki_audit()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()
    git("init", "-b", "main")
    git("config", "user.name", "Synthetic reviewer")
    git("config", "user.email", "synthetic@example.invalid")
    ledger = tmp_path / "memories/system/ingestion/impact-acks.md"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("# Impact ACKs\n")
    git("add", ".")
    git("commit", "-m", "Before historical ACK")
    git("switch", "-c", "wiki/proposal")
    historical = "- 2026-10-19 | changed: memories/a.md | affected: memories/b.md | reason: Earlier delta reviewed\n"
    ledger.write_text(ledger.read_text() + historical)
    git("add", ".")
    git("commit", "-m", "Approved historical ACK")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    # This ACK is new relative to local main, but already in the actual base.
    config = WikiConfig()
    assert not audit._impact_ack_added(config, "memories/b.md")
    current = "- 2026-10-25 | changed: memories/a.md | affected: memories/b.md | reason: Current delta reviewed\n"
    ledger.write_text(ledger.read_text() + current)
    assert audit._impact_ack_added(config, "memories/b.md")  # unstaged
    git("add", ".")
    assert audit._impact_ack_added(config, "memories/b.md")  # staged
    git("commit", "-m", "New proposal ACK")
    assert audit._impact_ack_added(config, "memories/b.md")  # committed proposal


def test_semantic_impact_text_ignores_link_targets_dates_and_reflow(audit):
    old = """---
page_id: example-person
updated_at: 2026-06-01
---

Atualizado em: 2026-06-01

Alex aparece junto a Bea, Caio, [Dana Example](old/dana.md) e Organization A.
"""
    new = """---
page_id: example-person
updated_at: 2026-06-12
---

Atualizado em: 2026-06-12

Alex aparece junto a [Bea](bea.md), [Caio](caio.md),
[Dana Example](dana-example.md) e Organization A.
"""
    changed = new.replace("Organization A.", "Organization B.")

    assert audit._semantic_impact_text(old) == audit._semantic_impact_text(new)
    assert audit._semantic_impact_text(old) != audit._semantic_impact_text(changed)


# ---------------------------------------------------------------------------
# parse_frontmatter
# ---------------------------------------------------------------------------


VALID_FRONTMATTER = """---
page_id: test-page
page_type: dashboard
context: test context
visibility: private_self
updated_at: 2026-06-09
stale_after_days: 7
sources_policy: required
gate: github_pr
sensitive_data_policy: private_sensitive_allowed
---

# Body

Test content.
"""


def test_parse_frontmatter_valid(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    path = tmp_path / "valid.md"
    path.write_text(VALID_FRONTMATTER, encoding="utf-8")
    values, errors = audit.parse_frontmatter(path)
    assert errors == []
    for key in audit.REQUIRED_KEYS:
        assert key in values
    assert values["page_id"] == "test-page"
    assert values["page_type"] == "dashboard"


def test_parse_frontmatter_missing_block(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    path = tmp_path / "no-frontmatter.md"
    path.write_text("# No frontmatter\n\nbody only here.\n", encoding="utf-8")
    values, errors = audit.parse_frontmatter(path)
    assert values == {}
    assert "missing frontmatter block" in errors


def test_parse_frontmatter_strips_quotes(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    # Finding 15: quoted visibility escaped the public PII block.
    path = tmp_path / "quoted.md"
    path.write_text(
        "---\npage_id: p\npage_type: dashboard\ncontext: c\n"
        'visibility: "public_candidate"\nupdated_at: 2026-06-09\n'
        "stale_after_days: 7\nsources_policy: required\ngate: github_pr\n"
        "sensitive_data_policy: private_sensitive_allowed\n---\n\n# t\n",
        encoding="utf-8",
    )
    values, _ = audit.parse_frontmatter(path)
    assert values["visibility"] == "public_candidate"


# ---------------------------------------------------------------------------
# Source lifecycle authoring diagnostics
# ---------------------------------------------------------------------------


def _seed_source_lifecycle_page(
    tmp_path, audit, monkeypatch, lifecycle_yaml: str, *, updated_at: str = "2026-07-01"
):
    rel = "memories/sources/bank.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "page_id: source-bank\n"
        "page_type: source\n"
        "context: system\n"
        "visibility: private_self\n"
        f"updated_at: {updated_at}\n"
        "stale_after_days: 365\n"
        "sources_policy: required\n"
        "gate: github_pr\n"
        "sensitive_data_policy: private_sensitive_allowed\n"
        "owner: root-example\n"
        "related_holons: []\n"
        "roles: []\n"
        "responsibilities: []\n"
        "source_refs: []\n"
        "claims: []\n"
        "decisions: []\n"
        "actions: []\n"
        "evidence_refs: []\n"
        f"{lifecycle_yaml}"
        "---\n\n"
        "# Bank\n",
        encoding="utf-8",
    )
    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: [rel])
    monkeypatch.setattr(audit, "primary_pages", lambda config: ())
    return rel


def test_frontmatter_audit_reports_source_lifecycle_typos_before_date_early_exit(
    tmp_path, audit, monkeypatch
):
    rel = _seed_source_lifecycle_page(
        tmp_path,
        audit,
        monkeypatch,
        "source_last_attempt_state: retrying\n" "source_pipeline_stage: em_progresso\n",
        updated_at="not-a-date",
    )
    errors: list[str] = []
    warnings: list[str] = []

    audit.audit_frontmatter(errors, warnings, WikiConfig(audit={}))

    assert f"{rel}: invalid `source_last_attempt_state` value `retrying`" in errors[0]
    assert (
        "allowed: failed, needs_auth, never, ok, parser_error, secret_blocked"
        in errors[0]
    )
    assert any(
        f"{rel}: invalid `source_pipeline_stage` value `em_progresso`" in error
        and "proposal_ready" in error
        for error in errors
    )
    assert f"{rel}: invalid updated_at or stale_after_days" in errors
    assert warnings == []


def test_frontmatter_audit_warns_but_accepts_legacy_source_attempt_state(
    tmp_path, audit, monkeypatch
):
    rel = _seed_source_lifecycle_page(
        tmp_path,
        audit,
        monkeypatch,
        "source_lifecycle:\n"
        "  last_attempt_state: partial\n"
        "  pipeline_stage: configured\n",
    )
    errors: list[str] = []
    warnings: list[str] = []

    audit.audit_frontmatter(errors, warnings, WikiConfig(audit={}))

    assert errors == []
    assert warnings == [
        f"{rel}: legacy `source_lifecycle.last_attempt_state` value `partial` "
        "normalizes to `failed`; prefer the canonical value"
    ]


def test_frontmatter_audit_rejects_accepted_source_without_ref(
    tmp_path, audit, monkeypatch
):
    rel = _seed_source_lifecycle_page(
        tmp_path,
        audit,
        monkeypatch,
        "source_lifecycle:\n"
        "  state: ingested\n"
        "  freshness_state: fresh\n"
        "  last_attempt_state: ok\n"
        "  pipeline_stage: complete\n"
        "  adoption_state: accepted\n"
        "  emitted_page_ids: [page-one]\n",
    )
    errors: list[str] = []

    audit.audit_frontmatter(errors, [], WikiConfig(audit={}))

    assert f"{rel}: accepted adoption requires `accepted_ref`" in errors


def test_frontmatter_audit_rejects_flattened_nested_conflict(
    tmp_path, audit, monkeypatch
):
    rel = _seed_source_lifecycle_page(
        tmp_path,
        audit,
        monkeypatch,
        "source_last_attempt_state: ok\n"
        "source_lifecycle:\n"
        "  last_attempt_state: failed\n",
    )
    errors: list[str] = []

    audit.audit_frontmatter(errors, [], WikiConfig(audit={}))

    assert (
        f"{rel}: conflicting declarations for `last_attempt_state`; "
        "flattened and nested values must match"
    ) in errors


def test_frontmatter_audit_never_echoes_secret_shaped_invalid_state(
    tmp_path, audit, monkeypatch
):
    secret = "sk-" + "proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    rel = _seed_source_lifecycle_page(
        tmp_path,
        audit,
        monkeypatch,
        f"source_lifecycle:\n  state: {secret}\n",
    )
    errors: list[str] = []

    audit.audit_frontmatter(errors, [], WikiConfig(audit={}))
    rendered = "\n".join(errors)

    assert secret not in rendered
    assert (
        f"{rel}: invalid `source_lifecycle.state` value `<redacted:secret>`" in rendered
    )


# ---------------------------------------------------------------------------
# audit_stale_coverage: freshness for EVERY memory page
# ---------------------------------------------------------------------------


def _seed_memory_page(
    tmp_path, audit, monkeypatch, rel, *, stale_days, updated, extra=""
):
    page = tmp_path / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    fm = f"---\nvisibility: private_self\nupdated_at: {updated}\n"
    if stale_days is not None:
        fm += f"stale_after_days: {stale_days}\n"
    fm += extra + "---\n\n# page\n\nbody.\n"
    page.write_text(fm, encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: [rel])
    monkeypatch.setattr(audit, "primary_pages", lambda config: ())


def test_stale_coverage_warns_stale_outside_primary(tmp_path, audit, monkeypatch):
    _seed_memory_page(
        tmp_path,
        audit,
        monkeypatch,
        "memories/x/old.md",
        stale_days=7,
        updated="2020-01-01",
    )
    warnings: list[str] = []
    audit.audit_stale_coverage(warnings, WikiConfig())
    assert any("stale page" in w for w in warnings)


def test_stale_coverage_reports_gap_without_field(tmp_path, audit, monkeypatch):
    _seed_memory_page(
        tmp_path,
        audit,
        monkeypatch,
        "memories/x/nofield.md",
        stale_days=None,
        updated="2026-06-09",
    )
    warnings: list[str] = []
    audit.audit_stale_coverage(warnings, WikiConfig())
    assert any("no declared freshness" in w for w in warnings)


def test_stale_coverage_exempt_suppresses(tmp_path, audit, monkeypatch):
    _seed_memory_page(
        tmp_path,
        audit,
        monkeypatch,
        "memories/x/exempt.md",
        stale_days=None,
        updated="2026-06-09",
        extra="stale_exempt: true\n",
    )
    warnings: list[str] = []
    audit.audit_stale_coverage(warnings, WikiConfig())
    assert warnings == []


# ---------------------------------------------------------------------------
# audit_pii: private vs --public-export
# ---------------------------------------------------------------------------


def _seed_private_page_with_pii(tmp_path, audit, monkeypatch):
    page = tmp_path / "memories" / "pii.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(
        "---\nvisibility: private_self\n---\n\n# Page\n\nCPF: 529.982.247-25\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: ["memories/pii.md"])


def test_audit_pii_private_is_silent(tmp_path, audit, monkeypatch):
    # Personal private repo: PII in a private page produces neither error NOR warning.
    _seed_private_page_with_pii(tmp_path, audit, monkeypatch)
    errors: list[str] = []
    warnings: list[str] = []
    audit.audit_pii(errors, warnings, WikiConfig(), public_export=False)
    assert errors == []
    assert warnings == []


def test_audit_pii_public_export_promotes_to_error(tmp_path, audit, monkeypatch):
    _seed_private_page_with_pii(tmp_path, audit, monkeypatch)
    errors: list[str] = []
    warnings: list[str] = []
    audit.audit_pii(errors, warnings, WikiConfig(), public_export=True)
    assert any("cpf" in e for e in errors)
    assert warnings == []


def test_audit_pii_strict_mode_errors_in_private(tmp_path, audit, monkeypatch):
    # When the owner disables PII in private (opt-in), it becomes an error again.
    _seed_private_page_with_pii(tmp_path, audit, monkeypatch)
    errors: list[str] = []
    warnings: list[str] = []
    audit.audit_pii(
        errors,
        warnings,
        WikiConfig(private_sensitive_allowed=False),
        public_export=False,
    )
    assert any("private_sensitive_allowed=false" in e for e in errors)


def test_strict_local_requires_derived_link_to_exist(tmp_path, audit, monkeypatch):
    # Link to a nonexistent derived (gitignored) artifact:
    # tolerated by default, but an error in --strict-local.
    page = tmp_path / "memories" / "note.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    href = "../data/derived/wiki/missing.json"

    monkeypatch.setattr(audit, "STRICT_LOCAL", False)
    assert audit.local_link_target_exists("memories/note.md", href) is True

    monkeypatch.setattr(audit, "STRICT_LOCAL", True)
    assert audit.local_link_target_exists("memories/note.md", href) is False

    # If the artifact exists, --strict-local approves.
    real = tmp_path / "data/derived/wiki/present.json"
    real.parent.mkdir(parents=True, exist_ok=True)
    real.write_text("{}\n", encoding="utf-8")
    assert (
        audit.local_link_target_exists(
            "memories/note.md", "../data/derived/wiki/present.json"
        )
        is True
    )


def test_angle_destinations_are_classified_and_local_targets_still_checked(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    notes = tmp_path / "memories"
    notes.mkdir()
    (notes / "existing file).md").write_text("synthetic\n", encoding="utf-8")
    (notes / "folder").mkdir()

    def target(markdown):
        match = audit.MARKDOWN_LINK_RE.search(markdown)
        assert match, markdown
        return match.group(1)

    for link in (
        "[thread](<t3-thread://v2/example/123>)",
        '[web](<https://example.test/a)b> "synthetic title")',
        "[fragment](<#section>)",
    ):
        assert audit.local_link_target_path("memories/note.md", target(link)) is None
    for link in (
        "[local](<existing file).md#section>)",
        "[local](<existing%20file).md>)",
    ):
        assert audit.local_link_target_exists("memories/note.md", target(link))
    assert not audit.local_link_target_exists("memories/note.md", target("[missing](<missing file.md>)"))
    assert audit.local_link_target_is_directory("memories/note.md", target("[dir](<folder>)"))
    # A partial pair is not unwrapped to fabricate an external scheme.
    assert not audit.local_link_target_exists("memories/note.md", "<t3-thread://v2/example/123")


def test_clickable_link_audit_reports_missing_angle_local_not_external(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "link_audit_files", lambda config: ["note.md"])
    (tmp_path / "note.md").write_text(
        "[thread](<t3-thread://v2/example/123>)\n"
        "[missing](<missing file.md>)\n", encoding="utf-8")
    errors = []
    audit.audit_clickable_local_links(errors, WikiConfig())
    assert len(errors) == 1
    assert "missing file.md" in errors[0]


def test_direct_link_audit_uses_supplied_localized_config(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    monkeypatch.setattr(audit, 'link_audit_files', lambda config: ['note.md'])
    (tmp_path / 'memorias').mkdir()
    (tmp_path / 'memorias' / 'synthetic.md').write_text('synthetic\n')
    (tmp_path / 'note.md').write_text('See `memorias/synthetic.md` here.\n')
    defaults = WikiConfig()
    config = WikiConfig(paths={**defaults.paths, 'memory_root': 'memorias'})
    errors = []
    audit.audit_clickable_local_links(errors, config)
    assert any('local path must be a markdown link' in error for error in errors)


def test_context_instructions_keep_security_checks_but_not_page_graph_obligations(tmp_path, audit, monkeypatch):
    from tests.test_page_graph import _page, _write

    monkeypatch.setattr(audit, "ROOT", tmp_path)
    defaults = WikiConfig()
    config = WikiConfig(paths={**defaults.paths, "memory_root": "memorias"},
                        audit={**defaults.audit, "orphan_check": True, "reachability_check": True})
    _write(tmp_path / "AGENTS.md", "# Root instructions\n")
    _write(tmp_path / "memorias/index.md", _page("root", "root_index", "Root", ""))
    for name, file_name in (("one", "AGENTS.md"), ("two", "AGENTS.override.md")):
        _write(tmp_path / f"memorias/{name}/index.md", _page(name, "context_hub", name, ""))
        _write(tmp_path / f"memorias/{name}/{file_name}",
               f"# Instructions\n\nRead `{file_name}` in the target repository.\n")
    _write(tmp_path / "memorias/unpaired/AGENTS.md", "# Unpaired\n")
    _write(tmp_path / "memorias/note.md", "Read `AGENTS.md` in the target repository.\n")
    files = [p.relative_to(tmp_path).as_posix() for p in (tmp_path / "memorias").rglob("*.md")]
    monkeypatch.setattr(audit, "link_audit_files", lambda config: files)
    monkeypatch.setattr(audit, "markdown_files", lambda: files)
    monkeypatch.setattr(audit, "_scannable_text_files", lambda: files)
    graph_errors, link_errors, secret_errors, warnings = [], [], [], []
    audit.audit_page_graph(graph_errors, warnings, config)
    audit.audit_clickable_local_links(link_errors, config)
    assert not any("memorias/one/AGENTS.md" in error or "memorias/two/AGENTS.override.md" in error for error in graph_errors + link_errors)
    assert any("memorias/unpaired/AGENTS.md" in error for error in graph_errors)
    assert any("memorias/note.md" in error for error in link_errors)

    # Instruction classification must not remove files from secret scanning.
    instruction = tmp_path / "memorias/one/AGENTS.md"
    instruction.write_text(instruction.read_text() + "\nOPENAI_API_KEY=sk-" + "proj-" + "A" * 24 + "\n")
    audit.audit_secrets(secret_errors, config)
    assert any("memorias/one/AGENTS.md" in error for error in secret_errors)


def test_claude_instruction_in_indexed_context_is_not_a_memory_page_obligation(tmp_path, audit, monkeypatch):
    from tests.test_page_graph import _page, _write
    from wiki_core.context_policy import is_context_instruction as is_policy_instruction

    monkeypatch.setattr(audit, "ROOT", tmp_path)
    defaults = WikiConfig()
    config = WikiConfig(audit={**defaults.audit, "orphan_check": True, "reachability_check": True,
                               "min_outbound_links": 1})
    _write(tmp_path / "AGENTS.md", "# Root instructions\n")
    _write(tmp_path / "memories/index.md", _page("root", "root_index", "Root", ""))
    _write(tmp_path / "memories/example/index.md", _page("example", "context_hub", "Example", ""))
    _write(tmp_path / "memories/example/AGENTS.md", "# Instructions\n")
    _write(tmp_path / "memories/example/CLAUDE.md", "@AGENTS.md\n\nRead `AGENTS.md`.\n")
    _write(tmp_path / "memories/unindexed/CLAUDE.md", "@AGENTS.md\n")
    files = [p.relative_to(tmp_path).as_posix() for p in (tmp_path / "memories").rglob("*.md")]
    monkeypatch.setattr(audit, "link_audit_files", lambda config: files)
    graph_errors, link_errors, warnings = [], [], []
    audit.audit_page_graph(graph_errors, warnings, config)
    audit.audit_clickable_local_links(link_errors, config)
    assert not any("memories/example/CLAUDE.md" in item for item in graph_errors + link_errors + warnings)
    assert any("memories/unindexed/CLAUDE.md: orphan memory page" in item for item in graph_errors)
    assert any("memories/unindexed/CLAUDE.md: unreachable" in item for item in graph_errors)
    assert any("memories/unindexed/CLAUDE.md" in item for item in link_errors)
    assert not is_policy_instruction("memories/example/CLAUDE.md")


def test_external_angle_link_does_not_exempt_secret_or_public_pii_scan(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "link_audit_files", lambda config: ["memories/note.md"])
    monkeypatch.setattr(audit, "markdown_files", lambda: ["memories/note.md"])
    monkeypatch.setattr(audit, "_scannable_text_files", lambda: ["memories/note.md"])
    note = tmp_path / "memories/note.md"
    note.parent.mkdir()
    fake_key = "sk-" + "proj-" + "A" * 24
    note.write_text(
        "---\nvisibility: public\n---\n\n"
        f"[external](<https://example.test/{fake_key}/529.982.247-25>)\n",
        encoding="utf-8",
    )
    config = WikiConfig()
    link_errors, secret_errors, pii_errors, warnings = [], [], [], []
    audit.audit_clickable_local_links(link_errors, config)
    audit.audit_secrets(secret_errors, config)
    audit.audit_pii(pii_errors, warnings, config, public_export=True)
    assert link_errors == []
    assert secret_errors and pii_errors


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_the_words_of_the_owner_need_no_links_but_may_hold_no_secret(tmp_path, audit, monkeypatch, language):
    import datetime as dt

    from wiki_core.today_answers import Answered, write_answer

    audit.parse_frontmatter.cache_clear()
    page, person, sources = "memories/home/requests.md", "memories/people/marcelo.md", "memories/sources/index.md"
    for rel, page_type, body in (
        (person, "person", "# Marcelo\n"), (sources, "source_catalog", "# Sources\n"), (page, "context_note", ""),
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(
            f"---\npage_id: {Path(rel).stem}\npage_type: {page_type}\ntitle: {Path(rel).stem.capitalize()}\n---\n{body}",
            encoding="utf-8",
        )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "tracked_files", lambda: [page])
    monkeypatch.setattr(audit, "link_audit_files", lambda config: [page])
    monkeypatch.setattr(audit, "markdown_files", lambda: [person, page])
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {page})
    monkeypatch.setattr(audit, "_scannable_text_files", lambda: [page])
    config = WikiConfig(audit={
        **WikiConfig().audit, "mention_links_on_changed": "error", "operational_concept_links": {page: {sources: ["source"]}},
    })

    def errors_with(text: str) -> list[str]:
        (tmp_path / page).write_text(f"---\npage_type: context_note\n---\n\n- **Paint.** `paint`\n{text}\n", encoding="utf-8")
        errors: list[str] = []
        audit.audit_old_paths(errors, config)
        audit.audit_clickable_local_links(errors, config)
        audit.audit_entity_mention_links([], config, errors)
        audit.audit_operational_concept_links(errors, config)
        audit.audit_secrets(errors, config)
        return errors

    def answered(text: str) -> str:
        return "  - " + write_answer(Answered(at=dt.datetime(2026, 3, 18, 7, 12), text=text), language)

    said = f"Marcelo has the source in {audit.LEGACY_DOCS_PREFIXES[0]}x.md, see scripts/none.py, `memories/none.md` and [it](none.md)"
    assert errors_with(answered(said)) == []
    # The same words anywhere else, and a line that only looks like an answer, are still checked.
    for loose in (f"  - {said}", f"  - **Answered:** {said}", f"{answered(said)} {said}", f"{answered(said)}\n{said}"):
        found = "\n".join(errors_with(loose))
        for problem in (
            "old docs path reference", "markdown link target does not exist: `none.md`", "`memories/none.md`",
            "names known entities without a link: Marcelo", "operational concepts without links",
        ):
            assert problem in found, (loose, problem)
    # In the page, "_" is written with a bar before it, and that may not hide a token.
    for secret in ("ghp" + "_" + "Ab1" * 13, "sk-" + "proj-" + "A" * 24, "password=" + "Xk9_vQ2w_Lm7pR4t"):
        found = errors_with(answered(f"use {secret} there\nand tell me"))
        assert len(found) == 1 and found[0].startswith(f"{page}:6: possible ") and secret not in found[0], secret


# ---------------------------------------------------------------------------
# LOCAL_ARTIFACT_LINK_RE: extension coverage (.jsonl/.sqlite were escaping)
# ---------------------------------------------------------------------------


def test_local_artifact_link_re_matches_long_extensions(audit):
    # Regression: [a-z]{2,4} missed .jsonl and .sqlite links.
    assert audit.LOCAL_ARTIFACT_LINK_RE.search("[x](../data/derived/wiki/events.jsonl)")
    assert audit.LOCAL_ARTIFACT_LINK_RE.search("[x](../../data/raw/index.sqlite)")
    assert audit.LOCAL_ARTIFACT_LINK_RE.search("[x](../data/derived/wiki/cache.json)")
    assert audit.LOCAL_ARTIFACT_LINK_RE.search("[x](../data/raw/scan.PDF)")


def test_local_artifact_link_re_ignores_non_artifact_links(audit):
    # No extension -> not a file link the check cares about.
    assert audit.LOCAL_ARTIFACT_LINK_RE.search("[x](../data/derived/wiki/dir)") is None
    # Not under data/raw|derived.
    assert audit.LOCAL_ARTIFACT_LINK_RE.search("[x](../docs/nota.jsonl)") is None


def test_append_only_drive_artifact_links_are_ignored(tmp_path, audit, monkeypatch):
    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "markdown_files",
        lambda: [
            "memories/system/ingestion/events/e.md",
            "memories/system/log.md",
            "memories/example/note.md",
        ],
    )
    monkeypatch.setattr(audit, "tracked_files", lambda: [])
    (tmp_path / "memories/system/ingestion/events").mkdir(parents=True)
    (tmp_path / "memories/system").mkdir(parents=True, exist_ok=True)
    (tmp_path / "memories/example").mkdir(parents=True)
    artifact_link = "[artifact](../../data/raw/historical.json)"
    (tmp_path / "memories/system/ingestion/events/e.md").write_text(
        "---\n"
        "page_id: event-e\n"
        "page_type: ingestion_event\n"
        "---\n"
        f"# Event\n\nHistorical link to {artifact_link}.\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/log.md").write_text(
        "---\n"
        "page_id: system-log\n"
        "page_type: system_log\n"
        "---\n"
        f"# Log\n\nAppend-only historical link to {artifact_link}.\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/example/note.md").write_text(
        "---\n"
        "page_id: example-note\n"
        "page_type: source_catalog\n"
        "---\n"
        f"# Note\n\nCanonical page link to {artifact_link}.\n",
        encoding="utf-8",
    )

    warnings: list[str] = []
    audit.audit_drive_artifact_links(warnings, WikiConfig())

    assert warnings == [
        "1 link(s) to unversioned local artifact in 1 page(s); "
        "use an authorized stable external link or publish with `python3 scripts/wiki_drive_publish.py` "
        "within the authorized file and destination scope. "
        "Use --list-stale-gaps to list."
    ]


# ---------------------------------------------------------------------------
# audit_prompt_checksums: prompts must not drift silently
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name,data", [("original.renamed", b"%PDF-1.7\nFictional source.\n"),
    ("imagem original.md", b"\x89PNG\r\n\x1a\n\0source"), ("arquivo ç.bin", b"text\x00binary")])
def test_text_storage_blocks_tracked_source_and_keeps_application_resources(tmp_path, audit, monkeypatch, capsys, name, data):
    import json
    import yaml

    (tmp_path / "memories").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "apps/example").mkdir(parents=True)
    (tmp_path / "wiki.config.yaml").write_text(yaml.safe_dump({"audit": {
        "wiki_text_storage": {"enabled": True, "roots": ["memories", "docs"]}
    }}))
    original = tmp_path / "docs" / name
    original.write_bytes(data)
    (tmp_path / "apps/example/runtime.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00runtime")
    (tmp_path / "apps/example/index.ts").write_text('import image from "./runtime.png";\n')
    (tmp_path / "memories/index.md").write_text("# Wiki\n\nText with an [external source](https://example.invalid/source).\n")
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--only", "drive_artifact_links", "--check"])
    assert audit.main() == 1
    output = capsys.readouterr().out
    assert "docs/" + name in output and "apps/example/runtime.png" not in output
    # A source is not made appropriate by Git-tracking it or by renaming it.
    original.unlink()
    (tmp_path / "docs/contract.json").write_text(json.dumps({"schema": "example", "version": 1}))
    assert audit.main() == 0
    assert "0 error(s)" in capsys.readouterr().out


def test_text_storage_blocks_catalogued_text_capture_without_deleting_it(tmp_path, audit, monkeypatch):
    import json

    (tmp_path / "docs").mkdir()
    (tmp_path / "data").mkdir()
    source = tmp_path / "docs/source-capture.json"
    source.write_text('{"source": "fictional complete capture"}\n')
    (tmp_path / "data/drive_artifacts_manifest.json").write_text(json.dumps({"files": {
        "source-capture.json": {"source_path": "docs/source-capture.json",
                                "view_url": "https://example.invalid/source"}
    }}))
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    cfg = WikiConfig(audit={"wiki_text_storage": {"enabled": True, "roots": ["docs"]}})
    errors = []
    audit.audit_wiki_text_storage(errors, cfg)
    assert len(errors) == 1 and "docs/source-capture.json" in errors[0]
    assert source.read_text() == '{"source": "fictional complete capture"}\n'


@pytest.mark.parametrize("policy", [True, {"enabled": "yes", "roots": ["docs"]},
    {"enabled": True, "roots": ["../outside"]}, {"enabled": True, "roots": ["docs", "docs"]},
    {"enabled": True, "roots": []}, {"enabled": True, "roots": ["docs"], "waiver": True}])
def test_text_storage_invalid_policy_refuses(policy, audit):
    errors = []
    audit.audit_wiki_text_storage(errors, WikiConfig(audit={"wiki_text_storage": policy}))
    assert errors and "wiki_text_storage" in errors[0]


def test_text_storage_checks_ignored_files_only_inside_explicit_content_roots(tmp_path, audit, monkeypatch):
    (tmp_path / "docs").mkdir()
    (tmp_path / "apps/runtime").mkdir(parents=True)
    (tmp_path / ".gitignore").write_text("*.pdf\n")
    (tmp_path / "docs/original.pdf").write_bytes(b"%PDF-1.7\n")
    (tmp_path / "apps/runtime/manual.pdf").write_bytes(b"%PDF-1.7\n")
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    errors = []
    audit.audit_wiki_text_storage(errors, WikiConfig(audit={"wiki_text_storage": {"enabled": True, "roots": ["docs"]}}))
    assert len(errors) == 1 and "docs/original.pdf" in errors[0]


def test_text_storage_does_not_follow_symlink_or_read_fifo(tmp_path, audit, monkeypatch):
    import os
    (tmp_path / "docs").mkdir()
    (tmp_path / "target.txt").write_text("implementation resource\n")
    (tmp_path / "docs/link.md").symlink_to(tmp_path / "target.txt")
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "docs/source.fifo"
        fifo.write_text("formerly regular\n")
        subprocess.run(["git", "add", "docs/source.fifo"], cwd=tmp_path, check=True, capture_output=True)
        fifo.unlink()
        os.mkfifo(fifo)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    errors = []
    audit.audit_wiki_text_storage(errors, WikiConfig(audit={"wiki_text_storage": {"enabled": True, "roots": ["docs"]}}))
    assert any("docs/link.md" in e for e in errors)
    if hasattr(os, "mkfifo"):
        assert any("docs/source.fifo" in e for e in errors)


@pytest.mark.parametrize("manifest", ['not json', '[]', '{"files": []}', '{"files": {"source": false}}'])
def test_text_storage_refuses_unreadable_catalog_without_mutating_it(tmp_path, audit, monkeypatch, manifest):
    (tmp_path / "docs").mkdir()
    (tmp_path / "data").mkdir()
    path = tmp_path / "data/drive_artifacts_manifest.json"
    path.write_text(manifest)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    errors = []
    audit.audit_wiki_text_storage(errors, WikiConfig(audit={"wiki_text_storage": {"enabled": True, "roots": ["docs"]}}))
    assert len(errors) == 1 and "manifest" in errors[0]
    assert path.read_text() == manifest


@pytest.mark.parametrize("declared", [None, 2, "", "docs/./capture.json", "../capture.json",
    "docs//capture.json", "docs/../capture.json", "docs/capture.json\x00"])
def test_text_storage_refuses_malformed_declared_source_path(tmp_path, audit, monkeypatch, declared):
    import json

    (tmp_path / "docs").mkdir()
    (tmp_path / "data").mkdir()
    source = tmp_path / "docs/capture.json"
    source.write_text('{"capture": "fictional"}\n')
    manifest = tmp_path / "data/drive_artifacts_manifest.json"
    original = json.dumps({"files": {"capture": {"source_path": declared}}})
    manifest.write_text(original)
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    errors = []
    audit.audit_wiki_text_storage(errors, WikiConfig(audit={"wiki_text_storage": {"enabled": True, "roots": ["docs"]}}))
    assert len(errors) == 1 and "manifest" in errors[0]
    assert manifest.read_text() == original and source.read_text() == '{"capture": "fictional"}\n'


@pytest.mark.parametrize("kind", ["legacy-absent", "external-posix", "external-windows", "inside-absolute"])
def test_text_storage_preserves_catalog_compatibility_and_guards_local_absolute(tmp_path, audit, monkeypatch, kind):
    import json

    (tmp_path / "docs").mkdir()
    (tmp_path / "data").mkdir()
    source = tmp_path / "docs/capture.json"
    source.write_text('{"capture": "fictional"}\n')
    entry = {"view_url": "https://example.invalid/source"}
    if kind != "legacy-absent":
        entry["source_path"] = {"external-posix": str(tmp_path.parent / "outside/capture.json"),
            "external-windows": r"C:\external\capture.json", "inside-absolute": str(source)}[kind]
    (tmp_path / "data/drive_artifacts_manifest.json").write_text(json.dumps({"files": {"capture": entry}}))
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    errors = []
    audit.audit_wiki_text_storage(errors, WikiConfig(audit={"wiki_text_storage": {"enabled": True, "roots": ["docs"]}}))
    if kind == "inside-absolute":
        assert len(errors) == 1 and "docs/capture.json" in errors[0]
    else:
        assert errors == []


def _seed_prompts(
    tmp_path, audit, monkeypatch, *, checksums: str | None, prompt_text="prompt body\n"
):
    prompts_dir = tmp_path / "wiki_core/llm/prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    (prompts_dir / "context_deep_read.v1.md").write_text(prompt_text, encoding="utf-8")
    if checksums is not None:
        (prompts_dir / ".checksums").write_text(checksums, encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    return prompts_dir


def _sha256_of(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_prompt_checksums_match_passes(tmp_path, audit, monkeypatch):
    body = "prompt body\n"
    line = f"{_sha256_of(body)}  context_deep_read.v1.md\n"
    _seed_prompts(tmp_path, audit, monkeypatch, checksums=line, prompt_text=body)
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert errors == []


def test_prompt_checksums_mismatch_is_error(tmp_path, audit, monkeypatch):
    # The prompt changed but the pinned sha did not: conscious-decision gate fires.
    line = f"{'0' * 64}  context_deep_read.v1.md\n"
    _seed_prompts(tmp_path, audit, monkeypatch, checksums=line)
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert any("checksum mismatch" in e for e in errors)


def test_prompt_checksums_missing_file_is_error(tmp_path, audit, monkeypatch):
    _seed_prompts(tmp_path, audit, monkeypatch, checksums=None)
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert any("missing prompt checksums file" in e for e in errors)


def test_prompt_checksums_unpinned_prompt_is_error(tmp_path, audit, monkeypatch):
    body = "prompt body\n"
    line = f"{_sha256_of(body)}  context_deep_read.v1.md\n"
    prompts_dir = _seed_prompts(
        tmp_path, audit, monkeypatch, checksums=line, prompt_text=body
    )
    (prompts_dir / "new_prompt.v1.md").write_text("new\n", encoding="utf-8")
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert any("new_prompt.v1.md" in e and "not pinned" in e for e in errors)


def test_prompt_checksums_pinned_but_missing_prompt_is_error(
    tmp_path, audit, monkeypatch
):
    body = "prompt body\n"
    lines = (
        f"{_sha256_of(body)}  context_deep_read.v1.md\n"
        f"{'1' * 64}  gone_prompt.v1.md\n"
    )
    _seed_prompts(tmp_path, audit, monkeypatch, checksums=lines, prompt_text=body)
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert any("gone_prompt.v1.md" in e and "does not exist" in e for e in errors)


def test_prompt_checksums_invalid_line_is_error(tmp_path, audit, monkeypatch):
    _seed_prompts(
        tmp_path, audit, monkeypatch, checksums="not-a-sha context_deep_read.v1.md\n"
    )
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert any("invalid checksum line" in e for e in errors)


def test_repo_prompt_checksums_are_current(audit):
    # The VERSIONED .checksums must match the real prompts of this repo: if this
    # fails, a prompt changed without updating the pin (or vice versa).
    errors: list[str] = []
    audit.audit_prompt_checksums(errors)
    assert errors == []


def test_declared_perspectives_must_exist(tmp_path, audit, monkeypatch):
    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "markdown_files",
        lambda: [
            "memories/example/index.md",
            "memories/system/input-channels/repository.md",
            "memories/system/perspectives/technical.md",
            "memories/sources/config/example.md",
        ],
    )
    (tmp_path / "memories/example").mkdir(parents=True)
    (tmp_path / "memories/system/input-channels").mkdir(parents=True)
    (tmp_path / "memories/system/perspectives").mkdir(parents=True)
    (tmp_path / "memories/sources/config").mkdir(parents=True)
    (tmp_path / "memories/example/index.md").write_text(
        "---\n"
        "page_id: root-example\n"
        "page_type: root_entity\n"
        "perspective_bundle_required:\n"
        "  - perspective-technical\n"
        "perspective_bundle_optional:\n"
        "  - perspective-missing-root\n"
        "---\n"
        "# Example\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/input-channels/repository.md").write_text(
        "---\n"
        "page_id: channel-repository\n"
        "page_type: input_channel\n"
        "perspectives_required:\n"
        "  - perspective-technical\n"
        "perspectives_optional:\n"
        "  - perspective-missing-channel\n"
        "---\n"
        "# Repository\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/perspectives/technical.md").write_text(
        "---\n"
        "page_id: perspective-technical\n"
        "page_type: perspective\n"
        "---\n"
        "# Technical\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/sources/config/example.md").write_text(
        "---\n"
        "page_id: source-config-example\n"
        "page_type: source_config\n"
        "perspectives_required:\n"
        "  - perspective-technical\n"
        "  - perspective-missing\n"
        "---\n"
        "# Example\n",
        encoding="utf-8",
    )

    errors: list[str] = []
    config = WikiConfig(
        audit={**WikiConfig().audit, "perspective_coverage_check": True},
        root_entity={
            **WikiConfig().root_entity,
            "perspective_bundle": {
                "required": ["perspective-technical", "perspective-missing-config"],
                "optional": [],
            },
        },
    )
    audit.audit_source_config_perspectives(errors, config)

    assert errors == [
        "config root_entity.perspective_bundle.required `perspective-missing-config` is not a perspective page",
        "memories/system/input-channels/repository.md: perspectives_optional `perspective-missing-channel` is not a perspective page",
        "memories/example/index.md: perspective_bundle_optional `perspective-missing-root` is not a perspective page",
        "memories/sources/config/example.md: perspectives_required `perspective-missing` is not a perspective page",
    ]


def test_append_only_entity_mentions_are_ignored_when_changed(
    tmp_path, audit, monkeypatch
):
    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "changed_paths_for_audit",
        lambda: {
            "memories/system/ingestion/events/e.md",
            "memories/system/ingestion/events/legacy.md",
            "memories/system/log.md",
        },
    )
    monkeypatch.setattr(
        audit,
        "markdown_files",
        lambda: [
            "memories/people/marcelo.md",
            "memories/system/ingestion/events/e.md",
            "memories/system/ingestion/events/legacy.md",
            "memories/system/log.md",
        ],
    )
    (tmp_path / "memories/people").mkdir(parents=True)
    (tmp_path / "memories/system/ingestion/events").mkdir(parents=True)
    (tmp_path / "memories/system").mkdir(parents=True, exist_ok=True)
    (tmp_path / "memories/people/marcelo.md").write_text(
        "---\n"
        "page_id: person-marcelo\n"
        "page_type: person\n"
        "title: Marcelo\n"
        "---\n"
        "# Marcelo\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/ingestion/events/e.md").write_text(
        "---\n"
        "page_id: event-e\n"
        "page_type: ingestion_event\n"
        "---\n"
        "# Event\n\nMarcelo appeared in extracted source text.\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/ingestion/events/legacy.md").write_text(
        "---\n"
        "page_id: legacy-event\n"
        "page_type: source_catalog\n"
        "---\n"
        "# Legacy Event\n\nMarcelo appeared in a legacy normalized event.\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/log.md").write_text(
        "---\n"
        "page_id: system-log\n"
        "page_type: system_log\n"
        "---\n"
        "# Log\n\nMarcelo appeared in an append-only historical entry.\n",
        encoding="utf-8",
    )

    warnings: list[str] = []
    errors: list[str] = []
    config = WikiConfig(
        audit={**WikiConfig().audit, "mention_links_on_changed": "error"}
    )
    audit.audit_entity_mention_links(warnings, config, errors)

    assert errors == []
    assert warnings == []


def test_changed_canonical_page_entity_mentions_still_error(
    tmp_path, audit, monkeypatch
):
    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "changed_paths_for_audit",
        lambda: {"memories/example/note.md"},
    )
    monkeypatch.setattr(
        audit,
        "markdown_files",
        lambda: [
            "memories/people/marcelo.md",
            "memories/example/note.md",
        ],
    )
    (tmp_path / "memories/people").mkdir(parents=True)
    (tmp_path / "memories/example").mkdir(parents=True)
    (tmp_path / "memories/people/marcelo.md").write_text(
        "---\n"
        "page_id: person-marcelo\n"
        "page_type: person\n"
        "title: Marcelo\n"
        "---\n"
        "# Marcelo\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/example/note.md").write_text(
        "---\n"
        "page_id: example-note\n"
        "page_type: source_catalog\n"
        "---\n"
        "# Note\n\nMarcelo is part of this canonical page and must be linked.\n",
        encoding="utf-8",
    )

    warnings: list[str] = []
    errors: list[str] = []
    config = WikiConfig(
        audit={**WikiConfig().audit, "mention_links_on_changed": "error"}
    )
    audit.audit_entity_mention_links(warnings, config, errors)

    assert warnings == []
    assert errors == [
        "memories/example/note.md: names known entities without a link: Marcelo (memories/people/marcelo.md)"
    ]


def test_append_only_directory_links_are_ignored(tmp_path, audit, monkeypatch):
    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "link_audit_files",
        lambda _config: [
            "memories/system/ingestion/events/e.md",
            "memories/system/ingestion/events/legacy.md",
            "memories/system/log.md",
            "memories/example/note.md",
        ],
    )
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "memories/system/ingestion/events").mkdir(parents=True)
    (tmp_path / "memories/system").mkdir(parents=True, exist_ok=True)
    (tmp_path / "memories/example").mkdir(parents=True)
    (tmp_path / "memories/system/ingestion/events/e.md").write_text(
        "---\n"
        "page_id: event-e\n"
        "page_type: ingestion_event\n"
        "---\n"
        "# Event\n\nHistorical link to [docs](../../../../docs/).\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/ingestion/events/legacy.md").write_text(
        "---\n"
        "page_id: legacy-event\n"
        "page_type: source_catalog\n"
        "---\n"
        "# Legacy Event\n\nLegacy event link to [docs](../../../../docs/).\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/system/log.md").write_text(
        "---\n"
        "page_id: system-log\n"
        "page_type: system_log\n"
        "---\n"
        "# Log\n\nAppend-only historical link to [docs](../../docs/).\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/example/note.md").write_text(
        "---\n"
        "page_id: example-note\n"
        "page_type: source_catalog\n"
        "---\n"
        "# Note\n\nCanonical page link to [docs](../../docs/).\n",
        encoding="utf-8",
    )

    warnings: list[str] = []
    audit.audit_obsidian_directory_links(warnings, WikiConfig())

    assert warnings == [
        "1 markdown link(s) point to directories in 1 file(s); "
        "link README.md/index.md for Obsidian navigation. Use --list-stale-gaps to list."
    ]


# ---------------------------------------------------------------------------
# parse_frontmatter memoization (perf): cached per path, cleared in main()
# ---------------------------------------------------------------------------


def test_parse_frontmatter_is_memoized_per_path(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    audit.parse_frontmatter.cache_clear()
    path = tmp_path / "page.md"
    path.write_text(VALID_FRONTMATTER, encoding="utf-8")
    first, _ = audit.parse_frontmatter(path)
    assert first["page_id"] == "test-page"

    # Rewrite the file: the memoized parse still returns the cached value...
    path.write_text(
        VALID_FRONTMATTER.replace("test-page", "other-page"), encoding="utf-8"
    )
    cached, _ = audit.parse_frontmatter(path)
    assert cached["page_id"] == "test-page"
    assert audit.parse_frontmatter.cache_info().hits >= 1

    # ...until cache_clear() (main() clears it on every invocation).
    audit.parse_frontmatter.cache_clear()
    fresh, _ = audit.parse_frontmatter(path)
    assert fresh["page_id"] == "other-page"


def test_main_clears_parse_frontmatter_cache(audit):
    # The lru_cache wrapper must expose cache_clear and main() must call it; we
    # assert the wiring textually to avoid running the full audit here.
    assert hasattr(audit.parse_frontmatter, "cache_clear")
    source = WIKI_AUDIT_PATH.read_text(encoding="utf-8")
    assert "parse_frontmatter.cache_clear()" in source


def test_audit_pii_public_visibility_errors_without_export(
    tmp_path, audit, monkeypatch
):
    # A page marked public (public_candidate) blocks PII even without --public-export.
    page = tmp_path / "memories" / "pub.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(
        "---\nvisibility: public_candidate\n---\n\n# Page\n\nCPF: 529.982.247-25\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: ["memories/pub.md"])
    errors: list[str] = []
    warnings: list[str] = []
    audit.audit_pii(errors, warnings, WikiConfig(), public_export=False)
    assert any("cpf" in e for e in errors)


# ---------------------------------------------------------------------------
# Config-driven layout: English defaults + pt-pinned compatibility
# ---------------------------------------------------------------------------


def test_local_path_regexes_follow_configured_roots(audit):
    prefix_re, inline_re, bare_re = audit._compile_local_path_regexes(WikiConfig())
    # English defaults: memories/docs/data/scripts/.github/.skills.
    assert bare_re.search("see memories/system/log.md here")
    assert prefix_re.match("memories/system/log.md")
    assert inline_re.search("`memories/system/log.md`")
    # The pt layout is NOT baked in: it only matches when configured.
    assert bare_re.search("see memorias/sistema/log.md here") is None
    assert prefix_re.match("memorias/sistema/log.md") is None


def test_ontology_dir_vocabulary_accepts_en_and_pt_dirnames(audit):
    en = WikiConfig()
    assert audit.ontology_dir_for("memories/people/ana.md", en) == "memories/people"
    assert "person" in audit.ONTOLOGY_DIRNAME_TYPES["people"]
    # Compatibility superset: pt dirnames share the same page-type vocabulary.
    assert (
        audit.ONTOLOGY_DIRNAME_TYPES["pessoas"]
        == audit.ONTOLOGY_DIRNAME_TYPES["people"]
    )
    assert (
        audit.ONTOLOGY_DIRNAME_TYPES["fontes"]
        == audit.ONTOLOGY_DIRNAME_TYPES["sources"]
    )
    # A file directly under the memory root is not an ontology page.
    assert audit.ontology_dir_for("memories/people", en) is None
    assert audit.ontology_dir_for("docs/people/x.md", en) is None


@pytest.mark.parametrize(
    ("memory_root", "calendar_dir", "initiatives_dir"),
    [
        ("memories", "calendar", "initiatives"),
        ("memorias", "calendario", "iniciativas"),
    ],
)
def test_page_type_registry_overrides_legacy_ontology_directory_vocabulary(
    tmp_path,
    audit,
    monkeypatch,
    memory_root,
    calendar_dir,
    initiatives_dir,
):
    paths = {**WikiConfig().paths, "memory_root": memory_root}
    config = WikiConfig(
        language="pt" if memory_root == "memorias" else "en",
        paths=paths,
        audit={"page_type_registry_check": True},
    )
    (tmp_path / "wiki.config.yaml").write_text(
        f"repo_id: registry-authority\npaths:\n  memory_root: {memory_root}\n",
        encoding="utf-8",
    )
    registry = tmp_path / "wiki.page-types.yaml"
    registry.write_text(
        "schema_version: wiki_page_types.v1\n"
        "page_types:\n"
        "  meeting:\n"
        "    template: none\n"
        "    template_none_reason: synthetic registry authority test\n"
        f"    allowed_dirs: [{memory_root}/{calendar_dir}]\n"
        "    required_frontmatter: [page_id, page_type]\n"
        "  project:\n"
        "    template: none\n"
        "    template_none_reason: synthetic registry authority test\n"
        f"    allowed_dirs: [{memory_root}/{initiatives_dir}]\n"
        "    required_frontmatter: [page_id, page_type]\n",
        encoding="utf-8",
    )

    relations = "".join(f"{key}: []\n" for key in sorted(audit.RELATION_KEYS))
    rels = [
        f"{memory_root}/{calendar_dir}/weekly.md",
        f"{memory_root}/{initiatives_dir}/migration.md",
    ]
    for rel, page_type in zip(rels, ("meeting", "project"), strict=True):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            f"page_id: {page_type}-registry-authority\n"
            f"page_type: {page_type}\n"
            "context: system\n"
            "visibility: private_self\n"
            "updated_at: 2026-08-28\n"
            "stale_after_days: 3650\n"
            "sources_policy: required\n"
            "gate: github_pr\n"
            "sensitive_data_policy: private_sensitive_allowed\n"
            f"{relations}"
            "---\n\n# Registry authority\n",
            encoding="utf-8",
        )

    audit.parse_frontmatter.cache_clear()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: rels)
    monkeypatch.setattr(audit, "primary_pages", lambda _config: ())
    errors: list[str] = []
    warnings: list[str] = []

    audit.audit_frontmatter(errors, warnings, config)
    audit.audit_page_type_registry(errors, config)

    assert errors == []
    assert warnings == []


def test_relation_prefixes_accept_en_and_pt_generated_ids(audit):
    # Superset: pt repos keep generating pt ids; en repos generate en ids.
    assert "person-" in audit.RELATION_PREFIXES["owner"]
    assert "pessoa-" in audit.RELATION_PREFIXES["owner"]
    assert "root-" in audit.RELATION_PREFIXES["owner"]
    assert "sources-" in audit.RELATION_PREFIXES["source_refs"]
    assert "decision-" in audit.RELATION_PREFIXES["decisions"]
    assert "decisao-" in audit.RELATION_PREFIXES["decisions"]


PT_LAYOUT_CONFIG = """\
repo_id: pt-fixture
language: pt
contexts: financeiro
default_context: sistema
paths:
  memory_root: memorias
  references_root: docs/referencias
  system_dirname: sistema
  ingest_dirname: ingestao
  events_dirname: eventos
  archive_dirname: arquivo
  decisions_dirname: decisoes
  actions_dirname: acoes
  pending_actions_filename: pendentes.md
  sources_dirname: fontes
  operation_page: memorias/operacao.md
  command_reference_page: memorias/sistema/wiki/referencia-comandos.md
  wiki_coverage_page: memorias/sistema/cobertura-wiki.md
audit:
  core_pages:
    - memorias/index.md
    - memorias/sistema/log.md
"""


@pytest.mark.parametrize("prior", [None, "stale page", "stale outside freshness impact (reported, nonblocking)"])
def test_operation_age_warns_once_but_still_checks_shape(tmp_path, audit, monkeypatch, prior):
    config = WikiConfig()
    rel = str(config.paths["operation_page"])
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text("---\npage_id: operation\npage_type: dashboard\ncontext: system\n"
                    "visibility: private_self\ngate: github_pr\nsources_policy: synthetic\n"
                    "sensitive_data_policy: private_sensitive_allowed\n"
                    "updated_at: 2000-01-01\nstale_after_days: 1\npurpose: Synthetic operation\n---\n")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    warnings = [] if prior is None else [f"{rel}: {prior}"]
    errors = []
    audit.audit_operation_page(errors, warnings, config)
    assert not errors
    assert warnings == [f"{rel}: {prior or 'operation cockpit is not from today'}"]
    path.write_text(path.read_text().replace("stale_after_days: 1", "stale_after_days: 2"))
    audit.parse_frontmatter.cache_clear()
    audit.audit_operation_page(errors, warnings, config)
    assert any("stale_after_days must be 1" in error for error in errors)


def test_pt_pinned_layout_keeps_localized_repo_working(tmp_path, audit, monkeypatch):
    """Localized-layout compat: a repo pinning the pt layout in wiki.config.yaml
    must drive every gate to the pt paths (nothing falls back to the en defaults)."""
    (tmp_path / "wiki.config.yaml").write_text(PT_LAYOUT_CONFIG, encoding="utf-8")
    config = load_config(tmp_path)
    monkeypatch.setattr(audit, "ROOT", tmp_path)

    # Required pages: pinned pt core + pt context hubs.
    assert audit.primary_pages(config) == [
        "memorias/index.md",
        "memorias/sistema/log.md",
        "memorias/financeiro/index.md",
    ]

    # Ontology dirs resolve under the pt memory root.
    assert (
        audit.ontology_dir_for("memorias/pessoas/ana.md", config) == "memorias/pessoas"
    )

    # Local-path regexes rebuild around the pt roots.
    _, _, bare_re = audit._compile_local_path_regexes(config)
    assert bare_re.search("ver memorias/sistema/log.md")
    assert bare_re.search("see memories/system/log.md") is None

    # Operation cockpit gate points at memorias/operacao.md.
    errors: list[str] = []
    audit.audit_operation_page(errors, [], config)
    assert any(
        e.startswith("memorias/operacao.md: missing operation cockpit") for e in errors
    )

    # Ingestion gate fails loud at the pt events dir.
    errors = []
    audit.audit_ingestion_events(errors, config)
    assert errors == [
        "memorias/sistema/ingestao/eventos: missing normalized event directory"
    ]

    # Command-reference gate targets the pt page (fail loud: CLIs exist, page missing).
    monkeypatch.setattr(audit, "tracked_files", lambda: ["scripts/wiki_a.py"])
    errors = []
    audit.audit_command_reference(errors, config)
    assert errors and errors[0].startswith(
        "memorias/sistema/wiki/referencia-comandos.md: missing command reference page"
    )


def test_command_reference_discovers_repo_local_wiki_clis(
    tmp_path, audit, monkeypatch
):
    reference = tmp_path / "memories/system/command-reference.md"
    reference.parent.mkdir(parents=True)
    reference.write_text(
        "# Commands\n\n- `wiki_public.py`\n- `wiki_private.py`\n",
        encoding="utf-8",
    )
    config = WikiConfig(
        paths={
            **WikiConfig().paths,
            "command_reference_page": "memories/system/command-reference.md",
        }
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "tracked_files",
        lambda: [
            "scripts/wiki_public.py",
            "private/scripts/wiki_private.py",
        ],
    )
    errors: list[str] = []

    audit.audit_command_reference(errors, config)

    assert errors == []


# ---------------------------------------------------------------------------
# Existing action lifecycle changes require a receipt chain
# ---------------------------------------------------------------------------


def _action_document(state: str) -> str:
    return (
        "---\n"
        "page_id: action-audit-synthetic\n"
        "page_type: action\n"
        "title: Synthetic action\n"
        "context: example\n"
        "visibility: private_self\n"
        "updated_at: 2026-07-11\n"
        "stale_after_days: 30\n"
        f"action_state: {state}\n"
        "next_action: Review synthetic evidence.\n"
        "owner_kind: unassigned\n"
        "created_at: 2026-07-10\n"
        "priority: normal\n"
        "attention_basis: Synthetic audit coverage.\n"
        "source_refs: []\n"
        "moc_parent: memories/index.md\n"
        "---\n\n"
        "# Synthetic action\n"
    )


def test_action_transition_audit_rejects_manual_state_edit(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-audit-synthetic.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _action_document("open")
    path.write_text(_action_document("in_progress"), encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{rel}: action_state changed without a transition receipt "
        "[missing_action_transition_receipt]"
    ]


def test_action_transition_audit_rejects_manual_governed_support_edit(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-audit-synthetic.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _action_document("open")
    path.write_text(
        previous.replace(
            "next_action: Review synthetic evidence.",
            "next_action: Bypass the governed writer.",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{rel}: governed action support changed without a transition receipt "
        "[missing_action_transition_receipt]"
    ]


def test_action_transition_audit_follows_page_id_across_rename(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-renamed.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _action_document("open")
    path.write_text(_action_document("in_progress"), encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {
            "action-audit-synthetic": (
                ("memories/actions/action-old-name.md", previous),
            )
        },
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{rel}: action_state changed without a transition receipt "
        "[missing_action_transition_receipt]"
    ]
def test_action_transition_audit_blocks_deletion_but_allows_identity_preserving_move(
    tmp_path, monkeypatch, audit
):
    old_rel = "memories/actions/action-old-name.md"
    previous = _action_document("open")
    base = {"action-audit-synthetic": ((old_rel, previous),)}
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "_base_action_texts_by_page_id", lambda: base)
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {old_rel})
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{old_rel}: only an action already canonically terminal at the "
        "audit base can be retired; transition it with a receipt "
        "and approve that change before deleting the page "
        "[action_page_deleted]"
    ]

    new_rel = "memories/actions/action-new-name.md"
    new_path = tmp_path / new_rel
    new_path.parent.mkdir(parents=True)
    new_path.write_text(previous, encoding="utf-8")
    monkeypatch.setattr(
        audit,
        "changed_paths_for_audit",
        lambda: {old_rel, new_rel},
    )
    errors = []

    audit.audit_action_state_transitions(errors)

    assert errors == []


@pytest.mark.parametrize("state", ["done", "cancelled"])
def test_action_retirement_accepts_terminal_writer_contract_from_base(
    tmp_path, monkeypatch, audit, state
):
    from wiki_core.action_transition import transition_action_page

    rel = "memories/actions/action-retired.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text(_action_document("open"), encoding="utf-8")
    receipt_field = "completion_receipt" if state == "done" else "cancellation_receipt"
    transition_action_page(
        tmp_path,
        rel,
        state,
        recorded_at="2026-07-11T15:00:00Z",
        **{receipt_field: "Synthetic terminal outcome approved."},
    )
    previous = path.read_text(encoding="utf-8")
    path.unlink()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == []


@pytest.mark.parametrize(
    "state", ["open", "in_progress", "blocked", "waiting_human", "invalid", "legacy_done"]
)
def test_action_retirement_rejects_nonterminal_base(tmp_path, monkeypatch, audit, state):
    rel = "memories/actions/action-retired.md"
    previous = _action_document(state)
    if state == "legacy_done":
        previous = previous.replace("action_state: legacy_done", "status: done")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert len(errors) == 1 and "[action_page_deleted]" in errors[0]


def test_action_retirement_rejects_cancel_and_delete_in_one_proposal(
    tmp_path, monkeypatch, audit
):
    from wiki_core.action_transition import transition_action_page

    rel = "memories/actions/action-retired.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _action_document("open")
    path.write_text(previous, encoding="utf-8")
    transition_action_page(
        tmp_path,
        rel,
        "cancelled",
        cancellation_receipt="Synthetic retirement requested.",
        recorded_at="2026-07-11T15:00:00Z",
    )
    path.unlink()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert len(errors) == 1 and "[action_page_deleted]" in errors[0]


@pytest.mark.parametrize(
    ("extra", "code"),
    [
        ("", "invalid_action_lifecycle_contract"),
        (
            "completion_receipt: Synthetic completion.\n"
            "completed_at: 2026-07-11T15:00:00Z\n"
            "action_state_history: malformed\n",
            "invalid_base_action_history",
        ),
    ],
)
def test_action_retirement_rejects_invalid_terminal_base(
    tmp_path, monkeypatch, audit, extra, code
):
    rel = "memories/actions/action-retired.md"
    previous = _action_document("done").replace(
        "next_action: Review synthetic evidence.\n", extra
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert len(errors) == 1 and f"[{code}]" in errors[0]


def test_action_retirement_rejects_ambiguous_terminal_identity(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-retired.md"
    other = "memories/actions/action-duplicate.md"
    previous = _action_document("done").replace(
        "next_action: Review synthetic evidence.\n",
        "completion_receipt: Synthetic completion.\n"
        "completed_at: 2026-07-11T15:00:00Z\n",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel, other})
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous), (other, previous))},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert len(errors) == 2
    assert all("[ambiguous_base_action_identity]" in error for error in errors)


def test_action_transition_audit_accepts_central_writer_receipt(
    tmp_path, monkeypatch, audit
):
    from wiki_core.action_transition import transition_action_page

    rel = "memories/actions/action-audit-synthetic.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _action_document("open")
    path.write_text(previous, encoding="utf-8")
    transition_action_page(
        tmp_path,
        rel,
        "in_progress",
        recorded_at="2026-07-11T15:00:00Z",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == []


def test_action_transition_audit_uses_verified_one_time_adoption_baseline(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-audit-synthetic.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    adopted = _action_document("waiting_human")
    path.write_text(adopted, encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "_action_adoption_baseline",
        lambda errors, config: ("baseline-commit", False),
    )
    monkeypatch.setattr(
        audit,
        "_action_candidate_texts_by_path_at_ref",
        lambda ref: {rel: adopted},
    )
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == []


def test_action_adoption_receipt_is_byte_immutable_after_the_first_pr(
    tmp_path, monkeypatch, audit
):
    rel = audit.ACTION_ADOPTION_RECEIPT_PATH
    path = tmp_path / rel
    path.write_text("schema_version: wiki_action_transition_adoption.v1\n", encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "_text_at_audit_base",
        lambda candidate: (
            "schema_version: wiki_action_transition_adoption.v1"
            if candidate == rel
            else None
        ),
    )
    errors: list[str] = []

    baseline, invalid = audit._action_adoption_baseline(errors, WikiConfig())

    assert baseline is None and invalid is True
    assert errors == [
        f"{rel}: action adoption receipt is immutable "
        "[action_adoption_receipt_rewritten]"
    ]


def test_new_action_adoption_receipt_exposes_only_a_verified_baseline(
    tmp_path, monkeypatch, audit
):
    rel = audit.ACTION_ADOPTION_RECEIPT_PATH
    path = tmp_path / rel
    path.write_text(
        "schema_version: wiki_action_transition_adoption.v1\n"
        "baseline_commit: " + "b" * 40 + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "_text_at_audit_base", lambda candidate: None)
    monkeypatch.setattr(audit, "_audit_base_ref", lambda: "origin/main")
    monkeypatch.setattr(
        audit,
        "run_git",
        lambda args: "a" * 40 if args[:1] == ["rev-parse"] else "",
    )
    verified: list[tuple[str, str]] = []

    def verify(root, receipt, **kwargs):
        verified.append((str(receipt["baseline_commit"]), kwargs["audit_base_commit"]))
        return []

    monkeypatch.setattr(audit, "verify_action_adoption_git_contract", verify)
    errors: list[str] = []

    baseline, invalid = audit._action_adoption_baseline(errors, WikiConfig())

    assert baseline == "b" * 40 and invalid is False
    assert errors == []
    assert verified == [("b" * 40, "a" * 40)]


def test_action_transition_audit_checks_untracked_half_of_identity_move(
    tmp_path, monkeypatch, audit
):
    old_rel = "memories/actions/action-old-name.md"
    new_rel = "memories/actions/action-new-name.md"
    previous = _action_document("open")
    new_path = tmp_path / new_rel
    new_path.parent.mkdir(parents=True)
    new_path.write_text(_action_document("in_progress"), encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {old_rel})
    monkeypatch.setattr(
        audit,
        "_base_action_texts_by_page_id",
        lambda: {"action-audit-synthetic": ((old_rel, previous),)},
    )
    monkeypatch.setattr(audit, "_malformed_base_actions", lambda: {})
    monkeypatch.setattr(
        audit,
        "run_git",
        lambda args: new_rel
        if args[:3] == ["ls-files", "--others", "--exclude-standard"]
        else "",
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{new_rel}: action_state changed without a transition receipt "
        "[missing_action_transition_receipt]"
    ]


def test_action_transition_audit_fails_closed_on_malformed_base_action(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-malformed.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text(_action_document("open"), encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "_base_action_texts_by_page_id", lambda: {})
    monkeypatch.setattr(
        audit,
        "_malformed_base_actions",
        lambda: {rel: "action-audit-synthetic"},
    )
    monkeypatch.setattr(audit, "run_git", lambda args: "")
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{rel}: existing base action has malformed or incomplete frontmatter; "
        "repair must preserve and validate its lifecycle origin "
        "[malformed_base_action]"
    ]


def test_action_transition_audit_rejects_history_on_new_untracked_action(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/action-new.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    authored = _action_document("open").replace(
        "next_action: Review synthetic evidence.\n",
        "action_state_history:\n"
        "- schema_version: wiki_action_transition_receipt.v2\n"
        "  from: done\n"
        "  to: open\n"
        "next_action: Review synthetic evidence.\n",
    )
    path.write_text(authored, encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: set())
    monkeypatch.setattr(audit, "_base_action_texts_by_page_id", lambda: {})
    monkeypatch.setattr(audit, "_malformed_base_actions", lambda: {})
    monkeypatch.setattr(
        audit,
        "run_git",
        lambda args: rel
        if args[:3] == ["ls-files", "--others", "--exclude-standard"]
        else "",
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == [
        f"{rel}: a new action cannot author historical transition receipts "
        "[new_action_history_not_allowed]"
    ]


def test_action_transition_audit_ignores_portable_fixture_actions(
    tmp_path, monkeypatch, audit
):
    rel = "docs/references/fixtures/demo-wiki/memories/actions/action-new.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text(
        _action_document("open").replace(
            "next_action: Review synthetic evidence.\n",
            "action_state_history:\n"
            "- schema_version: wiki_action_transition_receipt.v2\n"
            "  from: done\n"
            "  to: open\n"
            "next_action: Review synthetic evidence.\n",
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(audit, "_base_action_texts_by_page_id", lambda: {})
    monkeypatch.setattr(audit, "_malformed_base_actions", lambda: {})
    monkeypatch.setattr(
        audit,
        "run_git",
        lambda args: rel
        if args[:3] == ["ls-files", "--others", "--exclude-standard"]
        else "",
    )
    errors: list[str] = []

    audit.audit_action_state_transitions(errors)

    assert errors == []


def test_base_action_index_ignores_explicit_non_action_pages_in_action_directory(
    monkeypatch, audit
):
    index = (
        "---\n"
        "page_id: actions-index\n"
        "page_type: ontology_index\n"
        "---\n\n"
        "# Actions\n"
    )
    malformed = (
        "---\n"
        "page_id: action-broken\n"
        "page_type: action\n"
        "broken: [\n"
        "---\n"
    )
    monkeypatch.setattr(
        audit,
        "_base_action_candidate_texts_by_path",
        lambda: {
            "memories/actions/index.md": index,
            "memories/actions/broken.md": malformed,
        },
    )
    audit._malformed_base_actions.cache_clear()

    assert audit._malformed_base_actions() == {
        "memories/actions/broken.md": "action-broken"
    }


def test_base_action_index_discovers_nested_commented_yaml_in_real_git_repo(
    tmp_path, monkeypatch, audit
):
    rel = "memories/actions/nested/action-commented.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _action_document("open").replace(
        "page_type: action", "page_type: action # still canonical YAML"
    )
    path.write_text(previous, encoding="utf-8")
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "add", rel],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-m",
            "base action",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    path.write_text(
        previous.replace("action_state: open", "action_state: in_progress"),
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    for cached in (
        audit._audit_base_ref,
        audit._text_at_audit_base,
        audit._base_action_candidate_texts_by_path,
        audit._base_action_texts_by_page_id,
        audit._malformed_base_actions,
    ):
        cached.cache_clear()

    indexed = audit._base_action_texts_by_page_id()
    errors: list[str] = []
    audit.audit_action_state_transitions(errors)

    assert indexed["action-audit-synthetic"][0][0] == rel
    assert errors == [
        f"{rel}: action_state changed without a transition receipt "
        "[missing_action_transition_receipt]"
    ]
    for cached in (
        audit._audit_base_ref,
        audit._text_at_audit_base,
        audit._base_action_candidate_texts_by_path,
        audit._base_action_texts_by_page_id,
        audit._malformed_base_actions,
    ):
        cached.cache_clear()


def test_base_action_index_excludes_fixture_page_id_collisions(
    tmp_path, monkeypatch, audit
):
    canonical_rel = "memories/actions/action.md"
    fixture_rel = "docs/references/fixtures/demo-wiki/memories/actions/action.md"
    for rel in (canonical_rel, fixture_rel):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_action_document("open"), encoding="utf-8")
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "add",
            ".",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-m",
            "canonical and fixture actions",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    for cached in (
        audit._audit_base_ref,
        audit._text_at_audit_base,
        audit._base_action_candidate_texts_by_path,
        audit._base_action_texts_by_page_id,
        audit._malformed_base_actions,
    ):
        cached.cache_clear()

    candidates = audit._base_action_texts_by_page_id()["action-audit-synthetic"]

    assert [rel for rel, _text in candidates] == [canonical_rel]


def _source_audit_document(
    *, state: str, adoption: str = "pending", accepted: bool = False
) -> str:
    closure = (
        "  accepted_ref: sha256:synthetic\n" "  emitted_page_ids: [page-one]\n"
        if accepted
        else ""
    )
    return (
        "---\n"
        "page_id: source-audit-synthetic\n"
        "page_type: source\n"
        "source_lifecycle:\n"
        f"  state: {state}\n"
        "  freshness_state: fresh\n"
        "  last_attempt_state: ok\n"
        "  pipeline_stage: complete\n"
        f"  adoption_state: {adoption}\n"
        f"{closure}"
        "---\n\n"
        "# Synthetic source\n"
    )


def test_source_transition_audit_uses_base_identity_and_rejects_reset(
    tmp_path, monkeypatch, audit
):
    old_rel = "memories/sources/source-old.md"
    rel = "memories/sources/source-renamed.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    previous = _source_audit_document(
        state="ingested", adoption="accepted", accepted=True
    )
    path.write_text(
        _source_audit_document(state="ingested", adoption="pending"),
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "changed_paths_for_audit", lambda: {rel})
    monkeypatch.setattr(
        audit,
        "_base_source_texts_by_page_id",
        lambda: {"source-audit-synthetic": ((old_rel, previous),)},
    )
    errors: list[str] = []

    audit.audit_source_lifecycle_transitions(errors)

    assert errors == [
        f"{rel}: source adoption changed through a reset or edge that is not "
        "allowed by SOURCE_ADOPTION_TRANSITIONS "
        "[illegal_source_adoption_transition]"
    ]


# ---------------------------------------------------------------------------
# Declarative check registry (CHECKS) + --only / --list-checks
# ---------------------------------------------------------------------------

# Canonical run order: this is the historical hand-written call sequence from
# main(), now the source of truth for the registry invariant. Reordering or
# dropping any entry would change gate behavior, so the test pins it exactly.
EXPECTED_CHECK_ORDER = [
    "page_headers",
    "frontmatter",
    "action_state_transitions",
    "source_lifecycle_transitions",
    "stale_coverage",
    "freshness_budget",
    "drive_artifact_links",
    "command_reference",
    "relations",
    "old_paths",
    "secrets",
    "pii",
    "clickable_local_links",
    "obsidian_directory_links",
    "page_graph",
    "page_type_registry",
    "duplicate_entity_names",
    "entity_mention_links",
    "operational_concept_links",
    "impact",
    "operation_page",
    "ingestion_events",
    "consolidation",
    "ingestion_proposals_gate_state",
    "ingestion_absolute_paths",
    "public_candidates",
    "promotion_gate",
    "context_pass_gate",
    "prompt_checksums",
    "llm_cache_metadata",
    "source_config_perspectives",
    "perspective_coverage",
    "templates_registry",
    "source_recipes",
    "impact_closure",
    "log_changed",
    "repeated_text",
]


def test_registry_matches_canonical_order(audit):
    # The registry must contain exactly these checks, in this order.
    assert audit.CHECK_NAMES == tuple(EXPECTED_CHECK_ORDER)
    assert [name for name, _ in audit.CHECKS] == EXPECTED_CHECK_ORDER
    # No duplicate names.
    assert len(set(audit.CHECK_NAMES)) == len(audit.CHECK_NAMES)


def test_page_type_registry_accepts_nested_object_frontmatter(
    tmp_path, monkeypatch, audit
):
    (tmp_path / "memories/sources").mkdir(parents=True)
    (tmp_path / "wiki.page-types.yaml").write_text(
        "schema_version: wiki_page_types.v1\n"
        "page_types:\n"
        "  source:\n"
        "    template: none\n"
        "    template_none_reason: test fixture\n"
        "    allowed_dirs: [memories/sources]\n"
        "    required_frontmatter: [page_id, page_type, title]\n"
        "    field_types:\n"
        "      parent_projection: object\n",
        encoding="utf-8",
    )
    (tmp_path / "memories/sources/source.md").write_text(
        "---\n"
        "page_id: source-demo\n"
        "page_type: source\n"
        "title: Source\n"
        "context: system\n"
        "visibility: private_self\n"
        "updated_at: 2026-07-07\n"
        "stale_after_days: 30\n"
        "parent_projection:\n"
        "  quadrant: q2\n"
        "  sub_lens: evidencias\n"
        "---\n"
        "# Source\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)

    errors: list[str] = []
    audit.audit_page_type_registry(errors, WikiConfig())

    assert errors == []


def test_registry_runners_are_callable_and_named_after_audit_fns(audit):
    # Every registry name maps to an existing audit_<name> callable, and every
    # runner is invocable with a single ctx argument.
    for name, run in audit.CHECKS:
        fn = getattr(audit, f"audit_{name}", None)
        assert callable(fn), f"missing audit_{name} for registry entry {name!r}"
        assert callable(run)


def test_registry_covers_all_audit_functions_used_in_main(audit):
    # Guard against an audit_* gate being added to the module but forgotten in
    # the registry: every audit_* function whose name maps to a CHECK must be
    # present. Helpers without a CHECK entry (e.g. nested or renamed) are
    # exempt, but the historical 31 gates are not.
    registered = set(audit.CHECK_NAMES)
    for expected in EXPECTED_CHECK_ORDER:
        assert expected in registered
        assert hasattr(audit, f"audit_{expected}")


def _run_cli(args):
    import subprocess

    proc = subprocess.run(
        [sys.executable, str(WIKI_AUDIT_PATH), *args],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    return proc


def test_list_checks_prints_registry_in_order():
    proc = _run_cli(["--list-checks"])
    assert proc.returncode == 0
    printed = [line for line in proc.stdout.splitlines() if line.strip()]
    assert printed == EXPECTED_CHECK_ORDER


def test_only_runs_a_strict_subset():
    # A single-check run must succeed (rc=0 without --check) and must NOT emit
    # the errors that a full run on this repo would surface from other gates.
    full = _run_cli([])
    one = _run_cli(["--only", "secrets"])
    assert one.returncode == 0
    # The summary line is always present.
    assert "wiki_audit:" in one.stdout
    # Subset output is a proper subset of the full run's lines (fewer or equal
    # WARN/ERROR lines, since only one gate ran).
    full_lines = [
        line
        for line in full.stdout.splitlines()
        if line.startswith(("WARN:", "ERROR:"))
    ]
    one_lines = [
        line for line in one.stdout.splitlines() if line.startswith(("WARN:", "ERROR:"))
    ]
    assert len(one_lines) <= len(full_lines)


def test_only_preserves_registry_order_regardless_of_input_order(audit):
    # Passing names out of order still runs them in registry order. We assert
    # this on the selection logic by reusing the same ordering rule the CLI uses.
    requested = {"log_changed", "frontmatter", "secrets"}
    selected = [name for name, _ in audit.CHECKS if name in requested]
    assert selected == ["frontmatter", "secrets", "log_changed"]


def test_only_unknown_name_is_rejected():
    proc = _run_cli(["--only", "does_not_exist"])
    # argparse error() exits 2 and writes to stderr.
    assert proc.returncode == 2
    assert "unknown check" in proc.stderr


def test_only_default_run_uses_full_registry(audit):
    # Defensive: with no --only, main() iterates the full CHECKS tuple. We can't
    # cheaply assert the exit code here (depends on repo state), but we can lock
    # the wiring that the default selection is the whole registry by reading the
    # source -- the loop iterates `selected` which defaults to CHECKS.
    source = WIKI_AUDIT_PATH.read_text(encoding="utf-8")
    assert "selected = CHECKS" in source
    assert "in enumerate(selected):" in source


def test_text_at_audit_base_preserves_trailing_newline(tmp_path, monkeypatch, audit):
    subprocess.run(
        ["git", "init", "-b", "main"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Wiki Audit Test"],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "wiki-audit@example.invalid"],
        cwd=tmp_path,
        check=True,
    )
    target = tmp_path / "receipt.yaml"
    target.write_text("schema_version: receipt.v1\n", encoding="utf-8")
    subprocess.run(["git", "add", "receipt.yaml"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "commit", "-m", "fixture"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )

    monkeypatch.setattr(audit, "ROOT", tmp_path)
    audit._audit_base_ref.cache_clear()
    audit._text_at_audit_base.cache_clear()

    assert audit._text_at_audit_base("receipt.yaml") == "schema_version: receipt.v1\n"


def test_editorial_receipt_audits_real_git_blob_without_trimming(tmp_path, monkeypatch):
    audit = _load_wiki_audit()
    from tests.test_action_consolidation import fixture, apply
    from wiki_core.action_transition import _parse_document
    from wiki_core.page_types import _action_history_shape_errors
    p, _, records = fixture(tmp_path)
    before = p.read_text()
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, text=True, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('add', '.')
    git('commit', '-m', 'Synthetic editorial base')
    apply(tmp_path, p, records)
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    rel = p.relative_to(tmp_path).as_posix()
    assert audit._action_candidate_texts_by_path_at_ref('main')[rel] == before
    errors = []
    audit.audit_action_state_transitions(errors)
    assert errors == []
    fm, _ = _parse_document(p.read_text())
    assert _action_history_shape_errors(rel, fm, fm['action_state']) == []
    from copy import deepcopy
    from wiki_core.action_transition import _receipt_id
    malformed = deepcopy(fm)
    event = malformed['action_state_history'][-1]
    del event['contribution']['consolidations']
    event['receipt_id'] = _receipt_id(event)
    assert any('missing its exact replacements' in e for e in
               _action_history_shape_errors(rel, malformed, malformed['action_state']))
    p.write_text(p.read_text() + '\nUnreviewed statement.\n')
    audit.audit_action_state_transitions(errors)
    assert any('invalid_body_consolidation' in e for e in errors)


def test_primary_pages_resolves_nested_context_hubs_by_identity(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    config = WikiConfig(contexts=('finance', 'tax', 'costs'),
        paths={**WikiConfig().paths, 'memory_root': 'knowledge'}, audit={'core_pages': []})
    for context, path in [('finance', 'knowledge/finance/index.md'),
                          ('tax', 'knowledge/finance/tax/index.md'),
                          ('costs', 'knowledge/finance/costs/hub.md')]:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'---\npage_id: hub-{context}\npage_type: context_hub\ncontext: {context}\n---\n# Synthetic hub\n')
    assert audit.primary_pages(config) == ['knowledge/finance/index.md',
        'knowledge/finance/tax/index.md', 'knowledge/finance/costs/hub.md']
    assert audit.context_hub_pages(config)[1] == []


def test_nested_context_hubs_missing_and_duplicate_fail_explicitly(tmp_path, audit, monkeypatch):
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    audit._audit_git_inventory.cache_clear()
    audit.tracked_files.cache_clear()
    config = WikiConfig(contexts=('tax',), audit={'core_pages': []})
    errors, warnings = [], []
    audit.audit_frontmatter(errors, warnings, config)
    assert 'memories/tax/index.md: missing primary page' in errors
    for name in ('first', 'second'):
        path = tmp_path / f'memories/finance/{name}/index.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'---\npage_id: {name}-hub\npage_type: context_hub\ncontext: tax\n---\n# Synthetic hub\n')
    audit._audit_git_inventory.cache_clear()
    audit.tracked_files.cache_clear()
    errors, warnings = [], []
    audit.audit_frontmatter(errors, warnings, config)
    assert any('context tax: multiple context hubs:' in error for error in errors)
    audit._audit_git_inventory.cache_clear()
    audit.tracked_files.cache_clear()


def test_context_hub_discovery_refuses_symlink_root_without_reading_it(tmp_path, audit, monkeypatch):
    root = tmp_path / 'wiki'
    root.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    (root / 'memories').symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(audit, 'ROOT', root)
    monkeypatch.setattr(audit, 'parse_frontmatter', lambda path: pytest.fail('escaped context root was read'))
    pages, errors = audit.context_hub_pages(WikiConfig(contexts=('tax',)))
    assert pages == [] and errors == ['unsafe context memory root']


def test_context_hubs_follow_same_context_parent_without_inventing_duplicates(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    config = WikiConfig(contexts=('finance', 'tax'),
        paths={**WikiConfig().paths, 'memory_root': 'knowledge'}, audit={'core_pages': []})
    def hub(path, context, parent):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'---\npage_id: {target.parent.name}-{context}\npage_type: context_hub\ncontext: {context}\nmoc_parent: {parent}\n---\n# Synthetic\n')
    hub('knowledge/finance/hub.md', 'finance', 'knowledge/index.md')
    hub('knowledge/finance/inside/hub.md', 'finance', 'knowledge/finance/hub.md')
    hub('knowledge/finance/inside/deeper/hub.md', 'finance', 'knowledge/finance/inside/hub.md')
    hub('knowledge/finance/tax/custom.md', 'tax', 'knowledge/finance/hub.md')
    hub('knowledge/finance/tax/inside.md', 'tax', 'knowledge/finance/tax/custom.md')
    pages, errors = audit.context_hub_pages(config)
    assert pages == ['knowledge/finance/hub.md', 'knowledge/finance/tax/custom.md']
    assert errors == []
    hub('knowledge/finance/tax/another.md', 'tax', 'knowledge/finance/hub.md')
    _, errors = audit.context_hub_pages(config)
    assert any('context tax: multiple context hubs:' in error for error in errors)


def test_context_hub_cycle_is_an_error_even_with_separate_root(tmp_path, audit, monkeypatch):
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    config = WikiConfig(contexts=('demo',), audit={'core_pages': []})
    for name, parent in [('root', 'memories/index.md'), ('first', 'memories/demo/second.md'), ('second', 'memories/demo/first.md')]:
        target = tmp_path / f'memories/demo/{name}.md'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'---\npage_id: {name}\npage_type: context_hub\ncontext: demo\nmoc_parent: {parent}\n---\n# Synthetic\n')
    pages, errors = audit.context_hub_pages(config)
    assert pages == ['memories/demo/root.md']
    assert any('cyclic context hub ancestry' in error for error in errors)


@pytest.mark.parametrize('invalid_id', [123, ['invalid-hub']])
def test_context_hub_audit_matches_typed_discovery_without_coercion(tmp_path, audit, monkeypatch, invalid_id):
    import yaml
    from wiki_core.context_hubs import discover_context_hubs
    monkeypatch.setattr(audit,'ROOT',tmp_path)
    config = WikiConfig(contexts=('tax',),audit={'core_pages':[]})
    for name, page_id in [('valid','valid-hub'),('invalid',invalid_id)]:
        target=tmp_path/f'memories/finance/tax/{name}.md'
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text('---\n'+yaml.safe_dump({'page_type':'context_hub','context':'tax',
            'page_id':page_id,'moc_parent':'memories/index.md'})+'---\n')
    typed, typed_errors = discover_context_hubs(tmp_path,config)
    # A flat parser would coerce the numeric ID into a string. Discovery must
    # use the canonical typed parser while shape validation stays independent.
    def flattened_parser_forbidden(*args):
        pytest.fail('hub discovery used flat shape parser')
    monkeypatch.setattr(audit,'parse_frontmatter',flattened_parser_forbidden)
    pages, errors=audit.context_hub_pages(config)
    assert pages == typed['tax'] == ['memories/finance/tax/valid.md']
    assert errors == typed_errors == []


@pytest.mark.parametrize('marker,name', [
    ('directory', ' leading space'), ('file', ' leading space'),
    ('symlink-file', ' leading space'), ('symlink-directory', ' leading space'),
    ('directory', 'line\nbreak'),
])
def test_audit_fences_tracked_boundaries_before_read(tmp_path, audit, monkeypatch, capsys, marker, name):
    root = tmp_path / 'wiki'
    folder = root / 'docs' / name / 'nested'
    folder.mkdir(parents=True)
    target = folder / 'selected.md'
    target.write_text('synthetic tracked content')
    outside = tmp_path / 'outside'
    outside.mkdir()
    external = outside / 'selected.md'
    external.write_text('synthetic outside content')
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    subprocess.run(['git', 'add', '--', 'docs'], cwd=root, check=True)
    if marker == 'directory':
        (folder / '.git').mkdir()
    elif marker == 'file':
        (folder / '.git').write_text('gitdir: synthetic')
    elif marker == 'symlink-file':
        target.unlink()
        target.symlink_to(external)
    else:
        target.unlink()
        folder.rmdir()
        folder.symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(audit, 'ROOT', root)
    monkeypatch.setattr(audit, 'load_config', lambda _root: WikiConfig())
    monkeypatch.setattr(audit, 'CHECKS', (('sentinel', lambda _ctx: pytest.fail('audit continued after boundary')),))
    monkeypatch.setattr(sys, 'argv', ['wiki_audit.py'])
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        if path in (target, external):
            pytest.fail('boundary content opened')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    assert audit.main() == 1
    output = capsys.readouterr().out
    assert 'audit coverage unavailable' in output and 'limits audit coverage' in output


def test_audit_nul_inventory_keeps_exact_special_names(tmp_path, audit, monkeypatch):
    root = tmp_path / 'wiki'
    root.mkdir()
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    names = [' leading.md', 'line\nbreak.md']
    for name in names:
        (root / name).write_text('synthetic wiki content')
    subprocess.run(['git', 'add', '--', names[0]], cwd=root, check=True)
    monkeypatch.setattr(audit, 'ROOT', root)
    audit._audit_git_inventory.cache_clear()
    audit.tracked_files.cache_clear()
    assert set(names) <= set(audit.tracked_files())
    assert set(names) <= set(audit.markdown_files())
    audit._audit_git_inventory.cache_clear()
    audit.tracked_files.cache_clear()


@pytest.mark.parametrize('failure', ['error', 'missing', 'truncated'])
def test_audit_inventory_failure_never_reports_complete(tmp_path, audit, monkeypatch, capsys, failure):
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    monkeypatch.setattr(audit, 'load_config', lambda _root: WikiConfig())
    monkeypatch.setattr(audit, 'CHECKS', (('sentinel', lambda _ctx: pytest.fail('audit continued without inventory')),))
    monkeypatch.setattr(sys, 'argv', ['wiki_audit.py'])
    def fail(args, **kwargs):
        if failure == 'missing':
            raise FileNotFoundError('synthetic unavailable Git')
        if failure == 'truncated':
            return b'truncated'
        raise subprocess.CalledProcessError(1, args)
    monkeypatch.setattr(audit.subprocess, 'check_output', fail)
    assert audit.main() == 1
    assert 'audit coverage unavailable' in capsys.readouterr().out


def test_audit_selected_config_path_in_ignored_clone_is_not_opened(tmp_path, audit, monkeypatch, capsys):
    nested = tmp_path / 'ignored' / 'nested'
    nested.mkdir(parents=True)
    (nested / '.git').mkdir()
    target = nested / 'selected.md'
    target.write_text('synthetic selected content')
    (tmp_path / '.gitignore').write_text('ignored/\n')
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    config = WikiConfig()
    config.paths['command_reference_page'] = 'ignored/nested/selected.md'
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    monkeypatch.setattr(audit, 'load_config', lambda _root: config)
    monkeypatch.setattr(audit, 'CHECKS', (('sentinel', lambda _ctx: pytest.fail('audit continued after boundary')),))
    monkeypatch.setattr(sys, 'argv', ['wiki_audit.py'])
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        if path == target:
            pytest.fail('configured nested content opened')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    assert audit.main() == 1
    assert 'audit coverage unavailable' in capsys.readouterr().out


def test_action_receipt_audit_preserves_crlf_preimage_bytes(tmp_path, monkeypatch):
    import hashlib
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import transition_action_page

    audit = _load_wiki_audit()
    path = _write_action(tmp_path)
    original = path.read_bytes().replace(b'\n', b'\r\n')
    path.write_bytes(original)
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('add', '.')
    git('commit', '-m', 'Synthetic CRLF base')
    receipt = transition_action_page(tmp_path, path, 'in_progress',
        expected_sha256=hashlib.sha256(original).hexdigest(), recorded_at='2026-07-11T15:00:00Z')
    assert receipt.before_sha256 == hashlib.sha256(original).hexdigest()
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    rel = path.relative_to(tmp_path).as_posix()
    assert audit._action_candidate_texts_by_path_at_ref('main')[rel].encode('utf-8') == original
    errors = []
    audit.audit_action_state_transitions(errors)
    assert errors == []


def test_crlf_action_comment_uses_exact_git_preimage_for_audit(tmp_path, monkeypatch):
    import hashlib
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import operational_comment_receipt, transition_action_page

    audit = _load_wiki_audit()
    path = _write_action(tmp_path)
    original = path.read_bytes().replace(b'\n', b'\r\n')
    path.write_bytes(original)
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('add', '.')
    git('commit', '-m', 'Synthetic CRLF comment base')
    transition_action_page(tmp_path, path, 'open', expected_sha256=hashlib.sha256(original).hexdigest(),
        recorded_at='2026-07-11T15:00:00Z', dialogue_actor='operator',
        dialogue_event={'event_id': 'synthetic-comment-1', 'kind': 'comment',
                        'coordinator': 'research', 'text': 'Synthetic comment received.'})
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    rel = path.relative_to(tmp_path).as_posix()
    assert audit._text_at_audit_base(rel).encode('utf-8') == original
    assert operational_comment_receipt(original.decode('utf-8'), path.read_bytes().decode('utf-8'))
    assert audit._link_or_metadata_only_change(rel)
    errors = []
    audit.audit_action_state_transitions(errors)
    assert errors == []


@pytest.mark.parametrize('endings', ['lf', 'crlf', 'mixed'])
def test_action_adoption_receipt_immutability_compares_exact_bytes(tmp_path, monkeypatch, endings):
    audit = _load_wiki_audit()
    original = b'version: receipt\nnote: synthetic\n'
    if endings == 'crlf':
        original = original.replace(b'\n', b'\r\n')
    elif endings == 'mixed':
        original = original.replace(b'\n', b'\r\n', 1)
    path = tmp_path / audit.ACTION_ADOPTION_RECEIPT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(original)
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    monkeypatch.setattr(audit, '_text_at_audit_base', lambda _ref: original.decode('utf-8'))
    errors = []
    assert audit._action_adoption_baseline(errors, WikiConfig()) == (None, False)
    assert errors == []
    changed = original.replace(b'\r\n', b'\n') if b'\r\n' in original else original.replace(b'\n', b'\r\n')
    path.write_bytes(changed)
    assert audit._action_adoption_baseline(errors, WikiConfig()) == (None, True)
    assert any('[action_adoption_receipt_rewritten]' in e for e in errors)


def test_action_adoption_receipt_rejects_invalid_utf8_even_if_replacement_matches(tmp_path, monkeypatch):
    audit = _load_wiki_audit()
    previous = 'note: \ufffd\n'
    path = tmp_path / audit.ACTION_ADOPTION_RECEIPT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'note: \xff\n')
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    monkeypatch.setattr(audit, '_text_at_audit_base', lambda _ref: previous)
    errors = []
    assert audit._action_adoption_baseline(errors, WikiConfig()) == (None, True)
    assert any('[action_adoption_receipt_rewritten]' in e for e in errors)


def test_action_receipt_audit_checks_lf_blob_with_crlf_checkout(tmp_path, monkeypatch):
    import hashlib
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import transition_action_page

    audit = _load_wiki_audit()
    path = _write_action(tmp_path)
    rel = path.relative_to(tmp_path).as_posix()
    (tmp_path / '.gitattributes').write_text('memories/actions/*.md text eol=crlf\n')
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('add', '.')
    git('commit', '-m', 'Synthetic LF blob with CRLF checkout')
    blob = git('show', f'main:{rel}')
    path.unlink()
    git('checkout', '--', rel)
    checkout = path.read_bytes()
    assert b'\r\n' in checkout and b'\r\n' not in blob
    git('diff', '--quiet', '--', rel)
    transition_action_page(tmp_path, path, 'in_progress',
        expected_sha256=hashlib.sha256(checkout).hexdigest(), recorded_at='2026-07-11T15:00:00Z')
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    errors = []
    audit.audit_action_state_transitions(errors)
    assert errors == []


def test_invalid_utf8_action_cannot_be_qualified_as_exact_comment(tmp_path, monkeypatch):
    import hashlib
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import transition_action_page

    audit = _load_wiki_audit()
    path = _write_action(tmp_path)
    path.write_bytes(path.read_bytes().replace(b'Body is preserved', 'Body \ufffd is preserved'.encode()))
    original = path.read_bytes()
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('add', '.')
    git('commit', '-m', 'Synthetic UTF-8 action')
    transition_action_page(tmp_path, path, 'open', expected_sha256=hashlib.sha256(original).hexdigest(),
        recorded_at='2026-07-11T15:00:00Z', dialogue_actor='operator',
        dialogue_event={'event_id': 'synthetic-comment-utf8', 'kind': 'comment',
                        'coordinator': 'research', 'text': 'Synthetic comment received.'})
    path.write_bytes(path.read_bytes().replace('\ufffd'.encode(), b'\xff'))
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    rel = path.relative_to(tmp_path).as_posix()
    assert not audit._link_or_metadata_only_change(rel)
    errors = []
    audit.audit_action_state_transitions(errors)
    assert any('[invalid_action_utf8]' in error for error in errors)


def test_eol_receipt_audits_after_git_normalizes_submitted_body(tmp_path, monkeypatch):
    import hashlib
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import transition_action_page

    audit = _load_wiki_audit()
    path = _write_action(tmp_path)
    rel = path.relative_to(tmp_path).as_posix()
    (tmp_path / '.gitattributes').write_text('memories/actions/*.md text eol=lf\n')
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=tmp_path, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('add', '.')
    git('commit', '-m', 'Synthetic action base')
    git('checkout', '-b', 'wiki/synthetic-eol')
    transition_action_page(tmp_path, path, 'open', expected_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        page_edit={'body': '# Edited body\r\nSynthetic second line.\r\n'}, recorded_at='2026-07-11T15:00:00Z')
    monkeypatch.setattr(audit, 'ROOT', tmp_path)
    errors = []
    audit.audit_action_state_transitions(errors)
    assert errors == []
    git('add', rel)
    staged = git('show', ':' + rel)
    assert b'\r\n' not in staged
    git('commit', '-m', 'Synthetic edited action')
    errors = []
    audit.audit_action_state_transitions(errors)
    assert errors == []


@pytest.mark.parametrize('receipt_kind', ['legacy_v4', 'converted_v7'])
def test_logical_comment_does_not_discharge_factual_impact_without_physical_witness(tmp_path, monkeypatch, receipt_kind):
    import hashlib
    from types import SimpleNamespace
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import operational_comment_receipt, transition_action_page

    root = tmp_path.resolve()
    audit = _load_wiki_audit()
    path = _write_action(root)
    rel = path.relative_to(root).as_posix()
    if receipt_kind == 'legacy_v4':
        path.write_bytes(path.read_bytes().replace(b'\n', b'\r\n'))
    else:
        (root / '.gitattributes').write_text('memories/actions/*.md text eol=crlf\n')
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.DEVNULL)
    git('init', '-b', 'main')
    git('config', 'user.email', 'synthetic@example.invalid')
    git('config', 'user.name', 'Synthetic test')
    git('config', 'core.autocrlf', 'false')
    git('add', '.')
    git('commit', '-m', 'Synthetic comment base')
    if receipt_kind == 'legacy_v4':
        # Reproduce the previous writer's universal-newline read before write.
        path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n'))
    else:
        path.unlink()
        git('checkout', '--', rel)
        assert b'\r\n' in path.read_bytes()
    transition_action_page(root, path, 'open', expected_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        recorded_at='2026-07-11T15:00:00Z', dialogue_actor='operator',
        dialogue_event={'event_id': 'synthetic-comment-logical', 'kind': 'comment',
                        'coordinator': 'research', 'text': 'Synthetic comment received.'})
    monkeypatch.setattr(audit, 'ROOT', root)
    previous = audit._text_at_audit_base(rel)
    current = path.read_bytes().decode('utf-8')
    assert operational_comment_receipt(previous, current) is None
    assert audit._link_or_metadata_only_change(rel)
    result = SimpleNamespace(changed_pages={'memories/source.md'}, affected_pages={rel},
                             references={rel: {'memories/source.md'}})
    monkeypatch.setattr(audit, 'build_page_graph', lambda *_a, **_k: {})
    monkeypatch.setattr(audit, 'changed_paths_for_audit', lambda: {rel, 'memories/source.md'})
    monkeypatch.setattr(audit, '_impact_relevant_changed_paths', lambda: {'memories/source.md'})
    monkeypatch.setattr(audit, 'compute_impact', lambda *_a, **_k: result)
    monkeypatch.setattr(audit, '_impact_ack_added', lambda *_a, **_k: False)
    config = WikiConfig()
    config.audit['impact_check'] = True
    errors = []
    audit.audit_impact(errors, config)
    assert any(rel in error and 'impacted by' in error for error in errors)
    assert not audit._logical_comment_only(previous, current + '\nA new factual assertion.\n')


@pytest.mark.parametrize('receipt_kind', ['v4', 'v7'])
@pytest.mark.parametrize('mutation', ['bool_to_int', 'int_to_float', 'nested_bool', 'datetime_offset', 'negative_zero', 'payload'])
def test_logical_comment_rejects_typed_fact_and_payload_tampering(tmp_path, receipt_kind, mutation):
    import hashlib
    from datetime import datetime, timedelta, timezone
    from tests.test_action_transition import _write_action
    from wiki_core.action_transition import (_parse_document, _receipt_id, _render_document,
        operational_comment_receipt, transition_action_page)

    audit = _load_wiki_audit()
    path = _write_action(tmp_path, extra={'approved': True, 'count': 1, 'nested': {'flag': True},
        'expected_at': datetime(2026, 11, 14, 0, 30, tzinfo=timezone.utc), 'signed_zero': -0.0})
    logical_before = path.read_text()
    if receipt_kind == 'v7':
        path.write_bytes(path.read_bytes().replace(b'\n', b'\r\n'))
    physical_before = path.read_bytes().decode('utf-8')
    transition_action_page(tmp_path, path, 'open', expected_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        recorded_at='2026-07-11T15:00:00Z', dialogue_actor='operator',
        dialogue_event={'event_id': 'synthetic-tamper', 'kind': 'comment',
                        'coordinator': 'research', 'text': 'Synthetic comment.'})
    physical_after = path.read_bytes().decode('utf-8')
    assert audit._logical_comment_only(logical_before, physical_after)
    fm, body = _parse_document(physical_after)
    if mutation == 'bool_to_int':
        fm['approved'] = 1
    elif mutation == 'int_to_float':
        fm['count'] = 1.0
    elif mutation == 'nested_bool':
        fm['nested']['flag'] = 1
    elif mutation == 'datetime_offset':
        fm['expected_at'] = datetime(2026, 11, 13, 21, 30, tzinfo=timezone(timedelta(hours=-3)))
    elif mutation == 'negative_zero':
        fm['signed_zero'] = 0.0
    else:
        entry = fm['action_state_history'][-1]
        entry['payload_sha256'] = '0' * 64
        entry['receipt_id'] = _receipt_id(entry)
    tampered = _render_document(fm, body)
    assert not audit._logical_comment_only(logical_before, tampered)
    assert operational_comment_receipt(logical_before, tampered) is None
    assert operational_comment_receipt(physical_before, tampered) is None


def test_logical_comment_rejects_deep_yaml_without_recursing_out():
    audit = _load_wiki_audit()
    text = '---\npage_type: action\nitems: ' + '[' * 600 + '0' + ']' * 600 + '\n---\nSynthetic body\n'
    assert not audit._logical_comment_only(text, text)


@pytest.mark.parametrize('invalid_date', ['2026-02-30', '2026-11-14T00:30:00+99:99'])
def test_logical_comment_rejects_invalid_yaml_dates_without_raising(invalid_date):
    audit = _load_wiki_audit()
    text = f'---\npage_type: action\nobserved_at: {invalid_date}\n---\nSynthetic body\n'
    assert not audit._logical_comment_only(text, text)
