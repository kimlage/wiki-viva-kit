"""An audit error names the page, the line or the reference, and why.

A wiki audit answered invalid headers with silence, unusable relations with a
digest and any check that could not run with one sentence for every cause, and
the checks after it were lost. These synthetic wikis verify what the reader of
the report now sees, and that a reason never repeats the text of a page.
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import scripts.wiki_audit as audit
from wiki_core.config import load_config
from wiki_core.frontmatter import FrontmatterProblem, frontmatter_problem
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


def test_a_header_that_is_not_a_list_of_fields_has_a_reason():
    assert frontmatter_problem("---\n- one\n- two\n---\n").reason == "expected `field: value` lines"
    assert frontmatter_problem("---\npage_id: example\n\nBody\n") == FrontmatterProblem(
        1, "the block opened by --- is never closed")


@pytest.mark.parametrize("text", [
    "", "Body only\n", "---\n---\n\nBody\n", "---\n# only a comment\n---\n", page("example"),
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
    errors = wiki.errors("freshness_budget,relations")
    assert expected <= set(errors)
    # The impact graph and the relation check answer for the same mistake once.
    assert len(errors) == len(set(errors))


def test_a_wiki_without_impact_freshness_also_learns_of_a_missing_reference(wiki):
    wiki.write({
        "memories/one.md": page("one", "source_refs: [source-absent, two]",
                                "related_pages: [README.md, 'https://example.invalid/a', data/raw/absent.pdf, "
                                "/outside/file.md, memories/two.md, ../memories/two.md]"),
        "memories/two.md": page("two"),
        "README.md": "Synthetic\n",
    })
    assert wiki.errors("relations") == ["memories/one.md: source_refs references missing page_id `source-absent`"]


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
