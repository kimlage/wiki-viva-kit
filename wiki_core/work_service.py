"""What is happening, for a service that is asked again and again and may not make anybody wait.

``wiki work`` waits for each part. On a busy computer the pages take some seconds, and GitHub
takes what it wants, while the desk asks every half a minute, from any number of windows. So
here only the conversations are read every time: they change all the time, and their reader has
a deadline. The pages and the proposals come from their last reading, with its hour, and the
next one is made beside. Asked for by the Work page of the desk.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from wiki_core.work import KEEP_PROPOSALS, WorkReader, _agents, _Reading, _Work
from wiki_core.work_agents import Agents, Thread

KEEP_PAGES = 120  # seconds before the pages are read again. A reading of the desk for its own list counts too
KEEP_FAILURE = 10  # seconds before a part that could not be read is tried again
SHARED = 5  # seconds in which another window gets the reading that was just made
PATIENCE = 1.5  # seconds, from the start, for a part that was never read. After them it is on its way


class _Part:
    """The last reading of a slow part, and whether another one is being made."""

    def __init__(self, keep: float) -> None:
        self.keep = keep
        self._last: _Reading | None = None
        self._at, self._busy, self._failed = 0.0, False, False
        self._change = threading.Condition()

    def put(self, reading: _Reading) -> None:
        with self._change:
            self._failed = reading.state == "unread"
            if self._last and self._last.state != "unread":
                if self._failed:
                    # What was read before stays, with its hour, and the reason why there is nothing newer.
                    reading = replace(self._last, state="partial", reason=reading.reason)
                elif reading.at < self._last.at:
                    return  # one that began before, and took longer
            self._last, self._at = reading, time.monotonic()
            self._change.notify_all()

    def begin(self, read: Callable[[], _Reading], day: dt.date) -> None:
        """Read again beside, unless what is here is recent or somebody is at it. Nothing of another day is kept."""
        with self._change:
            if self._last and self._last.at.date() != day:
                self._last = None
            keep = min(self.keep, KEEP_FAILURE) if self._failed else self.keep
            if self._busy or self._last and time.monotonic() - self._at < keep:
                return
            self._busy = True

        def run() -> None:
            try:
                self.put(read())
            finally:
                with self._change:
                    self._busy = False
                    self._change.notify_all()

        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError:  # the computer has no room for one more: whoever asks next tries again
            self._busy = False

    def get(self, patience: float, *, fresh: bool = False) -> _Reading | None:
        with self._change:
            self._change.wait_for(lambda: self._last and (not fresh or not self._busy), timeout=max(0.0, patience))
            return self._last


class WorkService(WorkReader):
    """One reading at a time, for all the windows that ask."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._one = threading.Lock()
        self._shown: tuple[float, dict[str, Any]] | None = None
        self._pages, self._pulls = _Part(KEEP_PAGES), _Part(KEEP_PROPOSALS)
        self._agents = _Part(SHARED)
        self._shared: tuple[float, _Reading, _Reading] | None = None
        self._known: dict[str, Thread] = {}

    def read(self, now: dt.datetime | None = None) -> dict[str, Any]:
        with self._one:
            if self._shown and time.monotonic() - self._shown[0] < SHARED:
                return self._shown[1]
            shared = self._shared
            payload = super().read(now)
            # Today may have supplied a newer list while Work waited for proposals.
            whole = all(row["state"] != "unread" for row in payload["readers"])
            self._shown = (time.monotonic(), payload) if whole and self._shared is shared else None
            return payload

    def readings(self, now: dt.datetime, day: dt.datetime) -> dict[str, _Reading]:
        start = time.monotonic()
        until = start + PATIENCE
        self._pulls.begin(lambda: self._read_proposals(self.config, self.strings, now, day), day.date())
        shared = self._shared
        if shared and start - shared[0] < SHARED and shared[1].at.date() == day.date():
            _, pages, agents = shared
            late = _Reading("unread", self.strings["reasons"]["on_its_way"], now)
            return {"wiki": pages, "proposals": self._pulls.get(until - time.monotonic()) or late, "agents": agents}
        agents = self._agent_snapshot(now, until - time.monotonic())
        self._pages.begin(lambda: self._wiki(self.strings, now, self.today), day.date())
        late = _Reading("unread", self.strings["reasons"]["on_its_way"], now)
        pages, pulls = (part.get(until - time.monotonic()) or late for part in (self._pages, self._pulls))
        return {"wiki": pages, "proposals": pulls, "agents": agents}

    def _agent_snapshot(self, now: dt.datetime, patience: float = 0) -> _Reading:
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        self._agents.begin(lambda: self._read_agents(now, day), day.date())
        return self._agents.get(patience, fresh=patience > 0) or _Reading("unread", self.strings["reasons"]["on_its_way"], now)

    def _read_agents(self, now: dt.datetime, day: dt.datetime) -> _Reading:
        agents = _agents(self.config, self.strings, now, day, known=self._known, seconds=5.0)
        if agents.value:
            self._complete(agents.value)
        return agents

    def _complete(self, found: Agents) -> None:
        """The words that a busy computer left no time for are the ones of the reading before, so that nothing comes and goes."""
        for thread in found.threads if found.missing else ():
            before = self._known.get(thread.id)
            if before is None:
                continue
            thread.spent = thread.spent or before.spent
            if thread.words_key or thread.asked or thread.said or thread.line:  # its words were read
                continue
            for name in ("asked", "line", "said", "said_at"):
                setattr(thread, name, getattr(before, name))
            # A question may have an answer by now when its conversation went on. In the main one of a project only the
            # person answers, who has to open it first.
            if thread.last_sign_at == before.last_sign_at or not thread.parent and thread.seen_at == before.seen_at:
                thread.questions = thread.questions or before.questions
        self._known = {thread.id: thread for thread in found.threads}

    def list_of_the_day(self) -> dict[str, Any]:
        """The list for the first page of the desk, which is read again every time. It serves here too."""
        payload = self.today()
        now = dt.datetime.fromisoformat(payload["now"])
        pages = self._wiki(self.strings, now, lambda: payload)
        self._pages.put(pages)
        if "project_catalog" not in payload or self.config.work["agents"] == "off":
            return payload
        # Do not take the Work lock here. Work may be waiting for GitHub or a first agent read.
        agents = self._agent_snapshot(now)
        readings = {"agents": agents, "wiki": pages, "proposals": _Reading("off", "", now)}
        view = _Work(self.config, self.strings, now, readings)
        rows, counts = view.requests()
        hints = {row["code"]: row["maybe_answered"] for row in rows if row["code"]}
        merged = {**payload, "counts": counts, "needs_you": rows, "set_aside": view.set_aside,
                  "agents": {"state": agents.state, "reason": agents.reason, "read_at": agents.at.isoformat()},
                  "items": [{**item, "maybe_answered": hints.get(item["code"])} for item in payload["items"]]}
        self._shared = time.monotonic(), replace(pages, value=merged), agents
        self._shown = None
        return merged
