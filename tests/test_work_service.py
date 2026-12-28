"""What is happening, for the desk: nobody waits for the pages or for GitHub, and one reading serves every window."""

from __future__ import annotations

import datetime as dt
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import wiki_core.work as work
import wiki_core.work_service as service
from wiki_core.config import WikiConfig
from wiki_core.work_agents import Agents, Asked, Proposal, Question, Thread, Unread

NOW = dt.datetime(2026, 3, 18, 15, 0, tzinfo=dt.timezone.utc)


class Slow:
    """A part that answers only when the test lets it, and counts how many times it was asked."""

    def __init__(self, value: Any) -> None:
        self.value, self.open, self.asked = value, threading.Event(), 0
        self.open.set()

    def __call__(self, *_: Any) -> Any:
        self.asked += 1
        assert self.open.wait(5)
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class Place:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
        self.pages = Slow({"today": "2026-03-18", "now": NOW.isoformat(), "warnings": [], "items": [], "counts": {"open": 0}, "with_others": [],
                           "resolved": [{"title": "Rent", "closed_at": "2026-03-18", "evidence": ""}], "work": []})
        self.pulls = Slow(([Proposal("Hose", "https://github.com/o/r/pull/1", "merged", NOW)], [], []))
        self.agents = Slow(Agents([Thread("garden", "Garden", status="working", last_sign_at=NOW)]))
        monkeypatch.setitem(work.AGENT_READERS, "t3-code", self.agents)
        monkeypatch.setattr(work, "origin_repository", lambda root: "o/r")
        monkeypatch.setattr(work, "read_proposals", self.pulls)
        monkeypatch.setattr(service, "PATIENCE", 0.05)
        monkeypatch.setattr(service, "SHARED", 0)
        config = replace(WikiConfig(), today={**WikiConfig().today, "timezone": "UTC"}, work={**WikiConfig().work, "agents": "t3-code"})
        self.reader = service.WorkService(root, self.pages, config)

    def read(self, minutes: float = 0) -> dict[str, Any]:
        return self.reader.read(NOW + dt.timedelta(minutes=minutes))

    def settle(self) -> None:
        """Until nothing is being read beside."""
        last = time.monotonic() + 5
        while (self.reader._pages._busy or self.reader._pulls._busy or self.reader._agents._busy) and time.monotonic() < last:
            time.sleep(0.005)


@pytest.fixture
def place(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Place]:
    made = Place(monkeypatch, tmp_path)
    yield made
    for part in (made.pages, made.pulls, made.agents):
        part.open.set()
    made.settle()


def states(payload: dict[str, Any]) -> dict[str, str]:
    return {row["id"]: row["state"] for row in payload["readers"]}


def test_a_part_that_takes_long_is_on_its_way_and_the_agents_are_there(place: Place) -> None:
    place.pages.open.clear()
    place.pulls.open.clear()
    start, first = time.monotonic(), place.read()
    assert time.monotonic() - start < 2
    assert states(first) == {"wiki": "unread", "proposals": "unread", "agents": "ok"} and first["projects"][0]["title"] == "Garden"
    assert first["readers"][0]["reason"] == "it is being read now" and first["done_today"] == []
    place.pages.open.set()
    place.pulls.open.set()
    place.settle()
    assert [row["title"] for row in place.read()["done_today"]] == ["Hose", "Rent"]
    assert (place.pages.asked, place.pulls.asked, place.agents.asked) == (1, 1, 2)


def test_the_last_reading_serves_while_the_next_one_is_made(place: Place) -> None:
    place.read()
    place.settle()
    place.reader._pages.keep = 0
    place.pages.open.clear()
    for minutes in (3, 4):  # nobody waits, and it is not asked for twice
        shown = place.read(minutes)
        assert states(shown)["wiki"] == "ok" and shown["readers"][0]["read_at"] == NOW.isoformat()
    assert place.pages.asked == 2
    place.pages.open.set()
    place.settle()
    place.reader._pages.keep = 60
    assert place.read(5)["readers"][0]["read_at"] == (NOW + dt.timedelta(minutes=3)).isoformat()


