"""What is happening: the rule of each state, the payload, the text and what each reader says when it cannot read.

The wiki, the conversations and the proposals are invented.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import wiki_core.work as work
import wiki_core.work_proposals as proposals
from scripts import wiki_work
from wiki_core.config import WikiConfig, load_config
from wiki_core.work_agents import (
    SILENT_AFTER, Agents, Asked, Proposal, Question, Thread, Tree, Unread, brief, in_plain_words, line_for_person, need_of_person, short_title,
)
from wiki_core.work_text import WORK_STRINGS, render_work

NOW = dt.datetime(2026, 3, 18, 15, 0, tzinfo=dt.timezone.utc)
SECRET = "gh" + "p_" + "A1b2" * 9
STRINGS = WORK_STRINGS["en"]


def ago(minutes: float) -> dt.datetime:
    return NOW - dt.timedelta(minutes=minutes)


def _texts(value: Any) -> list[str]:
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [value] if isinstance(value, str) else [text for child in children for text in _texts(child)]


def task(name: str, parent: str = "garden", status: str = "working", sign: float | None = 5, **more: Any) -> Thread:
    return Thread(name, more.pop("title", name.capitalize()), f"agents://{name}", parent, status=status,
                  last_sign_at=None if sign is None else ago(sign), **more)


def state(*threads: Thread) -> tuple[str, str]:
    """The state of the first one."""
    return Tree(threads, NOW, STRINGS).state(threads[0])


# --- the rule ------------------------------------------------------------------


@pytest.mark.parametrize(("threads", "expected"), [
    ([task("a", sign=29)], ("working", "")),
    ([task("a", sign=31)], ("stuck", "")),
    ([task("a", sign=None)], ("stuck", "")),
    ([task("a", sign=5, waits_for="a command")], ("working", "")),
    ([task("a", sign=31, waits_for="a command")], ("waiting", "a command")),
    ([task("a", status="resting", sign=5, waits_for="a command")], ("waiting", "a command")),
    ([task("a", status="resting", sign=500)], ("delivered", "")),
    ([task("a", sign=1, questions=[Question("Blue?", "", None)])], ("waiting", "your answer")),
    ([task("a", status="done")], ("done", "")),
    ([task("a", status="failed")], ("failed", "")),
    # The signs of a task are also those of the ones that it opened.
    ([task("a", sign=200), task("b", "a", sign=3)], ("working", "")),
    ([task("a", status="resting", sign=200), task("b", "a", sign=200), task("c", "b", sign=3)], ("working", "")),
    ([task("a", sign=200), task("b", "a", status="done", ended_at=ago(3), sign=None)], ("working", "")),
    ([task("a", sign=200), task("b", "a", sign=200, waits_for="a command", title="Fire the kiln")], ("waiting", "another task: Fire the kiln")),
    # To wait for one that stopped is to be stopped.
    ([task("a", sign=200), task("b", "a", sign=200)], ("stuck", "")),
    # Two that say to have opened each other.
    ([task("a", "b", sign=200), task("b", "a", sign=200)], ("waiting", "another task: B")),
])
def test_what_a_task_is_doing(threads: list[Thread], expected: tuple[str, str]) -> None:
    assert SILENT_AFTER == dt.timedelta(minutes=30)
    assert state(*threads) == expected


@pytest.mark.parametrize(("status", "tasks", "expected"), [
    ("idle", [], "quiet"), ("working", [], "working"), ("failed", [], "stuck"), ("idle", [task("a", status="done")], "quiet"),
    ("failed", [task("a")], "working"), ("idle", [task("a", sign=99)], "stuck"), ("idle", [task("a", sign=99), task("b")], "working"),
    ("idle", [task("a", sign=99), task("b", status="resting")], "waiting"),
    ("working", [task("a", "b", questions=[Question("Blue?", "", None)]), task("b")], "needs_you"),
])
def test_what_a_project_is_doing(status: str, tasks: list[Thread], expected: str) -> None:
    garden = task("garden", "", status)
    assert Tree([garden, *tasks], NOW, STRINGS).project_state(garden) == expected


@pytest.mark.parametrize(("title", "short"), [
    ("Front 2: the reader of the pumps", "The reader of the pumps"), ("Frente 12 - o leitor", "O leitor"), ("the pumps (owner/garden)", "The pumps"),
    ("The pumps (the four of them)", "The pumps (the four of them)"), ("Pumps 2", "Pumps 2"), ("Pumps: the small ones", "Pumps: the small ones"),
    ("Pumps of the kitchen garden: change all the valves and the hoses", "Pumps of the kitchen garden"),
    ("Six rows of roses for after the winter (red, white and two of them yellow) and a second one of lilies", "Six rows of roses for after the winter"),
    ("word " * 30, "Word word word word word word word word word…"),
])
def test_a_title_says_the_thing_and_not_who_does_it(title: str, short: str) -> None:
    assert short_title(title) == short


def test_the_first_sentences_without_what_only_makes_sense_to_who_works_on_the_files() -> None:
    text = "# Done\n\n```sh\nrm -r x\n```\n\n| a | b |\n|---|---|\n\nI merged the branch. The gate opens again\n- **Now** it closes too.\n\nSee #12."
    assert in_plain_words(text, "-") == "The gate opens again. Now it closes too."
    assert in_plain_words("The commit is `abc`. PR #3 has it.", "-") == ""
    assert brief(text, "-") == "I merged the branch. The gate opens again. Now it closes too. See #12."
    assert brief("a " * 900, "-").endswith("a…") and len(brief("a " * 900, "-")) < 300


def test_no_part_of_a_secret_is_left_by_a_cut() -> None:
    for cut in (brief, in_plain_words):
        assert cut(f"It works now. {'Nothing more to say here. ' * 30}\nThe key: {SECRET}", "-") == "-"
        found = cut("\n".join(["`x`"] * 1499) + f"\nThe key of it is {SECRET}", "-")
        assert SECRET[:8] not in found


def test_a_long_message_in_one_paragraph_keeps_its_start() -> None:
    long = "Change the gate of the garden. Tell me the price of each pot. " + "The pots are blue and heavy. " * 300
    for cut in (brief, in_plain_words):
        for text in (long, "\n\n" + long):
            assert cut(text, "-").startswith("Change the gate of the garden. Tell me the price of each pot.")
        # A secret that the cut leaves in two is not shown, whichever half it is.
        for start in range(5900, 6010, 10):
            found = cut("word " * (start // 5) + SECRET + " word" * 100, "-", 9000)
            assert SECRET[:8] not in found


# --- the payload -------------------------------------------------------------------


def item(code: str, **more: Any) -> dict[str, Any]:
    due = {"date": "2026-03-18", "opens": None, "bucket": "today", "label": "today", **more.pop("due", {})}
    return {"code": code, "title": f"The {code}", "question": f"Pay the {code}?", "why": "It ends today.", "since": "2026-03-10", "waiting_on": None, "blocks": [],
            "page": {"url": f"https://wiki.example/{code}"}, "resolve": {"url": f"https://shop.example/{code}"}, "due": due, **more}


def action(name: str, state: str, **more: Any) -> dict[str, Any]:
    return {"title": name, "state": state, "next_action": "Dig", "url": f"https://wiki.example/{name}", "updated_at": "2026-03-17", "due": None,
            "depends_on": None, "context_label": "Garden", **more}


def today(*items: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"today": "2026-03-18", "items": list(items), "counts": {"open": len(items)}, "with_others": [], "work": [], "resolved": [], "warnings": [], **more}


class Desk:
    """A reader whose three parts are given by the test. A part that is an exception could not be read."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self.config = replace(WikiConfig(), today={**WikiConfig().today, "timezone": "UTC"},
                              work={**WikiConfig().work, "agents": "t3-code", "repositories": ("o/r",)})
        self.wiki: Any = today()
        self.threads: Any = []
        self.pulls: Any = []
        self.missing: list[str] = []
        self.root, self.asked = tmp_path, 0
        monkeypatch.setitem(work.AGENT_READERS, "t3-code", lambda strings, day: self._give(self.threads, Agents(self.threads)))
        monkeypatch.setattr(work, "origin_repository", lambda root: "")
        monkeypatch.setattr(work, "read_proposals", self._proposals)

    @staticmethod
    def _give(part: Any, value: Any) -> Any:
        if isinstance(part, Exception):
            raise part
        return value

    def _proposals(self, names: tuple[str, ...], day: dt.datetime, hidden: str) -> Any:
        self.asked += 1
        return self._give(self.pulls, (self.pulls, self.missing, []))

    def read(self, now: dt.datetime = NOW) -> dict[str, Any]:
        self.reader = work.WorkReader(self.root, lambda: self._give(self.wiki, self.wiki), self.config)
        return self.reader.read(now)


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Desk:
    return Desk(monkeypatch, tmp_path)


