"""Files that the kit ships and that a wiki may replace with its own: the page types and the page templates.

A wiki that runs the kit from another folder and wants the ones of the kit keeps no copy of them, because nobody
updates a copy. A file that the wiki does have is the only one read: the two are never merged. Of the other files of the
program, that wiki needs the ones that the program reads only in it, and ``left_from_a_copy`` finds the rest.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePath

KIT_ROOT = Path(__file__).resolve().parents[1]
PAGE_TYPES = "wiki.page-types.yaml"
TEMPLATE_VIEWS = "wiki.templates.yaml"
TEMPLATES = "docs/references/templates/"
PROGRAM_FILES = "wiki.program-files.txt"  # What a version takes from the repository of the kit.
CORE = "wiki_core/__init__.py"  # A repository with this file has a copy of the kit, and runs it.
# Any repository may have its own file in these places, and it is not the one of the program.
IN_ANY_REPOSITORY = ("pyproject.toml", "scripts/README.md")
# The program looks for these only in the wiki, and never in the kit: the packs that `wiki pack` installs, the license of a
# pack that does not have its own, and the skills that the policy of a context names. A copy is in use. The exception is the
# role of a coordinator, which `wiki coordination` takes from the kit when the wiki has none.
ONLY_IN_THE_WIKI = ("packs/", ".skills/", "LICENSE")


def environment_for(root: Path) -> dict[str, str]:
    """The environment for a command of this program that works on the wiki in ``root``, and not on the one it was called from."""
    said = {"WIKI_INSTALLED_CONTENT_ROOT": str(root)}
    if command := getattr(sys.modules.get("scripts._common"), "COMMAND", None):
        said["WIKI_COMMAND"] = command  # With it, the messages name the commands as this person can call them.
    return {**os.environ, **said}


def ships(name: str) -> bool:
    """Whether this path is one of those that the kit gives to a wiki without it. Any other is only of the wiki."""
    return name in (PAGE_TYPES, TEMPLATE_VIEWS) or name.startswith(TEMPLATES) and ".." not in PurePath(name).parts


def home_of(root: Path, name: str, own_name: str | None = None) -> Path:
    """Where to read ``name`` from: the wiki, or the kit when it ships that file and the wiki does not have it.

    ``own_name`` is the path of that file in a wiki that keeps its templates in another folder.
    """
    if not ships(name):
        return root
    own = root / (own_name or name)
    try:
        own.stat()
        return root
    except FileNotFoundError:
        pass
    except (OSError, ValueError):  # Something of the wiki is there, and it cannot be read.
        return root
    # A link that leads nowhere is still what the wiki has in that place, also when it is the link of a folder.
    broken = any(place.is_symlink() and not place.exists() for place in (own, *own.parents))
    return root if broken else KIT_ROOT


def of_the_program(name: str, listed: Iterable[str]) -> bool:
    """Whether the lines of ``wiki.program-files.txt`` take this path. Each one is a file or a whole folder."""
    taken = False
    for line in listed:
        path = line.removeprefix(":(exclude)")
        if name == path or name.startswith(f"{path}/"):
            if path != line:
                return False
            taken = True
    return taken


def may_be_its_own(name: str) -> bool:
    """Whether a wiki may have, in the path of a file of the program, another one with that name."""
    return ships(name) or name in IN_ANY_REPOSITORY or name.startswith(ONLY_IN_THE_WIKI)


def left_from_a_copy(root: Path, names: Iterable[str]) -> Iterator[tuple[str, bool]]:
    """The files that a wiki without a copy of the kit has in the path of a file of the program that runs.

    With each one comes whether it is there only because it is the same as the one of the kit. What the program reads
    only in the wiki is not one. A wiki that runs its own copy has none, and neither has the repository of the kit.
    """
    listed = KIT_ROOT / PROGRAM_FILES
    if KIT_ROOT.samefile(root) or (root / CORE).is_file() or not listed.is_file():
        return
    lines = [line for line in listed.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    for name in names:
        if of_the_program(name, lines) and not name.startswith(ONLY_IN_THE_WIKI) and (KIT_ROOT / name).is_file():
            own = may_be_its_own(name)
            if not own or (root / name).read_bytes() == (KIT_ROOT / name).read_bytes():
                yield name, own


def with_memory_root(text: str, memory_root: str) -> str:
    """A text of the kit, which calls the folder of the memory `memories`, with the name that this wiki gives to it."""
    return re.sub(r"(?<![\w-])memories(?=/|\Z)", lambda _: memory_root, text)
