"""The list of the day: who enters, in what order, and how it is written."""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import wiki_today
from wiki_core.today import RepositoryFacts, build_today, repository_facts
from wiki_core.today_answers import ANSWER_WORDS
from wiki_core.today_dates import read_deadline
from wiki_core.today_items import read_request_list
from wiki_core.today_text import render_all, render_check, render_item, render_list

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/references/guides/today.md"
FACTS = RepositoryFacts(
    page_base="https://github.com/example/wiki/blob/main", commit="abc1234", commit_at="2026-03-18T06:52:00-05:00",
    local_root="/home/example/wiki",
)
WEB = "https://github.com/example/wiki/blob/main/memories"
NOW = dt.datetime(2026, 3, 18, 7, 0)


class Wiki:
    """A small invented wiki in a temporary folder."""

    def __init__(self, root: Path, language: str = "en", **today) -> None:
        self.root = root
        today = {"timezone": "America/Bogota", "lists": ["memories/home/requests.md"], **today}
        self.write("wiki.config.yaml", "\n".join([
            "repo_id: example", "owner_label: Dana Vega", f"language: {language}", "contexts: home,studio",
            "default_context: home", "paths:", "  memory_root: memories", f"today: {json.dumps(today)}", "",
        ]))
        self.page("home/index.md", "page_type: context_hub\ncontext: home\ntitle: Home — rooms and garden")
        self.page("studio/index.md", "page_type: context_hub\ncontext: studio", "# Clay studio\n")

    def write(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def page(self, path: str, frontmatter: str, body: str = "") -> None:
        self.write(f"memories/{path}", f"---\n{frontmatter}\n---\n\n{body}")

    def requests(self, *lines: str, updated_at: str = "2026-03-18", path: str = "home/requests.md") -> None:
        self.page(path, f"page_type: context_note\ncontext: home\nupdated_at: {updated_at}", "\n".join(lines) + "\n")

    def action(self, name: str, body: str = "", *, context: str = "home", **fields) -> str:
        values = {
            "page_type": "action", "page_id": f"action-{name}", "title": name.replace("-", " ").capitalize(),
            "action_state": "waiting_human", "owner_kind": "human", "owner_ref": "person-dana", "created_at": "2026-03-01",
            "updated_at": "2026-03-17", "priority": "normal", "context": context, "next_action": "", **fields,
        }
        frontmatter = "\n".join(f"{key}: {value}" for key, value in values.items() if value is not None)
        self.page(f"{context}/actions/{name}.md", frontmatter, body)
        return f"action-{name}"

    def source(self, name: str, **fields) -> None:
        values = {"page_type": "source", "page_id": f"source-{name}", "title": name.capitalize(), "platform": "gmail", **fields}
        self.page(f"home/sources/{name}.md", "\n".join(f"{key}: {value}" for key, value in values.items()))

    def today(self, now: dt.datetime = NOW, **options) -> dict:
        return build_today(self.root, now=now, **{"repository": FACTS, **options})


@pytest.fixture
def wiki(tmp_path: Path) -> Wiki:
    made = Wiki(tmp_path)
    made.requests()
    return made


def line(title: str, code: str, when: str = "", more: str = "", since: str = "2026-03-10") -> str:
    return f"- **{when + ' · ' if when else ''}{title}.** {more} `{code}`, since {since}"


def by_code(payload: dict) -> dict[str, dict]:
    return {item["code"]: item for item in payload["items"]}


def codes(payload: dict) -> list[str]:
    return [item["code"] for item in payload["items"]]


def problems(payload: dict) -> list[tuple[str, str]]:
    return [(row["code"], row["path"].rsplit("/", 1)[-1]) for row in payload["warnings"]]


# --- who enters ---------------------------------------------------------------


def test_requests_work_others_and_snoozed_are_told_apart(wiki: Wiki) -> None:
    wiki.requests(line("Open list item", "in-list"))
    wiki.action("asked")
    wiki.action("dated", action_state="open", due_at="2026-03-25")
    wiki.action("mine", action_state="in_progress", waiting_on="person-dana")
    wiki.action("mine-by-name", action_state="in_progress", waiting_on="Dana Vega")
    wiki.action("others", waiting_on="Lee Moss")
    wiki.action("chase", waiting_on="Lee Moss", due_at="2026-03-18")
    wiki.action("later", snoozed_until="2026-03-19")
    wiki.action("back", snoozed_until="2026-03-18")
    wiki.action("undated-work", action_state="open")
    wiki.action("agent-work", action_state="in_progress", owner_kind="agent", owner_ref="agent-kiln", due_at="2026-03-19")
    wiki.action("done", action_state="done")
    wiki.action("dropped", action_state="cancelled")
    payload = wiki.today()

    assert set(codes(payload)[: payload["counts"]["open"]]) == {
        "in-list", "action-asked", "action-dated", "action-mine", "action-mine-by-name", "action-chase", "action-back",
    }
    assert payload["with_others"] == ["action-chase", "action-others"]
    assert payload["snoozed"] == ["action-later"]
    assert [row["page_id"] for row in payload["work"]] == ["action-agent-work", "action-undated-work"]
    assert payload["front"][0] == "action-chase"
    items = by_code(payload)
    assert items["action-others"]["waiting_on"] == "Lee Moss" and items["action-later"]["snoozed_until"] == "2026-03-19"
    assert items["in-list"]["state"] == "waiting_human" and items["in-list"]["kind"] == "list"
    counts = payload["counts"]
    assert (counts["open"], counts["waiting_on_others"], counts["snoozed"], counts["work"]) == (7, 2, 1, 2)
    assert problems(payload) == []


def test_configured_owner_separates_people(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, owner_refs=["person-dana"])
    wiki.requests()
    wiki.page("people/lee.md", "page_type: person\npage_id: person-lee\ncontext: home", "# Lee Moss\n")
    wiki.page("people/dana.md", "page_type: person\npage_id: person-dana\ncontext: home\ntitle: Dana Vega")
    wiki.action("mine", action_state="open", due_at="2026-03-25")
    wiki.action("of-lee", action_state="open", owner_ref="person-lee", due_at="2026-03-25")
    wiki.action("asked-lee", waiting_on="person-lee")
    wiki.action("asked-dana", waiting_on='"[Dana](../../people/dana.md)"')
    payload = wiki.today()
    assert codes(payload) == ["action-mine", "action-asked-dana", "action-asked-lee"]
    assert payload["with_others"] == ["action-asked-lee"]
    assert by_code(payload)["action-asked-lee"]["waiting_on"] == "Lee Moss"
    assert [(row["page_id"], row["owner"]) for row in payload["work"]] == [("action-of-lee", "Lee Moss")]


def test_the_work_says_what_a_blocked_action_waits_for(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, owner_refs=["person-dana"])
    agent = {"owner_kind": "agent", "owner_ref": "agent-kiln"}
    wiki.action("dig", action_state="open", blocker_reason="what held it before", **agent)
    wiki.action("paint", action_state="blocked", blocker_reason="The rain has to stop", blocked_by=["action-dig"], **agent)
    wiki.action("plant", action_state="blocked", blocker_reason="", blocked_by=["action-dig"], **agent)
    wiki.action("prune", action_state="blocked", blocker_reason="", **agent)
    rows = {row["page_id"]: row["depends_on"] for row in wiki.today()["work"]}
    assert rows == {"action-dig": None, "action-paint": "The rain has to stop", "action-plant": "Dig", "action-prune": None}


def test_an_item_says_what_it_holds_up(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, owner_refs=["person-dana"])
    agent = {"owner_kind": "agent", "owner_ref": "agent-kiln"}
    wiki.requests(line("Open list item", "in-list"))
    wiki.action("choose")
    wiki.action("paint", action_state="blocked", blocked_by=["action-choose"], **agent)
    wiki.action("plant", action_state="blocked", blocked_by="memories/home/actions/choose.md", **agent)
    wiki.action("prune", action_state="open", blocked_by=["action-choose"], **agent)  # it goes on
    assert {code: sorted(row["blocks"]) for code, row in by_code(wiki.today()).items()} == {"in-list": [], "action-choose": ["Paint", "Plant"]}


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_work_that_is_due_is_said_in_the_short_list(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language, owner_refs=["person-dana"])
    wiki.requests()
    # A person without a name is the owner; anybody else keeps the work.
    wiki.action("nameless", action_state="open", owner_ref="", due_at="2026-03-18")
    wiki.action("nobody", action_state="open", owner_kind="unassigned", owner_ref="", due_at="2026-03-18")
    wiki.action("agent", action_state="in_progress", owner_kind="agent", owner_ref="agent-kiln", due_at="2026-03-17T10:00:00-05:00")
    wiki.action("later", action_state="open", owner_kind="unassigned", owner_ref="", due_at="2026-03-19")
    payload = wiki.today()
    assert payload["front"] == ["action-nameless"]
    assert [row["page_id"] for row in payload["work"]] == ["action-agent", "action-nobody", "action-later"]
    said = {
        "en": "Work in progress, overdue or due today", "es": "Trabajo en curso que ya venció o vence hoy",
        "pt": "Trabalho em andamento que já venceu ou vence hoje",
    }[language]
    assert f"{said}: [Agent]({WEB}/home/actions/agent.md) · [Nobody]({WEB}/home/actions/nobody.md)." in render_list(payload)
    assert said not in render_all(payload)  # there the work has its own band


@pytest.mark.parametrize(
    ("link_base", "address"),
    [
        ("", "https://github.com/example/wiki/blob/main/memories/home/actions/quote.md"),
        ("", "https://GitHub.com/Example/wiki/blob/main/memories/home/actions/quote.md?plain=1#card"),
        ("https://pages.example.org/wiki/", "https://pages.example.org/wiki/memories/home/actions/quote.md"),
        ("https://pages.example.org/wiki/", "https://github.com/example/wiki/blob/main/memories/home/actions/quote.md"),
    ],
)
def test_the_full_address_of_an_action_is_the_action(tmp_path: Path, link_base: str, address: str) -> None:
    wiki = Wiki(tmp_path, link_base=link_base)
    wiki.requests(line("Ask for a quote", "quote", "2026-03-20", f"[Verify]({address}) ·"))
    wiki.action("quote", due_at="2026-03-20")
    [item] = wiki.today()["items"]
    assert (item["code"], item["kind"], item["action"]["page_id"]) == ("quote", "both", "action-quote")
    assert item["verify"]["url"] == address
    # The same path in another wiki is another page.
    wiki.requests(line("Ask", "quote", "", "[Verify](https://github.com/example/other/blob/main/memories/home/actions/quote.md) ·"))
    assert len(wiki.today()["items"]) == 2


def test_a_list_item_that_points_to_an_action_is_that_action(wiki: Wiki) -> None:
    card = "## Card\n\n- **Question:** Which glaze?\n- **Why now:** The kiln is free.\n- **I would:** take [blue](blue.md).\n"
    wiki.action("glaze", card, context="studio", priority="high", next_action="Pick a colour", due_at="2026-03-20")
    wiki.action("form", due_at="2026-03-24T15:00:00-05:00")
    wiki.action("sign")
    wiki.requests(
        line("Choose the glaze", "glaze", "2026-03-20", "Blue or green. [Verify](../studio/actions/glaze.md#card) ·"),
        line("Send the form", "form", "2026-03-24", "[Resolve](actions/form.md) ·"),
        line("Sign the lease", "action-sign"),
    )
    payload = wiki.today()
    assert codes(payload) == ["glaze", "form", "action-sign"]
    items = by_code(payload)
    assert {item["kind"] for item in payload["items"]} == {"both"}
    assert payload["work"] == [] and problems(payload) == []
    glaze = items["glaze"]
    assert (glaze["title"], glaze["question"], glaze["priority"]) == ("Choose the glaze", "Which glaze?", "high")
    assert glaze["action"]["page_id"] == "action-glaze" and glaze["action"]["next_action"] == "Pick a colour"
    assert (glaze["context"], glaze["context_label"]) == ("studio", "Clay studio")
    # A link of the action page is not read from the folder of the list.
    assert {"label": "blue", "url": f"{WEB}/studio/actions/blue.md"} in glaze["links"]
    # The hour comes from the side that has one.
    assert (items["form"]["due"]["date"], items["form"]["due"]["time"]) == ("2026-03-24", "15:00")


def test_the_earlier_date_counts_when_list_and_action_disagree(wiki: Wiki) -> None:
    wiki.action("early", due_at="2026-03-20")
    wiki.action("late", due_at="2026-03-30")
    wiki.action("second", due_at="2026-03-27")
    wiki.action("undated", due_at="2026-03-21")
    wiki.action("sooner", due_at="2026-03-26T10:00:00-05:00")
    wiki.action("later-that-day", due_at="2026-03-26T18:00:00-05:00")
    wiki.requests(
        line("Early", "early", "2026-03-24", "[Verify](actions/early.md) ·"),
        line("Late", "late", "2026-03-24", "[Verify](actions/late.md) ·"),
        line("Two dates", "second", "2026-03-25 and 2026-03-27", "[Verify](actions/second.md) ·"),
        line("Undated in the list", "undated", "", "[Verify](actions/undated.md) ·"),
        line("Another hour", "sooner", "2026-03-26, 14:00", "[Verify](actions/sooner.md) ·"),
        line("Another hour again", "later", "2026-03-26, 14:00", "[Verify](actions/later-that-day.md) ·"),
    )
    payload = wiki.today()
    assert {code: (item["due"]["date"], item["due"]["time"]) for code, item in by_code(payload).items()} == {
        "early": ("2026-03-20", None), "late": ("2026-03-24", None), "second": ("2026-03-25", None),
        "undated": ("2026-03-21", None), "sooner": ("2026-03-26", "10:00"), "later": ("2026-03-26", "14:00"),
    }
    assert problems(payload) == [("date_mismatch", "requests.md")] * 4
    assert "the list says 2026-03-26 14:00 and the action says 2026-03-26 10:00" in render_check(payload)[0]
    assert all(row["severity"] == "warning" for row in payload["warnings"])


def test_a_closed_action_does_not_hide_an_open_request(wiki: Wiki) -> None:
    wiki.action("sold", action_state="done")
    wiki.requests(line("Sell the wheel", "wheel", "", "[Verify](actions/sold.md) ·"))
    payload = wiki.today()
    assert codes(payload) == ["wheel"] and problems(payload) == [("closed_action", "requests.md")]


# --- order --------------------------------------------------------------------


def test_order_by_band_then_date_hour_priority_age_and_title(wiki: Wiki) -> None:
    wiki.requests(
        line("Undated new", "undated-new", since="2026-03-12"),
        line("Undated old", "undated-old", since="2026-02-01"),
        line("Later", "later", "2026-03-26"),
        line("Seventh day", "week", "2026-03-25"),
        line("Opens on Friday", "opens-friday", "From 2026-03-20 to 2026-04-10"),
        line("Tomorrow late", "tomorrow-late", "2026-03-19, 18:00"),
        line("Tomorrow all day", "tomorrow", "2026-03-19"),
        line("Tomorrow early", "tomorrow-early", "2026-03-19, 9:00"),
        line("Tonight", "tonight", "2026-03-18, 20:00"),
        line("Missed at six", "missed", "2026-03-18, 6:00"),
        line("Last week", "last-week", "2026-03-11"),
        line("Zebra", "zebra", since="2026-03-12"),
    )
    wiki.action("urgent", priority="urgent")
    payload = wiki.today()
    assert codes(payload) == [
        "last-week", "missed", "tonight", "tomorrow-early", "tomorrow-late", "tomorrow", "opens-friday", "week", "later",
        "action-urgent", "undated-old", "undated-new", "zebra",
    ]
    assert [item["due"]["bucket"] for item in payload["items"]] == [
        "overdue", "overdue", "today", "tomorrow", "tomorrow", "tomorrow", "week", "week", "later", *["undated"] * 4,
    ]
    counts = payload["counts"]
    assert (counts["overdue"], counts["due_today"], counts["due_tomorrow"], counts["undated"]) == (2, 1, 3, 4)
    assert payload["undated"] == ["action-urgent", "undated-old", "undated-new", "zebra"]


@pytest.mark.parametrize(
    ("now", "bucket", "label"),
    [
        ("2026-03-18T07:00", "later", "opens on Monday, March 30, until Friday, April 10"),
        ("2026-03-29T07:00", "tomorrow", "opens tomorrow, until Friday, April 10"),
        ("2026-03-30T07:00", "today", "opens today, until Friday, April 10"),
        ("2026-03-31T07:00", "later", "until Friday, April 10"),
        ("2026-04-10T07:00", "today", "until today"),
        ("2026-04-11T07:00", "overdue", "was due yesterday"),
    ],
)
def test_a_range_enters_on_the_day_it_opens(wiki: Wiki, now: str, bucket: str, label: str) -> None:
    wiki.requests(line("Choose the course", "course", "From Monday, March 30, to Friday, April 10"))
    payload = wiki.today(dt.datetime.fromisoformat(now))
    due = payload["items"][0]["due"]
    assert (due["bucket"], due["label"], due["opens"], due["date"]) == (bucket, label, "2026-03-30", "2026-04-10")
    # Opening is not a deadline.
    assert payload["counts"]["due_today"] == (now == "2026-04-10T07:00")
    assert payload["counts"]["opens_today"] == (now == "2026-03-30T07:00")


def test_due_items_beyond_the_limit_are_never_silent(wiki: Wiki) -> None:
    wiki.requests(
        *(line(f"Overdue {number}", f"overdue-{number}", "2026-03-16", since=f"2026-03-0{number}") for number in range(1, 5)),
        line("Today", "due-today", "2026-03-18"), line("Tomorrow", "tomorrow", "2026-03-19"),
        line("Later", "later", "2026-04-20"), line("Undated", "undated"),
    )
    wiki.action("snoozed-due", snoozed_until="2026-03-25", due_at="2026-03-17")
    payload = wiki.today(max_items=3)
    assert payload["front"] == ["overdue-1", "overdue-2", "overdue-3"]
    assert payload["left_out_due"] == ["overdue-4", "due-today"]
    closing = render_list(payload).splitlines()[-1]
    assert closing == (
        "Not in this list: 2 overdue or due today (`overdue-4`, `due-today`), 1 tomorrow, 1 due later, 1 without a date. "
        "Set aside: 1 snoozed. Snoozed, but already due: `action-snoozed-due`. "
        "Content read up to Wednesday, March 18. Answer with the code."
    )
    assert ("snoozed_due", "snoozed-due.md") in problems(payload)


def test_who_is_to_be_chased_today_is_in_front_and_not_set_aside(wiki: Wiki) -> None:
    wiki.action("quote", waiting_on="Lee Moss", due_at="2026-03-18")
    payload = wiki.today()
    assert payload["front"] == payload["with_others"] == ["action-quote"]
    text = render_list(payload)
    assert "waiting on Lee Moss" in text and "Set aside" not in text
    wiki.action("others", waiting_on="Lee Moss")
    assert "Set aside: 1 waiting on someone else." in render_list(wiki.today())


# --- time ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "before", "after"),
    [
        ("en", "today, 20:30", "was due today, 20:30"), ("es", "hoy, 20:30", "venció hoy, 20:30"),
        ("pt", "hoje, 20h30", "venceu hoje, 20h30"),
    ],
)
def test_the_day_is_the_owners_and_not_the_one_of_the_clock(tmp_path: Path, language: str, before: str, after: str) -> None:
    wiki = Wiki(tmp_path, language)
    wiki.requests()
    wiki.action("call", due_at="2026-03-19T01:30:00Z")  # 20:30 of March 18 in Bogota
    late = dt.datetime(2026, 3, 19, 1, 0, tzinfo=dt.timezone.utc)
    payload = wiki.today(late)
    assert (payload["now"], payload["today"]) == ("2026-03-18T20:00:00-05:00", "2026-03-18")
    due = payload["items"][0]["due"]
    assert (due["date"], due["time"], due["bucket"], due["label"]) == ("2026-03-18", "20:30", "today", before)
    # Half an hour later the same instant has passed.
    due = wiki.today(late + dt.timedelta(minutes=31))["items"][0]["due"]
    assert (due["bucket"], due["label"]) == ("overdue", after)


