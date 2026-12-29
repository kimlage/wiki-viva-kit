"""Share only the three input readings. Each desk request projects them afresh."""

from __future__ import annotations

import datetime as dt
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from itertools import count
from typing import Any

from wiki_core.today import owner_zone
from wiki_core.work_agents import Thread
from wiki_core.work import KEEP_PROPOSALS, WorkReader, _agents, _Reading, _strings, _Work

KEEP_PAGES = 120
KEEP_FAILURE = 10
SHARED = 5
PATIENCE = 1.5
_order = count(1)


class _Part:
    """A single replaceable reading. Assign order before any slow operation."""

    def __init__(self, keep: float) -> None:
        self.keep = keep
        self._last: _Reading | None = None
        self._at, self._busy, self._failed = 0.0, False, False
        self._order, self._since, self._day = 0, 0, None  # of the reading in use, and where its day began
        self._change = threading.Condition()

    def put(self, reading: _Reading, order: int = 0) -> None:
        with self._change:
            # A reading of the day before that ends late is not of this day, whatever else is being read.
            if order and (order < self._order or order < self._since and reading.at.date() != self._day):
                return
            if not order and self._last and reading.at < self._last.at:
                return
            self._order = order or next(_order)
            self._failed = reading.state == "unread"
            if self._failed and self._last and self._last.value is not None and self._last.at.date() == reading.at.date():
                reading = replace(self._last, state="partial", reason=reading.reason)
            self._last, self._at = reading, time.monotonic()
            self._change.notify_all()

    def begin(self, read: Callable[[], _Reading], day: dt.date) -> None:
        with self._change:
            if self._day != day:
                self._day, self._since = day, next(_order)
                if self._last and self._last.at.date() != day:
                    self._last = None
            keep = min(self.keep, KEEP_FAILURE) if self._failed else self.keep
            if self._busy or self._last and time.monotonic() - self._at < keep:
                return
            self._busy, order = True, next(_order)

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
                self._busy = False

    def get(self, patience: float, *, fresh: bool = False, updating: str = "") -> _Reading | None:
        with self._change:
            self._change.wait_for(lambda: self._last and (not fresh or not self._busy), timeout=max(0.0, patience))
            if self._busy and updating and self._last and self._last.value is not None:
                return replace(self._last, state="partial", reason=updating)
            return self._last


class WorkService(WorkReader):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._pages, self._agents, self._pulls = _Part(KEEP_PAGES), _Part(SHARED), _Part(KEEP_PROPOSALS)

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

    def read(self, now: dt.datetime | None = None) -> dict[str, Any]:
        until = time.monotonic() + PATIENCE
        zone = owner_zone(self.config.today["timezone"])
        now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(zone).replace(microsecond=0)
        self._pages.begin(lambda: self._wiki(self.strings, now, self.today), now.date())
        self._pages.get(until - time.monotonic())
        return self._view(now, until).payload()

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
        sources = view.tree.threads if view.config.work["agent_replies"] and view.config.today["answers"] else {}
        return view.day_payload(), sources

    def _view(self, now: dt.datetime, until: float = 0, own: _Reading | None = None) -> _Work:
        pages, config, strings, agents, pulls = self._parts(own)
        now = now.astimezone(owner_zone(config.today["timezone"]))
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if config.work["agents"] != "off":
            agents.begin(partial(self._read_agents, config, strings, now, day, agents.get(0)), day.date())
        if until:
            pulls.begin(partial(self._read_proposals, config, strings, now, day, cache=False), day.date())
            if config.work["agents"] != "off" and (not agents.keep or not agents.get(0)):
                agents.get(until - time.monotonic(), fresh=True)
            pulls.get(until - time.monotonic())
        # Today may have finished while Work waited. Select inputs again after the wait.
        pages, config, strings, agents, pulls = self._parts(own)
        reason = strings["reasons"]["on_its_way"]
        late = _Reading("unread", reason, now)
        found = _agents(config, strings, now, day) if config.work["agents"] == "off" else agents.get(0, updating=reason)
        return _Work(config, strings, now.astimezone(owner_zone(config.today["timezone"])),
                     {"wiki": pages or late, "proposals": (pulls.get(0) if until else None) or late, "agents": found or late})

    @staticmethod
    def _read_agents(config, strings, now, day, previous):
        before = previous.value.threads if previous and previous.value and previous.at.date() == day.date() else ()
        known = {thread.id: thread for thread in before}
        reading = _agents(config, strings, now, day, known=known, seconds=5.0)
        if reading.value and reading.value.missing:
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
                    thread.questions = thread.questions or old.questions
        return reading
