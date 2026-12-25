"""An ingestion event and a closed log say what was true on their day, and no date of review applies to them.

Nobody may edit them, so a wiki had no way to take them out of its list of old pages.
"""
from __future__ import annotations

import pytest

from test_audit_names_the_problem import git, wiki  # noqa: F401
from wiki_core.append_only import is_past_record
from wiki_core.config import WikiConfig
from wiki_core.paths import WikiPaths

EVENTS = "memories/system/ingestion/events"
OLD = " stale page"


def page(page_type: str, *fields: str, updated_at: str = "2026-01-10", window: str = "stale_after_days: 30",
         body: str = "Synthetic body.") -> str:
    header = [f"page_type: {page_type}", "context: system", "visibility: private_self", f"updated_at: {updated_at}",
              *([window] if window else []), "sources_policy: internal", "gate: github_pr",
              "sensitive_data_policy: private", *fields]
    return "---\n" + "\n".join(header) + f"\n---\n\n# Synthetic\n\n{body}\n"


RECORDS = {
    f"{EVENTS}/sowing.md": page("ingestion_event", "page_id: event-sowing"),
    f"{EVENTS}/older.md": page("source_catalog", "page_id: event-older", "source_id: almanac"),
    "memories/garden/frost.md": page("ingestion_event", "page_id: event-frost"),
    "memories/timelines/rain.md": page("ingestion_event", "page_id: event-rain"),  # The other part of the audit reads it.
    "memories/system/log-2025.md": page("system_log", "page_id: log-2025"),
}
REVIEWED = {
    f"{EVENTS}/README.md": page("source_catalog", "page_id: events"),  # The list of the events is navigation.
    "memories/garden/beds.md": page("concept", "page_id: beds"),
    "memories/sources/almanac.md": page("source", "page_id: source-almanac"),
    "memories/system/log.md": page("system_log", "page_id: log"),  # The log of today has a header to keep up to date.
}


def _old(lines: list[str]) -> set[str]:
    return {line.removeprefix("WARN: ").partition(":")[0] for line in lines if line.endswith(OLD)}


def test_the_list_of_old_pages_leaves_the_records_out(wiki):  # noqa: F811
    wiki.write({**RECORDS, **REVIEWED})
    assert _old(wiki.audit("frontmatter,stale_coverage")[1]) == REVIEWED.keys()


@pytest.mark.parametrize(("budget", "refused"), [(len(REVIEWED), []), (len(REVIEWED) - 1, [len(REVIEWED)])])
def test_a_record_does_not_use_the_budget(wiki, budget, refused):  # noqa: F811
    wiki.write({**RECORDS, **REVIEWED}, f"audit:\n  freshness_budget: {budget}\n")
    said = [error for error in wiki.errors("frontmatter,stale_coverage,freshness_budget") if "budget" in error]
    assert [error.partition(" stale")[0] for error in said] == [f"freshness budget exceeded: {count}" for count in refused]


def test_a_record_does_not_have_to_say_when_it_gets_old(wiki):  # noqa: F811
    asked = [f"{EVENTS}/README.md", "memories/garden/beds.md"]
    wiki.write({name: text.replace("stale_after_days: 30\n", "") for name, text in {**RECORDS, **REVIEWED}.items()
                if name in asked or name in RECORDS and "/timelines/" not in name})
    [said] = [line for line in wiki.audit("stale_coverage")[1] if "no declared freshness" in line]
    assert said.startswith(f"WARN: {len(asked)} memory page(s)")


def test_with_the_scope_of_the_change_a_record_is_no_debt_and_still_blocks_who_uses_it(wiki):  # noqa: F811
    today = {"updated_at": "2026-12-01", "window": "stale_after_days: 99999"}
    pages = {f"{EVENTS}/sowing.md": RECORDS[f"{EVENTS}/sowing.md"], "memories/garden/beds.md": REVIEWED["memories/garden/beds.md"],
             "memories/garden/water.md": page("concept", "page_id: water", **today),
             "memories/garden/paths.md": page("concept", "page_id: paths", "source_refs: [event-sowing]", **today)}
    wiki.write(pages, "audit:\n  freshness_scope: impact\n  freshness_base: main\n")
    git(wiki.path, "switch", "-qc", "wiki/change")
    (wiki.path / "memories/garden/water.md").write_text(pages["memories/garden/water.md"] + "\nMore water.\n")
    code, lines = wiki.audit("frontmatter,stale_coverage,freshness_budget")
    assert [line for line in lines if "outside freshness impact" in line or line.endswith(OLD)] == [
        "WARN: memories/garden/beds.md: stale outside freshness impact (reported, nonblocking)"]
    (wiki.path / "memories/garden/paths.md").write_text(pages["memories/garden/paths.md"] + "\nA new path.\n")
    [blocked] = [error for error in wiki.errors("freshness_budget") if "in freshness impact" in error]
    assert blocked.startswith(f"{EVENTS}/sowing.md: stale in freshness impact (required_dependency")


@pytest.mark.parametrize(("field", "value"), [("updated_at", "some day"), ("stale_after_days", "a while")])
def test_with_the_scope_of_the_change_a_record_whose_age_nobody_can_read_is_still_told(wiki, field, value):  # noqa: F811
    event = f"{EVENTS}/sowing.md"
    text = "".join(f"{field}: {value}\n" if line.startswith(f"{field}:") else line
                   for line in RECORDS[event].splitlines(keepends=True))
    wiki.write({event: text, "memories/garden/water.md": page("concept", "page_id: water", window="stale_after_days: 99999")},
               "audit:\n  freshness_scope: impact\n  freshness_base: main\n")
    git(wiki.path, "switch", "-qc", "wiki/change")
    (wiki.path / "memories/garden/water.md").write_text((wiki.path / "memories/garden/water.md").read_text() + "\nMore water.\n")
    _code, lines = wiki.audit("frontmatter,stale_coverage,freshness_budget")
    assert [line for line in lines if event in line] == [
        f"WARN: {event}: invalid updated_at or stale_after_days",
        f"WARN: {event}: unknown outside freshness impact (reported, nonblocking)"]


def test_a_log_is_a_record_only_in_the_memory_and_when_the_wiki_writes_in_another_one(tmp_path):
    paths, log = WikiPaths(tmp_path, WikiConfig()), {"page_type": "system_log"}
    assert is_past_record(paths.log_page.with_name("log-2025.md"), log, paths)
    assert not is_past_record(paths.log_page, log, paths)
    assert not is_past_record(tmp_path / "docs/log.md", log, paths)  # A template, for example.