YEAR_END = {
    "en": (
        "- **Today, December 28 · Tell the school.** `school`, since December 27",
        "- **Monday, January 3 · Hang the lamps.** `lamps`, since December 20",
        "- **Tuesday, January 11, 10:30, and Monday, January 17, 16:00 · Go to the classes.** `classes`, since December 14",
    ),
    "es": (
        "- **Hoy, 28/12 · Avisar a la escuela.** `school`, desde 27/12",
        "- **Lunes, 03/01 · Colgar las lámparas.** `lamps`, desde 20/12",
        "- **Martes, 11/01, 10:30, y lunes, 17/01, 16:00 · Ir a las clases.** `classes`, desde 14/12",
    ),
    "pt": (
        "- **Hoje, 28/12 · Avisar a escola.** `school`, desde 27/12",
        "- **Segunda-feira, 03/01 · Pendurar as lâmpadas.** `lamps`, desde 20/12",
        "- **Terça-feira, 11/01, 10h30, e segunda-feira, 17/01, 16h · Ir às aulas.** `classes`, desde 14/12",
    ),
}


@pytest.mark.parametrize(
    ("language", "december", "january", "second_class", "closing"),
    [
        ("en", ["was due yesterday", "Monday, January 3", "Tuesday, January 11, 10:30"],
         ["was due on Tuesday, December 28", "was due yesterday", "Tuesday, January 11, 10:30"],
         "Monday, January 17, 16:00", "The oldest list is from Tuesday, December 28, 14 days ago."),
        ("es", ["venció ayer", "lunes, 03/01", "martes, 11/01, 10:30"],
         ["venció el martes, 28/12", "venció ayer", "martes, 11/01, 10:30"],
         "lunes, 17/01, 16:00", "La lista más antigua es del martes, 28/12, hace 14 días."),
        ("pt", ["venceu ontem", "segunda-feira, 03/01", "terça-feira, 11/01, 10h30"],
         ["venceu na terça-feira, 28/12", "venceu ontem", "terça-feira, 11/01, 10h30"],
         "segunda-feira, 17/01, 16h", "A lista mais antiga é de terça-feira, 28/12, há 14 dias."),
    ],
)
def test_the_year_turns_between_the_page_and_the_run(
    tmp_path: Path, language: str, december: list[str], january: list[str], second_class: str, closing: str
) -> None:
    wiki = Wiki(tmp_path, language)
    wiki.requests(*YEAR_END[language], updated_at="2027-12-28")

    def labels(now: dt.datetime) -> list[str]:
        items = by_code(wiki.today(now))
        return [items[code]["due"]["label"] for code in ("school", "lamps", "classes")]

    assert labels(dt.datetime(2027, 12, 29, 7)) == december
    assert labels(dt.datetime(2028, 1, 4, 7)) == january
    # Between the two classes, the second one counts.
    payload = wiki.today(dt.datetime(2028, 1, 11, 15))
    classes = by_code(payload)["classes"]
    assert classes["due"] == {
        "date": "2028-01-17", "time": "16:00", "opens": None, "dates": ["2028-01-11T10:30", "2028-01-17T16:00"],
        "approximate": False, "raw": YEAR_END[language][2][4:].split(" · ")[0], "label": second_class, "bucket": "week",
        "unreadable": False,
    }
    assert (classes["since"], classes["days_open"]) == ("2027-12-14", 28)
    assert closing in render_list(payload)


