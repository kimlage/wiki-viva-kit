"""One link to a page is enough for every time that another page names it.

The message always said to link the first time that a name appears, but the check asked for
a link at every time.
"""
from __future__ import annotations

import datetime as dt

import pytest

from test_audit_names_the_problem import git, page, wiki  # noqa: F401 (fixture)
from wiki_core.today_answers import Answered, write_answer

ESCALATE = "audit:\n  mention_links_on_changed: error\n"
PEOPLE = {
    "memories/people/lina.md": page("person-lina", "title: Lina Synthetic", "aliases:", "  - Lina of the kiln")
    .replace("page_type: concept", "page_type: person"),
    "memories/people/otto.md": page("person-otto", "title: Otto Synthetic").replace("page_type: concept", "page_type: person"),
}
NOTE = "memories/system/note.md"
WEB = "https://github.com/example/wiki/blob/main/memories/people/lina.md"


@pytest.fixture
def named(wiki):  # noqa: F811
    """What the check says of a page with this text, in a change of a wiki with two people."""
    wiki.write({**PEOPLE, NOTE: page("system-note")}, ESCALATE)
    git(wiki.path, "remote", "add", "origin", "https://github.com/example/wiki.git")

    def said(body: str, settings: str = "") -> list[str]:
        (wiki.path / "wiki.config.yaml").write_text("paths:\n  memory_root: memories\n" + ESCALATE + settings)
        (wiki.path / NOTE).write_text(page("system-note", body=body))
        start = f"{NOTE}: names known entities without a link: "
        return [error.removeprefix(start) for error in wiki.errors("entity_mention_links") if error.startswith(start)]

    return said


@pytest.mark.parametrize("body", [
    "[Lina Synthetic](../people/lina.md) came.\n\nLina Synthetic went.",
    "Lina Synthetic came.\n\n## Later\n\n- [she](../people/lina.md#notes) went.",  # the link may come after the name
    "Lina of the kiln came. [Lina Synthetic](../people/lina.md) is her name.",  # or have another name of the page
    "Lina Synthetic came with [`her` key](<../people/lina.md> \"Lina\").",
    "Lina Synthetic came. [She][lina] went.\n\n[lina]: ../people/lina.md",
    f"Lina Synthetic came. [She]({WEB}) went.",
    f"Lina Synthetic came. [She]({WEB}?plain=1#notes) went.",
    f"Lina Synthetic came: <{WEB}>.",
    "Lina Synthetic came. <!-- Later. --> [She](../people/lina.md) went.",
])
def test_one_link_to_the_page_is_enough(named, body):
    assert named(body) == []


@pytest.mark.parametrize("body", [
    "Lina Synthetic came.",
    "Lina Synthetic came. [Otto](../people/otto.md) went.",
    "Lina Synthetic came. Write `[Lina](../people/lina.md)`.",  # a link written as code is not one
    "Lina Synthetic came.\n\n```\n[Lina](../people/lina.md)\n```",
    "Lina Synthetic came.\n\n    [Lina](../people/lina.md)",
    "Lina Synthetic came. Write `[Lina](../people/lina.md)\nin a line`.",
    "Lina Synthetic came. <!-- [Lina](../people/lina.md) -->",  # nobody sees it on the page
    "Lina Synthetic came.\n\n<!--\nBefore:\n\n[Lina](../people/lina.md)\n-->\n\nShe went.",
    f"Lina Synthetic came. [She]({WEB.replace('/wiki/', '/other/')}) went.",  # the same path of another wiki
])
def test_a_page_that_never_links_to_the_page_it_names_is_still_told(named, body):
    assert named(body) == ["Lina Synthetic (memories/people/lina.md)"]


def test_only_the_names_without_any_link_are_told(named):
    assert named("Lina Synthetic, Lina of the kiln and Otto Synthetic came. [Lina](../people/lina.md) went.") == [
        "Otto Synthetic (memories/people/otto.md)"]


@pytest.mark.parametrize("words", ["Ask [Lina](../people/lina.md).", f"See {WEB}"])
def test_a_link_in_an_answer_of_the_owner_is_not_a_link_of_the_page(named, words):
    """The desk writes the first one as plain text and the second one as a link. Neither is of who writes the page."""
    answer = write_answer(Answered(at=dt.datetime(2026, 1, 10, 9), text=words), "en")
    assert named(f"- Ask Lina Synthetic.\n  - {answer}") == ["Lina Synthetic (memories/people/lina.md)"]


def test_the_address_where_the_wiki_is_published_is_the_page_too(named):
    body = "Lina Synthetic came. [She](https://pages.example.org/wiki/memories/people/lina.md) went."
    assert named(body) == ["Lina Synthetic (memories/people/lina.md)"]
    assert named(body, "today:\n  link_base: https://pages.example.org/wiki/\n") == []
