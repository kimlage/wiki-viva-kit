"""One command finds what each older command finds, and says the page and the reason.

The table of equivalence is proved here: every row plants one mistake in a
synthetic wiki that no command complains about, and both the older command and
the new check have to refuse it.
"""
from __future__ import annotations

import ast
import contextlib
import dataclasses
import datetime as dt
import io
import json
import multiprocessing
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

import scripts.wiki_audit as audit
from scripts import (
    wiki_action_queue,
    wiki_check,
    wiki_check_methodology_coverage,
    wiki_consolidate,
    wiki_ingestion_closure_report,
    wiki_input_stage,
    wiki_operation_compile,
    wiki_operational_pass,
    wiki_page_graph,
    wiki_quality_report,
    wiki_semantic_inventory,
    wiki_source_registry,
)
from wiki_core import __version__, check, check_apart
from wiki_core.action_queue import DERIVED_POINTER
from wiki_core.check_messages import CONFIG_FILE, HOW, NOTES, RULES, WHAT, explain
from wiki_core.check_reasons import reason_in
from wiki_core.config import WikiConfig, config_from_mapping
from wiki_core.today_answers import ANSWER_WORDS, Answered, write_answer

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-01-10"
TOLD = "- 2026-01-11: a synthetic change.\n"  # What the log of the wiki asks of every change.
# Assembled here, so that no scanner takes this file for a leak.
SYNTHETIC_TOKEN = "gh" + "p_" + "A1b2C3d4" * 5
SYNTHETIC_CPF = "529.982." + "247-25"
PARAGRAPH = ("The tomatoes go in the south bed after the last cold night, with one stake each and a deep "
             "watering in the first week, because the soil there dries much faster than in the other beds.")

SETTINGS = """repo_id: synthetic-garden
contexts: garden
paths:
  memory_root: memories
check:
  run: [wiki, kit]
karma:
  enabled: false
root_entity:
  page: memories/garden/index.md
audit:
  core_pages: [memories/index.md, memories/system/log.md]
  orphan_check: true
  reachability_check: true
  reachability_root: memories/index.md
  page_type_registry_check: true
  perspective_coverage_check: true
  impact_closure_check: true
  mention_links_on_changed: error
  forbid_access_secrets: true
  freshness_scope: impact
  freshness_base: origin/main
  information_impact: use_scoped
"""
TYPES = """schema_version: wiki_page_types.v1
page_types:
""" + "".join(f"  {name}:\n    template: docs/references/templates/wiki/gate.md\n    required_frontmatter: [{fields}]\n"
              for name, fields in {
    "root_index": "page_id", "context_hub": "page_id", "dashboard": "page_id", "system_log": "page_id",
    "concept": "page_id, title", "person": "page_id, title", "source": "page_id, title", "action": "page_id, title",
    "ingestion_event": "page_id", "source_registry": "page_id", "coverage": "page_id", "operational_rule": "page_id",
    "journal_entry": "page_id", "relationship_map": "page_id", "claim": "page_id",
    "input_stage": "page_id",
}.items())


def page(page_id: str, page_type: str = "concept", body: str = "", **fields: object) -> str:
    header = {"page_id": page_id, "page_type": page_type, "title": page_id.replace("-", " ").capitalize(),
              "context": "garden", "visibility": "private_self", "updated_at": DAY, "stale_after_days": 9999,
              "sources_policy": "internal", "gate": "github_pr", "sensitive_data_policy": "private", **fields}
    text = "\n".join(f"{name}:" + "".join(f"\n  - {item}" for item in value) if isinstance(value, list) and value
                     else f"{name}:" + "".join(f"\n  {key}: {item}" for key, item in value.items())
                     if isinstance(value, dict) else f"{name}: {value}" for name, value in header.items())
    body = body or f"First line about {page_id}.\n\nSecond line about {page_id}.\n\nThird line about {page_id}."
    return f"---\n{text}\n---\n\n# {header['title']}\n\n{body}\n"


RELATIONS = {name: [] for name in ("owner", "related_holons", "roles", "responsibilities", "source_refs", "claims",
                                   "decisions", "actions", "evidence_refs")}
QUADRANTS = ("## Quadrants\n\n| Quadrant | Reading |\n| --- | --- |\n| Interior individual | Calm |\n"
             "| Exterior individual | Digging |\n| Interior collective | Trust |\n| Exterior collective | Water rota |")
KIT_FILES = {
    "wiki_core/__init__.py": "",
    "wiki_core/source_manifest.py": "", "scripts/wiki_extract_source_manifest.py": "",
    "scripts/wiki_extract_text.py": "", "scripts/wiki_build_index.py": "", "scripts/wiki_llm_context_pass.py": "",
    "scripts/wiki_cache_inspect.py": "", "scripts/wiki_operation_compile.py": "", "scripts/wiki_consolidate.py": "",
    "scripts/wiki_ingestion_closure_report.py": "", "scripts/wiki_input_stage.py": "",
    "scripts/wiki_operational_pass.py": "", "scripts/wiki_source_registry.py": "",
    "wiki_core/llm/prompts/reading.v1.md": "Read the source.\n",
}
PAGES = {
    "wiki.config.yaml": SETTINGS,
    "wiki.page-types.yaml": TYPES,
    ".gitignore": "/data/derived/\n",
    "memories/index.md": page("index", "root_index", "- [Garden](garden/index.md)\n- [Operation](operations.md)\n"
                              "- [Log](system/log.md)\n- [Commands](system/wiki/command-reference.md)\n"
                              "- [Coverage](system/methodology-coverage-v5.md)\n"
                              "- [Pass](system/operational-pass.md)\n- [Registry](system/source-registry.md)\n"
                              "- [Input](system/input-stage.md)\n- [Pages](system/wiki-coverage.md)\n"
                              "- [Queue](actions/pending.md)"),
    "memories/garden/index.md": page("garden", "context_hub", "- [Beds](beds.md)\n- [Paths](paths.md)\n"
                                     "- [Water](water.md)\n- [Ana](people/ana.md)\n- [Diary](diary.md)\n"
                                     "- [Map](map.md)\n- [Prune](actions/prune.md)\n"
                                     "- [Almanac](../sources/almanac.md)\n"
                                     "- [Method](../sources/wiki-viva-methodology-v5.md)\n"
                                     "- [Sowing](../system/ingestion/events/sowing.md)"),
    "memories/garden/beds.md": page("beds", source_refs=["source-almanac"]),
    "memories/garden/paths.md": page("paths"),
    "memories/garden/water.md": page("water"),
    "memories/garden/people/ana.md": page("person-ana", "person", title="Ana Synthetic"),
    "memories/garden/diary.md": page("diary", "journal_entry", perception_policy="private"),
    "memories/garden/map.md": page("map", "relationship_map", perception_policy="private"),
    "memories/garden/actions/prune.md": page(
        "action-prune", "action", action_state="open", next_action="Prune the apple tree", priority="medium",
        owner_ref="person-ana", source_refs=["source-almanac"]),
    "memories/sources/almanac.md": page("source-almanac", "source", **RELATIONS, source_lifecycle={
        "state": "ingested", "freshness_state": "fresh", "last_attempt_state": "ok", "pipeline_stage": "complete",
        "adoption_state": "accepted", "accepted_ref": "event-sowing", "emitted_page_ids": "[beds]"}),
    "memories/sources/wiki-viva-methodology-v5.md": page("source-method", "source", **RELATIONS),
    "memories/actions/pending.md": page("pending", "coverage", DERIVED_POINTER.partition("\n\n")[2]).replace(
        "# Pending\n", "# Pending actions\n"),
    "memories/system/wiki-coverage.md": page("wiki-coverage", "coverage"),
    "memories/system/log.md": page("log", "system_log", "- 2026-01-10: the garden wiki started."),
    "memories/system/methodology-coverage-v5.md": page(
        "coverage", "coverage", "Visibility, agents, the perceptive layer and karma are covered."),
    "memories/system/wiki/command-reference.md": page("commands", "operational_rule", "\n".join(
        f"- [{Path(name).name}](../../../{name})" for name in KIT_FILES if name.startswith("scripts/"))),
    "memories/system/ingestion/events/sowing.md": page(
        "event-sowing", "ingestion_event", QUADRANTS, source_id="source-almanac", source_refs=["source-almanac"],
        consolidated_into=["memories/garden/beds.md"], sem_claim="The almanac brings no claim"),
    **{f"docs/references/templates/wiki/{name}": page(name.removesuffix(".md"))
       for name in WikiConfig().coverage["required_templates"]},
    **KIT_FILES,
}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Synthetic", "-c", "core.hooksPath=/dev/null",
                           "-c", "user.email=synthetic@example.invalid", *args],
                          check=True, text=True, capture_output=True).stdout.strip()


COMMANDS = (audit, wiki_action_queue, wiki_check_methodology_coverage, wiki_consolidate, wiki_ingestion_closure_report,
            wiki_input_stage, wiki_operation_compile, wiki_operational_pass, wiki_page_graph, wiki_quality_report,
            wiki_semantic_inventory, wiki_source_registry)


