"""A round that reads the sources again, and what each source says about its last reading.

Asked for by an owner who wants one tap to update everything, and to know what was
read, when, and what was not. An agent reads. This module only says what there is to
read, keeps what the agent answered, compares its proposal with the approved branch
and writes the sentences. A page declares who reads it with ``refresh_by``, and with
``refresh_with`` that another source is read together with it.

The answers of a round are in ``~/.local/state/wiki-desk/<repo_id>/refresh.json``, for
this user only. No command here writes in the wiki, reads a source or runs an agent.
See docs/references/guides/refresh.md.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import re
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wiki_core.command_names import runs_here
from wiki_core.config import WikiConfig, load_config
from wiki_core.detectors.secrets import scan_secrets
from wiki_core.refresh_text import GUIDE, REASONS, STATES, Words, bare, requests, strings, upper
from wiki_core.revision_folder import RevisionError, RevisionFolder
from wiki_core.today import RepositoryFacts, build_sources, build_today, owner_zone, repository_facts, without_secrets
from wiki_core.today_dates import in_zone
from wiki_core.today_items import plain_text
from wiki_core.web.desk_answers import looks_secret
from wiki_core.web.desk_clone import GitProblem, bring, remote_of
from wiki_core.web.desk_state import private_folder, state_folder, write_private

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

SCHEMA = "wiki_refresh.v1"
SILENT_MINUTES = 30  # after this long without a sign, another conversation may take the round
NOTE_LIMIT = 120
SAME_REASON = 3  # from this many sources on, one reason is said once for all of them
REACHED = ("read", "unchanged", "written", "partial", "listed")
GOOD = ("read", "unchanged", "written")
_ROUND = {"id", "key", "started_at", "sign_at", "said", "finished_at", "asked", "lines", "counts"}
_MARK = {"state", "at", "reason", "note", "round"}
_PRIORITY = {"high": 0, "medium": 1, "": 2, "low": 3}
_CORE = "wiki_core/__init__.py"


class Refused(ValueError):
    """What was asked for was not done, and nothing changed."""


# --- what the pages say -------------------------------------------------------


@dataclass(frozen=True)
class Pages:
    """The sources of one commit: the lines that a round reads, and the ones that it does not."""

    config: WikiConfig
    facts: RepositoryFacts
    lines: dict[str, dict[str, Any]]
    outside: list[dict[str, Any]]
    warnings: list[dict[str, Any]]


def read_pages(folder: Path, facts: RepositoryFacts, **options: Any) -> Pages:
    """Read the pages of the sources. Each line is one of them, with the ones that are read together with it."""
    config = load_config(folder)
    words, rows = strings(config.language), {}
    warnings = []
    for found, header in build_sources(folder, config=config, repository=facts, warnings=warnings, **options):
        row = without_secrets(found, config.language)
        by, together = (str(header.get(name) or "").strip() for name in ("refresh_by", "refresh_with"))
        sync = header.get("sync") if isinstance(header.get("sync"), dict) else {}
        partial = "partial" in (sync.get("last_status"), header.get("ingestion_state"))
        rows[row["page_id"]] = without_secrets({
            "project": row["project"], "project_id": row["project_id"],
            "id": row["page_id"], "title": row["title"], "url": row["url"], "path": header["path"],
            "rules": str(header.get("config_ref") or "") or header["path"], "last_read": row["last_read"],
            "page_state": "partial" if partial and row["state"] in ("read", "due") else row["state"], "in_part": partial, "needs": row["needs"],
            "priority": str(header.get("refresh_priority") or "").lower(), "by": by, "together": together,
            "policy": str(header.get("refresh_policy") or ""),
            "trigger": plain_text(str(header.get("refresh_trigger") or "")),
        }, config.language)
    lines = {name: {**row, "with": []} for name, row in rows.items() if row["by"] in ("agent", "login") and not row["together"]}
    outside = []
    for name, row in rows.items():
        if name in lines:
            continue
        if row["together"] in lines:
            lines[row["together"]]["with"].append({key: row[key] for key in ("id", "title", "url", "project", "project_id")})
        elif row["together"]:
            outside.append({**row, "reason_code": "declaration", "reason": words["bad_with"].format(value=row["together"])})
        elif row["by"]:
            outside.append({**row, "reason_code": "declaration", "reason": words["bad_by"].format(value=row["by"])})
        else:
            outside.append({**row, **_why_outside(row)})
    order = lambda row: (_PRIORITY.get(row["priority"], 2), row["last_read"] or "", row["title"].casefold())  # noqa: E731
    return Pages(config, facts, {row["id"]: row for row in sorted(lines.values(), key=order)}, outside, warnings)


def _why_outside(row: dict[str, Any]) -> dict[str, str]:
    """Why a source without ``refresh_by`` is not read, from what its page already says."""
    if row["page_state"] == "blocked":
        return {"reason_code": "blocked", "reason": row["needs"] or ""}
    code = {"archival": "archival", "on_demand": "on_demand", "event_driven": "event"}.get(row["policy"], "undeclared")
    return {"reason_code": code, "reason": row["trigger"] if code == "event" else ""}


# --- what this computer keeps -------------------------------------------------


class Store:
    """The file of the rounds. Every change is made under a lock, and is whole or did not happen."""

    def __init__(self, repo_id: str) -> None:
        self.folder = state_folder(repo_id)
        self.file = self.folder / "refresh.json"

    def read(self) -> dict[str, Any]:
        empty: dict[str, Any] = {"round": None, "marks": {}, "good": {}, "proposal": None}
        try:
            found = json.loads(self.file.read_text(encoding="utf-8"))
            whole = set(found) == set(empty) and all(isinstance(found[name], dict) for name in ("marks", "good"))
            if not whole or not (found["round"] is None or _ROUND <= set(found["round"])):
                raise ValueError
            # A mark is read by the page every few seconds: one that is not whole would stop it there, and not here
            marks, round_ = found["marks"].values(), found["round"]
            if not all(isinstance(mark, dict) and _MARK <= set(mark) and mark["state"] in STATES
                       and (mark["reason"] in REASONS if mark["state"] == "failed" else mark["reason"] is None) for mark in marks):
                raise ValueError
            hours = [round_["started_at"], round_["sign_at"]] if round_ else []
            if round_ and round_["finished_at"] is not None:
                hours.append(round_["finished_at"])
            if not all(dt.datetime.fromisoformat(moment).tzinfo for moment in (*found["good"].values(), *(mark["at"] for mark in marks), *hours)):
                raise ValueError
        except FileNotFoundError:
            return empty
        except (OSError, ValueError, TypeError) as error:
            raise Refused(f"{self.file} cannot be read, and it has what was already marked: move it to begin again") from error
        return found

    @contextlib.contextmanager
    def change(self) -> Iterator[dict[str, Any]]:
        if fcntl is None:
            raise Refused("a round needs macOS or Linux")
        private_folder(self.folder)
        with open(self.folder / "refresh.lock", "a", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = self.read()
            yield state
            write_private(self.file, json.dumps(state, ensure_ascii=False, indent=1))


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _open(round_: dict[str, Any] | None) -> bool:
    return round_ is not None and round_["finished_at"] is None


def _silent(round_: dict[str, Any], now: dt.datetime) -> bool:
    return now - dt.datetime.fromisoformat(round_["sign_at"]) >= dt.timedelta(minutes=SILENT_MINUTES)


def _left(state: dict[str, Any]) -> list[str]:
    """What this round has to read, and nobody said what happened with."""
    round_ = state["round"]
    return [name for name in round_["asked"] if state["marks"].get(name, {}).get("round") != round_["id"]]


def _missed(state: dict[str, Any]) -> list[str]:
    """What this round marked and could not read, such as one that waits for a login."""
    marks, id_ = state["marks"], state["round"]["id"]
    return [name for name in state["round"]["asked"] if marks.get(name, {}).get("round") == id_ and marks[name]["state"] not in REACHED]


def _own(state: dict[str, Any], key: str) -> dict[str, Any]:
    """The round of this conversation. Another one that began later has another key."""
    round_ = state["round"]
    if not _open(round_):
        raise Refused(runs_here("no round is open: begin one with `wiki refresh start`"))
    if round_["key"] != key:
        raise Refused("another conversation took this round, so nothing was marked. Stop reading, and tell the person")
    return round_


# --- the list of the day in the proposal --------------------------------------


def _asked(item: dict[str, Any]) -> str:
    """What the owner is asked, without what was recorded in the item."""
    return item["mark"].partition("-")[0]


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """What came in, what changed and what closed between two readings of the list of the day."""
    old, new = ({item["code"]: item for item in payload["items"]} for payload in (before, after))
    evidence = {row["code"]: row["evidence"] for row in after["resolved"]}
    return {
        "new": [item for code, item in new.items() if code not in old],
        "changed": [{**item, "before": _asked(old[code])} for code, item in new.items() if code in old and item["mark"] != old[code]["mark"]],
        "closed": [{"code": code, "title": item["title"], "evidence": evidence.get(code), "before": _asked(item)}
                   for code, item in old.items() if code not in new],
    }


def still_out(proposal: dict[str, Any], main: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """The part of a comparison that the approved list does not have yet.

    When the approved branch changed the same item in another way, what it says is newer, and the proposal is not shown.
    """
    items = {item["code"]: item for item in main["items"]}
    gone = {row["code"] for row in main["resolved"]}

    def waits(item: dict[str, Any]) -> bool:
        there = items.get(item["code"])
        if there is None or _asked(there) != item["before"]:
            return False
        if "mark" not in item or _asked(item) != item["before"]:
            return True
        recorded = [(row["kind"], row["text"], row["at"]) for row in there["history"]]  # only a line of the history is new
        return any((row["kind"], row["text"], row["at"]) not in recorded for row in item["history"])

    return {
        "new": [item for item in proposal["new"] if item["code"] not in items and item["code"] not in gone],
        "changed": [item for item in proposal["changed"] if waits(item)],
        "closed": [item for item in proposal["closed"] if waits(item)],
    }


def _less(counts: dict[str, int], out: dict[str, int]) -> dict[str, int]:
    """What the round changed, without what is not in the wiki."""
    return {name: max(0, count - out.get(name, 0)) for name, count in counts.items()}


def _list_at(folder: RevisionFolder, commit: str, facts: RepositoryFacts) -> dict[str, Any]:
    folder.ref = commit
    return build_today(folder.refresh(), repository=facts, now=_now(), with_sources=False)


@contextlib.contextmanager
def _approved(root: Path) -> Iterator[RevisionFolder | None]:
    """The approved branch as this computer has it, or nothing where there is none."""
    try:
        revision = RevisionFolder(root, f"refs/remotes/origin/{remote_of(root)[1]}")
        revision.refresh()
    except (GitProblem, RevisionError):
        yield None
        return
    with revision:
        yield revision


# --- the status ---------------------------------------------------------------


class Status:
    """What the page of the desk and the conversation show.

    The desk asks every few seconds, and the pages are read again only when the commit or the day is another one.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self._known: dict[Any, Any] = {}

    def read(self, revision: RevisionFolder | None = None, *, facts: RepositoryFacts | None = None,
             now: dt.datetime | None = None, links: str = "web") -> dict[str, Any]:
        """From the pages of the approved revision, or from the files of the folder, which are read every time."""
        folder = revision.refresh() if revision else self.root
        config = load_config(folder)
        zone = owner_zone(config.today["timezone"])
        now = in_zone(now or _now(), zone)
        version = revision.commit if revision else None, now.date(), links
        if revision is None or self._known.get("version") != version:
            self._known = {"version": version}

        def once(name: Any, read: Callable[[], Any]) -> Any:
            if name not in self._known:
                self._known[name] = read()
            return self._known[name]

        def pages_now() -> Pages:
            found = facts or (repository_facts(revision.root, revision.commit) if revision else repository_facts(folder))
            return read_pages(folder, found, now=now, links=links)

        pages: Pages = once("pages", pages_now)
        state = Store(config.repo_id).read()
        proposal = state["proposal"]
        if proposal:
            # The agent works in the branch of its proposal, so the files of the folder may already have everything of it.
            with contextlib.nullcontext(revision) if revision else _approved(self.root) as main:
                if main and once(proposal["commit"], lambda: main.comes_after(proposal["commit"])):
                    proposal = None
                else:
                    there = main.path if main else folder
                    approved = once("list", lambda: build_today(there, repository=RepositoryFacts(), now=now, with_sources=False))
                    proposal = {**proposal, **still_out(proposal, approved)}
        has_copy = once("copy", lambda: revision.has(_CORE) if revision else (folder / _CORE).is_file())
        return build_status(pages, {**state, "proposal": proposal}, now, zone, has_copy=has_copy)