def test_the_three_parts_come_together(desk: Desk) -> None:
    link = "https://github.com/o/r/pull/{}".format
    desk.threads = [
        task("garden", "", title="The garden", said="The roses are watered.", said_at=ago(9), seen_at=ago(70), spent=(30.0, True), proposals=[
            Proposal("Hose", link(1), "open", ago(90)), Proposal("Old", link(2), "open", ago(900)), Proposal("Elsewhere", "https://github.com/o/z/pull/3", "open", ago(9))],
             asked=[Asked("The lilies", ago(20)), Asked("The kiln", ago(45), True, "It is hot.", ago(40)), Asked("The roses", ago(80), True, "Done.", ago(70))]),
        task("kiln", since=ago(44), title="Front 1: fire the kiln", model="model-a", steps=(1, 3)),
        task("pots", status="done", since=ago(75), ended_at=ago(30), said="They are blue."),
        task("shed", "", "idle", spent=(10.0, False), sign=400),
        task("roof", "", "done", ended_at=ago(100), title="The roof"),
    ]
    desk.pulls = [Proposal("Hose, longer", link(1), "merged", ago(10)), Proposal("Gate", link(9), "draft", ago(50)), Proposal("Bench", link(8), "merged", ago(60))]
    desk.wiki = today(resolved=[{"title": "Rent", "closed_at": "2026-03-18", "evidence": "[the receipt](https://bank.example/1)"},
                                {"title": "Older", "closed_at": "2026-03-17", "evidence": ""}])
    payload = desk.read()
    assert (payload["schema"], payload["read_at"]) == ("work.v1", "2026-03-18T15:00:00+00:00")
    assert [(row["id"], row["state"], row["reason"]) for row in payload["readers"]] == [("wiki", "ok", ""), ("proposals", "ok", ""), ("agents", "ok", "")]
    garden, shed = payload["projects"]
    assert (garden["id"], garden["state"], garden["spent"], garden["seen_at"]) == ("garden", "working", {"share": 0.75, "complete": True}, "2026-03-18T13:50:00+00:00")
    assert (shed["state"], shed["spent"], shed["tasks"]) == ("quiet", {"share": 0.25, "complete": False}, [])
    assert garden["tasks"][0] == {
        "project": None, "project_id": None,
        "id": "kiln", "title": "Fire the kiln", "full_title": "Front 1: fire the kiln", "link": "agents://kiln", "kind": "agent", "state": "working",
        "since": "2026-03-18T14:16:00+00:00", "last_sign_at": "2026-03-18T14:55:00+00:00", "ended_at": None, "model": "model-a", "waiting_for": None,
        "agents": 1, "steps": {"done": 1, "total": 3}, "said": None,
    }
    assert [(row["text"], row["state"], row["task_ids"]) for row in garden["asked"]] == [
        ("The lilies", "unread", []), ("The kiln", "working", ["kiln"]), ("The roses", "answered", ["pots"])]
    # GitHub knows better than the conversation: one was merged, and one that is not open any more goes away.
    assert [(row["title"], row["state"]) for row in garden["proposals"]] == [("Elsewhere", "open"), ("Hose, longer", "merged")]
    assert [row["title"] for row in payload["proposals"]] == ["Gate", "Bench"]
    assert [(row["title"], row["project"], row["kind"]) for row in payload["done_today"]] == [
        ("Hose, longer", "garden", "proposal"), ("Pots", "garden", "task"), ("Bench", None, "proposal"), ("The roof", None, "conversation"), ("Rent", None, "wiki")]
    assert payload["done_today"][-1]["link"] == "https://bank.example/1"


def test_a_repository_that_answered_with_nothing_also_says_what_was_closed(desk: Desk) -> None:
    def shown() -> list[str]:
        desk.threads = [task("garden", "", proposals=[Proposal("Hose", "https://github.com/O/R/pull/1", "open", ago(90)),
                                                      Proposal("Elsewhere", "https://github.com/o/z/pull/3", "open", ago(9))])]
        return [row["title"] for row in desk.read()["projects"][0]["proposals"]]

    assert shown() == ["Elsewhere"]
    desk.missing = ["o/r"]  # and one that did not answer says nothing
    assert shown() == ["Elsewhere", "Hose"]
    desk.pulls = Unread("proposals_slow")
    assert shown() == ["Elsewhere", "Hose"]