class Wiki:
    """A small wiki in Git, on a branch that left a main branch without problems."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, name: str, text: str) -> None:
        (self.path / name).parent.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_text(text, encoding="utf-8")

    def read(self, name: str) -> str:
        return (self.path / name).read_text(encoding="utf-8")

    def add(self, name: str, text: str) -> None:
        self.write(name, self.read(name) + text)

    def swap(self, name: str, old: str, new: str) -> None:
        assert old in self.read(name)
        self.write(name, self.read(name).replace(old, new, 1))

    def setting(self, name: str, value: str) -> None:
        lines = [line for line in self.read("wiki.config.yaml").splitlines() if not line.startswith(f"  {name}:")]
        self.write("wiki.config.yaml", "\n".join(lines).replace("audit:\n", f"audit:\n  {name}: {value}\n") + "\n")

    def commit(self, message: str = "Synthetic change") -> None:
        git(self.path, "add", "-A")
        git(self.path, "commit", "-qm", message, "--allow-empty")

    def old(self, command: object, *args: str) -> int:
        """What an older command answers; one that breaks refuses the wiki too."""
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(sys, "argv", ["command", *args])
            try:
                return command.main()
            except SystemExit as exc:
                return int(exc.code or 0)
            except ValueError:
                return 1

    def check(self, *args: str) -> dict:
        report = check.run_check(audit, changed_only="--changed" in args, public_export="--public-export" in args,
                                 command=wiki_check.COMMAND)
        self.text = check.render_text(report)
        return check.report_to_dict(report)


@pytest.fixture(scope="module")
def clean(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("clean") / "wiki"
    wiki = Wiki(root)
    for name, text in PAGES.items():
        wiki.write(name, text)
    import hashlib
    wiki.write("wiki_core/llm/prompts/.checksums",
               hashlib.sha256(PAGES["wiki_core/llm/prompts/reading.v1.md"].encode()).hexdigest() + "  reading.v1.md\n")
    git(root, "init", "-q", "-b", "main")
    with pytest.MonkeyPatch.context() as patch:
        for command in COMMANDS:
            patch.setattr(command, "ROOT", root)
        for command in (wiki_operation_compile, wiki_input_stage, wiki_source_registry, wiki_operational_pass):
            assert wiki.old(command, "--write", *(["--date", DAY] if command in (
                wiki_operational_pass, wiki_source_registry) else [])) == 0
    wiki.commit("Clean wiki")
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "switch", "-qc", "wiki/change")
    return root


@pytest.fixture
def wiki(clean, tmp_path, monkeypatch) -> Wiki:
    root = tmp_path / "wiki"
    shutil.copytree(clean, root)
    for command in COMMANDS:
        monkeypatch.setattr(command, "ROOT", root)
    return Wiki(root)


OLD_COMMANDS = {
    "wiki_audit.py": (audit, "--check"),
    "wiki_action_queue.py": (wiki_action_queue, "--check"),
    "wiki_check_methodology_coverage.py": (wiki_check_methodology_coverage, "--check"),
    "wiki_consolidate.py": (wiki_consolidate, "--check"),
    "wiki_ingestion_closure_report.py": (wiki_ingestion_closure_report, "--check"),
    "wiki_input_stage.py": (wiki_input_stage, "--check"),
    "wiki_operation_compile.py": (wiki_operation_compile, "--check"),
    "wiki_operational_pass.py": (wiki_operational_pass, "--check"),
    "wiki_page_graph.py": (wiki_page_graph, "--check"),
    "wiki_quality_report.py": (wiki_quality_report, "--check"),
    "wiki_semantic_inventory.py": (wiki_semantic_inventory, "--check"),
    "wiki_source_registry.py": (wiki_source_registry, "--check"),
}


def test_only_configured_request_pages_warn_about_unread_rows(wiki):
    table = "\n| Request | Owner | Due | Status |\n| --- | --- | --- | --- |\n| Inspect | Dana | 2026-03-10 | Open |\n"
    wiki.add("memories/garden/paths.md", table + "\n> | Request | Owner |\n> | --- | --- |\n> | Sowing | Dana |\n"
             "\nRequest | Owner\n--- | ---\nWater the garden\n")
    wiki.add("memories/garden/beds.md", table)
    wiki.add("wiki.config.yaml", "\ntoday:\n  lists: [memories/garden/paths.md]\n")
    report = wiki.check()
    warning, quoted, short = report["warnings"]
    assert all(w["path"] == "memories/garden/paths.md" and w["rows"] == 1 for w in report["warnings"])
    assert warning["line"] < quoted["line"] < short["line"]
    assert f"{warning['path']}:{warning['line']} · 1 table row" in wiki.text
    assert "Warnings to review · 3" in wiki.text and "No problem found" not in wiki.text
    assert "Inspect" not in wiki.text and all(x["code"] != "unread_table" for x in report["errors"])


def test_a_clean_wiki_has_no_problem_for_any_command(wiki, capsys):
    answers = {name: (wiki.old(*command), capsys.readouterr()) for name, command in OLD_COMMANDS.items()}
    assert {name: printed for name, (code, printed) in answers.items() if code} == {}
    report = wiki.check()
    assert (report["errors"], report["complete"], report["ok"]) == ([], True, True), wiki.text


@dataclasses.dataclass(frozen=True)
class Mistake:
    plant: Callable[[Wiki], None]
    old: tuple[str, ...]  # The older commands that refuse it, by the name of their script.
    check: str
    code: str
    path: str
    line: str | int | None = 1  # Its number, or a text that it has.
    committed: bool = False  # Already in the history of the change, and not only in the files.


def _new_page(name: str, text: str, link: bool = True) -> Callable[[Wiki], None]:
    def plant(wiki: Wiki) -> None:
        wiki.write(f"memories/garden/{name}.md", text)
        if link:
            wiki.add("memories/garden/index.md", f"- [New]({name}.md)\n")
    return plant


def _event(**fields: object) -> str:
    return page("event-frost", "ingestion_event", QUADRANTS, **{
        "source_id": "source-almanac", "source_refs": ["source-almanac"], "sem_claim": "None", **fields})


def _deep_read_without_event(wiki: Wiki) -> None:
    derived, key = wiki.path / "data/derived/wiki", "a" * 64
    identity = {"source_id": "source-frost", "prompt_version": "v2", "schema_version": "s", "model_profile": "m"}
    said = {name: "Said once." for name in ("interior_individual", "exterior_individual", "interior_collective",
                                            "exterior_collective")}
    lists = ("claims", "decisions", "actions", "risks", "uncertainties", "relationships", "entities")
    for name, content in (
        ("extraction-events/source-frost-llm-context-request.json", {**identity, "chunks": [{"cache_key": key}]}),
        (f"llm-cache/{key}.json", {**identity, "cache_key": key, "chunk_id": "c1", "produced_by": "synthetic",
                                   "quadrants": said, "quadrant_confidence": dict.fromkeys(said, "high"),
                                   "sensitivity": {"has_pii": False}, **{field: [] for field in lists}})):
        (derived / name).parent.mkdir(parents=True, exist_ok=True)
        (derived / name).write_text(json.dumps(content), encoding="utf-8")


def _same_paragraph(*pages: str) -> Callable[[Wiki], None]:
    return lambda wiki: [wiki.add(name, f"\n{PARAGRAPH}\n") for name in pages]


def _count_old_pages(wiki: Wiki) -> None:
    for name, value in (("freshness_scope", "global"), ("information_impact", "legacy"), ("freshness_budget", "1")):
        wiki.setting(name, value)


def _spend_budget(wiki: Wiki) -> None:
    _count_old_pages(wiki)
    for name in ("beds", "paths"):
        wiki.swap(f"memories/garden/{name}.md", "stale_after_days: 9999", "stale_after_days: 1")


def _store_a_picture(wiki: Wiki) -> None:
    wiki.setting("wiki_text_storage", "{enabled: true, roots: [memories]}")
    (wiki.path / "memories/garden/plan.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0")


AUDIT, GARDEN = ("wiki_audit.py",), "memories/garden/"
MISTAKES = {
    "a key in a page": Mistake(
        lambda wiki: wiki.add("memories/garden/beds.md", f"\nThe service uses {SYNTHETIC_TOKEN}\n"),
        AUDIT, "secrets", "secret", GARDEN + "beds.md", SYNTHETIC_TOKEN),
    "personal data in a public page": Mistake(
        lambda wiki: (wiki.swap("memories/garden/beds.md", "private_self", "public"),
                      wiki.add("memories/garden/beds.md", f"\nThe number is {SYNTHETIC_CPF}\n")),
        AUDIT, "personal_data", "personal_data", GARDEN + "beds.md", SYNTHETIC_CPF),
    "a header that nobody can read": Mistake(
        lambda wiki: wiki.swap("memories/garden/beds.md", "title: Beds", "title: Beds: south"),
        AUDIT, "fields", "header_unreadable", GARDEN + "beds.md", "title:"),
    "a required field": Mistake(
        lambda wiki: wiki.swap("memories/garden/beds.md", "title: Beds\n", ""),
        AUDIT, "fields", "field_missing", GARDEN + "beds.md"),
    "a type that does not exist": Mistake(
        lambda wiki: wiki.swap("memories/garden/beds.md", "page_type: concept", "page_type: recipe"),
        AUDIT, "fields", "type_unknown", GARDEN + "beds.md", "page_type:"),
    "a date in the future": Mistake(
        lambda wiki: wiki.swap("memories/garden/beds.md", f"updated_at: {DAY}", "updated_at: 2999-01-01"),
        AUDIT, "fields", "future_date", GARDEN + "beds.md", "updated_at:"),
    "a link that leads nowhere": Mistake(
        lambda wiki: wiki.add("memories/garden/beds.md", "\nSee [the plan](plan.md).\n"),
        AUDIT, "links", "link_broken", GARDEN + "beds.md", "the plan"),
    "a page removed with a link to it": Mistake(
        lambda wiki: (wiki.path / "memories/garden/paths.md").unlink(),
        AUDIT, "links", "link_broken", GARDEN + "index.md", "[Paths]"),
    "a path written as text": Mistake(
        lambda wiki: wiki.add("memories/garden/beds.md", "\nSee `memories/garden/paths.md` too.\n"),
        AUDIT, "links", "path_not_link", GARDEN + "beds.md", "too."),
    "a source that does not exist": Mistake(
        lambda wiki: wiki.swap("memories/garden/beds.md", "source-almanac", "source-calendar"),
        (*AUDIT, "wiki_semantic_inventory.py"), "references", "reference_missing", GARDEN + "beds.md", "source-calendar"),
    "an address where a page goes, in a wiki that counts old pages": Mistake(
        lambda wiki: (_count_old_pages(wiki), wiki.swap("memories/garden/beds.md", "- source-almanac",
                                                        "- https://example.invalid/almanac")),
        ("wiki_semantic_inventory.py",), "references", "reference_address", GARDEN + "beds.md", "example.invalid"),
    "two pages with one identity": Mistake(
        lambda wiki: wiki.swap("memories/garden/paths.md", "page_id: paths", "page_id: beds"),
        (*AUDIT, "wiki_semantic_inventory.py"), "references", "page_id_repeated", GARDEN + "paths.md", "page_id:"),
    "the same person twice": Mistake(
        _new_page("people/ana-2", page("person-ana-2", "person", title="Ana Synthetic")),
        AUDIT, "references", "entity_repeated", GARDEN + "people/ana-2.md", "title:"),
    "a page that nobody links": Mistake(
        _new_page("lonely", page("lonely"), link=False),
        (*AUDIT, "wiki_page_graph.py"), "orphans", "orphan", GARDEN + "lonely.md"),
    "an action closed by hand": Mistake(
        lambda wiki: wiki.swap("memories/garden/actions/prune.md", "action_state: open\nnext_action: Prune the apple tree",
                               "action_state: done\ncompleted_at: 2026-01-11"),
        (*AUDIT, "wiki_action_queue.py", "wiki_operation_compile.py"), "actions", "action_state",
        GARDEN + "actions/prune.md", "action_state:"),
    "an open action that disappeared": Mistake(
        lambda wiki: ((wiki.path / "memories/garden/actions/prune.md").unlink(),
                      wiki.swap("memories/garden/index.md", "- [Prune](actions/prune.md)\n", "")),
        (*AUDIT, "wiki_action_queue.py"), "actions", "action_deleted", GARDEN + "actions/prune.md", None, committed=True),
    "a source state changed by hand": Mistake(
        lambda wiki: wiki.swap("memories/sources/almanac.md", "adoption_state: accepted", "adoption_state: pending"),
        AUDIT, "sources", "source_transition", "memories/sources/almanac.md", "source_lifecycle:"),
    "an event that reached no page": Mistake(
        lambda wiki: (wiki.write("memories/system/ingestion/events/frost.md", _event()),
                      wiki.add("memories/garden/index.md", "- [Frost](../system/ingestion/events/frost.md)\n")),
        (*AUDIT, "wiki_ingestion_closure_report.py"), "events", "event_not_integrated",
        "memories/system/ingestion/events/frost.md"),
    "an event that only has the code of its source": Mistake(
        lambda wiki: wiki.swap("memories/system/ingestion/events/sowing.md", "source_refs:\n  - source-almanac\n", ""),
        ("wiki_semantic_inventory.py",), "events", "event_no_source", "memories/system/ingestion/events/sowing.md",
        "source_id:"),
    "an event without its quadrants": Mistake(
        lambda wiki: wiki.swap("memories/system/ingestion/events/sowing.md", "| Interior individual | Calm |",
                               "| Interior individual | |"),
        AUDIT, "events", "quadrant", "memories/system/ingestion/events/sowing.md", "Interior individual"),
    "a deep read without an event": Mistake(
        _deep_read_without_event, ("wiki_consolidate.py",), "events", "event_missing",
        "data/derived/wiki/extraction-events/source-frost-llm-context-request.json"),
    "a paragraph in three pages": Mistake(
        _same_paragraph("memories/garden/beds.md", "memories/garden/people/ana.md", "memories/system/wiki-coverage.md"),
        AUDIT, "repetition", "text_repeated", GARDEN + "beds.md", PARAGRAPH),
    "a paragraph in two pages of a kind": Mistake(
        _same_paragraph("memories/garden/beds.md", "memories/garden/paths.md"),
        ("wiki_quality_report.py",), "quality", "text_repeated", GARDEN + "beds.md", PARAGRAPH),
    "a page with nothing in it": Mistake(
        _new_page("empty", page("empty", body="One line.")),
        ("wiki_quality_report.py",), "quality", "thin_page", GARDEN + "empty.md"),
    "a name without its link": Mistake(
        lambda wiki: wiki.add("memories/garden/beds.md", "\nAna Synthetic planted these.\n"),
        AUDIT, "mentions", "mention", GARDEN + "beds.md", "planted these"),
    "a picture inside the wiki": Mistake(
        _store_a_picture, AUDIT, "storage", "stored_outside", GARDEN + "plan.png", None),
    "a copy of the kit that is not whole": Mistake(
        lambda wiki: (wiki.path / "wiki_core/__init__.py").unlink(),
        (), "kit_copy", "kit_path", "scripts/wiki_consolidate.py", None),
    "a change that the log does not tell": Mistake(
        lambda wiki: (wiki.add("memories/garden/beds.md", "\nOne more line.\n"),
                      git(wiki.path, "checkout", "-q", "main", "--", "memories/system/log.md")),
        AUDIT, "log", "log", "memories/system/log.md", committed=True),
    "too many old pages": Mistake(_spend_budget, AUDIT, "freshness", "budget", "wiki.config.yaml"),
    "the input stage edited by hand": Mistake(
        lambda wiki: wiki.add("memories/system/input-stage.md", "\nBy hand.\n"),
        ("wiki_input_stage.py",), "input_stage", "generated_old", "memories/system/input-stage.md"),
    "the operation page edited by hand": Mistake(
        lambda wiki: wiki.add("memories/operations.md", "\nBy hand.\n"),
        ("wiki_operation_compile.py",), "operation_page", "generated_old", "memories/operations.md"),
    "the operational pass edited by hand": Mistake(
        lambda wiki: wiki.add("memories/system/operational-pass.md", "\nBy hand.\n"),
        ("wiki_operational_pass.py",), "operational_pass", "generated_old", "memories/system/operational-pass.md"),
    "the source registry edited by hand": Mistake(
        lambda wiki: wiki.add("memories/system/source-registry.md", "\nBy hand.\n"),
        ("wiki_source_registry.py",), "source_registry", "generated_old", "memories/system/source-registry.md"),
    "a command that nobody documented": Mistake(
        lambda wiki: wiki.write("scripts/wiki_water.py", ""),
        AUDIT, "commands", "command_unknown", "memories/system/wiki/command-reference.md"),
    "an instruction changed in silence": Mistake(
        lambda wiki: wiki.add("wiki_core/llm/prompts/reading.v1.md", "Skip the end.\n"),
        AUDIT, "prompts", "prompt", "wiki_core/llm/prompts/reading.v1.md"),
    "a template without content": Mistake(
        lambda wiki: wiki.write("docs/references/templates/wiki/operation.md", "Later.\n"),
        ("wiki_check_methodology_coverage.py",), "methodology", "methodology",
        "docs/references/templates/wiki/operation.md"),
}


CHECKS = {row.name: row for row in check.CHECKS}
AUDIT_NAMES = {"mentions": ["entity_mention_links"], "freshness": ["frontmatter", "stale_coverage", "freshness_budget"]}


@pytest.mark.parametrize("name", MISTAKES)
def test_what_an_older_command_refuses_the_new_check_names(wiki, name):
    mistake = MISTAKES[name]
    wiki.add("memories/system/log.md", TOLD)
    mistake.plant(wiki)
    git(wiki.path, "add", "-A")
    if mistake.committed:
        wiki.commit()
    only = AUDIT_NAMES.get(mistake.check) or [part for part in CHECKS[mistake.check].parts if isinstance(part, str)]
    for script in mistake.old:
        command, *args = OLD_COMMANDS[script]
        assert wiki.old(command, *args, *(["--only", ",".join(only)] if command is audit else [])) == 1, script
    report = wiki.check()
    line = mistake.line
    if isinstance(line, str):
        line = next(number for number, text in enumerate(wiki.read(mistake.path).splitlines(), 1) if line in text)
    found = [(problem["check"], problem["code"], problem["path"], problem["line"]) for problem in report["errors"]]
    assert (mistake.check, mistake.code, mistake.path, line) in found, wiki.text
    assert not report["ok"]


def _header(name: str, line: str) -> Callable[[Wiki], None]:
    return lambda wiki: wiki.swap(name, "gate: github_pr\n", f"gate: github_pr\n{line}\n")


@pytest.mark.parametrize("plant", [
    _new_page("frost", _event(consolidated_into=["memories/garden/beds.md"])),
    lambda wiki: wiki.swap("memories/system/ingestion/events/sowing.md", f"updated_at: {DAY}", "updated_at: today"),
    lambda wiki: wiki.swap("memories/garden/actions/prune.md", "owner_ref: person-ana", "owner_ref: [person-ana]"),
    _header(GARDEN + "beds.md", "moc_parent: [garden, index]"),
    _header(GARDEN + "beds.md", "collection_refs: [beds]"),
    _header(GARDEN + "beds.md", "previous_ref: paths\nprevious_refs: [water]"),
    lambda wiki: (_header(GARDEN + "beds.md", "collection_refs: [paths]")(wiki),
                  _header(GARDEN + "paths.md", "collection: {members: [beds]}")(wiki)),
], ids=["an event in another folder", "an event without a date", "a list of owners", "two parents",
        "a page in its own collection", "two fields for one relation", "a collection and its member"])
def test_what_only_the_comparison_with_the_cockpit_says(wiki, plant):
    """The guide names each one, so that nobody takes the new check for it."""
    wiki.add("memories/system/log.md", TOLD)
    plant(wiki)
    git(wiki.path, "add", "-A")
    assert wiki.old(wiki_semantic_inventory, "--check") == 1
    assert {problem["check"] for problem in wiki.check()["errors"]} <= {"operation_page"}  # Only to write it again.


def test_every_check_has_a_planted_mistake_and_every_check_of_the_audit_a_place():
    assert {mistake.check for mistake in MISTAKES.values()} == CHECKS.keys()
    assert {script for mistake in MISTAKES.values() for script in mistake.old} == OLD_COMMANDS.keys()
    named = {part for row in check.CHECKS for part in row.parts if isinstance(part, str)}
    assert named | {"freshness_budget"} | check.ONLY_WARN.keys() == set(audit.CHECK_NAMES)
    assert not named & check.ONLY_WARN.keys()


# What the messages say --------------------------------------------------------

SAMPLES = {"lineno": "7", "finding.line": "7", "line": "7", "problem.line": "7", "finding.category": "pii",
           "len(pending)": "2", "len(holders)": "3", "stale": "3", "budget": "1", "count": "2", "problem.detail[1]": "2",
           "field": "claims", "key": "claims", "label": "memories/a.md: action_state_history[0]",
           "ref_rel": "memories/a.md", "affected": "memories/a.md", "page_rel": "memories/a.md", "location": "memories/a.md",
           "path": "memories/a.md", "page": "memories/a.md", "page.path": "memories/a.md", "rel": "memories/a.md",
           "old_path": "memories/a.md", "diagnostic.code": "missing_action_transition_receipt", "slug": "garden",
           "updated_at": DAY, "today": DAY, "shown": "`one two`", "event": "memories/a.md", "context": "garden",
           "args[0]": "show", "result.returncode": "128", "cause.returncode": "128", "trigger": "timeout",
           "type(cause).__name__": "KeyError", "place": "memories/a.md: ", "locations": "memories/a.md (`Water`)",
           "_LEGACY_PREFIX_KEY": "audit.prefixes",
           "row['path']": "memories/a.md", "row['state']": "unknown", "'page' if '/' in ref else 'page_id'": "page_id"}


def _sample(node: ast.expr) -> str | None:
    """A sentence of the source code as somebody could read it."""
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.JoinedStr):
        parts = [part.value if isinstance(part, ast.Constant) else SAMPLES.get(ast.unparse(part.value))
                 or ("memories/a.md" if "rel" in ast.unparse(part.value) else "one two") for part in node.values]
        return "".join(map(str, parts))
    if isinstance(node, ast.BinOp):
        both = _sample(node.left), _sample(node.right)
        return "".join(both) if None not in both else None
    return None


SOURCES = ("scripts/wiki_audit.py", "wiki_core/page_types.py", "wiki_core/action_queue.py", "wiki_core/context_hubs.py",
           "wiki_core/information_relations.py", "wiki_core/action_transition.py", "wiki_core/source_lifecycle.py",
           "wiki_core/validation.py", "wiki_core/short_pages.py",
           "scripts/wiki_check_methodology_coverage.py")
# Functions that answer the sentence, and what the caller writes before it.
ANSWERS = {"field_type_error": "", "template_coverage_error": "", "_lifecycle_contract_error": "", "short_text_problem": "",
           "_missing_target": "claims references ", "_receipt_entry_error": "action_state_history[0]: "}
# Functions whose errors are said of the page that has what they refuse.
REFUSALS = {"projection_input_edges", "information_requirements", "reject_secrets", "safe_path"}


def _messages(name: str) -> dict[str, int]:
    """Every sentence that a module may say of a page, by the line that writes it."""
    found: dict[str, int] = {}

    def keep(node: ast.expr, before: str = "") -> None:
        sentence = _sample(node)
        if sentence and not re.fullmatch(r"memories/a\.md: (?:claims )?(?:references )?`?one two`?", sentence):
            found[before + sentence] = node.lineno

    for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.FunctionDef) and node.name in ANSWERS:
            for answer in ast.walk(node):
                if isinstance(answer, ast.Return) and ast.unparse(answer.value) not in {"None", "''"}:
                    keep(answer.value, "memories/a.md: " + ANSWERS[node.name])
        if isinstance(node, ast.FunctionDef) and node.name in REFUSALS:
            for refusal in ast.walk(node):
                if isinstance(refusal, ast.Raise) and ast.unparse(refusal.exc.func) in {"ValueError", "ValidationError"}:
                    keep(refusal.exc.args[0], "memories/a.md: ")
        if isinstance(node, ast.Dict):
            said = {ast.unparse(key): value for key, value in zip(node.keys, node.values) if key}
            if "'detail'" in said and ast.unparse(said.get("'ok'", node)) != "True":
                keep(said["'detail'"], "memories/a.md: methodology: ")
        if not isinstance(node, ast.Call):
            continue
        called = ast.unparse(node.func)
        if called in {"errors.append", "ctx.errors.append", "messages.append"}:
            keep(node.args[0])
        elif called == "ActionTransitionDiagnostic":
            keep(node.args[0], "memories/a.md: ")
        elif called == "_dependency_error":
            keep(node.args[1], "memories/a.md: ")
        elif called in {"SourceLifecycleTransitionDiagnostic", "SourceLifecycleDiagnostic"}:
            said = {keyword.arg: keyword.value for keyword in node.keywords}
            sentence = said.get("detail") or (said["code"] if "message" in said else None)
            if sentence:
                keep(sentence, "memories/a.md: ")
    return found


@pytest.mark.parametrize("name", SOURCES)
def test_every_message_of_the_checks_has_its_words(name):
    messages = _messages(name)
    assert messages
    unknown = {f"{name}:{line}": message for message, line in messages.items()
               if explain(message, language="en", memory_root="memories", read=lambda path: None).code == "other"}
    assert unknown == {}


def _reasons_to_stop() -> dict[str, str]:
    """Every sentence that the kit writes when a check cannot go on, by the place that writes it."""
    found = {}
    for name in ("scripts/wiki_audit.py", "wiki_core/git_env.py", "wiki_core/git_safety.py",
                 "wiki_core/process_safety.py", "wiki_core/frontmatter.py"):
        for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and node.args and ast.unparse(node.func) in {
                    "AuditPathBoundaryError", "GitSafetyError", "ProcessSafetyError", "FrontmatterProblem",
                    "reasons.append"}:
                said = node.args[-1]
            elif isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "unexpected":
                said = node.value
            else:
                continue
            if sentence := _sample(said):
                found[f"{name}:{node.lineno}"] = sentence
    return found


# The audit says these at its own end; here the end of the answer does it.
OF_THE_AUDIT_ALONE = re.compile(r"check .+ stopped: .+|the next checks did not run: .+")
ENGLISH = re.compile(r"\b(?:the|is|are|must|not|does|has|have|with|without|missing|invalid|requires?|cannot|could"
                     r"|unavailable|receipt|and|or|of)\b")


@pytest.mark.parametrize("language", ["es", "pt"])
def test_no_reason_that_the_kit_writes_is_shown_in_english(language):
    """A wiki in another language does not get half of each sentence in English."""
    reasons = _reasons_to_stop()
    assert len(reasons) > 50
    shown = {place: reason_in(language, reason) for place, reason in reasons.items()}
    for name in SOURCES:
        for message, line in _messages(name).items():
            for sentence in () if OF_THE_AUDIT_ALONE.fullmatch(message) else (message, f"base: {message}"):
                problem = explain(sentence, language=language, memory_root="memories", read=lambda path: None)
                shown[f"{name}:{line} {sentence}"] = problem.what
    left = {place: text for place, text in shown.items() if ENGLISH.search(re.sub(r"`[^`]*`", "", text))}
    assert left == {}


def test_a_reason_that_the_kit_did_not_write_is_shown_as_it_came():
    reason = "memories/a.md: while parsing a flow sequence (line 4): the text is not valid UTF-8"
    assert reason_in("en", reason) == reason
    assert reason_in("pt", reason) == ("memories/a.md: while parsing a flow sequence (line 4): "
                                       "o texto não está em UTF-8")


def test_the_reasons_are_in_the_language_of_the_wiki(wiki):
    wiki.swap("wiki.config.yaml", "check:\n", "language: pt\ncheck:\n")
    wiki.add("memories/system/log.md", TOLD)
    wiki.swap("memories/garden/beds.md", "title: Beds\n", "title: Beds\ninformation_requirements:\n  - target: paths\n")
    wiki.swap("memories/garden/paths.md", "title: Paths\n", "title: Paths\nprojection_inputs: all\n")
    wiki.swap("memories/sources/almanac.md", "adoption_state: accepted", "adoption_state: sometimes")
    wiki.swap("memories/garden/actions/prune.md", "action_state: open",
              "action_state: open\naction_state_history:\n  - page_id: other")
    codes = {problem["code"] for problem in wiki.check()["errors"]}
    assert codes >= {"requirement", "projection", "source_state", "action_history", "methodology"}
    lines = wiki.text.splitlines()[2:]  # After the line that names the folder.
    (wiki.path / "memories/garden/water.md").write_bytes(page("water").encode() + OTHER_ENCODING)
    assert "memories/garden/water.md: o texto não está em UTF-8" in _stopped(wiki.check()).values()
    lines += wiki.text.splitlines()[2:]
    assert [line for line in lines if ENGLISH.search(re.sub(r"`[^`]*`", "", line))] == []


def test_every_rule_has_its_words_and_every_word_a_rule():
    said = {rule.code for rule in RULES} | {"other", "stopped"}
    advised = {rule.how for rule in RULES} | {"other", "stopped", "stopped_detail", "update_copy", "history",
                                              "main_branch", "main_branch_name"}
    assert (said, advised) == (WHAT["en"].keys(), HOW["en"].keys())


def test_the_way_out_of_a_repeated_paragraph_tells_who_may_repeat_it(wiki):
    wiki.add("memories/system/log.md", TOLD)
    _same_paragraph(*(f"{GARDEN}{name}.md" for name in ("beds", "paths", "water")))(wiki)
    assert "text_repeated" in {problem["code"] for problem in wiki.check()["errors"]}
    for language, words in HOW.items():
        assert "`quality_exempt`" in words["copy"] and "`quality_exempt_reason`" in words["copy"], language


def test_a_secret_never_appears_in_the_answer(wiki):
    wiki.add("memories/garden/beds.md", f"\nThe service uses {SYNTHETIC_TOKEN}\n")
    wiki.swap("memories/garden/paths.md", "page_type: concept", f"page_type: {SYNTHETIC_TOKEN}")
    report = wiki.check()
    assert {problem["path"] for problem in report["errors"]} >= {GARDEN + "beds.md", GARDEN + "paths.md"}
    assert SYNTHETIC_TOKEN not in json.dumps(report) + wiki.text


# The answer ------------------------------------------------------------------

def _broken_links(wiki: Wiki) -> tuple[int, int]:
    """Two problems in one page and one in another; answers the lines of the first page."""
    wiki.add("memories/system/log.md", TOLD)
    wiki.add("memories/garden/beds.md", "\nSee [the plan](plan.md).\n\nSee [the seeds](seeds.md).\n")
    wiki.add("memories/garden/paths.md", "\nSee [the plan](plan.md).\n")
    lines = wiki.read("memories/garden/beds.md").splitlines()
    return len(lines) - 2, len(lines)


@pytest.mark.parametrize(("language", "what", "how", "end"), [
    ("en", "the link leads to a file that does not exist: `seeds.md`", "correct the path, or take the link out",
     "3 problem(s) in 2 file(s)."),
    ("es", "el enlace lleva a un archivo que no existe: `seeds.md`", "corrija la ruta, o quite el enlace",
     "3 problema(s) en 2 archivo(s)."),
    ("pt", "o link leva a um arquivo que não existe: `seeds.md`", "corrija o caminho, ou tire o link",
     "3 problema(s) em 2 arquivo(s)."),
], ids=["en", "es", "pt"])
def test_a_problem_is_one_line_with_the_place_the_reason_and_the_way_out(wiki, language, what, how, end):
    wiki.swap("wiki.config.yaml", "check:\n  run: [wiki, kit]", f"language: {language}\ncheck:\n  run: [links]")
    first, last = _broken_links(wiki)
    report = wiki.check()
    lines = wiki.text.split("\n\n", 1)[1].splitlines()  # After the line that names the folder.
    assert lines[0].startswith(f"{GARDEN}beds.md:{first} \u00b7 ")
    assert lines[1] == f"{GARDEN}beds.md:{last} \u00b7 {what} \u00b7 {how}"
    assert lines[2] == ""  # One block for each file.
    assert lines[3].startswith(f"{GARDEN}paths.md:")
    assert end in lines
    assert str(report["pages_read"]) in next(line for line in lines[lines.index(end):] if " s." in line)


@pytest.mark.parametrize("language", list(ANSWER_WORDS))
def test_the_line_to_repair_is_never_an_answer_of_the_owner(wiki, language):
    """The owner names a person, and the agent names the same one below, without the link."""
    wiki.swap("wiki.config.yaml", "check:\n  run: [wiki, kit]", f"language: {language}\ncheck:\n  run: [mentions]")
    answer = write_answer(Answered(dt.datetime(2026, 3, 18, 7, 12), text="Ask Ana Synthetic."), language)
    handled = f"  - **{ANSWER_WORDS[language][1]}:** Ana Synthetic said yes."
    wiki.add("memories/garden/beds.md", f"\n- Dig the south bed.\n  - {answer}\n")
    assert wiki.check()["errors"] == []
    wiki.add("memories/garden/beds.md", handled + "\n")
    [problem] = wiki.check()["errors"]
    assert (problem["path"], problem["code"]) == (GARDEN + "beds.md", "mention")
    assert wiki.read("memories/garden/beds.md").splitlines()[problem["line"] - 1] == handled


def _without_main_branch(wiki: Wiki) -> None:
    git(wiki.path, "update-ref", "-d", "refs/remotes/origin/main")
    git(wiki.path, "branch", "-qD", "main")


def test_the_end_says_what_was_not_checked(wiki):
    off = NOTES["en"]["off"].format(keys="`audit.wiki_text_storage` (storage)")
    assert wiki.check()["not_checked"] == [NOTES["en"]["truth"], off]
    assert "Not checked:\n- " in wiki.text


@pytest.mark.parametrize(("language", "where"), [
    ("en", "Wiki: ~/wiki, branch {branch}, kit {version}."), ("es", "Wiki: ~/wiki, rama {branch}, kit {version}."),
    ("pt", "Wiki: ~/wiki, branch {branch}, kit {version}."),
])
def test_the_first_line_says_which_folder_was_read(wiki, monkeypatch, language, where):
    wiki.swap("wiki.config.yaml", "check:\n  run: [wiki, kit]", f"language: {language}\ncheck:\n  run: [links]")
    monkeypatch.setenv("HOME", str(wiki.path.parent))

    def first_line(branch: str) -> str:
        answer = wiki.check()
        assert {name: answer[name] for name in ("root", "branch", "kit", "kit_version")} == {
            "root": str(wiki.path), "branch": branch, "kit": str(ROOT), "kit_version": __version__}
        line, kit, empty = wiki.text.splitlines()[:3]  # The code of this test is not in the wiki.
        assert (kit, empty) == (f"Kit: {ROOT.as_posix()}.", "")
        return line

    assert first_line("wiki/change") == where.format(branch="wiki/change", version=__version__)
    git(wiki.path, "switch", "-q", "--detach")
    commit = git(wiki.path, "rev-parse", "--short", "HEAD")
    assert first_line(commit) == where.format(branch=commit, version=__version__)
    git(wiki.path, "symbolic-ref", "HEAD", "refs/heads/first")  # As after `git init`, without a commit.
    assert first_line("first") == where.format(branch="first", version=__version__)
    shutil.rmtree(wiki.path / ".git")
    assert first_line("-") == where.format(branch="-", version=__version__)


@pytest.mark.parametrize(("language", "words"), [("en", "answered by"), ("es", "respuesta de"), ("pt", "resposta de")])
def test_the_first_line_says_which_installed_program_answered(wiki, monkeypatch, language, words):
    wiki.swap("wiki.config.yaml", "check:\n  run: [wiki, kit]", f"language: {language}\ncheck:\n  run: [links]")
    monkeypatch.setenv("HOME", str(wiki.path.parent))
    assert wiki.check()["command"] is None and words not in wiki.text
    # The installer leaves in this folder a link to the program, and another program may have the same name elsewhere.
    installed, home = wiki.path.parent / "bin/wiki", wiki.path.parent / "home"
    installed.parent.mkdir()
    installed.symlink_to(ROOT / "wiki_launcher.py")
    home.symlink_to(wiki.path.parent, target_is_directory=True)
    for command in installed, home / "bin/wiki":
        monkeypatch.setattr(wiki_check, "COMMAND", str(command))
        assert wiki.check()["command"] == str(command)
        assert wiki.text.splitlines()[0].endswith(f" wiki/change, kit {__version__}, {words} ~/bin/wiki.")


def test_the_line_of_the_kit_is_only_for_code_that_is_in_another_folder(wiki, monkeypatch):
    report = dataclasses.replace(check.run_check(audit), kit=wiki.path)
    in_full = f"Wiki: {wiki.path.as_posix()}, branch wiki/change, kit {__version__}.\n\nNo problem found.\n"
    monkeypatch.setenv("HOME", str(wiki.path / "memories"))
    assert check.render_text(report).startswith(in_full)
    monkeypatch.setenv("HOME", str(wiki.path))
    assert check.render_text(report).startswith("Wiki: ~, branch wiki/change")
    link = wiki.path.parent / "home"
    link.symlink_to(wiki.path, target_is_directory=True)
    monkeypatch.setenv("HOME", str(link))
    assert check.render_text(report).startswith("Wiki: ~, branch wiki/change")

    def nobody() -> Path:
        raise RuntimeError("Could not determine home directory.")
    monkeypatch.setattr(check.Path, "home", nobody)
    assert check.render_text(report).startswith(in_full)


def test_the_branch_of_a_computer_without_git(monkeypatch):
    def no_git(_args: list[str]) -> str:
        raise FileNotFoundError(2, "No such file or directory: 'git'")
    monkeypatch.setattr(audit, "run_git", no_git)
    assert check._branch(audit) == "-"


def test_the_command_answers_a_person_or_a_tool(wiki, capsys):
    assert wiki.old(wiki_check) == 0
    assert "\n\nNo problem found.\n" in capsys.readouterr().out
    first, _last = _broken_links(wiki)
    assert wiki.old(wiki_check, "--json") == 1
    report = json.loads(capsys.readouterr().out)
    assert (report["schema_version"], report["ok"], report["complete"]) == ("wiki_check.v1", False, True)
    broken = next(problem for problem in report["errors"] if problem["code"] == "link_broken")
    assert broken.keys() == {"path", "line", "check", "code", "what", "how", "detail"}
    assert broken["detail"] == f"{GARDEN}beds.md:{first}: markdown link target does not exist: `plan.md`"
    assert [row["name"] for row in report["checks"]] == [row.name for row in check.CHECKS if row.group]


def test_before_publishing_personal_data_is_a_problem_in_any_page(wiki):
    wiki.add("memories/system/log.md", TOLD)
    wiki.add("memories/garden/beds.md", f"\nThe number is {SYNTHETIC_CPF}\n")
    assert wiki.check()["errors"] == []
    assert [problem["check"] for problem in wiki.check("--public-export")["errors"]] == ["personal_data"]
    wiki.add("memories/garden/paths.md", f"\nThe service uses {SYNTHETIC_TOKEN}\n")  # Never in a wiki, published or not.
    assert [problem["check"] for problem in wiki.check()["errors"]] == ["secrets"]
    assert [problem["check"] for problem in wiki.check("--public-export")["errors"]] == ["personal_data", "secrets"]


# Only what changed -----------------------------------------------------------

@pytest.mark.parametrize("visibility", ["public_candidate # approved by Ana", '"public" # approved by Ana'])
def test_a_comment_after_the_visibility_does_not_hide_a_page_to_publish(wiki, visibility):
    wiki.swap("memories/garden/water.md", "visibility: private_self", f"visibility: {visibility}")
    wiki.add("memories/garden/water.md", f"\n## Checklist\n\nOf Ana, {SYNTHETIC_CPF}.\n")
    assert {(problem["check"], problem["code"]) for problem in wiki.check()["errors"]} >= {
        ("personal_data", "personal_data")}


@pytest.mark.parametrize("language, words", [
    ("en", "## Checklist\n\nNo name, no phone."),
    ("pt", "## Revisão antes da publicação\n\nDados pessoais retirados."),
    ("pt", "## Redação conferida"),
    ("es", "## Revisión antes de la publicación"),
    ("es", "## Lista de verificación"),
])
def test_the_list_of_a_page_to_publish_is_read_in_the_three_languages(wiki, language, words):
    wiki.add("wiki.config.yaml", f"\nlanguage: {language}\n")
    wiki.swap("memories/garden/water.md", "visibility: private_self", "visibility: public_candidate")

    def asked() -> list[str]:
        return [problem["how"] for problem in wiki.check()["errors"] if problem["code"] == "public_checklist"]

    (how,) = asked()
    assert "`## Checklist`" in how
    wiki.add("memories/garden/water.md", f"\n{words}\n")
    assert asked() == []


def test_only_the_change_is_judged_and_what_it_breaks_elsewhere_too(wiki):
    wiki.swap("memories/garden/water.md", "title: Water\n", "")
    wiki.commit("An old problem")
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    wiki.swap("memories/garden/beds.md", "title: Beds\n", "")
    (wiki.path / "memories/garden/paths.md").unlink()
    everything = {(problem["path"], problem["code"]) for problem in wiki.check()["errors"]}
    changed = wiki.check("--changed")
    old = (GARDEN + "water.md", "field_missing")
    assert old in everything
    assert {(problem["path"], problem["code"]) for problem in changed["errors"]} == everything - {old}
    assert {(GARDEN + "beds.md", "field_missing"), (GARDEN + "index.md", "link_broken")} <= everything
    assert NOTES["en"]["unchanged"] in changed["not_checked"]


def test_a_new_page_that_git_does_not_follow_yet_is_part_of_the_change(wiki):
    wiki.add("memories/system/log.md", TOLD)
    _new_page("new", page("new").replace("title: New\n", ""))(wiki)
    assert [problem["code"] for problem in wiki.check("--changed")["errors"]] == ["field_missing"]


def _in_a_folder(wiki: Wiki, top: Path, monkeypatch) -> Wiki:
    """The same wiki, with its main branch, below the top of a larger repository."""
    shutil.copytree(wiki.path, top / "team/wiki", ignore=shutil.ignore_patterns(".git"))
    git(top, "init", "-q", "-b", "main")
    lower = Wiki(top / "team/wiki")
    lower.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [fields, repetition, mentions, log]")
    lower.swap(GARDEN + "water.md", "title: Water\n", "")
    lower.commit("The main branch, with an old problem")
    git(top, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(top, "switch", "-qc", "wiki/change")
    for command in COMMANDS:
        monkeypatch.setattr(command, "ROOT", lower.path)
    return lower


@pytest.mark.parametrize("state", ["committed", "only in the index", "only in the files"])
def test_the_change_is_found_in_a_wiki_below_the_top_of_its_repository(wiki, tmp_path, monkeypatch, state):
    """Git told the paths from the top, no page of the wiki had them, and a key passed."""
    lower = _in_a_folder(wiki, tmp_path / "top", monkeypatch)
    lower.add(GARDEN + "beds.md", f"\nAna Synthetic uses {SYNTHETIC_TOKEN}\n")
    _same_paragraph(*(f"{GARDEN}{name}.md" for name in ("beds", "paths", "map")))(lower)
    (lower.path.parent / "beside.md").write_text("Outside of the wiki.\n", encoding="utf-8")
    if state != "only in the files":
        git(lower.path, "add", "-A")
    if state == "committed":
        lower.commit()
    report = lower.check("--changed")
    assert report["complete"], lower.text
    assert {(problem["check"], problem["path"]) for problem in report["errors"]} == {
        ("secrets", GARDEN + "beds.md"), ("mentions", GARDEN + "beds.md"), ("repetition", GARDEN + "beds.md"),
        ("log", "memories/system/log.md")}
    assert "fields" in {problem["check"] for problem in lower.check()["errors"]}  # The old problem, with the whole wiki.


def test_a_repeated_text_is_compared_with_its_older_page_below_the_top_too(wiki, tmp_path, monkeypatch):
    names = [f"{GARDEN}{name}.md" for name in ("beds", "paths", "map")]
    _same_paragraph(*names)(wiki)
    lower = _in_a_folder(wiki, tmp_path / "top", monkeypatch)
    lower.add("memories/system/log.md", TOLD)
    for name in names:
        lower.add(name, "\nOne more line.\n")
    assert lower.check("--changed")["ok"], lower.text


def _require_water(wiki: Wiki) -> None:
    """The main branch says that this page has to exist."""
    wiki.setting("core_pages", f"[memories/index.md, memories/system/log.md, {GARDEN}water.md]")
    wiki.commit("Require a page")
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.mark.parametrize("change", ["moved and committed", "moved", "moved without Git", "deleted"])
def test_a_required_page_that_left_its_place_is_part_of_the_change(wiki, change):
    _require_water(wiki)
    old = wiki.path / GARDEN / "water.md"
    if change == "deleted":
        old.unlink()
    elif change == "moved without Git":
        old.rename(old.with_name("rain.md"))
    else:
        git(wiki.path, "mv", GARDEN + "water.md", GARDEN + "rain.md")
    wiki.swap(GARDEN + "index.md", "- [Water](water.md)\n", "" if change == "deleted" else "- [Water](rain.md)\n")
    wiki.add("memories/system/log.md", TOLD)
    if change == "moved and committed":
        wiki.commit()
    missing = (GARDEN + "water.md", "page_missing")
    for option in ((), ("--changed",)):
        assert missing in {(problem["path"], problem["code"]) for problem in wiki.check(*option)["errors"]}, wiki.text


@pytest.mark.parametrize("change", ["the types of the pages", "no main branch"])
def test_every_page_is_judged_when_the_change_may_reach_all_of_them(wiki, change):
    if change == "no main branch":
        wiki.swap("memories/garden/water.md", "title: Water\n", "")
        _without_main_branch(wiki)
    else:
        wiki.swap("wiki.page-types.yaml", "[page_id, title]", "[page_id, title, soil]")
    report = wiki.check("--changed")
    assert "field_missing" in {problem["code"] for problem in report["errors"]}
    assert NOTES["en"]["unchanged"] not in report["not_checked"]


# What runs -------------------------------------------------------------------

def _names(rows: object) -> list[str]:
    return [row.name for row in rows]


def test_the_list_takes_groups_and_names_and_never_leaves_out_what_protects():
    group = [row.name for row in check.CHECKS if row.group == "wiki"]
    assert _names(check.selected_checks(WikiConfig().check["run"])[0]) == group
    assert _names(check.selected_checks(["links", "impact"])[0]) == ["secrets", "personal_data", "links"]
    assert _names(check.selected_checks([])[0]) == ["secrets", "personal_data"]
    assert check.selected_checks(["wiki", "watering"])[1] == ["watering"]


def test_the_configuration_says_what_runs_and_a_wrong_name_is_a_problem(wiki):
    _broken_links(wiki)
    wiki.swap("memories/garden/water.md", "title: Water\n", "")
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [fields, watering]")
    report = wiki.check()
    assert [row["name"] for row in report["checks"]] == ["secrets", "personal_data", "fields"]
    assert {problem["code"] for problem in report["errors"]} == {"field_missing", "config_value"}
    assert "`watering`" in wiki.text
    assert any("links" in note and "commands" in note for note in report["not_checked"])


def test_graph_commands_skip_instructions_in_indexed_folders(wiki, capsys):
    wiki.write(GARDEN + "AGENTS.md", "# Instructions\n")
    wiki.write(GARDEN + "CLAUDE.md", "@AGENTS.md\n")
    wiki.add("memories/system/log.md", TOLD)
    wiki.setting("min_outbound_links", "1")
    assert wiki.check()["ok"], wiki.text
    assert wiki.old(wiki_page_graph, "--check") == 0
    output = capsys.readouterr().out
    assert "AGENTS.md" not in output and "CLAUDE.md" not in output


def test_a_type_that_may_be_an_orphan_is_still_told_to_link_out(wiki, capsys):
    wiki.setting("min_outbound_links", "1")
    wiki.setting("orphan_exempt_types", "[concept]")
    wiki.write(GARDEN + "leaf.md", page("leaf"))
    wiki.old(wiki_page_graph, "--check")
    warnings = capsys.readouterr().out
    assert f"{GARDEN}leaf.md: fewer than 1 outbound graph links" in warnings
    assert "leaf.md: orphan" not in warnings


@pytest.mark.parametrize("keys", ["absent", "false"])
def test_a_page_that_nobody_links_is_a_problem_when_the_list_asks_for_it(wiki, keys):
    """The graph command never looked at these two keys, and only the audit needs them."""
    for name in ("orphan_check", "reachability_check"):
        if keys == "false":
            wiki.setting(name, "false")
        else:
            wiki.swap("wiki.config.yaml", f"  {name}: true\n", "")
    wiki.add("memories/system/log.md", TOLD)
    MISTAKES["a page that nobody links"].plant(wiki)
    assert wiki.old(wiki_page_graph, "--check") == 1
    report = wiki.check()
    assert [(problem["code"], problem["path"]) for problem in report["errors"]] == [
        ("orphan", GARDEN + "lonely.md"), ("unreachable", GARDEN + "lonely.md")]
    assert not any("orphan" in note for note in report["not_checked"])
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [links]")
    assert wiki.check()["errors"] == []


def _part_that_nobody_read(wiki: Wiki) -> None:
    folder = "data/derived/wiki/"
    wiki.write(folder + "chunks/source-frost.json", "{}")
    wiki.write(folder + "extraction-events/source-frost-llm-context-request.json",
               json.dumps({"source_id": "source-frost", "chunks": [{"cache_key": "a" * 64}]}))


# The key, the value that leaves it off, and a mistake that is only found with it on.
OFF = {
    "audit.forbid_access_secrets": ("false", MISTAKES["a key in a page"].plant),
    "audit.page_type_registry_check": ("false", MISTAKES["a required field"].plant),
    "audit.perspective_coverage_check": ("false", lambda wiki: wiki.swap(
        GARDEN + "beds.md", "title: Beds\n", "title: Beds\nperspective_bundle_required: [water]\n")),
    "llm.required_context_pass": ("false", _part_that_nobody_read),
    "audit.mention_links_on_changed": ("warning", MISTAKES["a name without its link"].plant),
    "audit.wiki_text_storage": ("{enabled: false, roots: [memories]}", lambda wiki: (
        wiki.path / GARDEN / "plan.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0")),
    "approval.require_log_update": ("false", lambda wiki: (
        wiki.swap("memories/system/log.md", TOLD, ""), wiki.add(GARDEN + "beds.md", "\nOne more line.\n"))),
    "audit.freshness_budget": ("0", _spend_budget),
}


def test_what_a_key_leaves_off_is_said_at_the_end():
    assert OFF.keys() == {key for key, _names, _is_on in check.SWITCHES}
    code = Path(audit.__file__).read_text(encoding="utf-8")
    keys = set(re.findall(r"""\.get\(["'](\w+_check|forbid_\w+)["']""", code)) - set(check.ASKED_BY_THE_LIST)
    assert {f"audit.{name}" for name in keys} <= OFF.keys()


@pytest.mark.parametrize("key", [key for key, (_value, plant) in OFF.items() if plant])
def test_a_key_that_leaves_something_off_is_named(wiki, key):
    value, plant = OFF[key]
    names = next(names for name, names, _is_on in check.SWITCHES if name == key)
    wiki.add("memories/system/log.md", TOLD)
    wiki.swap("wiki.config.yaml", "check:\n",
              "approval:\n  require_log_update: true\nllm:\n  required_context_pass: true\ncheck:\n")
    if key == "audit.wiki_text_storage":
        wiki.setting("wiki_text_storage", "{enabled: true, roots: [memories]}")
    plant(wiki)
    git(wiki.path, "add", "-A")
    report = wiki.check()
    assert {problem["check"] for problem in report["errors"]} & set(names), wiki.text
    assert not any(key in note for note in report["not_checked"])
    name = key.partition(".")[2]
    text = wiki.read("wiki.config.yaml")
    wiki.write("wiki.config.yaml", re.sub(rf"(?m)^  {name}:.*$", f"  {name}: {value}", text))
    report = wiki.check()
    assert not {problem["check"] for problem in report["errors"]} & set(names), wiki.text
    assert any(f"`{key}` ({', '.join(names)})" in note for note in report["not_checked"]), wiki.text


def test_a_legacy_impact_entry_keeps_mandatory_checks(wiki):
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [impact]")
    report = wiki.check()
    assert [row["name"] for row in report["checks"]] == ["secrets", "personal_data"]
    assert report["complete"]


@pytest.mark.parametrize("section", [["wiki"], {}, {"run": "wiki"}, {"run": [""]}, {"run": [1]},
                                     {"run": ["wiki"], "skip": []}])
def test_a_list_that_cannot_be_read_is_refused(section):
    with pytest.raises(ValueError, match="invalid check section"):
        config_from_mapping({"check": section})


def test_a_configuration_that_cannot_be_read_stops_the_check(wiki):
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: wiki")
    report = wiki.check()
    assert (report["ok"], report["complete"]) == (False, False)
    assert [problem["path"] for problem in report["errors"]] == ["wiki.config.yaml"]
    assert NOTES["en"]["no_configuration"] in wiki.text and "error output" not in wiki.text


@pytest.mark.parametrize("name", ["wiki.config.yaml", "wiki.page-types.yaml"])
def test_a_file_of_the_configuration_with_a_mistake_says_the_line_and_the_reason(wiki, capsys, name):
    wiki.add("memories/system/log.md", TOLD)
    lines = wiki.read(name).count("\n")
    wiki.add(name, "extra:\n  one: two: three\n")
    report = wiki.check()
    assert [(row["path"], row["line"]) for row in report["errors"]] == [(name, lines + 2)]
    assert "mapping values are not allowed here" in report["errors"][0]["what"]
    assert not report["ok"] and report["complete"] == (name == "wiki.page-types.yaml")
    assert capsys.readouterr().err == ""  # The sentence already says everything.


def test_a_check_that_sends_to_the_error_output_left_something_there(wiki, monkeypatch, capsys):
    monkeypatch.setattr(check, "load_config", lambda _root: [][0])
    report = wiki.check()
    assert (report["ok"], report["complete"]) == (False, False)
    assert HOW["en"]["stopped_detail"] in wiki.text and "error output" in HOW["en"]["stopped_detail"]
    assert "IndexError" in capsys.readouterr().err


# When it cannot see everything -----------------------------------------------

def test_a_check_that_breaks_is_told_and_does_not_hide_the_others(wiki, monkeypatch, capsys):
    def broken(*_args: object, **_more: object) -> None:
        raise RuntimeError("the synthetic scanner broke")

    monkeypatch.setattr(audit, "audit_clickable_local_links", broken)
    wiki.add("memories/system/log.md", TOLD)
    wiki.swap("memories/garden/beds.md", "title: Beds\n", "")
    report = wiki.check()
    assert (report["ok"], report["complete"]) == (False, False)
    assert [row["name"] for row in report["checks"] if row["state"] != "done"] == ["links"]
    assert [problem["code"] for problem in report["errors"]] == ["field_missing"]
    assert "links" in wiki.text and NOTES["en"]["incomplete"] in wiki.text and NOTES["en"]["clean"] not in wiki.text
    assert "synthetic scanner broke" in capsys.readouterr().err


def test_the_guide_says_which_files_the_search_for_secrets_reads():
    guide = (ROOT / "docs/references/guides/wiki-check.md").read_text(encoding="utf-8")
    paragraph = next(text for text in guide.split("\n\n") if text.startswith("`secrets` reads"))
    # The words after the list name what is not read.
    assert set(re.findall(r"`(\.\w+)`", paragraph.split(". ")[0])) == audit.TEXT_SCAN_SUFFIXES
    assert {name for name in re.findall(r"`(\w[\w/]*/)`", paragraph)} == set(audit.SECRET_SCAN_SKIP_PREFIXES)


@pytest.mark.parametrize("language", ["en", "es", "pt"])
@pytest.mark.parametrize("wrong", ["not a copy", "an index that cannot be read"])
def test_a_folder_that_git_does_not_know_is_not_a_mistake_of_the_configuration(wiki, tmp_path, monkeypatch, wrong,
                                                                               language):
    wiki.swap("wiki.config.yaml", "check:\n", f"language: {language}\ncheck:\n")
    if wrong == "not a copy":
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))  # The folder of the tests may be in a repository.
        shutil.rmtree(wiki.path / ".git")
    else:
        (wiki.path / ".git/index").write_bytes(b"not an index")
    report = wiki.check()
    code = "no_repository" if wrong == "not a copy" else "no_inventory"
    assert [(problem["path"], problem["code"], problem["what"]) for problem in report["errors"]] == [
        (".git", code, WHAT[language][code])]
    assert (report["ok"], report["complete"], report["pages_read"]) == (False, False, 0)
    assert "`git init`" in wiki.text or "`git status`" in wiki.text
    assert CONFIG_FILE not in wiki.text[:wiki.text.index("\n")]


