"""A file that an old entry of the log or of an ingestion event cites can go away, and nobody rewrites the entry."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import scripts.wiki_audit as audit
from scripts import wiki_operation_compile, wiki_page_graph
from tests.test_wiki_check import (  # noqa: F401 - ``clean`` and ``large`` are fixtures.
    COMMANDS, COMPARED, GARDEN, QUADRANTS, TOLD, Wiki, _answer, _copy_without_history,
    _one_after_the_other, _stopped, clean, git, large, page,
)
from wiki_core import append_only, check
from wiki_core.append_only import APPEND_ONLY_PAGE_TYPES, is_append_only, new_lines
from wiki_core.check_messages import NOTES, RULES
from wiki_core.command_names import runs_here
from wiki_core.config import WikiConfig, load_config
from wiki_core.freshness_impact import repository_report
from wiki_core.markdown_link_roles import declare_link_role
from wiki_core.paths import WikiPaths

LOG = "memories/system/log.md"
EVENTS = "memories/system/ingestion/events/"
FROST = EVENTS + "frost.md"
SCRIPT = "scripts/old_helper.py"
FENCE = GARDEN + "fence.md"
OLD_LINE = "- 2026-01-09: ran [the helper](../../scripts/old_helper.py) for the beds."


def _use(patch: pytest.MonkeyPatch, root: Path) -> Wiki:
    for command in COMMANDS:
        patch.setattr(command, "ROOT", root)
    return Wiki(root)


@pytest.fixture(scope="module")
def approved(clean, tmp_path_factory) -> Path:  # noqa: F811
    """The main branch has a script and a page, and nothing else uses them than old entries and the list of pages."""
    root = tmp_path_factory.mktemp("cited") / "wiki"
    shutil.copytree(clean, root)
    with pytest.MonkeyPatch.context() as patch:
        wiki = _use(patch, root)
        wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [wiki, kit, impact]")
        wiki.write(SCRIPT, "print('help')\n")
        wiki.write(FENCE, page("fence", source_refs=["source-almanac"]))
        wiki.add(GARDEN + "index.md", "- [Fence](fence.md)\n- [Frost](../system/ingestion/events/frost.md)\n")
        wiki.add(LOG, f"{OLD_LINE}\n- 2026-01-08: built [the fence](../garden/fence.md).\n")
        wiki.write(FROST, page(
            "event-frost", "ingestion_event",
            f"{QUADRANTS}\n\nThe [helper](../../../../{SCRIPT}) read the source, and [the fence][fence] was new."
            "\n\n[fence]: ../../../garden/fence.md",
            source_id="source-almanac", source_refs=["source-almanac", "fence"], sem_claim="None",
            related_pages=[FENCE], consolidated_into=[FENCE]))
        _approve(wiki)
        assert wiki.check()["errors"] == [], wiki.text
    return root


@pytest.fixture
def cited(approved, tmp_path, monkeypatch) -> Wiki:
    root = tmp_path / "wiki"
    shutil.copytree(approved, root)
    return _use(monkeypatch, root)


def _approve(wiki: Wiki) -> None:
    """What this folder has now becomes the main branch.

    The generated page has the minute of its day, so only the main branch may have a new one.
    """
    assert wiki.old(wiki_operation_compile, "--write") == 0
    wiki.commit("Approved before")
    for branch in ("heads/main", "remotes/origin/main"):
        git(wiki.path, "update-ref", f"refs/{branch}", "HEAD")


def _take_the_fence_out(wiki: Wiki) -> None:
    """What a person does to delete a page: the live page that links to it, and one new line in the log."""
    (wiki.path / FENCE).unlink()
    wiki.swap(GARDEN + "index.md", "- [Fence](fence.md)\n", "")
    wiki.add(LOG, TOLD)
    wiki.commit()


def _places(report: dict) -> list[tuple[str, str | None]]:
    return [(problem["code"], problem["path"]) for problem in report["errors"]]


def _line(wiki: Wiki, name: str, text: str) -> int:
    return next(at for at, line in enumerate(wiki.read(name).splitlines(), 1) if text in line)


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_a_file_that_only_old_entries_cite_can_be_deleted(cited, language):
    if language != "en":
        cited.swap("wiki.config.yaml", "repo_id:", f"language: {language}\nrepo_id:")
        cited.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links, references, events, impact]")
        _approve(cited)
    (cited.path / SCRIPT).unlink()
    for state in ("only in the files", "committed"):
        report = cited.check()
        assert (report["errors"], report["ok"], report["complete"]) == ([], True, True), cited.text
        assert report["old_entries"] == [
            {"path": FROST, "line": _line(cited, FROST, "old_helper"), "field": "", "cites": SCRIPT},
            {"path": LOG, "line": _line(cited, LOG, OLD_LINE), "field": "", "cites": SCRIPT}]
        assert runs_here(NOTES[language]["old_entries"]).format(count=2) in cited.text.splitlines()
        cited.commit(state)
    assert git(cited.path, "diff", "--name-only", "origin/main") == SCRIPT


def test_nothing_is_said_when_every_citation_matches(cited):
    assert cited.check()["old_entries"] == []
    assert "old entries" not in cited.text


def test_the_audit_counts_the_old_entries_and_lists_them_when_asked(cited, capsys, monkeypatch):
    (cited.path / SCRIPT).unlink()
    assert cited.old(audit, "--check") == 0
    told = [line for line in capsys.readouterr().out.splitlines() if "append-only" in line]
    assert len(told) == 1 and told[0].startswith("WARN: 2 citation(s) in old entries of append-only pages")
    assert "--list-stale-gaps" in told[0]
    monkeypatch.setattr(audit, "LIST_STALE_GAPS", False)  # The option sets it for the whole process.
    assert cited.old(audit, "--check", "--list-stale-gaps") == 0
    told = [line for line in capsys.readouterr().out.splitlines() if "no longer matches the files" in line]
    assert [line.split("`")[1] for line in told] == [SCRIPT, SCRIPT]
    assert f"WARN: {LOG}:{_line(cited, LOG, OLD_LINE)}: " in told[1]


def _above(wiki: Wiki, text: str) -> None:
    """A log usually has its newest entry first, and then every old line changes its number."""
    wiki.swap(LOG, "- 2026-01-10: the garden wiki started.", f"{text}\n- 2026-01-10: the garden wiki started.")


WRITTEN_NOW = {
    "an entry above the old ones": lambda wiki: _above(wiki, "- 2026-01-11: see [it](../../scripts/old_helper.py)."),
    "an entry below the old ones": lambda wiki: wiki.add(LOG, "- 2026-01-11: see [it](../../scripts/old_helper.py).\n"),
    "an old line again, above": lambda wiki: _above(wiki, OLD_LINE),
    "an old line again, below": lambda wiki: wiki.add(LOG, OLD_LINE + "\n"),
    "one word of an old line": lambda wiki: wiki.swap(LOG, OLD_LINE, OLD_LINE.replace("beds", "paths")),
    "only the address of an old line": lambda wiki: wiki.swap(LOG, "scripts/old_helper.py", "scripts/older_helper.py"),
}


@pytest.mark.parametrize("change", WRITTEN_NOW)
def test_what_the_change_writes_in_the_log_is_judged(cited, change):
    (cited.path / SCRIPT).unlink()
    before = cited.read(LOG).splitlines()
    WRITTEN_NOW[change](cited)
    report = cited.check()
    broken = [problem for problem in report["errors"] if problem["code"] == "link_broken"]
    assert [problem["path"] for problem in broken] == [LOG], cited.text
    now = cited.read(LOG).splitlines()
    assert "older_helper" in now[broken[0]["line"] - 1] if "address" in change else (
        now[broken[0]["line"] - 1] not in before or now.count(OLD_LINE) == 2)
    old = {(row["path"], row["line"]) for row in report["old_entries"]}
    assert (LOG, broken[0]["line"]) not in old and (FROST, _line(cited, FROST, "old_helper")) in old
    assert cited.old(audit, "--check", "--only", "clickable_local_links") == 1


def test_a_new_event_is_judged_and_so_is_a_new_line_of_an_old_one(cited):
    (cited.path / SCRIPT).unlink()
    link = f"\nThe [helper](../../../../{SCRIPT}) again.\n"
    cited.write(EVENTS + "thaw.md", cited.read(FROST).replace("event-frost", "event-thaw"))
    cited.add(FROST, link)
    broken = {(problem["path"], problem["line"]) for problem in cited.check()["errors"]
              if problem["code"] == "link_broken"}
    assert broken == {(EVENTS + "thaw.md", _line(cited, EVENTS + "thaw.md", "old_helper")),
                      (FROST, len(cited.read(FROST).splitlines()))}


@pytest.mark.parametrize("name", [GARDEN + "beds.md", EVENTS + "README.md"])
def test_every_other_page_is_judged_as_before(cited, name):
    """The list of the events is in their folder, and it is a page that people keep up to date."""
    if not (cited.path / name).exists():
        cited.write(name, page("events", "coverage"))
    link = "../../../../" if name.startswith(EVENTS) else "../../"
    cited.add(name, f"\nSee [the helper]({link}{SCRIPT}).\n")
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    report = cited.check()
    assert ("link_broken", name) in _places(report)
    assert name not in {row["path"] for row in report["old_entries"]} and len(report["old_entries"]) == 2


def test_an_ordinary_page_does_not_become_a_record_by_changing_its_type(cited):
    cited.write(GARDEN + "beds.md", page("beds", body="See [the helper](../../scripts/old_helper.py)."))
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    cited.swap(GARDEN + "beds.md", "page_type: concept", "page_type: system_log")
    report = cited.check()
    assert ("link_broken", GARDEN + "beds.md") in _places(report)
    assert GARDEN + "beds.md" not in {row["path"] for row in report["old_entries"]}


def test_a_page_that_only_old_entries_name_can_be_deleted(cited):
    """The header of an event names pages too, by the path or by the identity."""
    _take_the_fence_out(cited)
    report = cited.check()
    assert (report["errors"], report["complete"]) == ([], True), cited.text
    assert [(row["path"], row["field"] or row["line"], row["cites"]) for row in report["old_entries"]] == [
        (FROST, "consolidated_into", FENCE), (FROST, "related_pages", FENCE), (FROST, "source_refs", "fence"),
        (FROST, _line(cited, FROST, "[the fence][fence]"), FENCE), (LOG, _line(cited, LOG, "built"), FENCE)]
    assert cited.old(audit, "--check") == 0


def test_the_command_of_the_graph_says_the_same_of_the_header_of_an_old_event(cited, capsys):
    cited.setting("information_impact", "use_scoped")
    _approve(cited)
    _take_the_fence_out(cited)
    capsys.readouterr()

    def told() -> tuple[int, dict]:
        code = cited.old(wiki_page_graph, "--check", "--impact", "--base", "origin/main")
        return code, json.loads(capsys.readouterr().out)["diagnostics"]

    code, said = told()
    assert (code, said["errors"]) == (0, [])
    assert [line for line in said["warnings"] if line.startswith("3 citation(s) in old entries")]
    # What the change itself writes there is judged.
    cited.swap(FROST, f"related_pages:\n  - {FENCE}\n", f"related_pages:\n  - {FENCE}\n  - {GARDEN}shed.md\n")
    cited.write(EVENTS + "thaw.md", cited.read(FROST).replace("event-frost", "event-thaw"))
    cited.commit()
    code, said = told()
    assert code == 1
    assert [line for line in said["errors"] if line.startswith(FROST)] == [
        line for line in said["errors"] if line.startswith(FROST) and "shed.md" in line] != []
    assert [line for line in said["errors"] if line.startswith(EVENTS + "thaw.md") and FENCE in line]


def test_the_audit_tells_the_old_entries_apart_also_when_a_check_stops(cited, capsys, monkeypatch):
    (cited.path / SCRIPT).unlink()
    cited.add(GARDEN + "beds.md", "\nSee [the shed](shed.md).\n")
    links = dict(audit.CHECKS)["clickable_local_links"]

    def stops(ctx):
        links(ctx)
        raise OSError("the disk went away")

    monkeypatch.setattr(audit, "CHECKS", (("clickable_local_links", stops),))
    assert cited.old(audit, "--check") == 1
    told = capsys.readouterr().out
    assert [line for line in told.splitlines() if line.startswith("ERROR: ") and "stopped" not in line] == [
        line for line in told.splitlines() if line.startswith(f"ERROR: {GARDEN}beds.md:")] != []
    assert "check clickable_local_links stopped" in told and "2 citation(s) in old entries" in told


@pytest.mark.parametrize("mode", ["use_scoped", "legacy"])
def test_the_next_change_does_not_pay_for_what_went_away_before(cited, mode):
    cited.setting("information_impact", mode)
    cited.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links, references, events, log, impact]")
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    _take_the_fence_out(cited)
    _approve(cited)
    for change in ("nothing yet", "a page", "the log"):
        if change != "nothing yet":
            cited.add(LOG if change == "the log" else GARDEN + "beds.md", f"\n{TOLD}")
        report = cited.check()
        of_the_records = [place for place in _places(report) if place[1] in (LOG, FROST, FENCE, SCRIPT)]
        assert of_the_records == [("log", LOG)] * (change == "a page"), cited.text
        # The link whose address is in another line was never a problem of ``links``: only the change that
        # deletes the page has something to say about it, in ``impact``.
        assert (len(report["old_entries"]), report["complete"]) == (6, True)


@pytest.mark.parametrize(("field", "value"), [("related_pages", FENCE), ("claims", FENCE), ("source_ref", "fence"),
                                              ("source_ref", FENCE), ("moc_parent", FENCE)])
@pytest.mark.parametrize("when", ["before", "in the change"])
def test_the_header_of_an_old_event_is_judged_only_for_what_the_change_adds(cited, field, value, when):
    cited.swap(FROST, f"related_pages:\n  - {FENCE}\nconsolidated_into:\n  - {FENCE}\n", "")
    cited.swap(FROST, "  - source-almanac\n  - fence\n", "  - source-almanac\n")

    def name_it() -> None:
        line = f"{field}: {value}\n" if field in ("source_ref", "moc_parent") else f"{field}:\n  - {value}\n"
        cited.swap(FROST, "sem_claim: None\n", f"sem_claim: None\n{line}")

    if when == "before":
        name_it()
    _approve(cited)
    if when == "in the change":
        name_it()
    _take_the_fence_out(cited)
    report = cited.check()
    missing = [problem["path"] for problem in report["errors"] if problem["code"] == "reference_missing"]
    old = [row["field"] for row in report["old_entries"] if row["field"]]
    assert (missing, [name.removesuffix("s") for name in old]) == (
        ([], [field.removesuffix("s")]) if when == "before" else ([FROST], [])), cited.text


def test_a_file_that_appears_does_not_ask_for_a_link_in_an_old_entry(cited):
    """The rule asks for a link when a path is written as text, and an old entry may name what did not exist."""
    cited.add(LOG, "- 2026-01-07: the plan is to write `scripts/later.py`.\n")
    _approve(cited)
    cited.write("scripts/later.py", "print('later')\n")
    report = cited.check()
    assert "path_not_link" not in {problem["code"] for problem in report["errors"]}
    assert [(row["path"], row["cites"]) for row in report["old_entries"]] == [(LOG, "scripts/later.py")]
    cited.add(LOG, "- 2026-01-11: wrote `scripts/later.py`.\n")
    broken = [problem for problem in cited.check()["errors"] if problem["code"] == "path_not_link"]
    assert [(problem["path"], problem["line"]) for problem in broken] == [(LOG, len(cited.read(LOG).splitlines()))]


@pytest.mark.parametrize(("new", "text"), [
    (False, ""),
    (True, "- 2026-01-11: see [the helper](../../scripts/old_helper.py).\n"),
    (True, "- 2026-01-11: see [the helper][helper].\n\n[helper]: ../../scripts/old_helper.py\n"),
], ids=["nothing new", "a new link", "a new link with its address in another line"])
@pytest.mark.parametrize(("mode", "reason"), [("use_scoped", "missing_evidence"), ("legacy", "changed_page")])
def test_the_impact_of_a_deleted_file_does_not_come_from_an_old_entry(cited, new, text, mode, reason):
    cited.setting("information_impact", mode)
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    cited.add(LOG, text)
    cited.commit()
    report = repository_report(cited.path, load_config(cited.path), "origin/main")
    assert [row["reason"] for row in report["blockers"] if row["path"] == SCRIPT] == [reason] * new
    assert new or report["blockers"] == []
    assert {(row["path"], row["cites"]) for row in report["old_entries"]} == {(LOG, SCRIPT), (FROST, SCRIPT)}


@pytest.mark.parametrize(("role", "seen"), [("review_record", False), ("operational_prerequisite", True)])
def test_a_use_of_today_that_a_page_declares_is_no_record(cited, role, seen):
    """What the author said about the link stays, and only a link that says nothing is taken for a record."""
    link = declare_link_role(f"[{SCRIPT}](../../{SCRIPT})", role)
    cited.swap(LOG, OLD_LINE, f"- 2026-01-09: ran {link} for the beds.")
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    cited.commit()
    report = repository_report(cited.path, load_config(cited.path), "origin/main")
    assert bool(report["blockers"]) == seen


def test_a_copy_that_cannot_say_what_is_old_stops_instead_of_asking_to_rewrite(cited, tmp_path, monkeypatch, capsys):
    (cited.path / SCRIPT).unlink()
    copy = _copy_without_history(cited, tmp_path / "copy", monkeypatch)
    report = copy.check()
    assert (report["errors"], report["old_entries"], report["ok"], report["complete"]) == ([], [], False, False)
    assert _stopped(report).keys() == {*COMPARED, "links", "impact"}
    assert "git fetch --unshallow" in copy.text and NOTES["en"]["clean"] not in copy.text
    assert copy.old(audit, "--check", "--only", "clickable_local_links") == 1
    told = capsys.readouterr().out
    assert "check clickable_local_links stopped: " in told and "the whole history to say if 2 citation(s)" in told
    assert "ERROR: " + LOG not in told

    git(copy.path, "update-ref", "-d", "refs/remotes/origin/main")
    assert _stopped(copy.check()).keys() == {*COMPARED, "links", "impact"}
    assert copy.old(audit, "--check", "--only", "clickable_local_links") == 1
    told = capsys.readouterr().out
    assert f"ERROR: {LOG}:" in told and "2 citation(s) of append-only pages were judged as new" in told

    git(copy.path, "fetch", "-q", "--unshallow", "origin", "main:refs/remotes/origin/main")
    report = copy.check()
    assert (report["ok"], len(report["old_entries"])) == (True, 2), copy.text


def test_the_problems_of_ordinary_pages_are_told_by_a_copy_that_cannot_say_what_is_old(cited, tmp_path, monkeypatch):
    (cited.path / SCRIPT).unlink()
    cited.add(GARDEN + "beds.md", "\nSee [the helper](../../scripts/old_helper.py).\n")
    copy = _copy_without_history(cited, tmp_path / "copy", monkeypatch)
    assert _places(copy.check()) == [("link_broken", GARDEN + "beds.md")]


def test_a_wiki_that_was_just_created_has_no_old_entry(cited, tmp_path, monkeypatch):
    shutil.copytree(cited.path, tmp_path / "new", ignore=shutil.ignore_patterns(".git"))
    new = _use(monkeypatch, tmp_path / "new")
    new.swap("wiki.config.yaml", ", impact]", "]")
    git(new.path, "init", "-q", "-b", "wiki/first")
    assert new.check()["not_checked"].count(NOTES["en"]["no_base"].format(names=", ".join(COMPARED))) == 1
    (new.path / SCRIPT).unlink()
    report = new.check()
    assert {("link_broken", LOG), ("link_broken", FROST)} <= set(_places(report))
    assert (report["complete"], report["old_entries"]) == (True, [])
    names = [one.name for one in check.CHECKS if one.name in {*COMPARED, "links"}]
    assert NOTES["en"]["no_base"].format(names=", ".join(names)) in report["not_checked"]


def test_the_copies_of_a_large_wiki_say_the_same_of_the_old_entries(cited, large):  # noqa: F811
    _take_the_fence_out(cited)
    (cited.path / SCRIPT).unlink()
    cited.add(LOG, "- 2026-01-11: see [the helper](../../scripts/old_helper.py).\n")
    alone = _one_after_the_other(cited)
    assert large == [] and len(alone[0]["old_entries"]) == 7
    assert _answer(cited) == alone
    assert large and None not in large


def test_the_old_entries_are_found_in_a_wiki_below_the_top_of_its_repository(cited, tmp_path, monkeypatch):
    top = tmp_path / "team"
    shutil.copytree(cited.path, top / "wiki", ignore=shutil.ignore_patterns(".git"))
    git(top, "init", "-q", "-b", "main")
    git(top, "add", "-A")
    git(top, "commit", "-qm", "Approved before")
    git(top, "update-ref", "refs/remotes/origin/main", "HEAD")
    lower = _use(monkeypatch, top / "wiki")
    lower.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links]")
    (lower.path / SCRIPT).unlink()
    report = lower.check()
    assert (report["errors"], len(report["old_entries"])) == ([], 2), lower.text


@pytest.mark.parametrize(("before", "now", "new"), [
    ("", "", []),
    ("a b c", "a b c", []),
    ("a b c", "x a b c", [1]),
    ("a b c", "a b c x", [4]),
    ("a b c", "x a b c y", [1, 5]),
    ("a b c", "a B c", [2]),
    ("a b c", "c b a", []),  # Only the places changed.
    ("a b c", "a c", []),
    ("a b c", "b a b c", [1]),
    ("a b c", "a b c b", [4]),
    ("- - a - b", "- - - a - b", [3]),  # Nothing tells which of the equal lines at the start came last.
    ("", "a", [1]),
])
def test_the_new_lines_of_a_record(before, now, new):
    assert sorted(new_lines(before.split(), now.split())) == new


def test_one_place_says_which_pages_only_grow():
    for name in ("MENTION", "DIRECTORY", "DRIVE_ARTIFACT"):
        assert getattr(audit, f"{name}_LINK_EXEMPT_PAGE_TYPES") is APPEND_ONLY_PAGE_TYPES
    assert append_only.OF_THE_FILES <= {rule.code for rule in RULES}


def test_the_log_is_the_page_that_the_configuration_says(tmp_path):
    paths = WikiPaths(tmp_path, WikiConfig())
    assert is_append_only(paths.log_page, {}, paths)
    assert not is_append_only(paths.log_page.with_name("other.md"), {}, paths)
    assert not is_append_only(paths.ingest_events_dir / "README.md", {"page_type": "index"}, paths)


# What this copy cannot read, and what is written in another way ---------------

def _partial_copy(wiki: Wiki, path: Path, monkeypatch) -> Wiki:
    """A clone that left the older texts in the place it came from, which does not answer any more."""
    git(wiki.path, "config", "uploadpack.allowFilter", "true")
    git(path.parent, "clone", "-q", "--no-local", "--filter=blob:none", "-b", "wiki/change",
        wiki.path.as_uri(), str(path))
    git(path, "remote", "set-url", "origin", (path.parent / "gone").as_uri())
    return _use(monkeypatch, path)


WITHOUT_IT = {
    "en": "this page could not be read at the audit base: this partial clone does not have it; use a complete clone",
    "es": "no se pudo leer esta página en la rama principal: esta copia parcial no la tiene; use una copia completa",
    "pt": "não deu para ler esta página na branch principal: esta cópia parcial não a tem; use uma cópia completa",
}


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_an_approved_page_that_cannot_be_read_is_not_a_page_that_was_not_there(
        cited, tmp_path, monkeypatch, capsys, language):
    """It took the log for a new page, and asked to correct every old entry."""
    if language != "en":
        cited.swap("wiki.config.yaml", "repo_id:", f"language: {language}\nrepo_id:")
        _approve(cited)
    (cited.path / SCRIPT).unlink()
    cited.add(LOG, TOLD)
    cited.commit()
    copy = _partial_copy(cited, tmp_path / "copy", monkeypatch)
    assert "\n?" in git(copy.path, "rev-list", "--objects", "--all", "--missing=print")
    report = copy.check()
    assert (report["errors"], report["old_entries"], report["ok"], report["complete"]) == ([], [], False, False)
    assert _stopped(report) == {"links": f"{LOG}: {WITHOUT_IT[language]}"}, copy.text
    after = [one.name for one in check.CHECKS if one.name in {row["name"] for row in report["checks"]}]
    after = after[after.index("links") + 1:]
    assert {row["name"] for row in report["checks"] if row["state"] == "not_run"} == set(after)
    assert NOTES[language]["not_run"].format(names=", ".join(after)) in copy.text
    assert copy.old(audit, "--check", "--only", "clickable_local_links,repeated_text") == 1
    told = capsys.readouterr().out
    assert f"check clickable_local_links stopped: {LOG}: {WITHOUT_IT['en']}" in told
    assert f"ERROR: {LOG}" not in told and "checks not completed: clickable_local_links, repeated_text" in told


def test_a_partial_copy_that_can_bring_the_approved_page_answers_as_a_whole_one(cited, tmp_path, monkeypatch):
    """The other checks of the change read the main branch in this way too."""
    (cited.path / SCRIPT).unlink()
    cited.add(LOG, TOLD)
    cited.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links]")
    cited.commit()
    copy = _partial_copy(cited, tmp_path / "copy", monkeypatch)
    git(copy.path, "remote", "set-url", "origin", cited.path.as_uri())
    report = copy.check()
    assert (report["ok"], len(report["old_entries"])) == (True, 2), copy.text


def test_an_approved_page_that_was_not_there_is_new_in_a_partial_copy_too(cited, tmp_path, monkeypatch):
    (cited.path / SCRIPT).unlink()
    cited.write(EVENTS + "thaw.md", cited.read(FROST).replace("event-frost", "event-thaw"))
    cited.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links]")
    cited.commit()
    copy = _partial_copy(cited, tmp_path / "copy", monkeypatch)
    report = copy.check()
    assert _places(report) == [("link_broken", EVENTS + "thaw.md")], copy.text
    assert (len(report["old_entries"]), report["complete"]) == (2, True)


def test_an_approved_page_that_a_whole_clone_cannot_read_stops_only_the_check_that_needs_it(
        cited, tmp_path, monkeypatch):
    (cited.path / SCRIPT).unlink()
    cited.add(LOG, TOLD)
    cited.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links, references]")
    cited.commit()
    copy = _partial_copy(cited, tmp_path / "copy", monkeypatch)
    for name in ("promisor", "partialclonefilter"):
        git(copy.path, "config", "--unset", f"remote.origin.{name}")
    report = copy.check()
    assert (report["errors"], report["ok"]) == ([], False), copy.text
    assert _stopped(report) == {"links": f"{LOG}: this page could not be read at the audit base"}
    assert {row["name"]: row["state"] for row in report["checks"]}["references"] == "done"


@pytest.mark.parametrize("now", ["the same", "corrected"])
def test_a_lost_letter_in_an_approved_entry_does_not_stop_the_others(cited, capsys, now):
    entry = "- 2026-01-06: the soil has a\u00e7a\u00ed.\n"
    cited.add(LOG, entry)
    good = (cited.path / LOG).read_bytes()
    (cited.path / LOG).write_bytes(good.replace(entry.encode(), entry.encode("latin-1")))
    cited.swap("wiki.config.yaml", "run: [wiki, kit, impact]", "run: [links]")
    cited.commit("Approved before")
    git(cited.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    if now == "corrected":
        (cited.path / LOG).write_bytes(good)
    (cited.path / SCRIPT).unlink()
    report = cited.check()
    assert (report["errors"], report["complete"], len(report["old_entries"])) == ([], True, 2), cited.text
    assert cited.old(audit, "--check", "--only", "clickable_local_links") == 0
    assert "WARN: 2 citation(s) in old entries" in capsys.readouterr().out


@pytest.mark.parametrize("which", ["the approved text", "the text of today"])
def test_the_line_ends_of_another_system_do_not_make_an_entry_new(cited, which):
    """With ``core.autocrlf`` the files have two characters at the end of a line and Git keeps one."""
    def other_ends() -> None:
        for name in (LOG, FROST):
            (cited.path / name).write_bytes(cited.read(name).replace("\n", "\r\n").encode())

    if which == "the approved text":
        same = {name: cited.read(name) for name in (LOG, FROST)}
        other_ends()
        _approve(cited)
        for name, text in same.items():
            cited.write(name, text)
    else:
        git(cited.path, "config", "core.autocrlf", "true")
        other_ends()
    (cited.path / SCRIPT).unlink()
    report = cited.check()
    assert [row for row in _places(report) if row[0] in ("link_broken", "impact")] == [], cited.text
    old = [(row["path"], row["line"]) for row in report["old_entries"]]
    assert old == [(FROST, _line(cited, FROST, "old_helper")), (LOG, _line(cited, LOG, OLD_LINE))]
    cited.commit()
    seen = repository_report(cited.path, load_config(cited.path), "origin/main")
    assert seen["blockers"] == [] and [(row["path"], row["line"]) for row in seen["old_entries"]] == old


@pytest.mark.parametrize("end", ["\x0c", "\x85", "\u2028"], ids=["form feed", "next line", "line separator"])
def test_every_check_gives_the_same_number_to_a_line(cited, end):
    """The audit also ends a line at these characters, and the graph of the links does not."""
    cited.swap(LOG, OLD_LINE, f"- 2026-01-10: two{end}lines.\n- 2026-01-09: before{end}{OLD_LINE}")
    cited.add(LOG, f"- 2026-01-07: see{end}[the helper][helper].\n\n[helper]: ../../{SCRIPT}\n")
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    report = cited.check()
    assert report["errors"] == [], cited.text
    lines = cited.read(LOG).splitlines()
    of_the_log = [row["line"] for row in report["old_entries"] if row["path"] == LOG]
    # The graph only knows the line where the text of a link with its address elsewhere begins.
    assert of_the_log == [lines.index(OLD_LINE) + 1, lines.index("- 2026-01-07: see") + 1]
    cited.add(LOG, f"- 2026-01-11: see [the helper](../../{SCRIPT}).\n")
    broken = {problem["line"] for problem in cited.check()["errors"] if problem["code"] == "link_broken"}
    assert broken == {len(cited.read(LOG).splitlines())}


@pytest.mark.parametrize("field", ["related_pages", "moc_parent", "source_refs"])
def test_the_header_of_the_log_is_no_old_entry(cited, field):
    """The page of the log keeps its parent and its related pages up to date, and only its entries stay."""
    cited.swap(LOG, "\n---\n", f"\n{field}: {FENCE}\n---\n" if field == "moc_parent"
               else f"\n{field}:\n  - {FENCE}\n---\n")
    _approve(cited)
    _take_the_fence_out(cited)
    report = cited.check()
    missing = [problem["path"] for problem in report["errors"] if problem["code"] == "reference_missing"]
    assert missing == [LOG], cited.text
    assert [row["line"] for row in report["old_entries"] if row["path"] == LOG] == [_line(cited, LOG, "built")]
    assert cited.old(audit, "--check") == 1


def test_the_header_of_the_log_is_judged_by_a_copy_that_cannot_say_what_is_old(cited, tmp_path, monkeypatch):
    cited.swap(LOG, "\n---\n", f"\nrelated_pages:\n  - {FENCE}\n---\n")
    _approve(cited)
    _take_the_fence_out(cited)
    copy = _copy_without_history(cited, tmp_path / "copy", monkeypatch)
    assert _places(copy.check()) == [("reference_missing", LOG)]


def test_the_template_of_an_event_is_no_event(cited):
    """It has the type of the pages that are made from it, and it is kept up to date."""
    name = "docs/references/templates/wiki/ingestion-event.md"
    cited.write(name, page("template-event", "ingestion_event", f"See [the helper](../../../../{SCRIPT})."))
    _approve(cited)
    (cited.path / SCRIPT).unlink()
    report = cited.check()
    assert _places(report) == [("link_broken", name)], cited.text
    assert name not in {row["path"] for row in report["old_entries"]}