def test_unknown_zone_is_a_clear_error(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, timezone="Mars/Olympus")
    with pytest.raises(ValueError, match="today.timezone"):
        wiki.today()


# --- card, text and contract --------------------------------------------------


CARD = """# Paid plan

Three rooms use it.

## Card

- **Question:** Keep the paid plan or go back to the free one?
- **Why now:** It renews on March 20 for $40.
- **Already checked:** 3 of 12 months used. (2026-03-18, 09:10, [usage](../usage.md))
- **I would:** cancel, and export the files first.
- **Answers:**
  - **Cancel.** I export the files.
  - **Decide later.** Comes back on the day you pick. (asks: date)
"""


def test_an_action_with_a_complete_card(wiki: Wiki) -> None:
    code = wiki.action("plan", CARD, due_at="2026-03-20", next_action="Answer the card", resolve_ref="https://example.org/plan")
    payload = wiki.today()
    assert payload["items"] == [{
        "project": "home", "project_id": "home", "code": code, "title": "Plan", "question": "Keep the paid plan or go back to the free one?",
        "why": "It renews on March 20 for $40.", "text": "Answer the card\n\nThree rooms use it.",
        "checked": [{"text": "3 of 12 months used.", "at": "2026-03-18T09:10",
                     "links": [{"label": "usage", "url": f"{WEB}/home/usage.md"}]}],
        "recommendation": "cancel, and export the files first.",
        "answers": [
            {"label": "Cancel", "effect": "I export the files.", "asks": None},
            {"label": "Decide later", "effect": "Comes back on the day you pick.", "asks": "date"},
        ],
        "complete": True, "missing": [], "history": [], "comes_back": None, "after_due": False,
        "mark": payload["items"][0]["mark"],
        "due": {"date": "2026-03-20", "time": None, "opens": None, "dates": [], "approximate": False, "raw": "2026-03-20",
                "label": "Friday, March 20", "bucket": "week", "unreadable": False},
        "written_at": "2026-03-17", "since": "2026-03-01", "days_open": 17, "state": "waiting_human", "priority": "normal", "kind": "action",
        "waiting_on": None, "blocks": [], "snoozed_until": None, "context": "home", "context_label": "Home", "section": None, "group": None,
        "resolve": {"label": "Resolve", "url": "https://example.org/plan", "text": None},
        "verify": {"label": "Verify", "url": f"{WEB}/home/actions/plan.md"},
        "links": [],
        "page": {"path": "memories/home/actions/plan.md", "line": 1, "url": f"{WEB}/home/actions/plan.md"},
        "action": {"page_id": code, "path": "memories/home/actions/plan.md", "state": "waiting_human",
                   "next_action": "Answer the card"},
    }]
    assert payload["counts"]["incomplete"] == 0


def test_an_item_without_a_card_says_what_is_missing(wiki: Wiki) -> None:
    wiki.requests(
        line("Choose the paint", "paint", "", "Two rooms wait. The shop closes on Friday."),
        "  - **I would:** white.", "  - **Answers:** White",
    )
    item = wiki.today()["items"][0]
    assert (item["question"], item["why"]) == ("Choose the paint", "Two rooms wait. The shop closes on Friday.")
    assert not item["complete"] and item["missing"] == ["question", "why", "answers"]


def test_the_contract_has_every_documented_key(wiki: Wiki) -> None:
    payload = wiki.today()
    assert list(payload) == [
        "schema_version", "repo_id", "owner_label", "language", "now", "today", "today_label", "content", "counts", "front",
        "left_out_due", "items", "with_others", "snoozed", "answered", "to_handle", "undated", "work", "sources", "resolved",
        "project_catalog", "areas", "warnings",
    ]
    assert (payload["schema_version"], payload["repo_id"], payload["owner_label"]) == ("wiki_today.v1", "example", "Dana Vega")
    assert payload["content"] == {
        "newest": "2026-03-18", "oldest_list": "2026-03-18", "commit": "abc1234", "commit_at": "2026-03-18T06:52:00-05:00",
        "behind": 0,
    }
    assert json.loads(json.dumps(payload)) == payload


@pytest.mark.parametrize(("language", "one", "many", "clear"), [
    ("en", "1 table row", "2 table rows", "Nothing is waiting"),
    ("es", "1 fila", "2 filas", "Nada te espera"),
    ("pt", "1 linha", "2 linhas", "Nada espera"),
])
def test_unread_tables_warn_without_exposing_rows_or_inventing_items(tmp_path, language, one, many, clear):
    wiki = Wiki(tmp_path, language)
    table = ["| Request | Owner | Due | Status |", "| --- | --- | --- | --- |", "| Private choice | Dana | 2026-03-01 | Open |"]
    wiki.requests(*table, "| | | | |", "", *table, table[-1], "", "~~~", *table, "~~~", "",
                  "| Item | Closed |", "|---|---|", "| Water | 2026-03-17 |")
    day = wiki.today()
    assert not day["items"] and len(day["resolved"]) == 1
    assert [(w["code"], w["line"], w["rows"]) for w in day["warnings"]] == [
        ("unread_table", 7, 1), ("unread_table", 12, 2)]
    status, passed = render_check(day)
    assert passed
    for text in (status, render_list(day), render_all(day)):
        assert clear not in text and "Private choice" not in text
        assert "home/requests.md:7" in text and one in text and many in text