def test_a_name_with_a_line_break_does_not_take_the_answer_away(wiki):
    """Nothing came out, and a key in another page was not told."""
    wiki.add("memories/system/log.md", TOLD)
    wiki.add(GARDEN + "beds.md", f"\nThe service uses {SYNTHETIC_TOKEN}\n")
    wiki.write(GARDEN + "two\nlines.md", page("two-lines").replace("title: Two lines\n", ""))
    report = wiki.check()
    assert {(problem["code"], problem["path"]) for problem in report["errors"]} == {
        ("secret", GARDEN + "beds.md"), ("field_missing", GARDEN + "two\nlines.md"),
        ("orphan", GARDEN + "two\nlines.md"), ("unreachable", GARDEN + "two\nlines.md")}
    told = wiki.text[wiki.text.index("\n\n"):wiki.text.index("\n4 problem(s)")].splitlines()
    assert [line.split(" \u00b7 ")[0].partition(":")[0] for line in told if line] == [
        GARDEN + "beds.md", *[GARDEN + "two\\nlines.md"] * 3]


def test_a_message_that_cannot_be_explained_is_shown_as_it_came(wiki, monkeypatch, capsys):
    real = check.explain

    def broken(message: str, **more: object) -> object:
        if "seeds.md" in message:
            raise IndexError("a synthetic mistake in the words")
        return real(message, **more)

    monkeypatch.setattr(check, "explain", broken)
    first, last = _broken_links(wiki)
    wiki.add(GARDEN + "beds.md", f"\nSee [the plan](seeds.md?key={SYNTHETIC_TOKEN}).\n")
    report = wiki.check()
    shown = {problem["what"]: problem["code"] for problem in report["errors"]}
    assert shown[f"{GARDEN}beds.md:{last}: markdown link target does not exist: `seeds.md`"] == "other"
    assert "link_broken" in shown.values() and not report["ok"]
    assert SYNTHETIC_TOKEN not in json.dumps(report) + wiki.text
    assert "a synthetic mistake in the words" in capsys.readouterr().err


