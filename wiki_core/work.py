"""What is happening now, in one answer: the wiki, the proposals and the conversations of the agents.

The person who runs many agents asks "what is happening?". This puts together the
list of the day, the proposals on GitHub and the conversations that a program of
agents keeps on this computer, as the ``work.v1`` payload. Each reader works
apart from the others. One that cannot read says so, with the reason and the hour,
and its part is never shown as if there were nothing there. Nothing is written and
no model is called. See docs/references/guides/work.md.
"""

from __future__ import annotations

import datetime as dt
from copy import deepcopy
import re
import time
from collections import Counter
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wiki_core.config import WikiConfig, load_config
from wiki_core.project_looks import project_for
from wiki_core.revision_folder import RevisionFolder
from wiki_core.today import build_revision_today, build_today, owner_zone, project_fields, request_counts
from wiki_core.today_dates import in_zone, normalized
from wiki_core.work_agents import OPEN, Agents, Proposal, Thread, Tree, Unread, codes_in, short_title, subject_refs
from wiki_core.work_proposals import EACH, origin_repository, read_proposals
from wiki_core.work_t3_code import read_agents as read_t3_code
from wiki_core.work_text import work_strings

WORK_SCHEMA_VERSION = "work.v1"
# The programs of agents that this can read, by the name in ``work.agents``.
AGENT_READERS: dict[str, Callable[..., Agents]] = {"t3-code": read_t3_code}
KEEP_PROPOSALS = 60  # seconds that a service waits before it asks GitHub again
_ORDER = {state: place for place, state in enumerate(("working", "waiting", "delivered", "stuck", "failed", "done"))}
_PROJECT_ORDER = {state: place for place, state in enumerate(("needs_you", "stuck", "working", "waiting", "quiet"))}


@dataclass(frozen=True)
class _Reading:
    state: str  # ok, partial, unread or off
    reason: str
    at: dt.datetime
    value: Any = None
    places: tuple[str, ...] = ()  # the repositories that answered, also the ones with nothing to show
    agent_projects: tuple[str, ...] | None = None


def _strings(config: WikiConfig) -> dict[str, Any]:
    lines = {name: config.work[name] for name in ("ready_line", "needs_line") if config.work[name]}
    return {**work_strings(config.language), **lines}


class WorkReader:
    """Reads everything again each time, except for the proposals, which are kept for a minute in the memory of the process."""

    def __init__(self, root: Path, today: Callable[[], dict[str, Any]], config: WikiConfig) -> None:
        self.root, self.today, self.config = root, today, config
        self.strings = _strings(config)
        self._proposals: tuple[float, tuple[str, ...], dt.date, _Reading] | None = None

    def read(self, now: dt.datetime | None = None) -> dict[str, Any]:
        config = self.config
        zone = owner_zone(config.today["timezone"])
        now = now or dt.datetime.now(dt.timezone.utc)
        now = in_zone(now.replace(tzinfo=zone) if now.tzinfo is None else now, zone).replace(microsecond=0)
        day = now.replace(hour=0, minute=0, second=0)
        return _Work(config, self.strings, now, self.readings(now, day)).payload()

    def readings(self, now: dt.datetime, day: dt.datetime) -> dict[str, _Reading]:
        with ThreadPoolExecutor(max_workers=1) as pool:
            proposals = pool.submit(self._read_proposals, self.config, self.strings, now, day)  # it only waits for GitHub
            # The agents go before the wiki, and not beside it: both need the processor, and the agents have a deadline.
            agents = _agents(self.config, self.strings, now, day)
            return {"wiki": self._wiki(self.strings, now, self.today), "proposals": proposals.result(), "agents": agents}

    @staticmethod
    def _wiki(strings: Mapping[str, Any], now: dt.datetime, today: Callable[[], dict[str, Any]]) -> _Reading:
        try:
            payload = today()
            broken = sum(row["severity"] == "error" for row in payload["warnings"])
        except Exception as error:  # noqa: BLE001 - one part that cannot be read does not take the others with it
            return _Reading("unread", strings["reasons"]["wiki_failed"].format(error=type(error).__name__), now)
        if not broken:
            return _Reading("ok", "", now, payload)
        reason = strings["reasons"]["wiki_broken_one" if broken == 1 else "wiki_broken_many"].format(count=broken)
        return _Reading("partial", reason, now, payload)

    def _read_proposals(self, config: WikiConfig, strings: Mapping[str, Any], now: dt.datetime, day: dt.datetime, *, cache: bool = True) -> _Reading:
        reasons = strings["reasons"]
        if config.work["proposals"] == "off":
            return _Reading("off", reasons["off"], now)
        names = tuple(dict.fromkeys(name for name in (origin_repository(self.root), *config.work["repositories"]) if name))
        if not names:
            return _Reading("off", reasons["proposals_nowhere"], now)
        if cache and (kept := self._proposals) and time.monotonic() - kept[0] < KEEP_PROPOSALS and kept[1:3] == (names, day.date()):
            return kept[3]
        try:
            found, missing, cut = read_proposals(names, day, strings["hidden"])
            parts = {"proposals_missing": missing, "proposals_cut": cut}
            reason = "; ".join(reasons[key].format(names=", ".join(rows), count=EACH) for key, rows in parts.items() if rows)
            reading = _Reading("partial" if reason else "ok", reason, now, found, tuple(name for name in names if name not in missing))
        except Unread as why:
            reading = _Reading("unread", reasons[str(why)], now)
        except Exception as error:  # noqa: BLE001
            reading = _Reading("unread", reasons["failed"].format(error=type(error).__name__), now)
        # A reading that failed is kept too: with GitHub out, each one waits for all the time that it has.
        if cache:
            self._proposals = (time.monotonic(), names, day.date(), reading)
        return reading


