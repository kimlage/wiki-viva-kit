"""A proposal that copies one paragraph into several pages is refused.

The quality report refuses two pages of the same context and type with the same
paragraph. The same copy spread over other contexts was only counted there, and
a wiki audit accepted it. Only what the proposal adds is refused, because an
existing wiki may carry repetitions that nobody is touching.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import scripts.wiki_audit as audit
from wiki_core.config import load_config
from wiki_core.markdown_link_roles import declare_link_role
from wiki_core.page_creation import create_page, prepare_page
from wiki_core.page_types import load_page_type_registry
from wiki_core.quality import build_quality_report

KIT = Path(__file__).resolve().parents[1]
COPIED = ("The synthetic greenhouse opens its north gate at seven, closes it at noon and\n"
          "keeps the watering plan of the season pinned next to the door, so that every\n"
          "volunteer can read it before starting.")
OTHER = COPIED.replace("greenhouse", "workshop").replace("watering", "cleaning")
WAY_OUT = ("keep it in one and link to it from the others; a page that must repeat it lists `repetition` "
           "in `quality_exempt` and says why in `quality_exempt_reason`")


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Synthetic",
                           "-c", "user.email=synthetic@example.invalid", *args],
                          check=True, text=True, capture_output=True).stdout.strip()


def page(page_id: str, body: str = "Synthetic body.", *fields: str) -> str:
    lines = [f"page_id: {page_id}", "page_type: concept", f"context: {page_id}", "updated_at: 2026-01-10", *fields]
    return "---\n" + "\n".join(lines) + f"\n---\n\n# {page_id}\n\n{body}\n"


@pytest.fixture
def wiki(tmp_path, monkeypatch, capsys):
    """Four pages in four contexts, a proposal on top of them and its errors."""
    git(tmp_path, "init", "-q", "-b", "main")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check", "--only", "repeated_text"])

    class Wiki:
        path = tmp_path

        def write(self, pages: dict[str, str]) -> None:
            for name, text in pages.items():
                (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
                (tmp_path / name).write_text(text)

        def approve(self, pages: dict[str, str]) -> None:
            self.write({"wiki.config.yaml": "paths:\n  memory_root: memories\n",
                        **{f"memories/{name}/page.md": page(name) for name in "abcd"}, **pages})
            git(tmp_path, "add", "-A")
            git(tmp_path, "commit", "-qm", "synthetic base")
            git(tmp_path, "checkout", "-qb", "proposal")

        def errors(self) -> list[str]:
            code = audit.main()
            errors = [line.removeprefix("ERROR: ") for line in capsys.readouterr().out.splitlines()
                      if line.startswith("ERROR: ")]
            assert code == bool(errors)
            return errors

    return Wiki()


def copies(*names: str, body: str = COPIED) -> dict[str, str]:
    return {f"memories/{name}/page.md": page(name, f"Intro of {name}.\n\n{body}") for name in names}


@pytest.mark.parametrize("state", ["committed", "staged", "working"])
def test_a_paragraph_copied_into_several_contexts_is_refused(wiki, state):
    wiki.approve({})
    wiki.write({**copies("a", "b"), "memories/new/page.md": page("new", COPIED.replace("\n", " ").upper())})
    if state != "working":
        git(wiki.path, "add", "-A")
    if state == "committed":
        git(wiki.path, "commit", "-qm", "synthetic proposal")
    assert wiki.errors() == [
        "memories/a/page.md:12: this paragraph is now in 3 pages (also memories/b/page.md, memories/new/page.md); "
        + WAY_OUT]


def test_two_pages_are_left_to_the_quality_report(wiki):
    wiki.approve({})
    wiki.write(copies("a", "b"))
    assert wiki.errors() == []


def test_text_that_was_already_repeated_is_not_an_error_of_the_proposal(wiki):
    wiki.approve(copies("a", "b", "c"))
    changed = {name: text.replace("Intro of", "Another intro of") for name, text in copies("a", "b").items()}
    wiki.write(changed)
    assert wiki.errors() == []
    # One more copy of it is.
    wiki.write(copies("d"))
    assert wiki.errors() == [
        "memories/d/page.md:12: this paragraph is now in 4 pages (also memories/a/page.md, memories/b/page.md, "
        "memories/c/page.md); " + WAY_OUT]


def test_a_moved_or_renamed_page_does_not_copy(wiki):
    wiki.approve(copies("a", "b", "c"))
    git(wiki.path, "mv", "memories/a", "memories/moved")
    assert wiki.errors() == []
    (wiki.path / "memories/b/page.md").write_text(page("b"))
    wiki.write(copies("d"))
    assert wiki.errors() == []


@pytest.mark.parametrize("name", ["ação", 'the "north" gate', "a"])
def test_an_older_page_is_compared_whatever_its_name_is(wiki, name):
    """Git quotes a name with an accent, and the text of that page counted as new."""
    pages = {f"memories/{folder}/page.md": copies("a")["memories/a/page.md"] for folder in (name, "b", "c")}
    wiki.approve(pages)
    wiki.write({page: text.replace("Intro of", "Another intro of") for page, text in pages.items()})
    assert wiki.errors() == []


SPLIT = COPIED + " " + OTHER


@pytest.mark.parametrize(("older", "newer"), [
    (COPIED, COPIED.replace("noon", "dusk")),
    (COPIED, COPIED + " Gloves are next to it."),
    (SPLIT, COPIED),
    (SPLIT, f"{COPIED}\n\n{OTHER}"),
    (f"{COPIED}\n\n{OTHER}", SPLIT),
])
def test_correcting_a_repeated_paragraph_is_not_a_copy(wiki, older, newer):
    wiki.approve(copies("a", "b", "c", "d", body=older))
    wiki.write(copies("a", "b", "c", body=newer))
    assert wiki.errors() == []
    # The last page may follow in another proposal.
    git(wiki.path, "commit", "-qam", "synthetic correction")
    git(wiki.path, "branch", "-qf", "main")
    wiki.write(copies("d", body=newer))
    assert wiki.errors() == []


def test_a_copy_beside_a_correction_is_still_refused(wiki):
    corrected = COPIED.replace("noon", "dusk")
    wiki.approve(copies("a", "b", "c"))
    wiki.write(copies("a", "b", "c", "d", body=corrected))
    assert wiki.errors() == [
        "memories/d/page.md:12: this paragraph is now in 4 pages (also memories/a/page.md, memories/b/page.md, "
        "memories/c/page.md); " + WAY_OUT]
    new = ("Every volunteer signs the paper list at the entrance, takes one pair of clean gloves and leaves the\n"
           "phone in the wooden box until the end of the shift.")
    wiki.write({**copies("a", "b", "c", body=f"{corrected}\n\n{new}"), "memories/d/page.md": page("d")})
    assert [error.split(" (")[0] for error in wiki.errors()] == [
        "memories/a/page.md:16: this paragraph is now in 3 pages"]
    # A different text in the place of the old one is a new copy, not a correction.
    wiki.write(copies("a", "b", "c", body=new))
    assert [error.split(" (")[0] for error in wiki.errors()] == [
        "memories/a/page.md:12: this paragraph is now in 3 pages"]


def test_each_paragraph_is_answered_once(wiki):
    wiki.approve(copies("a", "b"))
    wiki.write(copies("a", "b", "c", "d", body=f"{COPIED}\n\n{OTHER}"))
    errors = wiki.errors()
    assert [error.split(": ")[0] for error in errors] == ["memories/a/page.md:16", "memories/c/page.md:12"]
    assert all("now in 4 pages" in error for error in errors)


def test_what_may_repeat_is_not_accused(wiki):
    wiki.approve({})
    table = "| " + COPIED.replace("\n", " ") + " |\n| --- |\n"
    code = f"```\n{COPIED}\n```"
    short = "A short synthetic sentence."
    wiki.write({f"memories/{name}/page.md": page(name, f"{table}\n{code}\n\n{short}") for name in "abcd"})
    assert wiki.errors() == []
    tilde = f"~~~text\n{COPIED}\n\n```\n{COPIED}\n~~~~"
    legend = f"The beds of the season:\n{table}"
    bare = "Bed | What to do\n:--- | ---:\nNorth | " + COPIED.replace("\n", " ")
    wiki.write({f"memories/{name}/page.md": page(name, f"{tilde}\n\n{legend}\n{bare}") for name in "abcd"})
    assert wiki.errors() == []
    exempt = "quality_exempt:\n- repetition"
    wiki.write({f"memories/{name}/page.md": page(name, COPIED, *([exempt] if name in "ab" else [])) for name in "abcd"})
    assert wiki.errors() == []
    wiki.write({f"memories/system/ingestion/events/{name}.md": page(name, COPIED) for name in ("one", "two", "three")})
    assert wiki.errors() == []


def test_the_text_around_a_block_that_may_repeat_is_still_compared(wiki):
    wiki.approve({})
    wiki.write(copies("a", "b", "c", body=f"~~~\n{OTHER}\n~~~\n{COPIED}\n| Bed | Row |\n| --- | --- |\n| 1 | 2 |"))
    assert [error.split(" (")[0] for error in wiki.errors()] == ["memories/a/page.md:17: this paragraph is now in 3 pages"]


def test_a_comment_that_nobody_sees_is_not_text(wiki):
    """The mark of the role of a link has more letters than the link."""
    link = declare_link_role("[The garden](../garden.md)", "navigation")
    hidden = f"<!-- {COPIED}\n\n{COPIED} -->"
    assert len(link) > 120
    wiki.approve({})
    wiki.write({f"memories/{name}/page.md": page(name, f"{link}\n\n{hidden}") for name in "abcd"})
    assert wiki.errors() == []
    # A comment does not hide the copy of the text that is around it, nor its line.
    wiki.write({f"memories/{name}/page.md": page(name, f"{hidden}\n<!-- {name} -->\n{COPIED} <!-- {name} -->")
                for name in "abc"})
    assert [error.split(" (")[0] for error in wiki.errors()] == ["memories/a/page.md:18: this paragraph is now in 3 pages"]


@pytest.mark.parametrize("sign", ["`<!--`", "`` `<!-- ``", "`<!-- one\ntwo`"])
def test_a_page_that_writes_about_comments_still_has_text(wiki, sign):
    """The sign inside a code took what came after it, up to the end of the next comment."""
    wiki.approve({})
    after = f"A comment starts with {sign} there.\n\n{COPIED}\n\n<!-- a real one -->"
    wiki.write(copies("a", "b", "c", body=after))
    assert [error.split(" (")[0].split(": ", 1)[1] for error in wiki.errors()] == ["this paragraph is now in 3 pages"]


def test_a_loose_backtick_does_not_uncover_a_comment(wiki):
    wiki.approve({})
    wiki.write(copies("a", "b", "c", body=f"One ` alone.\n\n<!--\n{COPIED}\n-->\n\nAnother ` alone."))
    assert wiki.errors() == []


def use_the_templates_of_the_kit(wiki, *types: str) -> None:
    names = [f"docs/references/templates/wiki/{name.replace('_', '-')}.md" for name in types]
    wiki.approve({name: (KIT / name).read_text(encoding="utf-8") for name in ("wiki.page-types.yaml", *names)})


@pytest.mark.parametrize(("kind", "place"), [("context_hub", "{}/index.md"), ("source", "sources/{}.md")])
def test_the_text_of_the_registered_template_is_not_a_copy(wiki, kind, place):
    """The third subject created with the command of the kit was refused."""
    use_the_templates_of_the_kit(wiki, kind)
    for name in ("garden", "library", "workshop"):
        output, text = prepare_page(wiki.path, kind, f"The {name}", "system", "memories/" + place.format(name))
        create_page(wiki.path, output, text)
    assert wiki.errors() == []
    # In a page of another type, the same text did not come from its template.
    given = next(block for block in text.split("\n\n") if len(block) > 160 and block[0].isalpha())
    wiki.write(copies("a", "b", body=given))
    assert wiki.errors() == []
    wiki.write(copies("c", body=given))
    assert [error.split(" (also")[0] for error in wiki.errors()] == ["memories/a/page.md:12: this paragraph is now in 3 pages"]


def test_new_pages_of_a_template_whose_link_lost_its_target_are_not_a_copy(wiki):
    """The page keeps only the words of a link to a file that the wiki does not have, and the template has the link."""
    wiki.approve({})
    registry = load_page_type_registry(wiki.path)
    for kind, shape in registry.page_types.items():
        if shape["template"] != "none" and kind != "context_instructions":
            for name in ("Garden", "Library", "Workshop"):
                create_page(wiki.path, *prepare_page(wiki.path, kind, f"{name} {kind}", name.lower()))
    assert wiki.errors() == []


def test_a_link_and_its_words_are_the_same_copy(wiki):
    wiki.approve({})
    linked = COPIED.replace("watering plan", "[watering plan](https://example.invalid/plan)")
    wiki.write({**copies("a", "b"), **copies("c", body=linked)})
    assert [error.split(" (also")[0] for error in wiki.errors()] == ["memories/a/page.md:12: this paragraph is now in 3 pages"]


def test_the_quality_report_does_not_take_a_template_for_a_copy_either(wiki):
    """It refuses the second page of one context and type, and all sources of a context come from one template."""
    use_the_templates_of_the_kit(wiki, "source")

    def repeated() -> list[tuple[str, list[str]]]:
        found = build_quality_report(wiki.path, load_config(wiki.path))["quality_flags"]
        return [(row["text_preview"][:24], row["pages"]) for row in found["bad_repetition_blocks"]]

    names = []
    for name in ("Garden", "Library"):
        output, text = prepare_page(wiki.path, "source", name, "system")
        create_page(wiki.path, output, text)
        names.append(output)
    assert repeated() == []
    wiki.write({name: (wiki.path / name).read_text() + f"\n{COPIED}\n" for name in names})
    assert repeated() == [(" ".join(COPIED.split())[:24].lower(), names)]


def test_a_template_is_compared_as_the_page_received_it(wiki):
    template = "```yaml\n---\npage_id: {{page_id}}\npage_type: note\n---\n```\n\n# {{title}}\n\nFor {{context}}: " + COPIED
    registry = "page_types:\n  note:\n    template: docs/note.md\n    allowed_dirs: [memories]\n"
    wiki.approve({"wiki.page-types.yaml": registry, "docs/note.md": template})
    pages = {}
    for name in ("one", "two", "three"):
        output, pages[name] = prepare_page(wiki.path, "note", name, "system", f"memories/{name}.md")
        assert "For system: " in pages[name]
        create_page(wiki.path, output, pages[name])
    assert wiki.errors() == []
    # What was written after that is of whoever wrote it, also when no template can be read.
    wiki.write({f"memories/{name}.md": f"{text}\n\n{OTHER}\n" for name, text in pages.items()})
    assert [error.split(" (")[0] for error in wiki.errors()] == [
        f"memories/one.md:{pages['one'].count(chr(10)) + 3}: this paragraph is now in 3 pages"]
    (wiki.path / "docs/note.md").unlink()
    assert len(wiki.errors()) == 2


@pytest.mark.parametrize("change", ["took the copies out", "renamed a page"])
def test_a_change_is_compared_with_the_version_it_started_from(wiki, change):
    """The main branch goes on, and what it changed is not a copy that the proposal made."""
    wiki.approve(copies("a", "b", "c", "d"))
    git(wiki.path, "checkout", "-q", "main")
    if change == "renamed a page":
        git(wiki.path, "mv", "memories/a", "memories/moved")
    else:
        wiki.write({f"memories/{name}/page.md": page(name, f"Intro of {name}.") for name in "abc"})
    git(wiki.path, "commit", "-qam", "synthetic change of the main branch")
    git(wiki.path, "checkout", "-q", "proposal")
    wiki.write({name: text.replace("Intro of", "Another intro of") for name, text in copies("a", "b", "c", "d").items()})
    git(wiki.path, "commit", "-qam", "synthetic proposal")
    assert wiki.errors() == []


def test_a_wiki_without_an_approved_version_has_nothing_to_compare(wiki):
    git(wiki.path, "checkout", "-qb", "first-proposal")
    wiki.write({"wiki.config.yaml": "paths:\n  memory_root: memories\n", **copies("a", "b", "c")})
    git(wiki.path, "add", "-A")
    git(wiki.path, "commit", "-qm", "synthetic pages")
    assert wiki.errors() == []
