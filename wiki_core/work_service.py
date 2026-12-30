"""Share only the three input readings. Each desk request projects them afresh."""

from __future__ import annotations

import datetime as dt
import hashlib
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from itertools import count
from pathlib import Path
from typing import Any

from wiki_core.config import WikiConfig
from wiki_core.today import owner_zone
from wiki_core.work_agents import Thread
from wiki_core.work import AGENT_READERS, KEEP_PROPOSALS, WorkReader, _agents, _Reading, _strings, _Work, read_t3_code
from wiki_core.work_t3_code import data_file

KEEP_PAGES = 120
KEEP_FAILURE = 10
SHARED = 2  # fallback when file metadata is unavailable
UNCHANGED = 20  # recheck even when the signal is unchanged
MAX_AGENT_AGE = UNCHANGED + 10  # allow one normal replacement before calling a reading stale
PATIENCE = 1.5
_order = count(1)


def _stamp(path: Path) -> tuple[int, ...]:
    try:
        info = path.stat()
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    except OSError:
        return ()


def _agent_signal(config: WikiConfig) -> tuple | None:
    """A hint, never authority. Include SQLite writes that have not reached the main file."""
    if AGENT_READERS.get(config.work["agents"]) is not read_t3_code:
        return None
    path = data_file()
    stamp = _stamp(path)
    return (stamp, _stamp(path.with_name(path.name + "-wal")), _stamp(path.parent / "environment-id")) if stamp else None


class _Part:
    """A single replaceable reading. Assign order before any slow operation."""

    def __init__(self, keep: float) -> None:
        self.keep = keep
        self._last: _Reading | None = None
        self._at, self._busy, self._failed = 0.0, False, False
        self._order, self._since, self._day = 0, 0, None  # of the reading in use, and where its day began
        self._change = threading.Condition()
        self._signal: tuple | None = None
        self.success: dt.datetime | None = None
        self.attempt: dt.datetime | None = None

    def put(self, reading: _Reading, order: int = 0) -> None:
        with self._change:
            # A reading of the day before that ends late is not of this day, whatever else is being read.
            if order and (order < self._order or order < self._since and reading.at.date() != self._day):
                return
            if not order and self._last and reading.at < self._last.at:
                return
            self._order = order or next(_order)
            self.attempt = reading.at
            if reading.state == "ok":
                self.success = reading.at
            self._failed = reading.state == "unread"
            if self._failed and self._last and self._last.value is not None and self._last.at.date() == reading.at.date():
                reading = replace(self._last, state="partial", reason=reading.reason)
            self._last, self._at = reading, time.monotonic()
            self._change.notify_all()

    def begin(self, read: Callable[[], _Reading], day: dt.date, *, signal: tuple | None = None,
              share_recent: bool = False, scoped: bool = False) -> None:
        with self._change:
            if self._day != day:
                self._day, self._since = day, next(_order)
                if self._last and self._last.at.date() != day:
                    self._last = None
            keep = min(self.keep, KEEP_FAILURE) if self._failed else self.keep
            if scoped and (signal is None or signal != self._signal):
                keep = 0
            elif signal is not None and self._last and self._last.state == "ok":
                if signal == self._signal:
                    keep = UNCHANGED
                elif not share_recent:
                    keep = 0
            if self._busy or self._last and time.monotonic() - self._at < keep:
                return
            if scoped:
                # The old membership is no longer evidence, even on failure or a slow replacement.
                self._last = None
            self._busy, order = True, next(_order)
            previous_signal, self._signal = self._signal, signal

        def run() -> None:
            try:
                self.put(read(), order)
            finally:
                with self._change:
                    self._busy = False
                    self._change.notify_all()

        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError:
            with self._change:
                self._busy, self._signal = False, previous_signal

    def get(self, patience: float, *, fresh: bool = False, updating: str = "") -> _Reading | None:
        with self._change:
            self._change.wait_for(lambda: self._last and (not fresh or not self._busy), timeout=max(0.0, patience))
            if (updating and self._last and self._last.state == "ok"
                    and time.monotonic() - self._at > MAX_AGENT_AGE):
                return replace(self._last, state="partial", reason=updating)
            return self._last


