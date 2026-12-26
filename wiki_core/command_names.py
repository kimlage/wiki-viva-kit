"""How a message on the screen writes a command of the kit: in the form that runs where the message is read.

The code writes every command by its name, between backticks, as `wiki check`. That is what the installed command takes.
When something else started this, the installed command may not be there, and the file of the command always is.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


def runs_here(text: str) -> str:
    """The text with each `wiki <name>`, also where a line starts with it, as whoever started this can run it."""
    return text if getattr(sys.modules.get("scripts._common"), "COMMAND", None) else by_path(text)


def by_path(text: str) -> str:
    """The text as somebody in the folder of a wiki with a copy of the kit can run it, without the installed command."""
    return re.sub(r"(^[ \t]*|`)wiki ([a-z]+(?:-[a-z]+)*)",
                  lambda found: f"{found[1]}python3 scripts/wiki_{found[2].replace('-', '_')}.py", text, flags=re.MULTILINE)


def folder_of_the_wiki() -> Path:
    """Where a command that takes its repository from the current folder looks for it.

    It is the wiki that the command `wiki` gave, also with `wiki --root <folder>`, and the
    current folder only when nobody gave one. Without this, `wiki --root <folder> context`
    read the repository of the current folder (kit issue #568).
    """
    common = sys.modules.get("scripts._common")
    if getattr(common, "COMMAND", None):
        return Path(common.ROOT)
    return Path.cwd()