def test_closed_rows_of_the_last_seven_days(wiki: Wiki) -> None:
    wiki.requests(
        "| Code | Item | Closed | Evidence |", "|---|---|---|---|",
        "| `hose` | Hose | 2026-03-17 | [Receipt](receipts/hose.md) |",
        "| `lamp` | Lamp | 2026-03-18 | Seen. |", "| `rug` | Rug | 2026-03-10 | Old. |",
    )
    assert wiki.today()["resolved"] == [
        {"project": None, "project_id": None, "code": "lamp", "title": "Lamp", "closed_at": "2026-03-18", "evidence": "Seen."},
        {"project": None, "project_id": None, "code": "hose", "title": "Hose", "closed_at": "2026-03-17", "evidence": f"[Receipt]({WEB}/home/receipts/hose.md)"},
    ]


# --- links --------------------------------------------------------------------


def test_every_link_becomes_a_full_address(wiki: Wiki) -> None:
    wiki.write("docs/plan.md", "# Plan\n")
    wiki.requests(
        "## In the café",
        line("Links", "links", "", "[a](../studio/mapa%20(2).md) [b](#rules) [c](/docs/plan.md) [d](chat-thread://example/12) "
             "[e](javascript:alert(1)) [f](../../../outside.md) [Resolve](tel:+15550100) ·"),
    )
    def links(mode: str) -> dict[str, str]:
        item = wiki.today(links=mode)["items"][0]
        return {**{link["label"]: link["url"] for link in item["links"]}, "page": item["page"]["url"], "text": item["text"]}

    web = links("web")
    assert web.pop("text").endswith("e [f](/home/example/outside.md)")
    assert web == {
        "a": f"{WEB}/studio/mapa%20%282%29.md", "b": f"{WEB}/home/requests.md#rules",
        "c": "https://github.com/example/wiki/blob/main/docs/plan.md", "d": "chat-thread://example/12",
        "f": "/home/example/outside.md", "page": f"{WEB}/home/requests.md#in-the-caf%C3%A9",
    }
    local = links("local")
    assert "[a](</home/example/wiki/memories/studio/mapa (2).md>)" in local["text"]
    assert (local["a"], local["page"]) == (
        "/home/example/wiki/memories/studio/mapa (2).md", "/home/example/wiki/memories/home/requests.md",
    )
    raw = links("raw")
    assert (raw["a"], raw["b"], raw["page"]) == ("../studio/mapa%20(2).md", "#rules", "memories/home/requests.md")
    # Without a web address, a link still opens: on this disk.
    offline = wiki.today(repository=RepositoryFacts())["items"][0]
    assert offline["page"]["url"] == str(wiki.root.resolve() / "memories/home/requests.md")
    with pytest.raises(ValueError, match="links"):
        wiki.today(links="ftp")


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("https://example.org/form", {"label": "Resolve", "url": "https://example.org/form", "text": None}),
        ('"[Call the shop](tel:+15550100)"', {"label": "Call the shop", "url": "tel:+15550100", "text": None}),
        ('"+1 (555) 010-0123"', {"label": "Resolve", "url": "tel:+15550100123", "text": "+1 (555) 010-0123"}),
        ("02071234567", {"label": "Resolve", "url": "tel:02071234567", "text": "02071234567"}),
        ("+442071234567 # reception", {"label": "Resolve", "url": "tel:+442071234567", "text": "+442071234567"}),
        ("chat-thread://example/12", {"label": "Resolve", "url": "chat-thread://example/12", "text": None}),
        ("../index.md", {"label": "Resolve", "url": f"{WEB}/home/index.md", "text": None}),
        ("memories/home/index.md", {"label": "Resolve", "url": f"{WEB}/home/index.md", "text": None}),
        ("answer here", {"label": "Resolve", "url": None, "text": "answer here"}),
    ],
)
def test_resolve_ref_is_a_link_a_phone_a_conversation_a_page_or_a_text(wiki: Wiki, written: str, expected: dict) -> None:
    wiki.action("form", resolve_ref=written)
    assert wiki.today()["items"][0]["resolve"] == expected


def test_configured_link_base_wins(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, link_base="https://wiki.example.org/")
    wiki.requests(line("Links", "links"))
    assert wiki.today()["items"][0]["page"]["url"] == "https://wiki.example.org/memories/home/requests.md"


@pytest.mark.parametrize(
    ("origin", "base"),
    [
        ("git@github.com:example/wiki.git", "https://github.com/example/wiki/blob/main"),
        ("https://github.com/example/wiki", "https://github.com/example/wiki/blob/main"),
        ("https://user:" + "secret@github.com/example/wiki", ""),
        ("https://git.example.org/example/wiki.git", ""),
        ("/srv/wiki.git", ""),
    ],
)
def test_repository_facts_come_from_git(tmp_path: Path, origin: str, base: str) -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True).stdout.strip()

    assert repository_facts(tmp_path) == RepositoryFacts(local_root=str(tmp_path.resolve()))
    git("init", "-q", "-b", "main")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-q", "--allow-empty", "-m", "first")
    git("remote", "add", "origin", origin)
    facts = repository_facts(tmp_path)
    assert (facts.page_base, facts.commit, facts.behind) == (base, git("rev-parse", "--short", "HEAD"), 0)
    assert dt.datetime.fromisoformat(facts.commit_at).tzinfo is not None


def test_a_folder_behind_the_approved_branch_says_so(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True).stdout.strip()

    wiki = Wiki(tmp_path)
    wiki.requests(line("Paint", "paint"))
    git("init", "-q", "-b", "main")
    git("add", ".")
    for number in range(3):
        git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-q", "--allow-empty", "-m", str(number))
    # The remote branch is read from this disk only: there is no remote to ask.
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("checkout", "-q", "--detach", "HEAD~2")
    assert repository_facts(tmp_path).behind == 2 and repository_facts(tmp_path, "refs/remotes/origin/main").behind == 0
    payload = wiki.today(repository=None)
    assert payload["content"]["behind"] == 2
    assert "2 approved changes are still missing here. Answer with the code." in render_list(payload)
    assert "lacks" not in render_list(wiki.today())


# --- sources ------------------------------------------------------------------


def test_only_a_recorded_reading_counts_as_one(wiki: Wiki) -> None:
    wiki.source("mail", last_ingested_at="2026-03-18", updated_at="2026-03-18")
    wiki.source("calendar", updated_at="2026-03-18")  # edited, never read
    wiki.source("bank", last_ingested_at="2026-03-10", next_refresh_at="2026-03-17")
    wiki.source("photos", last_ingested_at="2026-03-01", refresh_policy="recurring", refresh_cadence_days=7)
    wiki.source("clinic", last_ingested_at="2026-03-17",
                source_lifecycle="{last_attempt_state: needs_auth, last_attempt_at: 2026-03-17, last_sync_success_at: 2026-03-09}")
    wiki.source("notes", last_ingested_at="2026-03-17", source_lifecycle="{last_attempt_state: failed, last_attempt_at: 2026-03-17}")
    sources = {row["page_id"].removeprefix("source-"): row for row in wiki.today()["sources"]}
    assert {name: (row["last_read"], row["days"], row["state"], row["needs"]) for name, row in sources.items()} == {
        "mail": ("2026-03-18", 0, "read", None),
        "calendar": (None, None, "never", "first reading"),
        "bank": ("2026-03-10", 8, "due", "read again"),
        "photos": ("2026-03-01", 17, "due", "read again"),
        "clinic": ("2026-03-09", 9, "blocked", "sign in again"),
        "notes": (None, None, "blocked", "read again, the last attempt failed"),
    }
    assert sources["mail"]["url"] == f"{WEB}/home/sources/mail.md"
    assert wiki.today(with_sources=False)["sources"] == []


def test_a_reading_is_of_the_day_it_was_for_the_owner(wiki: Wiki) -> None:
    """At 21:30 in Bogota it is already the next day in UTC."""
    wiki.source("mail", last_ingested_at="2026-03-19T02:10:00Z")
    wiki.source("photos", source_lifecycle="{last_attempt_state: success, last_sync_success_at: '2026-03-19T02:10:00+00:00'}")
    wiki.source("bank", last_ingested_at="2026-03-18T02:10:00Z", next_refresh_at="2026-03-19T02:00:00Z")
    wiki.source("notes", last_ingested_at="2026-03-18T23:10:00")
    wiki.source("clinic", last_ingested_at="2026-03-19")
    sources = wiki.today(dt.datetime(2026, 3, 18, 21, 30))["sources"]
    assert {row["page_id"].removeprefix("source-"): (row["last_read"], row["days"], row["state"]) for row in sources} == {
        "mail": ("2026-03-18", 0, "read"), "photos": ("2026-03-18", 0, "read"), "bank": ("2026-03-17", 1, "due"),
        "notes": ("2026-03-18", 0, "read"), "clinic": (None, None, "never"),
    }