def wiki_work(root: Path, revision: RevisionFolder | None = None, today: Callable[[], dict[str, Any]] | None = None,
              reader: type[WorkReader] | None = None) -> WorkReader:
    """The reader for the files in ``root``, or for one revision of its repository, with the configuration that is there now.

    ``today`` is for whoever already has a list of the day, and ``reader`` for a service that cannot wait, as the desk.
    """
    config = load_config(revision.refresh() if revision else root)
    if today is None:
        options = {"with_sources": False}
        today = (lambda: build_revision_today(revision, **options)) if revision else (lambda: build_today(root, **options))
    return (reader or WorkReader)(root, today, config)


def _agents(config: WikiConfig, strings: Mapping[str, Any], now: dt.datetime, day: dt.datetime,
            **t3_options: Any) -> _Reading:
    reasons = strings["reasons"]
    if config.work["agents"] == "off":
        return _Reading("off", reasons["agents_off"], now)
    try:
        reader = AGENT_READERS[config.work["agents"]]
        scope = config.work["agent_projects"]
        if scope is not None and reader is not read_t3_code:
            raise Unread("agents_version")
        found = reader(strings, day, agent_projects=scope, **t3_options) if reader is read_t3_code else reader(strings, day)
    except Unread as why:
        return _Reading("unread", reasons[str(why)], now)
    except Exception as error:  # noqa: BLE001 - only the name of the error, because its text may be of a conversation
        return _Reading("unread", reasons["failed"].format(error=type(error).__name__), now)
    return _Reading("partial" if found.missing else "ok", reasons[found.missing] if found.missing else "", now, found, agent_projects=scope)


def _place(link: str) -> str:
    """The repository of a proposal. GitHub does not tell capitals apart in its name."""
    return link.rsplit("/pull/", 1)[0].lower()