def test_a_failure_keeps_what_was_there_with_its_hour_and_the_reason(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(work, "KEEP_PROPOSALS", 0)
    place.read()
    place.settle()
    place.reader._pulls.keep = 0
    place.pulls.value = Unread("proposals_slow")
    place.read(2)
    place.settle()
    shown = place.read(3)
    row = shown["readers"][1]
    assert (row["state"], row["read_at"], row["reason"]) == ("partial", NOW.isoformat(), "GitHub took too long to answer")
    assert "Hose" in [each["title"] for each in shown["done_today"]]
    # What is of another day is not of today, and then there is nothing to show.
    place.pulls.open.clear()
    assert states(place.read(60 * 24))["proposals"] == "unread"


def test_a_part_that_failed_is_tried_again_soon_and_an_older_reading_never_takes_the_place_of_a_newer(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(service.time, "monotonic", lambda: clock[0])
    part, read = service._Part(120), []
    newer, older = (work._Reading("ok", "", NOW + dt.timedelta(minutes=minutes), name) for minutes, name in ((2, "newer"), (0, "older")))
    part.put(newer)
    part.put(older)
    assert part.get(0) == newer
    part.put(work._Reading("unread", "slow", NOW + dt.timedelta(minutes=3)))
    assert (part.get(0).state, part.get(0).value, part.get(0).at) == ("partial", "newer", newer.at)
    monkeypatch.setattr(service.threading, "Thread", lambda target, daemon: type("Now", (), {"start": staticmethod(target)}))
    for later, count in ((5, 0), (6, 1), (60, 1)):  # ten seconds after a failure, and two minutes after a good one
        clock[0] += later
        part.begin(lambda: read.append(1) or replace(newer, at=NOW + dt.timedelta(minutes=9)), NOW.date())
        assert len(read) == count
    # A computer with no room for one more thread does not leave the part busy for ever.
    clock[0] += 120
    with monkeypatch.context() as full:
        full.setattr(service.threading, "Thread", lambda **_: (_ for _ in ()).throw(RuntimeError("can't start new thread")))
        part.begin(lambda: newer, NOW.date())
    part.begin(lambda: read.append(1) or newer, NOW.date())
    assert len(read) == 2


def test_the_list_of_the_day_never_depends_on_this_page(place: Place) -> None:
    place.pages.value = {**place.pages.value, "warnings": [{}]}
    assert place.reader.list_of_the_day() is place.pages.value


def test_one_reading_serves_the_windows_that_ask_together(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "SHARED", 60)
    place.read()
    place.settle()
    place.reader._agents.keep = 60
    place.reader._agents._at -= 120
    place.agents.asked = 0
    place.agents.open.clear()
    given: list[dict[str, Any]] = []
    windows = [threading.Thread(target=lambda: given.append(place.read())) for _ in range(6)]
    for window in windows:
        window.start()
    place.agents.open.set()
    for window in windows:
        window.join(5)
    place.reader._agents.get(5, fresh=True)
    assert len(given) == 6 and place.agents.asked == 1
    # A failure keeps the last known reading and its time.
    place.reader._agents._at -= 120
    place.agents.value = Unread("agents_slow")
    assert states(place.read())["agents"] == "partial"
    assert place.reader._agents.get(5, fresh=True).state == "partial"
    assert place.agents.asked == 2


def test_the_words_that_there_was_no_time_for_are_the_ones_of_before(place: Place) -> None:
    def garden(minutes: int = 0, opened: int = 0, **words: Any) -> Thread:
        return Thread("garden", "Garden", status="working", last_sign_at=NOW + dt.timedelta(minutes=minutes),
                      seen_at=NOW + dt.timedelta(minutes=opened), **words)

    def shown() -> tuple[str, list[str], str, list[str], bool]:
        payload = place.read(5)
        [row] = payload["projects"]
        return states(payload)["agents"], [each["text"] for each in row["asked"]], row["said"], [each["question"] for each in payload["needs_you"]], bool(row["spent"])

    asked, question = Asked("Water the plants", NOW), Question("Which plants?", "", NOW)
    place.agents.value = Agents([garden(asked=[asked], said="The hose works.", questions=[question], spent=(1.0, True))])
    whole = ("ok", ["Water the plants"], "The hose works.", ["Which plants?"], True)
    assert shown() == whole
    for _again in range(2):
        place.agents.value = Agents([garden()], "agents_words")
        assert shown() == ("partial", *whole[1:])
    # It went on, but the person did not open it, and nobody else answers.
    place.agents.value = Agents([garden(1)], "agents_words")
    assert shown() == ("partial", *whole[1:])
    # The person opened it, and it went on: the question may have an answer by now.
    place.agents.value = Agents([garden(2, opened=2)], "agents_words")
    assert shown() == ("partial", *whole[1:3], [], True)
    # What was read is newer than what was known, also when there is nothing.
    place.agents.value = Agents([garden(2, asked=[Asked("Paint the gate", NOW)])], "agents_words")
    assert shown() == ("partial", ["Paint the gate"], "", [], True)
    place.agents.value = Agents([garden(2)])
    assert shown() == ("ok", [], "", [], False)
    # Another conversation answers the question of a task, and nobody opens it for that.
    task = Thread("hose", "Fix the hose", parent="garden", status="working", last_sign_at=NOW, questions=[question])
    for later, kept in ((0, ["Which plants?"]), (1, [])):
        place.agents.value = Agents([garden(), task])
        assert shown()[3] == ["Which plants?"]
        place.agents.value = Agents([garden(), replace(task, last_sign_at=NOW + dt.timedelta(minutes=later), questions=[])], "agents_words")
        assert shown()[3] == kept


def test_the_list_that_the_desk_reads_serves_here_too(place: Place) -> None:
    assert place.reader.list_of_the_day() == place.reader.list_of_the_day() == place.pages.value
    assert place.pages.asked == 2  # the desk always reads again
    assert states(place.read())["wiki"] == "ok" and place.pages.asked == 2


def test_today_and_work_share_one_count_and_one_reading_without_github_on_today(place: Place, monkeypatch) -> None:
    place.reader._agents.keep = 5
    place.pages.value.update(project_catalog=[], areas=[])
    place.agents.value.threads[0].questions = [Question("Which plants?", "", NOW)]
    place.reader.list_of_the_day()
    place.settle()
    today = place.reader.list_of_the_day()
    assert place.pulls.asked == 0
    work = place.read()
    assert place.agents.asked == 1
    assert work["counts"] == today["counts"]
    place.settle()
    today = place.reader.list_of_the_day()
    work = place.read()
    assert work["counts"] == today["counts"] == dict(open=0, total=1, no_date=1, overdue=0, today=0, tomorrow=0, week=0, later=0)
    assert work["needs_you"] == today["needs_you"]
    assert work["project_catalog"] == today["project_catalog"]


def test_review_today_never_waits_for_agents(place: Place, monkeypatch):
    place.reader._agents.keep = 5
    place.pages.value.update(project_catalog=[], areas=[])
    place.agents.open.clear()
    release = threading.Timer(1, place.agents.open.set)
    release.start()
    try:
        start = time.monotonic()
        first = place.reader.list_of_the_day()
        assert time.monotonic() - start < 0.5
        assert first["agents"]["state"] == "unread"
        assert place.read()["counts"] == first["counts"]
    finally:
        release.cancel()
        place.agents.open.set()


def test_review_today_and_work_share_failure(place: Place, monkeypatch):
    place.reader._agents.keep = 5
    place.pages.value.update(project_catalog=[], areas=[])
    place.agents.value = Unread("agents_failed")
    first = place.reader.list_of_the_day()
    work = place.read()
    assert states(work)["agents"] == first["agents"]["state"] == "unread"
    assert place.agents.asked == 1


def test_review_today_keeps_last_agent_time_while_refreshing(place: Place):
    place.pages.value.update(project_catalog=[], areas=[])
    place.agents.value.threads[0].questions = [Question("Which plants?", "", NOW)]
    place.reader.list_of_the_day()
    place.settle()
    place.agents.open.clear()
    place.pages.value["now"] = (NOW + dt.timedelta(minutes=1)).isoformat()
    try:
        shown = place.reader.list_of_the_day()
        assert shown["agents"]["read_at"] == NOW.isoformat()
        assert shown["counts"]["total"] == 1
    finally:
        place.agents.open.set()


def test_round_two_older_today_finishes_last(place, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from test_work import today, item

    started, resume = threading.Event(), threading.Event()
    def pages():
        if not started.is_set():
            started.set()
            assert resume.wait(5)
            return today(now=NOW.isoformat(), project_catalog=[], areas=[])
        return today(item("pot"), now=NOW.isoformat(), project_catalog=[], areas=[])
    place.reader._agents.keep = 5
    place.reader.today = pages
    with ThreadPoolExecutor(1) as pool:
        old = pool.submit(place.reader.list_of_the_day)
        assert started.wait(5)
        current = place.reader.list_of_the_day()
        resume.set()
        old.result()
    assert place.read()["counts"]["total"] == current["counts"]["total"] == 1


def test_round_two_work_rechecks_pages_after_wait(place, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from test_work import today, item

    place.pages.value = today(now=NOW.isoformat(), project_catalog=[], areas=[])
    place.reader._agents.keep = 5
    place.reader.list_of_the_day()
    started, resume = threading.Event(), threading.Event()
    original = place.reader._pulls.get
    def paused(*args, **kwargs):
        started.set()
        assert resume.wait(5)
        return original(*args, **kwargs)
    monkeypatch.setattr(place.reader._pulls, "get", paused)
    with ThreadPoolExecutor(1) as pool:
        inflight = pool.submit(place.read)
        assert started.wait(5)
        place.pages.value = today(item("pot"), now=NOW.isoformat(), project_catalog=[], areas=[])
        place.reader.list_of_the_day()
        resume.set()
        assert inflight.result()["counts"]["total"] == 1


def test_round_two_completion_expiry_and_midnight(place, monkeypatch):
    from test_work import today, item

    place.reader._agents.keep = 5
    place.pages.value = today(item("pot"), now=NOW.isoformat(), project_catalog=[], areas=[])
    place.agents.value.threads[0].questions = [Question("Which plants?", "", NOW)]
    place.agents.open.clear()
    assert place.reader.list_of_the_day()["counts"]["total"] == 1
    place.agents.open.set()
    place.settle()
    assert place.read()["counts"]["total"] == 2
    place.reader._agents._at -= 3600
    place.agents.open.clear()
    old = place.reader.list_of_the_day()
    assert old["agents"]["state"] == "partial" and old["agents"]["reason"]
    place.agents.open.set()
    place.settle()
    place.pages.value = today(now=(NOW + dt.timedelta(days=1)).isoformat(), project_catalog=[], areas=[])
    assert place.read(1440)["counts"]["open"] == 0


@pytest.mark.parametrize("before", ["nothing", "an older list", "the day before"])
def test_the_first_work_page_never_discards_the_list_that_today_is_reading(place, before):
    """Today has its pages and did not hand them over yet when Work asks for the same day for the first time."""
    old = {**place.pages.value, "project_catalog": [], "areas": []}
    new = {**old, "resolved": [{"title": "New", "closed_at": "2026-03-18", "evidence": ""}]}
    if before != "nothing":
        first = NOW - dt.timedelta(days=1) if before == "the day before" else NOW
        place.reader.today = lambda: {**old, "now": first.isoformat()}
        place.reader.list_of_the_day()
        if before == "the day before":
            place.reader.read(first)
    ready, go, later = threading.Event(), threading.Event(), threading.Event()

    def pages() -> dict[str, Any]:
        if not ready.is_set():
            ready.set()
            assert go.wait(5)
            return new
        assert later.wait(5)
        return new

    place.reader.today = pages
    shown = []
    today = threading.Thread(target=lambda: shown.append(place.reader.list_of_the_day()))
    today.start()
    assert ready.wait(5)
    place.reader._pages.begin(lambda: place.reader._wiki(place.reader.strings, NOW, pages), NOW.date())
    go.set()
    today.join(5)
    assert shown and shown[0]["resolved"] == new["resolved"]
    assert [row["title"] for row in place.read()["done_today"] if row["title"] in ("Rent", "New")] == ["New"]
    later.set()
    place.settle()


def test_today_answers_with_its_own_pages_when_the_day_turned_meanwhile(place):
    """The list was read before midnight, and somebody asked for the new day before it was shown."""
    payload = {**place.pages.value, "project_catalog": [], "areas": []}
    real = place.reader._pages.put

    def put(reading, order=0):
        place.reader._pages.begin(lambda: work._Reading("unread", "later", NOW + dt.timedelta(days=1)), (NOW + dt.timedelta(days=1)).date())
        real(reading, order)

    place.reader.today, place.reader._pages.put = lambda: payload, put
    assert place.reader.list_of_the_day()["resolved"] == payload["resolved"]