def test_sources_come_together_by_group(wiki: Wiki) -> None:
    for name, platform in (("mail", "gmail"), ("clone", "repo"), ("agenda", "calendar"), ("code", "repo")):
        wiki.source(name, platform=platform, last_ingested_at="2026-03-18")
    groups = [row["group"] for row in wiki.today()["sources"]]
    assert all(groups) and groups == sorted(groups, key=groups.index) and len(set(groups)) > 1


# --- problems -----------------------------------------------------------------


def test_reading_problems_say_where_and_fail_the_check(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, lists=["memories/home/requests.md", "memories/home/gone.md"])
    wiki.requests(
        "- Renew the key. `key`, since 2026-03-10",
        line("Paint", "paint", "March 32"),
        line("First", "twice"), line("Second", "twice"),
    )
    wiki.action("odd", action_state="sleeping")
    wiki.page("home/actions/broken.md", "page_type: action\ntitle: 'Broken\naction_state: open")
    wiki.action("when", due_at="soon")
    payload = wiki.today()
    assert problems(payload) == [
        ("unreadable_action", "broken.md"), ("unreadable_action", "odd.md"), ("unparsed_date", "when.md"),
        ("missing_list", "gone.md"), ("unparsed_item", "requests.md"), ("unparsed_date", "requests.md"),
        ("duplicate_code", "requests.md"),
    ]
    assert payload["warnings"][4]["line"] == 7
    # Nothing that could be read is lost, and the codes stay unique.
    assert {"paint", "twice", "twice-2", "action-odd", "action-when", "broken"} == set(codes(payload))
    text, passed = render_check(payload)
    assert not passed and "ERROR memories/home/requests.md:7: this line looks like an item" in text
    assert text.splitlines()[-1] == "6 items and 3 active actions read. Errors: 7. Warnings: 0."
    closing = render_list(payload).splitlines()[-1]
    assert "Date to check: `paint`." in closing and "2 lines could not be read and may be missing here." in closing


def test_a_header_that_cannot_be_read_never_stops_the_list_or_hides_its_page(wiki: Wiki) -> None:
    fields = "page_type: action\npage_id: action-{0}\ntitle: {1}\naction_state: open\ndue_at: 2026-03-18\ncontext: home\n"
    folder = "memories/home/actions"
    wiki.requests(line("Paint", "paint", "2026-03-18"))
    wiki.action("impossible-day", action_state="open", due_at="2026-03-18", created_at="2026-11-31")
    wiki.write(f"{folder}/never-closed.md", f"---\n{fields.format('never-closed', 'Never closed')}\n# Never closed\n\nText.\n")
    wiki.write(f"{folder}/late-header.md", f"\n---\n{fields.format('late-header', 'Late header')}---\n\nText.\n")
    wiki.write(f"{folder}/no-header.md", "# No header\n\nCall them.\n")
    wiki.write(f"{folder}/too-deep.md", f"---\n{fields.format('too-deep', 'Too deep')}a: {'[' * 5000}{']' * 5000}\n---\n")
    # A mark at the start of the file changes nothing, and neither do pages about the folder or closed ones.
    wiki.write(f"{folder}/marked.md", f"\ufeff---\n{fields.format('marked', 'Marked')}owner_kind: human\n---\n\nText.\n")
    wiki.write(f"{folder}/index.md", "# Actions\n")
    wiki.write(f"{folder}/README.md", "How to write one.\n")
    wiki.action("closed", action_state="done", created_at="2026-11-31")
    wiki.source("letters", last_ingested_at="2026-02-30")
    payload = wiki.today()

    unread = ["impossible-day", "late-header", "never-closed", "no-header", "too-deep"]
    assert problems(payload) == [
        *(("unreadable_action", f"{name}.md") for name in unread), ("unreadable_page", "letters.md"),
    ]
    items = by_code(payload)
    assert set(items) == {"paint", "action-marked", "no-header", *(f"action-{name}" for name in unread if name != "no-header")}
    # What the broken header still says is kept: its title, its day and its code.
    for name in ("impossible-day", "late-header", "never-closed", "too-deep"):
        item = items[f"action-{name}"]
        assert (item["title"], item["due"]["date"]) == (name.replace("-", " ").capitalize(), "2026-03-18")
    assert (items["no-header"]["title"], items["no-header"]["due"]["bucket"]) == ("No header", "undated")
    assert payload["sources"][0]["state"] == "never"
    text, passed = render_check(payload)
    assert not passed and f"ERROR {folder}/no-header.md:1: the header, the type or the state of this action could not be read" in text


def test_a_page_with_the_state_of_an_action_and_without_its_type_is_said(wiki: Wiki) -> None:
    wiki.action("untyped", page_type=None, due_at="2026-03-18")
    wiki.action("mistyped", page_type="Action", action_state="in_progress", owner_kind="agent")
    wiki.action("over", page_type=None, action_state="done")
    wiki.page("home/actions/notes.md", "page_type: context_note\ncontext: home", "# Notes\n")
    payload = wiki.today()
    assert problems(payload) == [("unreadable_action", "mistyped.md"), ("unreadable_action", "untyped.md")]
    assert payload["front"] == ["action-untyped"] and [row["page_id"] for row in payload["work"]] == ["action-mistyped"]


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_a_list_with_a_broken_header_or_an_open_code_block_says_so(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language)
    since = "since" if language == "en" else "desde"
    item = f"- **2026-03-18 · Paint.** `paint`, {since} 2026-03-10"
    wiki.write("memories/home/requests.md", f"---\nupdated_at: 2026-03-17\ncreated_at: 2026-11-31\n---\n\n{item}\n\n```\n{item}\n")
    payload = wiki.today()
    assert problems(payload) == [("unreadable_list", "requests.md"), ("unclosed_code", "requests.md")]
    assert [row["line"] for row in payload["warnings"]] == [1, 8]
    assert (codes(payload), payload["content"]["oldest_list"]) == (["paint"], "2026-03-17")
    assert {
        "en": "Part of a list could not be read, and requests may be missing here.",
        "es": "No se pudo leer una parte de una lista, y aquí pueden faltar asuntos.",
        "pt": "Uma parte de uma lista não pôde ser lida, e aqui podem faltar itens.",
    }[language] in render_list(payload)
    assert render_check(payload)[1] is False
    wiki.requests(item, updated_at="2026-11-31")
    assert problems(wiki.today()) == [("unreadable_list", "requests.md"), ("missing_updated_at", "requests.md")]


@pytest.mark.parametrize("above", ["\n# Requests\n\nHow it works.\n\n", "## With a date\n", ""])
@pytest.mark.parametrize("rule", ["\n---\n\n## Closed\n", ""], ids=["rule", "no-rule"])
def test_a_list_whose_header_never_closes_keeps_its_requests_and_says_so(wiki: Wiki, above: str, rule: str) -> None:
    listed = f"{line('Pay', 'pay', '2026-03-18')}\n{line('Paint', 'paint')}\n"
    wiki.write("memories/home/requests.md", f"---\npage_type: context_note\nupdated_at: 2026-03-17\n{above}{listed}{rule}")
    payload = wiki.today()
    assert (codes(payload), payload["content"]["oldest_list"]) == (["pay", "paint"], "2026-03-17")
    assert payload["items"][0]["page"]["line"] == 4 + above.count("\n")
    assert problems(payload) == [("unreadable_list", "requests.md")]
    assert "Part of a list could not be read, and requests may be missing here." in render_list(payload)
    assert "the header of this list page could not be read" in render_check(payload)[0]


@pytest.mark.parametrize("marker", ["1. ", "+ "], ids=["number", "plus"])
def test_requests_that_make_a_valid_header_are_still_requests(wiki: Wiki, marker: str) -> None:
    listed = "".join(f"{marker}**{title}: see to it.** `{title.lower()}`, since 2026-03-10\n" for title in ("Lease", "Rent"))
    wiki.write("memories/home/requests.md", f"---\nupdated_at: 2026-03-17\n\n# Requests\n\n{listed}\n---\n\n## Closed\n")
    payload = wiki.today()
    assert [(row["code"], row["page"]["line"]) for row in payload["items"]] == [("lease", 6), ("rent", 7)]
    assert problems(payload) == [("unreadable_list", "requests.md")]
    assert "Part of a list could not be read, and requests may be missing here." in render_list(payload)
    assert render_check(payload)[1] is False


def test_a_day_that_fits_two_years_is_named_in_the_short_list(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, "pt")
    wiki.requests("- **07/10 · Pagar.** `gas`, desde 2027-03-01", updated_at="2028-05-15")
    payload = wiki.today(dt.datetime(2028, 5, 16, 7))
    assert payload["items"][0]["due"]["label"] == "data a conferir: 07/10"
    assert "Data a conferir: `gas`." in render_list(payload)
    assert "esta data serve para dois anos, então escreva o ano: 07/10" in render_check(payload)[0]


def test_a_list_may_live_outside_the_memory_root(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, lists=["desk/requests.md"])
    wiki.write("desk/requests.md", "---\nupdated_at: 2026-03-17\n---\n\n" + line("Paint", "paint", "", "[Verify](plan.md) ·"))
    [item] = wiki.today()["items"]
    assert (item["context"], item["written_at"], item["page"]["line"]) == ("home", "2026-03-17", 5)
    assert item["verify"]["url"] == "https://github.com/example/wiki/blob/main/desk/plan.md"