class _Work:
    def __init__(self, config: WikiConfig, strings: Mapping[str, Any], now: dt.datetime, readings: Mapping[str, _Reading]) -> None:
        agents = readings["agents"]
        scope = config.work["agent_projects"]
        if agents.value is not None and agents.agent_projects != scope:
            # Never project an older host-wide (or differently scoped) cache into this wiki.
            readings = {**readings, "agents": _Reading("unread", strings["reasons"]["on_its_way"], now)}
        elif scope is not None and agents.state == "partial" and agents.value and not agents.value.missing:
            # A completed reading marked partial by the service is a stale fallback.
            readings = {**readings, "agents": _Reading("unread", agents.reason, now)}
        self.config, self.now, self.readings = config, now, readings
        found = readings["agents"].value
        self.tree = Tree(deepcopy(found.threads) if found else [], now, strings)
        self.today = readings["wiki"].value
        # Match every live private field before grouping anything for display.
        # A public question winning a code tie must not mask a private text match.
        self._protected = set()
        for thread in self.tree.threads.values():
            for question in thread.questions:
                if question.owner_only:
                    self._protected.update(question.owner_refs)
                    self._protected.update(subject_refs(question.text, question.short, codes=question.codes))
        if self.today and self._protected:
            self.today = {**self.today, **{
                group: [self._protect(row) for row in self.today[group]]
                for group in ("items", "work") if group in self.today
            }}
        self.rules = config.work["projects"]
        self.fields = ({name: self.today[name] for name in ("project_catalog", "areas")}
                       if self.today and "project_catalog" in self.today else project_fields(config, {}))
        self.looks = {row["id"]: {**row, "place": index, "name": row["name"] if rule.get("name") else None}
                      for index, (rule, row) in enumerate(zip(self.rules, self.fields["project_catalog"]), 1)}
        self.set_aside = []
        self.codes = {item["code"]: item.get("project_id") for item in self.today["items"]} if self.today else {}
        titles = Counter(normalized(thread.title) for thread in self.tree.projects)
        self.titles = {thread.id: thread.title for thread in self.tree.projects if titles[normalized(thread.title)] == 1}
        self._assigned: dict[tuple, str | None] = {}
        places = {"~", *(row["id"] for row in self.fields["project_catalog"])}
        self.delegated = [one for one in found.delegated if one.repo_id == config.repo_id and one.project in places] if found else []
        self.proposals: list[Proposal] = readings["proposals"].value or []

    def _protect(self, row: dict) -> dict:
        codes = (row.get("code"), row.get("page_id"), (row.get("action") or {}).get("page_id"))
        if self._protected.intersection(subject_refs(row.get("title"), row.get("question"), codes=codes)):
            return {**row, "owner_only": True}
        return row

    def iso(self, moment: dt.datetime | None) -> str | None:
        return moment.astimezone(self.now.tzinfo).isoformat(timespec="seconds") if moment else None

    def day_payload(self) -> dict[str, Any]:
        if self.config.work["agents"] == "off" or "project_catalog" not in self.today:
            return self.today
        agents = self.readings["agents"]
        rows, counts = self.requests()
        hints = {row["code"]: row["maybe_answered"] for row in rows if row["code"]}
        return {**self.today, "counts": counts, "needs_you": rows, "set_aside": self.set_aside,
                "agents": {"state": agents.state, "reason": agents.reason, "read_at": agents.at.isoformat()},
                "items": [{**item, "maybe_answered": hints.get(item["code"])} for item in self.today["items"]]}

    def payload(self) -> dict[str, Any]:
        linked = self._link_proposals()
        projects = [self.project(thread) for thread in self.tree.projects if thread.status != "done"]
        projects.sort(key=lambda row: row["last_sign_at"] or "", reverse=True)
        projects.sort(key=lambda row: _PROJECT_ORDER[row["state"]])
        self._share(projects)
        apart = [proposal for proposal in self.proposals if proposal.link not in linked]
        needs_you, counts = self.requests()
        blocking = sum(row["blocking"] for row in needs_you)
        return {
            "schema": WORK_SCHEMA_VERSION,
            "read_at": self.iso(self.now),
            "language": self.config.language,
            "readers": [{"id": name, "state": reading.state, "read_at": self.iso(reading.at), "reason": reading.reason}
                        for name, reading in self.readings.items()],
            "projects": projects,
            "delegated": self.brought(),
            **self.fields,
            "counts": counts,
            "needs_you": needs_you, "set_aside": self.set_aside,
            "needs_you_counts": {"blocking": blocking, "other": len(needs_you) - blocking},
            "desk_due": sum(item["due"]["bucket"] in ("overdue", "today", "tomorrow") for item in self.waiting) if self.today else None,
            "done_today": self.done_today(projects, apart),
            "next": self.next(),
            "under_way": self.under_way(),
            "proposals": [self.proposal(proposal) for proposal in apart],
        }

    def brought(self) -> list[dict[str, Any]]:
        """The conversations of each task, also the ones that ended, so that nobody asks for the same work again."""
        return [{"project_id": one.project, "kind": one.kind, "id": one.id, "title": one.title, "link": one.link, "at": self.iso(one.at),
                 "state": "closed" if one.closed or (thread := self.tree.threads.get(one.thread)) is None else self.tree.project_state(thread)}
                for one in reversed(self.delegated)]

    # -- the projects ------------------------------------------------------------

    def _link_proposals(self) -> set[str]:
        """What GitHub says now takes the place of what the conversation had kept. Returns the links of the ones in a project."""
        now, linked = {proposal.link: proposal for proposal in self.proposals}, set()
        # A repository with more open ones than were asked for says nothing about the ones that did not come.
        opened = Counter(_place(link) for link, row in now.items() if row.state != "merged")
        places = {f"https://github.com/{name}".lower() for name in self.readings["proposals"].places} | {_place(link) for link in now}
        for project in self.tree.projects:
            rows = {proposal.link: proposal for thread in self.tree.all_below(project) for proposal in thread.proposals}
            # One that a conversation still has as open, in a repository that was read, was closed since then.
            gone = {link for link, row in rows.items() if row.state != "merged" and link not in now
                    and _place(link) in places and opened[_place(link)] < EACH}
            project.proposals = [now.get(link, row) for link, row in rows.items() if link not in gone]
            linked |= rows.keys()
        return linked

    def assignment(self, thread: Thread | None = None, *, codes=(), repository="") -> str | None:
        identity = thread.id if thread else "", codes, repository
        if identity in self._assigned:
            return self._assigned[identity]
        cited = [self.codes[code] for code in codes if self.codes.get(code)]
        key = project_for(self.rules, cited=cited, items=codes, repository=repository,
                          conversation=thread.id if thread else "", title=self.titles.get(thread.id, "") if thread else "",
                          parents=self._above(thread))
        if key is None and thread:
            key = self._brought(thread)
        self._assigned[identity] = key
        return key

    def _brought(self, thread: Thread) -> str | None:
        """Where the Desk opened the conversation from, when no rule of the wiki says where it belongs. A rule always comes first."""
        line = [(thread.id, self.titles.get(thread.id, "")), *self._above(thread)]
        listed = {name for rule in self.rules for name in rule.get("conversations", ())}
        if any(id in listed or title and title in listed for id, title in line):
            return None
        return next((one.project for one in self.delegated if one.thread == line[-1][0] and one.project != "~"), None)

    def _above(self, thread: Thread | None) -> list[tuple[str, str]]:
        """The conversations that a helper is below, from the nearest. The reader may have left out some of them."""
        above: list[tuple[str, str]] = []
        while thread and thread.parent and thread.parent not in (id for id, _title in above):
            above.append((thread.parent, self.titles.get(thread.parent, "")))
            thread = self.tree.threads.get(thread.parent)
        return above

    def proposal(self, proposal: Proposal, thread: Thread | None = None) -> dict[str, Any]:
        key = self.assignment(thread, codes=codes_in(proposal.title), repository=_place(proposal.link).removeprefix("https://github.com/"))
        return {"project": key, "project_id": key, "title": proposal.title, "link": proposal.link, "state": proposal.state, "at": self.iso(proposal.at)}

    def look(self, thread: Thread) -> dict[str, Any]:
        return self.looks.get(self.assignment(thread), {})

    def name(self, thread: Thread) -> str:
        """A project has the name that the wiki gives it. Anything else has a title of its own."""
        return self.look(thread).get("name") or thread.title if thread in self.tree.projects else short_title(thread.title)

    def project(self, thread: Thread) -> dict[str, Any]:
        tasks = [(self.task(task), task) for task in self.tree.below.get(thread.id, ()) if task.status != "idle"]
        rows = [row for row, _task in sorted(tasks, key=lambda pair: (_ORDER[pair[0]["state"]], _newest(pair[1])))]
        proposals = sorted(thread.proposals, key=lambda one: one.at or self.now, reverse=True)
        look = self.look(thread)
        return {
            "project_id": self.assignment(thread),
            "id": thread.id, "title": self.name(thread), "short": look.get("short"), "link": thread.link,
            "color": look.get("color"), "figure": look.get("figure"), "place": look.get("place"),
            "state": self.tree.project_state(thread),
            "said": thread.line or thread.said, "said_at": self.iso(thread.said_at),
            "seen_at": self.iso(thread.seen_at),
            "last_sign_at": self.iso(self.tree.last_sign(thread)),
            "spent": thread.spent,
            "asked": self.asked(thread, [task for _row, task in tasks]),
            "tasks": rows,
            "proposals": [self.proposal(proposal, thread) for proposal in proposals],
        }

    def _share(self, projects: list[dict[str, Any]]) -> None:
        total = sum(row["spent"][0] for row in projects if row["spent"])
        for row in projects:
            row["spent"] = {"share": round(row["spent"][0] / total, 3), "complete": row["spent"][1]} if total and row["spent"] else None

    def task(self, thread: Thread) -> dict[str, Any]:
        state, waits_for = self.tree.state(thread)
        key = self.assignment(thread, codes=codes_in(thread.title))
        return {
            "project": key, "project_id": key,
            # A task that ended is told by the line that its agent wrote for the person, when there is one.
            "id": thread.id, "title": state in ("delivered", "done") and thread.line or short_title(thread.title),
            "full_title": thread.title, "link": thread.link,
            "kind": thread.kind, "state": state,
            "since": self.iso(thread.since), "last_sign_at": self.iso(self.tree.last_sign(thread)), "ended_at": self.iso(thread.ended_at),
            "model": thread.model or None, "waiting_for": waits_for or None,
            "agents": self.tree.working(thread),
            "steps": {"done": thread.steps[0], "total": thread.steps[1]} if thread.steps else None,
            "said": thread.said or None,
        }

    def asked(self, project: Thread, tasks: list[Thread]) -> list[dict[str, Any]]:
        """The last requests, the newest first. The tasks opened between one and the next are counted as of the first."""
        rows, until = [], None
        for asked in project.asked:
            mine = [task for task in tasks if task.kind == "agent" and task.since and asked.at <= task.since
                    and (until is None or task.since < until)]
            at_work = any(task.status in OPEN for task in mine) or asked.seen and asked.answered_at is None
            rows.append({
                "project_id": self.assignment(project, codes=codes_in(asked.text)),
                "text": asked.text, "at": self.iso(asked.at),
                "state": "working" if at_work else "answered" if asked.answered_at else "unread",
                "answered_at": self.iso(asked.answered_at), "answer": asked.answer or None,
                "task_ids": [task.id for task in mine],
            })
            until = asked.at
        return rows

    # -- what waits for the person --------------------------------------------------

    def requests(self) -> tuple[list[dict[str, Any]], dict[str, int]]:
        rows = self.needs_you()
        return rows, request_counts(self.today, len(rows) - len(self.waiting))

    def needs_you(self) -> list[dict[str, Any]]:
        """Everything that waits for the person. What holds somebody's work comes first, and then what is due first."""
        asked = [(question, thread, project) for project in self.tree.projects for thread in self.tree.all_below(project) for question in thread.questions]
        asked.sort(key=lambda row: self.iso(row[0].since) or "")
        hints = self.reply_hints()
        rows = [
            {
                "project_id": self.assignment(thread, codes=question.codes),
                **({"event": question.event} if question.event else {}),
                **({"owner_only": True} if question.owner_only else {}),
                "earlier": [{"question": old.text, "since": self.iso(old.since), "link": thread.link,
                             "project_id": self.assignment(thread, codes=old.codes)} for old in question.earlier],
                "maybe_answered": self.reply(thread, question.since),
                "question": question.text, "short": question.short or None, "why": question.why, "link": thread.link,
                "since": self.iso(question.since), "project": project.id, "blocks": self.name(thread), "blocking": True,
                "code": None, "due": None, "due_date": None, "open": None,
            }
            for question, thread, project in asked
        ]
        by_code, by_text = {}, {}
        grouped = []
        for row, (question, _, _) in zip(rows, asked):
            codes = set(question.codes)
            if self._protected and self._protected.intersection(subject_refs(question.text, codes=codes)):
                row["owner_only"] = True
            if len(codes) == 1 and question.codes[0] in self.codes:  # any other word, such as a branch, says nothing about what is asked
                code = question.codes[0]
                first = by_code.setdefault(code, row)
                if row.get("owner_only"):
                    first["owner_only"] = True
                first.setdefault("origins", []).append({k: row[k] for k in ("link", "project", "since", "question", "earlier")})
                if first is not row:
                    continue
            elif not codes:
                first = by_text.setdefault(normalized(question.text).rstrip(" ."), row)
                if row.get("owner_only"):
                    first["owner_only"] = True
            else:
                for code in codes:
                    by_code.setdefault(code, row)
            grouped.append(row)
        rows = grouped
        for index, item in enumerate(self.today["items"] if self.today else ()):
            aside = index >= self.today["counts"]["open"]
            due = {"code": item["code"], "due": item["due"]["label"] or None, "due_date": item["due"]["date"],
                   "open": (item["resolve"] or {}).get("url")}
            # The agent already asked what the list asks: one question, with the code to answer it there too. Only the same words or the
            # code between backticks say so, and one question takes the place of one item. In doubt there are two, because none may be lost.
            same = by_code.get(item["code"]) or by_text.get(normalized(item["question"]).rstrip(" ."))
            if item.get("owner_only"):
                due["owner_only"] = True
            if same and same["code"] is None:
                same.update(due, list_link=item["page"]["url"], list_question=item["question"],
                            project_id=item.get("project_id") or same["project_id"],
                            maybe_answered=same["maybe_answered"] or hints.get(item["code"]))
                if aside:
                    self.set_aside.append(same)
                    rows.remove(same)
                continue
            if aside:
                continue
            rows.append({
                "project_id": item.get("project_id"), "maybe_answered": hints.get(item["code"]), "earlier": [],
                "question": item["question"], "short": item["title"] if item["title"] != item["question"] else None, "why": item["why"],
                "link": item["page"]["url"], "since": item["since"], "project": None, "blocks": ", ".join(item["blocks"]) or None,
                "blocking": bool(item["blocks"]), **due,
            })
        # The list of the day already has its order among the ones of the same day.
        return sorted(rows, key=lambda row: (not row["blocking"], row["project"] is None, row["due_date"] or "9999"))

    def reply(self, thread: Thread, since: dt.datetime | None) -> dict[str, Any] | None:
        if thread.link and since and thread.last_person and thread.last_person > since:
            return {"at": self.iso(thread.last_person), "link": thread.link}
        return None

    def reply_hints(self) -> dict[str, dict[str, Any]]:
        """Only an exchange about the item itself can provide evidence. Projects never enter the comparison."""
        hints = {}
        items = self.waiting
        if not items:
            return hints
        by_code = {item["code"]: item for item in items}
        by_text = {}
        for item in self.today["items"]:
            by_text.setdefault(item["question"].casefold(), []).append(item["code"])
        for thread in self.tree.threads.values():
            if not thread.link:
                continue
            for text, at in thread.text_replies.items():
                matches = by_text.get(text.casefold(), ())
                if len(matches) == 1 and matches[0] in by_code:
                    reply = {"at": self.iso(at), "link": thread.link}
                    if _later(reply, by_code[matches[0]]):
                        hints.setdefault(matches[0], reply)
            for code, at in thread.replies.items():
                reply = {"at": self.iso(at), "link": thread.link}
                if code in by_code and _later(reply, by_code[code]):
                    hints[code] = reply
            for comment in thread.comments:
                codes = set(codes_in(comment.quote))
                if not codes:
                    codes = {item["code"] for item in self.today["items"] if item["question"] and item["question"] in comment.quote
                             and re.search(r"(?<!\w)" + re.escape(item["question"]) + r"(?!\w)", comment.quote)}
                if len(codes) != 1:
                    continue
                code = codes.pop()
                evidence = {"at": self.iso(comment.at), "link": thread.link, "quote": comment.quote, "comment": comment.text}
                if code in by_code and _later(evidence, by_code[code]):
                    hints.setdefault(code, evidence)
        return hints

    @property
    def waiting(self) -> list[dict[str, Any]]:
        """What waits for the person in the list of the day, and nobody put aside."""
        return self.today["items"][:self.today["counts"]["open"]] if self.today else []

    # -- what is ready, and what comes next -------------------------------------------

    def done_today(self, projects: list[dict[str, Any]], apart: list[Proposal]) -> list[dict[str, Any]]:
        rows, seen = [], set()
        for project in projects:
            for task in project["tasks"]:
                if task["state"] == "done":
                    rows.append({"title": task["title"], "link": task["link"], "at": task["ended_at"], "project": project["id"], "project_id": task["project_id"], "kind": "task"})
            rows += [{"title": row["title"], "link": row["link"], "at": row["at"], "project": project["id"], "project_id": row["project_id"], "kind": "proposal"}
                     for row in project["proposals"] if row["state"] == "merged"]
        rows += [{"title": thread.line or thread.title, "link": thread.link, "at": self.iso(thread.ended_at), "project": None, "project_id": self.assignment(thread), "kind": "conversation"}
                 for thread in self.tree.projects if thread.status == "done"]
        rows += [{"title": proposal.title, "link": proposal.link, "at": self.iso(proposal.at), "project": None, "project_id": self.proposal(proposal)["project_id"], "kind": "proposal"}
                 for proposal in apart if proposal.state == "merged"]
        if self.today:
            rows += [{"title": row["title"], "link": _first_link(row["evidence"]), "at": row["closed_at"], "project": None, "project_id": row.get("project_id"), "kind": "wiki"}
                     for row in self.today["resolved"] if row["closed_at"] == self.today["today"]]
        rows.sort(key=lambda row: row["at"] or "", reverse=True)
        # Two conversations may have the same proposal. Two things of the wiki with the same receipt are two things.
        return [row for row in rows if row["kind"] != "proposal" or not (row["link"] in seen or seen.add(row["link"]))]

    def next(self) -> list[dict[str, Any]]:
        """What the wiki has to start or to unlock, and what another person has to do."""
        if not self.today:
            return []
        today = self.today["today"]
        rows = [
            {"title": row["title"], "depends_on": row["depends_on"], "link": row["url"], "due": row["due"], "project": None, "project_id": row.get("project_id"),
             "waits_on": "work" if row["state"] == "blocked" else "date" if (row["due"] or "")[:10] > today else "agent"}
            for row in self.today["work"] if row["state"] in ("open", "blocked")
        ]
        others = set(self.today["with_others"])
        rows += [
            {"title": item["title"], "depends_on": item["waiting_on"], "link": item["page"]["url"], "due": item["due"]["date"],
             "project": None, "project_id": item.get("project_id"), "waits_on": "person"}
            for item in self.today["items"] if item["code"] in others
        ]
        return sorted(rows, key=lambda row: row["due"] or "9999")

    def under_way(self) -> list[dict[str, Any]]:
        """What the wiki says that is in progress, with the day it was written. No agent may be at it now."""
        return [
            {"title": row["title"], "next_step": row["next_action"], "link": row["url"], "updated_at": row["updated_at"], "area": row["context_label"],
             "project": row.get("project_id"), "project_id": row.get("project_id")}
            for row in (self.today["work"] if self.today else ()) if row["state"] == "in_progress"
        ]


def _later(evidence, item) -> bool:
    # A day alone does not give the order of two messages on that day.
    return bool(item["since"] and evidence["at"][:10] > item["since"])


def _newest(thread: Thread) -> float:
    moment = thread.ended_at or thread.since
    return -moment.timestamp() if moment else 0.0


def _first_link(markdown: str) -> str | None:
    found = re.search(r"\]\((https?://[^\s()]+)\)", markdown)
    return found.group(1) if found else None
