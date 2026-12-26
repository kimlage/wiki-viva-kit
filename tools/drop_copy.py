#!/usr/bin/env python3
"""Take the copy of the kit out of a wiki, so that the wiki runs the installed one. It takes two changes:

    python3 tools/drop_copy.py --wiki ../garden --texts   # the pages say names and addresses, and wiki.lock appears
    python3 tools/drop_copy.py --wiki ../garden --remove  # the copy goes away, and nothing else changes

Each one only shows its plan until it is run with --write. It runs from a clone of the kit with the whole history,
because the history that was published is what says which files of the wiki are copies. What it finds and does not change
comes out in two lists, with the file and the line: what holds the removal, and what is only for a person to look at. The
guide, docs/references/guides/drop-the-copy.md, says what goes in each one and what it does not look for.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import posixpath
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import NamedTuple, NoReturn
from urllib.parse import quote, unquote

import yaml

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))

import wiki_launcher  # noqa: E402
from wiki_core.append_only import is_append_only  # noqa: E402
from wiki_core.config import load_config  # noqa: E402
from wiki_core.frontmatter import FRONTMATTER_RE, parse_frontmatter  # noqa: E402
from wiki_core.kit_files import CORE, may_be_its_own  # noqa: E402
from wiki_core.paths import WikiPaths  # noqa: E402

REFUSED = 2
OLD_LOCK, NEW_LOCK = "kit.lock", wiki_launcher.LOCK_FILE
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
EMPTY_FILE = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
# Every wiki has its own of these, also one that nobody changed yet. So has it the pages of its memory and its data.
OF_EVERY_WIKI = {"wiki.config.yaml", "wiki.targets.yaml", "AGENTS.md", "CLAUDE.md", "README.md", ".gitignore"}
# What an agent follows today has to name the version in use, and only a person can write that. An address with a commit
# would part from the code at the first change of version.
INSTRUCTIONS = {"AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "GEMINI.md", "SKILL.md", "rules.md", "skills.md"}
FOLDERS_OF_INSTRUCTIONS = (".skills/", ".agents/", ".claude/", ".codex/", ".github/")


def stop(problem: str, items: Iterable[str] = (), now: str = "Nothing was changed") -> NoReturn:
    print(f"drop_copy: {problem}. {now}.", *(f"  {item}" for item in items), sep="\n", file=sys.stderr)
    raise SystemExit(REFUSED)


def git(folder: Path, *args: str, data: bytes = b"", failure: str = "", now: str = "Nothing was changed") -> str:
    """What Git answers about one repository, whatever a hook or a shell says about another one."""
    environment = {name: value for name, value in os.environ.items()
                   if not name.startswith("GIT_") or name.startswith("GIT_CONFIG_")}
    literal = ["--literal-pathspecs"] if "--pathspec-from-file=-" in args else []
    done = subprocess.run(["git", *literal, "-C", str(folder), *args], input=data, capture_output=True, env=environment)
    if done.returncode:
        why = " ".join(done.stderr.decode(errors="replace").split())
        stop(failure or f"Git could not do `{' '.join(args[:2])}` in {folder}: {why}", now=now)
    return done.stdout.decode("utf-8", "surrogateescape")


# The kit ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Published:
    """What the kit published: its main branch and its versions. A clone may also have work that nobody published."""

    commits: frozenset[str]
    contents: dict[str, dict[str, str]]  # For each path, each content that it had, and a commit that has it.

    @classmethod
    def read(cls) -> Published:
        if git(KIT, "rev-parse", "--is-shallow-repository").strip() == "true":
            stop(f"the clone of the kit in {KIT} does not have the whole history. Bring it with `git fetch --unshallow`")
        said = git(KIT, "-c", "log.showRoot=true", "log", "-m", "--raw", "--no-abbrev", "--no-renames", "-z",
                   "--format=commit %H", "refs/remotes/origin/main", "--tags=v*")
        commits, contents = [], defaultdict(dict)
        words = (word.strip("\n") for word in said.split("\0"))
        for word in words:
            if word.startswith("commit "):
                commits.append(word.removeprefix("commit "))
            elif word.startswith(":"):
                contents[next(words)].setdefault(word.split()[3], commits[-1])
        return cls(frozenset(commits), dict(contents))


class Version(NamedTuple):
    """The version of the kit that the wiki will run."""

    name: str
    commit: str
    files: frozenset[str]

    @classmethod
    def read(cls, asked: str | None) -> Version:
        published = wiki_launcher.published()
        name = asked or wiki_launcher.newest(published)
        if name not in published:
            stop(f"the kit did not publish the version '{name}'")
        commit = published[name]
        listed = wiki_launcher.lines_of(git(KIT, "show", f"{commit}:{wiki_launcher.PROGRAM_FILES}", failure=(
            f"{name} is from before the command `wiki`, or the clone of the kit in {KIT} does not have it yet. "
            "Bring it with `git fetch --tags`, or name another one with --version")))
        files = git(KIT, "diff", "--name-only", "--no-renames", "-z", EMPTY_TREE, commit, "--", *listed)
        return cls(name, commit, frozenset(files.split("\0")) - {""})

    def command(self, path: str) -> str | None:
        """The name of the command that is in this file."""
        found = re.fullmatch(r"scripts/wiki_(\w+)\.py", path) if path in self.files else None
        return found and "wiki " + found[1].replace("_", "-")


# The wiki ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Wiki:
    """A wiki with a copy of the kit, and which of its files are of that copy."""

    root: Path
    files: dict[str, tuple[str, str]]  # The mode and the content of each file that Git has.
    listed: dict[str, dict[str, str]]  # The ones that `kit.lock` lists.
    source: str
    also: set[str]  # The ones that a person named, to go away too or to stay.
    keep: set[str]
    as_written: set[str]  # Pages that tell what was done on a day: the calls in them were the ones of that day.
    memory: str
    published: Published

    @classmethod
    def read(cls, root: Path, published: Published, also: set[str], keep: set[str], as_written: set[str]) -> Wiki:
        files = {}
        for entry in git(root, "ls-files", "--stage", "-z").split("\0")[:-1]:
            about, _, path = entry.partition("\t")
            files[path] = tuple(about.split()[:2])
        try:
            lock = yaml.safe_load((root / OLD_LOCK).read_text(encoding="utf-8"))
            listed, source = lock["managed_files"], str(lock["source_sha"])
            listed = {str(path): {"mode": str(row["mode"]), "sha256": str(row["sha256"])} for path, row in listed.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError):
            stop(f"{OLD_LOCK} cannot be read, and it is what lists the copy of the kit in this wiki")
        if missing := sorted((also | keep) - files.keys()):
            stop("these files are not in the wiki", missing)
        if both := sorted(also & keep):
            stop("these files are named with --also and with --keep", both)
        if needed := sorted({wiki_launcher.CONFIG_FILE, NEW_LOCK} & (also | listed.keys())):
            stop("the wiki needs these files to run the installed kit, so they cannot go away", needed)
        if held := sorted(keep & (listed.keys() | {OLD_LOCK})):
            stop(f"these files are of the copy, because {OLD_LOCK} lists them, and --keep is only for one that it does not list. "
                 "The guide says how to bring one of them back after the removal", held)
        memory = str(load_config(root).paths["memory_root"]).rstrip("/") + "/"
        wiki = cls(root, files, listed, source, also, keep, as_written, memory, published)
        if others := sorted(as_written - {path for path in wiki.left if path.endswith(".md")}):
            stop("--as-written is for pages that stay in the wiki, and these are not", others)
        return wiki

    def every_wiki_has(self, path: str) -> bool:
        """Whether this is a path where each wiki has its own file."""
        return path in OF_EVERY_WIKI or path.startswith((self.memory, "data/"))

    @cached_property
    def copies(self) -> frozenset[str]:
        """The files that `kit.lock` does not list, and that the kit published with this path and content."""
        known = self.listed.keys() | self.also | self.keep
        return frozenset(
            path for path, (_mode, content) in self.files.items() if path not in known and not self.every_wiki_has(path)
            # An empty file is the same everywhere, and says nothing about where it came from.
            and content != EMPTY_FILE and content in self.published.contents.get(path, ()))

    def stop_if_changed(self) -> None:
        """Whoever changed a file of the kit would lose that change."""
        paths = sorted(self.listed.keys() & self.files.keys())
        contents = iter(self._contents(paths))
        if changed := [path for path in paths
                       if (self.files[path][0], hashlib.sha256(next(contents)).hexdigest())
                       != (self.listed[path]["mode"], self.listed[path]["sha256"])]:
            stop(f"this wiki changed {len(changed)} file(s) of the kit, and the changes would be lost. Take each one to "
                 "the kit, or put back the file of the kit", changed)
        if unknown := [path for path in paths if self.files[path][1] not in self.published.contents.get(path, ())]:
            stop(f"the kit did not publish {len(unknown)} file(s) that {OLD_LOCK} lists, so nobody could find them again. "
                 "Bring the history with `git fetch origin main --tags` in the clone of the kit, or put a published "
                 "version in this wiki first", unknown)

    def _contents(self, paths: list[str]) -> Iterator[bytes]:
        """The files as Git has them, which the line ends of another system do not change."""
        asked = "".join(f"{self.files[path][1]}\n" for path in paths).encode()
        said = git(self.root, "cat-file", "--batch", data=asked).encode("utf-8", "surrogateescape")
        at = 0
        for _path in paths:
            start = said.index(b"\n", at) + 1
            at = start + int(said[at:start].split()[2])
            yield said[start:at]
            at += 1

    @cached_property
    def gone(self) -> frozenset[str]:
        return frozenset((self.listed.keys() | {OLD_LOCK}) & self.files.keys() | self.copies | self.also)

    @cached_property
    def left(self) -> list[str]:
        return sorted(self.files.keys() - self.gone)

    @cached_property
    def names_left(self) -> frozenset[str]:
        return frozenset(map(posixpath.basename, self.left))

    @cached_property
    def gone_folders(self) -> frozenset[str]:
        """The folders where nothing is left."""
        def folders(paths: Iterable[str]) -> set[str]:
            return {folder.as_posix() for path in paths for folder in Path(path).parents}
        return frozenset(folders(self.gone) - folders(self.left))

    @cached_property
    def lost(self) -> frozenset[str]:
        """Every path that a page may no longer point to."""
        return self.gone | self.gone_folders

    @cached_property
    def of_the_source(self) -> dict[str, str]:
        """The content of each file in the commit of the kit that the copy came from, if it was published."""
        if self.source not in self.published.commits:
            return {}
        rows = git(KIT, "ls-tree", "-r", "-z", self.source).split("\0")[:-1]
        return {path: about.split()[2] for about, _, path in (row.partition("\t") for row in rows)}

    def address(self, path: str, *, raw: bool = False) -> str | None:
        """Where the text that the page cited stays for ever. A file that is only of this wiki has none."""
        if path in self.gone_folders:
            commit = self.source if any(name.startswith(f"{path}/") for name in self.of_the_source) else None
        elif self.of_the_source.get(path) == self.files[path][1]:
            commit = self.source
        else:
            commit = self.published.contents.get(path, {}).get(self.files[path][1])
        kind = "tree" if path in self.gone_folders else "raw" if raw else "blob"
        return commit and f"{wiki_launcher.KIT}/{kind}/{commit}/{quote(path)}"

    def read_text(self, path: str) -> tuple[str | None, Left | None]:
        """The text of a file, or why nobody read it, when a person has to know."""
        file = self.root / path
        if self.files[path][0] == "120000":
            to = os.path.relpath(os.path.normpath(file.parent / os.readlink(file)), self.root)
            return None, Left(path, 1, "shortcut", to) if to in self.lost else None
        if self.files[path][0] not in ("100644", "100755"):  # Another repository.
            return None, None
        data = file.read_bytes()
        try:
            if b"\0" not in data:
                return data.decode("utf-8"), None
        except UnicodeDecodeError:
            return None, Left(path, 1, "not read", "it is not in UTF-8")
        return None, Left(path, 1, "not read", "it is not in UTF-8") if path.endswith(".md") else None


def goes_to(page: str, link: str) -> str:
    """The path, from the root of the wiki, that a link of a page leads to."""
    path = unquote(link)
    return posixpath.normpath(path.lstrip("/") if path.startswith("/") else posixpath.join(posixpath.dirname(page), path))


# What changes in a page ----------------------------------------------------------------------------------------------

_LINK = (r"(?P<image>!?)\[(?P<label>(?:[^\[\]]|\[[^\[\]]*\](?:\([^()\s]*\))?)*)\]"
         r"\((?P<open>\s*<?)(?P<path>[^<>()#\s][^<>()#\n]*?|[^<>()#\s])(?P<anchor>\#[^<>()\s]*)?"
         r"(?P<close>>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*)\)")
# Python and the file of a command, or only the file when an option comes after it. In another form, such as with an option
# of Python or with a variable in the path, a person has to look.
_CALL = (r"(?<![\w./$~{}-])(?:[\w.~-]*/)*python[\d.]*[ \t]+(?P<folder>(?:~?/[\w.~/-]*?/|\./)?)scripts/wiki_(?P<name>\w+)\.py(?!\w|\.\w)"
         r"|(?<=`)(?:(?:\./)?scripts/)?wiki_(?P<alone>\w+)\.py(?=(?:[ \t]+[a-z][\w-]*){0,2}[ \t]+--?\w)")
CALL = re.compile(_CALL)
# A block of code and a piece of code in a line have calls, and no links. A block may open right after the mark of a list.
PIECE = re.compile(r"(?P<block>^(?:[ \t>]|(?:[-*+]|\d{1,9}[.)])[ \t])*(?P<fence>`{3,}(?=[^`\n]*$)|~{3,}(?!~))(?s:.*?)(?:^[ \t>]*(?P=fence)[`~]*[ \t\r]*$|\Z))"
                   rf"|{_LINK}|(?P<code>(?P<ticks>`+)(?!`)[^\n]*?(?<!`)(?P=ticks)(?!`))|(?P<plain>{_CALL.replace('?P<', '?P<plain_')})",
                   re.MULTILINE)
LABELLED = "<!-- wiki-link-role"
ANOTHER_FOLDER = re.compile(r"(?<![\w./-])(?:cd|pushd)[ \t]+\S")


class Swap(NamedTuple):
    """One link or one call that the page had, and what it has in that place."""

    start: int
    before: str
    after: str
    kind: str  # "address", "name", "lock" or "call"


def swaps_of(wiki: Wiki, version: Version, page: str, text: str) -> list[Swap]:
    """What a page says of the files that go away, and what it says without them.

    No answer of the owner is touched: the kit writes a sign before each bracket, backtick and low line in it.
    """
    header = FRONTMATTER_RE.match(text)
    found: list[Swap] = []

    def call(match: re.Match[str], start: int, prefix: str = "") -> None:
        """Change a call, unless the file may be another one: the folder is another, or the wiki keeps one with that name."""
        name = version.command(f"scripts/wiki_{match[f'{prefix}name'] or match[f'{prefix}alone']}.py")
        if (name and _file_of(name) in wiki.gone and posixpath.basename(_file_of(name)) not in wiki.names_left
                and not ANOTHER_FOLDER.search(text, start, match.start())):
            folder = (match[f"{prefix}folder"] or "").rstrip("/")
            after = name if folder in ("", ".") else name.replace("wiki ", f"wiki --root {folder} ", 1)
            found.append(Swap(match.start(), match[0], after, "call"))

    code: tuple[re.Match[str], int] | None = None  # The piece of code just before, and where its changes start in found.
    for match in PIECE.finditer(text, header.end() if header else 0):
        line = text.rfind("\n", 0, match.start()) + 1
        if page in wiki.as_written and not match["path"]:  # A call, which stays.
            continue
        if match["block"] or match["code"]:
            code = (match, len(found)) if match["code"] else None
            for inside in CALL.finditer(text, match.start(), match.end()):
                call(inside, line)
        elif match["plain"]:
            call(match, line, "plain_")
        elif not text.startswith(LABELLED, match.end()) and not re.search(r"python[\d.]*[ \t]+\Z", text[max(0, match.start() - 40):match.start()]):
            if swap := _link(wiki, version, page, match):
                if swap.kind == "name" and code and (joined := _beside_its_call(text, swap, match, *code, found)):
                    del found[code[1]:]
                    swap = joined
                found.append(swap)
    return found


def _beside_its_call(text: str, swap: Swap, link: re.Match[str], piece: re.Match[str], first: int,
                     found: list[Swap]) -> Swap | None:
    """A link to the file of a command, in parentheses right after the call of that command, goes with the parentheses.

    Otherwise `` `python3 scripts/wiki_check.py` ([program](../scripts/wiki_check.py)) `` would say the name twice. The
    call and the link become one change, so that each change can still be taken back by its own text.
    """
    name = re.search(r"`([^`]+)`\)?$", swap.after)
    calls = found[first:]
    opened = re.fullmatch(r"[ \t]*\(", text[piece.end():link.start()])
    closed = re.match(r"[ \t]*\)", text[link.end():])
    if not (name and calls and opened and closed
            and any(call.after == name[1] or call.after.startswith(name[1] + " ") for call in calls)):
        return None
    end = link.end() + closed.end()
    inside = [Swap(call.start - piece.start(), call.before, call.after, call.kind) for call in calls]
    return Swap(piece.start(), text[piece.start():end], with_swaps(piece[0], inside), "name")


def _file_of(name: str) -> str:
    return f"scripts/wiki_{name.removeprefix('wiki ').replace('-', '_')}.py"


def _link(wiki: Wiki, version: Version, page: str, match: re.Match[str]) -> Swap | None:
    if re.match(r"[A-Za-z][\w+.-]*:", match["path"]):
        return None
    path, label = goes_to(page, match["path"]), match["label"]
    if path not in wiki.lost:
        return None

    def to(address: str, kind: str) -> Swap:
        return Swap(match.start(), match[0], f"{match['image']}[{label}]({match['open']}{address}{match['close']})", kind)

    if path == OLD_LOCK:  # Its words stay: what a page says of the old list may not be true of the new file.
        return to(posixpath.relpath(NEW_LOCK, posixpath.dirname(page) or "."), "lock")
    # A name has no place for a title nor for a part of the file. The address has, and it keeps the words of a record.
    named = page not in wiki.as_written and not match["image"] and not match["anchor"] and match["close"].strip() in ("", ">")
    if named and (name := version.command(path)):
        shown = label.strip("` ")  # Many links show only the path or the name of the file.
        after = f"`{name}`" if posixpath.basename(shown) == posixpath.basename(path) else f"{label} (`{name}`)"
        return Swap(match.start(), match[0], after, "name")
    address = wiki.address(path, raw=bool(match["image"]))
    return to(address + (match["anchor"] or ""), "address") if address else None


def with_swaps(text: str, swaps: Iterable[Swap]) -> str:
    parts, at = [], 0
    for swap in swaps:
        parts += text[at:swap.start], swap.after
        at = swap.start + len(swap.before)
    return "".join((*parts, text[at:]))


def without_swaps(text: str, swaps: Iterable[Swap]) -> str:
    """The page as it was. It is what proves that nothing else changed."""
    moved = 0
    back = []
    for swap in swaps:
        start = swap.start + moved
        if text[start:start + len(swap.after)] != swap.after:
            raise ValueError("a change is not where it was made")
        back.append(Swap(start, swap.after, swap.before, swap.kind))
        moved += len(swap.after) - len(swap.before)
    return with_swaps(text, back)


# What a person has to look at ------------------------------------------------------------------------------------------


class Left(NamedTuple):
    """A place that still depends on a file that goes away."""

    path: str
    line: int
    kind: str  # "link", "field", "call", "import", "path", "page", "file", "shortcut" or "not read"
    what: str


_ANY_LINK = re.compile(r"\]\(\s*(?:<([^<>#?\n]+)|([^()<>#?\s]+))"
                       r"|^ {0,3}\[[^\]\n]+\]:[ \t]*<?([^\s<>#?]+)|\b(?:href|src)=[\"']([^\"'#?]+)", re.MULTILINE)
_ANY_CALL = re.compile(r"\buv[ \t]+run[ \t][^\n`]*?scripts/wiki_(?P<run>\w+)"
                       r"|python[\d.]*[\"']?(?:\\?\s)+[^\n`,#]*?scripts[./]wiki_(?P<name>\w+)"
                       r"|(?<![\w-])wiki_(?P<named>\w+)\.py[\"']?(?:[ ]+[a-z][\w-]*){0,2}[ ]+--?\w[\w-]*"
                       r"|(?<![\w./])\./scripts/wiki_(?P<alone>\w+)")
_IN_A_BLOCK = re.compile(r"(?<![\w./-])scripts/wiki_(?P<name>\w+)\.py")
_IMPORT = re.compile(r"^[ \t]*(?:from|import)[ \t]+(?:[\w.]+[ \t]*,[ \t]*)*(wiki_core|scripts|_common|wiki_\w+)\b([\w.]*)"
                     r"(?:[ \t]+import[ \t]+(?:\(([^)]*)|([^\n#]*)))?", re.MULTILINE)
_WORD = re.compile(r"[\w./~@+-]*(?:/|\.(?:[A-Za-z]\w*))[\w./~@+-]*|\bwiki_core\b")


def _of_a_call(wiki: Wiki, text: str, match: re.Match[str]) -> bool:
    """Whether a call is of a file that goes away, and not of another one with that name that the wiki keeps."""
    file = f"scripts/wiki_{match[match.lastgroup or 0]}.py"
    before = text[:match.start(match.lastgroup or 0) - len("wiki_")][-300:]
    folder = re.split(r"[\s\"'`]", before)[-1].rstrip("./").removesuffix("scripts")
    return file in wiki.gone and goes_to("", folder + file) not in wiki.files.keys() - wiki.gone


def left_in_a_page(wiki: Wiki, page: str, text: str) -> Iterator[Left]:
    """The links, the fields of the header, the calls and the imports that a page would lose."""
    def line(at: int) -> int:
        return text.count("\n", 0, at) + 1

    for match in _ANY_LINK.finditer(text):
        link = next(filter(None, match.groups()))
        if not re.match(r"[A-Za-z][\w+.-]*:", link) and goes_to(page, link) in wiki.lost:
            yield Left(page, line(match.start()), "link", goes_to(page, link))
    if header := FRONTMATTER_RE.match(text):
        for match in re.finditer(r"[^\s\"'\[\],]+", header[0]):
            if match[0].partition("#")[0] in wiki.gone:
                yield Left(page, line(match.start()), "field", match[0])
    blocks = (match for piece in PIECE.finditer(text) if piece["block"] for match in _IN_A_BLOCK.finditer(text, *piece.span()))
    calls: dict[int, str] = {}
    for match in (*_ANY_CALL.finditer(text), *blocks):
        if _of_a_call(wiki, text, match):
            calls.setdefault(line(match.end()), " ".join(match[0].split()))
    yield from (Left(page, number, "call", what) for number, what in sorted(calls.items()))
    yield from _imports(wiki, page, text)


def _imports(wiki: Wiki, path: str, text: str) -> Iterator[Left]:
    for match in _IMPORT.finditer(text):
        folder = "" if match[1] in ("wiki_core", "scripts") else "scripts/"
        module = folder + (match[1] + match[2]).replace(".", "/")
        inside = [f"{module}/{name.split()[0]}.py" for name in (match[3] or match[4] or "").split(",") if name.split()]
        if {f"{module}.py", f"{module}/__init__.py", *inside} & wiki.gone:
            yield Left(path, text.count("\n", 0, match.start()) + 1, "import", " ".join(match[0].split()))


def left_in_code(wiki: Wiki, path: str, text: str) -> Iterator[Left]:
    """The imports, and each path of a file that goes away, in what is not a page."""
    found = {left.line: left for left in _imports(wiki, path, text)}
    for number, words in enumerate(text.split("\n"), 1):
        if number in found:
            continue
        for word in map(str, _WORD.findall(re.sub(r"https?://\S+", "", words))):  # An address does not need the copy.
            named = word.strip("./")
            # `$ROOT/scripts/x.py`, `/home/ana/garden/scripts/x.py`, `scripts.x` and a path from the folder of this file.
            ends = (named[at:] for at in (0, *(slash.end() for slash in re.finditer("/", named))))
            if (named == "wiki_core" and CORE in wiki.gone or goes_to(path, word) in wiki.gone
                    or any(end in wiki.gone and ("/" in end or end == named) for end in ends)
                    or "/" not in named and {f"{(dotted := named.replace('.', '/'))}.py", f"{dotted}/__init__.py"} & wiki.gone):
                found[number] = Left(path, number, "path", word)
                break
    yield from (found[number] for number in sorted(found))


# The two changes ---------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """What the pages of the wiki need before the copy goes away."""

    wiki: Wiki
    version: Version
    changed: dict[str, tuple[str, str, list[Swap]]]  # For each page, its text before and after, and what changed.
    holding: list[Left]  # What would lead nowhere without the copy, or send an agent to a file that is not there.
    listed: list[Left]  # What a person has to look at, and does not stop the removal.
    records: Counter[str]  # The links and calls that nobody rewrites: in the log, in the events, in the pages `as_written`.

    @classmethod
    def make(cls, wiki: Wiki, version: Version) -> Plan:
        paths = WikiPaths(wiki.root, load_config(wiki.root))
        plan = cls(wiki, version, {}, [], [], Counter())
        for path in wiki.left:
            text, why = wiki.read_text(path)
            if text is None:
                plan.listed += [why] if why else []
            elif not path.endswith(".md"):
                plan.listed += left_in_code(wiki, path, text)
            elif path.startswith(f"{paths.rel(paths.raw_root)}/"):  # A source stays as it came.
                plan.listed += left_in_a_page(wiki, path, text)
            elif is_append_only(wiki.root / path, parse_frontmatter(text)[0], paths):
                plan.records[path] = sum(1 for _ in left_in_a_page(wiki, path, text))
            elif path == str(paths.config.paths["command_reference_page"]):
                lines = sorted({left.line for left in left_in_a_page(wiki, path, text)})
                plan.holding += (Left(path, line, "page", "a file of the copy. `wiki help` lists the commands of the version in use")
                                 for line in lines)
            elif _is_followed_today(path, paths):
                found = list(left_in_a_page(wiki, path, text))
                plan.holding += found
                lines = {left.line for left in found}
                plan.listed += (left for left in left_in_code(wiki, path, text) if left.line not in lines)
            else:
                if swaps := swaps_of(wiki, version, path, text):
                    plan.changed[path] = text, _proved(text, swaps), swaps
                    text = plan.changed[path][1]
                for left in left_in_a_page(wiki, path, text):
                    if left.kind in ("link", "field"):
                        plan.holding.append(left)
                    elif path in wiki.as_written:
                        plan.records[path] += 1
                    else:
                        plan.listed.append(left)
        plan.listed += [Left(path, 1, "file", "in the path of a file of the kit") for path in wiki.left
                        if path in version.files and not may_be_its_own(path)]
        return plan

    def count(self) -> tuple[int, int]:
        """The lines that hold the removal, and the other ones that a person has to look at."""
        holding, listed = ({(left.path, left.line) for left in rows} for rows in (self.holding, self.listed))
        return len(holding), len(listed - holding)


def _is_followed_today(path: str, paths: WikiPaths) -> bool:
    folders = *FOLDERS_OF_INSTRUCTIONS, *(f"{paths.rel(folder)}/" for folder in (paths.templates_root, paths.skills_root))
    return posixpath.basename(path) in INSTRUCTIONS or path.startswith(folders)


def _proved(text: str, swaps: list[Swap]) -> str:
    """The new text, after a proof that taking back each link and each call gives the page that was there."""
    new = with_swaps(text, swaps)
    if without_swaps(new, swaps) != text or new.count("\n") != text.count("\n"):
        raise AssertionError("the change of a page touched more than a link or a call")
    return new


def write_texts(plan: Plan) -> str:
    wiki = plan.wiki.root
    for path, (_before, after, _swaps) in plan.changed.items():
        (wiki / path).write_bytes(after.encode("utf-8"))
    (wiki / NEW_LOCK).write_text(wiki_launcher.lock_text(plan.version.name, plan.version.commit), encoding="utf-8")
    paths = sorted([*plan.changed, NEW_LOCK])
    git(wiki, "add", "--pathspec-from-file=-", "--pathspec-file-nul", data="\0".join(paths).encode("utf-8", "surrogateescape"),
        now=f"The pages changed. `git restore .` puts them back, and leaves {NEW_LOCK}")
    return _tree(wiki, {path: "M" if path in plan.wiki.files else "A" for path in paths})


def remove(plan: Plan) -> str:
    wiki = plan.wiki
    names = "\0".join(sorted(wiki.gone)).encode("utf-8", "surrogateescape")
    git(wiki.root, "rm", "-q", "--pathspec-from-file=-", "--pathspec-file-nul", data=names)
    return _tree(wiki.root, dict.fromkeys(wiki.gone, "D"))


def _tree(wiki: Path, planned: dict[str, str]) -> str:
    """The Git tree with the change, after Git says that it has what was planned and nothing else."""
    words = git(wiki, "diff", "--cached", "--no-renames", "--name-status", "-z", "HEAD").split("\0")[:-1]
    done = dict(zip(words[1::2], words[::2]))
    if not done.items() <= planned.items() or "D" in planned.values() and done != planned:
        raise AssertionError("Git has another change than the one of the plan")
    return git(wiki, "write-tree").strip()


# What is said ---------------------------------------------------------------------------------------------------------------


def show_left(title: str, left: list[Left]) -> None:
    if not left:
        return
    print(f"\n{title}: {len({(row.path, row.line) for row in left})} line(s) in {len({row.path for row in left})} file(s)")
    same: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for row in left:
        same[row.path, row.kind, row.what].append(str(row.line))
    for (path, kind, what), lines in same.items():
        more = f" and {len(lines) - 20} more" if len(lines) > 20 else ""
        print(f"  {path}:{', '.join(lines[:20])}{more}  {kind}: {what}")


def result(plan: Plan, action: str, base: str, tree: str | None) -> str:
    """For the pull request. It has only counts and hashes, because a page may have the name of a person."""
    wiki, swaps = plan.wiki, [swap for _before, _after, swaps in plan.changed.values() for swap in swaps]
    kinds, listed = Counter(swap.kind for swap in swaps), wiki.listed.keys() & wiki.files.keys()
    rows: list[tuple[str, object]] = [
        ("Version that the wiki runs without the copy", f"{plan.version.name}, `{plan.version.commit}`"),
        ("Commit of the kit that the copy came from", f"`{wiki.source}`"),
        (f"Files of the copy that `{OLD_LOCK}` lists, all as the kit published them", len(listed)),
        ("Other files that are the same, in the same path, as one that the kit published", len(wiki.copies)),
    ]
    if action == "texts":
        lines = sum(old != new for before, after, _swaps in plan.changed.values()
                    for old, new in zip(before.split("\n"), after.split("\n")))
        rows += [
            ("Pages changed", len(plan.changed)),
            ("Lines changed. The same page comes back when only their links and calls are put back", lines),
            ("Links to a command, now its name", kinds["name"]),
            ("Links to another file of the kit, now its address in a fixed commit", kinds["address"]),
            (f"Links to `{OLD_LOCK}`, now to `{NEW_LOCK}`", kinds["lock"]),
            ("Calls by the path of a file, now by name", kinds["call"]),
            ("Links and calls in the log and in the ingestion events, and calls in the pages of `--as-written`, which stay as "
             "they were written", plan.records.total()),
        ]
    else:
        rows += [
            ("Files that a person named", len(wiki.also)),
            ("Files deleted, and files changed", f"{len(wiki.gone)}, 0"),
            ("Pages (`.md`) among them", sum(path.endswith(".md") for path in wiki.gone)),
            ("Files in the repository before, and after", f"{len(wiki.files)}, {len(wiki.left)}"),
        ]
    rows += [
        ("Lines that hold the removal, and lines that are only listed", "{}, {}".format(*plan.count())),
        ("Commit before", f"`{base}`"),
        ("Git tree after", f"`{tree}`" if tree else "only with --write"),
    ]
    return "\n".join(["| What | Result |", "| --- | --- |", *(f"| {name} | {value} |" for name, value in rows)])


def check_folder(root: Path) -> str:
    """Stop where a mistake could not be undone with one command, and answer with the commit where the wiki is."""
    if not (root / wiki_launcher.CONFIG_FILE).is_file():
        stop(f"there is no {wiki_launcher.CONFIG_FILE} in {root}")
    if Path(git(root, "rev-parse", "--show-toplevel").strip()).resolve() != root:
        stop(f"{root} is not the top folder of a Git repository")
    if not (root / CORE).is_file() or not (root / OLD_LOCK).is_file():
        stop(f"there is no copy of the kit with its {OLD_LOCK} in {root}")
    if (root / NEW_LOCK).is_symlink():
        stop(f"{NEW_LOCK} is a link, and what it leads to may be outside this wiki. Put a file in its place")
    marked = [entry[2:] for entry in git(root, "ls-files", "-v", "-z").split("\0") if entry[:1].islower() or entry[:1] == "S"]
    if marked:
        stop("Git was told not to look at these files, and a change in one of them would be lost. Take the mark out with "
             "`git update-index --no-assume-unchanged <file>`, or with `--no-skip-worktree`", marked)
    if changes := git(root, "-c", "core.quotePath=false", "-c", "core.fsmonitor=false", "status", "--porcelain", "--untracked-files=normal"):
        stop("the wiki has changes that are not in a commit. Commit them, take them out of the folder, or have Git ignore them",
             changes.splitlines())
    head = git(root, "rev-parse", "--symbolic-full-name", "HEAD").strip()
    # In a clone, Git may know which branch is the main one. It answers nothing when it does not.
    cloned = git(root, "for-each-ref", "--format=%(symref)", "refs/remotes/origin/HEAD").strip()
    names = "main", "master", load_config(root).approval.get("default_branch"), cloned.removeprefix("refs/remotes/origin/")
    if head in ("HEAD", *(f"refs/heads/{name}" for name in names)):
        stop("the wiki is on its main branch, or on none. Make a branch for this change")
    return git(root, "rev-parse", "HEAD").strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wiki", required=True, type=Path, help="the folder of the wiki, on a branch and with nothing to commit")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--texts", action="store_true", help=f"change links and calls in the pages, and write {NEW_LOCK}")
    action.add_argument("--remove", action="store_true", help="only delete the copy, once nothing holds it")
    parser.add_argument("--version", help=f"the version that the wiki will run: the one in {NEW_LOCK}, or else the newest")
    parser.add_argument("--also", action="extend", nargs="+", default=[], metavar="FILE",
                        help="another file that goes away with the copy, such as a hook that only calls it")
    parser.add_argument("--keep", action="extend", nargs="+", default=[], metavar="FILE",
                        help=f"a file that stays because the wiki uses it: the same as one of the kit, and not in {OLD_LOCK}")
    parser.add_argument("--as-written", action="extend", nargs="+", default=[], metavar="PAGE",
                        help="a page that tells what was done on a day: only the links that would lead nowhere change in it")
    parser.add_argument("--write", action="store_true", help="do it. Without this, the plan is only shown")
    args = parser.parse_args(argv)
    root = args.wiki.resolve()
    base = check_folder(root)
    if args.texts:  # Git may ignore every `*.lock`, and says it before any page changes.
        git(root, "add", "--dry-run", "--ignore-missing", "--", NEW_LOCK)
    asked = args.version
    if (root / NEW_LOCK).exists():
        named, commit = wiki_launcher.read_lock(root)
        asked = asked or named
        if args.remove and asked != named:
            stop(f"{NEW_LOCK} names {named}. Change it with --texts")
    elif args.remove:
        stop(f"there is no {NEW_LOCK}. Run --texts first, and approve that change")
    version = Version.read(asked)
    if args.remove and commit != version.commit:
        stop(f"{NEW_LOCK} has a commit that is not the one of {version.name} in the kit")
    wiki = Wiki.read(root, Published.read(), set(args.also), set(args.keep), set(args.as_written))
    wiki.stop_if_changed()
    plan = Plan.make(wiki, version)

    if wiki.copies:
        print(f"Not in {OLD_LOCK}, and the same as a file that the kit published. They go away too. Name with --keep the "
              "ones that this wiki uses:", *(f"  {path}" for path in sorted(wiki.copies)), sep="\n")
    if own := sorted(filter(wiki.every_wiki_has, wiki.listed.keys() & wiki.gone)):
        print(f"In {OLD_LOCK}, and in a path where every wiki has its own file. They go away too:", *(f"  {path}" for path in own), sep="\n")
    if args.texts:
        for path, (before, _after, swaps) in plan.changed.items():
            print(f"\n{path}")
            for swap in swaps:
                print(f"  {before.count(chr(10), 0, swap.start) + 1}: {' '.join(swap.before.split())}  ->  {' '.join(swap.after.split())}")
    else:
        print(f"\n{len(wiki.gone)} file(s) go away, {len(wiki.listed.keys() & wiki.gone)} of them listed in {OLD_LOCK}.")
    show_left("These hold the removal, until a person writes them again", plan.holding)
    show_left("These are only listed, and the removal goes on with them. Look at each one before it", plan.listed)
    holding, listed = plan.count()
    if args.remove and (plan.changed or holding):
        stop(f"{len(plan.changed)} page(s) still have what --texts changes with these options, and {holding} line(s) above hold the removal")
    done = None
    if args.write:
        done = write_texts(plan) if args.texts else remove(plan)
    print(f"\n{result(plan, 'texts' if args.texts else 'remove', base, done)}")
    print("\nThis is only the plan. Nothing was changed." if not done else "\nIt is ready to commit."
          if done != git(root, "rev-parse", "HEAD^{tree}").strip() else "\nThere was nothing to change.")
    print(f"\n{holding + listed} line(s) found that still name the copy: {holding} hold the removal, and {listed} are only listed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
