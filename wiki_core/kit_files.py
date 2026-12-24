"""Files that the kit ships and that a wiki may replace with its own: the page types and the page templates.

A wiki that runs the kit from another folder and wants the ones of the kit keeps no copy of them, because nobody
updates a copy. A file that the wiki does have is the only one read: the two are never merged.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePath

KIT_ROOT = Path(__file__).resolve().parents[1]
PAGE_TYPES = "wiki.page-types.yaml"
TEMPLATE_VIEWS = "wiki.templates.yaml"
TEMPLATES = "docs/references/templates/"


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


def with_memory_root(text: str, memory_root: str) -> str:
    """A text of the kit, which calls the folder of the memory `memories`, with the name that this wiki gives to it."""
    return re.sub(r"(?<![\w-])memories(?=/|\Z)", lambda _: memory_root, text)
