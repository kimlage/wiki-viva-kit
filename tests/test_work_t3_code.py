"""The reader of T3 Code, on a small file with invented conversations.

The tables and the indexes are the ones that T3 Code 0.x writes in December 2026, read
from a real file. Every conversation, name and command here is made up.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

import wiki_core.work_t3_code as t3_code
from wiki_core.work_agents import Thread, Tree, Unread
from wiki_core.work_text import WORK_STRINGS

STRINGS = WORK_STRINGS["en"]
NOW = dt.datetime(2026, 3, 18, 15, 0, tzinfo=dt.timezone.utc)
DAY = NOW.replace(hour=0)
SECRET = "gh" + "p_" + "A1b2" * 9
P = "orchestration_v2_projection_"
# Addresses that are not of a proposal on GitHub, and one that could be, with an access secret in it.
NOT_PROPOSALS = (
    "javascript:1", "https://example.org/o/r/pull/8", "https://github.com.example.org/o/r/pull/8", "https://github.com/o/r/issues/8", "https://github.com/o/r/pull/8b",
    "https://user@github.com/o/r/pull/8", "http://github.com/o/r/pull/8", "https://github.com/o/r/pull/8\n", f"https://github.com/o/{SECRET}/pull/8",
)


def _j(name: str) -> str:
    return f"CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.{name}') END"


SCHEMA = f"""
CREATE TABLE {P}threads (thread_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, title TEXT NOT NULL, default_provider TEXT NOT NULL,
  runtime_mode TEXT NOT NULL, interaction_mode TEXT NOT NULL, active_provider_thread_id TEXT, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, archived_at TEXT, deleted_at TEXT, payload_json TEXT NOT NULL, provider_instance_id TEXT, fork_run_ids_json TEXT);
CREATE INDEX {P}threads_root_thread_idx ON {P}threads({_j('lineage.rootThreadId')});
CREATE INDEX {P}threads_project_updated_idx ON {P}threads(project_id, updated_at);
CREATE INDEX {P}threads_active_shell_idx ON {P}threads(updated_at, thread_id, project_id, {_j('lineage.relationshipToParent')},
  {_j('lineage.parentThreadId')}, {_j('lineage.rootThreadId')}, {_j('lineage.sideChat')}, {_j('settledAt')})
  WHERE deleted_at IS NULL AND archived_at IS NULL;
CREATE TABLE {P}runs (run_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, ordinal INTEGER NOT NULL, provider TEXT NOT NULL,
  provider_thread_id TEXT, status TEXT NOT NULL, requested_at TEXT NOT NULL, completed_at TEXT, payload_json TEXT NOT NULL, provider_instance_id TEXT);
CREATE UNIQUE INDEX {P}runs_thread_ordinal_idx ON {P}runs(thread_id, ordinal);
CREATE INDEX {P}runs_recovery_idx ON {P}runs(status, thread_id) WHERE status IN ('queued', 'preparing', 'starting', 'running', 'waiting');
CREATE TABLE {P}subagents (subagent_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, run_id TEXT, parent_node_id TEXT NOT NULL,
  provider TEXT NOT NULL, provider_thread_id TEXT, child_thread_id TEXT, origin TEXT NOT NULL, status TEXT NOT NULL, started_at TEXT,
  completed_at TEXT, updated_at TEXT NOT NULL, payload_json TEXT NOT NULL, driver TEXT, provider_instance_id TEXT, completion_delivery_state TEXT);
CREATE INDEX {P}subagents_thread_idx ON {P}subagents(thread_id, started_at, subagent_id);
CREATE TABLE {P}messages (message_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, run_id TEXT, node_id TEXT, role TEXT NOT NULL,
  streaming INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, payload_json TEXT NOT NULL, search_text TEXT, cjk_bigrams TEXT);
CREATE INDEX {P}messages_thread_created_idx ON {P}messages(thread_id, created_at, message_id);
CREATE INDEX {P}messages_run_idx ON {P}messages(run_id);
CREATE INDEX {P}messages_latest_user_idx ON {P}messages(thread_id, updated_at DESC, message_id DESC) WHERE role = 'user';
CREATE TABLE {P}turn_items (turn_item_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, run_id TEXT, node_id TEXT, provider_thread_id TEXT,
  provider_turn_id TEXT, parent_item_id TEXT, ordinal INTEGER NOT NULL, type TEXT NOT NULL, status TEXT NOT NULL, updated_at TEXT NOT NULL,
  payload_json TEXT NOT NULL, inline_work_output INTEGER NOT NULL DEFAULT 0);
CREATE INDEX {P}turn_items_thread_ordinal_idx ON {P}turn_items(thread_id, ordinal, turn_item_id);
CREATE INDEX {P}turn_items_active_ordinal_idx ON {P}turn_items(thread_id, ordinal, turn_item_id) WHERE status IN ('pending', 'running', 'waiting');
CREATE INDEX {P}turn_items_thread_type_idx ON {P}turn_items(thread_id, type, status);
CREATE TABLE {P}provider_threads (provider_thread_id TEXT PRIMARY KEY, thread_id TEXT, owner_node_id TEXT, provider TEXT NOT NULL,
  provider_session_id TEXT, status TEXT NOT NULL, first_run_ordinal INTEGER, last_run_ordinal INTEGER, updated_at TEXT NOT NULL,
  payload_json TEXT NOT NULL, driver TEXT, provider_instance_id TEXT);
CREATE INDEX {P}provider_threads_thread_idx ON {P}provider_threads(thread_id);
CREATE INDEX {P}provider_threads_pending_tasks_idx ON {P}provider_threads(thread_id)
  WHERE CASE WHEN json_valid(payload_json) THEN json_array_length(payload_json, '$.pendingBackgroundTasks') > 0 ELSE 0 END;
CREATE TABLE {P}provider_turns (provider_turn_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, provider_thread_id TEXT NOT NULL,
  node_id TEXT NOT NULL, run_attempt_id TEXT, ordinal INTEGER NOT NULL, status TEXT NOT NULL, started_at TEXT, completed_at TEXT, payload_json TEXT NOT NULL);