def test_a_list_page_is_never_read_from_outside_the_wiki(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text(line("Private", "private"), encoding="utf-8")
    wiki = Wiki(tmp_path / "wiki")
    (tmp_path / "wiki/memories/home/requests.md").symlink_to(outside)
    payload = wiki.today()
    assert payload["items"] == [] and problems(payload) == [("missing_list", "requests.md")]


def test_the_check_warns_about_what_is_close_and_not_prepared(wiki: Wiki) -> None:
    wiki.requests(
        line("Near", "near", "2026-03-28"), line("Far", "far", "2026-03-29"), line("Undated", "undated"),
        line("Opening", "opening", "From 2026-03-27 to 2026-05-01"),
    )
    wiki.action("plan", CARD, due_at="2026-03-20")
    wiki.action("late", action_state="open", due_at="2026-03-11")
    text, passed = render_check(wiki.today())
    assert passed
    assert [row.split(": ", 1)[1] for row in text.splitlines()[:-1]] == [
        "the action is still active after its date: Late",
        "Late (was due on Wednesday, March 11). Still to prepare: the question, why now, what I would do, the answers",
        "Opening (opens on Friday, March 27, until Friday, May 1). Still to prepare: the question, why now, what I would do, the answers",
        "Near (Saturday, March 28). Still to prepare: the question, why now, what I would do, the answers",
    ]
    assert text.splitlines()[-1] == "6 items and 2 active actions read without errors. Warnings: 4."


def test_a_resolve_link_keeps_its_own_words_and_one_that_is_not_read_is_advice(wiki: Wiki) -> None:
    wiki.requests(
        line("Read the draft", "draft", "", "[Resolve, on this computer](file:///tmp/draft.html) ·"),
        line("Paint", "paint", "", "[Resolve](https://example.org/paint) ·"),
        line("Violin", "violin", "", "[Resolve by phone](tel:+15550100) ·"),
    )
    payload = wiki.today()
    assert [item["resolve"] and item["resolve"]["label"] for item in payload["items"]] == ["Resolve", "Resolve, on this computer", None]
    assert "[Resolve, on this computer](file:///tmp/draft.html) · " in render_list(payload)
    text, passed = render_check(payload)
    assert passed and text.splitlines()[0] == (
        "WARNING memories/home/requests.md:9: this link starts as Resolve or Verify and is not read as one: Resolve by phone"
    )


def test_an_access_secret_stays_in_its_page(wiki: Wiki) -> None:
    secret = "AKIA" + "ABCDEFGHIJKLMNOP"
    wiki.requests(line("Rotate the key", "rotate", "", f"The old one is {secret}. [Resolve](https://example.org/?k={secret}) ·"))
    wiki.action("work", action_state="open", next_action=f"Remove {secret}")
    payload = wiki.today()
    assert secret not in json.dumps(payload)
    item = payload["items"][0]
    assert item["title"] == "Rotate the key" and item["resolve"]["url"] is None
    assert [row["code"] for row in payload["warnings"]] == ["secret_hidden", "secret_hidden"]


@pytest.mark.parametrize(
    "written",
    [
        "- **Open the map.** See the [map]({0}) first. `map`, since 2026-03-10",
        "- **Open the map.** `map`, since 2026-03-10\n  - **Already checked:** It opens. (today, [map]({0}))",
        "- **Open the map.** [Resolve]({0}) · [Verify]({0}) · `map`, since 2026-03-10",
    ],
    ids=["text", "checked", "resolve"],
)
def test_an_item_is_shown_in_full_without_an_address_that_was_hidden(wiki: Wiki, written: str) -> None:
    secret = "gh" + "p_" + "A1b2" * 9
    wiki.requests(written.format(f"https://maps.example/js?key={secret}"))
    payload = wiki.today()
    assert problems(payload) == [("secret_hidden", "requests.md")]
    text = render_item(payload, "map")
    assert text.startswith("**Open the map**") and "](None" not in text and "]()" not in text
    for written_out in (text, render_list(payload), render_all(payload)):
        assert "A1b2" not in written_out


@pytest.mark.parametrize(
    ("written", "codes"),
    [
        ("- Rotate {0}. `key`, since 2026-03-10", ["unparsed_item"]),
        # The message is cut, and what is left of a secret is still most of it.
        ("- Rotate the key of the storage in the old house: {0}. `key`, since 2026-03-10", ["unparsed_item"]),
        ("- **Rotate {0}.** Soon.", ["missing_code", "secret_hidden"]),
        ("- **Rotate it.** `{0}`, since 2026-03-10", ["missing_code"]),
        ("- **Rotate.** `key`, since {0}", ["unparsed_date"]),
        ("## {0}\n\n- **Rotate.** `key`, since 2026-03-10", ["secret_hidden"]),
        ("| Item | Closed |\n|---|---|\n| {0} | 2026-03-17 |\n| {0} | soon |", ["unparsed_closed"]),
    ],
)
@pytest.mark.parametrize("secret", ["gh" + "p_" + "A1b2" * 9, "AK" + "IA" + "A1B2" * 4], ids=["github", "aws"])
def test_a_warning_or_a_code_never_carries_an_access_secret(
    wiki: Wiki, secret: str, written: str, codes: list[str]
) -> None:
    wiki.requests(written.format(secret))
    payload = wiki.today()
    assert "a1b2a1b2" not in (json.dumps(payload) + render_check(payload)[0]).lower()
    # The line is still pointed at.
    assert sorted(row["code"] for row in payload["warnings"] if row["line"] > 1) == codes


def test_the_title_of_an_action_with_an_access_secret_stays_out_of_its_warning(wiki: Wiki) -> None:
    wiki.action("late", action_state="open", title="Rotate gh" + "p_" + "A1b2" * 9, due_at="2026-03-11")
    text, passed = render_check(wiki.today())
    assert not passed and "A1b2" not in text
    assert "still active after its date: [hidden: looks like an access secret]" in text


# --- writing ------------------------------------------------------------------


SHORT = {
    "en": """**Wednesday, March 18.** 5 open items: 1 overdue, 1 due today, 1 tomorrow.

1. **Send the lease** · was due yesterday
   [Verify](https://example.org/lease) · `lease`
2. **Paid plan** · today, 17:40
   Keep the paid plan or go back to the free one?
   It renews at that time for $40.
   **I would:** cancel first. **Answers:** Cancel · Keep · Decide later
   [Resolve](https://example.org/plan) · [Verify](https://github.com/example/wiki/blob/main/memories/home/plan.md) · `plan`
3. **Take the violin to the workshop** · tomorrow, 09:20 (approximate)
   Two strings are worn.
   Resolve: answer here · [Page](https://github.com/example/wiki/blob/main/memories/home/requests.md) · `violin`

Not in this list: 1 due later, 1 without a date. The oldest list is from Tuesday, March 17, 1 day ago. Answer with the code.
""",
    "es": """**Miércoles, 18 de marzo.** 5 asuntos abiertos: 1 venció, 1 vence hoy, 1 mañana.

1. **Enviar el contrato** · venció ayer
   [Comprobar](https://example.org/lease) · `lease`
2. **Plan de pago** · hoy, 17:40
   ¿Seguir con el plan de pago o volver al gratuito?
   Se renueva a esa hora por 40 dólares.
   **Yo haría:** cancelar antes. **Respuestas:** Cancelar · Seguir · Decidir después
   [Resolver](https://example.org/plan) · [Comprobar](https://github.com/example/wiki/blob/main/memories/home/plan.md) · `plan`
3. **Llevar el violín al taller** · mañana, 9:20 (aproximado)
   Dos cuerdas están gastadas.
   Resolver: responder aquí · [Página](https://github.com/example/wiki/blob/main/memories/home/requests.md) · `violin`

Fuera de esta lista: 1 vence más adelante, 1 sin plazo. La lista más antigua es del martes, 17/03, hace 1 día. Responde con el código.
""",
    "pt": """**Quarta-feira, 18 de março.** 5 itens abertos: 1 venceu, 1 vence hoje, 1 amanhã.

1. **Enviar o contrato** · venceu ontem
   [Conferir](https://example.org/lease) · `lease`
2. **Plano pago** · hoje, 17h40
   Manter o plano pago ou voltar ao grátis?
   Ele renova nessa hora por 40 dólares.
   **Eu faria:** cancelar antes. **Respostas:** Cancelar · Manter · Decidir depois
   [Resolver](https://example.org/plan) · [Conferir](https://github.com/example/wiki/blob/main/memories/home/plan.md) · `plan`
3. **Levar o violino à oficina** · amanhã, 9h20 (aproximado)
   Duas cordas estão gastas.
   Resolver: responder aqui · [Página](https://github.com/example/wiki/blob/main/memories/home/requests.md) · `violin`

Fora desta lista: 1 vence mais adiante, 1 sem prazo. A lista mais antiga é de terça-feira, 17/03, há 1 dia. Responda pelo código.
""",
}
LINES = {
    "en": """- **2026-03-17 · Send the lease.** [Verify](https://example.org/lease) · `lease`, since 2026-03-02
- **2026-03-18, 17:40 · Paid plan.** It renews by itself. [Resolve](https://example.org/plan) · [Verify](plan.md) · `plan`, since 2026-03-10
  - **Question:** Keep the paid plan or go back to the free one?
  - **Why now:** It renews at that time for $40.
  - **I would:** cancel first.
  - **Answers:**
    - **Cancel.** I export the files.
    - **Keep.** Closes the item.
    - **Decide later.** Comes back on the day you pick. (asks: date)
- **2026-03-19, 9:20 (estimated) · Take the violin to the workshop.** Two strings are worn. Resolve: answer here · `violin`, since 2026-03-16
- **2026-04-20 · Paint the gate.** `gate`, since 2026-03-16
- **Boiler noise.** `boiler`, since 2026-01-30""",
    "es": """- **17/03 · Enviar el contrato.** [Verificar](https://example.org/lease) · `lease`, desde 02/03
- **18/03, 17:40 · Plan de pago.** Se renueva solo. [Resolver](https://example.org/plan) · [Verificar](plan.md) · `plan`, desde 10/03
  - **Pregunta:** ¿Seguir con el plan de pago o volver al gratuito?
  - **Por qué ahora:** Se renueva a esa hora por 40 dólares.
  - **Yo haría:** cancelar antes.
  - **Respuestas:**
    - **Cancelar.** Exporto los archivos.
    - **Seguir.** Cierra el asunto.
    - **Decidir después.** Vuelve el día que elijas. (pide: fecha)
- **19/03, 9:20 (estimada) · Llevar el violín al taller.** Dos cuerdas están gastadas. Resolver: responder aquí · `violin`, desde 16/03
- **20/04 · Pintar la puerta.** `gate`, desde 16/03
- **Ruido de la caldera.** `boiler`, desde 30/01""",
    "pt": """- **17/03 · Enviar o contrato.** [Verificar](https://example.org/lease) · `lease`, desde 02/03
- **18/03, 17h40 · Plano pago.** Renova sozinho. [Resolver](https://example.org/plan) · [Verificar](plan.md) · `plan`, desde 10/03
  - **Pergunta:** Manter o plano pago ou voltar ao grátis?
  - **Por que agora:** Ele renova nessa hora por 40 dólares.
  - **Eu faria:** cancelar antes.
  - **Respostas:**
    - **Cancelar.** Exporto os arquivos.
    - **Manter.** Encerra o item.
    - **Decidir depois.** Pergunto de novo na data marcada. (pede: dia)
- **19/03, 9h20 (estimativa) · Levar o violino à oficina.** Duas cordas estão gastas. Resolver: responder aqui · `violin`, desde 16/03
- **20/04 · Pintar o portão.** `gate`, desde 16/03
- **Barulho da caldeira.** `boiler`, desde 30/01""",
}


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_the_short_list_in_every_language(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language, max_items=3)
    wiki.requests(LINES[language], updated_at="2026-03-17")
    text = render_list(wiki.today())
    # Two spaces end every line that goes on inside an item, or a reader would join them.
    assert all(row.endswith("  ") for row, after in zip(text.split("\n"), text.split("\n")[1:]) if after.startswith("   "))
    assert text.replace("  \n", "\n") == SHORT[language]


@pytest.mark.parametrize(
    ("language", "aging", "yesterday", "later"),
    [
        ("en", "The shop opens tomorrow.", "(written yesterday)", "(written on Tuesday, March 17)"),
        ("es", "La tienda abre mañana.", "(escrito ayer)", "(escrito el martes, 17/03)"),
        ("pt", "A loja abre amanhã.", "(escrito ontem)", "(escrito na terça-feira, 17/03)"),
    ],
)
def test_a_text_that_ages_says_when_it_was_written(
    tmp_path: Path, language: str, aging: str, yesterday: str, later: str
) -> None:
    wiki = Wiki(tmp_path, language)
    wiki.requests(line("Paint", "paint", "", aging), line("Violin", "violin", "", "Two strings."), updated_at="2026-03-17")
    for day, note in ((17, ""), (18, f" {yesterday}"), (20, f" {later}")):
        payload = wiki.today(dt.datetime(2026, 3, day, 7))
        assert f"   {aging}{note}  \n" in render_list(payload) and "   Two strings.  \n" in render_list(payload)
        assert f"\n\n{aging}{note}\n\n" in render_item(payload, "paint")
        # The payload keeps the sentence as it was written, and its day apart.
        assert (payload["items"][0]["why"], payload["items"][0]["written_at"]) == (aging, "2026-03-17")


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_every_output_has_links_that_open_and_no_state_code_or_path(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language)
    wiki.requests(LINES[language])
    wiki.action("others", waiting_on="Lee Moss")
    wiki.action("later", snoozed_until="2026-04-19")
    wiki.action("work", action_state="in_progress", next_action="Go on with [the plan](../plan.md)")
    payload = wiki.today()
    everything = render_all(payload)
    outputs = [render_list(payload), everything, *(render_item(payload, code) for code in codes(payload))]
    for text in outputs:
        assert "`[" not in text and "](memories/" not in text and "](../" not in text
        visible = "".join(part.split(")", 1)[-1] for part in text.split("]("))
        assert not any(word in visible for word in ("waiting_human", "in_progress", "memories/", ".md", "{", "None"))
    assert all(f"`{code}`" in everything for code in codes(payload))
    assert everything.count("### ") == 8 - 1  # nothing to do in the band of the next seven days
    assert f"[the plan]({WEB}/home/plan.md)" in everything


def test_one_item_in_full(wiki: Wiki) -> None:
    code = wiki.action("plan", CARD, due_at="2026-03-20", next_action="Answer the card", resolve_ref="answer here")
    payload = wiki.today()
    assert render_item(payload, code) == (
        "**Keep the paid plan or go back to the free one?**  \n"
        "Friday, March 20 · open since Sunday, March 1, 17 days ago\n\n"
        "**Why now:** It renews on March 20 for $40.\n\n"
        f"**Already checked:**\n\n- 3 of 12 months used. (today, 09:10, [usage]({WEB}/home/usage.md))\n\n"
        "**I would:** cancel, and export the files first.\n\n"
        "**Answers:**\n\n- **Cancel.** I export the files.\n"
        "- **Decide later.** Comes back on the day you pick. (asks for a day)\n\n"
        "Answer the card\n\nThree rooms use it.\n\n"
        f"Resolve: answer here · [Verify]({WEB}/home/actions/plan.md) · `{code}`\n"
    )
    assert render_item(payload, "nothing") is None


def test_an_item_is_also_found_by_the_page_id_of_its_action(wiki: Wiki) -> None:
    wiki.requests(
        line("Glaze the bowls", "bowls", "", "[Verify](actions/glaze.md) ·"), line("Paint", "action-paint", "2026-03-18"),
        line("Paint the door", "door", "2026-03-17", "[Verify](actions/paint.md) ·"),
    )
    wiki.action("glaze")
    wiki.action("paint")
    payload = wiki.today()
    assert "**Glaze the bowls**" in render_item(payload, "action-glaze")
    # A code comes first, and it may be the page_id of the action of another item.
    assert "**Paint**" in render_item(payload, "action-paint")
    assert render_item(payload, "action-boat") is None


def test_an_appointment_is_led_by_its_title_until_its_hour(wiki: Wiki) -> None:
    card = "\n  - **Question:** What did the architect say?"
    wiki.requests(
        line("Show the loft to the architect", "visit", "2026-03-18, 9:30") + card,
        line("Measure the loft", "measure", "2026-03-18, 9:30", since="2026-03-11"),
        line("Call the architect", "call", "2026-03-18") + card,
    )

    def written(hour: int, minute: int) -> tuple[list[list[str]], str]:
        payload = wiki.today(dt.datetime(2026, 3, 18, hour, minute))
        assert payload["items"][0]["question"] == "What did the architect say?"  # the payload keeps both, whatever the hour
        rows = re.split(r"^\d\. ", render_list(payload), flags=re.MULTILINE)[1:]
        return [row.split("  \n   ") for row in rows], render_item(payload, "visit")

    before, item = written(9, 29)
    assert before[0][:2] == ["**Show the loft to the architect** · today, 09:30", "What did the architect say?"]
    assert before[1][0] == "**Measure the loft** · today, 09:30" and "Measure the loft" not in before[1][1]
    # Without an hour nothing divides before from after, so the question leads all day.
    assert before[2][0] == "**What did the architect say?** · today" and "Call the architect" not in str(before)
    assert item.startswith("**Show the loft to the architect**  \ntoday, 09:30") and "\n\nWhat did the architect say?\n\n" in item
    after, item = written(9, 30)
    assert after[0][0] == "**What did the architect say?** · today, 09:30" and "Show the loft" not in str(after)
    assert item.startswith("**What did the architect say?**  \n") and item.count("What did the architect say?") == 1


def test_an_empty_day(wiki: Wiki) -> None:
    payload = wiki.today()
    assert render_list(payload) == (
        "**Wednesday, March 18.** Nothing is waiting for you.\n\nContent read up to Wednesday, March 18.\n"
    )
    assert render_check(payload) == ("0 items and 0 active actions read without errors. Warnings: 0.\n", True)


# --- reading only -------------------------------------------------------------


def test_reads_only_what_it_needs_and_writes_nothing(wiki: Wiki, monkeypatch: pytest.MonkeyPatch) -> None:
    wiki.requests(line("Paint", "paint", "", "[Verify](plan.md) ·"))
    wiki.action("asked")
    wiki.action("done", action_state="done")
    wiki.source("mail", last_ingested_at="2026-03-18")
    for number in range(40):
        wiki.page(f"home/notes/note-{number}.md", "page_type: context_note\ncontext: home", "- **2026-03-18 · Not a list.**\n")
    before = {path: path.stat().st_mtime_ns for path in sorted(wiki.root.rglob("*"))}
    opened: list[str] = []
    read_text = Path.read_text

    def counted(self: Path, *args, **kwargs) -> str:
        opened.append(self.name)
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counted)
    payload = wiki.today()
    assert codes(payload) == ["action-asked", "paint"]
    pages = [name for name in opened if name.endswith(".md")]
    assert sorted(pages) == ["asked.md", "done.md", "index.md", "mail.md", "requests.md"]
    assert {path: path.stat().st_mtime_ns for path in sorted(wiki.root.rglob("*"))} == before