def test_everything_that_waits_for_the_person_with_what_holds_work_first(desk: Desk) -> None:
    desk.wiki = today(
        item("rent"), item("lease", due={"bucket": "overdue", "date": "2026-03-16", "label": "since Monday"}), item("water"),
        item("later", due={"bucket": "week", "date": "2026-03-22", "label": "Sunday"}), item("no-date", due={"bucket": "undated", "date": None, "label": ""}),
        item("tomorrow", due={"bucket": "tomorrow", "date": "2026-03-19", "label": "tomorrow"}),
        item("seeds", due={"bucket": "undated", "date": None, "label": ""}, blocks=["Plant", "Water it"]), item("answered"), counts={"open": 7})
    desk.threads = [task("garden", "", questions=[Question("Can I pay rent now?", "The shop closes.", ago(30), "Rent", ("rent",))]),
                    task("kiln", title="Fire the kiln", questions=[Question("Pay the water?", "", ago(60)), Question("Blue or green?", "", ago(10))])]
    payload = desk.read()
    rows = payload["needs_you"]
    assert [(row["question"], row["project"], row["code"], row["blocks"], row["blocking"]) for row in rows] == [
        ("Pay the water?", "garden", "water", "Fire the kiln", True), ("Can I pay rent now?", "garden", "rent", "Garden", True),
        ("Blue or green?", "garden", None, "Fire the kiln", True), ("Pay the seeds?", None, "seeds", "Plant, Water it", True),
        ("Pay the lease?", None, "lease", None, False), ("Pay the tomorrow?", None, "tomorrow", None, False),
        ("Pay the later?", None, "later", None, False), ("Pay the no-date?", None, "no-date", None, False)]
    assert payload["needs_you_counts"] == {"blocking": 4, "other": 4} and payload["desk_due"] == 4
    assert rows[1]["short"] == "Rent" and rows[1]["due_date"] == "2026-03-18" and rows[1]["open"] == "https://shop.example/rent"
    assert rows[4] == {
        "project_id": None, "maybe_answered": None, "earlier": [],
        "question": "Pay the lease?", "short": "The lease", "why": "It ends today.", "link": "https://wiki.example/lease", "since": "2026-03-10", "project": None,
        "blocks": None, "blocking": False, "code": "lease", "due": "since Monday", "due_date": "2026-03-16", "open": "https://shop.example/lease"}


def test_a_question_that_only_has_the_word_of_a_code_is_another_question(desk: Desk) -> None:
    desk.wiki = today(item("visa", question="Did you pay the visa fee?"), item("gate", title="Open the gate", question="Today or on Friday?"))
    desk.threads = [task("garden", "", questions=[Question("Should the visa photo be blue?", "", ago(30)), Question("Open the gate", "", ago(20))])]
    assert [(row["question"], row["code"]) for row in desk.read()["needs_you"]] == [
        ("Should the visa photo be blue?", None), ("Open the gate", None), ("Did you pay the visa fee?", "visa"), ("Today or on Friday?", "gate")]


def test_one_question_takes_the_place_of_one_item_only(desk: Desk) -> None:
    desk.wiki = today(item("rent"), item("water"), item("gate", question="Open the gate."))
    desk.threads = [task("garden", "", questions=[Question("Can I pay rent and water?", "", ago(30), codes=("rent", "water")), Question("Open the gate", "", ago(9))])]
    assert [(row["question"], row["code"]) for row in desk.read()["needs_you"]] == [
        ("Can I pay rent and water?", "rent"), ("Open the gate", "gate"), ("Pay the water?", "water")]


def test_a_word_between_backticks_that_is_not_in_the_list_joins_nothing(desk: Desk) -> None:
    desk.wiki = today(item("rent"))
    desk.threads = [task("garden", "", questions=[need_of_person("I need you to: approve the release of `main`", "I need you to:", "-", ago(30))]),
                    task("shop", "", questions=[need_of_person("I need you to: say which colour `main` has", "I need you to:", "-", ago(20))])]
    payload = desk.read()
    assert [row["question"] for row in payload["needs_you"]] == ["Approve the release of main", "Say which colour main has", "Pay the rent?"]
    assert payload["counts"]["total"] == 3 and "Say which colour main has" in render_work(payload)


def test_two_things_that_were_resolved_with_the_same_receipt_are_two(desk: Desk) -> None:
    receipt = "https://github.com/o/r/pull/1"
    desk.wiki = today(resolved=[{"title": name, "closed_at": "2026-03-18", "evidence": f"[the receipt]({receipt})"} for name in ("Rent", "Water")])
    desk.threads = [task(name, "", proposals=[Proposal("Hose", receipt, "open", ago(90))]) for name in ("garden", "shed")]
    desk.pulls = [Proposal("Hose", receipt, "merged", ago(10))]
    assert [(row["title"], row["kind"]) for row in desk.read()["done_today"]] == [("Hose", "proposal"), ("Rent", "wiki"), ("Water", "wiki")]


def test_what_the_text_has_no_place_for_is_counted(desk: Desk) -> None:
    desk.wiki = today(work=[action(f"Bed {index}", "open") for index in range(30)])
    desk.threads = [task(f"plot-{index}", "", "idle") for index in range(25)]
    payload = desk.read()
    text = render_work(payload)
    assert len(payload["next"]) == 30 and "[Bed 2]" in text and "[Bed 3]" not in text and "\n- and 27 more\n" in text
    assert "Plot-19, and 5 more." in text and "Plot-20" not in text


def test_the_text_has_all_that_holds_work_and_only_the_first_of_the_others(desk: Desk) -> None:
    desk.wiki = today(*(item(f"bill-{index}") for index in range(12)))
    text = render_work(desk.read())
    assert "**Waiting for you: 12**" in text and "bill-7" in text and "bill-8" not in text and "- and 4 more in the list of the day" in text
    desk.threads = [task("garden", "", questions=[Question(f"Colour {index}?", "", ago(index)) for index in range(9)])]
    text = render_work(desk.read())
    assert "**Waiting for you: 21, and work is stopped for 9**" in text and "Colour 8?" in text and "bill-0" not in text and "and 12 more" in text
    desk.wiki = ValueError()
    assert desk.read()["desk_due"] is None


def test_a_task_that_ended_is_told_by_the_line_of_its_agent(desk: Desk) -> None:
    desk.threads = [
        task("garden", "", line="The roses are in"), task("roof", "", "done", title="Front 9: the roof", line="It does not leak any more", ended_at=ago(9)),
        task("pots", status="done", ended_at=ago(30), title="Front 2: pots", line="Six blue pots"), task("vase", status="done", ended_at=ago(31)),
        task("shed", status="resting", title="Front 3: shed", line="The door closes"), task("kiln", title="Front 4: kiln", line="Something of before")]
    payload = desk.read()
    assert [(row["title"], row["full_title"]) for row in payload["projects"][0]["tasks"]] == [
        ("Kiln", "Front 4: kiln"), ("The door closes", "Front 3: shed"), ("Six blue pots", "Front 2: pots"), ("Vase", "Vase")]
    assert payload["projects"][0]["said"] == "The roses are in"
    assert [row["title"] for row in payload["done_today"]] == ["It does not leak any more", "Six blue pots", "Vase"]