CREATE INDEX {P}provider_turns_thread_idx ON {P}provider_turns(thread_id);
"""


def at(minutes_ago: float) -> str:
    return (NOW - dt.timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class T3:
    """The file of an invented T3 Code. Times are in minutes before now."""

    def __init__(self, folder: Path) -> None:
        self.file = folder / "userdata" / "statev2.sqlite"
        self.file.parent.mkdir(parents=True)
        (self.file.parent / "environment-id").write_text("env-1\n", encoding="utf-8")
        self.count = 0
        self.run_sql(SCHEMA)

    def run_sql(self, script: str) -> None:
        with closing(sqlite3.connect(self.file)) as connection:
            connection.executescript(script)

    def add(self, table: str, **values: Any) -> str:
        self.count += 1
        values = {name: json.dumps(value) if isinstance(value, dict) else value for name, value in values.items()}
        with closing(sqlite3.connect(self.file)) as connection, connection:
            connection.execute(f"INSERT INTO {P}{table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", tuple(values.values()))
        return next(iter(values.values()))

    def thread(self, name: str, title: str = "", parent: str = "", relation: str = "subagent", updated: float = 5, **payload: Any) -> str:
        lineage = {"rootThreadId": parent or name, "parentThreadId": parent or None, "relationshipToParent": relation if parent else None,
                   **payload.pop("lineage", {})}
        return self.add("threads", thread_id=name, project_id="p", title=title or name.capitalize(), default_provider="x", runtime_mode="x",
                        interaction_mode="x", created_at=at(900), updated_at=at(updated), archived_at=payload.pop("archived", None),
                        payload_json={"settledAt": None, "pullRequests": [], "lineage": lineage, **payload})

    def run(self, thread: str, status: str = "running", ago: float = 20, ended: float | None = None) -> str:
        return self.add("runs", run_id=f"run-{self.count}", thread_id=thread, ordinal=self.count, provider="x", status=status,
                        requested_at=at(ago), completed_at=None if ended is None else at(ended), payload_json={})

    def task(self, parent: str, child: str, title: str = "", status: str = "running", ago: float = 20, ended: float | None = None,
             origin: str = "app_owned", moved: float | None = None, **payload: Any) -> str:
        return self.add("subagents", subagent_id=f"sub-{self.count}", thread_id=parent, parent_node_id="n", provider="x", child_thread_id=child,
                        origin=origin, status=status, started_at=at(ago), completed_at=None if ended is None else at(ended),
                        updated_at=at(moved if moved is not None else ago if ended is None else ended),
                        payload_json={"title": title or child.capitalize(), "model": "model-a", "result": None, **payload})

    def item(self, thread: str, kind: str = "reasoning", status: str = "completed", ago: float = 1, run: str | None = None, **payload: Any) -> str:
        return self.add("turn_items", turn_item_id=f"item-{self.count}", thread_id=thread, run_id=run, ordinal=self.count, type=kind, status=status,
                        updated_at=at(ago), payload_json={"startedAt": at(ago), "type": kind, **payload})

    def message(self, thread: str, text: str, ago: float, role: str = "assistant", by: str = "", run: str | None = None, **payload: Any) -> str:
        return self.add("messages", message_id=f"message-{self.count}", thread_id=thread, run_id=run, role=role, streaming=0, created_at=at(ago),
                        updated_at=at(ago), payload_json={"text": text, "createdBy": by or ("user" if role == "user" else "agent"), **payload})

    def background(self, thread: str, *tasks: dict[str, Any]) -> None:
        self.add("provider_threads", provider_thread_id=f"provider-{self.count}", thread_id=thread, provider="x", status="idle", updated_at=at(1),
                 payload_json={"pendingBackgroundTasks": [{"kind": "command", "taskId": f"t{index}", **task} for index, task in enumerate(tasks)]})

    def turn(self, thread: str, ago: float = 5, model: str = "model-a", **used: Any) -> None:
        self.add("provider_turns", provider_turn_id=f"turn-{self.count}", thread_id=thread, provider_thread_id="x", node_id="n", ordinal=self.count,
                 status="completed", completed_at=at(ago),
                 payload_json={"model": model, "turnTokenUsage": {"usageStatus": "complete", "hasSubagents": False, **used} if used else None})

    def read(self, **options: Any) -> dict[str, Thread]:
        found = t3_code.read_agents(STRINGS, DAY, file=self.file, **{"seconds": 30, **options})
        self.missing = found.missing
        return {thread.id: thread for thread in found.threads}

    def states(self) -> dict[str, tuple[str, str]]:
        tree = Tree(self.read().values(), NOW, STRINGS)
        return {name: tree.state(thread) for name, thread in tree.threads.items() if thread.parent}


@pytest.fixture
def t3(tmp_path: Path) -> T3:
    made = T3(tmp_path)
    made.thread("garden", "The garden")
    return made


# --- the file -------------------------------------------------------------------


def test_the_file_is_the_one_of_this_computer(tmp_path: Path) -> None:
    assert t3_code.data_file({}) == Path.home() / ".t3/userdata/statev2.sqlite"
    assert t3_code.data_file({"T3CODE_HOME": str(tmp_path)}) == tmp_path / "userdata/statev2.sqlite"


def test_no_file_an_old_file_and_a_broken_one_are_not_an_empty_day(tmp_path: Path, t3: T3) -> None:
    for name, prepare in (("agents_absent", lambda: None), ("agents_failed", lambda: (tmp_path / "other").write_bytes(b"not a database" * 99))):
        prepare()
        with pytest.raises(Unread, match=f"^{name}$"):
            t3_code.read_agents(STRINGS, DAY, file=tmp_path / "other")
    t3.run_sql(f"ALTER TABLE {P}subagents RENAME COLUMN child_thread_id TO child")
    with pytest.raises(Unread, match="^agents_version$"):
        t3.read()


def test_conversations_without_what_tells_who_opened_them_are_another_version(t3: T3) -> None:
    t3.run_sql(f"UPDATE {P}threads SET payload_json = json_remove(payload_json, '$.lineage')")
    with pytest.raises(Unread, match="^agents_version$"):
        t3.read()


def test_the_deadline_stops_the_reading(t3: T3) -> None:
    for index in range(300):
        t3.count += 1
        t3.thread(f"plot-{index}")
    began = time.monotonic()
    with pytest.raises(Unread, match="^agents_slow$"):
        t3.read(seconds=0)
    assert time.monotonic() - began < 5


def test_what_the_time_did_not_let_be_read_is_said(t3: T3, monkeypatch: pytest.MonkeyPatch) -> None:
    t3.run("garden")

    def stop(*_: object) -> None:
        raise sqlite3.OperationalError(f"interrupted at {SECRET}")

    monkeypatch.setattr(t3_code._Reader, "read_spent", stop)
    assert t3.read()["garden"].status == "working" and t3.missing == "agents_spent"
    monkeypatch.setattr(t3_code._Reader, "read_words", stop)
    assert t3.read()["garden"].status == "working" and t3.missing == "agents_words"
    monkeypatch.setattr(t3_code._Reader, "read_tasks", stop)
    with pytest.raises(Unread) as error:
        t3.read()
    assert str(error.value) == "agents_failed" and error.value.__suppress_context__


def test_nothing_is_written(t3: T3) -> None:
    t3.run_sql("PRAGMA journal_mode = WAL")
    t3.run("garden")
    before = t3.file.read_bytes()
    t3.read()
    assert t3.file.read_bytes() == before
    with closing(sqlite3.connect(f"{t3.file.as_uri()}?mode=ro", uri=True)) as connection, pytest.raises(sqlite3.OperationalError):
        connection.execute(f"DELETE FROM {P}threads")


def test_no_question_walks_a_whole_table(t3: T3, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real file has tens of gigabytes. One question without its index took 15 seconds."""
    t3.thread("kiln", parent="garden")
    run = t3.run("garden")
    t3.run("kiln")
    t3.task("garden", "kiln")
    t3.task("kiln", "shelf")
    t3.message("garden", "Please water the roses", 10, role="user", run=run)
    t3.message("garden", "They are watered.", 9, run=run)
    t3.background("garden", {"description": "Watch the pump", "itemId": "item-1"})
    t3.turn("garden", inputTokens=1)
    asked, rows = [], t3_code._Reader.rows

    def explained(self: t3_code._Reader, query: str, values: Any = ()) -> list[sqlite3.Row]:
        asked.append((query, [row["detail"] for row in self.connection.execute(f"EXPLAIN QUERY PLAN {query}", tuple(values))]))
        return rows(self, query, values)

    monkeypatch.setattr(t3_code._Reader, "rows", explained)
    t3.read()
    assert len(asked) > 15
    for query, plan in asked:
        for step in plan:
            assert not step.startswith("SCAN") or "USING" in step or "pragma_table_info" in step or "VIRTUAL TABLE" in step \
                or step.startswith("SCAN (subquery"), (query, plan)
    cards = next(plan for query, plan in asked if "'user_input_request' AND status" in " ".join(query.split()).replace("''", "'") or "+ordinal" in query)
    assert any("thread_type_idx" in step for step in cards), cards


