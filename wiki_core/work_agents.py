"""The conversations of agents, as any program can tell them, and what each one is doing.

A reader such as :mod:`wiki_core.work_t3_code` fills in one :class:`Thread` for each
conversation. Everything that has to be decided is decided here, once for all readers:
whether a task works, waits, delivered or stopped is in :meth:`Tree.state`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import reduce
from typing import Any

from wiki_core.detectors.secrets import scan_secrets
from wiki_core.today_dates import normalized
from wiki_core.today_items import first_sentences, plain_text, without_controls

# A task that says it works and gives no sign for longer than this, without waiting for anything, is stuck.
SILENT_AFTER = dt.timedelta(minutes=30)
READ_LETTERS = 6000  # of a message, from its start
SAID_LETTERS = 280
TITLE_LETTERS = 48
LINE_LETTERS = 80
LAST_LINES = 5  # the line for the person is one of these, because a program may ask for a last line of its own
OPEN = ("working", "resting")

# What only makes sense to who works on the files. Code between backticks is found apart.
_TECHNICAL_RE = re.compile(
    r"\bPRs?\b|\bcommits?\b|\bSHA\b|\bbranch(?:es)?\b|\bmerge[ds]?\b|\bworktrees?\b|\brebase[ds]?\b|\borigin/|\b[dn]a main\b"
    r"|\b(?:test suite|suíte)\b|#\d+|`|\b(?=[a-f]*\d)(?=\d*[a-f])[0-9a-f]{7,40}\b", re.IGNORECASE)
_SENTENCE_RE = re.compile(r".+?(?:[.!?…]+[\"'»”’)\]]*(?=\s|$)|$)")
_BULLET_RE = re.compile(r"(?:>\s*|[-*+]\s+(?:\[.\]\s+)?|\d+[.)]\s+)+")
_CODE_RE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_NOTHING = r"(?:nothing|none|nada|ningun[ao]?|nenhuma?|n/a)"
_FOR_NOW = (r"(?:(?:right|for)\s+now|now|yet|today|more|else|needed|(?:from|for)\s+you|por\s+(?:ahora|agora|enquanto)|agora|ahora|ainda|todav[ií]a"
            r"|hoje|hoy|m[aá]i?s|(?:de|para)\s+(?:você|ti)|no\s+momento)")
# Only «nothing», or «nothing for now». With anything after it, it may be a request, as in «nothing yet, answer the bank», and none may be lost.
_NOTHING_RE = re.compile(rf"\W*(?:{_NOTHING}(?:\s+{_FOR_NOW})?\W*)?", re.IGNORECASE)


@dataclass(frozen=True)
class Comment:
    """What the person wrote and the passage they attached it to, kept apart."""

    quote: str
    text: str
    at: dt.datetime


@dataclass
class Asked:
    """Something that the person asked in a conversation."""

    text: str
    at: dt.datetime
    seen: bool = False  # an agent has said or done something after it
    answer: str = ""
    answered_at: dt.datetime | None = None


@dataclass
class Question:
    """What the person has to answer or to do, which holds the conversation until then."""

    text: str
    why: str
    since: dt.datetime | None
    short: str = ""
    earlier: list[Question] = field(default_factory=list, kw_only=True)
    owner_only: bool = field(default=False, kw_only=True)  # a live host form, permission or private step
    owner_refs: frozenset[bytes] = field(default_factory=frozenset, kw_only=True, repr=False)
    codes: tuple[str, ...] = ()  # what it has between backticks, such as the code of an item of the list of the day
    event: str = field(default="", kw_only=True)  # opaque identity, including when timestamps coincide
    completed: bool = field(default=False, kw_only=True)


@dataclass
class Proposal:
    title: str
    link: str
    state: str  # open, draft or merged
    at: dt.datetime | None


@dataclass
class Thread:
    """One conversation. Without a ``parent`` it is a project, and the ones below it are its tasks."""

    id: str
    title: str
    link: str | None = None
    parent: str = ""
    kind: str = "agent"  # or "machine": a command that runs on this computer without an agent beside it
    # "working" says that it works. "resting" ended its turn and is still open. "done" and "failed" ended. "idle" is none of them.
    status: str = "idle"
    since: dt.datetime | None = None
    last_sign_at: dt.datetime | None = None
    ended_at: dt.datetime | None = None
    seen_at: dt.datetime | None = None  # when the person last opened it
    model: str = ""
    waits_for: str = ""  # a command or the queue, in words. Another task is known by its parent.
    steps: tuple[int, int] | None = None  # how many conversations it opened, and how many of them ended
    line: str = ""  # what its agent wrote for the person at the end, as in "For you: the gate opens again"
    said: str = ""
    said_at: dt.datetime | None = None
    asked: list[Asked] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)
    last_person: dt.datetime | None = None
    text_replies: dict[str, dt.datetime] = field(default_factory=dict)
    replies: dict[str, dt.datetime] = field(default_factory=dict)
    closing: Question | None = None  # separate from live interactive cards
    closing_failed: bool = field(default=False, kw_only=True)  # a failed turn since this question
    words_key: tuple = ()  # version of the conversation and its last messages
    proposals: list[Proposal] = field(default_factory=list)
    spent: tuple[float, bool] | None = None  # today, in any unit, to compare the projects, and whether it has everything


@dataclass(frozen=True)
class Delegated:
    """A conversation to which the person brought a task of a wiki, by the line that the Desk writes in the message."""

    repo_id: str
    project: str
    kind: str  # item, action, agent or project
    id: str
    thread: str
    title: str
    link: str | None
    at: dt.datetime | None
    closed: bool


@dataclass
class Agents:
    """What a reader found. ``missing`` is the key of the text that says what could not be read."""

    threads: list[Thread]
    missing: str = ""
    delegated: list[Delegated] = field(default_factory=list)  # also of conversations that ended, which are not in ``threads``


class Unread(Exception):
    """A reader could not read. The message is a key of the texts, and never has content."""


# --- texts --------------------------------------------------------------------


def visible(text: str, hidden: str) -> str:
    """Text that somebody else wrote as it may be shown, on one line: no control character, and a notice in its place when it has an access secret."""
    text = without_controls(text)
    return hidden if text and scan_secrets(text) else " ".join(text.split())


def _start(markdown: str, hidden: str) -> str:
    """The first pages of a long message, or the notice. It ends at the end of a line, so that no secret loses the half that shows what it is.

    Dictated text may be one line. It ends at a space, and is searched for secrets a little beyond it.
    """
    markdown = without_controls(markdown)
    if len(markdown) > READ_LETTERS:
        start = markdown[:READ_LETTERS]
        lines = start.rpartition("\n")[0]
        if not lines.strip() and scan_secrets(markdown[:READ_LETTERS + 1000]):
            return hidden
        markdown = lines if lines.strip() else start.rpartition(" ")[0]
    return hidden if scan_secrets(markdown) else markdown


def codes_in(markdown: str) -> tuple[str, ...]:
    """What a text has between backticks."""
    return tuple(found.group(2).strip() for found in _CODE_RE.finditer(markdown))


def subject_refs(*texts: str, codes: Iterable[str] = ()) -> frozenset[bytes]:
    """Match a form to a wiki item without keeping additional form text on the thread."""
    keys = {"code:" + code for code in codes if code}
    for text in texts:
        if not text:
            continue
        keys.update("code:" + code for code in codes_in(text) if code)
        label = " ".join(normalized(plain_text(without_controls(text))).split()).rstrip(" .?!")
        if label:
            keys.add("text:" + label)
    return frozenset(hashlib.sha256(key.encode("utf-8", "replace")).digest() for key in keys)


def _lines(markdown: str) -> Iterator[str]:
    """The sentences of a message: no code blocks, tables, rules or headings."""
    for line in re.sub(r"```.*?(?:```|\Z)", "\n", markdown, flags=re.DOTALL).splitlines():
        line = line.strip()
        if line and line[0] not in "|#<" and not re.fullmatch(r"[-*_=\s]+", line):
            line = _BULLET_RE.sub("", line, count=1) if _BULLET_RE.match(line) else line
            yield line


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit * 1.5 else f"{text[:limit].rsplit(' ', 1)[0]}…"


def _find_line(markdown: str, start: str) -> tuple[list[str], int, str]:
    """The lines of an answer, the place of the one that its agent leaves for the person at the end, and what it says after ``start``."""
    start = start.rstrip(": ")
    if start.casefold() in markdown.casefold():  # most answers do not have it, and to look at each line takes long
        wanted, lines = re.compile(rf"{re.escape(start)}\s*:\s*(.+)", re.IGNORECASE), markdown.rstrip().splitlines()
        for place in range(len(lines) - 1, max(-1, len(lines) - 1 - LAST_LINES), -1):
            line = lines[place].strip()
            found = wanted.match(plain_text(_BULLET_RE.sub("", line, count=1) if _BULLET_RE.match(line) else line))
            if found and not _NOTHING_RE.fullmatch(found.group(1)):
                return lines, place, found.group(1)
    return [], -1, ""


def line_for_person(markdown: str, start: str, hidden: str) -> tuple[str, str]:
    """The line that an agent leaves for the person, without the words that ``start`` it, and the rest of the answer."""
    markdown = without_controls(markdown)
    lines, place, text = _find_line(markdown, start)
    if place < 0:
        return "", markdown
    text = _cut(visible(text, hidden), LINE_LETTERS).rstrip(". ")
    return text[:1].upper() + text[1:], "\n".join(lines[:place] + lines[place + 1:])


def need_of_person(markdown: str, start: str, hidden: str, since: dt.datetime | None) -> Question | None:
    """What an agent says at the end of an answer that it needs from the person."""
    text, _rest = line_for_person(markdown, start, hidden)
    if not text:
        return None
    lines, place, _text = _find_line(without_controls(markdown), start)
    return Question(text, "", since, codes=codes_in(lines[place]))


def _joined(first: str, second: str) -> str:
    """Two lines in one text, with a full stop between them when the first one has nothing at its end."""
    return f"{first}{'' if not first or first[-1] in '.!?…:;,' else '.'} {second}".strip()


def brief(markdown: str, hidden: str, limit: int = SAID_LETTERS) -> str:
    """The first sentences of a message. A secret is looked for before they are cut."""
    markdown = _start(markdown, hidden)
    if markdown == hidden:
        return hidden
    return _cut(first_sentences(plain_text(reduce(_joined, _lines(markdown), "")) or plain_text(markdown), limit), limit)


def in_plain_words(markdown: str, hidden: str, limit: int = SAID_LETTERS) -> str:
    """The first sentences of a message that anybody understands, or nothing when it has none."""
    markdown = _start(markdown, hidden)
    if markdown == hidden:
        return hidden
    kept = ""
    for line in _lines(markdown):
        for sentence in _SENTENCE_RE.findall(line):
            sentence = sentence.strip()
            if _TECHNICAL_RE.search(sentence) or sentence.endswith(":") or len(sentence.split()) < 3:
                if kept:
                    return kept  # what comes after a gap may not follow from what was kept
                continue
            sentence = plain_text(sentence)
            if kept and len(kept) + len(sentence) > limit:
                return kept
            kept = _joined(kept, sentence)
            if len(kept) > limit:
                return _cut(kept, limit)
    return kept


def short_title(title: str) -> str:
    """``Front 2: the reader (owner/wiki)`` is ``The reader``: no number of who does it, no repository, no second half."""
    text = " ".join(title.split())
    text = re.sub(r"^[^\W\d]+ \d+\s*[:.–—-]\s+(?=\S)", "", text)
    text = re.sub(r"\s+\((?=[^()\s]*[-/_])[^()\s]+\)$", "", text)
    if len(text) > TITLE_LETTERS and 0 < (cut := text.find(": ")):
        text = text[:cut]
    if len(text) > 1.5 * TITLE_LETTERS:  # its details, and not a name: the first part of them says enough
        end = re.search(r"\s\(|[,;.]\s|\s[–—-]\s", text[TITLE_LETTERS // 3:])
        text = text[:TITLE_LETTERS // 3 + end.start()] if end else text
        text = _cut(text, TITLE_LETTERS)
    return text[:1].upper() + text[1:]


def _make_visible(thread: Thread, hidden: str) -> None:
    """Every text of a conversation, whatever its reader did. A long one was already searched for secrets before it was cut."""
    rows = [(thread, ("title", "waits_for", "model", "line", "said")), *((row, ("text", "answer")) for row in thread.asked),
            *((row, ("text", "why", "short")) for row in thread.questions), *((row, ("title",)) for row in thread.proposals)]
    for row, names in rows:
        for name in names:
            setattr(row, name, visible(getattr(row, name), hidden))


# --- what each one is doing ----------------------------------------------------


class Tree:
    """The conversations and the ones that each of them opened."""

    def __init__(self, threads: Iterable[Thread], now: dt.datetime, strings: dict[str, Any]) -> None:
        self.now, self.strings = now, strings
        self.threads = {thread.id: thread for thread in threads}
        self.below: dict[str, list[Thread]] = {}
        for thread in self.threads.values():
            _make_visible(thread, strings["hidden"])
            if thread.parent:
                self.below.setdefault(thread.parent, []).append(thread)
        self._states: dict[str, tuple[str, str]] = {}

    @property
    def projects(self) -> list[Thread]:
        return [thread for thread in self.threads.values() if not thread.parent]

    def all_below(self, thread: Thread) -> Iterator[Thread]:
        """The thread and every one under it, each one once."""
        found, waiting = {thread.id}, [thread]
        while waiting:
            current = waiting.pop()
            yield current
            for child in self.below.get(current.id, ()):
                if child.id not in found:
                    found.add(child.id)
                    waiting.append(child)

    def last_sign(self, thread: Thread) -> dt.datetime | None:
        """The last thing that moved in it or in any one under it."""
        signs = [moment for one in self.all_below(thread) for moment in (one.last_sign_at, one.ended_at) if moment]
        return max(signs, default=None)

    def state(self, thread: Thread) -> tuple[str, str]:
        """What a task is doing, and what it waits for. This is the only place that decides it.

        1. A task that ended is ``done`` or ``failed``, and a command that runs is ``working``.
        2. With an open question, it is ``waiting`` for the person.
        3. When one that it opened works, it is ``working`` too: the signs of a task are also those of the ones below it.
        4. When it says that it works and gave a sign in the last 30 minutes, it is ``working``.
        5. Otherwise, with a command, a place in the queue or a task that is not stuck to wait for, it is ``waiting``.
        6. When its turn ended and nothing is left to wait for, it ``delivered``, and nobody has read it yet.
        7. What is left says that it works, gives no sign and waits for nothing: it is ``stuck``.
        """
        if thread.id not in self._states:
            self._states[thread.id] = ("waiting", "")  # for a loop between two conversations, which must not hang this
            self._states[thread.id] = self._decide(thread)
        return self._states[thread.id]

    def _decide(self, thread: Thread) -> tuple[str, str]:
        if thread.status in ("done", "failed"):
            return thread.status, ""
        if thread.kind == "machine":
            return "working", ""
        if thread.questions:
            return "waiting", self.strings["you"]
        opened = [(child, self.state(child)[0]) for child in self.below.get(thread.id, ()) if child.status in OPEN]
        if any(state == "working" for _child, state in opened):
            return "working", ""
        sign = self.last_sign(thread)
        if thread.status == "working" and sign and self.now - sign <= SILENT_AFTER:
            return "working", ""
        if thread.waits_for:
            return "waiting", thread.waits_for
        for child, state in opened:
            if state in ("waiting", "delivered"):
                return "waiting", self.strings["another_task"].format(title=short_title(child.title))
        return ("delivered" if thread.status == "resting" else "stuck"), ""

    def project_state(self, project: Thread) -> str:
        """``needs_you`` before all; then what moves, what waits, what stopped, and ``quiet``."""
        if any(one.questions for one in self.all_below(project)):
            return "needs_you"
        states = {self.state(task)[0] for task in self.below.get(project.id, ()) if task.status in OPEN}
        if project.status in OPEN:
            states.add(self.state(project)[0])
        for state, found in (("working", {"working"}), ("waiting", {"waiting", "delivered"}), ("stuck", {"stuck"})):
            if states & found:
                return state
        return "stuck" if project.status == "failed" else "quiet"

    def working(self, thread: Thread) -> int:
        """How many agents are working in it now."""
        return sum(one.kind == "agent" and one.status == "working" and self.state(one)[0] == "working"
                   for one in self.all_below(thread))
