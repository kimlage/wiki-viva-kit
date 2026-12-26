"""A link to a section of a page is checked against the sections that page has (synthetic pages only)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wiki_core.check_messages import explain  # noqa: E402
from wiki_core.config import WikiConfig  # noqa: E402
from wiki_core.section_anchors import anchors, example_lines, missing, slug  # noqa: E402


@pytest.mark.parametrize("heading, expected", [
    ("Beds and paths", "beds-and-paths"),
    ("Regas de inverno: água à noite", "regas-de-inverno-água-à-noite"),
    ("Spring — the first week", "spring--the-first-week"),
    ("What `wiki check` says (and why)", "what-wiki-check-says-and-why"),
    ("**Bold** and _soft_ and [a link](other.md)", "bold-and-soft-and-a-link"),
    ("snake_case stays", "snake_case-stays"),
    ("2026-12-25, a Friday!", "2026-12-25-a-friday"),
    ("`wiki use <version>`", "wiki-use-version"),
    ("The `_common.py` file", "the-_commonpy-file"),
    ("Beds <!-- omit in toc -->", "beds-"),
    ("Logo ![a leaf](leaf.svg)", "logo-"),
    ("Water &amp; soil", "water--soil"),
])
def test_a_heading_gets_the_anchor_that_github_gives_it(heading: str, expected: str) -> None:
    assert slug(heading) == expected


def test_a_page_has_its_headings_in_order_and_the_ids_of_its_tags() -> None:
    page = (
        "---\ntitle: '# not a heading'\n---\n"
        "# Beds\n\n## Water\n\n## Water\n\n### Water\n\n"
        "Paths\n=====\n\nSeeds\n-----\n\n| a | table |\n|---|---|\n\n***\n\n#hashtag\n\n"
        '<a id="old-name"></a>\n<span name="Kept"></span>\n'
    )
    assert anchors(page) == ({"beds", "water", "paths", "seeds", "old-name", "Kept"}, {"water1", "water2"})


@pytest.mark.parametrize("page", [
    "> ## Retention policy\n", "- ## Retention policy\n", "1. First\n\n    ## Retention policy\n", "> - ## Retention policy ##\n",
    "> Retention policy\n> ===\n",
    # A block that opens beside the mark of its item, or that its quote ends, does not take what comes after it.
    "- ```sh\n  run\n  ```\n\n## Retention policy\n", "> ```\n> run\n\n## Retention policy\n", "    ```\n\n## Retention policy\n",
    # A line of code with the same name comes first: the heading keeps its name.
    "```sh\n# Retention policy\n```\n\n## Retention policy\n",
])
def test_a_right_link_is_never_called_wrong(page: str) -> None:
    assert missing("retention-policy", anchors(page)) == (False, None)


@pytest.mark.parametrize("page, anchor", [
    ("## `wiki use <version>`\n", "wiki-use-version"),
    ("## `--root <folder>` option\n", "--root-folder-option"),
    ("## The `_common.py` file\n", "the-_commonpy-file"),
    ("## `__init__.py`\n", "__init__py"),
    ("## `WIKI_COORDINATION_*`\n", "wiki_coordination_"),
    ("## _private field\n", "_private-field"),
    ("## foo_ bar\n", "foo_-bar"),
    ("<h2>Water</h2>\n", "water"),
    ('<h1 align="center">\n  The <b>garden</b>\n</h1>\n', "the-garden"),
    ("<a name=old></a>\n", "old"),
    ('<a\n  href="#x" id=\'old-one\'></a>\n', "old-one"),
    ("## Beds <!-- omit in toc -->\n", "beds-"),
    ("## Logo ![x](b.svg)\n", "logo-"),
    ("## Beds\n", "top"),
    ("## Beds\n", "user-content-beds"),
    ("## Beds\n", "beds:~:text=soil"),
    ("Text[^1]\n\n[^1]: A note.\n", "user-content-fn-1"),
    ("## Area in m²\n", "area-in-m"),
    ("## ½ cup\n", "-cup"),
    ("## ① First\n", "-first"),
    ("## 👩‍🌾 Beds\n", "-beds"),
    ("## ❤️ Beds\n", "️-beds"),
    ("## 🌱\n", "-"),
    ("## Caf&eacute;\n", "café"),
    ("## x[i][j]\n", "xij"),
    ("The garden\nin winter\n===\n", "the-gardenin-winter"),
    # The same name twice, written in two ways.
    ("## Water\n\n## `Water`\n\n## Water\n", "water-2"),
    ("## Water 1\n\n## Water\n\n## Water\n", "water-1"),
    # Two names with the same letters, and GitHub adds a number only to a name that came before.
    ("## Step 1.1\n\n## Step 1\n\n## Step 1\n", "step-1-1"),
    ("## Day1\n\n## Day\n\n## Day\n", "day-1"),
    ("## [Go](https://a.example/a(b)c) on\n", "go-on"),
    ("## [Foo \\[bar\\]](x.md) on\n", "foo-bar-on"),
    ("## ![a [leaf]](leaf(1).svg) Beds\n", "-beds"),
    ("## Water use[^source]\n\n[^source]: A book.\n", "water-use1"),
    ("Text[^a].\n\n## Second[^b] and[^a]\n\n[^a]: A.\n[^b]: B.\n", "second2-and1"),
    ("## A `[^n]` b\n", "a-n-b"),
    ("## List&lt;T&gt; and Map&lt;K, V&gt;\n", "listt-and-mapk-v"),
    ("## List<T> and Map<K, V>\n", "list-and-mapk-v"),
    ("## x[i][j] of [`a`](b.md)\n", "xij-of-a"),
    ("Text `[^a-z]`[^a].\n\n## Second[^a]\n\n[^a]: A book.\n", "second1"),
    ("```\n[^b]\n```\n\n## First[^a] and [^c]\n\n[^a]: A.\n[^b]: B.\n", "first1-and-c"),
])
def test_a_link_to_a_heading_that_has_more_than_words_is_right(page: str, anchor: str) -> None:
    assert missing(anchor, anchors(page)) == (False, None)


@pytest.mark.parametrize("page, anchor, closest", [
    ("## Spring — the first week\n", "spring-the-first-week", "spring--the-first-week"),
    ("## Winter watering\n", "winterwatering", "winter-watering"),
    ("## Water\n\n## Water\n", "water-7", "water"),
    ("## `wiki use <version>`\n", "wiki-use-versions", "wiki-use-version"),
    ("## Regex `[^a-z]`[^a]\n\n[^a]: A.\n", "regexes-a-z1", "regex-a-z1"),
])
def test_a_wrong_link_is_named_with_the_right_anchor(page: str, anchor: str, closest: str) -> None:
    assert missing(anchor, anchors(page)) == (True, closest)


def test_a_missing_section_comes_with_the_most_similar_one() -> None:
    names = anchors("# Beds\n\n## Winter watering\n\n## Seeds\n")
    assert missing("winter-watering", names) == (False, None)
    assert missing("Winter-Watering", names) == (False, None)
    assert missing("winter%2Dwatering", names) == (False, None)
    assert missing("winter-water", names) == (True, "winter-watering")
    assert missing("compost-heap", names) == (True, None)
    # A link to a line, and an empty anchor, are not sections.
    assert missing("L12-L20", names) == (False, None)
    assert missing("", names) == (False, None)


@pytest.mark.parametrize("page, lines", [
    ("a\n```md\nb\n```\nc\n", {2, 3, 4}),
    ("````md\n```\na\n```\nb\n````\nc\n", {1, 2, 3, 4, 5, 6}),
    ("~~~\n```\n~~~\na\n", {1, 2, 3}),
    ("```code``` a\nb\n", set()),
    ("> ```\n> a\n\nb\n", {1, 2}),
    ("- ```sh\n  a\n  ```\nb\n", {1, 2, 3}),
    ("a\n\n    b\n\n    c\nd\n", {3, 5}),
    ("a\n    b\n", set()),
    ("- a\n\n    b\n\n1. c\n\n    d\n", set()),
    ("- a\n\nb\n\n    c\n", {5}),
    ("    ```\n\na\n", set()),
    ("a <!-- b -->\nc\n<!-- d\ne\nf --> g\nh\n", {4, 5}),
    ("Write `<!--` to open a comment.\na\n\ntext <!-- open\nb\n\\<!-- c\nd\n", set()),
    ("```md\n> ```\na\n    ```\nb\n```\nc\n", {1, 2, 3, 4, 5, 6}),
    ("a[^1]\n\n[^1]: b\n\n    c\n", set()),
    ("- > ```\n  > a\n\nb\n", {1, 2}),
    ("- a\n  ```\n  b\n\nc\n", {2, 3, 4}),
    ("1. a\n\n   ```\n   b\n   ```\n\n   c\n", {3, 4, 5}),
])
def test_the_lines_of_code_and_of_comments_have_examples(page: str, lines: set[int]) -> None:
    assert example_lines(page) == lines


def _load_audit():
    spec = importlib.util.spec_from_file_location("wiki_audit_sections", ROOT / "scripts" / "wiki_audit.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _page(page_type: str, body: str) -> str:
    return f"---\npage_id: synthetic\npage_type: {page_type}\ntitle: Synthetic\n---\n{body}"


def test_the_check_names_the_link_to_a_section_that_is_gone_and_leaves_records_as_written(tmp_path, monkeypatch):
    audit = _load_audit()
    beds, paths, journal, log = ("memories/garden/beds.md", "memories/garden/paths.md",
                                 "memories/garden/journal-2026-12-24.md", "memories/system/log.md")
    pages = {
        paths: _page("context_note", "# Paths\n\n## Winter watering\n\n## Gravel\n"),
        beds: _page("context_note", "# Beds\n\n## Soil\n\n"
                    "See [watering](paths.md#winter-watering) and [the old name](paths.md#winter-water).\n"
                    "Also [gravel](paths.md#Gravel), [soil](#soil), [nothing](#compost) and [a line](paths.md#L3).\n"
                    "And [a file](../../docs/notes.txt#top).\n"
                    "Write `[the old name](#gone)` or:\n\n```md\n[the old name](#gone)\n```\n\n[After it](#lost).\n\n"
                    "    [in code](#gone)\n\nHere <!-- [in a comment](#gone) --> is no link.\n"),
        journal: _page("journal_entry", "# Christmas eve\n\nWe used [the old name](paths.md#winter-water).\n"),
        log: _page("system_log", "# Log\n\n- 2026-12-24: [the old name](../garden/paths.md#winter-water).\n"),
    }
    for rel, text in pages.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/notes.txt").write_text("plain\n", encoding="utf-8")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "link_audit_files", lambda config: sorted(pages))
    errors: list[str] = []
    audit.audit_clickable_local_links(errors, WikiConfig())
    assert errors == [
        f"{beds}:10: markdown link section does not exist: `paths.md#winter-water`; the closest is `#winter-watering`",
        f"{beds}:11: markdown link section does not exist: `#compost`",
        f"{beds}:19: markdown link section does not exist: `#lost`",
    ]

    shown = explain(errors[0], language="en", memory_root="memories", read=lambda path: None)
    assert (shown.path, shown.line, shown.code) == (beds, 10, "section_link_broken")
    assert shown.what == "the link leads to a section that the page does not have: `paths.md#winter-water`"
    assert shown.how.startswith("write `#winter-watering`, the section of that page with the most similar name")
    shown = explain(errors[1], language="pt", memory_root="memories", read=lambda path: None)
    assert shown.what == "o link leva a uma seção que a página não tem: `#compost`"
    assert shown.how.startswith("escreva depois de `#` o nome de uma seção que a página tem")