@pytest.mark.parametrize(("text", "line"), [
    ("All done.\n\nFor you: The gate opens again.", "The gate opens again"), ("Done.\n**For you:** The `gate` opens\nPR https://x.example/1, head abc", "The gate opens"),
    ("- for you: the gate", "The gate"), ("For you: one\nFor you: two", "Two"), ("> **For you**: the gate", "The gate"),
    ("For you: the gate\n" + "More.\n" * 5, ""), ("This is for you: the gate", ""), ("For you: nothing for now.", ""), ("For you:", ""), ("For you: …", ""),
    (f"For you: use {SECRET}", "-"), ("For you: " + "word " * 40, "W" + ("word " * 16).strip()[1:] + "…"),
])
def test_the_line_for_the_person(text: str, line: str) -> None:
    found, rest = line_for_person(text, "For you:", "-")
    assert found == line and (rest == text) == (not line) and (not line or line.casefold() not in rest.casefold())


@pytest.mark.parametrize("text", ["nothing", "None.", "nothing for now.", "nothing right now", "nada", "nada por enquanto.", "nada agora…", "nada más"])
def test_an_agent_that_needs_nothing_does_not_ask(text: str) -> None:
    assert need_of_person(f"Done.\nI need you to: {text}", "I need you to:", "-", None) is None


@pytest.mark.parametrize("text", [
    "nothing works here", "nothing works without the key: send it", "none of the pots came, choose others", "nada funciona hoje", "nada feito: escolha outro dia",
    "nothing, but please approve the access in the browser", "none; you have to log in to GitHub first", "nada. Preciso que você aprove o pagamento",
    "none, choose one of the two", "nada, mas escolha a cor", "nothing yet, answer the email from the bank",
])
def test_what_only_begins_with_nothing_is_still_asked(text: str) -> None:
    found = need_of_person(f"Done.\nI need you to: {text}", "I need you to:", "-", None)
    assert found and found.text.casefold() == text.casefold()


