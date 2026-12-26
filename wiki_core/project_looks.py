"""How each project is shown: its name, a short one, its color and its figure, from ``work.projects``.

The person tells their projects apart at a glance, so each one keeps the same look every
day. What the wiki does not say is chosen by the page, from the words of the title and the
id of the conversation. See docs/references/guides/work.md.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from wiki_core.today_dates import normalized

FIELDS = ("conversation", "name", "short", "color", "figure")
# The figures that are ready in apps/wiki-desk/figures.js.
FIGURES = (
    "book", "box", "calendar", "camera", "car", "coin", "cube", "flame", "folder", "gem", "hammer", "hat", "heart", "house", "key",
    "letter", "lock", "microphone", "people", "plant", "server", "sheet", "steps", "tooth", "tree",
)
_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
_ROW_RE = re.compile(r"(?:([1-9])\*)?((?:\d{0,2}[.lmdhwn])+)")
WIDE, HIGH, DEEP = 11, 16, 9  # of a drawing, in blocks


def drawing_problem(text: str) -> str:
    """Why this is not a drawing, or nothing. It has the depth and then the rows from the top, as in figures.js."""
    depth, *rows = text.split()
    if not rows or not re.fullmatch(r"\d", depth) or not 1 <= int(depth) <= DEEP:
        return "it starts with its depth, from 1 to 9, and then has its rows"
    high = 0
    for row in rows:
        found = _ROW_RE.fullmatch(row)
        if not found:
            return f"the row {row!r} has something besides the letters l, m, d, h, w, n, the dot and numbers"
        wide = sum(int(count or 1) for count, _letter in re.findall(r"(\d*)([.lmdhwn])", found[2]))
        if wide != WIDE:
            return f"the row {row!r} has {wide} blocks, and not {WIDE}"
        high += int(found[1] or 1)
    return "" if high <= HIGH else f"it has {high} rows, and the most is {HIGH}"


def _wrong(row: Any) -> str:
    """What is wrong with one project of the configuration, or nothing."""
    if not isinstance(row, dict) or not row.get("conversation"):
        return "each project needs a `conversation`"
    if unknown := sorted(set(map(str, row)) - set(FIELDS)):
        return f"unknown key(s) {unknown}, known: {', '.join(FIELDS)}"
    for name, value in row.items():
        # An unquoted color is a comment for YAML, and would be lost in silence.
        if not isinstance(value, (str, int)) or not str(value).strip():
            return f'{name} is empty. A color goes between quotes, as in "#4aa8ff"'
    if "color" in row and not _COLOR_RE.fullmatch(str(row["color"]).strip()):
        return 'the color has six digits, as in "#4aa8ff"'
    figure = str(row.get("figure", FIGURES[0])).strip()
    if " " in figure:
        problem = drawing_problem(figure)
        return f"the figure is not a drawing: {problem}" if problem else ""
    return "" if figure in FIGURES else f"the figure is a drawing or one of {', '.join(FIGURES)}"


def validated_projects(raw: Any) -> tuple[dict[str, str], ...]:
    """Strict: a typo would leave a project without its look, and nobody would know why."""
    if raw is not None and not isinstance(raw, (list, tuple)):
        raise ValueError(f"config: invalid work.projects: {raw!r} (use a YAML list)")
    for row in raw or ():
        if problem := _wrong(row):
            raise ValueError(f"config: invalid work.projects: {row!r} ({problem})")
    return tuple({name: " ".join(str(value).split()) for name, value in row.items()} for row in raw or ())


def look_of(rows: Iterable[Mapping[str, str]], id: str, title: str) -> Mapping[str, str]:
    """The look that the wiki gives to a main conversation, which it names by the address, the id or the title."""
    for row in rows:
        named = row["conversation"]
        if named.rstrip("/").rpartition("/")[2] == id or normalized(named) == normalized(title):
            return row
    return {}