# --- the command --------------------------------------------------------------


def run(wiki: Wiki, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = wiki_today.main(["--root", str(wiki.root), "--now", "2026-03-18T07:00", "--links", "raw", *args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_command_outputs_and_exit_codes(wiki: Wiki, capsys: pytest.CaptureFixture[str]) -> None:
    wiki.requests(line("Paint", "paint", "2026-03-18"), line("Violin", "violin"))
    code, out, _err = run(wiki, capsys)
    assert code == 0 and out.startswith("**Wednesday, March 18.** 2 open items: 1 due today.\n")
    code, out, _err = run(wiki, capsys, "--max-items", "1")
    assert code == 0 and "Not in this list: 1 without a date." in out
    code, out, _err = run(wiki, capsys, "--all")
    assert code == 0 and "### Overdue and today (1)" in out and "### Without a date (1)" in out
    code, out, _err = run(wiki, capsys, "--item", "`violin`")
    assert code == 0 and out.startswith("**Violin**")
    assert run(wiki, capsys, "--item", "boat") == (2, "", "No open item has the code boat.\n")
    code, out, _err = run(wiki, capsys, "--json")
    assert code == 0 and json.loads(out)["now"] == "2026-03-18T07:00:00-05:00"
    assert run(wiki, capsys, "--check")[0] == 0
    wiki.requests(line("Paint", "paint"), line("Violin", "paint"))
    assert run(wiki, capsys, "--check")[0] == 1


def test_the_command_reads_a_revision_and_not_the_files(wiki: Wiki, capsys: pytest.CaptureFixture[str]) -> None:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=Example", "-c", "user.email=example@example.org", "-c", "commit.gpgSign=false", *args],
            cwd=wiki.root, check=True, capture_output=True, text=True,
        ).stdout.strip()

    git("init", "--quiet", "--initial-branch=main")
    git("remote", "add", "origin", "https://github.com/example/wiki.git")
    wiki.requests(line("Approved", "approved", "2026-03-18"))
    git("add", ".")
    git("commit", "--quiet", "--message", "approved")
    git("update-ref", "refs/remotes/origin/main", "main")
    git("switch", "--quiet", "--create", "old", "main")
    wiki.requests(line("Half done", "half-done"))
    status = git("status", "--porcelain")

    # --links comes again, because the last one counts.
    code, out, _err = run(wiki, capsys, "--ref", "origin/main", "--links", "web")
    assert code == 0 and "`approved`" in out and "half-done" not in out and "missing here" not in out
    assert "](https://github.com/example/wiki/blob/main/memories/home/requests.md)" in out
    code, out, _err = run(wiki, capsys, "--ref", "origin/main", "--links", "local")
    assert code == 0 and f"]({wiki.root.resolve()}/memories/home/requests.md)" in out  # never the private folder
    assert "`half-done`" in run(wiki, capsys)[1]
    assert (git("status", "--porcelain"), git("branch", "--show-current")) == (status, "old")

    code, out, _err = run(wiki, capsys, "--ref", "origin/main", "--json")
    assert code == 0 and json.loads(out)["content"]["commit"] == git("rev-parse", "--short", "main")
    for name in ("origin/other", ""):
        code, out, err = run(wiki, capsys, "--ref", name)
        assert (code, out) == (2, "") and err.startswith("ERROR: ")


@pytest.mark.parametrize("args", [["--now", "yesterday"], ["--max-items", "0"], ["--links", "ftp"], ["--all", "--json"]])
def test_command_refuses_bad_options(wiki: Wiki, args: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        wiki_today.main(["--root", str(wiki.root), *args])
    assert stopped.value.code == 2


def test_command_explains_a_bad_configuration(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wiki = Wiki(tmp_path, timezone="Mars/Olympus")
    assert run(wiki, capsys) == (2, "", "ERROR: config: unknown today.timezone: 'Mars/Olympus'\n")


def test_a_folder_without_a_wiki_is_an_error_and_not_an_empty_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert wiki_today.main(["--root", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"ERROR: there is no wiki in {tmp_path.resolve()}: memories is not a folder\n"


def test_command_runs_by_its_path(wiki: Wiki) -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts/wiki_today.py"), "--root", str(wiki.root), "--now", "2026-03-18T07:00Z", "--json"],
        capture_output=True, text=True, check=False, cwd=wiki.root,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["now"] == "2026-03-18T02:00:00-05:00"


# --- the guide ----------------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_the_examples_of_the_guide_can_be_read(language: str) -> None:
    blocks = re.findall(rf"^```markdown {language}\n(.*?)^```", GUIDE.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    assert len(blocks) == 1
    found = read_request_list(blocks[0], language=language, page_date=NOW.date())
    assert found.problems == [] and found.closed
    card = next(item.card for item in found.items if item.card.answers)
    assert card.question and card.why and card.checked and card.recommendation and len(card.answers) >= 2
    assert all(item.code and item.since for item in found.items)


@pytest.mark.parametrize(("column", "language"), [(2, "en"), (3, "es"), (4, "pt")])
def test_the_dates_of_the_guide_can_be_read(column: int, language: str) -> None:
    table = GUIDE.read_text(encoding="utf-8").split("| Meaning |")[1].split("\n\n")[0]
    rows = [row.split("|") for row in table.splitlines()[2:]]
    assert len(rows) == 6
    for row in rows:
        for written in re.findall(r"`([^`]+)`", row[column]):
            found = read_deadline(written, language=language, page_date=NOW.date())
            assert found is not None and bool(found.moments) == ("Not known" not in row[1]), written
            assert found.approximate == ("Approximate" in row[1] or written in ("This week", "Esta semana")), written
            assert bool(found.opens) == ("Opens" in row[1]) and (len(found.moments) == 2) == ("Two dates" in row[1])


def test_the_answers_of_the_guide_can_be_read() -> None:
    block = re.search(r"^```markdown\n(.*?)^```", GUIDE.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    found = read_request_list(block[1], language="en", page_date=NOW.date())
    assert found.problems == [] and found.items[0].card.question
    cancel, handled, later = found.items[0].history
    assert cancel.answered.text and handled.handled.links and later.answered.leaves_until
    for words in ANSWER_WORDS.values():
        assert all(f"`{word}`" in GUIDE.read_text(encoding="utf-8") for word in words)


@pytest.mark.parametrize("bad", ["-option", "a b", "a\nb", "a&b", "a;echo", "A", "a" * 122, "", 12])
def test_only_safe_source_ids_can_be_refreshed(wiki: Wiki, bad) -> None:
    from wiki_core.refresh import read_pages

    wiki.source("bad", page_id=json.dumps(bad), refresh_by="agent")
    wiki.source("good", page_id="a.0_-" + "a" * 116, refresh_by="agent")
    payload = wiki.today()
    assert problems(payload) == [("invalid_source_id", "bad.md")]
    assert payload["warnings"][0]["line"] == 3
    pages = read_pages(wiki.root, FACTS, now=NOW)
    assert pages.warnings == payload["warnings"]
    assert list(pages.lines) == [row["page_id"] for row in payload["sources"]] == ["a.0_-" + "a" * 116]


def test_projects_use_the_subject_and_never_the_list_folder(wiki: Wiki) -> None:
    wiki.action("plants", action_state="in_progress", owner_kind="agent")
    wiki.source("mail", context="home")
    wiki.page("studio/kiln/plan.md", "context: studio")
    wiki.requests(line("Gas", "gas", more="[Plan](../studio/kiln/plan.md)"), line("Other", "other"))
    payload = wiki.today()
    assert [row["id"] for row in payload["project_catalog"]] == ["home", "studio"]
    assert by_code(payload)["gas"]["project"] == "studio"
    assert payload["work"][0]["project"] == payload["sources"][0]["project"] == "home"
    with (wiki.root / "wiki.config.yaml").open("a") as stream:
        stream.write("""
work:
  areas: [{id: art, name: Art}]
  projects:
    - {id: pots, area: art, contexts: [studio], paths: [memories/studio]}
    - {id: heat, paths: [memories/studio/kiln], sources: [source-mail]}
    - {id: desk, paths: [memories/home]}
""")
    payload = wiki.today()
    assert payload["areas"] == [{"id": "art", "name": "Art"}]
    assert by_code(payload)["gas"]["project"] == payload["sources"][0]["project"] == "heat"
    assert by_code(payload)["other"]["project"] is None
    assert payload["work"][0]["project"] == "desk"


def test_review_private_area_name_and_conflicting_subjects(wiki: Wiki) -> None:
    secret = "gh" + "p_" + "A1b2" * 9
    with (wiki.root / "wiki.config.yaml").open("a") as stream:
        stream.write(f"""
work:
  areas: [{{id: art, name: "{secret}"}}]
  projects:
    - {{id: pots, contexts: [studio]}}
    - {{id: rooms, contexts: [home]}}
""")
    for links in ("[A](index.md) [B](../studio/index.md)", "[B](../studio/index.md) [A](index.md)"):
        wiki.requests(line("Choose", "choice", more=links))
        day = wiki.today()
        assert secret not in json.dumps(day)
        assert day["items"][0]["project_id"] is None
        assert "projects" not in day