@pytest.fixture
def closed(wiki):
    """Take the permission to read a file or a folder away, and give it back at the end."""
    paths: list[tuple[Path, int]] = []

    def close(name: str) -> None:
        path = wiki.path / name
        paths.append((path, path.stat().st_mode))
        path.chmod(0)
        if os.access(path, os.R_OK):
            pytest.skip("this user can read everything")

    yield close
    for path, mode in paths:
        path.chmod(mode)


@pytest.mark.parametrize("name", [GARDEN + "people", "memories"])
@pytest.mark.parametrize("option", ["", "--changed"])
def test_a_folder_that_cannot_be_opened_is_named(wiki, closed, capsys, name, option):
    closed(name)
    report = wiki.check(*filter(None, [option]))
    assert [(problem["code"], problem["path"], problem["line"]) for problem in report["errors"]] == [("closed", name, None)]
    assert (report["ok"], report["complete"]) == (False, False)
    assert HOW["en"]["permission"] in wiki.text
    assert wiki.old(audit, "--check") == 1
    assert f"ERROR: {name}: no permission to open it" in capsys.readouterr().out


def test_a_folder_that_git_cannot_list_is_named(wiki, closed, capsys):
    wiki.write(GARDEN + "box/seeds.md", page("seeds"))
    closed(GARDEN + "box")
    reasons = _stopped(wiki.check())
    assert reasons and set(reasons.values()) == {f"{GARDEN}box: Permission denied"}
    assert HOW["en"]["permission"] in wiki.text and capsys.readouterr().err == ""


