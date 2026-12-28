"""An audit error names the page, the line or the reference, and why.

A wiki audit answered invalid headers with silence, unusable relations with a
digest and any check that could not run with one sentence for every cause, and
the checks after it were lost. These synthetic wikis verify what the reader of
the report now sees, and that a reason never repeats the text of a page.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import scripts.wiki_audit as audit
from wiki_core import information_relations
from wiki_core.config import load_config
from wiki_core.frontmatter import (
    FrontmatterProblem, frontmatter_problem, parse_frontmatter, parse_frontmatter_flat, yaml_problem,
)
from wiki_core.semantic_inventory import InventoryProblem, _opaque, build_semantic_inventory

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = "Orquidea Synthetic"
IMPACT = ("audit:\n  freshness_scope: impact\n  freshness_base: main\n  information_impact: use_scoped\n")
# Assembled here, so that no scanner takes this file for a leak.
SYNTHETIC_TOKEN = "gh" + "p_" + "A1b2C3d4" * 5


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Synthetic",
                           "-c", "user.email=synthetic@example.invalid", *args],
                          check=True, text=True, capture_output=True).stdout.strip()


def page(page_id: str, *fields: str, updated_at: str = "2026-01-10", body: str = "Synthetic body.") -> str:
    lines = [f"page_id: {page_id}", "page_type: concept", "context: system", "visibility: private_self",
             f"updated_at: {updated_at}", "stale_after_days: 30", *fields]
    return "---\n" + "\n".join(lines) + f"\n---\n\n# {page_id}\n\n{body}\n"


@pytest.fixture
def wiki(tmp_path, monkeypatch, capsys):
    """Write pages in a synthetic wiki, commit them as its base and audit it."""
    root = tmp_path / "wiki"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    monkeypatch.setattr(audit, "ROOT", root)

    class Wiki:
        path = root

        def write(self, pages: dict[str, str | bytes], settings: str = "") -> None:
            files = {"wiki.config.yaml": "paths:\n  memory_root: memories\n" + settings, **pages}
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(text if isinstance(text, bytes) else text.encode())
            git(root, "add", "-A")
            git(root, "commit", "-qm", "synthetic pages", "--allow-empty")

        def audit(self, checks: str = "") -> tuple[int, list[str]]:
            monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check", *(["--only", checks] if checks else [])])
            code = audit.main()
            self.output, self.error_stream = capsys.readouterr()
            return code, self.output.splitlines()

        def errors(self, checks: str) -> list[str]:
            return [line.removeprefix("ERROR: ") for line in self.audit(checks)[1] if line.startswith("ERROR: ")]

    return Wiki()


# Invalid headers --------------------------------------------------------------

UNREADABLE = {
    "colon in a plain value": (f"title: {PRIVATE}: notes", 3, "mapping values are not allowed here"),
    "open list": (f"title: ok\ntags: [one, {PRIVATE}: two", 4, "while parsing a flow sequence (line 4): expected ',' or ']'"),
    "open quote": (f'title: "{PRIVATE}\nother: 1', 4, "while scanning a quoted scalar (line 3): found unexpected end of stream"),
    "tab": ("title: ok\n\tother: 1", 4, "while scanning for the next token: found character '\\t' that cannot start any token"),
    "unknown alias": ("title: *Orquidea", 3, "found undefined alias '...'"),
    "unknown tag": ("title: !Orquidea x", 3, "could not determine a constructor for the tag '...'"),
    "uneven indentation": (f"title: ok\n  other: {PRIVATE}", 4, "mapping values are not allowed here"),
    "impossible date": ("title: ok\nstarted_at: 2026-02-30", 4, "a value does not fit its type, such as a date that does not exist"),
    "control character": (f"title: {PRIVATE}\x07", 3, "a character that YAML does not allow"),
}


@pytest.mark.parametrize("name", UNREADABLE)
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_a_reason_has_the_line_and_never_the_text_of_the_page(name, newline):
    fields, line, reason = UNREADABLE[name]
    text = f"---\npage_id: example\n{fields}\n---\n\nBody\n".replace("\n", newline)
    problem = frontmatter_problem(text)
    assert problem and problem.line == line
    assert reason in problem.reason
    assert "Orquidea" not in problem.reason and "\n" not in problem.reason


def test_a_file_of_yaml_is_read_as_a_header_is():
    for fields, line, _reason in UNREADABLE.values():
        block = f"page_id: example\n{fields}\n"
        problem, header = yaml_problem(block), frontmatter_problem(f"---\n{block}---\n")
        assert (problem.line, re.sub(r"\d+", "", problem.reason)) == (line - 1, re.sub(r"\d+", "", header.reason))
    assert yaml_problem("- one\n") == FrontmatterProblem(1, "expected `field: value` lines")
    assert yaml_problem("schema_version: example.v1\n") is None


def test_a_header_that_is_not_a_list_of_fields_has_a_reason():
    assert frontmatter_problem("---\n- one\n- two\n---\n").reason == "expected `field: value` lines"
    assert frontmatter_problem("---\npage_id: example\n\nBody\n") == FrontmatterProblem(
        1, "the block opened by --- is never closed")


OPENING = ("the opening --- must be the whole first line, without a space, a blank line "
           "or an invisible byte order mark around it")


@pytest.mark.parametrize(("opening", "line"), [
    ("--- \n", 1), ("---\t\r\n", 1), (" ---\n", 1), ("\ufeff---\n", 1), ("\n---\n", 2), ("\r\n \r\n---\r\n", 3),
    ("\ufeff\n--- \n", 2),
])
def test_a_header_after_a_wrong_opening_is_not_a_page_without_header(opening, line):
    """No reader of the kit takes any of them for a header, and all of them look like one."""
    assert frontmatter_problem(opening + page("example")[4:]) == FrontmatterProblem(line, OPENING)


CLOSING = "the closing --- must be a whole line, without a space or any other text after it"


@pytest.mark.parametrize("closing", ["--- ", "---\t", "---\u00a0", "----", "--- draft", "---draft"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_a_header_closed_by_more_than_the_mark_has_a_problem(closing, newline):
    """One reader of the kit ended the header there, and the other read none or went on over the body."""
    text = page("example").replace("\n---\n", f"\n{closing}\n", 1).replace("\n", newline)
    assert parse_frontmatter(text)[0]["page_id"] == "example"
    assert parse_frontmatter_flat(text) == {}
    assert frontmatter_problem(text) == FrontmatterProblem(8, CLOSING)
    assert frontmatter_problem(f"---{newline}page_id: example{newline}{closing}") == FrontmatterProblem(3, CLOSING)


@pytest.mark.parametrize("text", [
    "---\npage_id: example\n---", "---\r\npage_id: example\r\n---",
    "", "\n\n", "\ufeffBody only\n", "\n--- draft\n", "----\n\nBody\n", "\nBody\n\n---\n",
    "Body only\n", "---\n---\n\nBody\n", "---\n# only a comment\n---\n", page("example"),
    "---\npage_id: example\nsummary: |\n  a: b: c\n---\n", "---\na: &x [1]\nb: *x\nc: &l [*l]\n---\n",
    "Body\n\n---\n\na: b: c\n", "---\na: 1\na: 2\n---\n",
])
def test_a_page_that_can_be_read_has_no_problem(text):
    assert frontmatter_problem(text) is None


def test_only_a_template_may_have_placeholders():
    text = "---\npage_id: {{page_id}}\ntags: [{{first tag}}, two]\ntitle: {{title}} notes\n---\n"
    assert frontmatter_problem(text, template=True) is None
    assert frontmatter_problem(text).line == 4
    assert frontmatter_problem("---\npage_id: {{page_id}}\ntitle: a: b\n---\n", template=True).line == 3


def test_every_header_that_the_kit_ships_can_be_read():
    """The main skill of the kit had a header that no strict reader accepted."""
    audit.forget_previous_run()  # Another test may have asked the audit about its own wiki.
    errors: list[str] = []
    audit.audit_page_headers(errors, load_config(ROOT))
    assert errors == []
    header = (ROOT / ".skills/wiki-viva/SKILL.md").read_text(encoding="utf-8").split("---\n")[1]
    assert yaml.safe_load(header)["description"].startswith("Set up and operate")


def test_the_audit_reports_an_invalid_header_in_any_page(wiki):
    broken = page("broken", f"title: {PRIVATE}: notes")
    wiki.write({
        "memories/broken.md": broken,
        "memories/sound.md": page("sound"),
        "docs/guide.md": broken,
        "docs/ruler.md": "---\n\nA text between: two: rulers\n\n---\n",
        "docs/template.md": "---\npage_id: {{page_id}}\nowner: {{owner}} team\n---\n",
        "data/raw/capture.md": broken,
        "tests/fixtures/broken.md": broken,
    })
    reason = "8: invalid YAML header: mapping values are not allowed here"
    assert wiki.errors("page_headers") == [f"docs/guide.md:{reason}", f"memories/broken.md:{reason}"]
    assert PRIVATE not in wiki.output + wiki.error_stream


def test_a_header_of_the_copy_of_the_kit_is_not_for_the_wiki_to_correct(wiki):
    """The skill of the versions before 9.3.0 has a header that this one refuses.

    Nobody may correct it in the wiki: the tool that takes the copy out stops when a file of
    the kit is different there. A file with another content is not the one of the kit.
    """
    broken = "---\nname: example\ndescription: Set up: and operate\n---\n"
    as_published = {"sha256": hashlib.sha256(broken.encode()).hexdigest()}
    wiki.write({
        ".skills/wiki-viva/SKILL.md": broken,
        ".skills/windows/SKILL.md": broken.replace("\n", "\r\n"),
        ".skills/changed/SKILL.md": broken + "A line of the wiki.\n",
        ".skills/invented/SKILL.md": broken,
        ".skills/own/SKILL.md": broken,
        "memories/listed.md": broken,
        "kit.lock": yaml.safe_dump({"managed_files": {
            **{f".skills/{name}/SKILL.md": as_published for name in ("wiki-viva", "windows", "changed")},
            ".skills/invented/SKILL.md": None,
            "memories/listed.md": as_published,
        }}),
    })
    reason = "3: invalid YAML header: mapping values are not allowed here"
    assert wiki.errors("page_headers") == [f"{name}:{reason}" for name in (
        ".skills/changed/SKILL.md", ".skills/invented/SKILL.md", ".skills/own/SKILL.md", "memories/listed.md")]


def test_the_audit_reports_a_header_that_no_reader_finds(wiki):
    header = page("example", f"title: [{PRIVATE}")[4:]
    wiki.write({
        "memories/blank.md": "\n---\n" + header,
        "memories/mark.md": "\ufeff---\n" + header,
        "memories/space.md": "--- \n" + header,
        "memories/closed.md": page("closed").replace("\n---\n", "\n--- \n", 1),
        "memories/without.md": "Synthetic body.\n\n---\n",
        "docs/ruler.md": "\n--- \n\nA text under a ruler\n",
    })
    assert wiki.errors("page_headers") == [
        f"memories/{name}: invalid YAML header: {reason}" for name, reason in (
            ("blank.md:2", OPENING), ("closed.md:8", CLOSING), ("mark.md:1", OPENING), ("space.md:1", OPENING))]
    assert PRIVATE not in wiki.output + wiki.error_stream


def test_an_impossible_date_does_not_hide_the_other_findings(wiki):
    """It ended the whole audit with a traceback and no finding at all."""
    wiki.write({
        "memories/index.md": page("root"),
        "memories/impossible.md": page("impossible", updated_at="2026-02-30"),
        "memories/future.md": page("future", updated_at="2199-01-01"),
    }, IMPACT)
    code, lines = wiki.audit()
    assert code == 1
    assert ("ERROR: memories/impossible.md:6: invalid YAML header: a value does not fit its type, "
            "such as a date that does not exist") in lines
    assert any(line.startswith("ERROR: memories/future.md:6: updated_at 2199-01-01 is in the future") for line in lines)
    stopped = [line for line in lines if line.startswith("ERROR: check ")]
    assert stopped and all("a page header has a value that does not fit its type" in line for line in stopped)
    assert lines[-1].startswith("wiki_audit: audit coverage unavailable; checks not completed: ")
    assert "2026-02-30" not in wiki.output


# Dates in the future ----------------------------------------------------------

@pytest.mark.parametrize(("written", "accused"), [
    ("{0}", False), ("{1}", False), ("{2}", True), ("'{2}'", True), ("{2} 08:30:00", True), ("{2}T08:30:00Z", True),
    ("2020-01-01", False), ("soon", False), ("", False), ("20", False),
])
def test_a_page_is_not_updated_in_the_future(wiki, written, accused):
    today = dt.date.today()
    days = [today + dt.timedelta(days=count) for count in range(3)]
    wiki.write({"memories/one.md": page("one", updated_at=written.format(*days))})
    expected = [f"memories/one.md:6: updated_at {days[2]} is in the future (today is {today})"] if accused else []
    assert wiki.errors("page_headers") == expected


# References that lead nowhere -------------------------------------------------

def test_the_audit_names_the_field_and_the_reference(wiki):
    wiki.write({
        "memories/index.md": page("root"),
        "memories/one.md": page("one", "source_refs: [source-absent]", "related_pages: [memories/absent.md]",
                                "relation_cases:\n  - type: supports"),
        "memories/two.md": page("two", "source_refs: [one]"),
        "memories/deep/copy.md": page("two"),
        "README.md": "Synthetic\n",
        "memories/three.md": page("three", "related_pages: [README.md, 'https://example.invalid/a', ../README.md]"),
    }, IMPACT)
    expected = {
        "memories/one.md: source_refs references missing page_id `source-absent`",
        "memories/one.md: related_pages references missing page `memories/absent.md`",
        "memories/one.md: relation_cases[0] is incomplete or its target is not a page",
        "memories/two.md: duplicate page_id `two` also in memories/deep/copy.md",
        "memories/three.md: related_pages references `README.md`, which is not a page of the memory",
        "memories/three.md: related_pages references `https://example.invalid/a`, "
        "which is an address and not a page of the memory",
        "memories/three.md: related_pages references `../README.md`, which is not written from the root of the repository",
    }
    # The whole-wiki check also validates typed page references independently
    # of the global age budget. The standalone relations audit accepts files.
    errors = wiki.errors("relations")
    strict = information_relations.authored_relation_errors(wiki.path, load_config(wiki.path))
    assert expected <= set(errors + strict)
    assert len(errors) == len(set(errors))


def test_the_declarations_are_judged_without_reading_the_links(wiki, monkeypatch):
    requirement = ("information_requirements:\n  - target: absent\n    use: decision\n    fields: [body]\n")
    wiki.write({
        "memories/one.md": page("one", "source_refs: [source-absent]", body="[Two](two.md) [Absent](absent.md)"),
        "memories/two.md": page("two", requirement.rstrip()),
        "memories/deep/copy.md": page("two", "projection_inputs: wrong"),
    }, IMPACT)
    config = load_config(wiki.path)
    expected = information_relations.authored_graph(wiki.path, config)["errors"]
    assert len(expected) >= 3
    monkeypatch.setattr(information_relations, "_parse_body_links",
                        lambda body: pytest.fail("a body was read") if body else ((), ()))
    assert information_relations.authored_relation_errors(wiki.path, config) == expected


def test_a_wiki_without_impact_freshness_also_learns_of_a_missing_reference(wiki):
    wiki.write({
        "memories/one.md": page("one", "source_refs: [source-absent, two]",
                                "related_pages: [README.md, 'https://example.invalid/a', data/raw/absent.pdf, "
                                "/outside/file.md, memories/two.md, ../memories/two.md]"),
        "memories/two.md": page("two"),
        "README.md": "Synthetic\n",
    })
    assert wiki.errors("relations") == ["memories/one.md: source_refs references missing page_id `source-absent`"]


@pytest.mark.parametrize("settings", ["", IMPACT])
def test_a_folder_of_the_repository_is_not_a_missing_reference(wiki, settings):
    action = page("one", "evidence_refs:", "- docs/", "- docs/absent/", "- ../../docs/", "- ../../../outside/")
    wiki.write({"memories/notes/one.md": action.replace("page_type: concept", "page_type: action"),
                "docs/guide.md": "Synthetic\n"}, settings)
    missing = [f"memories/notes/one.md: evidence_refs references missing page `{ref}`"
               for ref in ("docs/absent/", "../../../outside/")]
    other = ["memories/notes/one.md: evidence_refs references `docs/`, which is not a page of the memory",
             "memories/notes/one.md: evidence_refs references `../../docs/`, "
             "which is not written from the root of the repository"]
    assert sorted(wiki.errors("freshness_budget,relations")) == sorted(missing)
    strict = information_relations.authored_relation_errors(wiki.path, load_config(wiki.path))
    assert set(other) <= set(strict)


def test_references_to_an_unreadable_page_are_one_error_on_that_page(wiki):
    pages = {f"memories/reader-{number}.md": page(f"reader-{number}", "source_refs: [origin]") for number in range(5)}
    wiki.write({**pages, "memories/origin.md": page("origin", "title: a: b")}, IMPACT)
    assert wiki.errors("page_headers,freshness_budget,relations") == [
        "memories/origin.md:8: invalid YAML header: mapping values are not allowed here",
        "memories/origin.md: 5 reference(s) to `origin` cannot be followed until the header of this page can be read",
    ]


def test_a_reference_that_looks_like_a_secret_is_not_repeated(wiki):
    wiki.write({"memories/one.md": page("one", f"source_refs: ['https://example.invalid/?k={SYNTHETIC_TOKEN}']",
                                        f"related_pages: [{SYNTHETIC_TOKEN}]")}, IMPACT)
    assert ("memories/one.md: related_pages references a value that looks like an access secret instead of a page"
            in wiki.errors("freshness_budget,relations"))
    assert SYNTHETIC_TOKEN not in wiki.output + wiki.error_stream


@pytest.mark.parametrize("settings", ["", IMPACT])
@pytest.mark.parametrize("token", [SYNTHETIC_TOKEN, SYNTHETIC_TOKEN + "/" + "x" * 300])
@pytest.mark.parametrize("field", ["source_refs", "evidence_refs", "supersedes", "conflicts_with", "superseded_by"])
def test_a_page_of_the_ontology_does_not_repeat_a_secret_either(wiki, field, token, settings):
    """Its own checks read these fields too, and repeated the value that the graph had hidden."""
    value = f" {token}" if field == "superseded_by" else f"\n- {token}"
    claims = {"memories/claims/one.md": page("claim-one", f"{field}:{value}"),
              "memories/claims/two.md": page("claim-two", "supersedes:\n- claim-one")}
    wiki.write({name: text.replace("page_type: concept", "page_type: claim") for name, text in claims.items()}, settings)
    hidden = "a value that looks like an access secret instead of a page"
    assert wiki.errors("freshness_budget,relations") == [
        f"memories/claims/one.md: {field} references {hidden}",
        *([f"memories/claims/two.md: supersedes `claim-one` but memories/claims/one.md declares superseded_by "
           f"{hidden} (non-reciprocal supersede)"] if field == "superseded_by" else [])]
    assert token not in wiki.output + wiki.error_stream


def test_only_the_report_that_a_wiki_may_publish_stays_opaque(wiki):
    """Its digests are those of the versions that published them before."""
    wiki.write({"memories/one.md": page("one", "source_refs: [source-absent]"),
                "memories/two.md": page("one")})
    report = build_semantic_inventory(wiki.path, load_config(wiki.path), {
        name: {} for name in ("ingestion.json", "temporal_graph.json", "graph.json")})
    assert report["relations"]["unresolved"]["count"] == 1
    text = json.dumps(report)
    assert "source-absent" not in text and "memories/one.md" not in text
    problem = InventoryProblem("unresolved_relation", ("memories/one.md", "source_refs", "source-absent"), ("memories/one.md",))
    assert problem.digest() == _opaque("unresolved_relation", "memories/one.md", "source_refs", "source-absent")


# Checks that cannot run -------------------------------------------------------

def fail_with(monkeypatch, name: str, error: BaseException) -> None:
    def stop(_ctx):
        raise error

    monkeypatch.setattr(audit, "CHECKS", tuple((check, stop if check == name else run) for check, run in audit.CHECKS))


def test_a_changed_page_with_an_accent_in_its_name_is_judged(wiki):
    """Git quotes such a name in its ordinary output, and no check found the page."""
    name = "memories/atividades/ação-de-teste.md"
    action = "\n".join(("---", "page_id: action-synthetic", "page_type: action", "action_state: open",
                        "next_action: Do it.", "updated_at: 2026-01-10", "---", "", "# Synthetic", ""))
    wiki.write({name: action})
    git(wiki.path, "switch", "-qc", "proposal")
    (wiki.path / name).write_text(action.replace("state: open", "state: in_progress"), encoding="utf-8")
    assert audit.changed_paths_for_audit() == {name}
    loose = wiki.errors("action_state_transitions,log_changed")
    assert len(loose) == 2 and loose[0].startswith(name) and loose[0].endswith("[missing_action_transition_receipt]")
    assert loose[1] == "memories changed without updating memories/system/log.md"
    git(wiki.path, "commit", "-qam", "synthetic change")
    assert wiki.errors("action_state_transitions,log_changed") == loose


def test_a_check_that_stops_says_which_and_why_and_the_others_run(wiki, monkeypatch):
    wiki.write({"memories/one.md": page("one", "source_refs: [source-absent]"),
                "memories/two.md": page("two", "title: a: b")})
    stop = "action_state_transitions"
    fail_with(monkeypatch, stop, audit.AuditPathBoundaryError("memories/one.md: a symlink is in the way"))
    assert wiki.audit(f"page_headers,{stop},relations") == (1, [
        "ERROR: memories/two.md:8: invalid YAML header: mapping values are not allowed here",
        f"ERROR: check {stop} stopped: memories/one.md: a symlink is in the way",
        "ERROR: memories/one.md: source_refs references missing page_id `source-absent`",
        f"wiki_audit: audit coverage unavailable; checks not completed: {stop}",
    ])


def test_an_audit_with_a_stopped_check_fails_even_without_check(wiki, monkeypatch):
    wiki.write({"memories/one.md": page("one")})
    fail_with(monkeypatch, "secrets", audit.AuditPathBoundaryError("synthetic reason"))
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--only", "secrets"])
    assert audit.main() == 1


def test_an_unexpected_error_is_named_without_its_text(wiki, monkeypatch):
    wiki.write({"memories/one.md": page("one")})
    fail_with(monkeypatch, "secrets", KeyError(PRIVATE))
    code, lines = wiki.audit("secrets,relations")
    assert code == 1
    assert lines[0] == "ERROR: check secrets stopped: unexpected KeyError, detailed on the error stream"
    assert PRIVATE not in wiki.output and "Traceback" in wiki.error_stream


@pytest.mark.parametrize(("error", "reason"), [
    (subprocess.CalledProcessError(128, ["git", PRIVATE], stderr=PRIVATE), "Git ended with status 128"),
    (subprocess.TimeoutExpired(["git", PRIVATE], 30), "Git did not answer in time"),
    (PermissionError(13, "Permission denied", PRIVATE), "Permission denied"),
    (UnicodeDecodeError("utf-8", PRIVATE.encode(), 0, 1, "invalid start byte"), "the text is not valid UTF-8"),
])
def test_a_reason_is_the_one_of_the_kit_and_not_the_text_of_a_library(error, reason):
    assert audit._failure_reason(error) == reason
    outer = audit.AuditPathBoundaryError("git show could not read the audit base")
    outer.__cause__ = error
    assert audit._failure_reason(outer) == f"git show could not read the audit base: {reason}"


def test_a_page_behind_a_link_is_named(wiki):
    wiki.write({"memories/one.md": page("one"), "memories/plain/two.md": page("two")})
    (wiki.path / "memories/linked.md").symlink_to(wiki.path / "memories/one.md")
    with pytest.raises(audit.AuditPathBoundaryError) as caught:
        audit._guard_audit_path(wiki.path / "memories/linked.md")
    assert str(caught.value) == "memories/linked.md: a symlink or another repository is in the way"
    with pytest.raises(audit.AuditPathBoundaryError, match="not a path inside this wiki"):
        audit._guard_audit_path(wiki.path.parent / "outside.md")


def test_an_older_page_that_is_not_text_is_named(wiki):
    action = page("one").replace("page_type: concept", "page_type: action\naction_state: ready")
    wiki.write({"memories/one.md": action.encode() + b"\xff\xfe\n"}, IMPACT)
    git(wiki.path, "checkout", "-qb", "proposal")
    wiki.write({"memories/one.md": action.replace("ready", "done")}, IMPACT)
    assert ("check action_state_transitions stopped: memories/one.md: this page could not be read at the audit base: "
            "the text is not valid UTF-8") in wiki.errors("action_state_transitions,relations")


def test_an_object_missing_from_a_complete_clone_stops_only_the_check_that_reads_it(wiki):
    action = page("one", "source_refs: [source-absent]").replace("page_type: concept", "page_type: action\naction_state: ready")
    wiki.write({"memories/actions/one.md": action})
    lost = git(wiki.path, "rev-parse", "HEAD:memories/actions/one.md")
    git(wiki.path, "checkout", "-qb", "proposal")
    wiki.write({"memories/actions/one.md": action.replace("ready", "done")})
    (wiki.path / ".git/objects" / lost[:2] / lost[2:]).unlink()
    first, *others = wiki.errors("action_state_transitions,relations")
    assert first.startswith("check action_state_transitions stopped: memories/actions/one.md: "
                            "this page could not be read at the audit base: git show could not read the audit base: ")
    assert "memories/actions/one.md: source_refs references missing page_id `source-absent`" in others