def build_status(pages: Pages, state: dict[str, Any], now: dt.datetime, zone: dt.tzinfo | None, *, has_copy: bool) -> dict[str, Any]:
    """The ``wiki_refresh.v1`` payload."""
    language = pages.config.language
    words = Words(language, now)

    def local(moment: str) -> dt.datetime:
        return in_zone(dt.datetime.fromisoformat(moment), zone)

    lines = [_line(row, state, words, local) for row in pages.lines.values()]
    outside = [{**{name: row[name] for name in ("id", "title", "url", "project", "project_id", "last_read", "reason_code", "reason")},
                "why": words.text["outside"][row["reason_code"]], "label": _by_page(row, words)} for row in pages.outside]
    proposal, out = state["proposal"], {}
    if proposal:
        changes = out = {name: len(proposal[name]) for name in ("closed", "changed", "new")}
        proposal = {
            **{name: proposal[name] for name in ("branch", "commit", "at")},
            **{name: [{key: value for key, value in item.items() if key != "before"} for item in proposal[name]] for name in changes},
            "label": words.text["proposal"].format(parts=words.changes(changes, waiting=True)),
        } if any(changes.values()) else None
    repository = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/blob/.+", pages.facts.page_base)
    return {
        "schema_version": SCHEMA, "repo_id": pages.config.repo_id, "language": language,
        "now": now.isoformat(), "commit": pages.facts.commit or None,
        "round": _round(state, {row["id"]: row for row in lines}, words, local, out),
        "warnings": pages.warnings, "proposal": proposal, "lines": lines, "outside": outside, "failures": _failures(lines, words.text),
        "counts": {
            "sources": sum(1 + len(row["with"]) for row in lines) + len(outside),
            "agent": sum(row["by"] == "agent" for row in lines), "login": sum(row["by"] == "login" for row in lines),
            "outside": len(outside), "undeclared": sum(row["reason_code"] == "undeclared" for row in outside),
        },
        "request": requests(language, has_copy=has_copy, repository=repository[1] if repository else ""),
    }