def test_what_a_limit_leaves_out_is_chosen_by_an_order(t3: T3, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without one, SQLite may give the rows as it finds them, and another version may find others."""
    t3.message("garden", "Water the roses", 9, role="user")
    asked, rows = [], t3_code._Reader.rows
    monkeypatch.setattr(t3_code._Reader, "rows", lambda self, query, values=(): asked.append(query) or rows(self, query, values))
    t3.read()
    limited = [query[:found.start()] for query in asked for found in re.finditer(r"\bLIMIT\b", query)]
    assert len(limited) > 3
    for before in limited:
        while (inner := re.sub(r"\([^()]*\)", "", before)) != before:  # an order inside parentheses is not the one of what is outside
            before = inner
        assert before.rfind("ORDER BY") > before.rfind("WHERE"), before


def test_half_of_an_emoji_does_not_take_the_rest_with_it(t3: T3) -> None:
    """A program that cuts a text by its length may leave half of a pair, which is not text that can be read or printed."""
    t3.task("garden", "kiln", "Fire the kiln \ud83d")
    t3.item("garden", "user_input_request", "waiting", 5, questions=[{"question": "Blue or green? \ud83d"}])
    found = Tree(t3.read().values(), NOW, STRINGS).threads
    assert (found["kiln"].title, found["garden"].questions[0].text, t3.missing) == ("Fire the kiln", "Blue or green?", "")


# --- projects and tasks -----------------------------------------------------------


def test_a_project_is_a_main_conversation_that_is_open(t3: T3) -> None:
    t3.thread("closed", settledAt=at(60 * 24 * 3))
    t3.thread("closed-today", settledAt=at(30))
    t3.thread("archived", archived=at(5))
    t3.thread("branch", parent="garden", relation="fork")
    t3.thread("aside", parent="garden", relation="fork", lineage={"sideChat": True})
    found = t3.read()
    assert {name: thread.status for name, thread in found.items()} == {"garden": "idle", "closed-today": "done", "branch": "idle"}
    assert all(not thread.parent for thread in found.values())
    assert found["garden"].link == "t3code://threads/env-1/garden"


def test_a_conversation_beside_is_a_task_while_it_works(t3: T3) -> None:
    t3.thread("aside", parent="garden", relation="fork", lineage={"sideChat": True})
    t3.run("aside", ago=3)
    assert t3.states() == {"aside": ("working", "")}


def test_a_task_of_a_closed_conversation_still_has_its_project(t3: T3) -> None:
    t3.thread("closed", "The shed", settledAt=at(60 * 24 * 3))
    t3.thread("roof", parent="closed")
    t3.run("roof")
    found = t3.read()
    assert found["roof"].parent == "closed" and (found["closed"].title, found["closed"].parent) == ("The shed", "")


def test_many_requests_to_one_conversation_are_one_task(t3: T3) -> None:
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln", "Fire the kiln", status="completed", ago=300, ended=200)
    t3.task("garden", "kiln", "Fire it again", ago=90)
    t3.task("garden", "kiln", "And the plates", ago=10)
    t3.run("kiln", ago=10)
    task = t3.read()["kiln"]
    assert (task.title, task.status, task.since) == ("And the plates", "working", t3_code.moment(at(90)))


def test_what_ended_today_is_there_and_the_rest_is_not(t3: T3) -> None:
    t3.task("garden", "pots", "Paint the pots", status="completed", ago=100, ended=50, result="The pots are blue now. Merged in #12.")
    t3.task("garden", "fence", status="failed", ago=100, ended=40)
    t3.task("garden", "yesterday", status="completed", ago=60 * 30, ended=60 * 20)
    t3.task("garden", "stopped", status="cancelled", ago=100, ended=40)
    t3.task("garden", "helper", status="completed", ago=100, ended=40, origin="provider_native")
    found = t3.read()
    assert {name: found[name].status for name in found if name != "garden"} == {"pots": "done", "fence": "failed"}
    assert (found["pots"].said, found["pots"].ended_at, found["pots"].model) == ("The pots are blue now.", t3_code.moment(at(50)), "model-a")


def test_no_conversation_that_is_open_is_left_out(t3: T3) -> None:
    for index in range(30):
        t3.thread(f"plot-{index}", updated=100 + index)
    t3.message("plot-29", "The beds are dug.\nI need you to: choose the plants", 60)
    t3.item("plot-28", "user_input_request", "waiting", 50, questions=[{"question": "Blue pots?"}])
    found = t3.read()
    assert {name: one.questions[0].text for name, one in found.items() if one.questions} == {"plot-28": "Blue pots?", "plot-29": "Choose the plants"}
    assert len(found) == 31 and t3.missing == ""


def test_a_task_of_a_task_has_no_last_level(t3: T3) -> None:
    names = ["garden", "one", "two", "three", "four", "five", "six"]
    for above, below in zip(names, names[1:]):
        t3.thread(below, parent=above)
        t3.task(above, below)
    t3.task("six", "two")  # two that opened each other do not hang it
    t3.item("six", "user_input_request", "waiting", 5, questions=[{"question": "Blue pots?"}])
    found = t3.read()
    assert set(found) == set(names)
    assert found["six"].questions[0].text == "Blue pots?" and [found[name].parent for name in names] == ["", *names[:-1]]
    assert Tree(found.values(), NOW, STRINGS).project_state(found["garden"]) == "needs_you"


def test_two_that_work_and_opened_each_other_stay_in_their_project(t3: T3) -> None:
    t3.thread("one", parent="garden")
    t3.thread("two", parent="one")
    for above, below in (("garden", "one"), ("one", "two"), ("two", "one")):
        t3.task(above, below)
    for name in ("one", "two"):
        t3.run(name)
    t3.item("two", "user_input_request", "waiting", 5, questions=[{"question": "Blue pots?"}])
    found = t3.read()
    assert [found[name].parent for name in ("garden", "one", "two")] == ["", "garden", "one"]
    assert Tree(found.values(), NOW, STRINGS).project_state(found["garden"]) == "needs_you"


# --- what each task is doing ---------------------------------------------------------


def test_a_command_of_this_turn_is_waited_for_and_one_left_by_another_is_not(t3: T3) -> None:
    for name in ("kiln", "oven"):
        t3.thread(name, parent="garden")
        t3.task("garden", name, ago=120)
        run = t3.run(name, ago=120)
        t3.item(name, "command_execution", "running", 80, run=run if name == "kiln" else "an-old-run", description="Fire the plates")
    assert t3.states() == {"kiln": ("waiting", "a command: Fire the plates"), "oven": ("stuck", "")}


def test_a_turn_that_ended_waits_for_its_command_or_delivered(t3: T3) -> None:
    for name in ("kiln", "oven", "stove"):
        t3.thread(name, parent="garden")
        t3.task("garden", name, ago=120)
        t3.run(name, "completed", ago=120, ended=70)
    t3.background("kiln", {"description": "Wait for the plates to cool", "awaited": True})
    t3.background("stove", {"description": "Keep the page open"})
    assert t3.states() == {"kiln": ("waiting", "a command: Wait for the plates to cool"), "oven": ("delivered", ""), "stove": ("delivered", "")}


def test_the_queue_is_waited_for(t3: T3) -> None:
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln", ago=120)
    t3.run("kiln", "queued", ago=120)
    assert t3.states() == {"kiln": ("waiting", "its place in the queue")}


def test_the_ones_below_give_the_signs_and_the_steps(t3: T3) -> None:
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln", ago=300, origin="provider_native", moved=290)
    t3.task("kiln", "plates", ago=60, origin="provider_native", moved=2)
    t3.task("kiln", "cups", status="completed", ago=200, ended=100, origin="provider_native")
    tree = Tree(t3.read().values(), NOW, STRINGS)
    kiln = tree.threads["kiln"]
    assert (tree.state(kiln)[0], kiln.steps, tree.last_sign(kiln), tree.working(kiln)) == ("working", (1, 2), t3_code.moment(at(2)), 2)


def test_a_command_that_runs_without_an_agent_is_work(t3: T3) -> None:
    item = t3.item("garden", "command_execution", ago=45)
    t3.background("garden", {"description": "Tune the four pumps", "itemId": item, "awaited": True}, {"description": None, "itemId": "item-x"})
    found = t3.read()
    machines = [thread for thread in found.values() if thread.kind == "machine"]
    assert [(one.title, one.parent, one.since) for one in machines] == [
        ("Tune the four pumps", "garden", t3_code.moment(at(45))), ("A command on this computer", "garden", None)]
    assert Tree(found.values(), NOW, STRINGS).project_state(found["garden"]) == "working"


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_a_machine_task_never_uses_its_command_as_a_title(t3: T3, language: str) -> None:
    strings = WORK_STRINGS[language]
    script = "R=~/some/folder/file.txt\ncat $R"
    item = t3.item("garden", "command_execution", command="water flowers")
    t3.background("garden", {"description": script, "itemId": "a", "awaited": True},
                  {"description": "water plants", "command": "water plants", "itemId": "b"},
                  {"description": "Check the soil", "command": "water plants", "itemId": "c"},
                  {"description": "water flowers", "itemId": item})
    found = t3_code.read_agents(strings, DAY, file=t3.file, seconds=30).threads
    assert [task.title for task in found if task.kind == "machine"] == [
        strings["machine"], strings["machine"], "Check the soil", strings["machine"]]
    assert all("file.txt" not in task.waits_for for task in found)


@pytest.mark.parametrize(("description", "command", "show"), [
    ("git mostra as mudanças da semana", "git log --since=1.week", True),
    ("python confere os dados da planilha", "python validar.py", True),
    ("git mostra as mudanças da semana", None, True),
    ("python confere os dados da planilha", None, True),
    ("Check the --help text", "tool --help", True),
    ("water plants", "water plants", False),
    ("R=~/some/folder/file.txt", 'R=~/some/folder/file.txt\ncat "$R"', False),
    ("cat ~/some/folder/file.txt", None, False),
    ("cat /tmp/garden", None, False),
    ("cat ./notes", None, False),
    ("git log --since=1.week", None, False),
    ("R=~/some/folder/file.txt", None, False),
    ("ls | sort", None, False),
    ("build && test", None, False),
])
def test_a_command_and_its_description_in_the_title_and_wait(t3: T3, description, command, show):
    t3.background("garden", {"description": description, "command": command, "itemId": "a", "awaited": True})
    found = t3.read()
    machine = next(task for task in found.values() if task.kind == "machine")
    assert machine.title == (description if show else STRINGS["machine"])
    assert found["garden"].waits_for == (STRINGS["command_named"].format(title=description) if show else STRINGS["command"])


def test_a_command_of_a_helper_is_not_one_more_task_and_the_helper_may_be_waiting_for_it(t3: T3) -> None:
    t3.thread("kiln", parent="garden")
    for name, origin in (("digger", "provider_native"), ("kiln", "app_owned")):
        t3.task("garden", name, ago=120, origin=origin)
    assert t3.states() == {"digger": ("stuck", ""), "kiln": ("delivered", "")}
    t3.background("garden", {"description": "Fill the pond"})  # the main conversation has no item for it, and T3 Code does not say whose it is
    assert t3.states() == {"digger": ("waiting", "a command"), "kiln": ("delivered", "")}


def test_the_label_of_a_command_may_be_a_whole_script_with_a_key(t3: T3) -> None:
    script = "Check the pumps one by one and write what each of them says in the notebook. " * 9
    t3.background("garden", {"description": script, "itemId": "a"}, {"description": f"{script} curl -H {SECRET}", "itemId": "b"})
    titles = [thread.title for thread in t3.read().values() if thread.kind == "machine"]
    assert titles[0] == "Check the pumps one by one and write what each of them says in the notebook"
    assert titles[1] == STRINGS["hidden"]


def test_a_main_conversation_whose_last_turn_failed_stopped(t3: T3) -> None:
    t3.run("garden", "completed", ago=100, ended=90)
    t3.run("garden", "failed", ago=50, ended=40)
    found = t3.read()
    assert Tree(found.values(), NOW, STRINGS).project_state(found["garden"]) == "stuck"


# --- questions ------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "payload", "text", "why"), [
    ("user_input_request", {"questions": [{"header": "Colour", "question": "Blue or **green** pots?"}]}, "Blue or green pots?", ""),
    ("user_input_request", {"questions": [{"question": "Blue?"}, {"question": "Big?"}]}, "Blue?", "And 1 more question there"),
    ("user_input_request", {"questions": [{"question": "Blue?"}] * 3}, "Blue?", "And 2 more questions there"),
    ("user_input_request", {}, "An agent needs something from you to go on", ""),
    ("approval_request", {"prompt": "rm old-pots.txt"}, "An agent asks for permission to go on", "rm old-pots.txt"),
    ("secret_request", {"label": "Code of the gate", "reason": "The gate is locked"}, "Code of the gate", "The gate is locked"),
    ("link_request", {"title": "Link the shed", "reason": "To use its computer"}, "Link the shed", "To use its computer"),
    ("approval_request", {"prompt": f"curl {SECRET}"}, "An agent asks for permission to go on", STRINGS["hidden"]),
])
def test_an_open_question_waits_for_the_person(t3: T3, kind: str, payload: dict, text: str, why: str) -> None:
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln")
    t3.item("kiln", kind, "waiting", 12, run=t3.run("kiln"), **payload)
    t3.item("garden", kind, "completed", 12, **payload)
    found = t3.read()
    tree = Tree(found.values(), NOW, STRINGS)
    assert [(one.text, one.why, one.since) for one in found["kiln"].questions] == [(text, why, t3_code.moment(at(12)))]
    assert found["kiln"].questions[0].short == ("Colour" if "green" in text else "")
    assert found["garden"].questions == [] and tree.project_state(found["garden"]) == "needs_you"
    assert tree.state(found["kiln"]) == ("waiting", "your answer")


def needs(t3: T3, name: str = "garden") -> list[tuple[str, Any]]:
    return [(one.text, one.since) for one in t3.read()[name].questions]


def test_what_an_agent_needs_waits_until_the_person_says_something_there(t3: T3) -> None:
    t3.message("garden", "I need you to: water the lilies", 90)
    t3.message("garden", "Go on", 80, role="user")
    assert needs(t3) == []
    t3.message("garden", "The gate is locked.\n\n**I need you to:** open the gate.", 70)
    t3.message("garden", "Watched it again.\nI need you to: open the gate", 60)
    t3.message("garden", "I need you to: choose a colour, and then I paint\n" + "Meanwhile I dig.\n" * 6, 55)  # not at the end
    t3.message("garden", "I need you to: nothing", 50)
    t3.message("garden", "The task ended", 45, role="user", by="agent")
    t3.message("garden", "The pump is new", 44, role="user", notification={"source": {"kind": "monitor"}})
    t3.message("garden", "Six pots are ready.\nFor you: Six blue pots", 40)
    assert needs(t3) == [("Open the gate", t3_code.moment(at(60)))]
    assert Tree(t3.read().values(), NOW, STRINGS).project_state(t3.read()["garden"]) == "needs_you"
    t3.message("garden", "It is open", 30, role="user")
    assert needs(t3) == []


def test_only_the_person_answers_even_in_a_child(t3: T3) -> None:
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln", ago=60)
    t3.message("kiln", "Fire the plates", 60, role="user", by="agent")
    t3.message("kiln", "It is cold.\nI need you to: buy gas", 50)
    assert needs(t3, "kiln") == [("Buy gas", t3_code.moment(at(50)))]
    assert t3.states() == {"kiln": ("waiting", "your answer")}
    t3.message("kiln", "Use wood", 40, role="user", by="agent")
    assert needs(t3, "kiln") == [("Buy gas", t3_code.moment(at(50)))]
    t3.message("kiln", "Use wood", 30, role="user")
    assert needs(t3, "kiln") == [] and t3.states() == {"kiln": ("delivered", "")}


def test_what_an_agent_needs_waits_since_the_beginning_when_the_person_never_spoke(t3: T3) -> None:
    """A conversation that another agent opened. The need is of the day before, and midnight does not answer it."""
    yesterday = 60 * 20
    t3.message("garden", "Dig the beds", yesterday + 9, role="user", by="agent")
    t3.message("garden", "The beds are dug.\nI need you to: choose the plants", yesterday)
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln", ago=yesterday)
    t3.message("kiln", "It is cold.\nI need you to: buy gas", yesterday)
    assert needs(t3) == [("Choose the plants", t3_code.moment(at(yesterday)))]
    assert needs(t3, "kiln") == [("Buy gas", t3_code.moment(at(yesterday)))]


def test_the_last_word_of_the_person_is_found_behind_any_number_of_others(t3: T3) -> None:
    t3.message("garden", "I need you to: open the gate", 3100)
    t3.message("garden", "It is open", 3000, role="user")
    t3.message("garden", "I need you to: choose the plants", 2000)
    t3.run_sql(f"""WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 450)
        INSERT INTO {P}messages (message_id, thread_id, role, streaming, created_at, updated_at, payload_json)
        SELECT 'note-' || i, 'garden', 'user', 0, '{at(1000)}', '{at(1000)}', '{{"text": "A task ended", "createdBy": "agent"}}' FROM n""")
    for index in range(12):
        t3.message("garden", "/compact", 900 - index, role="user")  # an order to the program answers nothing
    assert needs(t3) == [("Choose the plants", t3_code.moment(at(2000)))]
    assert [one.text for one in t3.read()["garden"].asked] == ["It is open"]


def test_no_need_is_left_out_for_coming_after_many(t3: T3) -> None:
    for index in range(25):
        t3.message("garden", "The guide says to end with «I need you to: …».\n" + "One more line.\n" * 6, 200 - index)
    wanted = ["Open the gate", "Buy gas", "Choose the plants", "Call the shop", "Sign the paper", "Pay the water", "Read the map"]
    for index, text in enumerate(wanted):
        t3.message("garden", f"{'I NEED YOU TO' if index % 2 else 'I need you to'}: {text}.", 100 - index)
    [latest] = t3.read()["garden"].questions
    assert [q.text for q in latest.earlier] + [latest.text] == wanted


def test_a_conversation_beside_that_rests_is_a_task_only_when_it_waits_for_the_person(t3: T3) -> None:
    for name in ("aside", "other"):
        t3.thread(name, parent="garden", relation="fork", lineage={"sideChat": True})
        t3.message(name, "Which pots?", 90, role="user")
    t3.message("aside", "There are none.\nI need you to: buy six pots", 80)
    t3.message("other", "The blue ones.", 80)
    assert t3.states() == {"aside": ("waiting", "your answer")} and needs(t3, "aside") == [("Buy six pots", t3_code.moment(at(80)))]
    t3.message("aside", "Bought", 70, role="user")
    assert t3.states() == {}
    t3.item("other", "user_input_request", "waiting", 60, questions=[{"question": "Six or eight?"}])
    assert t3.states() == {"other": ("waiting", "your answer")} and needs(t3, "other") == [("Six or eight?", t3_code.moment(at(60)))]


def test_a_question_keeps_what_it_has_between_backticks(t3: T3) -> None:
    t3.item("garden", "user_input_request", "waiting", 20, questions=[{"question": "Can I pay `rent` or ``water`` now?"}])
    t3.message("garden", "The `gate` is locked.\nI need you to: answer `visa`", 10)
    assert [(one.text, one.codes) for one in t3.read()["garden"].questions] == [
        ("Can I pay rent or water now?", ("rent", "water")), ("Answer visa", ("visa",))]


# --- words -----------------------------------------------------------------------------


def test_the_line_for_the_person_goes_before_any_other_word(t3: T3) -> None:
    result = "The branch is merged. The pots are blue now.\n\nFor you: Six blue pots\nPR https://github.com/o/r/pull/3"
    t3.task("garden", "pots", status="completed", ago=100, ended=50, result=result)
    t3.thread("kiln", parent="garden")
    t3.task("garden", "kiln")
    t3.message("kiln", result, 9)
    t3.thread("roof", settledAt=at(20))
    t3.message("roof", "The roof is dry.\nFor you: No more leaks.", 25)
    run = t3.run("garden", "completed", 100, 80)
    t3.message("garden", "Water the roses", 100, role="user", run=run)
    t3.message("garden", "I looked for the hose. " * 20, 90, run=run)
    t3.message("garden", "For you: The roses are watered", 81, run=run)
    found = t3.read()
    assert {name: (one.line, one.said) for name, one in found.items()} == {
        "pots": ("Six blue pots", "The pots are blue now."), "kiln": ("Six blue pots", "The pots are blue now."),
        "roof": ("No more leaks", "The roof is dry."), "garden": ("The roses are watered", "")}
    assert found["garden"].asked[0].answer == "The roses are watered"


def test_the_requests_of_the_person_and_what_came_back(t3: T3) -> None:
    first, second, third = t3.run("garden", "completed", 100, 80), t3.run("garden", "completed", 70, 60), t3.run("garden", ago=50)
    t3.message("garden", "Water the roses", 100, role="user", run=first)
    t3.message("garden", "I am looking for the hose.", 95, run=first)
    t3.message("garden", "The roses are watered. They were dry.", 81, run=first)
    t3.message("garden", "And the lilies", 61, role="user", run=second)  # the turn ended without a word about it
    t3.message("garden", "A task ended.", 55, role="user", by="agent", run=third)
    t3.message("garden", "Now the lilies.", 45, run=third)
    t3.message("garden", "/compact", 44, role="user", run=third)
    t3.message("garden", "A notice", 43, role="user", run=third, notification={"source": {"kind": "system"}})
    t3.message("garden", "", 1, role="user", run=third, attachments=[{"name": "garden"}])
    asked = t3.read()["garden"].asked
    assert [(one.text, one.seen, one.answer, one.answered_at) for one in asked] == [
        ("(an attachment)", False, "", None),
        ("And the lilies", True, "", None),
        ("Water the roses", True, "The roses are watered. They were dry.", t3_code.moment(at(81))),
    ]


def test_a_long_request_without_a_line_break_is_not_an_attachment(t3: T3) -> None:
    run = t3.run("garden", "completed", 100, 80)
    t3.message("garden", "Change the gate. " + "Tell me the price of each pot. " * 250, 100, role="user", run=run)
    t3.message("garden", "The gate is new. " + "Each pot costs six. " * 400, 90, run=run)
    garden = t3.read()["garden"]
    assert garden.asked[0].text.startswith("Change the gate. Tell me") and garden.asked[0].answer.startswith("The gate is new. Each")
    assert garden.said.startswith("The gate is new. Each")


def test_a_passage_that_the_person_marked_is_what_they_wrote_about_it(t3: T3) -> None:
    link = "t3-citation://v1/env-1/garden/message%3A1?text=a+long+passage&start=1&comment=Too+dark%2C+please&suffix=x"
    t3.message("garden", f"[Assistant quote]({link}) [Assistant quote]({link.replace('Too+dark%2C+please', '')})\nThe rest is good", 5, role="user")
    assert t3.read()["garden"].asked[0].text == "Too dark, please. The rest is good"


def test_the_answers_to_a_card_are_counted(t3: T3) -> None:
    t3.item("garden", "user_input_request", "completed", 20, questions=[{"question": "Blue or green pots?"}, {"question": "How many?"}])
    t3.message("garden", "Blue or green pots?: Blue\nHow many?: Six", 19, role="user")
    assert t3.read()["garden"].asked[0].text == "You answered 2 questions"


def test_what_was_said_has_no_words_of_the_trade_and_no_secret(t3: T3) -> None:
    t3.thread("kiln")
    t3.message("garden", "## Report\n\nPR #12 merged at `main`. The roses are watered and the hose is back in the shed.\n\n- The lilies come next.\n"
                         + "- The commit 1a2b3c4d5 has the rest.\n" * 9, 9)
    t3.message("garden", "Working on it.", 3)
    t3.message("kiln", f"The key of the kiln is {SECRET}. " + "The plates are ready. " * 12, 3)
    found = t3.read()
    assert found["garden"].said == "The roses are watered and the hose is back in the shed. The lilies come next."
    assert (found["garden"].said_at, found["kiln"].said) == (t3_code.moment(at(9)), STRINGS["hidden"])


def test_the_proposals_that_a_conversation_opened(t3: T3) -> None:
    def pull(number: int, state: str, **snapshot: Any) -> dict[str, Any]:
        return {"url": f"https://github.com/o/r/pull/{number}", "snapshot": {"title": f"P{number}", "state": state, "updatedAt": at(7), **snapshot}}

    t3.thread("shed", pullRequests=[pull(1, "open"), pull(2, "open", isDraft=True), pull(3, "merged", mergedAt=at(9)),
                                    pull(4, "merged", mergedAt=at(60 * 40)), pull(5, "closed")])
    assert [(one.title, one.state) for one in t3.read()["shed"].proposals] == [("P1", "open"), ("P2", "draft"), ("P3", "merged")]


def test_only_the_address_of_a_proposal_is_one_and_it_brings_nothing_else(t3: T3) -> None:
    addresses = [*NOT_PROPOSALS, f"https://github.com/o/r/pull/6/files?key={SECRET}", "https://github.com/o/r/pull/7"]
    t3.thread("shed", pullRequests=[{"url": address, "snapshot": {"title": None, "state": "open", "updatedAt": at(7)}} for address in addresses])
    assert [(one.title, one.link) for one in t3.read()["shed"].proposals] == [
        ("https://github.com/o/r/pull/6", "https://github.com/o/r/pull/6"), ("https://github.com/o/r/pull/7", "https://github.com/o/r/pull/7")]


def test_what_each_project_spent_today(t3: T3) -> None:
    (t3.file.parent / "usage-model-rates.json").write_text(json.dumps({"document": {
        "model-a": {"input_cost_per_token": 10, "output_cost_per_token": 100, "cache_read_input_token_cost": 1, "cache_creation_input_token_cost": 20},
        "model-c": {"other": 1}}}), encoding="utf-8")
    t3.thread("kiln", parent="garden")
    t3.thread("shed")
    t3.turn("kiln", inputTokens=100, cachedInputTokens=60, cacheCreationTokens=10, outputTokens=2)
    t3.turn("garden", ago=60 * 20, inputTokens=999)
    t3.turn("shed", inputTokens=5)
    t3.turn("shed", model="model-c", inputTokens=5)
    found = t3.read()
    assert found["garden"].spent == (30 * 10 + 60 + 200 + 200, True) and found["shed"].spent == (50, False)


def test_comments_keep_their_own_passage_beyond_the_five_visible_messages(t3: T3) -> None:
    from urllib.parse import urlencode

    def citation(number):
        query = urlencode({"text": f"Agent {number}?", "comment": f"My answer {number}."})
        return f"[Quote](t3-citation://v1/env-1/garden/msg?{query})"

    text = " ".join(citation(n) for n in range(4))
    t3.message("garden", text, 30, role="user")
    for minute in range(10, 20):
        t3.message("garden", "Continue", minute, role="user")
    t3.message("garden", text, 8, role="user", by="agent")
    t3.message("garden", text, 7, role="user", notification={"source": "system"})
    t3.message("garden", "Necesito de ti: agua", 5)
    t3.message("garden", "Preciso de você: luz", 3)
    t3.message("garden", "[T3 Code: sent by another agent] Keep going", 2, role="user")
    thread = t3.read()["garden"]
    assert [(row.quote, row.text) for row in thread.comments] == [(f"Agent {n}?", f"My answer {n}.") for n in range(4)]
    assert len(thread.asked) == 5
    [question] = thread.questions
    assert question.text == "Luz" and [row.text for row in question.earlier] == ["Agua"]


def test_a_missing_link_and_a_timeout_after_tasks_are_partial(t3: T3, monkeypatch: pytest.MonkeyPatch) -> None:
    (t3.file.parent / "environment-id").unlink()
    assert t3.read()["garden"].link is None and t3.missing == "agents_links"

    def timeout(*_):
        error = sqlite3.OperationalError(SECRET)
        error.sqlite_errorcode = 9
        raise error

    monkeypatch.setattr(t3_code._Reader, "read_words", timeout)
    assert t3.read()["garden"].title == "The garden" and t3.missing == "agents_partial_timeout"


def test_only_unchanged_words_are_reused_and_cards_stay_live(t3: T3, monkeypatch: pytest.MonkeyPatch) -> None:
    t3.message("garden", "I need you to: open the gate", 30)
    before = t3.read()
    t3.item("garden", "user_input_request", "waiting", 25, questions=[{"question": "Blue?"}])
    with monkeypatch.context() as patch:
        patch.setattr(t3_code._Reader, "requests", lambda *_: pytest.fail("unchanged messages"))
        same = t3_code.read_agents(STRINGS, DAY, file=t3.file, known=before)
        assert [row.text for row in same.threads[0].questions] == ["Blue?", "Open the gate"]
    t3.message("garden", "Done", 15, role="user")
    changed = t3_code.read_agents(STRINGS, DAY, file=t3.file, known=before)
    assert [row.text for row in changed.threads[0].questions] == ["Blue?"]
    assert changed.threads[0].asked[0].text == "Done"


def test_review_all_lines_in_one_message_and_empty_user(t3: T3):
    t3.message("garden", "I need you to: pay\nPreciso de você: escolher\nI need you to: plant", 20)
    t3.message("garden", "  ", 10, role="user")
    [current] = t3.read()["garden"].questions
    assert current.text == "Plant"
    assert [r.text for r in current.earlier] == ["Pay", "Escolher"]


def test_review_first_replies_survive_followups(t3: T3):
    t3.message("garden", "I need you to: pay `pot`", 40)
    t3.message("garden", "Yes", 30, role="user")
    t3.message("garden", "I need you to: choose `gate`", 25)
    t3.message("garden", "No", 20, role="user")
    t3.message("garden", "Please continue", 10, role="user")
    assert t3.read()["garden"].replies == {"pot": t3_code.moment(at(30)), "gate": t3_code.moment(at(20))}


@pytest.mark.parametrize("coded", [False, True])
def test_round_two_first_reply_matches_decoded_request(t3, coded, tmp_path, monkeypatch):
    from test_work import Desk, item, today

    desk = Desk(monkeypatch, tmp_path)
    text = "Choose `pot`" if coded else "Pay the pot?"
    t3.message("garden", "I need you to: " + text, 40)
    t3.run_sql(f"UPDATE {P}messages SET payload_json=replace(payload_json,'`','\\u0060')")
    t3.message("garden", "Yes", 30, role="user")
    t3.message("garden", "Next", 20, role="user")
    desk.threads = [t3.read()["garden"]]
    desk.wiki = today(item("pot"))
    assert desk.read()["needs_you"][0]["maybe_answered"]["at"] == "2026-03-18T14:30:00+00:00"
    desk.wiki = today(item("pot"), item("other", question="Pay the pot?"))
    assert sum(bool(r["maybe_answered"]) for r in desk.read()["needs_you"]) == int(coded)


def test_a_task_that_the_person_brought_is_found_in_any_message(t3: T3) -> None:
    line = "wiki-viva: wiki-one/clay/item/kiln%20door"
    def delegated() -> list[tuple]:
        found = t3_code.read_agents(STRINGS, DAY, file=t3.file, seconds=30).delegated
        return [(d.thread, d.repo_id, d.project, d.kind, d.id, d.closed) for d in found]

    assert delegated() == []
    t3.message("garden", "Water the roses", 90, role="user")
    t3.message("garden", f"Now this one\n\n{line}\n", 9, role="user")
    t3.message("garden", f"Again\n{line}", 3, role="user")
    task = ("garden", "wiki-one", "clay", "item", "kiln door", False)
    assert delegated() == [task]
    # A closed conversation still counts, and the ones of an agent never do
    t3.thread("old", f"The key is {SECRET}", archived=at(1))
    t3.message("old", "wiki-viva: wiki-one/~/project/~", 8, role="user")
    t3.thread("helper", parent="garden")
    t3.message("helper", line, 7, role="user")
    t3.message("garden", "wiki-viva: wiki-one/clay/item/other", 2, role="user", by="agent")
    t3.message("garden", "wiki-viva: wiki-one/clay/item/other", 2)
    # Neither do the ones that only talk about the line
    t3.message("garden", "What is wiki-viva: wiki-one/clay/item/other for?", 1, role="user")
    assert delegated() == [task, ("old", "wiki-one", "~", "project", "~", True)]
    found = t3_code.read_agents(STRINGS, DAY, file=t3.file, seconds=30).delegated
    assert found[1].title == STRINGS["hidden"] and found[0].link == "t3code://threads/env-1/garden"
    # A copy of a conversation is a main one, and a side question is not
    t3.thread("branch", parent="garden", relation="fork")
    t3.message("branch", line, 1, role="user")
    assert delegated()[-1] == ("branch", *task[1:])


def test_a_task_brought_long_ago_or_to_a_conversation_out_of_the_scope_is_not_read(t3: T3) -> None:
    t3.message("garden", "wiki-viva: wiki-one/clay/item/kiln", 9, role="user")
    t3.thread("past", updated=60 * 24 * 31)
    t3.message("past", "wiki-viva: wiki-one/clay/item/kiln", 60 * 24 * 31, role="user")
    assert [d.thread for d in t3_code.read_agents(STRINGS, DAY, file=t3.file, seconds=30).delegated] == ["garden"]
    assert t3_code.read_agents(STRINGS, DAY, file=t3.file, seconds=30, agent_projects=()).delegated == []
