"""What Git tells about the answers in the request lists.

The desk puts answers in the approved branch while people and agents work on
other branches. Two questions come from that. Did the branch move only because
of answers? Then a proposal that touches no list needs no new review. And did
an answer disappear from an item that is still open, as when a conflict is
solved with the wrong side? Both read the stored commits and write nothing.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from functools import cache
from pathlib import Path

import yaml

from wiki_core.config import config_from_mapping, load_config
from wiki_core.git_env import local_git_environment, local_git_executable
from wiki_core.git_safety import GitSafetyError
from wiki_core.today_answers import is_answer_line
from wiki_core.today_items import RequestList, read_request_list, without_answers
from wiki_core.today_text import today_strings

# A commit that puts answers in or takes them out for the owner ends with "Answer-Via: desk".
ANSWER_TRAILER = "Answer-Via"
# An answer is handled long before this, and the check stays fast in an old repository.
HISTORY_DAYS = 90
_ITEM_RE = re.compile(r" ?(?:[-*+]|\d{1,9}[.)]) ")


def _git(root: Path, *args: str, ask: str = "") -> str:
    try:
        done = subprocess.run([local_git_executable(), "--no-lazy-fetch", "-C", str(root), *args], input=ask.encode(),
                              capture_output=True, env=local_git_environment(), timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired, GitSafetyError) as error:
        raise ValueError("Git did not answer") from error
    if done.returncode:
        raise ValueError(f"Git could not read {args[-1]}")
    return done.stdout.decode("utf-8", "surrogateescape")


def _blobs(root: Path, names: Iterable[str]) -> dict[str, str]:
    """The text of each stored file. The one that did not exist yet, which Git calls 000…, is empty."""
    wanted = sorted({name for name in names if name.strip("0")})
    found = _git(root, "cat-file", "--batch", ask="".join(f"{name}\n" for name in wanted)).encode("utf-8", "surrogateescape")
    texts, at = {}, 0
    for name in wanted:
        header, start = found[at:found.index(b"\n", at)].split(), found.index(b"\n", at) + 1
        if len(header) != 3:
            raise ValueError("this copy of the repository does not have its whole history")
        at = start + int(header[2]) + 1
        texts[name] = found[start:at - 1].decode("utf-8", "surrogateescape")
    return texts


def _split(page: str, language: str) -> tuple[Counter[tuple[str, str]], object]:
    """The answers in a list, each with the code of its item, and all the rest of the page."""
    read = read_request_list(page, language=language, page_date=dt.date.today())
    answers = Counter((item.code, record.raw) for item in read.items for record in item.history if record.answered)
    lines = page.split("\n")
    rest = [line for line in lines if not is_answer_line(line)]
    loose = len(lines) - len(rest) - answers.total()  # the ones that are in no item
    return answers, (rest, loose, without_answers(read.items), [(problem.code, problem.excerpt) for problem in read.problems])


def only_answers(root: Path, revisions: str) -> tuple[int, int, list[str]]:
    """How many answers came in and went out from ``A`` to ``B``, and the pages with any other change.

    ``revisions`` is ``A..B``, and ``B`` has to come after ``A``. Only the pages
    in ``today.lists`` may change, and only by whole lines that
    :func:`read_answer` reads, in items that stay as they were. How an item was
    handled is not an answer. One that goes to another item goes out and comes in.
    """
    names = revisions.split("..")
    if len(names) != 2 or not all(names) or any(name.startswith(("-", ".")) for name in names):
        raise ValueError(f"use two revisions, such as main..origin/main: {revisions!r}")
    first, last = (_git(root, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}").strip() for name in names)
    if _git(root, "rev-list", "--max-count=1", f"{last}..{first}"):
        raise ValueError(f"{names[1]} does not come after {names[0]}")
    config = config_from_mapping(yaml.safe_load(_git(root, "show", f"{last}:wiki.config.yaml")))
    came, went, others = 0, 0, []
    fields = _git(root, "diff-tree", "-r", "-z", "--no-renames", first, last).split("\0")
    for facts, path in zip(fields[::2], fields[1::2]):
        old_mode, new_mode, old, new, status = facts.removeprefix(":").split()
        if status != "M" or old_mode != new_mode or path not in config.today["lists"]:
            others.append(path)
            continue
        pages = _blobs(root, (old, new))
        (before, rest_before), (after, rest_after) = (_split(pages[name], config.language) for name in (old, new))
        if rest_before != rest_after:
            others.append(path)
        came += (after - before).total()
        went += (before - after).total()
    return came, went, others


def lost_answers(folder: Path, root: Path, commit: str) -> list[dict[str, object]]:
    """A warning for each open item in ``folder`` that had an answer in the commits up to ``commit`` and has it no more.

    An answer that the owner undid is not lost: that commit has the trailer of the
    desk. Neither is one that left with its item, whose code may open again later.
    An item that only took another code, in the same commit and with the same
    title, did not leave, unless the table of closed items had the old code then or has it now.
    """
    config = load_config(folder)
    lists = [rel for rel in config.today["lists"] if (folder / rel).is_file()]
    messages = today_strings(config.language)["messages"]

    @cache
    def listed(page: str) -> RequestList:
        return read_request_list(page, language=config.language, page_date=dt.date.today())

    def answers(page: str) -> set[tuple[str, str]]:
        """Each answer with the code of its item. Only the items that have one are read."""
        found, item = set(), []
        for line in page.split("\n"):
            if _ITEM_RE.match(line):
                item = []
            if is_answer_line(line):
                found.update((read.code, line.strip()) for read in listed("\n".join(item)).items[:1])
            else:
                item.append(line)
        return found

    try:
        # Both sides of a merge count, because an answer is lost with the side that was not kept.
        history = _git(
            root, "log", "--full-history", "--no-renames", "--raw", "--no-abbrev", f"--since={HISTORY_DAYS}.days", "--pickaxe-all",
            r"-G^ +- \*\*(Answered|Respondido):\*\*", f"--format=%x01%(trailers:key={ANSWER_TRAILER},valueonly)", commit, "--", *lists,
        ) if lists else ""
        commits = [
            (entry.split("\n")[0], re.findall(r"^:\d+ \d+ (\w+) (\w+) ", entry, re.MULTILINE)) for entry in history.split("\x01")
        ]
        pages_then = _blobs(root, (name for _via, pairs in commits for pair in pairs for name in pair))
    except ValueError:  # such as a partial clone: the other problems of the list are still worth telling
        return [{"code": "unread_history", "path": lists[0], "line": 1, "message": messages["unread_history"], "severity": "warning"}]
    stored = {name: answers(page) for name, page in pages_then.items()}
    pages = {rel: (folder / rel).read_text(encoding="utf-8", errors="replace") for rel in lists}
    closed_since = {row.code for page in pages.values() for row in listed(page).closed}  # the row may come in a later commit
    had = set().union(*stored.values())
    settled: set[tuple[str, str]] = set()  # undone by the owner, or gone with its item
    for via, pairs in commits:
        before, after = (set().union(*(stored.get(pair[side], ()) for pair in pairs)) for side in (0, 1))
        went = before - after
        if went and not via:
            then, now = ([listed(pages_then.get(pair[side], "")) for pair in pairs] for side in (0, 1))
            still = {item.code for page in now for item in page.items}
            went = {(code, line) for code, line in went if code not in still}
            titles = {item.code: item.title for page in then for item in page.items}
            new = {item.title: item.code for page in now for item in page.items if item.code not in titles}
            closed = closed_since | {row.code for page in now for row in page.closed}
            had |= {(new[titles[code]], line) for code, line in went if code not in closed and titles.get(code) in new}
        settled |= went
    lost = {code for code, _line in (had - settled).difference(*map(answers, pages.values()))}
    return [
        {"code": "lost_answer", "path": rel, "line": item.line, "message": messages["lost_answer"].format(text=item.title), "severity": "error"}
        for rel, page in pages.items() for item in listed(page).items if item.code in lost
    ]