def _failures(lines: list[dict[str, Any]], text: dict[str, Any]) -> list[dict[str, Any]]:
    """A reason that many sources failed for, said once, as the round says it."""
    failed = [row for row in lines if row["state"] == "failed" and row["reason"] in text["reasons"]]
    return [{"reason": reason, "ids": ids, "label": text["same_reason"].format(reason=upper(text["reasons"][reason]), count=len(ids))}
            for reason in dict.fromkeys(row["reason"] for row in failed)
            if len(ids := [row["id"] for row in failed if row["reason"] == reason]) >= SAME_REASON]


def _by_page(row: dict[str, Any], words: Words) -> str:
    """The last reading that is written on the page."""
    when = words.when(dt.date.fromisoformat(row["last_read"])) if row["last_read"] else ""
    if row["page_state"] == "blocked":
        good = f" {words.text['good_part' if row['in_part'] else 'good'].format(when=when)}" if when else ""
        return words.text["page_blocked"].format(needs=(row["needs"] or "?").rstrip(".")) + good
    return words.text[f"page_{row['page_state'] if when else 'never'}"].format(when=when)


def _line(row: dict[str, Any], state: dict[str, Any], words: Words, local: Callable[[str], dt.datetime]) -> dict[str, Any]:
    """One line, with the newest of the two: what its page says and what was marked on this computer."""
    mark, text, asks = state["marks"].get(row["id"]), words.text, row["by"] == "login"
    if mark and row["last_read"] and row["last_read"] > local(mark["at"]).date().isoformat():
        mark = None  # it was read later, on another computer
    good = state["good"].get(row["id"])
    if good and (not row["last_read"] or local(good).date().isoformat() >= row["last_read"]):
        last_good: dt.datetime | dt.date | None = local(good)
    else:
        last_good = dt.date.fromisoformat(row["last_read"]) if row["last_read"] else None
    if mark:
        label = text[mark["state"]].format(
            when=words.when(local(mark["at"])), note=(mark["note"] or "").rstrip("."), reason=text["reasons"].get(mark["reason"], ""))
        if mark["state"] in ("failed", "login") and last_good:
            in_part = row["in_part"] and not isinstance(last_good, dt.datetime)
            label += f" {text['good_part' if in_part else 'good'].format(when=words.when(last_good))}"
        asks = asks and mark["state"] != "login" and local(mark["at"]).date() != words.today
    else:
        label = _by_page(row, words)
    if asks:
        label += f" {text['login']}"
    return {
        **{name: row[name] for name in ("id", "title", "url", "project", "project_id", "by", "with", "last_read")},
        "state": mark["state"] if mark else row["page_state"],
        "at": local(mark["at"]).isoformat() if mark else None,
        "reason": mark["reason"] if mark else None,
        "missing": mark["note"] if mark and mark["state"] == "partial" else None if mark else row["needs"],
        "last_good": last_good.isoformat() if last_good else None,
        "label": label,
    }


