"""Read the conversations of T3 Code from the file where it keeps them on this computer.

The Desk uses the T3 CLI separately for confirmed replies. This reader needs
the full project and task tree. The file is internal and may
change with any version, so the columns are checked first, and a file that is not
understood is said to be unread. It can have tens of gigabytes and it is in use:
this opens it for reading only, asks through the indexes that T3 Code has, takes
few rows and stops at a deadline.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Collection, Mapping
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from wiki_core.work_agents import (
    LAST_LINES, OPEN, Agents, Asked, Comment, Delegated, Question, Thread, Unread, brief, codes_in, in_plain_words, line_for_person, need_of_person,
    subject_refs, visible,
)
from wiki_core.work_proposals import proposal
from wiki_core.work_text import WORK_STRINGS

# The deadline is the only limit to how many conversations, levels of tasks and needs are read, because it says so when it cuts.
SECONDS = 1.8
ASKED = 5  # how many requests of the person are read in each conversation
COMMENT_ROWS = 40  # recent human messages, independently of the five requests shown
SAID_ROWS = 8
LONG_MESSAGE = 200
COMMAND_LETTERS = 80

_P = "orchestration_v2_projection_"
COLUMNS = {
    f"{_P}threads": {"thread_id", "title", "updated_at", "archived_at", "deleted_at", "payload_json"},
    f"{_P}runs": {"run_id", "thread_id", "ordinal", "status", "requested_at", "completed_at"},
    f"{_P}subagents": {"subagent_id", "thread_id", "child_thread_id", "origin", "status", "started_at", "completed_at",
                       "updated_at", "payload_json"},
    f"{_P}messages": {"message_id", "thread_id", "run_id", "role", "streaming", "created_at", "updated_at", "payload_json"},
    f"{_P}turn_items": {"turn_item_id", "thread_id", "run_id", "ordinal", "type", "status", "updated_at", "payload_json"},
    f"{_P}provider_threads": {"thread_id", "payload_json"},
}
# Written as T3 Code writes them, because an index on an expression serves only the same expression.
_ACTIVE_RUNS = "('queued', 'preparing', 'starting', 'running', 'waiting')"
_OPEN_ITEMS = "('pending', 'running', 'waiting')"
_REQUESTS = ("user_input_request", "approval_request", "secret_request", "link_request")
_DELEGATED_DAYS = 30  # as long as the file that goes with the message
_DELEGATED_RE = re.compile(r"^wiki-viva: ([\w.-]+)/([^/\s]+)/(item|action|agent|project)/(\S+)[ \t\r]*$", re.MULTILINE)
_CITATION_RE = re.compile(r"\[[^\[\]]*\]\((t3-citation://(?:[^\s()]|\([^()\s]*\))*)\)")


def _field(name: str, column: str = "payload_json") -> str:
    return f"CASE WHEN json_valid({column}) THEN json_extract({column}, '$.{name}') END"


def _pending(column: str) -> str:
    return f"CASE WHEN json_valid({column}) THEN json_array_length({column}, '$.pendingBackgroundTasks') > 0 ELSE 0 END"


def _marks(values: Collection[Any]) -> str:
    return ", ".join("?" * len(values))


def data_file(environ: Mapping[str, str] = os.environ) -> Path:
    home = environ.get("T3CODE_HOME", "").strip()
    return (Path(home).expanduser() if home else Path.home() / ".t3") / "userdata" / "statev2.sqlite"


def moment(text: Any) -> dt.datetime | None:
    try:
        found = dt.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", text))
    except (TypeError, ValueError):
        return None
    return found if found.tzinfo else found.replace(tzinfo=dt.timezone.utc)


def _written(at: dt.datetime) -> str:
    """The moment as T3 Code writes it, so that text can be compared with text."""
    return at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


@dataclass(kw_only=True)
class ScopedThread(Thread):
    """The local identity checked again by the CLI before a direct reply."""

    host_project: str
    host_parent: str | None
    host_relation: str | None


class _Reader:
    def __init__(self, connection: sqlite3.Connection, strings: Mapping[str, Any], day: dt.datetime, environment: str,
                 agent_projects: tuple[str, ...] | None = None) -> None:
        self.connection, self.strings, self.day = connection, strings, _written(day)
        self.environment = environment
        self.agent_projects = agent_projects
        self.scope: dict[str, sqlite3.Row] = {}
        self.threads: dict[str, Thread] = {}
        self.updated: dict[str, str] = {}
        self.runs: dict[str, sqlite3.Row] = {}  # the run that each conversation has now
        self.results: dict[str, str] = {}  # what each task that ended brought
        self.helpers: list[Thread] = []  # the open ones that a model opened by itself
        self.beside: list[Thread] = []  # the conversations beside another one, at rest

    def rows(self, query: str, values: Collection[Any] = ()) -> list[sqlite3.Row]:
        return self.connection.execute(query, tuple(values)).fetchall()

    def check(self) -> None:
        for table, wanted in COLUMNS.items():
            if self.agent_projects is not None and table == f"{_P}threads":
                wanted = wanted | {"project_id"}
            if not wanted <= {row["name"] for row in self.rows("SELECT name FROM pragma_table_info(?)", (table,))}:
                raise Unread("agents_version")

    def restrict(self, projects: tuple[str, ...]) -> None:
        """Resolve identity before reading content, in the same SQLite snapshot.

        Only a complete path from an allowed root can admit a thread. Include
        closed ancestors for active tasks and archived turns for today's costs.
        Neither a task id nor a claimed root alone establishes membership.
        """
        children: dict[str, list[sqlite3.Row]] = {}
        pending = []
        for row in self.rows(
            f"SELECT thread_id, project_id, {_field('lineage.rootThreadId')} AS root,"
            f" {_field('lineage.parentThreadId')} AS parent, {_field('lineage.relationshipToParent')} AS relation"
            f" FROM {_P}threads WHERE project_id COLLATE BINARY IN ({_marks(projects)}) AND deleted_at IS NULL"
            " AND typeof(thread_id) = 'text' AND thread_id <> '' AND json_valid(payload_json)"
            " AND json_type(payload_json, '$.lineage.rootThreadId') = 'text'"
            " AND json_type(payload_json, '$.lineage.parentThreadId') IN ('null', 'text')"
            " AND json_type(payload_json, '$.lineage.relationshipToParent') IN ('null', 'text')", projects):
            if row["root"] == row["thread_id"] and row["parent"] is None and row["relation"] is None:
                pending.append(row)
            elif row["parent"] and row["relation"] in ("subagent", "fork"):
                children.setdefault(row["parent"], []).append(row)
        while pending:
            row = pending.pop()
            self.scope[row["thread_id"]] = row
            pending.extend(child for child in children.pop(row["thread_id"], ()) if child["root"] == row["root"])
        self.connection.create_function("in_scope", 1, self.scope.__contains__)
        self.connection.create_function("scope_parent", 1, lambda key: self.scope[key]["parent"] if key in self.scope else None)

    def conversation(self, key: str, title: str, parent: str = "") -> Thread:
        if self.agent_projects is None:
            return Thread(key, title, self.link(key), parent)
        row = self.scope[key]
        return ScopedThread(key, title, self.link(key), parent, host_project=row["project_id"],
                            host_parent=row["parent"], host_relation=row["relation"])

    def link(self, thread_id: str) -> str | None:
        """The address that T3 Code opens from any program, and not only from its own conversations."""
        return f"t3code://threads/{self.environment}/{thread_id}" if self.environment else None

    # -- the conversations and their tasks --------------------------------------

    def read_projects(self) -> None:
        """The main conversations that are open, and the ones that the person closed today."""
        allowed = ""
        if self.agent_projects is not None:
            self.restrict(self.agent_projects)
            if not self.scope:
                return
            allowed = " AND in_scope(thread_id)"
        settled, relation = _field("settledAt"), _field("lineage.relationshipToParent")
        rows = self.rows(
            f"SELECT thread_id, title, updated_at, {settled} AS settled, {relation} AS relation, {_field('lineage.sideChat')} AS side,"
            f" {_field('lineage.parentThreadId')} AS parent, {_field('lineage.rootThreadId')} AS root, {_field('lastVisitedAt')} AS seen"
            f" FROM {_P}threads WHERE deleted_at IS NULL AND archived_at IS NULL{allowed}"
            f" AND ({settled} IS NULL OR ({settled} >= ? AND {relation} IS NULL)) ORDER BY updated_at DESC", (self.day,))
        if rows and not any(row["root"] for row in rows):
            raise Unread("agents_version")
        self.runs = {row["thread_id"]: row for row in self.rows(
            f"SELECT run_id, thread_id, status, requested_at FROM {_P}runs WHERE status IN {_ACTIVE_RUNS}{allowed} ORDER BY ordinal")}
        for row in rows:
            key = row["thread_id"]
            self.updated[key] = row["updated_at"]
            if row["relation"] and not (row["relation"] == "fork" and not row["side"]):
                thread = self.conversation(key, row["title"], row["parent"] or row["root"] or "")
                thread.status = "working"
                if key in self.runs:
                    self.threads[key] = thread
                elif row["side"]:
                    self.beside.append(thread)
                continue
            thread = self.conversation(key, row["title"])
            thread.seen_at = moment(row["seen"])
            if row["settled"]:
                thread.status, thread.ended_at = "done", moment(row["settled"])
            elif key in self.runs:
                thread.status = "working"
            self.threads[key] = thread
        # A task whose main conversation is closed, or is not one of these, still has to be under something.
        for thread in [thread for thread in self.threads.values() if thread.parent and thread.parent not in self.threads]:
            self.add_parents(thread)

    def add_parents(self, thread: Thread) -> None:
        while thread.parent and thread.parent not in self.threads:
            row = next(iter(self.rows(
                f"SELECT title, {_field('lineage.parentThreadId')} AS parent FROM {_P}threads WHERE thread_id = ?", (thread.parent,))), None)
            if row is None:
                thread.parent = ""
                return
            thread = self.threads[thread.parent] = self.conversation(thread.parent, row["title"], row["parent"] or "")

    def read_tasks(self) -> None:
        """What each conversation asked other agents to do. One conversation may have been asked many times."""
        above = [key for key, thread in self.threads.items() if thread.status != "done" and not thread.parent]
        beside = [key for key, thread in self.threads.items() if thread.parent]  # at work, and maybe not asked by any row
        of_projects, known = True, set()
        allowed = " AND scope_parent(child_thread_id) = thread_id" if self.agent_projects is not None else ""
        while above:
            below, steps = [], {}
            rows = self.rows(
                f"SELECT subagent_id, thread_id, child_thread_id, origin, status, started_at, completed_at, updated_at,"
                f" {_field('title')} AS title, {_field('model')} AS model,"
                f" CASE WHEN status IN ('completed', 'failed') THEN {_field('result')} END AS result FROM {_P}subagents"
                f" WHERE thread_id IN ({_marks(above)}){allowed}" + (" AND (completed_at IS NULL OR completed_at >= ?)" if of_projects else "")
                + " ORDER BY started_at", [*above, *([self.day] if of_projects else [])])
            groups: dict[str, list[sqlite3.Row]] = {}
            for row in rows:
                groups.setdefault(row["child_thread_id"] or row["subagent_id"], []).append(row)
            for key, group in groups.items():
                task = None if key in known else self._task(key, group)
                if task is None or self._is_above(key, task.parent):
                    continue
                is_open = task.status in OPEN
                steps.setdefault(task.parent, []).append(not is_open)
                # What a conversation did with helpers of its own is a step of its work, and not one more thing that is ready.
                if is_open or of_projects and group[-1]["origin"] != "provider_native":
                    self.threads[key] = task
                if is_open:
                    below.append(key)
            if not of_projects:
                for parent, ended in steps.items():
                    self.threads[parent].steps = (sum(ended), len(ended))
            known.update(above)
            above = [key for key in dict.fromkeys([*below, *(beside if of_projects else ())]) if key not in known]
            of_projects = False

    def _is_above(self, key: str, below: str) -> bool:
        """Whether a conversation is above another one already. Two that opened each other are not both a task."""
        seen: set[str] = set()
        while below and below not in seen:
            if below == key:
                return True
            seen.add(below)
            below = self.threads[below].parent if below in self.threads else ""
        return False

    def _task(self, key: str, group: list[sqlite3.Row]) -> Thread | None:
        last, run = group[-1], self.runs.get(key)
        still = [row for row in group if row["status"] in ("pending", "running", "waiting")]
        if run is None and not still and last["status"] not in ("completed", "failed"):
            return None  # somebody cancelled it or interrupted it
        task = self.conversation(key, str(last["title"] or (self.threads[key].title if key in self.threads else "")), last["thread_id"])
        task.model = str(last["model"] or "")
        task.last_sign_at = moment(last["updated_at"])
        if run is None and not still:
            task.status = "done" if last["status"] == "completed" else "failed"
            task.since, task.ended_at = moment(last["started_at"]), moment(last["completed_at"])
            self.results[key] = last["result"] or ""
            return task
        task.since = moment(still[0]["started_at"] if still else run["requested_at"])
        # T3 Code gives a run to the conversations that it opens. One that a model opened by itself has none, and its row moves.
        is_helper = run is None and last["origin"] == "provider_native"
        task.status = "working" if run is not None or is_helper else "resting"
        if is_helper:
            self.helpers.append(task)
        return task

    def read_delegated(self) -> list[Delegated]:
        """The tasks that the person brought to a main conversation, in any message, also after it was closed.

        A task of an agent has a copy of the message, and it was not the person who sent it there.
        """
        if self.agent_projects is not None and not self.scope:
            return []
        allowed = " AND in_scope(t.thread_id)" if self.agent_projects is not None else ""
        since = _written((moment(self.day) or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=_DELEGATED_DAYS))
        found: dict[tuple, Delegated] = {}
        relation = _field("lineage.relationshipToParent", "t.payload_json")
        # By project, because that is the index that also has the conversations that are closed
        homes = [row["project_id"] for row in self.rows(f"SELECT DISTINCT project_id FROM {_P}threads")]
        for row in self.rows(
                f"SELECT t.thread_id, t.title, t.archived_at, {_field('settledAt', 't.payload_json')} AS settled, m.created_at,"
                f" json_extract(m.payload_json, '$.text') AS text FROM {_P}threads t CROSS JOIN {_P}messages m ON m.thread_id = t.thread_id"
                " AND m.role = 'user' AND json_valid(m.payload_json) AND json_extract(m.payload_json, '$.createdBy') = 'user'"
                " AND json_extract(m.payload_json, '$.scheduledTaskId') IS NULL"
                f" WHERE t.project_id IN ({_marks(homes)}) AND t.updated_at >= ? AND t.deleted_at IS NULL{allowed}"
                f" AND ({relation} IS NULL OR {relation} = 'fork' AND COALESCE({_field('lineage.sideChat', 't.payload_json')}, 0) = 0)"
                " AND instr(json_extract(m.payload_json, '$.text'), 'wiki-viva: ') ORDER BY m.created_at", (*homes, since)):
            for repo_id, project, kind, key in _DELEGATED_RE.findall(row["text"]):
                one = Delegated(repo_id, unquote(project), kind, unquote(key), row["thread_id"], visible(row["title"], self.strings["hidden"]),
                                self.link(row["thread_id"]), moment(row["created_at"]), bool(row["archived_at"] or row["settled"]))
                found.setdefault((repo_id, one.project, kind, one.id, one.thread), one)
        return list(found.values())

    # -- signs of life, and what is waited for ------------------------------------

    def read_signs(self) -> None:
        found = {thread.id: thread for thread in (*self.beside, *self.threads.values())}
        alive = [key for key, thread in found.items() if thread.status not in ("done", "failed")]
        for key in alive:
            thread, run = found[key], self.runs.get(key)
            row = next(iter(self.rows(
                f"SELECT updated_at FROM {_P}turn_items WHERE thread_id = ? ORDER BY ordinal DESC LIMIT 1", (key,))), None)
            thread.last_sign_at = max(
                (at for at in (thread.last_sign_at, moment(row and row["updated_at"]), moment(run and run["requested_at"])) if at),
                default=None)
            if run is not None and run["status"] == "queued":
                thread.waits_for = self.strings["queue"]
        for row in self.rows(
                f"SELECT thread_id, run_id, type, updated_at, {_field('description')} AS description, {_field('command')} AS command,"
                f" CASE WHEN type IN {_REQUESTS} THEN payload_json END AS request FROM {_P}turn_items"
                f" WHERE thread_id IN ({_marks(alive)}) AND status IN {_OPEN_ITEMS} ORDER BY updated_at", alive):
            thread, run = found[row["thread_id"]], self.runs.get(row["thread_id"])
            if row["type"] in _REQUESTS:
                thread.questions.append(self._question(row["type"], json.loads(row["request"]), row["updated_at"]))
            # Items of a turn that ended may stay open for ever, so only the ones of the current turn count.
            elif run is not None and row["run_id"] == run["run_id"] and row["type"] in ("command_execution", "dynamic_tool"):
                thread.waits_for = self._command(row)
        for row in self.rows(
                f"SELECT p.thread_id, json_extract(t.value, '$.description') AS description,"
                f" coalesce(json_extract(t.value, '$.command'), {_field('command', 'i.payload_json')}) AS command,"
                f" {_field('startedAt', 'i.payload_json')} AS started,"
                f" json_extract(t.value, '$.itemId') AS item,"
                f" json_extract(t.value, '$.taskId') AS task, json_extract(t.value, '$.awaited') AS awaited FROM {_P}provider_threads p, json_each(p.payload_json, '$.pendingBackgroundTasks') t"
                f" LEFT JOIN {_P}turn_items i ON i.turn_item_id = json_extract(t.value, '$.itemId') AND i.thread_id = p.thread_id"
                f" WHERE {_pending('p.payload_json')} AND p.thread_id IN ({_marks(alive)})", alive):
            thread = found[row["thread_id"]]
            if row["awaited"]:  # else, the agent left it running and goes on without it
                thread.waits_for = thread.waits_for or self._command(row)
            elif row["item"] is None:
                # A helper left it, and T3 Code does not say which one. Any of them may be waiting for it.
                for helper in self.helpers:
                    if helper.parent == thread.id:
                        helper.waits_for = helper.waits_for or self.strings["command"]
                continue
            if not thread.parent:
                self._add_machine(thread, row)

    def _command_title(self, row: sqlite3.Row) -> str:
        """Only infer shell syntax when the provider did not supply the command."""
        text, command = (row["description"] or "").strip(), str(row["command"] or "").strip()
        if command.startswith(text):  # the whole script, or the line that it begins with
            return ""
        title = brief(text, self.strings["hidden"], COMMAND_LETTERS)
        if not command and title != self.strings["hidden"] and re.search(
            r"^[A-Za-z_]\w*=|(?:^|\s)[\"']?(?:~|\.{0,2})/\S|\s--?\w|\||&&", text
        ):
            return ""
        return title.rstrip(".")

    def _command(self, row: sqlite3.Row) -> str:
        title = self._command_title(row)
        return self.strings["command_named"].format(title=title) if title else self.strings["command"]

    def _add_machine(self, project: Thread, row: sqlite3.Row) -> None:
        """A command that a main conversation left running is work, even with no agent beside it."""
        key = f"{project.id}#{row['task'] or row['item']}"
        title = self._command_title(row) or self.strings["machine"]
        self.threads[key] = Thread(key, title, project.link, project.id, kind="machine", status="working",
                                   since=moment(row["started"]))

    def _question(self, kind: str, request: dict[str, Any], updated_at: str) -> Question:
        hidden, why = self.strings["hidden"], str(request.get("reason") or request.get("prompt") or "")
        subjects = [str(request.get(k) or "") for k in ("label", "title", "reason", "prompt", "question")]
        text, short = str(request.get("label") or request.get("title") or "") if kind in ("secret_request", "link_request") else "", ""
        if kind == "user_input_request":
            questions = [row for row in request.get("questions") or [] if isinstance(row, dict)]
            # Only the first question is displayed. Every question can
            # require the owner, regardless of its position in the form.
            subjects.extend(str(q.get(k) or "") for q in questions for k in ("header", "question"))
            text, short = (str(questions[0].get(name) or "") for name in ("question", "header")) if questions else ("", "")
            more = len(questions) - 1
            why = self.strings["more_questions_one" if more == 1 else "more_questions_many"].format(count=more) if more > 0 else ""
        asks = brief(text, hidden) or self.strings["asks_permission" if kind == "approval_request" else "asks_something"]
        return Question(asks, brief(why, hidden), moment(request.get("startedAt") or updated_at), visible(short, hidden),
                        codes_in(text), owner_only=True, owner_refs=subject_refs(*subjects))

    # -- what was said, asked and spent --------------------------------------------

    def say(self, thread: Thread, text: str, at: dt.datetime | None) -> None:
        """What an agent said, in a sentence that anybody understands, and the line that it left for the person."""
        thread.said_at = at
        thread.line, rest = line_for_person(text, self.strings["ready_line"], self.strings["hidden"])
        thread.said = in_plain_words(rest, self.strings["hidden"])

    def read_words(self, thread: Thread) -> None:
        """The last thing that an agent said."""
        rows = self.rows(
            f"SELECT created_at, {_field('text')} AS text FROM {_P}messages WHERE thread_id = ? AND role = 'assistant'"
            " AND streaming = 0 ORDER BY created_at DESC, rowid DESC LIMIT ?", (thread.id, SAID_ROWS))
        rows = [row for row in rows if (row["text"] or "").strip()]
        hidden, start = self.strings["hidden"], self.strings["ready_line"]
        row = next((row for row in rows if len(row["text"]) >= LONG_MESSAGE or line_for_person(row["text"], start, hidden)[0]), rows[0] if rows else None)
        if row is not None:
            self.say(thread, row["text"], moment(row["created_at"]))

    def words_key(self, thread: Thread) -> tuple:
        """Use both message indexes. An agent can speak after the last reply or finish streaming."""
        # UUID order is unrelated to arrival order. Break timestamp ties by
        # local insertion order, but use only the stable message ID for receipts.
        latest = self.rows(f"SELECT message_id, updated_at FROM {_P}messages WHERE thread_id = ? AND role = 'assistant' AND streaming = 0"
                           " ORDER BY created_at DESC, rowid DESC LIMIT 1", (thread.id,))
        user = self.rows(f"SELECT message_id, updated_at FROM {_P}messages WHERE thread_id = ? AND role = 'user'"
                         " ORDER BY updated_at DESC, message_id DESC LIMIT 1", (thread.id,))
        scope = (self.agent_projects, self.environment, tuple(self.scope[thread.id])) if self.agent_projects is not None else None
        return (scope, thread.parent, self.updated.get(thread.id), tuple(self.runs.get(thread.id, ())),
                tuple(latest[0]) if latest else (), tuple(user[0]) if user else ())

    def read_needs(self, thread: Thread, requests: list[sqlite3.Row]) -> None:
        """Keep interactive cards independent. Closing lines supersede earlier closing lines only."""
        starts = tuple(dict.fromkeys([self.strings["needs_line"], *(words["needs_line"] for words in WORK_STRINGS.values())]))
        prefixes = [(start.rstrip(": ").casefold(), start) for start in starts]
        ready = {self.strings["ready_line"], *(words["ready_line"] for words in WORK_STRINGS.values())}
        finishes = [(start.rstrip(": ").casefold(), start) for start in ready]
        people = [row["created_at"] for row in reversed(requests)]
        since = people[-1] if people else ""
        thread.last_person = moment(since)
        # Search the decoded text within the same window as the human messages.
        start_at = people[0] if len(people) == (ASKED if thread.parent else COMMENT_ROWS) else ""
        needs, last_request = [], None
        for row in self.connection.execute(
                f"SELECT message_id, created_at, json_extract(payload_json, '$.text') AS text FROM {_P}messages WHERE thread_id = ? AND created_at > ?"
                " AND role = 'assistant' AND streaming = 0"
                " ORDER BY created_at, rowid", (thread.id, start_at)):
            at = row["created_at"]
            for index, line in enumerate((row["text"] or "").rstrip().splitlines()[-LAST_LINES:]):
                folded = line.casefold()
                # The summary chosen by read_words can change long after the ready line.
                if needs and row["message_id"] != last_request and not needs[-1].completed and any(
                        prefix in folded and line_for_person(line, start, self.strings["hidden"])[0]
                        for prefix, start in finishes):
                    needs[-1].completed = True
                for prefix, start in prefixes:
                    if prefix not in folded:
                        continue
                    need = need_of_person(line, start, self.strings["hidden"], moment(at))
                    if not need:
                        continue
                    if at > since:
                        last_request = row["message_id"]
                        identity = (last_request, index, line)
                        need.event = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                        needs.append(need)
                    elif reply := next((t for t in people if t > at), None):
                        if len(set(need.codes)) == 1:
                            thread.replies[need.codes[0]] = moment(reply)
                        elif not need.codes and not need.text.endswith("…") and need.text != self.strings["hidden"]:
                            thread.text_replies[need.text] = moment(reply)
                    break
        if needs:
            latest = needs.pop()
            latest.earlier = needs
            thread.closing = latest
            thread.questions.append(latest)

    def requests(self, thread: Thread) -> list[sqlite3.Row]:
        """The last things that the person asked in a conversation, the newest first. Most messages "from the user" are of other agents,
        and one such as ``/compact`` is for the program."""
        text = "trim(coalesce(json_extract(payload_json, '$.text'), ''), char(9, 10, 13, 32))"
        rows = self.rows(
            f"SELECT run_id, created_at, {text} AS text, json_array_length(payload_json, '$.attachments') AS files FROM {_P}messages WHERE thread_id = ? AND role = 'user'"
            " AND streaming = 0 AND json_extract(payload_json, '$.createdBy') = 'user' AND json_extract(payload_json, '$.notification') IS NULL"
            f" AND NOT ({text} GLOB '/?*' AND substr({text}, 2) NOT GLOB '*[^-_:a-zA-Z0-9]*')"
            " ORDER BY updated_at DESC, message_id DESC LIMIT ?", (thread.id, COMMENT_ROWS if not thread.parent else ASKED))
        people = []
        for row in rows:
            text, at = row["text"], moment(row["created_at"])
            if not at or (not text and not row["files"]) or text.startswith("[T3 Code:") or ("t3-citation://" in text and not _uncited(text).strip()):
                continue
            people.append(row)
            if "t3-citation://" not in text:
                continue
            for match in _CITATION_RE.finditer(text):
                quote, comment = _citation(match)
                if quote and comment.strip():
                    hidden = self.strings["hidden"]
                    passage, words = visible(quote, hidden), visible(comment, hidden)
                    if hidden not in (passage, words):
                        thread.comments.append(Comment(passage, words, at))
        return sorted(people, key=lambda row: row["created_at"], reverse=True)

    def read_asked(self, thread: Thread, requests: list[sqlite3.Row]) -> None:
        """What the person asked, and how each turn that took one of the requests ended."""
        # The plus keeps SQLite from walking the whole conversation in order, to find a few rows of one type.
        cards = [json.loads(row["questions"]) for row in self.rows(
            f"SELECT {_field('questions')} AS questions FROM {_P}turn_items WHERE thread_id = ? AND type = 'user_input_request'"
            " AND status = 'completed' ORDER BY +ordinal DESC LIMIT 30", (thread.id,)) if row["questions"]]
        starts = {str(card[0].get("question"))[:60]: len(card) for card in cards if card and card[0].get("question")}
        for row in requests[:ASKED]:
            text, at = row["text"], moment(row["created_at"])
            if at is None:
                continue
            count = next((count for start, count in starts.items() if text.startswith(start)), 0)
            if count:
                text = self.strings["answered_one" if count == 1 else "answered_many"].format(count=count)
            asked = Asked(brief(_uncited(text), self.strings["hidden"]) or self.strings["attachment"], at)
            thread.asked.append(asked)
            # The turn that took the request may end without a word, and then the next one that says something answers it.
            first = next(iter(self.rows(
                f"SELECT run_id FROM {_P}messages WHERE thread_id = ? AND created_at > ? AND role = 'assistant' AND streaming = 0"
                " ORDER BY created_at, message_id LIMIT 1", (thread.id, row["created_at"]))), None)
            asked.seen = first is not None
            run = self.runs.get(thread.id)
            if first is None or run is not None and run["run_id"] == first["run_id"]:  # nothing yet, or still at it
                continue
            # Keep the run index, but a fork sharing run ids must not supply this answer.
            for answer in self.rows(
                    f"SELECT created_at, {_field('text')} AS text FROM {_P}messages WHERE run_id = ? AND +thread_id = ? AND role = 'assistant'"
                    " AND streaming = 0 ORDER BY created_at DESC LIMIT 1", (first["run_id"], thread.id)):
                line, rest = line_for_person(answer["text"] or "", self.strings["ready_line"], self.strings["hidden"])
                asked.answer, asked.answered_at = line or brief(rest, self.strings["hidden"]), moment(answer["created_at"])

    def read_failure(self, thread: Thread) -> None:
        """Only the last turn can stall a project. A later turn cannot revive an old reply."""
        if thread.status == "idle":
            row = next(iter(self.rows(f"SELECT status FROM {_P}runs WHERE thread_id = ? ORDER BY ordinal DESC LIMIT 1", (thread.id,))), None)
            if row is not None and row["status"] == "failed":
                thread.status = "failed"
        # Runs change even when the cached messages do not.
        question = thread.closing
        if question and question.since and not question.completed:
            failures = self.rows(
                f"SELECT coalesce(completed_at, requested_at) AS ended FROM {_P}runs"
                " WHERE thread_id = ? AND status = 'failed' ORDER BY ordinal DESC LIMIT 1", (thread.id,))
            if failures and (ended := moment(failures[0]["ended"])):
                thread.closing_failed = ended >= question.since

    def read_proposals(self, keys: list[str]) -> None:
        for row in self.rows(
                "SELECT t.thread_id, json_extract(p.value, '$.url') AS url, json_extract(p.value, '$.snapshot.title') AS title,"
                " json_extract(p.value, '$.snapshot.state') AS state, json_extract(p.value, '$.snapshot.isDraft') AS draft,"
                " json_extract(p.value, '$.snapshot.mergedAt') AS merged, json_extract(p.value, '$.snapshot.updatedAt') AS updated"
                f" FROM {_P}threads t, json_each(t.payload_json, '$.pullRequests') p WHERE t.thread_id IN ({_marks(keys)})"
                " AND (json_extract(p.value, '$.snapshot.state') = 'open' OR json_extract(p.value, '$.snapshot.mergedAt') >= ?)",
                [*keys, self.day]):
            state = "merged" if row["merged"] else "draft" if row["draft"] else "open"
            found = proposal(row["title"], row["url"], state, moment(row["merged"] or row["updated"]), self.strings["hidden"])
            if found:
                self.threads[row["thread_id"]].proposals.append(found)

    def read_spent(self, project: Thread, prices: _Prices) -> tuple[float, bool]:
        """What the turns that ended today cost, and whether it has everything. It serves to compare projects, and not to pay."""
        allowed = " AND in_scope(thread_id)" if self.agent_projects is not None else ""
        keys = [row["thread_id"] for row in self.rows(
            f"SELECT thread_id FROM {_P}threads WHERE {_field('lineage.rootThreadId')} = ? AND updated_at >= ?{allowed}", (project.id, self.day))]
        spent, measured = 0.0, True
        for row in self.rows(
                f"SELECT {_field('turnTokenUsage')} AS used, {_field('model')} AS model FROM {_P}provider_turns"
                f" WHERE thread_id IN ({_marks(keys)}) AND completed_at >= ?", [*keys, self.day]):
            used, price = json.loads(row["used"] or "{}"), prices.of(row["model"])
            if not used or not price:
                measured = False
                continue
            cached, written = used.get("cachedInputTokens") or 0, used.get("cacheCreationTokens") or 0
            new = max(0, (used.get("inputTokens") or 0) - cached - written)
            full = price.get("input_cost_per_token") or 0
            spent += (
                new * full + (used.get("outputTokens") or 0) * (price.get("output_cost_per_token") or 0)
                + cached * (price.get("cache_read_input_token_cost") or full)
                + written * (price.get("cache_creation_input_token_cost") or full))
            measured = measured and used.get("usageStatus") == "complete" and not used.get("hasSubagents")
        return spent, measured


class _Prices:
    """The price list of T3 Code has thousands of models. Only the ones that were used are read."""

    def __init__(self, file: Path) -> None:
        self.text = file.read_text(encoding="utf-8") if file.is_file() else ""
        self.found: dict[str, dict[str, Any]] = {}

    def of(self, model: str | None) -> dict[str, Any]:
        if model and model not in self.found:
            start = self.text.find("{", self.text.find(f"{json.dumps(model)}:") + 1) if f"{json.dumps(model)}:" in self.text else -1
            price = json.JSONDecoder().raw_decode(self.text, start)[0] if start >= 0 else {}
            self.found[model] = price if "input_cost_per_token" in price else {}
        return self.found.get(model or "", {})


@lru_cache(maxsize=1)
def _price_table(file: Path, modified: int) -> _Prices:
    """The multi-megabyte rate table can be reused until the file changes. No messages are cached."""
    return _Prices(file)


def _citation(match: re.Match[str]) -> tuple[str, str]:
    query = parse_qs(urlsplit(match.group(1)).query)
    return " ".join(query.get("text", [])), " ".join(query.get("comment", []))


def _uncited(text: str) -> str:
    """A passage that the person marked is a long address. What they wrote about it is inside."""
    return _CITATION_RE.sub(lambda match: f"\n{_citation(match)[1]}\n", text)


def read_agents(strings: Mapping[str, Any], day: dt.datetime, *, file: Path | None = None,
                seconds: float = SECONDS, known: Mapping[str, Thread] | None = None,
                agent_projects: tuple[str, ...] | None = None) -> Agents:
    """The conversations that are open, with what was done since ``day``. Raises :class:`Unread` when nothing can be read."""
    if agent_projects == ():
        return Agents([])
    file = file or data_file()
    if not file.is_file():
        raise Unread("agents_absent")
    try:
        environment = (file.parent / "environment-id").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        environment = ""
    last = time.monotonic() + seconds
    try:
        with closing(sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True, timeout=0.2)) as connection:
            connection.row_factory = sqlite3.Row
            connection.text_factory = lambda text: text.decode("utf-8", "ignore")  # half of an emoji is not a file that cannot be read
            connection.set_progress_handler(lambda: time.monotonic() > last, 2000)
            connection.execute("PRAGMA query_only = 1")
            connection.execute("BEGIN")  # everything is of one moment, and it ends in a moment, because the file is in use
            reader = _Reader(connection, strings, day, environment if re.fullmatch(r"[\w-]{1,64}", environment) else "", agent_projects)
            reader.check()
            reader.read_projects()
            reader.read_tasks()
            reader.read_signs()
            delegated: list[Delegated] = []
            missing = "agents_words"  # what the answer can go without, when the time ends first
            try:
                _read_words(reader, known or {})
                delegated = reader.read_delegated()
                missing = "agents_spent"
                rates = file.parent / "usage-model-rates.json"
                _read_spent(reader, _price_table(rates, rates.stat().st_mtime_ns if rates.is_file() else 0))
                missing = "" if reader.environment else "agents_links"
            except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError) as error:
                if time.monotonic() >= last or getattr(error, "sqlite_errorcode", None) == getattr(sqlite3, "SQLITE_INTERRUPT", 9):
                    missing = "agents_partial_timeout"
            return Agents(list(reader.threads.values()), missing, delegated)
    except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError):  # its message may have a piece of a conversation
        raise Unread("agents_slow" if time.monotonic() > last else "agents_failed") from None


def _read_words(reader: _Reader, known: Mapping[str, Thread]) -> None:
    threads = [thread for thread in reader.threads.values() if thread.kind == "agent" and thread.status != "done"]
    projects = [thread for thread in threads if not thread.parent]
    tasks = [thread for thread in threads if thread.parent and thread.status in OPEN]
    requests, keys = {}, {}
    # Reuse only the words of an unchanged conversation. The task state, open cards
    # and proposals are always read again. Never keep a partially read exchange.
    beside = [thread for thread in reader.beside if thread.id not in reader.threads]
    for thread in [*projects, *beside, *tasks]:
        key = reader.words_key(thread)
        before = known.get(thread.id)
        if before and before.words_key == key:
            for field in ("asked", "line", "said", "said_at", "last_person", "replies", "text_replies", "comments", "closing"):
                setattr(thread, field, getattr(before, field))
            if thread.closing:
                thread.questions.append(thread.closing)
        else:
            requests[thread.id] = reader.requests(thread)
            reader.read_needs(thread, requests[thread.id])
        keys[thread.id] = key
        if thread.id not in reader.threads and thread.questions:
            thread.status = "resting"
            reader.threads[thread.id] = thread
            reader.add_parents(thread)
    reader.read_proposals([thread.id for thread in threads])
    for thread in projects:
        reader.read_failure(thread)
        if thread.id in requests:
            reader.read_asked(thread, requests[thread.id])
    for key, thread in reader.threads.items():
        if key in reader.results:
            reader.say(thread, reader.results[key], thread.ended_at)
    for thread in [*projects, *tasks, *(thread for thread in reader.threads.values() if thread.status == "done" and not thread.parent)]:
        if thread.id in requests or thread.status == "done":
            reader.read_words(thread)
    for thread in [*projects, *tasks, *beside]:
        thread.words_key = keys[thread.id]


def _read_spent(reader: _Reader, prices: _Prices) -> None:
    projects = [thread for thread in reader.threads.values() if not thread.parent]
    spent = [reader.read_spent(project, prices) for project in projects]
    for project, found in zip(projects, spent):  # all or none, because they are shown as parts of one total
        project.spent = found
