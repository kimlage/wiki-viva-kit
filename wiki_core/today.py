"""What needs the owner today: one read-only list from actions and request lists.

The owner asks "what do I have for today?" almost every day. This module answers
from the pages themselves, without an index, a model or a write: the active
action pages, the request lists named in ``today.lists`` and the source pages.
The result is the ``wiki_today.v1`` payload; ``wiki_core.today_text`` writes it
as Markdown. The page format is in docs/references/guides/today.md.
"""

from __future__ import annotations

import datetime as dt
import os
import posixpath
import re
import subprocess
from collections.abc import Callable, Collection, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import astuple, dataclass, field, replace
from functools import cached_property
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote, unquote as url_unquote

from wiki_core.action_state import TERMINAL_ACTION_STATES, legacy_action_state_from_body, resolve_action_state
from wiki_core.config import WikiConfig, load_config
from wiki_core.detectors.secrets import scan_secrets
from wiki_core.freshness import parse_updated_date
from wiki_core.frontmatter import FRONTMATTER_RE, parse_frontmatter, parse_frontmatter_flat, unquote
from wiki_core.paths import WikiPaths
from wiki_core.project_looks import catalog, project_for
from wiki_core.revision_folder import RevisionFolder
from wiki_core.today_answers import Answered, back_on, item_mark
from wiki_core.today_dates import Moment, UnreadableDate, in_zone, long_day_label, moment_label, normalized, read_field
from wiki_core.today_items import (
    CARD_HEADINGS, Card, Link, ListItem, Masked, Record, first_sentences, own_label, plain_text, read_card_section,
    read_request_list, rewrite_links,
)
from wiki_core.today_text import table_warnings, today_strings
from wiki_core.traversal import wiki_markdown_files

TODAY_SCHEMA_VERSION = "wiki_today.v1"
CARD_PARTS = ("question", "why", "recommendation", "answers")
RESOLVED_DAYS = 7
# After this long, an answer that no agent has handled is reported.
HANDLE_WITHIN_DAYS = 2
# Problems that may hide or mix up a request. Every other warning is advice.
ERROR_CODES = frozenset({
    "unparsed_item", "unparsed_date", "unparsed_closed", "unparsed_card", "unparsed_answer", "unclosed_code",
    "doubtful_year", "missing_code", "duplicate_code", "missing_list", "unreadable_list", "unreadable_page",
    "unreadable_action", "secret_hidden", "invalid_source_id",
})
_BAND = {"overdue": 0, "today": 0, "tomorrow": 1, "week": 2, "later": 3, "undated": 4}
_PRIORITY = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
_WORK_STATE = {"in_progress": 0, "open": 1, "blocked": 2, "waiting_human": 3}
_SOURCE_STATE = {"blocked": 0, "due": 1, "never": 2, "read": 3}
_SCHEME_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_UNSAFE_SCHEMES = ("javascript:", "data:", "vbscript:")
_TERMINAL_RE = re.compile(
    rf"^action_state:[ \t]*[\"']?(?:{'|'.join(TERMINAL_ACTION_STATES)})[\"']?[ \t]*(?:#.*)?$", re.MULTILINE
)
# Receipts and dialogue can be most of an action page, and this list never shows them.
_HISTORY_RE = re.compile(
    r"^(?:action_state_history|action_dialogue):.*(?:\n(?:[ \t]+.*|-(?:[ \t].*)?|[ \t]*(?=\n)))*", re.MULTILINE
)
_HEADING_RE = re.compile(r"#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*")
# A header that nobody closed, or that does not open the page: its lines are still there to be read.
_FIELDS_RE = re.compile(r"(?:(?:[\w-]+:|-(?![ \t]+(?:\[.\][ \t]+)?\*\*)|[ \t]+\S).*\n?)*")  # a bold bullet is a request
_LOOSE_HEADER_RE = re.compile(rf"\s*---[ \t]*\r?\n({_FIELDS_RE.pattern})(?:---[ \t]*(?:\r?\n|\Z))?")
# Pages that explain a folder and are not one of its records.
_FOLDER_PAGES = {"index.md", "README.md", "AGENTS.md"}


# --- where the content comes from ---------------------------------------------


@dataclass(frozen=True)
class RepositoryFacts:
    """Commit and addresses of the content.

    The folder of a revision knows neither, so ``build_revision_today`` passes the
    facts of the repository it came from.
    """

    page_base: str = ""  # such as https://github.com/<owner>/<repository>/blob/main
    commit: str = ""
    commit_at: str = ""
    local_root: str = ""
    behind: int = 0  # approved commits that are already on this disk and not in the content


