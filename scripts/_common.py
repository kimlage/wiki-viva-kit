#!/usr/bin/env python3
"""Canonical bootstrap shared by the ``scripts/`` command-line tools.

Every script in this directory repeated the same preamble — resolve the repo
root, push it onto ``sys.path`` so ``import wiki_core`` works. This module is
the single home for that boilerplate.

Importing this module computes ``CODE_ROOT`` and ``ROOT`` and inserts only
``CODE_ROOT`` into ``sys.path``, so a command of the kit never imports code of a
wiki. A program that is not of the kit, as a script of the wiki, also gets
``ROOT``, always last. ``ROOT`` is the wiki to work on. It is the folder
that somebody named, or else the wiki that this code sits in, or else the wiki of
the current folder. When these last two are different wikis, nobody said which one
is meant, and the command stops with ``NOT_STARTED`` instead of answering for the
wrong one. Scripts can import the content root with::

    from scripts._common import ROOT  # noqa: E402

(or ``from _common import ROOT`` when the file is run directly). After the
import, ``import wiki_core...`` resolves regardless of the current working
directory.

It deliberately has NO third-party dependencies and never imports the financial
core (``src/``) or ``wiki_core`` at module load, so it stays cheap and safe to
import from any tool.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import NoReturn

# Code root is the parent of scripts/. Resolve so the path is absolute even when
# the script is launched through a relative path or a spec loader (tests).
CODE_ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = "wiki.config.yaml"
# The command could not start, so nothing was checked. It is not 1, which says that a problem was found,
# nor 2, which says that the command was written wrong and which an agent reads in a hook as "go on".
NOT_STARTED = 125


def _is_wiki(folder: Path) -> bool:
    return os.path.isfile(folder / CONFIG_FILE)


def _current_wiki() -> Path | None:
    """The wiki of the current folder, without leaving the Git repository that the folder is in."""
    try:
        folder = Path.cwd()
        for place in (folder, *folder.parents):
            if _is_wiki(place):
                return place
            if (place / ".git").exists():
                return None
    except OSError:  # The current folder was deleted, or cannot be read.
        pass
    return None


def _repo_id(wiki: Path) -> str:
    """The name that the folders of one wiki share. Without it, a wiki is only the folder that it is in."""
    try:
        text = (wiki / CONFIG_FILE).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return str(wiki)
    line = re.search(r"^repo_id:[ \t](.*)", text, re.MULTILINE)
    name = re.sub(r"(?:^|\s)#.*", "", line[1]).strip(" \t\r\"'") if line else ""
    return name or str(wiki)


def _written_root() -> Path | None:
    """The folder after ``--root``, when what runs is one of these commands. The command itself judges it."""
    try:
        if not sys.argv or Path(sys.argv[0]).resolve().parent != CODE_ROOT / "scripts":
            return None
        written = ""
        for word, following in zip(sys.argv[1:], [*sys.argv[2:], ""]):
            if word == "--root":
                written = following
            elif word.startswith("--root="):
                written = word.removeprefix("--root=")
        return Path(written).resolve() if written else None
    except (OSError, RuntimeError):  # A loop of links: the command says what is wrong, without the path.
        return None


def _stop(problem: str) -> NoReturn:
    print(f"wiki: {problem}. Nothing was checked.", file=sys.stderr)
    raise SystemExit(NOT_STARTED)


def _shown(folder: Path) -> str:
    """The folder with `~` for the one of the person: this line may be copied to a pull request."""
    try:
        return Path("~", folder.relative_to(Path.home().resolve())).as_posix()
    except (ValueError, OSError, RuntimeError):  # It is in another place, or this process has no home.
        return str(folder)


def _content_root() -> Path:
    """The wiki to work on. Between two different ones it never chooses."""
    said = os.environ.get("WIKI_INSTALLED_CONTENT_ROOT")  # Whoever starts an installed copy of this code says the wiki.
    if said is not None:
        if said and _is_wiki(Path(said)):
            return Path(said).resolve()
        _stop(f"WIKI_INSTALLED_CONTENT_ROOT is '{said}', and there is no {CONFIG_FILE} there")
    if written := _written_root():
        return written
    own = CODE_ROOT if _is_wiki(CODE_ROOT) else None
    here = _current_wiki()
    if own and here and not own.samefile(here) and _repo_id(own) != _repo_id(here):
        _stop(f"this command belongs to the wiki in {_shown(own)}, "
              f"and the current folder is in the wiki in {_shown(here)}. "
              "Run the command of the wiki you want from its folder, or name the wiki with --root if the command has it")
    return own or here or _stop(f"there is no {CONFIG_FILE} beside this command, nor in the current folder "
                                "or above it in the same repository")


ROOT = _content_root()
# The program that runs this command, when it is the installed one. It and the wiki above are read here and once: the
# command `wiki` takes them out of the environment after that, so that nothing this command starts has them.
COMMAND = os.environ.get("WIKI_COMMAND")

# Bootstrap: make the repo root importable (so ``import wiki_core`` works) the
# moment this module is imported. Idempotent — never inserts a duplicate.
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))


def _is_a_program_of_the_kit() -> bool:
    """Whether what runs is of the kit: by the command `wiki`, or by a file in the folder of this code."""
    try:
        if sys.argv[0] in ("", "-c", "-"):  # Code given in the call or on the input is no file, and has no folder.
            return True
        return COMMAND is not None or CODE_ROOT in Path(sys.argv[0]).resolve().parents
    except (IndexError, OSError, RuntimeError):  # Nobody knows what runs, and it gets nothing more.
        return True


# A script of a wiki finds the code of the wiki here, with the copy of the kit and without it. It is the last
# place, so that a file of the wiki never takes the place of one of the kit or of a library.
if not _is_a_program_of_the_kit() and str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
