"""How each project is shown: its name, a short one, its color and its figure, from ``work.projects``.

The person tells their projects apart at a glance, so each one keeps the same look every
day. What the wiki does not say is chosen by the page, from the words of the title and the
id of the conversation. See docs/references/guides/work.md.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from wiki_core.detectors.secrets import scan_secrets
from wiki_core.today_dates import normalized

SELECTORS = ("contexts", "paths", "conversations", "repositories", "items", "sources", "guide_contexts")
FIELDS = ("id", "area", "conversation", "name", "short", "color", "figure", *SELECTORS)
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,120}")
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
    if not isinstance(row, dict) or not (row.get("conversation") or row.get("id")):
        return "give each project an id or a conversation"
    if unknown := sorted(set(map(str, row)) - set(FIELDS)):
        return f"unknown key(s) {unknown}, known: {', '.join(FIELDS)}"
    for name, value in row.items():
        if name in SELECTORS:
            if not isinstance(value, list) or any(not isinstance(part, str) or not part.strip() for part in value):
                return f"use a list of nonempty strings for {name}"
            continue
        # An unquoted color is a comment for YAML, and would be lost in silence.
        if isinstance(value, bool):
            return f'{name} needs quotes, as in {name}: "On"'
        if not isinstance(value, (str, int)) or not str(value).strip():
            return f'{name} is empty. A color goes between quotes, as in "#4aa8ff"'
    from wiki_core.work_proposals import REPOSITORY_RE
    from wiki_core.source_lifecycle import valid_source_id

    for field in ("contexts", "guide_contexts"):
        if any(not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) for name in row.get(field, ())):
            return f"use context slugs such as garden-tools in {field}"
    if "id" in row and not _ID.fullmatch(str(row["id"])):
        return "use a lowercase id such as garden-tools"
    if any(not REPOSITORY_RE.fullmatch(name) for name in row.get("repositories", ())):
        return "write repositories as owner/name"
    if any(not valid_source_id(name) for name in row.get("sources", ())):
        return "use source page ids such as source-mail"
    for path in row.get("paths", ()):
        if "\\" in path or ":" in path or path != path.strip() or set(path.split("/")) & {"", ".", ".."}:
            return "use paths relative to the wiki, such as memories/garden"
    if "color" in row and not _COLOR_RE.fullmatch(str(row["color"]).strip()):
        return 'the color has six digits, as in "#4aa8ff"'
    figure = str(row.get("figure", FIGURES[0])).strip()
    if " " in figure:
        problem = drawing_problem(figure)
        return f"the figure is not a drawing: {problem}" if problem else ""
    return "" if figure in FIGURES else f"the figure is a drawing or one of {', '.join(FIGURES)}"


class ProjectError(ValueError):
    """The offending row, so the file reader can give its line."""

    def __init__(self, section: str, index: int | None, problem: str) -> None:
        self.section, self.index = section, index
        self.key = next((key for key in FIELDS if re.search(rf"\b{key}\b", problem)), None)
        where = f"[{index}]" if index is not None else ""
        super().__init__(f"config: invalid work.{section}{where}: {problem}")


def _check_id(section: str, index: int, value: str) -> None:
    if scan_secrets(value):
        raise ProjectError(section, index, "replace the sensitive id with a public label")


def validated_areas(raw: Any) -> tuple[dict[str, str], ...]:
    if raw is not None and not isinstance(raw, list):
        raise ProjectError("areas", None, "use a YAML list of id and name pairs")
    areas = []
    for i, row in enumerate(raw or ()):
        if (not isinstance(row, dict) or set(row) != {"id", "name"} or not isinstance(row["id"], str)
                or not _ID.fullmatch(row["id"]) or not isinstance(row["name"], str) or not row["name"].strip()
                or any(area["id"] == row["id"] for area in areas)):
            raise ProjectError("areas", i, "give each area a unique lowercase id and a name")
        _check_id("areas", i, row["id"])
        areas.append(row)
    return tuple(areas)


def validated_projects(raw: Any, areas=()) -> tuple[dict[str, Any], ...]:
    if raw is not None and not isinstance(raw, (list, tuple)):
        raise ProjectError("projects", None, "use a YAML list")
    projects, seen = [], set()
    for i, row in enumerate(raw or ()):
        if problem := _wrong(row):
            raise ProjectError("projects", i, problem)
        project = {key: tuple(v.strip() for v in value) if key in SELECTORS else " ".join(str(value).split())
                   for key, value in row.items()}
        _check_id("projects", i, project_id(project))
        if "area" in project and project["area"] not in {area["id"] for area in areas}:
            raise ProjectError("projects", i, "declare this area in work.areas")
        for key in ("id", "items", "sources", "repositories", "paths"):
            names = (project_id(project),) if key == "id" else project.get(key, ())
            for name in names:
                pair = key, name.lower() if key == "repositories" else name
                if pair in seen:
                    raise ProjectError("projects", i, f"remove the duplicate {key} entry {name!r}")
                seen.add(pair)
        projects.append(project)
    return tuple(projects)


def _conversation(name: str) -> str:
    """The id at the end of an address. An id and a title stay whole, because a title may have a slash too."""
    return name.rstrip("/").rsplit("/", 1)[-1] if "://" in name else name


def project_id(row: Mapping[str, Any]) -> str:
    return row["id"] if "id" in row else _conversation(row["conversation"])


def catalog(rows, contexts: Mapping[str, str]) -> list[dict[str, Any]]:
    if not rows:
        return [{"id": key, "name": name, "area": None, "short": None, "color": None, "figure": None}
                for key, name in contexts.items()]
    return [{"id": project_id(row), "name": row.get("name", project_id(row)),
             **{key: row.get(key) for key in ("area", "short", "color", "figure")}} for row in rows]


def project_for(rows, *, cited=(), items=(), source="", repository="", paths=(), context="", contexts=(), conversation="", title="", parents=()) -> str | None:
    """Resolve one object. Ties at the strongest level are deliberately unassigned, and what matches nothing follows its parents."""
    if cited:
        return cited[0] if len(set(cited)) == 1 else None
    contexts = set(contexts) if contexts else ({context} if context else set())
    if not rows:
        return next(iter(contexts)) if len(contexts) == 1 else None
    best, matches = (0, 0), set()
    for row in rows:
        if items and any(code in row.get("items", ()) for code in items) or source and source in row.get("sources", ()):
            rank = 5, 0
        elif repository and repository.lower() in (name.lower() for name in row.get("repositories", ())):
            rank = 4, 0
        elif paths and (depth := max((folder.count("/") + 1 for folder in row.get("paths", ())
                           if any(path == folder or path.startswith(folder + "/") for path in paths)), default=0)):
            rank = 3, depth
        elif contexts and not contexts.isdisjoint(row.get("contexts", ())):
            rank = 2, 0
        elif conversation and (any(_conversation(name) == conversation
                                   for name in (*row.get("conversations", ()), row.get("conversation", "")))
                               or title and row.get("conversation") and normalized(row["conversation"]) == normalized(title)):
            rank = 1, 0
        else:
            continue
        if rank > best:
            best, matches = rank, set()
        if rank == best:
            matches.add(project_id(row))
    if not matches and parents:
        (above, name), *rest = parents
        return project_for(rows, conversation=above, title=name, parents=rest)
    return next(iter(matches)) if len(matches) == 1 else None
