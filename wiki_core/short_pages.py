"""A generated page that a wiki keeps out of Git: a short text at its address, with the command that shows the contents.

The wiki writes this text, in its language and with the links it wants. The kit knows it by its mark, and asks for two
things: the command, without which a reader would not find the contents, and nothing left of what the command wrote,
because no check compares this page any more.

Use that asked for it: a private wiki wrote its four generated pages again in most changes, only so that they were up to
date, and whoever read them could run the command. See ``docs/references/guides/generated-pages.md``.
"""
from __future__ import annotations

import re
from pathlib import Path

from wiki_core.command_names import runs_here
from wiki_core.page_reads import read_page_text

MARK = "<!-- wiki-viva:shown-by-command -->"
# How the comment starts that the four commands write after links: see ``wiki_core/markdown_link_roles.py``.
_WRITTEN_LINK = "<!-- wiki-link-role.v"


def short_text(path: Path, reads=None) -> str | None:
    """The text of the page when it is a short one, or ``None`` when it has the contents or does not exist."""
    if not (path.is_file() if reads is None else reads.is_file(path)):
        return None
    text = read_page_text(path, errors="replace") if reads is None else reads.read_text(path, errors="replace")
    return text if any(line.strip() == MARK for line in text.splitlines()) else None


def short_text_problem(rel: str, text: str, command: str) -> str | None:
    """What is wrong in the short text of a page, or ``None``."""
    if not re.search(rf"\bwiki {command}\b(?!-)|\bwiki_{command.replace('-', '_')}\b", text):
        call = runs_here(f"wiki {command}")
        return f"{rel}: short text does not name the command `{call}`"
    if re.search(r"^[\"']?projection_inputs[\"']?\s*:", text, re.MULTILINE):
        return f"{rel}: short text still has `projection_inputs`, which the command wrote"
    if _WRITTEN_LINK in text:
        return f"{rel}: short text still has links with a `wiki-link-role` comment, which the command wrote"
    return None


def checked(rel: str, path: Path, current: str) -> str:
    """What ``--check`` says when it finds no problem. Nothing was compared where the page is a short text."""
    return current if short_text(path) is None else f"{rel}: a short text, so there are no contents to compare."


def not_written(rel: str, command: str) -> str:
    """Why a command does not write its page, and how to see the contents."""
    return runs_here(f"{rel}: nothing was written. This wiki keeps a short text in this page, and `wiki {command}` "
                     f"shows the contents. To have them in the page again, take the line `{MARK}` out of it first.")