class WorkService(WorkReader):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.reply_paths: tuple[Path, ...] = ()
        self.confirmed_reply: Callable[[Thread], tuple[str, dt.datetime] | None] | None = None
        self.routes: dict[str, dict[str, str]] = {}
        self._pages, self._agents, self._pulls = _Part(KEEP_PAGES), _Part(SHARED), _Part(KEEP_PROPOSALS)

    def _locate(self, view: _Work) -> None:
        """Attach locally started conversations only after applying the reader scope."""
        if not self.routes or not view.config.work["executors"]:
            return
        linked: dict[str, list[str]] = {}
        for thread in view.tree.projects:
            if not thread.link:
                continue
            route = self.routes.get(hashlib.sha256(thread.link.encode()).hexdigest())
            if (route and route["provider"] in view.config.work["executors"]
                    and route["provider"] == view.config.work["agents"]
                    and route["host"] == getattr(thread, "host_project", route["host"])):
                linked.setdefault(route["project"], []).append(thread.id)
        if linked:
            from wiki_core.project_looks import project_id
            rules = view.rules or tuple({"id": item["id"], "contexts": (item["id"],)}
                                        for item in view.fields["project_catalog"])
            view.rules = tuple({**row, "conversations": (*row.get("conversations", ()), *linked.get(project_id(row), ()))}
                               for row in rules)

    def _parts(self, own: _Reading | None = None):
        # A new configuration gets new parts. Late workers can only publish to their old ones.
        with self._pages._change:
            pages = self._pages.get(0)
            if own and not (pages and pages.value):
                pages = own
            config = getattr(pages.value, "config", self.config) if pages else self.config
            if config != self.config:
                self.config, self.strings = config, _strings(config)
                self._agents, self._pulls = _Part(SHARED), _Part(KEEP_PROPOSALS)
            return pages, config, self.strings, self._agents, self._pulls

    def _project(self, view: _Work, *, day: bool = False) -> dict[str, Any]:
        self._locate(view)
        sent = []
        if self.confirmed_reply and view.config.work["agent_replies"] and view.config.today["answers"]:
            # The view owns a copy. Retire only the exact closing question before
            # grouping or counting. Never manufacture a human message or touch
            # interactive cards, wiki items, or the shared agent reading.
            for thread in view.tree.projects:
                question = thread.closing
                if not question or not any(q is question for q in thread.questions):
                    continue
                receipt = self.confirmed_reply(thread)
                if not receipt:
                    continue
                thread.questions = [q for q in thread.questions if q is not question]
                if thread.status in ("failed", "done") or question.completed or thread.closing_failed:
                    continue
                state, at = receipt
                sent.append({"project": thread.id, "project_id": view.assignment(thread), "link": thread.link,
                             **({"event": question.event} if question.event else {}),
                             "question": question.text, "since": view.iso(question.since), "reply_to": thread.title,
                             "delivery": state, "delivered_at": view.iso(at)})
        payload = dict(view.day_payload()) if day else view.payload()
        if sent:
            payload["sent_replies"] = sent
        return payload

    def read(self, now: dt.datetime | None = None) -> dict[str, Any]:
        until = time.monotonic() + PATIENCE
        zone = owner_zone(self.config.today["timezone"])
        now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(zone).replace(microsecond=0)
        self._pages.begin(lambda: self._wiki(self.strings, now, self.today), now.date())
        self._pages.get(until - time.monotonic())
        view = self._view(now, until)
        payload = self._project(view)
        payload["repo_id"] = view.config.repo_id
        for row in payload["readers"]:
            part = {"wiki": self._pages, "agents": self._agents, "proposals": self._pulls}[row["id"]]
            with part._change:
                reading = view.readings[row["id"]]
                if reading.state == "ok":
                    row["success_at"] = row["attempt_at"] = row["read_at"]
                    if part._busy:
                        row["refreshing"] = True
                elif reading.state != "off":
                    row["success_at"] = view.iso(part.success) if part.success and part.success <= reading.at else None
                    row["attempt_at"] = view.iso(now if part._busy else part.attempt or now)
        payload["wiki_commit"] = (view.today or {}).get("content", {}).get("commit")
        self._versions(payload, view)
        return payload

    def _versions(self, payload: dict[str, Any], view: _Work) -> None:
        # A partial reading must never restore conversations from a formerly broader scope.
        scope = view.config.work["agent_projects"]
        if scope is not None:
            reading = view.readings["agents"]
            membership = sorted((t.id, t.link, t.host_project, t.host_parent, t.host_relation)
                                for t in reading.value.threads if hasattr(t, "host_project")) if reading.value else []
            payload["agent_scope"] = hashlib.sha256(repr((scope, membership)).encode()).hexdigest()[:24]
        # A receipt is created then atomically replaced. Only a change token goes over the wire.
        # Include eligibility even when the visible request and its project name have not changed.
        if not view.config.work["agent_replies"] or not view.config.today["answers"]:
            return
        flags = []
        for row in payload.get("needs_you", []):
            thread = view.tree.threads.get(row["project"])
            if thread and not row["code"]:
                flags.append((thread.id, thread.title, thread.status, thread.parent, row.get("event", ""),
                              len(thread.questions), any(q is thread.closing for q in thread.questions),
                              getattr(thread, "host_project", None), getattr(thread, "host_parent", None),
                              getattr(thread, "host_relation", None)))
        version = sorted(flags), [_stamp(path) for path in self.reply_paths], payload.get("sent_replies")
        payload["reply_version"] = hashlib.sha256(repr(version).encode()).hexdigest()[:24]

    def list_of_the_day(self) -> dict[str, Any]:
        return self.desk_day()[0]

    def desk_day(self, *, fresh: bool = False) -> tuple[dict[str, Any], dict[str, Thread]]:
        """Pair each request with its source from the same reading. Never send from the display cache."""
        order = next(_order)
        payload = self.today()
        now = dt.datetime.fromisoformat(payload["now"])
        own = self._wiki(self.strings, now, lambda: payload)
        self._pages.put(own, order)
        if "project_catalog" not in payload:
            return payload, {}
        if fresh:
            config = getattr(payload, "config", self.config)
            strings = _strings(config)
            day = now.replace(hour=0, minute=0, second=0, microsecond=0)
            agents = _agents(config, strings, now, day, seconds=5.0)
            view = _Work(config, strings, now, {"wiki": own, "agents": agents, "proposals": _Reading("off", "", now)})
        else:
            view = self._view(now, own=own)
        day_payload = self._project(view, day=True)
        if self._agents._busy and day_payload.get("agents", {}).get("state") == "ok":
            day_payload["agents"]["refreshing"] = True
        day_payload["work_identity"] = True
        self._versions(day_payload, view)
        if (view.config.work["agent_replies"] and view.config.today["answers"]
                and all(view.readings[name].state == "ok" for name in ("agents", "wiki"))):
            return day_payload, view.tree.threads
        return day_payload, {}

    def _view(self, now: dt.datetime, until: float = 0, own: _Reading | None = None) -> _Work:
        pages, config, strings, agents, pulls = self._parts(own)
        now = now.astimezone(owner_zone(config.today["timezone"]))
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        signal = None
        if config.work["agents"] != "off":
            scoped = config.work["agent_projects"] is not None
            signal = _agent_signal(config)
            agents.begin(partial(self._read_agents, config, strings, now, day, agents.get(0)), day.date(),
                         signal=signal, share_recent=not until and not scoped, scoped=scoped)
        if until:
            pulls.begin(partial(self._read_proposals, config, strings, now, day, cache=False), day.date())
            if config.work["agents"] != "off":  # return a completed refresh in this poll, even with a cached view
                agents.get(until - time.monotonic(), fresh=True)
            pulls.get(until - time.monotonic())
        # Today may have finished while Work waited. Select inputs again after the wait.
        pages, config, strings, agents, pulls = self._parts(own)
        reason = strings["reasons"]["on_its_way"]
        late = _Reading("unread", reason, now)
        if config.work["agents"] == "off":
            found = _agents(config, strings, now, day)
        else:
            with agents._change:
                # An in-flight worker might have started before the observed move.
                changed = config.work["agent_projects"] is not None and agents._signal != signal
                found = None if changed else agents.get(0, updating=reason)
        return _Work(config, strings, now.astimezone(owner_zone(config.today["timezone"])),
                     {"wiki": pages or late, "proposals": (pulls.get(0) if until else None) or late, "agents": found or late})

    @staticmethod
    def _read_agents(config, strings, now, day, previous):
        before = previous.value.threads if previous and previous.value and previous.at.date() == day.date() else ()
        known = {thread.id: thread for thread in before}
        reading = _agents(config, strings, now, day, known=known, seconds=5.0)
        if config.work["agent_projects"] is None and reading.value and reading.value.missing:
            for thread in reading.value.threads:
                old = known.get(thread.id)
                if not old:
                    continue
                thread.spent = thread.spent or old.spent
                if thread.words_key or thread.asked or thread.said or thread.line:
                    continue
                for name in ("asked", "line", "said", "said_at"):
                    setattr(thread, name, getattr(old, name))
                if thread.last_sign_at == old.last_sign_at or not thread.parent and thread.seen_at == old.seen_at:
                    if not thread.questions:
                        thread.questions, thread.closing = old.questions, old.closing
                        thread.closing_failed = old.closing_failed
        return reading