@pytest.mark.parametrize("name", [GARDEN + "beds.md", "wiki.config.yaml"])
def test_a_file_that_cannot_be_opened_is_named(wiki, closed, capsys, name):
    closed(name)
    report = wiki.check()
    assert not report["ok"] and not report["complete"]
    if name == "wiki.config.yaml":
        assert [(problem["code"], problem["path"]) for problem in report["errors"]] == [("closed", name)]
    else:
        assert set(_stopped(report).values()) == {f"{name}: Permission denied"}
    assert HOW["en"]["permission"] in wiki.text and capsys.readouterr().err == ""


OTHER_ENCODING = "# The soil has açaí\n".encode("latin-1")


def _stopped(report: dict) -> dict[str, str]:
    return {row["name"]: row["reason"] for row in report["checks"] if row["state"] == "stopped"}


@pytest.mark.parametrize(("name", "stopped"), [
    ("memories/garden/beds.md", {"fields", "references", "storage", "operational_pass"}),
    ("wiki.config.yaml", {"configuration"}),
])
def test_a_file_in_another_encoding_is_named_by_every_check_that_needs_it(wiki, capsys, name, stopped):
    wiki.add("memories/system/log.md", TOLD)
    lines = wiki.read(name).count("\n")
    (wiki.path / name).write_bytes((wiki.path / name).read_bytes() + OTHER_ENCODING)
    report = wiki.check()
    assert [(row["path"], row["line"], row["code"]) for row in report["errors"]] == [(name, lines + 1, "not_utf8")]
    assert HOW["en"]["encoding"] in wiki.text and capsys.readouterr().err == ""
    assert _stopped(report).keys() == stopped
    if name.endswith(".md"):
        assert set(_stopped(report).values()) == {f"{name}: the text is not valid UTF-8"}