def repository_facts(root: Path, ref: str = "HEAD") -> RepositoryFacts:
    """Read the commit of ``ref`` and, when the origin is GitHub, the address of the pages.

    Everything comes from this disk: a folder is behind when its own copy of the
    remote default branch has commits that ``ref`` does not have.
    """
    root = Path(root).resolve()
    facts = RepositoryFacts(local_root=str(root))
    if not (root / ".git").exists() or ref.startswith("-"):
        return facts
    from wiki_core.git_env import local_git_environment, local_git_executable
    from wiki_core.repo_read import remote_identity

    try:
        executable, environment = local_git_executable(), local_git_environment()
    except ValueError:
        return facts

    def git(*args: str) -> str:
        try:
            done = subprocess.run([executable, "-C", str(root), *args], capture_output=True, text=True,
                                  env=environment, check=False, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    commit, _, commit_at = git("log", "-1", "--format=%h %cI", ref).partition(" ")
    branch = git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD").partition("/")[2] or "main"
    behind = int(git("rev-list", "--count", f"{ref}..refs/remotes/origin/{branch}") or 0)
    facts = replace(facts, commit=commit, commit_at=commit_at, behind=behind)
    try:
        host, *path = remote_identity(git("config", "--get", "remote.origin.url"))[0].split("/")
    except ValueError:
        return facts
    if host != "github.com" or len(path) != 2:
        return facts
    return replace(facts, page_base=f"https://github.com/{path[0]}/{path[1]}/blob/{quote(branch)}")


class _Addresses:
    """Turn the links of a page into addresses that open from a conversation."""

    def __init__(self, root: Path, base: str, local_root: str, mode: str, repository: str = "") -> None:
        self.root = root
        self.base = base
        self.bases = [f"{address.rstrip('/')}/".lower() for address in (base, repository) if address]
        self.local_root = local_root or str(root)
        self.mode = "local" if mode == "web" and not base else mode

    def page(self, rel: str, anchor: str = "") -> str:
        if self.mode == "raw":
            return rel
        if self.mode == "local":
            return os.path.normpath(os.path.join(self.local_root, rel))
        address = f"{self.base}/{quote(rel, safe='/~!$&*+,;=:@')}"
        return f"{address}#{quote(url_unquote(anchor), safe='-._~')}" if anchor else address

    def target(self, href: str, page: str) -> str | None:
        """Path inside the wiki that a link points to, or ``None`` for anything else."""
        if base := next((base for base in self.bases if href.lower().startswith(base)), ""):
            # The full address of a page is the same page.
            href, page = href[len(base):], ""
        if _SCHEME_RE.match(href) or href.startswith("//"):
            return None
        path = url_unquote(re.split(r"[?#]", href, maxsplit=1)[0]).strip()
        if not path:
            return page if href.startswith("#") else None
        joined = path.lstrip("/") if path.startswith("/") else posixpath.join(posixpath.dirname(page), path)
        joined = posixpath.normpath(joined)
        return None if joined == ".." or joined.startswith("../") else joined

    def absolute(self, href: str, page: str) -> str | None:
        """Full address of a link, or ``None`` when it must not become one."""
        href = href.strip()
        if not href or re.sub(r"[\x00-\x20]", "", href).lower().startswith(_UNSAFE_SCHEMES):
            return None
        if self.mode == "raw" or _SCHEME_RE.match(href):
            return href
        if href.startswith("//"):
            return f"https:{href}"
        path, _, anchor = href.partition("#")
        target = self.target(href, page)
        if target is not None and (not href.startswith("/") or (self.root / target).exists()):
            return self.page(target, anchor)
        # Outside the wiki: a full path of this machine, or one above the root.
        return os.path.normpath(os.path.join(self.local_root, posixpath.dirname(page), url_unquote(path)))


def page_addresses(root: Path, config: WikiConfig) -> _Addresses:
    """The addresses of the pages of a wiki, for whoever reads the links of a page outside the list."""
    facts = repository_facts(root)
    return _Addresses(root, config.today["link_base"] or facts.page_base, facts.local_root, "web", facts.page_base)


class _Pages:
    """The Markdown pages of the memory root: listed once, and read only when needed."""

    def __init__(self, root: Path, paths: WikiPaths, texts: Mapping[str, str]) -> None:
        self.root = root
        self.paths = paths
        self.texts = texts
        start = len(str(root)) + 1
        self.known = {
            str(path)[start:].replace(os.sep, "/"): path
            for path in wiki_markdown_files(paths.memory_root, wiki_root=root)
        }
        self._read: dict[str, tuple[str, int, str]] = {}
        self.broken: set[str] = set()  # pages whose header is there and cannot be read as it is

    def of_type(self, dirname_key: str, page_type: str) -> list[str]:
        """Pages of one type in the actions or sources folders of any context."""
        folder = f"/{self.paths.config.paths[dirname_key]}/"
        # Membership is decided by WikiPaths, page by page. It is slow, so only
        # the paths that have the folder in them get there.
        candidates = [path for rel, path in self.known.items() if folder in rel]
        reads = SimpleNamespace(markdown=lambda _memory, _root: candidates)
        pages = (self.paths.rel(path) for path in self.paths.collection_files(dirname_key, reads=reads))
        return [rel for rel in pages if self.value(rel, "page_type") == page_type
                or (page_type == "action" and self._is_untyped_action(rel))]

    def _is_untyped_action(self, rel: str) -> bool:
        """Whether a page of the folder has the state of an action, or a header that does not say what it is."""
        if self.value(rel, "action_state"):
            return True
        if self.value(rel, "page_type") or posixpath.basename(rel) in _FOLDER_PAGES:
            return False
        return rel in self.broken or not self.header(rel)

    def _parts(self, rel: str) -> tuple[str, int, str]:
        """Frontmatter as text, line where the body starts, and body."""
        if rel not in self._read:
            text = self.texts.get(rel) or (self.root / rel).read_text(encoding="utf-8", errors="replace")
            text = text.removeprefix("\ufeff")
            match = FRONTMATTER_RE.match(text)
            if match is None and (loose := _LOOSE_HEADER_RE.match(text)) and loose.group(1).strip():
                match = loose
                self.broken.add(rel)
            end = match.end() if match else 0
            self._read[rel] = (match.group(1) if match else "", text.count("\n", 0, end) + 1, text[end:])
        return self._read[rel]

    def header(self, rel: str) -> str:
        return self._parts(rel)[0]

    def first_line(self, rel: str) -> int:
        return self._parts(rel)[1]

    def parsed(self, rel: str) -> tuple[dict[str, Any], str]:
        header, _first, body = self._parts(rel)
        for block in (_HISTORY_RE.sub("", header), header) if rel not in self.broken else ():
            try:
                values, _rest = parse_frontmatter(f"---\n{block}\n---\n")
            except (ValueError, RecursionError):  # such as November 31
                break
            if any(" " in str(name) for name in values):
                break  # nobody closed the header, and "1. **Lease: sign it.**" of the page was read as a field
            if values:
                return values, body
        if header.strip():
            self.broken.add(rel)
        # One bad field must not hide the others, so they are read line by line.
        return parse_frontmatter_flat(f"---\n{header}\n---\n"), body

    def text_below(self, rel: str) -> tuple[str, int]:
        """Everything after the fields, and its first line.

        A header that nobody closed ends at the next rule of the page, wherever it is.
        """
        header, first, body = self._parts(rel)
        rest = _FIELDS_RE.sub("", header, count=1)
        if not rest.strip():
            return body, first
        return f"{rest}\n---\n{body}", header.count("\n", 0, len(header) - len(rest)) + 2

    def value(self, rel: str, name: str) -> str:
        """One plain field without parsing the page, for selection and labels."""
        if rel not in self.known:
            return ""
        match = re.search(rf"^{name}:[ \t]*(\S.*?)[ \t]*$", self.header(rel), re.MULTILINE)
        if match is None or match.group(1)[0] in "|>#":
            return ""
        quoted = re.match(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'", match.group(1))
        return unquote(quoted.group()) if quoted else re.sub(r"\s+#.*$", "", match.group(1))

    def title(self, rel: str) -> str:
        found = self.value(rel, "title")
        if not found and rel in self.known:
            heading = re.search(r"^#[ \t]+(.+?)[ \t]*#*$", self._parts(rel)[2], re.MULTILINE)
            found = heading.group(1) if heading else ""
        return plain_text(found)

    def updated_at(self, rel: str) -> str | None:
        updated = parse_updated_date(self.value(rel, "updated_at"))
        return updated.isoformat() if updated else None

    def line_of(self, rel: str, name: str) -> int:
        lines = self.header(rel).splitlines()
        return next((number for number, line in enumerate(lines, 2) if line.startswith(f"{name}:")), 1)


# --- the entries --------------------------------------------------------------


@dataclass(eq=False)
class _Action:
    path: str
    page_id: str
    title: str
    state: str
    values: dict[str, Any]
    body: str
    due: Moment | None = None
    snoozed_until: dt.date | None = None

    def text(self, name: str) -> str:
        return " ".join(str(self.values.get(name) or "").split())

    @property
    def priority(self) -> str:
        return self.text("priority").lower() or "normal"

    @property
    def blocked_by(self) -> list[str]:
        """The id or the path of each action that has to end first."""
        named = self.values.get("blocked_by")
        return [str(name) for name in (named if isinstance(named, list) else [named] if named else [])]


@dataclass(eq=False)
class _Entry:
    """One request: a list line, an action, or both when they are the same thing."""

    code: str
    path: str
    line: int
    title: str
    item: ListItem | None = None
    action: _Action | None = None
    due: dict[str, Any] = field(default_factory=dict)
    # The moment that orders the entry: its date, or the day a range opens.
    when: Moment | None = None
    opening: bool = False
    # After an answer, the day the item is in front again. Without one, an agent brings it back.
    back: dt.date | None = None

    @property
    def is_due(self) -> bool:
        return self.due["bucket"] in ("overdue", "today") and not self.opening

    @property
    def since(self) -> dt.date | None:
        if self.item and self.item.since:
            return self.item.since
        return parse_updated_date(self.action.values.get("created_at")) if self.action else None

    @property
    def history(self) -> list[Record]:
        return self.item.history if self.item else []

    @property
    def answer(self) -> Answered | None:
        """The last thing the owner said about it."""
        return next((record.answered for record in reversed(self.history) if record.answered), None)

    @property
    def pending(self) -> list[Record]:
        """The answers that wait for an agent. To leave the item until a day asks nothing of anyone."""
        if self.answer is None or self.answer.leaves_until:
            return []
        since = max((index for index, record in enumerate(self.history, 1) if record.handled), default=0)
        return [record for record in self.history[since:] if record.answered and not record.answered.leaves_until]


class TodayPayload(dict):
    """Keep the configuration with its pages in memory, outside the JSON fields."""

    def __init__(self, payload, config: WikiConfig):
        super().__init__(payload)
        self.config = config


class _Today:
    def __init__(self, root: Path, config: WikiConfig, *, now: dt.datetime | None, max_items: int | None,
                 links: str, facts: Future[RepositoryFacts], texts: Mapping[str, str], own_answers: Collection[str]) -> None:
        if links not in ("web", "local", "raw"):
            raise ValueError("links must be web, local or raw")
        self.root = root
        self.config = config
        self.settings = config.today
        self.language = config.language
        self.strings = today_strings(config.language)
        self.zone = owner_zone(self.settings["timezone"])
        now = now or dt.datetime.now(dt.timezone.utc)
        self.now = in_zone(now.replace(tzinfo=self.zone) if now.tzinfo is None else now, self.zone)
        self.today = self.now.date()
        self.max_items = self.settings["max_items"] if max_items is None else max_items
        paths = WikiPaths(root, config)
        if not paths.memory_root.is_dir():
            # To answer a mistyped folder with an empty day would hide every request.
            raise ValueError(f"there is no wiki in {root}: {paths.rel(paths.memory_root)} is not a folder")
        self.pages = _Pages(root, paths, texts)
        self.own_answers = own_answers
        self.link_mode = links
        self._facts = facts
        self.warnings: list[dict[str, Any]] = []
        self.actions: list[_Action] = []
        self.closed_actions: set[str] = set()
        self.updated: list[dt.date] = []
        self.list_dates: list[dt.date] = []
        self.owners: set[str] = set()
        self.source_headers: dict[str, dict[str, Any]] = {}
        self._labels: dict[str, str] = {}

    @cached_property
    def repository(self) -> RepositoryFacts:
        return self._facts.result()

    @cached_property
    def addresses(self) -> _Addresses:
        base = self.settings["link_base"] or self.repository.page_base
        return _Addresses(self.root, base, self.repository.local_root, self.link_mode, self.repository.page_base)

    def warn(self, code: str, path: str, line: int = 1, *, text: str = "", **values: str) -> None:
        if scan_secrets(text):  # before the cut, which could leave most of a secret and no sign of it
            text = self.strings["hidden"]
        elif len(text) > 80:
            text = text[:77].rstrip() + "..."
        warning = {
            "code": code, "path": path, "line": line,
            "message": self.strings["messages"][code].format(text=text, **values).rstrip(": "),
            "severity": "error" if code in ERROR_CODES else "warning",
        }
        if warning not in self.warnings:
            self.warnings.append(warning)

    # -- actions ---------------------------------------------------------------

    def read_actions(self) -> None:
        for rel in self.pages.of_type("actions_dirname", "action"):
            if _TERMINAL_RE.search(self.pages.header(rel)):
                self.closed_actions.add(rel)
                continue
            values, body = self.pages.parsed(rel)
            resolution = resolve_action_state(values, legacy_state=legacy_action_state_from_body(body))
            state = resolution.state
            unread = not values or not resolution.valid or rel in self.pages.broken
            if unread or values.get("page_type") != "action":
                self.warn("unreadable_action", rel)
            if unread:
                state = "waiting_human"  # better one request too many than one that nobody sees
            if state in TERMINAL_ACTION_STATES:
                self.closed_actions.add(rel)
                continue
            title = plain_text(str(values.get("title") or "")) or self.pages.title(rel)
            action = _Action(
                rel, str(values.get("page_id") or Path(rel).stem), title or Path(rel).stem, state, values, body
            )
            action.due = self._field(action, "due_at")
            snoozed = self._field(action, "snoozed_until")
            action.snoozed_until = snoozed.date if snoozed else None
            if action.due and action.due.passed(self.now):
                self.warn("past_due_action", rel, self.pages.line_of(rel, "due_at"), text=action.title)
            updated = parse_updated_date(values.get("updated_at"))
            if updated:
                self.updated.append(updated)
            self.actions.append(action)
        owners = self.settings["owner_refs"] or [
            action.text("owner_ref") for action in self.actions if action.text("owner_kind") == "human"
        ]
        self.owners = {normalized(name) for name in (*owners, self.config.owner_label) if name}

    def _field(self, action: _Action, name: str) -> Moment | None:
        try:
            return read_field(action.values.get(name), self.zone)
        except UnreadableDate:
            self.warn("unparsed_date", action.path, self.pages.line_of(action.path, name), text=action.text(name))
            return None

    def is_owner(self, reference: str, page: str) -> bool:
        """Whether a page id, a page or a name means the owner."""
        targets = [reference, *(self.addresses.target(link.href, page) or "" for link in _links_in(reference))]
        names = [reference, plain_text(reference), *(self.pages.value(rel, "page_id") for rel in targets)]
        return any(normalized(name) in self.owners for name in names if name)

    def waits_on_other(self, action: _Action | None) -> bool:
        return bool(action and action.text("waiting_on") and not self.is_owner(action.text("waiting_on"), action.path))

    def snoozed(self, action: _Action | None) -> bool:
        return bool(action and action.snoozed_until and action.snoozed_until > self.today)

    def needs_owner(self, action: _Action) -> bool:
        """Whether an action is a request, and not only work in progress."""
        if action.state == "waiting_human" or action.text("waiting_on") or self.snoozed(action):
            return True
        if self.settings["owner_refs"] and action.text("owner_ref"):
            return bool(action.due) and self.is_owner(action.text("owner_ref"), action.path)
        # A person without a name is the owner, or nobody would see the date.
        return bool(action.due) and action.text("owner_kind") == "human"

    # -- lists -----------------------------------------------------------------

    def read_lists(self) -> tuple[list[_Entry], list[dict[str, Any]]]:
        entries: list[_Entry] = []
        resolved: list[dict[str, Any]] = []
        for rel in self.settings["lists"]:
            page = self.root / rel
            if not page.is_file() or not page.resolve().is_relative_to(self.root):
                self.warn("missing_list", rel)
                continue
            self.pages.known[rel] = page  # a list may live outside the memory root
            values, body = self.pages.parsed(rel)
            first_line = self.pages.first_line(rel)
            if rel in self.pages.broken:
                self.warn("unreadable_list", rel)
                body, first_line = self.pages.text_below(rel)
            updated = parse_updated_date(values.get("updated_at"))
            if updated is None:
                self.warn("missing_updated_at", rel)
            else:
                self.updated.append(updated)
                self.list_dates.append(updated)
            found = read_request_list(
                body, language=self.language, page_date=updated or self.today, zone=self.zone, first_line=first_line,
            )
            for problem in found.problems:
                self.warn(problem.code, rel, problem.line, text=problem.excerpt)
            self.warnings.extend(table_warnings(self.language, rel, found.unread_tables))
            entries.extend(_Entry(item.code, rel, item.line, item.title, item) for item in found.items)
            resolved.extend(
                {
                    "code": row.code, "title": row.title, "closed_at": row.closed_at.isoformat(),
                    "evidence": self._markdown(row.evidence, rel),
                    **self.assignment((row.code,), rel, _links_in(row.evidence)),
                }
                for row in found.closed if 0 <= (self.today - row.closed_at).days <= RESOLVED_DAYS
            )
        return entries, sorted(resolved, key=lambda row: row["closed_at"], reverse=True)

    def join(self, entries: list[_Entry]) -> list[_Entry]:
        """A list item that points to an action page is that action."""
        by_path = {action.path: action for action in self.actions}
        by_id = {action.page_id: action for action in self.actions}
        for entry in entries:
            assert entry.item is not None
            for link in (entry.item.verify, entry.item.resolve):
                target = self.addresses.target(link.href, entry.path) if link else None
                if target in self.closed_actions:
                    self.warn("closed_action", entry.path, entry.line, text=entry.title)
                entry.action = entry.action or by_path.get(target or "")
            entry.action = entry.action or by_id.get(entry.code)
        joined = {entry.action.path for entry in entries if entry.action}
        entries = entries + [
            _Entry(action.page_id, action.path, 1, action.title, action=action)
            for action in self.actions if action.path not in joined and self.needs_owner(action)
        ]
        taken: set[str] = set()
        for entry in entries:
            code, count = entry.code, 1
            while entry.code in taken:
                count += 1
                entry.code = f"{code}-{count}"
            if count > 1:
                self.warn("duplicate_code", entry.path, entry.line, text=code)
            taken.add(entry.code)
        return entries

    # -- time ------------------------------------------------------------------

    def place(self, entry: _Entry) -> None:
        """Choose the date an entry answers to, with its bucket and its label."""
        deadline = entry.item.deadline if entry.item else None
        moment = deadline.current(self.now) if deadline else None
        opens = deadline.opens if deadline else None
        approximate = bool(deadline and moment and deadline.approximate)
        dates = deadline.moments if deadline and len(deadline.moments) > 1 else ()
        raw, note = (deadline.raw, deadline.note) if deadline else ("", "")
        due = entry.action.due if entry.action else None
        if due and entry.action:
            if deadline and moment and (due.date == opens or any(map(due.agrees, deadline.moments))):
                if moment.date == due.date and moment.time is None:
                    moment = due
            else:
                if moment:
                    self.warn("date_mismatch", entry.path, entry.line, text=entry.title,
                              list=moment.iso().replace("T", " "), action=due.iso().replace("T", " "))
                if moment is None or due.order < moment.order:
                    moment, opens, approximate, dates = due, None, False, ()
                    raw, note = entry.action.text("due_at"), ""

        entry.opening = bool(moment and opens and opens >= self.today and moment.date > self.today)
        entry.when = Moment(opens) if entry.opening and opens else moment
        unreadable = moment is None and bool(deadline and deadline.unreadable)
        entry.due = {
            "date": moment.date.isoformat() if moment else None,
            "time": f"{moment.time:%H:%M}" if moment and moment.time else None,
            "opens": opens.isoformat() if opens else None,
            "dates": [item.iso() for item in dates],
            "approximate": approximate,
            "raw": raw or None,
            "label": self._due_label(entry, moment, opens, raw, unreadable) + (f" ({note})" if note else ""),
            "bucket": self._bucket(entry.when),
            "unreadable": unreadable,
        }
        if entry.answer:
            days = [item.date for item in dates or (moment,) if item]
            entry.back = back_on(entry.answer, bool(entry.history[-1].handled), days)

    def _bucket(self, moment: Moment | None) -> str:
        if moment is None:
            return "undated"
        if moment.passed(self.now):
            return "overdue"
        days = (moment.date - self.today).days
        return "today" if days == 0 else "tomorrow" if days == 1 else "week" if days <= 7 else "later"

    def _due_label(self, entry: _Entry, moment: Moment | None, opens: dt.date | None, raw: str, unreadable: bool) -> str:
        words = self.strings["due"]
        if moment is None:
            if unreadable:
                return words["unreadable"].format(raw=raw)
            return raw[:1].lower() + raw[1:] if raw else words["none"]

        def written(value: Moment, form: str = "plain") -> str:
            return moment_label(value, self.today, self.language, form=form)

        if moment.passed(self.now):
            return words["overdue"].format(day=written(moment, "on"))
        if entry.opening and opens:
            return words["opens"].format(opens=written(Moment(opens), "on"), day=written(moment, "until"))
        return words["until"].format(day=written(moment, "until")) if opens else written(moment)

    def away(self, entry: _Entry) -> bool:
        """Whether an answer keeps the item out of the way today."""
        return entry.answer is not None and (entry.back is None or entry.back > self.today)

    def order(self, entry: _Entry) -> tuple:
        return (
            _BAND[entry.due["bucket"]],
            entry.when.order if entry.when else (dt.date.max, dt.time.max),
            _PRIORITY.get(entry.action.priority if entry.action else "normal", _PRIORITY["normal"]),
            entry.since or dt.date.max,
            entry.title.casefold(),
            entry.code,
        )

    # -- one item --------------------------------------------------------------

    def _markdown(self, text: str, page: str) -> str:
        return rewrite_links(text, lambda href: self.addresses.absolute(href, page))

    def _links(self, links, page: str, skip: tuple[str | None, ...] = ()) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for link in links:
            url = self.addresses.absolute(link.href, page)
            if url and url not in skip and all(row["url"] != url for row in rows):
                rows.append({"label": link.label or url, "url": url})
        return rows

    def _role(self, link: Link | None, page: str, default: str) -> dict[str, Any] | None:
        """``Resolve`` in the owner's language; ``Resolve: chat with the shop`` as it was written."""
        if link is None:
            return None
        return {"label": link.label if own_label(link) else default, "url": self.addresses.absolute(link.href, page)}

    def _resolve_ref(self, action: _Action) -> dict[str, Any] | None:
        """``resolve_ref`` is a link, a phone number, a page or a short text."""
        text, label = action.text("resolve_ref"), self.strings["resolve"]
        if isinstance(action.values.get("resolve_ref"), (int, float)):
            text = self.pages.value(action.path, "resolve_ref")  # YAML reads a phone number as a number
        if not text:
            return None
        links = _links_in(text)
        if links and len(Masked(text).text) == 1:
            url = self.addresses.absolute(links[0].href, action.path)
            return {"label": links[0].label or label, "url": url, "text": None}
        if re.fullmatch(r"\+?[\d\s().-]{7,24}", text) and len(re.sub(r"\D", "", text)) >= 7:
            return {"label": label, "url": f"tel:{re.sub(r'[^+0-9]', '', text)}", "text": text}
        for page in (self.addresses.target(text, action.path), text):
            if page in self.pages.known:
                return {"label": label, "url": self.addresses.page(page), "text": None}
        if _SCHEME_RE.match(text) and " " not in text:
            return {"label": label, "url": self.addresses.absolute(text, action.path), "text": None}
        return {"label": label, "url": None, "text": plain_text(text)}

    def person(self, reference: str) -> str:
        """The title of a page named by its id or path; a name stays as it was written."""
        if reference not in self._labels:
            label = plain_text(reference)
            if re.fullmatch(r"[\w./-]+", reference):
                stem = Path(reference).stem
                for rel in sorted(self.pages.known):
                    name = Path(rel).stem
                    if rel == reference or ((stem == name or stem.endswith(f"-{name}"))
                                            and self.pages.value(rel, "page_id") == reference):
                        label = self.pages.title(rel) or label
                        break
            self._labels[reference] = label
        return self._labels[reference]

    def context(self, page: str, links: tuple[Link | None, ...] = ()) -> dict[str, str]:
        """Context of the first linked page that declares one, else of the page itself."""
        targets = [self.addresses.target(link.href, page) for link in links if link]
        origin = next((rel for rel in targets if rel and self.pages.value(rel, "context")), page)
        slug = self.pages.value(origin, "context") or self.config.default_context
        key = f"context:{slug}"
        if key not in self._labels:
            memory = self.pages.paths.rel(self.pages.paths.memory_root)
            hubs, folder = [f"{memory}/{slug}/index.md"], posixpath.dirname(origin)
            while folder.startswith(memory):
                hubs.append(f"{folder}/index.md")
                folder = posixpath.dirname(folder)
            hub = next((rel for rel in hubs if self.pages.value(rel, "context") == slug
                        and self.pages.value(rel, "page_type") == "context_hub"), "")
            self._labels[key] = _short_name(self.pages.title(hub), slug)
        return {"context": slug, "context_label": self._labels[key]}

    def assignment(self, items=(), page="", links=(), *, path="", source="") -> dict[str, Any]:
        # The folder of the daily list says where it is kept, not what its questions are about.
        paths = [path] if path else [target for link in links if link and
                                     (target := self.addresses.target(link.href, page)) and target != page]
        contexts = {value for target in paths if (value := self.pages.value(target, "context"))}
        key = project_for(self.config.work["projects"], items=items, source=source, paths=paths, contexts=contexts)
        return {"project": key, "project_id": key}

    def _card(self, entry: _Entry) -> Card:
        card = entry.item.card if entry.item else Card()
        action = entry.action
        if action is None:
            return card
        found, problems = read_card_section(
            action.body, language=self.language,
            page_date=parse_updated_date(action.values.get("updated_at")) or self.today, zone=self.zone,
            first_line=self.pages.first_line(action.path),
        )
        for problem in problems:
            self.warn(problem.code, action.path, problem.line, text=problem.excerpt)
        if found is None:
            return card

        def located(links) -> tuple[Link, ...]:
            # The list page is in another folder, so these links are settled here.
            return tuple(Link(row["label"], row["url"]) for row in self._links(links, action.path))

        found.links = list(located(found.links))
        found.checked = [replace(row, links=located(row.links)) for row in found.checked]
        return card.merged(found)

    def _history(self, entry: _Entry) -> list[dict[str, Any]]:
        rows = []
        for record in entry.history:
            said, done = record.answered, record.handled
            moment = Moment(said.at.date(), said.at.time()) if said else done.at if done else None
            rows.append({
                "kind": "answered" if said else "handled",
                "label": said.label if said else "",
                "day": said.day.isoformat() if said and said.day else None,
                "time": f"{said.time:%H:%M}" if said and said.time else None,
                "text": said.text if said else done.text if done else "",
                "at": moment.iso() if moment else None,
                "links": self._links(done.links, entry.path) if done else [],
                "pending": record in entry.pending,
            })
        return rows

    def item(self, entry: _Entry) -> dict[str, Any]:
        item, action, page = entry.item, entry.action, entry.path
        source = item.text if item else _opening(action) if action else ""
        card = self._card(entry)
        missing = [
            part for part in CARD_PARTS
            if (len(card.answers) < 2 if part == "answers" else not getattr(card, part))
        ]
        resolve = verify = None
        if item:
            resolve = self._role(item.resolve, page, self.strings["resolve"])
            if resolve:
                resolve["text"] = item.resolve_text
            verify = self._role(item.verify, page, self.strings["verify"])
        if action:
            resolve = resolve or self._resolve_ref(action)
            verify = verify or {"label": self.strings["verify"], "url": self.addresses.page(action.path)}
            context = self.context(action.path)
        else:
            context = self.context(page, (item.verify, item.resolve, *item.links) if item else ())
        used = tuple(row["url"] for row in (resolve, verify) if row)
        links = [*(item.links if item else _links_in(source)), *card.links]
        section, group = (item.section, item.group) if item else (None, None)
        # Bullets become sentences, so the first ones can be taken from any text.
        plain = plain_text(re.sub(r"(?:\A|\n)\s*(?:[-*+]|\d+[.)])\s+", " ", source))
        back = entry.back.isoformat() if entry.back and self.away(entry) else None
        chosen = entry.answer.day if entry.answer else None
        return {
            "code": entry.code,
            **self.assignment((entry.code, action.page_id) if action else (entry.code,), page,
                              (item.verify, item.resolve, *links) if item else (), path=action.path if action else ""),
            "title": entry.title,
            "question": card.question or entry.title,
            "why": card.why or first_sentences(plain),
            "text": self._markdown(source, page),
            "checked": [
                {"text": row.text, "at": row.at.iso() if row.at else None, "links": self._links(row.links, page)}
                for row in card.checked
            ],
            "recommendation": card.recommendation,
            "answers": [{"label": row.label, "effect": row.effect, "asks": row.asks} for row in card.answers],
            "complete": not missing,
            "missing": missing,
            "history": self._history(entry),
            "comes_back": back,
            "after_due": bool(back and chosen and entry.due["date"] and entry.due["date"] < back),
            "mark": self._mark(entry, card, plain),
            "due": entry.due,
            "written_at": self.pages.updated_at(page),
            "since": entry.since.isoformat() if entry.since else None,
            "days_open": max(0, (self.today - entry.since).days) if entry.since else None,
            "state": action.state if action else "waiting_human",
            "priority": action.priority if action else "normal",
            "kind": "both" if item and action else "list" if item else "action",
            "waiting_on": self.person(action.text("waiting_on")) or None if action else None,
            "blocks": self._blocks(action) if action else [],
            "snoozed_until": action.snoozed_until.isoformat() if action and action.snoozed_until else None,
            **context,
            "section": section,
            "group": group,
            "resolve": resolve,
            "verify": verify,
            "links": self._links(links, page, used),
            "page": {
                "path": page, "line": entry.line, "url": self.addresses.page(page, _anchor(group or section or "")),
            },
            "action": {
                "page_id": action.page_id, "path": action.path, "state": action.state,
                "next_action": self._markdown(action.text("next_action"), action.path),
            } if action else None,
        }

    def _mark(self, entry: _Entry, card: Card, text: str) -> str:
        """The mark of what the owner is asked. Where to resolve it and what was checked may change meanwhile."""
        dates: list[Any] = [entry.action.due.iso() if entry.action and entry.action.due else None]
        if entry.item:
            deadline = entry.item.deadline
            dates += [entry.item.resolve_text, str(deadline.opens), *(moment.iso() for moment in deadline.moments)]
            dates += [deadline.note, deadline.approximate] if deadline.moments else [deadline.raw]
        asked = [entry.title, text, card.question, card.why, card.recommendation, *map(astuple, card.answers), *dates]
        return item_mark(asked, [record.raw for record in entry.history if record.raw not in self.own_answers])

    def work(self, shown: set[str]) -> list[dict[str, Any]]:
        rows = [action for action in self.actions if action.path not in shown]
        rows.sort(key=lambda action: (
            _WORK_STATE.get(action.state, 9), action.due.date if action.due else dt.date.max,
            _PRIORITY.get(action.priority, _PRIORITY["normal"]), action.title.casefold(),
        ))
        return [{
            **({"path": action.path} if self.config.work["executors"] else {}),
            "page_id": action.page_id,
            "title": action.title,
            "state": action.state,
            "next_action": self._markdown(action.text("next_action"), action.path),
            "owner": self.person(action.text("owner_ref")),
            "updated_at": str(parse_updated_date(action.values.get("updated_at")) or "") or None,
            "due": action.due.iso() if action.due else None,
            "depends_on": self._depends_on(action),
            "url": self.addresses.page(action.path),
            **self.context(action.path),
            **self.assignment((action.page_id,), path=action.path),
        } for action in rows]

    def _depends_on(self, action: _Action) -> str | None:
        """What a blocked action waits for: its reason, or the titles of what blocks it."""
        if action.state != "blocked":
            return None
        return plain_text(action.text("blocker_reason")) or ", ".join(map(self.person, action.blocked_by)) or None

    def _blocks(self, action: _Action) -> list[str]:
        """The titles of the actions that are blocked until this one ends."""
        return [other.title for other in self.actions if other.state == "blocked" and {action.page_id, action.path} & set(other.blocked_by)]

    # -- sources ---------------------------------------------------------------

    def sources(self) -> list[dict[str, Any]]:
        from wiki_core.source_lifecycle import valid_source_id
        from wiki_core.source_schedule import infer_source_kind
        from wiki_core.web.source_groups import build_source_groups_payload

        rows: dict[str, dict[str, Any]] = {}
        known: list[dict[str, Any]] = []
        for rel in self.pages.of_type("sources_dirname", "source"):
            values, _body = self.pages.parsed(rel)
            if rel in self.pages.broken or not values:
                self.warn("unreadable_page", rel)
            page_id = values.get("page_id")
            if not valid_source_id(page_id):
                self.warn("invalid_source_id", rel, self.pages.line_of(rel, "page_id"))
                continue
            platform = str(values.get("platform") or "")
            known.append({
                "source_id": page_id, "platform": platform,
                "source_kind": values.get("source_kind") or infer_source_kind(platform),
            })
            last_read, state, needs = self._reading(values)
            self.source_headers[page_id] = {**values, "path": rel}
            rows[page_id] = {
                "page_id": page_id,
                **self.assignment(path=rel, source=page_id),
                "title": self.pages.title(rel) or page_id,
                "group": "",
                "last_read": last_read.isoformat() if last_read else None,
                "days": (self.today - last_read).days if last_read else None,
                "state": state,
                "needs": needs,
                "url": self.addresses.page(rel),
            }
        ordered: list[dict[str, Any]] = []
        for group in build_source_groups_payload(self.root, self.config, known)["groups"]:
            members = [rows.pop(page_id) for page_id in group["source_ids"] if page_id in rows]
            members.sort(key=lambda row: (_SOURCE_STATE[row["state"]], row["title"].casefold()))
            ordered.extend({**row, "group": group["label"]} for row in members)
        return ordered + list(rows.values())

    def _day(self, value: object) -> dt.date | None:
        """The day of the owner in a field that may have an instant, which is another one in UTC in part of the day."""
        try:
            moment = read_field(value, self.zone)
        except UnreadableDate:
            return parse_updated_date(value)
        return moment.date if moment else None

    def _reading(self, values: dict[str, Any]) -> tuple[dt.date | None, str, str | None]:
        """Last recorded reading of a source, its situation and what it needs.

        Only the reading fields count. ``updated_at`` says that the page was
        edited or generated, which is not a reading, and neither is a failed
        attempt, even when its date was copied to the last ingestion.
        """
        from wiki_core.source_lifecycle import SOURCE_FAILURE_ATTEMPT_STATES, resolve_source_lifecycle

        lifecycle = resolve_source_lifecycle(values).values
        attempt = str(lifecycle.get("last_attempt_state") or "")
        failed = attempt in SOURCE_FAILURE_ATTEMPT_STATES
        success = self._day(lifecycle.get("last_sync_success_at"))
        attempted = self._day(lifecycle.get("last_attempt_at"))
        ingested = {self._day(fields.get("last_ingested_at")) for fields in (values, lifecycle)}
        if failed:
            ingested = {day for day in ingested if day and attempted and day < attempted}
        last_read = max((day for day in (*ingested, success) if day and day <= self.today), default=None)

        needs = self.strings["needs"]
        if failed or lifecycle.get("lifecycle_state") == "blocked":
            reason = plain_text(str(lifecycle.get("blocked_reason") or ""))
            return last_read, "blocked", reason or needs.get(attempt, needs["failed" if failed else "blocked"])
        if last_read is None:
            return None, "never", needs["never"]
        due = self._day(values.get("next_refresh_at"))
        cadence = str(values.get("refresh_cadence_days") or "")
        if due is None and values.get("refresh_policy") == "recurring" and cadence.isdigit() and int(cadence):
            due = last_read + dt.timedelta(days=int(cadence))
        if due and last_read < due <= self.today:
            return last_read, "due", needs["due"]
        return last_read, "read", None

    # -- all together ----------------------------------------------------------

    def build(self, *, with_sources: bool) -> dict[str, Any]:
        self.read_actions()
        entries, resolved = self.read_lists()
        entries = self.join(entries)
        for entry in entries:
            self.place(entry)
        entries.sort(key=self.order)

        answered = [entry for entry in entries if self.away(entry)]
        snoozed = [entry for entry in entries if self.snoozed(entry.action) and entry not in answered]
        others = [entry for entry in entries if self.waits_on_other(entry.action) and entry not in (*answered, *snoozed)]
        # Once the day to chase someone arrives, it is the owner's turn again.
        aside = [*(entry for entry in others if not entry.is_due), *snoozed, *answered]
        waiting = [entry for entry in entries if entry not in aside]
        front, left_out = waiting[: self.max_items], waiting[self.max_items:]
        for entry in (*snoozed, *(entry for entry in answered if entry.answer and entry.answer.day)):
            if entry.is_due:
                self.warn("snoozed_due", entry.path, entry.line, text=entry.title)
        for entry in entries:
            if entry.pending and (self.today - entry.pending[0].answered.at.date()).days > HANDLE_WITHIN_DAYS:
                self.warn("unhandled_answer", entry.path, entry.pending[0].line, text=entry.title)

        items = [self.item(entry) for entry in (*waiting, *aside)]
        shown = {entry.action.path for entry in entries if entry.action}
        work = self.work(shown)
        buckets = [entry.due["bucket"] for entry in waiting if not entry.opening]
        payload: dict[str, Any] = {
            "schema_version": TODAY_SCHEMA_VERSION,
            "repo_id": self.config.repo_id,
            "owner_label": self.config.owner_label,
            "language": self.language,
            "now": self.now.replace(microsecond=0).isoformat(),
            "today": self.today.isoformat(),
            "today_label": long_day_label(self.today, self.language),
            "content": {
                "newest": max(self.updated).isoformat() if self.updated else None,
                "oldest_list": min(self.list_dates).isoformat() if self.list_dates else None,
                "commit": self.repository.commit or None,
                "commit_at": self.repository.commit_at or None,
                "behind": self.repository.behind,
            },
            "counts": {
                "open": len(waiting),
                "front": len(front),
                "overdue": buckets.count("overdue"),
                "due_today": buckets.count("today"),
                "opens_today": sum(entry.opening and entry.due["bucket"] == "today" for entry in waiting),
                "due_tomorrow": sum(entry.due["bucket"] == "tomorrow" for entry in waiting),
                "undated": buckets.count("undated"),
                "incomplete": sum(not item["complete"] for item in items[: len(waiting)]),
                "snoozed": len(snoozed),
                "waiting_on_others": len(others),
                "answered": len(answered),
                "to_handle": sum(bool(entry.pending) for entry in entries),
                "work": len(work),
            },
            "front": [entry.code for entry in front],
            "left_out_due": [entry.code for entry in left_out if entry.is_due],
            "items": items,
            "with_others": [entry.code for entry in others],
            "snoozed": [entry.code for entry in snoozed],
            "answered": [entry.code for entry in answered],
            "to_handle": [entry.code for entry in entries if entry.pending],
            "undated": [entry.code for entry in waiting if entry.due["bucket"] == "undated"],
            "work": work,
            "sources": self.sources() if with_sources else [],
            "resolved": resolved,
        }
        labels = {slug: self._labels.get(f"context:{slug}", _short_name("", slug)) for slug in self.config.contexts}
        for group in ("items", "work", "sources", "resolved"):
            for row in payload[group]:
                if row["project"] and not self.config.work["projects"]:
                    key = row["project"]
                    labels.setdefault(key, self._labels.get(f"context:{key}", _short_name("", key)))
        payload.update(project_fields(self.config, labels))
        payload["counts"] = request_counts(payload, 0)
        self._hide_secrets(payload)
        payload["warnings"] = sorted(self.warnings, key=lambda row: (row["severity"], row["path"], row["line"], row["code"]))
        return TodayPayload(payload, self.config)

    def _hide_secrets(self, payload: dict[str, Any]) -> None:
        """The list is pasted into conversations, so an access secret stays in its page."""

        for name in ("items", "work", "sources", "resolved"):
            for index, row in enumerate(payload[name]):
                if (hidden := without_secrets(row, self.language)) != row:
                    page = row.get("page") or {"path": self.pages.paths.rel(self.pages.paths.memory_root), "line": 1}
                    self.warn("secret_hidden", page["path"], page["line"], text=str(row.get("code") or row.get("page_id")))
                    payload[name][index] = hidden


# --- small helpers ------------------------------------------------------------


def project_fields(config: WikiConfig, labels: Mapping[str, str]) -> dict[str, Any]:
    return without_secrets({"project_catalog": catalog(config.work["projects"], labels),
                            "areas": list(config.work["areas"])}, config.language)


def request_counts(today: dict[str, Any] | None, extra: int) -> dict[str, int]:
    """Include each open window once, and add only agent requests without a list item."""
    counts = today["counts"] if today else {}
    rows = today["items"][:counts["open"]] if today else ()
    buckets = [row["due"]["bucket"] for row in rows]
    return {**counts, **{key: buckets.count(key) for key in ("overdue", "today", "tomorrow", "week", "later")},
            "no_date": buckets.count("undated") + extra, "total": len(rows) + extra}


def owner_zone(name: str) -> dt.tzinfo | None:
    if not name:
        return None
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"config: unknown today.timezone: {name!r}") from None


def _links_in(markdown: str) -> list[Link]:
    masked = Masked(markdown)
    return masked.links(masked.text)


def _texts(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for child in value.values() if isinstance(value, dict) else value:
            yield from _texts(child)


def without_secrets(row: Any, language: str) -> Any:
    """The same row, with a note in the place of each text that has an access secret, and no address that has one."""
    if not scan_secrets("\n\n".join(_texts(row))):
        return row

    def hide(value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            return {name: hide(child, name) for name, child in value.items()}
        if isinstance(value, list):
            return [hide(child, key) for child in value]
        if isinstance(value, str) and scan_secrets(value):
            return None if key == "url" else today_strings(language)["hidden"]
        return value

    return hide(row)


def _short_name(title: str, slug: str) -> str:
    """Name of a context from its hub title: ``Costs``, not ``Consolidated memory - costs``."""
    words = set(slug.split("-"))
    parts = re.split(r"\s+[-—–]\s+", title)
    named = [part for part in parts if words & set(re.findall(r"\w+", normalized(part)))]
    name = named[0] if named else re.split(r"\s+[—–]\s+", title)[0] or slug.replace("-", " ")
    return name[0].upper() + name[1:]


def _anchor(heading: str) -> str:
    """The anchor GitHub gives to a heading, in lowercase, where an access secret would not be found."""
    return "" if scan_secrets(heading) else re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")


def _opening(action: _Action) -> str:
    """What an action says for itself: the next step and the first paragraph of the page."""
    first, in_card = "", False
    for block in re.split(r"\n[ \t]*\n", action.body):
        lines = block.strip().split("\n")
        while lines and (heading := _HEADING_RE.fullmatch(lines[0])):
            in_card = normalized(plain_text(heading.group(1))).rstrip(":") in CARD_HEADINGS
            lines.pop(0)
        text = "\n".join(lines).strip()
        if text and not in_card and text[0] not in "|>`<" and not legacy_action_state_from_body(text):
            first = text
            break
    return "\n\n".join(part for part in (action.text("next_action"), first) if part)


def _read(
    do: Callable[[_Today], Any],
    root: Path,
    *,
    config: WikiConfig | None = None,
    now: dt.datetime | None = None,
    max_items: int | None = None,
    links: str = "web",
    repository: RepositoryFacts | Callable[[], RepositoryFacts] | None = None,
    texts: Mapping[str, str] | None = None,
    own_answers: Collection[str] = (),
) -> Any:
    root = Path(root).resolve()
    # Git answers while the configuration and the pages are being read.
    with ThreadPoolExecutor(max_workers=1) as pool:
        facts = pool.submit(repository if callable(repository) else lambda: repository or repository_facts(root))
        return do(_Today(root, config or load_config(root), now=now, max_items=max_items, links=links, facts=facts,
                         texts=texts or {}, own_answers=own_answers))


def build_today(root: Path, *, with_sources: bool = True, **options: Any) -> dict[str, Any]:
    """The ``wiki_today.v1`` payload of one content folder. Reads files and writes nothing.

    ``now`` without a zone is in the owner's zone. ``links`` is ``web`` (GitHub or
    ``link_base``, else the local disk), ``local`` or ``raw``. The desk passes the
    ``texts`` of the pages with answers that are not in the folder yet, and the lines
    of its ``own_answers``, which do not change the mark of an item.
    """
    return _read(lambda today: today.build(with_sources=with_sources), root, **options)


def build_sources(root: Path, *, warnings: list[dict[str, Any]] | None = None, **options: Any) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Each one of the ``sources`` of the same payload, with the header of its page, which also has its ``path``."""
    def read(today):
        sources = [(row, today.source_headers[row["page_id"]]) for row in today.sources()]
        if warnings is not None:
            warnings.extend(today.warnings)
        return sources

    return _read(read, root, **options)


def build_revision_today(revision: RevisionFolder, **options: Any) -> dict[str, Any]:
    """The same payload for a branch, a tag or a commit, whatever the files of the repository are now."""
    folder, commit = revision.refresh(), revision.commit
    return build_today(folder, repository=lambda: repository_facts(revision.root, commit), **options)