def test_the_wiki_chooses_how_the_lines_begin(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[dict[str, Any]] = []
    monkeypatch.setitem(work.AGENT_READERS, "t3-code", lambda strings, day: given.append(strings) or Agents([]))
    desk.read()
    desk.config = replace(desk.config, work={**desk.config.work, "ready_line": "For Dana:"})
    desk.read()
    assert [(row["ready_line"], row["needs_line"]) for row in given] == [("For you:", "I need you to:"), ("For Dana:", "I need you to:")]


def test_what_comes_next_and_what_it_depends_on(desk: Desk) -> None:
    desk.wiki = today(item("quote", waiting_on="Dana", due={"date": "2026-03-19", "bucket": "tomorrow"}), with_others=["quote"], counts={"open": 0}, work=[
        action("Dig", "in_progress"), action("Paint", "open"), action("Plant", "blocked", depends_on="the rain"), action("Prune", "open", due="2026-04-01")])
    payload = desk.read()
    assert [(row["title"], row["depends_on"], row["waits_on"]) for row in payload["next"]] == [
        ("The quote", "Dana", "person"), ("Prune", None, "date"), ("Paint", None, "agent"), ("Plant", "the rain", "work")]
    assert payload["under_way"] == [{"title": "Dig", "next_step": "Dig", "link": "https://wiki.example/Dig", "updated_at": "2026-03-17", "area": "Garden", "project": None, "project_id": None}]


# --- when something cannot be read -----------------------------------------------------


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_each_part_fails_alone_and_is_never_shown_as_nothing(desk: Desk, language: str) -> None:
    desk.config = replace(desk.config, language=language)
    strings = WORK_STRINGS[language]
    text = render_work(desk.read())
    assert strings["needs_nothing"] in text and strings["nothing_under_way"] in text and strings["ready_nothing"] in text and strings["unread"] not in text
    parts = {"wiki": ("wiki", ValueError("a page")), "agents": ("threads", Unread("agents_slow")), "proposals": ("pulls", Unread("proposals_login"))}
    for name, (part, error) in parts.items():
        before = getattr(desk, part)
        setattr(desk, part, error)
        payload = desk.read()
        states = {row["id"]: row["state"] for row in payload["readers"]}
        assert states == {**dict.fromkeys(parts, "ok"), name: "unread"}
        reader = next(row for row in payload["readers"] if row["id"] == name)
        text = render_work(payload)
        assert reader["reason"] and reader["read_at"] and f"{strings['readers'][name]}" in text and reader["reason"] in text
        assert strings["ready_nothing"] not in text
        assert (strings["needs_nothing"] in text) == (name == "proposals") and (strings["nothing_under_way"] in text) == (name != "agents")
        setattr(desk, part, before)


def test_an_error_never_brings_a_piece_of_a_conversation(desk: Desk) -> None:
    desk.threads = desk.pulls = desk.wiki = KeyError("a private sentence")
    payload = desk.read()
    assert [row["state"] for row in payload["readers"]] == ["unread"] * 3
    assert "private" not in json.dumps(payload) + render_work(payload)


def test_a_part_that_is_off_and_a_page_that_is_broken(desk: Desk) -> None:
    desk.config = replace(desk.config, work={**WikiConfig().work, "proposals": "off"})
    desk.wiki = today(warnings=[{"severity": "error"}, {"severity": "warning"}])
    payload = desk.read()
    assert [row["state"] for row in payload["readers"]] == ["partial", "off", "off"] and desk.asked == 0
    text = render_work(payload)
    assert STRINGS["reasons"]["wiki_broken_one"] in text and STRINGS["reasons"]["agents_off"] in text and STRINGS["readers"]["proposals"] not in text
    desk.config = replace(desk.config, work={**desk.config.work, "proposals": "github"})
    assert desk.read()["readers"][1]["reason"] == STRINGS["reasons"]["proposals_nowhere"]


def test_a_secret_in_a_title_does_not_leave(desk: Desk) -> None:
    desk.threads = [task("garden", "", title=f"Use {SECRET}"), task("kiln", title=f"Try {SECRET}", sign=99, waits_for=f"a command: {SECRET}", model=SECRET)]
    payload = desk.read()
    assert SECRET not in json.dumps(payload) and payload["projects"][0]["tasks"][0]["waiting_for"] == STRINGS["hidden"]


# The start of a new screen, a colour, a letter that takes the place of the one before it, a line written over another,
# a bell, an empty character, and the same orders in one character.
ORDERS = "\x1bc\x1b[31m\x08\r\x07\x00\x7f\x9b2J\x90\x85"
CONTROL = {chr(code) for code in [*range(32), *range(127, 160)]} - {"\n"}


def given(name: str) -> str:
    return f"{name} \x1b[1mone{ORDERS}, two\x08\x08\x08"


def test_no_text_from_outside_gives_orders_to_the_terminal(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    desk.wiki = today(item("rent", title=given("Rent"), question=given("Pay it")), work=[action(given("Plant"), "blocked", depends_on=given("Rain"))])
    desk.threads = [
        task("garden", "", title=given("Garden"), said=given("Said"), proposals=[Proposal(given("Hose"), "https://github.com/o/z/pull/1", "merged", ago(9))],
             asked=[Asked(given("Asked"), ago(20), True, given("Answer"), ago(10))], questions=[Question(given("Question"), given("Why"), ago(5), given("Short"))]),
        task("kiln", title=given("Kiln"), model=given("Model"), waits_for=given("Command"), sign=99, said=given("Said")),
        task("pots", status="done", ended_at=ago(3), line=given("Line")), task("shed", "", "done", ended_at=ago(3), line=given("Shed"))]
    gh(monkeypatch, {"data": {"r0": {"open": {"nodes": [pull(2, isDraft=False, updatedAt="2026-03-18T10:00:00Z", title=given("Gate"))]},
                                     "merged": {"nodes": [pull(3, mergedAt="2026-03-18T10:00:00Z", title=given("Bench"))]}}}})
    monkeypatch.setattr(work, "read_proposals", proposals.read_proposals)
    payload = desk.read()
    assert [row["state"] for row in payload["readers"]] == ["ok"] * 3
    text = render_work(payload)
    for name in ("Garden", "Question", "Hose", "Kiln", "Command", "Bench", "Shed", "Plant", "Rain", "Pay it"):
        assert f"{name} one" in text, name
    assert not CONTROL & set(text)
    of_agents = [payload["projects"], payload["done_today"], payload["proposals"], payload["needs_you"][0]]
    assert not (CONTROL | {"\n"}) & set("".join(_texts(of_agents)))


def test_a_control_character_does_not_hide_a_secret_from_who_looks_for_it(desk: Desk) -> None:
    broken = f"{SECRET[:9]}\x1b[0m\x08{SECRET[9:]}"
    for cut in (brief, in_plain_words):
        assert cut(f"It works now. The key is {broken} and nothing else.", "-") == "-"
    assert line_for_person(f"For you: use {broken}", "For you:", "-")[0] == "-"
    desk.threads = [task("garden", "", title=f"Use {broken}")]
    assert desk.read()["projects"][0]["title"] == STRINGS["hidden"]


@pytest.mark.parametrize("pulls", [[], Unread("proposals_slow"), OSError()])
def test_a_service_asks_github_once_a_minute(desk: Desk, monkeypatch: pytest.MonkeyPatch, pulls: Any) -> None:
    clock, desk.pulls = [100.0], pulls
    monkeypatch.setattr(work.time, "monotonic", lambda: clock[0])
    desk.read()
    desk.reader.read(NOW + dt.timedelta(seconds=30))
    assert desk.asked == 1
    clock[0] += work.KEEP_PROPOSALS
    payload = desk.reader.read(NOW + dt.timedelta(seconds=90))
    assert desk.asked == 2 and payload["readers"][1]["read_at"] == "2026-03-18T15:01:30+00:00"
    desk.reader.read(NOW + dt.timedelta(days=1))
    assert desk.asked == 3  # of another day


# --- the text --------------------------------------------------------------------------


def test_the_text_is_short_and_says_what_stopped(desk: Desk) -> None:
    desk.wiki = today(item("rent"), work=[action("Plant", "blocked", depends_on="the rain"), action("Dig", "in_progress")])
    desk.threads = [task("garden", "", title="The garden"), *(task(f"bed-{index}", since=ago(index)) for index in range(6)),
                    task("kiln", sign=95), task("oven", status="failed", ended_at=ago(60 * 20)), task("wall", sign=95, since=ago(99), waits_for="a command: Dry it"),
                    task("shed", "", "idle", title="The shed"), *(task(f"pot-{index}", status="done", ended_at=ago(index)) for index in range(9))]
    assert render_work(desk.read()) == """\
**Wednesday, March 18, 15:00: what is happening**

**Waiting for you: 1**

- [Pay the rent?](https://wiki.example/rent), today

**Being done**

- **[The garden](agents://garden)**: 6 working, 1 waiting, 1 stopped, 1 failed
  - [Bed-0](agents://bed-0), since 15:00
  - [Bed-1](agents://bed-1), since 14:59
  - [Bed-2](agents://bed-2), since 14:58
  - [Bed-3](agents://bed-3), since 14:57
  - and 3 more tasks

With nothing going on: The shed.

In progress in the wiki, by its own pages: [Dig](https://wiki.example/Dig).

**Stopped**

- [Kiln](agents://kiln), no sign since 13:25, The garden
- [Oven](agents://oven), failed, yesterday, 19:00, The garden

**Ready today: 9**

- [Pot-0](agents://pot-0), 15:00, The garden
- [Pot-1](agents://pot-1), 14:59, The garden
- [Pot-2](agents://pot-2), 14:58, The garden
- [Pot-3](agents://pot-3), 14:57, The garden
- [Pot-4](agents://pot-4), 14:56, The garden
- [Pot-5](agents://pot-5), 14:55, The garden
- and 3 more

**What comes next**

- [Plant](https://wiki.example/Plant), depends on the rain
"""


# --- the proposals ----------------------------------------------------------------------


def gh(monkeypatch: pytest.MonkeyPatch, stdout: Any = "", code: int = 0, error: Exception | None = None) -> list[list[str]]:
    asked: list[list[str]] = []

    def run(argv: list[str], **options: Any) -> SimpleNamespace:
        asked.append(argv)
        if error:
            raise error
        return SimpleNamespace(returncode=code, stdout=stdout if isinstance(stdout, str) else json.dumps(stdout), stderr=SECRET)

    monkeypatch.setattr(proposals.shutil, "which", lambda name, path=None: "/bin/gh")
    monkeypatch.setattr(proposals.subprocess, "run", run)
    return asked


def pull(number: int, **more: Any) -> dict[str, Any]:
    return {"title": f"P{number}", "url": f"https://github.com/o/r/pull/{number}", **more}


def test_one_question_takes_the_proposals_of_all_the_repositories(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = gh(monkeypatch, code=1, stdout={"data": {"r1": None, "r0": {
        "open": {"nodes": [pull(1, isDraft=False, updatedAt="2026-03-01T10:00:00Z"), pull(2, isDraft=True, updatedAt="2026-03-18T10:00:00Z")]},
        "merged": {"nodes": [pull(3, mergedAt="2026-03-18T01:00:00Z"), pull(4, mergedAt="2026-03-17T23:00:00Z"), {**pull(5, mergedAt="2026-03-18T02:00:00Z"), "title": SECRET}]}}}})
    found, missing, cut = proposals.read_proposals(["o/r", "o/gone"], NOW.replace(hour=0), "-")
    assert [(row.title, row.state) for row in found] == [("P1", "open"), ("P2", "draft"), ("P3", "merged"), ("-", "merged")]
    assert (missing, cut) == (["o/gone"], [])
    assert len(asked) == 1 and asked[0][1:3] == ["api", "graphql"] and "mutation" not in asked[0][-1]


@pytest.mark.parametrize("address", ["https://github.com/o/r/issues/8", "https://example.org/o/r/pull/8", "javascript:1", f"https://github.com/o/{SECRET}/pull/8", None],
                         ids=["an issue", "elsewhere", "a script", "a secret", "nothing"])
def test_only_the_address_of_a_proposal_is_one(monkeypatch: pytest.MonkeyPatch, address: Any) -> None:
    gh(monkeypatch, {"data": {"r0": {"open": {"nodes": [{**pull(1, isDraft=False, updatedAt="2026-03-18T10:00:00Z"), "url": address}]}, "merged": {"nodes": []}}}})
    assert proposals.read_proposals(["o/r"], NOW, "-")[0] == []


def test_a_repository_with_more_than_what_is_read_says_so(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    now, before = "2026-03-18T10:00:00Z", "2026-03-17T10:00:00Z"
    opened = [pull(index, isDraft=False, updatedAt=before) for index in range(1, 51)]
    merged = [pull(index, mergedAt=now, updatedAt=now) for index in range(100, 150)]

    def read(opened: list[dict[str, Any]], total: int, merged: list[dict[str, Any]]) -> dict[str, Any]:
        gh(monkeypatch, {"data": {"r0": {"open": {"totalCount": total, "nodes": opened}, "merged": {"nodes": merged}}}})
        return desk.read()["readers"][1]

    monkeypatch.setattr(work, "read_proposals", proposals.read_proposals)
    assert read(opened, 50, merged[:49])["state"] == "ok"
    assert read(opened, 50, [*merged[:49], pull(200, mergedAt=before, updatedAt=before)])["state"] == "ok"
    for reader in (read(opened, 51, []), read([], 0, merged)):
        assert reader["state"] == "partial" and reader["reason"] == STRINGS["reasons"]["proposals_cut"].format(count=50, names="o/r")


@pytest.mark.parametrize(("answer", "reason"), [
    ({"stdout": "", "code": 4}, "proposals_login"), ({"stdout": "<html>", "code": 1}, "proposals_failed"), ({"stdout": {"data": {"r0": None}}, "code": 1}, "proposals_failed"),
    ({"error": subprocess.TimeoutExpired("gh", 1)}, "proposals_slow"), ({"error": OSError(SECRET)}, "proposals_failed"),
])
def test_why_the_proposals_could_not_be_read(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any], reason: str) -> None:
    gh(monkeypatch, **answer)
    with pytest.raises(Unread, match=f"^{reason}$"):
        proposals.read_proposals(["o/r"], NOW, "-")
    monkeypatch.setattr(proposals.shutil, "which", lambda name, path=None: None)
    with pytest.raises(Unread, match="^proposals_absent$"):
        proposals.read_proposals(["o/r"], NOW, "-")


@pytest.mark.parametrize(("address", "name"), [("https://github.com/o/r.git", "o/r"), ("git@github.com:o/r.git", "o/r"), ("https://git.example/o/r", ""), ("", "")])
def test_the_repository_of_the_wiki(tmp_path: Path, address: str, name: str) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    if address:
        subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", address], check=True)
    assert proposals.origin_repository(tmp_path) == name


# --- the configuration and the command ----------------------------------------------------


def configured(folder: Path, body: str) -> WikiConfig:
    (folder / "wiki.config.yaml").write_text(f"repo_id: r\nlanguage: en\n{body}", encoding="utf-8")
    return load_config(folder)


@pytest.mark.parametrize(("body", "expected"), [
    ("work: {agents: t3-code, agent_replies: true}", {"agents": "t3-code", "agent_replies": True}),
    ("work: {agent_projects: [], executors: [t3-code]}", {"agent_projects": (), "executors": ("t3-code",)}),
    ("work: {agent_projects: [orchard, studio, orchard]}", {"agent_projects": ("orchard", "studio")}),
    ("", {}), ("work:\n", {}), ("work:\n  agents: off\n  proposals: off\n", {"proposals": "off"}),
    ("work:\n  agents: t3-code\n  repositories: [o/r, o/r, o/z.x]\n", {"agents": "t3-code", "repositories": ("o/r", "o/z.x")}),
    ("work:\n  ready_line: 'For Dana: '\n  needs_line: Dana has to\n", {"ready_line": "For Dana:", "needs_line": "Dana has to"}),
])
def test_the_configuration(tmp_path: Path, body: str, expected: dict[str, Any]) -> None:
    assert configured(tmp_path, body).work == {
        "agents": "off", "agent_replies": False, "agent_projects": None, "executors": (), "proposals": "github",
        "repositories": (), "ready_line": "", "needs_line": "", "projects": (), "areas": (), **expected}


@pytest.mark.parametrize(("value", "message"), [
    ("{agent_replies: true}", "work.agent_replies"), ("{agents: t3-code, agent_replies: yesplease}", "work.agent_replies"),
    ("{agent_projects: null}", "work.agent_projects"), ("{agent_projects: ['*']}", "work.agent_projects"),
    ("{agent_projects: [1]}", "work.agent_projects"), ("{executors: any}", "work.executors"),
    ("{executors: [shell]}", "work.executors"),
    ("[t3-code]", "invalid 'work' section"), ("{agent: t3-code}", "unknown work key"), ("{agents: other}", "work.agents"), ("{proposals: true}", "work.proposals"),
    ("{repositories: o/r}", "work.repositories"), ("{repositories: ['o/r\") { id }']}", "work.repositories"), ("{repositories: [r]}", "work.repositories"),
    ("{ready_line: ':'}", "work.ready_line"), ("{needs_line: [Dana]}", "work.needs_line"), ("{ready_line: 'Dana:', needs_line: 'Dana:'}", "different"),
])
def test_a_configuration_that_would_leave_something_unread_is_refused(tmp_path: Path, value: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        configured(tmp_path, f"work: {value}\n")


CARDS = "2 3*..7l.. 7*..l5wl.. 11m"


@pytest.mark.parametrize("named", ["garden", "The Gardén", "t3code://threads/7d2e/garden", "https://agents.example/7d2e/garden/"])
def test_the_look_that_the_wiki_gives_to_a_project(desk: Desk, tmp_path: Path, named: str) -> None:
    look = {"conversation": named, "name": "Vegetable garden", "short": "Garden", "color": "#8fe07b", "figure": CARDS}
    desk.config = replace(desk.config, work={**desk.config.work, "projects": configured(tmp_path, f"work: {json.dumps({'projects': [look]})}\n").work["projects"]})
    desk.threads = [task("garden", "", title="The garden", questions=[Question("Which plants?", "", ago(20))]),
                    task("kiln", title="The garden", questions=[Question("Which wood?", "", ago(10))]), task("shed", "", title="The shed")]
    payload = desk.read()
    assert [(row["question"], row["blocks"]) for row in payload["needs_you"]] == [("Which plants?", "Vegetable garden"), ("Which wood?", "The garden")]
    shown = {row["id"]: [row[name] for name in ("title", "short", "color", "figure", "place")] for row in payload["projects"]}
    assert shown == {"garden": ["Vegetable garden", "Garden", "#8fe07b", CARDS, 1], "shed": ["The shed", None, None, None, None]}


@pytest.mark.parametrize(("row", "message"), [
    ("garden", "conversation"), ("{name: Garden}", "conversation"), ("{conversation: a, colour: red}", "unknown key.*colour"), ("{conversation: a, color: }", "between quotes"),
    ("{conversation: a, color: red}", "six digits"), ("{conversation: a, figure: dragon}", "a drawing or one of book"), ("{conversation: a, name: [b]}", "name is empty"),
    ("{conversation: a, figure: 2 11l 10l}", "10 blocks, and not 11"), ("{conversation: a, figure: 2 11x}", "something besides"), ("{conversation: a, figure: 0 11l}", "depth"),
    ("{conversation: a, figure: 2 9*11l 9*11l}", "18 rows"),
])
def test_a_look_with_a_typo_is_refused(tmp_path: Path, row: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        configured(tmp_path, f"work:\n  projects:\n    - {row}\n")
    with pytest.raises(ValueError, match="use a YAML list"):
        configured(tmp_path, "work: {projects: garden}\n")


def test_the_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configured(tmp_path, "work:\n  proposals: off\n")
    assert wiki_work.main(["--root", str(tmp_path)]) == 0  # a folder without pages is a wiki that could not be read
    assert STRINGS["readers"]["wiki"] in capsys.readouterr().out
    (tmp_path / "memories/home/actions").mkdir(parents=True)
    (tmp_path / "memories/home/actions/plant.md").write_text(
        "---\npage_id: plant\npage_type: action\ntitle: Plant\nupdated_at: 2026-03-17\naction_state: blocked\nblocker_reason: The rain\n---\n\n# Plant\n", encoding="utf-8")
    assert wiki_work.main(["--root", str(tmp_path), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["readers"][0]["state"] == "ok" and [(row["title"], row["depends_on"]) for row in payload["next"]] == [("Plant", "The rain")]
    (tmp_path / "wiki.config.yaml").write_text("repo_id: r\nwork: {agents: other}\n", encoding="utf-8")
    assert wiki_work.main(["--root", str(tmp_path)]) == 2 and "work.agents" in capsys.readouterr().err
    for folder in (tmp_path / "gone", tmp_path / "memories"):
        with pytest.raises(SystemExit):
            wiki_work.main(["--root", str(folder)])


@pytest.mark.parametrize("invalid", ["paths: [../escape]", "paths: [/absolute]", "id: Bad", "area: unknown", "items: a", "repositories: [invalid]"])
def test_project_errors_include_the_yaml_line(tmp_path, invalid):
    with pytest.raises(ValueError, match=r"wiki.config.yaml:5: .*work.projects"):
        configured(tmp_path, "work:\n  projects:\n    - {id: desk, " + invalid + "}\n")


def test_shared_conversations_and_conflicting_subjects_are_not_defaults():
    from wiki_core.project_looks import project_for

    rows = [{"id": "a", "items": ["lamp"], "contexts": ["art"], "conversations": ["both"]},
            {"id": "b", "repositories": ["org/tools"], "paths": ["home/tools"], "conversations": ["both"]}]
    assert project_for(rows, conversation="both") is None
    assert project_for(rows, paths=["home/toolset"], context="art") == "a"
    assert project_for(rows, paths=["home/tools/box"], context="art") == "b"
    assert project_for(rows, repository="Org/Tools", context="art") == "b"
    assert project_for(rows, items=["lamp"], repository="Org/Tools") == "a"
    assert project_for(rows, cited=["b"], items=["lamp"]) == "b"
    assert project_for(rows, cited=["a", "b"], context="art") is None


def test_a_code_and_its_request_share_both_origins_and_one_count(desk: Desk):
    desk.wiki = today(item("pot", project_id="clay"))
    desk.config.work["projects"] = ({"id": "green", "conversations": ["garden"]}, {"id": "clay", "repositories": ["o/r"]})
    old = Question("First draft", "", ago(50))
    desk.threads = [task("garden", "", questions=[Question("Order pot?", "", ago(20), codes=("pot",), earlier=[old])]),
                    task("kiln", proposals=[Proposal("Plans", "https://github.com/o/r/pull/3", "merged", ago(10))])]
    payload = desk.read()
    [row] = payload["needs_you"]
    assert (row["project"], row["project_id"], row["code"]) == ("garden", "clay", "pot")
    assert row["list_link"] == "https://wiki.example/pot" and row["link"] == "agents://garden"
    assert row["list_question"] == "Pay the pot?" and row["earlier"][0]["question"] == "First draft"
    assert payload["counts"]["today"] == payload["counts"]["total"] == 1
    assert payload["projects"][0]["tasks"][0]["project_id"] == "green"
    assert payload["projects"][0]["proposals"][0]["project_id"] == payload["done_today"][0]["project_id"] == "clay"


def test_only_a_reply_to_the_request_or_its_own_quote_is_evidence(desk: Desk):
    from wiki_core.work_agents import Comment

    desk.wiki = today(*(item(code, project_id="same") for code in ("pot", "gate", "lamp", "seeds")))
    desk.threads = [task("garden", "", last_person=ago(1)),
                    task("kiln", replies={"pot": ago(20)}, last_person=ago(20),
                         comments=[Comment("Pay the gate?", "Yes", ago(15)),
                                   Comment("Pay the lamp?", "No", ago(60 * 24 * 10))])]
    rows = {row["code"]: row["maybe_answered"] for row in desk.read()["needs_you"]}
    assert rows["pot"] == {"at": "2026-03-18T14:40:00+00:00", "link": "agents://kiln"}
    assert rows["gate"] == {"quote": "Pay the gate?", "comment": "Yes", "at": "2026-03-18T14:45:00+00:00", "link": "agents://kiln"}
    assert rows["lamp"] is rows["seeds"] is None


def test_multiline_project_error_points_to_the_bad_field(tmp_path):
    with pytest.raises(ValueError, match=r"wiki.config.yaml:7: .*paths relative"):
        configured(tmp_path, "work:\n  projects:\n    - id: test\n      name: Test\n      paths: [../escape]\n")


def test_review_catalog_when_wiki_fails(desk: Desk):
    desk.config.work.update(areas=({"id": "area", "name": SECRET},), projects=({"id": "a", "name": SECRET},))
    desk.wiki = ValueError()
    assert SECRET not in json.dumps(desk.read())


def test_review_exact_quote_and_unique_code(desk: Desk):
    from wiki_core.work_agents import Comment

    question = "Can we reserve the main hall for the red team at the annual spring meeting next Friday?"
    desk.wiki = today(item("red", question=question), item("lease", question="Approve the lease?"), item("fee"))
    desk.threads = [task("garden", "", comments=[
        Comment(question.replace("red", "blue"), "Yes", ago(20)),
        Comment("Budget. Approve the lease?", "Yes", ago(18)),
        Comment("Unpay the fee?", "No", ago(15)),
        Comment("Choose `fee` or `red`?", "No", ago(12)),
    ])]
    assert [r["code"] for r in desk.read()["needs_you"] if r["maybe_answered"]] == ["lease"]
    desk.threads[0].comments = [Comment("Approve the lease? See `fee`", "Yes", ago(5))]
    assert [r["code"] for r in desk.read()["needs_you"] if r["maybe_answered"]] == ["fee"]


def test_review_code_beats_text_and_shared_child_beats_parent(desk: Desk):
    desk.config.work["projects"] = ({"id": "a", "conversations": ["garden", "kiln"]}, {"id": "b", "conversations": ["kiln"]})
    desk.threads = [task("garden", "", questions=[Question("Pay pot?", "", ago(15), codes=("pot",))]), task("kiln")]
    desk.wiki = today(item("red", question="Pay pot?", project_id="a"), item("pot", project_id="b"))
    for _ in range(2):
        data = desk.read()
        assert [r["code"] for r in data["needs_you"] if r["project"]] == ["pot"]
        assert data["projects"][0]["tasks"][0]["project_id"] is None
        desk.wiki["items"].reverse()


def test_the_projects_from_before_that_name_titles_with_a_slash_stay_apart() -> None:
    from wiki_core.project_looks import catalog, project_for, validated_projects

    rows = validated_projects([
        {"conversation": "Plants/Tools", "name": "Plants"}, {"conversation": "Garden/Tools", "name": "Garden"},
        {"conversation": "t3code://threads/home/shed", "name": "Shed"},
    ])
    assert [row["id"] for row in catalog(rows, {})] == ["Plants/Tools", "Garden/Tools", "shed"]
    assert project_for(rows, conversation="one", title="Garden/Tools") == "Garden/Tools"
    assert project_for(rows, conversation="shed", title="Another title") == "shed"
    # The end of a title is not the id of another conversation.
    pair = [{"conversation": "tools", "name": "My Tools"}, {"conversation": "Garden/tools", "name": "My Garden"}]
    for order in (pair, pair[::-1]):
        rows = validated_projects(order)
        assert project_for(rows, conversation="tools", title="Repair") == "tools"
        assert project_for(rows, conversation="garden", title="Garden/tools") == "Garden/tools"
    with pytest.raises(ValueError, match='short needs quotes, as in short: "On"'):
        validated_projects([{"conversation": "garden", "short": True}])


def test_a_helper_of_a_helper_belongs_to_the_project_of_the_conversation_above_them(desk: Desk):
    """And a shared conversation in the middle says that nobody knows, instead of asking the ones above it."""
    asks = [Question("Which glaze?", "", ago(15))]
    desk.threads = [task("garden", ""), task("kiln"), task("glaze", "kiln", questions=asks)]
    desk.config.work["projects"] = ({"id": "a", "conversations": ["garden"]}, {"id": "b", "conversations": ["pond"]})
    assert [row["project_id"] for row in desk.read()["needs_you"]] == ["a"]
    desk.config.work["projects"] = ({"id": "a", "conversations": ["garden", "kiln"]}, {"id": "b", "conversations": ["kiln"]})
    assert [row["project_id"] for row in desk.read()["needs_you"]] == [None]
    # Two that say to have opened each other.
    desk.threads = [task("garden", ""), task("kiln", "glaze"), task("glaze", "kiln", questions=asks)]
    desk.config.work["projects"] = ({"id": "b", "conversations": ["pond"]},)
    assert all(row["project_id"] is None for row in desk.read()["needs_you"])


def test_review_put_aside_keeps_both_origins_out_of_open_count(desk: Desk):
    desk.wiki = today(item("later"), counts={"open": 0}, snoozed=["later"])
    desk.threads = [task("garden", "", questions=[Question("Choose", "", ago(15), codes=("later",))])]
    data = desk.read()
    assert data["counts"]["total"] == 0 and not data["needs_you"]
    [row] = data["set_aside"]
    assert (row["code"], row["link"], row["list_link"]) == ("later", "agents://garden", "https://wiki.example/later")


@pytest.mark.parametrize("section, key", [("areas", "id"), ("projects", "id"), ("projects", "conversation")])
def test_round_two_secret_ids_are_refused_without_echo(tmp_path, section, key):
    value = SECRET.lower()
    row = {key: "t3code://threads/env/" + value if key == "conversation" else value, "name": "Plants"}
    with pytest.raises(ValueError) as error:
        configured(tmp_path, "work: " + json.dumps({section: [row]}))
    assert value not in str(error.value)


@pytest.mark.parametrize("opened", [0, 1])
def test_round_two_one_code_keeps_all_conversations(desk, opened):
    desk.wiki = today(item("pot"), counts={"open": opened})
    desk.threads = [task(name, "", questions=[Question("Approve?", "", NOW, codes=("pot",))]) for name in ("garden", "house")]
    data = desk.read()
    assert len(data["needs_you"]) == data["counts"]["total"] == opened
    [row] = data["needs_you"] + data["set_aside"]
    assert row["code"] == "pot" and row["list_link"] == "https://wiki.example/pot"
    assert {source["link"] for source in row["origins"]} == {"agents://garden", "agents://house"}