def test_a_lost_letter_in_an_answer_of_the_owner_is_named_where_it_is(wiki):
    """The answer is not to be repaired by its words, but its file has to be saved again."""
    answer = write_answer(Answered(dt.datetime(2026, 3, 18, 7, 12), text="Plant a\ue000a\u00ed."), "en")
    name = GARDEN + "beds.md"
    wiki.add(name, f"\n- Dig the south bed.\n  - {answer}\n")
    (wiki.path / name).write_bytes((wiki.path / name).read_bytes().replace("\ue000".encode(), b"\xe7"))
    [problem] = [row for row in wiki.check()["errors"] if row["code"] == "not_utf8"]
    lines = (wiki.path / name).read_bytes().splitlines()
    assert (problem["path"], b"Plant a\xe7a" in lines[problem["line"] - 1]) == (name, True)


def test_a_list_of_types_in_another_encoding_is_named(wiki):
    (wiki.path / "wiki.page-types.yaml").write_bytes(TYPES.encode() + OTHER_ENCODING)
    assert _stopped(wiki.check())["fields"] == "wiki.page-types.yaml: the text is not valid UTF-8"


def test_a_page_that_the_main_branch_has_in_another_encoding_is_named(wiki):
    page_ = wiki.path / "memories/garden/beds.md"
    good = page_.read_bytes()
    page_.write_bytes(good + OTHER_ENCODING)
    wiki.commit()
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    page_.write_bytes(good)
    reasons = _stopped(wiki.check())
    assert reasons.keys() == {"actions", "repetition"}
    assert all(reason.startswith("memories/garden/beds.md: ") for reason in reasons.values())


def test_an_action_that_is_already_wrong_on_the_main_branch_does_not_break_the_answer(wiki, capsys):
    wiki.swap("memories/garden/actions/prune.md", "page_id: action-prune", "page_id: action prune")
    wiki.commit()
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    found = {problem["code"]: problem["what"] for problem in wiki.check()["errors"]}
    assert WHAT["en"]["page_id_invalid"] in found["action_base"] and capsys.readouterr().err == ""


@pytest.mark.parametrize("language, missing", [
    ("en", "do not exist"), ("es", "no existen"), ("pt", "não existem")])
def test_a_perspective_without_a_page_says_how_to_create_it(wiki, capsys, language, missing):
    wiki.add("wiki.config.yaml", f"\nlanguage: {language}\n")
    wiki.swap("memories/garden/index.md", "title: Garden\n",
              "title: Garden\nperspective_bundle_required:\n  - perspective-identity-intent\n")
    wiki.swap("memories/garden/index.md", "perspective_bundle_required:",
              "perspective_bundle_optional:\n  - perspective-artifacts-evidence\nperspective_bundle_required:")
    report = wiki.check()
    assert "input_stage" not in _stopped(report) and "Traceback" not in capsys.readouterr().err
    (problem,) = [found for found in report["errors"] if found["code"] == "perspective_missing"]
    assert (problem["path"], problem["line"]) == (GARDEN + "index.md", wiki.read(
        GARDEN + "index.md").splitlines().index("  - perspective-artifacts-evidence") + 1)
    assert "`perspective-artifacts-evidence`, `perspective-identity-intent`" in problem["what"]
    assert missing in problem["what"] and " --type perspective --title " in problem["how"]


def test_a_generated_page_waits_for_the_actions_that_it_lists(wiki, capsys):
    MISTAKES["an action closed by hand"].plant(wiki)
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [operation_page]")
    report = wiki.check()
    assert "action_needs" in {problem["code"] for problem in report["errors"]}
    assert {row["name"]: row["reason"] for row in report["checks"] if row["state"] != "done"} == {
        "operation_page": NOTES["en"]["actions_first"]}
    assert capsys.readouterr().err == ""


def test_what_a_partial_clone_left_out_is_not_downloaded(wiki, monkeypatch, capsys):
    def refused(*_args: object, **_more: object) -> None:
        raise audit.GitSafetyError("git_object_missing")

    git(wiki.path, "config", "remote.origin.url", "https://example.invalid/garden.git")
    git(wiki.path, "config", "remote.origin.promisor", "true")
    monkeypatch.setattr(audit, "audit_log_changed", refused)
    states = {row["name"]: row["state"] for row in wiki.check()["checks"]}
    names = [row.name for row in check.CHECKS if row.group]
    after = names[names.index("log") + 1:]
    assert after and all(states[name] == "not_run" for name in after)
    assert (states["log"], states["storage"]) == ("stopped", "done")
    assert NOTES["en"]["not_run"].format(names=", ".join(after)) in wiki.text


def test_no_page_is_opened_when_one_leads_out_of_the_wiki(wiki, tmp_path):
    (tmp_path / "outside.md").write_text(page("outside"), encoding="utf-8")
    (wiki.path / "memories/garden/outside.md").symlink_to(tmp_path / "outside.md")
    report = wiki.check()
    assert {problem["code"] for problem in report["errors"]} == {"outside"}
    assert {row["state"] for row in report["checks"]} == {"not_run"}
    assert not report["complete"] and report["pages_read"] <= 1


COMPARED = ["actions", "sources", "repetition", "mentions", "log"]  # With the commit where the change began.


