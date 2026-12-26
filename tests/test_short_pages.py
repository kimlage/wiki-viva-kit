"""A wiki may keep its four generated pages in Git, or a short text with the command that shows the contents now."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest
import yaml

import scripts.wiki_audit as audit
from scripts import wiki_input_stage, wiki_operation_compile, wiki_operational_pass, wiki_source_registry
from test_wiki_check import TOLD, Wiki, clean, git, wiki  # noqa: F401
from wiki_core.check_messages import NOTES
from wiki_core.config import WikiConfig, load_config
from wiki_core.operational_pass import build_operational_pass_page
from wiki_core.short_pages import MARK
from wiki_core.web.normal_proposal import C2_IDS, _render_c2

# The page, its command, the program and the check that compares it.
PAGES = {
    "input-stage": ("memories/system/input-stage.md", wiki_input_stage, "input_stage"),
    "source-registry": ("memories/system/source-registry.md", wiki_source_registry, "source_registry"),
    "operation-compile": ("memories/operations.md", wiki_operation_compile, "operation_page"),
    "operational-pass": ("memories/system/operational-pass.md", wiki_operational_pass, "operational_pass"),
}
KIT = Path(__file__).resolve().parents[1]
GUIDE = KIT / "docs/references/guides/generated-pages.md"
EXEMPT = {"stale_exempt": True, "stale_exempt_reason": "This page only has the command that shows its contents."}
CATALOG, SCORES = "data/derived/wiki/input-stage/input-catalog.json", "data/derived/wiki/score-events.jsonl"
TEXT = "The contents are not kept here.\nRun `wiki {command}`."


def shorten(wiki: Wiki, command: str, text: str = TEXT, **fields: object) -> str:  # noqa: F811
    """Put the short text of a page in the place of its contents, with the header that the page had."""
    path = PAGES[command][0]
    header = yaml.safe_load(wiki.read(path).split("---\n")[1])
    for name in ("projection_inputs", "collection"):
        header.pop(name, None)
    header = yaml.safe_dump({**header, "updated_at": "2026-01-10", **EXEMPT, **fields}, sort_keys=False)
    garden = "garden/index.md" if command == "operation-compile" else "../garden/index.md"
    wiki.write(path, f"---\n{header}---\n\n# {command}\n\n{MARK}\n{text.format(command=command)}\n\n"
                     f"The [garden]({garden}) has more.\n")
    return path


@pytest.fixture
def short(wiki) -> Wiki:  # noqa: F811
    for command in PAGES:
        shorten(wiki, command)
    wiki.add("memories/system/log.md", TOLD)
    return wiki


@pytest.mark.parametrize("command", PAGES)
def test_the_command_does_not_write_over_the_short_text(short, command, capsys):
    path, program, _check = PAGES[command]
    def files() -> dict[str, str | None]:  # What is only on this computer does not change either, nor appears.
        return {name: short.read(name) if (short.path / name).is_file() else None for name in (path, CATALOG, SCORES)}

    kept = files()
    assert short.old(program, "--write") == 1
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err.startswith(f"{path}: nothing was written.") and MARK in printed.err
    assert f"`python3 scripts/wiki_{command.replace('-', '_')}.py` shows the contents" in printed.err
    assert files() == kept


@pytest.mark.parametrize("command", PAGES)
def test_without_write_the_command_shows_the_contents_of_today(short, command, capsys):
    assert short.old(PAGES[command][1]) == 0
    shown = capsys.readouterr().out
    assert MARK not in shown and "projection_inputs:" in shown
    # And not of the day when somebody wrote the short text.
    assert str(yaml.safe_load(shown.split("---\n")[1])["updated_at"]) == dt.date.today().isoformat()


@pytest.mark.parametrize(("language", "again"), [
    ("en", "to see them up to date, run the command again."),
    ("es", "para verlo actualizado, ejecute el comando de nuevo."),
    ("pt", "para vê-lo atualizado, rode o comando de novo.")])
def test_the_contents_do_not_say_to_write_a_page_that_the_command_does_not_write(tmp_path, language, again):
    page = tmp_path / PAGES["operational-pass"][0]
    page.parent.mkdir(parents=True)
    config = WikiConfig(language=language)

    def end() -> str:
        return build_operational_pass_page(tmp_path, config, updated_at="2026-01-10").splitlines()[-1]

    assert "`--write`" in end()  # A wiki that has no page yet, or keeps the contents in it.
    page.write_text(f"# Operational pass\n\n{MARK}\nRun `wiki operational-pass`.\n", encoding="utf-8")
    assert end().endswith(again) and "--" not in end()
    # In another file, the contents are kept: `--output` writes them there.
    elsewhere = build_operational_pass_page(tmp_path, config, updated_at="2026-01-10", target_path=Path("data/derived/pass.md"))
    assert again not in elsewhere and "`--write`" in elsewhere.splitlines()[-1]


def test_the_other_ways_to_write_the_same_page_refuse_it_too(short, capsys):
    path = PAGES["operational-pass"][0]
    before = short.read(path)
    for words in (["--write", "--format", "json"], ["--output", path], ["--write", "--context", "garden"]):
        assert short.old(wiki_operational_pass, *words) == 1
    assert short.old(wiki_input_stage, "--write", "--if-changed") == 1
    assert short.read(path) == before
    capsys.readouterr()
    assert short.old(wiki_operational_pass, "--output", "data/derived/pass.md") == 0
    assert capsys.readouterr().out == "data/derived/pass.md\n"


def test_the_checks_accept_the_short_texts(short, capsys):
    for path, program, _check in PAGES.values():
        assert short.old(program, "--check") == 0
        assert capsys.readouterr().out == f"{path}: a short text, so there are no contents to compare.\n"
    # The local catalog may be from before the short text, and nobody can write it again.
    catalog = json.loads(short.read(CATALOG))
    short.write(CATALOG, json.dumps({**catalog, "sources": []}))
    assert short.old(wiki_input_stage, "--check") == 0
    report = short.check()
    assert (report["errors"], report["ok"]) == ([], True), short.text
    capsys.readouterr()
    assert short.old(audit, "--check", "--only", "operation_page") == 0
    assert "operations.md" not in capsys.readouterr().out


def test_a_change_in_the_wiki_does_not_make_a_short_text_old(short):
    short.write("memories/sources/seeds.md", short.read("memories/sources/almanac.md").replace("almanac", "seeds"))
    short.add("memories/garden/index.md", "- [Seeds](../sources/seeds.md)\n")
    assert [found["check"] for found in short.check()["errors"] if found["code"] == "generated_old"] == []


def test_a_wiki_may_keep_some_of_the_pages(wiki, capsys):  # noqa: F811
    wiki.add("memories/system/log.md", TOLD)
    shorten(wiki, "source-registry")
    wiki.swap("memories/sources/almanac.md", "title: Source almanac", "title: Seed almanac")
    old = {found["path"] for found in wiki.check()["errors"] if found["code"] == "generated_old"}
    kept = {path for command, (path, _program, _check) in PAGES.items() if command != "source-registry"}
    assert old and old <= kept
    for command, (_path, program, _check) in PAGES.items():
        assert wiki.old(program, "--write") == (command == "source-registry")
    assert [found for found in wiki.check()["errors"] if found["code"] == "generated_old"] == []


@pytest.mark.parametrize("command", PAGES)
@pytest.mark.parametrize(("text", "fields", "code", "said"), [
    ("Ask the gardener.", {}, "short_text_command", "write `python3 scripts/wiki_{name}.py` in the text"),
    (TEXT, {"projection_inputs": []}, "short_text_leftover", "take `projection_inputs` out of the header")])
def test_a_mark_alone_is_not_a_short_text(wiki, command, text, fields, code, said):  # noqa: F811
    path = shorten(wiki, command, text, **fields)
    assert wiki.old(PAGES[command][1], "--check") == 1
    [found] = [found for found in wiki.check()["errors"] if (found["path"], found["check"]) == (path, PAGES[command][2])]
    assert found["code"] == code and said.format(name=command.replace("-", "_")) in found["how"]


@pytest.mark.parametrize("command", PAGES)
def test_the_contents_of_before_with_a_mark_are_not_a_short_text(wiki, command):  # noqa: F811
    path, program, check = PAGES[command]
    contents = wiki.read(path).split("---\n", 2)[2]  # Without the header, which has its own rule.
    shorten(wiki, command)
    assert wiki.old(program, "--check") == 0
    wiki.add(path, contents)
    assert wiki.old(program, "--check") == 1
    [found] = [found for found in wiki.check()["errors"] if (found["path"], found["check"]) == (path, check)]
    assert found["code"] == "short_text_contents"
    lines = wiki.read(path).splitlines()
    assert "wiki-link-role" in lines[found["line"] - 1] and "wiki-link-role" not in "".join(lines[:found["line"] - 1])


@pytest.mark.parametrize("quote", ['"', "'"])
def test_a_name_of_a_field_in_quotes_is_the_same_field(wiki, quote):  # noqa: F811
    path = shorten(wiki, "source-registry", projection_inputs=[])
    wiki.swap(path, "projection_inputs:", f"{quote}projection_inputs{quote}:")
    assert wiki.old(wiki_source_registry, "--check") == 1


def test_the_example_of_the_guide_is_a_short_text(wiki):  # noqa: F811
    path, program, _check = PAGES["source-registry"]
    [example] = re.findall(r"^```markdown\n(.*?)^```$", GUIDE.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    wiki.write(path, example)
    assert MARK in example and wiki.old(program, "--check") == 0


def test_whoever_reads_to_write_one_of_these_pages_finds_the_short_text():
    """In the skills, in the guides and in the pages about the wiki. The plans and the old releases stay as they were."""
    writes = re.compile(r"\bwiki[ _](?:operation.compile|source.registry|input.stage|operational.pass)\b[^\n]*--write")
    folders = (".skills", "docs/references/guides", "memories/system/wiki")
    texts = {path: path.read_text(encoding="utf-8") for folder in folders for path in (KIT / folder).rglob("*.md")}
    asked = {path for path, text in texts.items() if writes.search(text)}
    assert GUIDE.parent / "wiki-viva-v8-downstream-upgrade.md" in asked
    assert sorted(str(path.relative_to(KIT)) for path in asked if "generated-pages.md" not in texts[path]) == []


@pytest.mark.parametrize("text", [
    "`python3 scripts/wiki_{name}.py` ([file](../../scripts/wiki_{name}.py))", "wiki {command} --help"])
def test_the_command_may_have_its_name_or_its_path(wiki, text):  # noqa: F811
    for command, (_path, program, _check) in PAGES.items():
        shorten(wiki, command, text.replace("{name}", command.replace("-", "_")))
        assert wiki.old(program, "--check") == 0


def test_a_proposal_of_the_cockpit_leaves_the_short_text_as_it_is(wiki):  # noqa: F811
    config, moment = load_config(wiki.path), "2026-01-12T05:00:00Z"
    path = shorten(wiki, "operational-pass")
    before = wiki.read(path)
    written = _render_c2(wiki.path, config, list(C2_IDS), moment)
    assert set(written) == {"memories/system/input-stage.md", CATALOG, "memories/operations.md"}
    shorten(wiki, "input-stage")
    shorten(wiki, "operation-compile")
    assert _render_c2(wiki.path, config, list(C2_IDS), moment) == {}
    assert wiki.read(path) == before


# --- The pages past their review date, at the end of the answer ------------------------------------------------------


def _listed(wiki: Wiki, capsys) -> int:  # noqa: F811
    capsys.readouterr()
    assert wiki.old(audit, "--only", "frontmatter,stale_coverage") == 0
    return sum(line.endswith(": stale page") for line in capsys.readouterr().out.splitlines())


@pytest.mark.parametrize(("language", "words"), [
    ("en", "3 page(s) are past their review date; `{lists}` lists them."),
    ("es", "3 página(s) pasaron la fecha de revisión; `{lists}` las lista."),
    ("pt", "3 página(s) passaram da data de revisão; `{lists}` lista quais são.")])
def test_the_end_counts_the_pages_past_their_review_date(short, capsys, language, words):
    short.swap("wiki.config.yaml", "check:\n  run: [wiki, kit]", f"language: {language}\ncheck:\n  run: [wiki]")
    for name in ("garden/beds", "garden/people/ana", "sources/almanac"):
        short.swap(f"memories/{name}.md", "stale_after_days: 9999", "stale_after_days: 1")
    report = short.check()
    assert (report["past_review"], report["ok"]) == (3, True), short.text
    lists = "python3 scripts/wiki_audit.py --only frontmatter,stale_coverage"
    assert words.format(lists=lists) in short.text.splitlines()
    assert _listed(short, capsys) == 3


def test_the_count_is_of_the_whole_wiki_also_when_only_the_change_is_judged(short):
    # One page for each of the two parts of the audit that look at the age.
    for name in ("garden/index", "garden/people/ana"):
        short.swap(f"memories/{name}.md", "stale_after_days: 9999", "stale_after_days: 1")
    short.commit()
    git(short.path, "update-ref", "refs/remotes/origin/main", "HEAD")
    short.add("memories/garden/beds.md", "\nThe south bed has room for two more rows.\n")
    report = short.check("--changed")
    assert NOTES["en"]["unchanged"] in report["not_checked"]
    assert report["past_review"] == 2


def test_the_end_says_nothing_when_no_page_is_past_its_review_date(short, capsys):
    assert short.check()["past_review"] == 0 == _listed(short, capsys)
    assert "review date" not in short.text


@pytest.mark.parametrize(("language", "words"), [
    ("en", "- how many pages are past their review date, because it was not possible to count them"),
    ("es", "- cuántas páginas pasaron la fecha de revisión, porque no fue posible contarlas"),
    ("pt", "- quantas páginas passaram da data de revisão, porque não foi possível contar")])
def test_the_end_says_that_nobody_could_count_them(short, monkeypatch, language, words):
    short.swap("wiki.config.yaml", "check:\n  run: [wiki, kit]", f"language: {language}\ncheck:\n  run: [wiki]")
    short.check()
    assert words not in short.text.splitlines()

    def fails(*_args):
        raise OSError("synthetic failure")
    monkeypatch.setattr(audit, "audit_stale_coverage", fails)
    report = short.check()
    assert (report["past_review"], report["ok"]) == (None, True), short.text
    assert short.text.splitlines().count(words) == 1


def test_a_wiki_that_cannot_be_read_has_no_count(short):
    short.write("wiki.config.yaml", "check: [\n")
    assert short.check()["past_review"] is None
    assert f"- {NOTES['en']['not_counted']}" in short.text.splitlines()