def _round(state: dict[str, Any], lines: dict[str, dict[str, Any]], words: Words, local: Callable[[str], dt.datetime],
           out: dict[str, int]) -> dict[str, Any] | None:
    """The round in one sentence. ``out`` is how much of its proposal is not in the wiki yet."""
    round_, text = state["round"], words.text
    if round_ is None:
        return None
    left = _left(state)
    marks = {name: state["marks"][name] for name in round_["asked"] if name not in left}
    reached = sum(mark["state"] in REACHED for mark in marks.values())
    read = any(mark["state"] in REACHED and mark["state"] != "listed" for mark in marks.values())  # a list of files has nothing to review
    not_read = [{"id": name, "title": lines[name]["title"] if name in lines else name, "reason": mark["reason"] or "login"}
                for name, mark in marks.items() if mark["state"] not in REACHED]
    asked, done = len(round_["asked"]), len(marks)
    began, sign = local(round_["started_at"]), local(round_["sign_at"])
    counts = round_["counts"]
    if not _open(round_):
        name, counts = "finished", _less(counts, out)
        changes = words.changes(counts)
        said = [text["finished"].format(reached=reached, asked=asked, when=words.when(local(round_["finished_at"])))]
        if changes or reached and not any(out.values()):  # when nothing was read, nobody knows if something changed
            said.append(f"{upper(changes)}." if changes else text["nothing"])
    else:
        name = "silent" if _silent(round_, words.now) else "open"
        said = [text["silent"].format(sign=words.since(sign), began=words.when(began), done=done, asked=asked) if name == "silent"
                else text["reading" if left or not read else "reviewing"].format(since=words.since(began), done=done, reached=reached, asked=asked)]
        if waits := [bare(row["title"]) for row in not_read if row["reason"] == "login"]:
            said.append(text["waits_one" if len(waits) == 1 else "waits_many"].format(names=words.join(waits)))
    said += _not_read([row for row in not_read if name == "finished" or row["reason"] != "login"], text)
    return {
        "state": name, "started_at": began.isoformat(), "sign_at": sign.isoformat(), "said": round_["said"],
        "finished_at": local(round_["finished_at"]).isoformat() if round_["finished_at"] else None,
        "asked": asked, "done": done, "reached": reached, "left": left, "not_read": not_read,
        "counts": counts, "label": " ".join(said),
    }