def _copy_without_history(wiki: Wiki, path: Path, monkeypatch) -> Wiki:
    """The last commit of the change and the last one of the main branch, as an automated check may clone them."""
    wiki.commit()
    git(path.parent, "clone", "-q", "--depth", "1", "-b", "wiki/change", f"file://{wiki.path}", str(path))
    git(path, "fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    for command in COMMANDS:
        monkeypatch.setattr(command, "ROOT", path)
    return Wiki(path)


@pytest.mark.parametrize("option", ["", "--changed"])
def test_a_copy_without_the_history_is_not_a_change_that_touches_nothing(wiki, tmp_path, monkeypatch, option):
    """Git compares nothing without the commit where the branches part, and the check read it as no change."""
    wiki.add("memories/system/log.md", TOLD)
    wiki.add(GARDEN + "beds.md", f"\nThe service uses {SYNTHETIC_TOKEN}\n")
    copy = _copy_without_history(wiki, tmp_path / "copy", monkeypatch)
    report = copy.check(*filter(None, [option]))
    assert [(problem["check"], problem["path"]) for problem in report["errors"]] == [("secrets", GARDEN + "beds.md")]
    assert (report["ok"], report["complete"]) == (False, False)
    assert [row["name"] for row in report["checks"] if row["state"] == "stopped"] == COMPARED
    assert NOTES["en"]["unchanged"] not in report["not_checked"]
    told = [line for line in copy.text.splitlines() if "git fetch --unshallow" in line]
    assert len(told) == 1 and all(f"`{name}`" in told[0] for name in (*COMPARED, "origin/main"))
    git(copy.path, "fetch", "-q", "--unshallow")
    assert copy.check(*filter(None, [option]))["complete"]


def test_the_audit_stops_in_a_copy_that_has_the_main_branch_without_the_common_commit(wiki, tmp_path, monkeypatch, capsys):
    """Without any main branch, as in the usual copy of a pull request, only the new check says what is missing."""
    wiki.add(GARDEN + "beds.md", "\nOne more line.\n")
    copy = _copy_without_history(wiki, tmp_path / "copy", monkeypatch)
    for name in ("log_changed", "repeated_text"):
        assert copy.old(audit, "--check", "--only", name) == 1
        assert f"check {name} stopped: " in (told := capsys.readouterr().out) and "the whole history" in told
    git(copy.path, "update-ref", "-d", "refs/remotes/origin/main")
    for name in ("log_changed", "repeated_text"):
        assert copy.old(audit, "--check", "--only", name) == 0
    assert _stopped(copy.check()).keys() == set(COMPARED)


def test_an_open_action_that_disappeared_is_not_hidden_by_a_copy_without_the_history(wiki, tmp_path, monkeypatch):
    MISTAKES["an open action that disappeared"].plant(wiki)
    wiki.add("memories/system/log.md", TOLD)
    copy = _copy_without_history(wiki, tmp_path / "copy", monkeypatch)
    copy.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [actions]")
    assert copy.old(wiki_action_queue, "--check") == 1
    report = copy.check()
    assert (report["errors"], report["ok"], report["complete"]) == ([], False, False)
    git(copy.path, "fetch", "-q", "--unshallow")
    assert "action_deleted" in {problem["code"] for problem in copy.check()["errors"]}


@pytest.mark.parametrize("main", ["absent", "one commit behind"])
@pytest.mark.parametrize("command", ["the new check", "the audit"])
def test_the_log_is_compared_with_the_main_branch_that_was_downloaded(wiki, main, command):
    """The branch of this copy may be old or not exist, and then no change had to be told."""
    wiki.add("memories/system/log.md", TOLD)
    wiki.commit("A change of somebody else, with its line in the log")
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    if main == "absent":
        git(wiki.path, "branch", "-qD", "main")
    wiki.add(GARDEN + "beds.md", "\nOne more line.\n")
    wiki.commit()
    if command == "the audit":
        assert wiki.old(audit, "--check", "--only", "log_changed") == 1
        return
    report = wiki.check()
    assert [problem["code"] for problem in report["errors"]] == ["log"] and report["complete"]
    wiki.add("memories/system/log.md", TOLD)
    assert wiki.check()["ok"]


def test_a_page_that_leaves_the_memory_is_a_change_to_tell(wiki):
    """Git only gave the new name of a page that moved, and the memory seemed untouched."""
    wiki.setting("reachability_check", "false")
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [log]")
    wiki.write("docs/readme.md", "Notes.\n")
    wiki.commit()
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(wiki.path, "mv", GARDEN + "water.md", "docs/water.md")
    wiki.commit()
    assert [problem["code"] for problem in wiki.check()["errors"]] == ["log"]
    assert wiki.old(audit, "--check", "--only", "log_changed") == 1
    git(wiki.path, "mv", "memories/system/log.md", "docs/log.md")  # It tells nothing by leaving too.
    assert wiki.old(audit, "--check", "--only", "log_changed") == 1


@pytest.mark.parametrize("why", ["a damaged copy", "two branches that never met"])
def test_a_comparison_that_git_could_not_make_is_not_a_change_that_touches_nothing(wiki, capsys, why):
    """The log had nothing to tell, and with --changed no page was judged."""
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [log, repetition, fields]")
    wiki.write(GARDEN + "new.md", "# Without a header\n")
    wiki.commit()
    if why == "a damaged copy":
        lost = git(wiki.path, "rev-parse", "origin/main:memories/garden")
        (wiki.path / ".git/objects" / lost[:2] / lost[2:]).unlink()
    else:
        git(wiki.path, "update-ref", "HEAD", git(wiki.path, "commit-tree", "HEAD^{tree}", "-m", "Without a parent"))
    for name in ("log_changed", "repeated_text"):
        assert wiki.old(audit, "--check", "--only", name) == 1
        assert f"check {name} stopped: git diff could not read the audit base" in capsys.readouterr().out
    for options in ((), ("--changed",)):
        assert {"log", "repetition"} <= _stopped(wiki.check(*options)).keys()
        assert not wiki.check(*options)["complete"]


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_what_a_page_says_does_not_command_the_terminal(wiki, language):
    """The destination of a link is written by whoever wrote the page, and one could erase the line that names it."""
    wiki.swap("wiki.config.yaml", "check:\n", f"language: {language}\ncheck:\n")
    wiki.add(GARDEN + "beds.md", "\nSee [the plan](plan\x1b[2K\x1b[1A\u202e.md).\n")
    [found] = [problem for problem in wiki.check()["errors"] if problem["code"] == "link_broken"]
    assert "\x1b" in found["what"]  # Another tool receives what the page has.
    [line] = [line for line in wiki.text.splitlines() if "plan" in line]
    assert line.isprintable() and r"plan\x1b[2K\x1b[1A\u202e.md" in line


def _copy_without_the_main_branch(wiki: Wiki, path: Path, kind: str) -> str:
    """Answers what the copy has to run to compare the change."""
    fetch = "git fetch {}origin {}:refs/remotes/origin/main"
    source = f"file://{wiki.path}"
    if kind == "the last commit":
        git(path.parent, "clone", "-q", "--depth", "1", "-b", "wiki/change", source, str(path))
        return fetch.format("--unshallow ", "main")
    if kind == "one branch":
        git(path.parent, "clone", "-q", "--single-branch", "-b", "wiki/change", source, str(path))
        return fetch.format("", "main")
    if kind.startswith("a folder that was on the change"):  # Git calls main what the folder had open.
        git(path.parent, "clone", "-q", "--single-branch", source, str(path))
        assert git(path, "symbolic-ref", "refs/remotes/origin/HEAD").endswith("/wiki/change")
        if kind.endswith("without a branch"):
            git(path, "switch", "-q", "--detach")
        return fetch.format("", "main")
    git(wiki.path, "branch", "-qm", "main", "master")
    git(wiki.path, "update-ref", "-d", "refs/remotes/origin/main")
    if kind == "another name here":
        shutil.copytree(wiki.path, path)
        return "git branch -m master main"
    git(wiki.path, "symbolic-ref", "HEAD", "refs/heads/master")  # What a server calls the main branch.
    git(path.parent, "clone", "-q", source, str(path))
    git(path, "switch", "-q", "wiki/change")
    return fetch.format("", "master")


@pytest.mark.parametrize("option", ["", "--changed"])
@pytest.mark.parametrize("kind", ["the last commit", "one branch", "a folder that was on the change",
                                  "a folder that was on the change, without a branch", "another name",
                                  "another name here"])
def test_a_copy_without_the_main_branch_is_not_a_change_that_touches_nothing(wiki, tmp_path, monkeypatch, kind, option):
    """It was the usual copy of an automated check, and an open action could disappear in it without a word."""
    MISTAKES["an open action that disappeared"].plant(wiki)
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [wiki, kit, impact]")
    wiki.commit()
    way_out = _copy_without_the_main_branch(wiki, tmp_path / "copy", kind)
    for command in COMMANDS:
        monkeypatch.setattr(command, "ROOT", tmp_path / "copy")
    copy = Wiki(tmp_path / "copy")
    report = copy.check(*filter(None, [option]))
    assert (report["ok"], report["complete"]) == (False, False)
    assert [row["name"] for row in report["checks"] if row["state"] == "stopped"] == list(COMPARED)
    assert NOTES["en"]["incomplete"] in copy.text and NOTES["en"]["clean"] not in copy.text
    told = [line for line in copy.text.splitlines() if NOTES["en"]["no_main_branch"] in line]
    assert len(told) == 1 and way_out.replace("master main", "NAME main") in told[0], copy.text
    git(copy.path, *way_out.split()[1:])
    report = copy.check(*filter(None, [option]))
    assert report["complete"] or kind == "another name here", copy.text  # ``impact`` asks for origin/main by name.
    assert {"action_deleted", "log"} <= {problem["code"] for problem in report["errors"]}


@pytest.mark.parametrize("branch", ["main", "master"])
@pytest.mark.parametrize("state", ["no commit", "ready for the first commit", "one commit"])
def test_a_wiki_that_was_just_created_can_be_checked(wiki, tmp_path, monkeypatch, branch, state):
    """It has no remote and nothing before it, so there is no change to compare, and nothing to bring."""
    new = Wiki(tmp_path / "new")
    shutil.copytree(wiki.path, new.path, ignore=shutil.ignore_patterns(".git"))
    for command in COMMANDS:
        monkeypatch.setattr(command, "ROOT", new.path)
    git(new.path, "init", "-q", "-b", branch)
    if state != "no commit":
        git(new.path, "add", "-A")
    if state == "one commit":
        new.commit()
    note = NOTES["en"]["no_base"].format(names=", ".join(COMPARED))
    for option in ((), ("--changed",)):
        report = new.check(*option)
        assert (report["errors"], report["ok"], report["complete"]) == ([], True, True), new.text
        assert (note in report["not_checked"]) == ((branch, state) != ("main", "one commit"))
    # What does not depend on an older version is still checked.
    new.add(GARDEN + "beds.md", f"\nThe service uses {SYNTHETIC_TOKEN}\n\nSee [the plan](plan.md).\n")
    assert {"secret", "link_broken"} <= {problem["code"] for problem in new.check()["errors"]}


def test_the_only_branch_of_a_copy_is_not_a_new_wiki(wiki, tmp_path, monkeypatch):
    """Nothing says what this commit changed: the copy came without its history, or without its branch."""
    wiki.commit()
    for name, options in (("shallow", ["--depth", "1"]), ("detached", [])):
        path = tmp_path / name
        git(tmp_path, "clone", "-q", *options, "-b", "wiki/change", f"file://{wiki.path}", str(path))
        if name == "detached":
            git(path, "switch", "-q", "--detach")
            git(path, "branch", "-qD", "wiki/change")
        git(path, "remote", "remove", "origin")
        for command in COMMANDS:
            monkeypatch.setattr(command, "ROOT", path)
        assert _stopped(Wiki(path).check()).keys() == set(COMPARED)


def test_two_branches_that_never_met_are_not_compared(wiki):
    """The way out is another one: the whole history is already here."""
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [log, impact]")
    wiki.commit()
    git(wiki.path, "update-ref", "HEAD", git(wiki.path, "commit-tree", "HEAD^{tree}", "-m", "Without a parent"))
    report = wiki.check()
    assert report["errors"] == []  # What the use of a page says without a base is about Git, not about a page.
    assert {row["name"]: row["state"] for row in report["checks"] if row["state"] != "done"} == {
        "log": "stopped"}
    assert "start the change from the main branch" in wiki.text


def test_each_page_is_opened_once_and_nothing_is_kept_for_the_next_run(wiki, monkeypatch):
    opened: list[str] = []
    real = io.open

    def counted(file: object, *args: object, **more: object) -> object:
        opened.append(str(file))
        return real(file, *args, **more)

    monkeypatch.setattr(io, "open", counted)
    assert wiki.check()["ok"]
    pages = [name for name in opened if name.startswith(f"{wiki.path}/memories/")]
    assert len(pages) == len(set(pages)) == len(list((wiki.path / "memories").rglob("*.md")))
    wiki.add("memories/system/log.md", TOLD)
    wiki.swap("memories/garden/beds.md", "title: Beds\n", "")
    assert [problem["code"] for problem in wiki.check()["errors"]] == ["field_missing"]


@pytest.mark.parametrize("command", ["the new check", "the audit"])
def test_the_audit_knows_no_file_of_a_wiki_after_the_run(wiki, command):
    """Whoever asked the audit next, in the same process, got the files of this wiki."""
    remembered = [value for value in vars(audit).values() if hasattr(value, "cache_info")]
    assert len(remembered) > 5
    assert wiki.check()["ok"] if command == "the new check" else wiki.old(audit, "--check") == 0
    assert [function.__name__ for function in remembered if function.cache_info().currsize] == []


def test_no_instruction_asks_for_the_older_commands_one_by_one():
    """Whoever follows them ran each page through a dozen commands. The guide is the place that has them all."""
    pages = [ROOT / name for name in ("README.md", "CONTRIBUTING.md", "AGENTS.md", ".github/pull_request_template.md")]
    for folder in (".skills", "docs/references/guides", "docs/references/templates", "memories/system"):
        pages.extend(sorted((ROOT / folder).rglob("*.md")))
    pages.remove(ROOT / "docs/references/guides/wiki-check.md")
    older = re.compile(rf"(?:python3? |`)(?:scripts/)?({'|'.join(map(re.escape, OLD_COMMANDS))})\b[^\n`]*--check\b")
    asked = {str(path.relative_to(ROOT)): len(set(older.findall(block))) for path in pages
             for block in re.findall(r"```sh\n(.*?)```|((?:^- \[ \] .*\n)+)", path.read_text(encoding="utf-8"), re.S | re.M)
             for block in block if len(set(older.findall(block))) > 2}
    assert asked == {}


PAGE_FIELDS = ("decisions", "actions", "roles", "responsibilities", "evidence_refs", "related_holons", "owner",
               "claims", "config_ref")


@pytest.mark.parametrize("field", PAGE_FIELDS)
def test_a_field_with_the_path_of_a_page_that_does_not_exist(wiki, field):
    """These fields passed in silence in any page outside the folders of the ontology."""
    wiki.swap(GARDEN + "beds.md", "context: garden", f"context: garden\n{field}: memories/garden/pond.md")
    wiki.commit()
    [found] = [item for item in wiki.check()["errors"] if item["check"] == "references"]
    assert (found["path"], found["code"]) == (GARDEN + "beds.md", "reference_missing")
    assert field in wiki.read(found["path"]).splitlines()[found["line"] - 1]
    assert found["detail"] == f"{GARDEN}beds.md: {field} references missing page `memories/garden/pond.md`"


@pytest.mark.parametrize("value", [
    "Ana and Bruno decide together", "decision-not-written-yet", "https://example.invalid/memories/pond.md",
    "memories/garden/water.md", "memories/garden/water.md#first", "../garden/water.md", "memories/garden/",
    "other-wiki/memories/pond.md", "docs/pond.md", "memories/<name>.md", "memories/garden/*.md", "GH-12",
    "memories/garden/pond.md in the older wiki", "/srv/memories/pond.md", "memories/garden/bed-?.md",
    "memories/garden/bed-[0-9].md", "memories/garden/pond.md,memories/garden/lake.md",
    "memories/garden/pond.md;memories/garden/lake.md",
])
def test_the_same_fields_also_take_a_person_a_code_an_address_or_a_sentence(wiki, value):
    fields = "\n".join(f'{name}: "{value}"' for name in PAGE_FIELDS)
    wiki.swap(GARDEN + "beds.md", "context: garden", f"context: garden\n{fields}")
    wiki.commit()
    assert [item for item in wiki.check()["errors"] if item["check"] == "references"] == []


def test_a_page_of_the_ontology_names_a_missing_page_once(wiki):
    """There the audit already reads those fields, as identities of pages."""
    missing = "memories/claims/pond.md"
    wiki.write("memories/claims/reed.md", page("claim-reed", "claim", **{**RELATIONS, "claims": [missing],
                                                                        "evidence_refs": [missing]}))
    wiki.commit()
    found = [item["what"] for item in wiki.check()["errors"] if missing in item["detail"]]
    assert len(found) == 2, wiki.text


# In a large wiki --------------------------------------------------------------

BUSY = 120  # Seconds that no test gets to, unless something is wrong or the computer has too much to do.


@pytest.fixture
def large(monkeypatch) -> list[check_apart.Apart | None]:
    """Any wiki is a large one, for a computer with enough processors. The copies of the process that were made."""
    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("this system does not copy a process")
    others = [thread for thread in threading.enumerate() if thread is not threading.main_thread()]
    if others:
        pytest.fail(f"an earlier test of this process left threads, and a process with them is not copied: {others}")
    monkeypatch.setattr(check, "LARGE_WIKI", 1)
    monkeypatch.setattr(check_apart, "processors", lambda: 3)
    made: list[check_apart.Apart | None] = []
    start = check_apart.start
    monkeypatch.setattr(check_apart, "start", lambda work: made.append(start(work)) or made[-1])
    return made


def _answer(wiki: Wiki, *args: str) -> tuple[dict, str]:
    """Everything that the check says, except how long it took."""
    report = wiki.check(*args)
    for timed in (report, *report["checks"]):
        timed.pop("seconds")
    return report, re.sub(r"\d+\.\d(?= s\b)", "?", wiki.text)


def _one_after_the_other(wiki: Wiki, *args: str) -> tuple[dict, str]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(check, "LARGE_WIKI", 10**9)
        return _answer(wiki, *args)


def _ask_for_every_check(wiki: Wiki) -> None:
    """In the main branch, so that the rules are not part of the change."""
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [wiki, kit, impact]")
    wiki.commit()
    git(wiki.path, "update-ref", "refs/remotes/origin/main", "HEAD")


def _plant_several(wiki: Wiki) -> set[str]:
    _ask_for_every_check(wiki)
    names = ("a key in a page", "personal data in a public page", "a link that leads nowhere", "a page that nobody links",
             "a source that does not exist", "a source state changed by hand", "a page with nothing in it",
             "the input stage edited by hand", "a command that nobody documented")
    for name in names:
        MISTAKES[name].plant(wiki)
    git(wiki.path, "add", "-A")
    return {MISTAKES[name].check for name in names}


@pytest.mark.parametrize("option", [(), ("--changed",), ("--public-export",)])
def test_the_copies_of_a_large_wiki_answer_what_one_process_does(wiki, large, option):
    planted = _plant_several(wiki)
    alone = _one_after_the_other(wiki, *option)
    assert large == []
    assert _answer(wiki, *option) == alone
    assert len(large) == 1 and None not in large
    assert {problem["check"] for problem in alone[0]["errors"]} >= planted
    assert multiprocessing.active_children() == []


def test_no_page_is_read_again_by_a_copy(wiki, large, monkeypatch, tmp_path):
    seen, real = tmp_path / "opened", io.open

    def counted(file: object, *args: object, **more: object) -> object:
        with real(seen, "a", encoding="utf-8") as told:
            told.write(f"{file}\n")
        return real(file, *args, **more)

    monkeypatch.setattr(io, "open", counted)
    assert wiki.check()["ok"] and len(large) == 1
    pages = [name for name in seen.read_text(encoding="utf-8").splitlines() if name.startswith(f"{wiki.path}/memories/")]
    assert len(pages) == len(set(pages)) == len(list((wiki.path / "memories").rglob("*.md")))


def test_a_copy_that_ends_before_the_end_leaves_its_checks_to_be_done_here(wiki, large, monkeypatch):
    planted, this_process, links = _plant_several(wiki), os.getpid(), audit.audit_clickable_local_links

    def killed(*args: object) -> None:
        if os.getpid() != this_process:
            os.kill(os.getpid(), signal.SIGKILL)
        links(*args)

    alone = _one_after_the_other(wiki)
    monkeypatch.setattr(audit, "audit_clickable_local_links", killed)
    assert _answer(wiki) == alone
    assert len(large) == 1 and "links" in planted


def _no_process(*_args: object, **_more: object) -> None:
    raise BlockingIOError("synthetic limit of processes")


@pytest.mark.parametrize("obstacle", ["no way to copy", "no more processes", "one processor", "other threads",
                                      "a partial clone"])
def test_a_large_wiki_is_checked_where_a_process_cannot_be_copied(wiki, large, monkeypatch, obstacle):
    _plant_several(wiki)
    if obstacle == "a partial clone":  # A check that needs what the clone left out stops the ones after it.
        git(wiki.path, "config", "remote.origin.url", "https://example.invalid/garden.git")
        git(wiki.path, "config", "remote.origin.promisor", "true")
    alone = _one_after_the_other(wiki)
    if obstacle == "no way to copy":
        monkeypatch.setattr(multiprocessing, "get_all_start_methods", lambda: ["spawn"])
    elif obstacle == "no more processes":
        monkeypatch.setattr(os, "fork", _no_process)
    elif obstacle == "one processor":
        monkeypatch.setattr(check_apart, "processors", lambda: 1)
    elif obstacle == "other threads":
        monkeypatch.setattr(check_apart.threading, "active_count", lambda: 2)
    assert _answer(wiki) == alone
    assert [work for work in large if work is not None] == []


def test_what_a_copy_says_to_the_error_output_arrives(wiki, large, monkeypatch, capsys):
    def broken(*_args: object, **_more: object) -> None:
        raise RuntimeError("the synthetic scanner broke")

    monkeypatch.setattr(audit, "audit_clickable_local_links", broken)
    report = wiki.check()
    assert [row["name"] for row in report["checks"] if row["state"] != "done"] == ["links"]
    assert "synthetic scanner broke" in capsys.readouterr().err and len(large) == 1


def test_the_copies_end_when_the_check_is_interrupted(wiki, large, monkeypatch, tmp_path):
    def slow(*_args: object, **_more: object) -> None:
        try:
            (tmp_path / "begun").touch()
            time.sleep(BUSY)
        except KeyboardInterrupt:
            (tmp_path / "removed").touch()
            raise

    def interrupted(*_args: object, **_more: object) -> None:
        assert len(large) == 1 and None not in large  # Without a copy, nobody would begin.
        limit = time.monotonic() + BUSY
        while not (tmp_path / "begun").exists() and time.monotonic() < limit:
            time.sleep(0.01)
        raise KeyboardInterrupt

    monkeypatch.setattr(check_apart, "PATIENCE", BUSY)
    monkeypatch.setattr(audit, "audit_clickable_local_links", slow)
    monkeypatch.setattr(audit, "audit_frontmatter", interrupted)
    # A command that a script leaves in the background ignores Ctrl-C, and so would the copies of these tests.
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            wiki.check()
    finally:
        signal.signal(signal.SIGINT, before)
    assert multiprocessing.active_children() == [] and (tmp_path / "removed").is_file()


def test_a_copy_that_does_not_end_when_asked_is_killed(large, monkeypatch):
    monkeypatch.setattr(check_apart, "PATIENCE", 0.1)
    asked = (signal.SIGINT, signal.SIGTERM)
    before = [signal.signal(number, signal.SIG_IGN) for number in asked]
    try:  # A copy is born with what this process ignores. One that is suspended does not hear either.
        copy = check_apart.start(lambda: time.sleep(BUSY))
    finally:
        for number, handler in zip(asked, before):
            signal.signal(number, handler)
    copy.stop()
    assert multiprocessing.active_children() == []


ABANDONED = """
import multiprocessing.connection, os, time
from wiki_core import check_apart

this, letters = os.getpid(), "x" * 1_000_000  # More than a pipe holds without a reader.

def first_work():
    while os.getppid() == this:
        time.sleep(0.01)
    return letters

def second_work():
    multiprocessing.connection.wait([first._process.sentinel])
    return letters

first = check_apart.start(first_work)
second = check_apart.start(second_work)
print(first._process.pid, second._process.pid, flush=True)
time.sleep(600)
"""


def test_no_copy_is_left_when_only_the_first_process_ends(large):
    """Killed alone, as by ``subprocess.run`` with a limit of time."""
    with subprocess.Popen([sys.executable, "-c", ABANDONED], cwd=ROOT, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as first:
        copies = [int(pid) for pid in first.stdout.readline().split()]
        first.kill()
        try:  # Each copy has the two outputs open, and they only end with the last one.
            assert first.communicate(timeout=BUSY) == ("", "")
        except subprocess.TimeoutExpired:
            for pid in copies:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
            pytest.fail("a copy was left waiting for someone to read its answer")
    assert len(copies) == 2


ALONE = """
import sys
from pathlib import Path
import scripts.wiki_audit as audit
from wiki_core import check, check_apart

audit.ROOT, check.LARGE_WIKI, check_apart.processors = Path(sys.argv[1]), 1, lambda: 3
made, start = [], check_apart.start
check_apart.start = lambda work: made.append(start(work)) or made[-1]
assert check.run_check(audit).complete
assert len(made) == len(check.APART) and None not in made
"""


def test_the_process_that_is_copied_has_no_other_thread(wiki, large):
    """From 3.12 on, Python counts the threads of the system at each copy, with the ones of a library, and warns."""
    _ask_for_every_check(wiki)
    result = subprocess.run([sys.executable, "-W", "always", "-c", ALONE, str(wiki.path)], cwd=ROOT, text=True,
                            capture_output=True, timeout=BUSY)
    assert result.returncode == 0, result.stderr
    assert "multi-threaded" not in result.stderr


def test_a_small_wiki_needs_no_copy(wiki, large, monkeypatch):
    monkeypatch.setattr(check, "LARGE_WIKI", len(list((wiki.path / "memories").rglob("*.md"))) + 1)
    assert wiki.check()["ok"] and large == []


def test_the_groups_that_run_beside_the_others_have_known_checks():
    names = [name for group in check.APART for name in group]
    assert len(names) == len(set(names)) and set(names) < CHECKS.keys()
    guide = (ROOT / "docs/references/guides/wiki-check.md").read_text(encoding="utf-8")
    assert f"In a wiki with {check.LARGE_WIKI} pages or more" in guide


def test_check_rejects_a_source_id_that_could_change_the_refresh_command(wiki):
    path = "memories/sources/almanac.md"
    wiki.swap(path, "page_id: source-almanac", "page_id: 'source-almanac;exit'")
    wiki.commit()
    assert any(row["path"] == path and row["code"] == "page_id_invalid" for row in wiki.check()["errors"])