def _not_read(rows: list[dict[str, Any]], text: dict[str, Any]) -> list[str]:
    """What could not be read, with a reason that many of them share said once."""
    said, alone = [], []
    for reason in dict.fromkeys(row["reason"] for row in rows):
        same = [bare(row["title"]) for row in rows if row["reason"] == reason]
        if len(same) >= SAME_REASON:
            said.append(text["same_reason"].format(reason=upper(text["reasons"][reason]), count=len(same)))
        else:
            alone += [f"{title}, {text['reasons'][reason]}" for title in same]
    return said + ([text["not_read"].format(names="; ".join(alone))] if alone else [])


# --- what an agent does -------------------------------------------------------


class Round:
    """The commands of the agent that reads. ``root`` is the folder where it works, in the repository of the wiki."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.config = load_config(root)
        self.store = Store(self.config.repo_id)
        self.zone = owner_zone(self.config.today["timezone"])

    def _words(self) -> Words:
        return Words(self.config.language, in_zone(_now(), self.zone))

    def _day(self, moment: str) -> dt.date:
        return in_zone(dt.datetime.fromisoformat(moment), self.zone).date()

    def _bring(self, *branches: str) -> tuple[str, dict[str, str]]:
        """The approved branch, and the commits of the ones that the remote has."""
        _address, main = remote_of(self.root)
        found = bring(self.root, main, *branches)
        if main not in found:
            raise GitProblem("no_remote", f"origin has no branch {main}")
        return main, found

    def _refuse_busy(self, state: dict[str, Any]) -> None:
        round_ = state["round"]
        if not _open(round_) or _silent(round_, _now()):
            return
        words = self._words()
        since, sign = (in_zone(dt.datetime.fromisoformat(round_[name]), self.zone) for name in ("started_at", "sign_at"))
        raise Refused(words.text["busy"].format(since=words.since(since), sign=words.when(sign))
                      + runs_here("\nOnly the conversation that began it goes on, with the key that its `wiki refresh start` printed."))

    def start(self, only: str = "") -> dict[str, Any]:
        """Open a round, or take one that is silent, with what it already marked today. Without the network nothing begins."""
        text = strings(self.config.language)
        self._refuse_busy(self.store.read())
        try:
            main, _found = self._bring()
        except GitProblem as problem:
            raise Refused(f"{text['offline_start']} ({problem})") from problem
        with RevisionFolder(self.root, f"refs/remotes/origin/{main}") as revision:
            folder = revision.refresh()
            pages = read_pages(folder, repository_facts(self.root, revision.commit), now=_now())
            if not pages.lines:
                raise Refused(f"{text['nothing_declared']} (`refresh_by: agent`)")
            proposal, gone = self._still_there(revision, self.store.read()["proposal"])
        asked = [name for name, row in pages.lines.items() if not only or only in (name, *(other["id"] for other in row["with"]))]
        if not asked:
            raise Refused(f"no source that a round reads has this page_id: {only}")
        if only and (waits := [name for name in self._waits_from_today(self.store.read(), pages) if name not in asked]):
            raise Refused(runs_here(f"a round of today stopped before it read {', '.join(waits)}, and one source alone would leave "
                                    "this out. Go on with it first, with `wiki refresh start`"))
        with self.store.change() as state:
            self._refuse_busy(state)  # another conversation may have begun meanwhile
            now, old = _now(), state["round"]
            # What was read on another day, or a source that was asked for by its name, is read again. A round of today
            # that only has that source left goes on, with all that it asked for.
            left, wanted = self._waits_from_today(state, pages), asked
            missed = _missed(state) if self._from_today(old) else []
            goes_on = self._from_today(old) and (not only or set(left) <= set(asked) and bool(set(left + missed) & set(asked)))
            asked = [name for name in old["asked"] if name in pages.lines] if goes_on and only else asked
            if goes_on:  # the person may have entered the account, or the network may be back: it is asked for again
                for name in set(missed) & set(wanted):
                    state["marks"][name]["round"] = ""
            state["round"] = {
                "id": old["id"] if goes_on else uuid.uuid4().hex, "key": uuid.uuid4().hex[:6],
                "started_at": old["started_at"] if goes_on else now.isoformat(), "sign_at": now.isoformat(), "said": None,
                "finished_at": None, "asked": asked, "lines": {name: [other["id"] for other in row["with"]] for name, row in pages.lines.items()},
                # What another round proposed and is not in the wiki yet comes in during this one
                "counts": _less(old["counts"], gone) if goes_on else {name: len((proposal or {}).get(name, ())) for name in ("new", "changed", "closed")},
            }
            state["proposal"] = proposal
            left, key = _left(state), state["round"]["key"]
        lines = "nothing more, because every source already has an answer" if not left else "1 line" if len(left) == 1 else f"{len(left)} lines"
        return {
            "round": key, "left": [pages.lines[name] for name in left], "done": [name for name in asked if name not in left],
            "proposal": proposal, "guide": runs_here(GUIDE.format(key=key, count=lines, example=(left or asked)[0])),
            "problems": [f"{row['path']}: {row['reason']}" for row in pages.outside if row["reason_code"] == "declaration"],
        }

    def _from_today(self, round_: dict[str, Any] | None) -> bool:
        return _open(round_) and self._day(round_["started_at"]) == self._day(_now().isoformat())

    def _waits_from_today(self, state: dict[str, Any], pages: Pages) -> list[str]:
        """What a round of today that stopped still has to read, without a source that left the wiki."""
        return [name for name in _left(state) if name in pages.lines] if self._from_today(state["round"]) else []

    def _still_there(self, revision: RevisionFolder, proposal: dict[str, Any] | None) -> tuple[dict[str, Any] | None, dict[str, int]]:
        """The proposal without what the approved branch already has, and how much of it was discarded with its branch."""
        if proposal is None or revision.comes_after(proposal["commit"]):
            return None, {}
        _main, found = self._bring(proposal["branch"])
        main = build_today(revision.path, repository=RepositoryFacts(), now=_now(), with_sources=False)
        waits = still_out(proposal, main)
        if proposal["branch"] not in found:
            return None, {name: len(rows) for name, rows in waits.items()}
        return ({**proposal, **waits} if any(waits.values()) else None), {}

    def mark(self, key: str, sources: Iterable[str] = (), state: str = "", *, reason: str = "", note: str = "") -> dict[str, Any]:
        """Keep what happened with these sources. Without one, it only gives a sign that the conversation goes on."""
        note = " ".join(note.split())
        if len(note) > NOTE_LIMIT:
            raise Refused(f"a note has up to {NOTE_LIMIT} characters: say it in one short sentence")
        if note and (scan_secrets(note) or looks_secret(note)):
            raise Refused("the note looks like it has a password, a code or a key, and nothing was kept: write it in another way")
        if state in ("partial", "written") and not note:
            raise Refused(f"`{state}` needs `--note`, with {'what is missing' if state == 'partial' else 'what was written'}")
        if (state == "failed") != bool(reason) or (reason and reason not in REASONS):
            raise Refused(f"`failed` needs `--reason`, and no other state has one: {', '.join(REASONS)}")
        with self.store.change() as kept:
            round_ = _own(kept, key)
            owner = {name: line for line, others in round_["lines"].items() for name in (line, *others)}
            if unknown := [name for name in sources if name not in owner]:
                raise Refused(f"no source of this round has this page_id: {', '.join(unknown)}")
            now = _now().isoformat()
            for name in dict.fromkeys(owner[name] for name in sources):
                kept["marks"][name] = {"state": state, "at": now, "reason": reason or None, "note": note or None, "round": round_["id"]}
                if state in GOOD:
                    kept["good"][name] = now
            round_["sign_at"], round_["said"] = now, None if state else note or None
            return {"asked": len(round_["asked"]), "left": _left(kept)}

    def propose(self, key: str, branch: str = "") -> dict[str, Any]:
        """Compare the list of the day in the branch of the round with the one it began from, and keep what is different."""
        kept = self.store.read()
        _own(kept, key)
        branch = branch or (kept["proposal"] or {}).get("branch") or ""
        if not branch:
            raise Refused("say the branch of the proposal with `--branch`")
        if not re.fullmatch(r"\w[\w./-]*", branch) or branch == remote_of(self.root)[1]:
            raise Refused(f"this is not the name of a branch with a proposal: {branch}")
        main, found = self._bring(branch)
        counts, proposal, gone = None, None, {}
        if branch in found:
            with RevisionFolder(self.root, f"refs/remotes/origin/{main}") as revision:
                revision.refresh()
                base, facts = revision.common(found[branch]), repository_facts(self.root)
                approved, before, after = (_list_at(revision, commit, facts) for commit in (found[main], base, found[branch]))
            unread = [row for row in after["warnings"] if row["severity"] == "error"
                      and all((row["code"], row["path"], row["message"]) != (old["code"], old["path"], old["message"]) for old in before["warnings"])]
            if unread:  # an item that nobody can read would look like one that closed
                told = "".join(f"\n{row['path']}:{row['line']}: {row['message']}" for row in unread[:5])
                raise Refused(f"the list in {branch} has {len(unread)} new errors, so nothing was compared. Correct them first:{told}")
            changes = compare(before, after)
            if base != found[branch]:  # after it was integrated there is nothing to count, and the first count stays
                counts = {name: len(rows) for name, rows in changes.items()}
            waits = still_out(changes, approved)
            if any(waits.values()):
                proposal = {"branch": branch, "commit": found[branch], "at": _now().isoformat(), **waits}
        elif kept["proposal"]:
            with RevisionFolder(self.root, f"refs/remotes/origin/{main}") as revision:
                revision.refresh()
                proposal, gone = self._still_there(revision, kept["proposal"])
        with self.store.change() as state:
            round_ = _own(state, key)
            round_["sign_at"], state["proposal"] = _now().isoformat(), proposal
            round_["counts"] = _less(counts or round_["counts"], gone)
        return {"branch": branch, "there": branch in found,
                "waits": {name: [row["code"] for row in (proposal or {}).get(name, ())] for name in ("new", "changed", "closed")}}

    def finish(self, key: str) -> dict[str, Any]:
        """End the round, after the approved branch was downloaded with what was integrated."""
        kept = self.store.read()
        _own(kept, key)
        if left := _left(kept):
            raise Refused(f"nobody said what happened with {len(left)} of the sources: {', '.join(left)}. "
                          + runs_here(f"Mark each one first, such as with `wiki refresh mark --round {key} {left[0]} failed --reason time`"))
        main, _found = self._bring()
        with RevisionFolder(self.root, f"refs/remotes/origin/{main}") as revision:
            revision.refresh()
            proposal, gone = self._still_there(revision, kept["proposal"])
        with self.store.change() as state:
            round_ = _own(state, key)
            round_["sign_at"] = round_["finished_at"] = _now().isoformat()
            round_["counts"] = _less(round_["counts"], gone)
            state["proposal"] = proposal
        return {"proposal": proposal}


def words_of_a_mark() -> str:
    """The states and the reasons, for the guide and for the help of the command."""
    rows = [*STATES.items(), ("", ""), *((f"--reason {name}", about) for name, about in REASONS.items())]
    return "\n".join(f"  {name:<18} {about}".rstrip() for name, about in rows)
