"""Typed page creation shared by the CLI and local operator.

There is only one creation writer: a contained, validated, no-clobber link.
"""
from __future__ import annotations

import os
import posixpath
import re
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import unquote

from wiki_core.config import WikiConfig, load_config
from wiki_core.frontmatter import FRONTMATTER_RE, parse_frontmatter, parse_frontmatter_flat_with_errors
from wiki_core.page_types import load_page_type_registry, validate_shape
from wiki_core.paths import local_path_regex
from wiki_core.templates import default_output_path, instantiate_template, resolve_template


def _safe_output_path(root: Path, memory_root: str, output: str, *, instructions: bool = False) -> tuple[str, Path]:
    text = str(output or "")
    pure = PurePosixPath(text)
    if (
        not text
        or "\\" in text
        or "\x00" in text
        or any(ord(character) < 32 for character in text)
        or pure.is_absolute()
        or pure.suffix != ".md"
        or any(part in {"", ".", ".."} for part in pure.parts)
        or pure.as_posix() != text
        or '.git' in pure.parts
    ):
        raise ValueError("output must be one canonical repo-relative Markdown path")
    if instructions and pure.name not in {'AGENTS.md', 'AGENTS.override.md'}:
        raise ValueError('context instructions must be named AGENTS.md or AGENTS.override.md')
    memory = PurePosixPath(str(memory_root or ""))
    if (
        not memory.parts
        or memory.is_absolute()
        or any(part in {"", ".", ".."} for part in memory.parts)
    ):
        raise ValueError("configured memory_root is unsafe")
    root_resolved = root.resolve()
    memory_path = root_resolved / memory
    candidate = root_resolved / pure
    current = root_resolved
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("output path contains a symlink")
    if not instructions:
        try:
            candidate.resolve(strict=False).relative_to(memory_path.resolve(strict=False))
        except ValueError as exc:
            raise ValueError("output must stay inside the configured memory_root") from exc
    else:
        from wiki_core.traversal import require_wiki_boundaries
        require_wiki_boundaries(root_resolved, files=(candidate,))
    return pure.as_posix(), candidate


def _render_errors(
    root: Path,
    output: str,
    text: str,
    shape: dict[str, Any],
    *,
    page_type: str,
    title: str,
    context: str,
    moc_parent: str | None = None,
) -> list[str]:
    flat, structural = parse_frontmatter_flat_with_errors(
        text,
        required_keys=tuple(shape.get("required_frontmatter") or ()),
    )
    structured, _body = parse_frontmatter(text)
    errors = [f"{output}: {error}" for error in structural]
    shape_values = dict(flat)
    object_fields = [
        str(field)
        for field, expected in (shape.get("field_types") or {}).items()
        if str(expected) == "object"
    ]
    structured_fields = [*object_fields, "action_state_history", "action_dialogue"] if page_type == "action" else object_fields
    for field in structured_fields:
        if field in structured:
            shape_values[field] = structured[field]
    for error in validate_shape(root, output, shape_values, text, shape):
        missing_present_field = next(
            (
                field
                for field in shape.get("required_frontmatter") or []
                if f"missing required shape field `{field}`" in error and field in flat
            ),
            None,
        )
        if missing_present_field is None:
            errors.append(error)
    for field, expected in (
        ("page_type", page_type),
        ("title", title),
        ("context", context),
    ):
        actual = flat.get(field)
        if (str(actual) if actual is not None else "") != expected:
            errors.append(f"{output}: rendered `{field}` does not match the request")
    if moc_parent is not None and (flat.get("moc_parent") != moc_parent or structured.get("moc_parent") != moc_parent):
        errors.append(f"{output}: rendered `moc_parent` does not match the request")
    return errors


def _atomic_create(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=".wiki-new-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            os.fchmod(handle.fileno(), 0o644)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path, follow_symlinks=False)
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        directory_fd = os.open(path.parent, directory_flags)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)



# A block of code, from line to line as the audit skips it, or a link in the forms that the audit follows.
# An image is not a link, but it may be what a link shows.
_LINK_RE = re.compile(
    r"^\s*(?:```|~~~)(?s:.*?)(?:^\s*(?:```|~~~)[^\n]*|\Z)"
    r"|(?<!!)\[(?P<label>(?:!\[[^\[\]]*\]\([^()]*\)|[^\[\]])+)\]"
    r"\((?P<open><?)(?P<path>(?:[^<>()#\n]|\([^()\n]*\))*?)"
    r"(?P<rest>(?:#(?:[^<>()\s]|\([^()\s]*\))*)?>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?)\)", re.MULTILINE
)


def _links_of_the_page(root: Path, config: WikiConfig, sources: tuple[str | None, ...], output: str, text: str) -> str:
    """The body with the links of its template, and of the overlay, written from the folder of the page.

    One to a file that this wiki does not have is only its words. A path in them starts with `./`: as it was, the audit
    would refuse the page on the day that the file exists. The header is not read: it has the title of the page.
    """
    folder = posixpath.dirname(output)
    local_path = local_path_regex(config)
    changed: list[tuple[str, str]] = []  # Each link of the template that is another one in the page, or only words.

    def target(start: str, path: str) -> str | None:
        found = posixpath.normpath(posixpath.join(start, path))
        if found.split("/")[0] == "..":
            return None
        # This page and its folders may not exist yet, and they will.
        return found if PurePosixPath(output).is_relative_to(unquote(found)) or (root / unquote(found)).exists() else None

    def rewrite(match: re.Match[str]) -> str:
        path = match["path"]
        if not path or re.match(r"[A-Za-z][\w+.-]*:|/", path) or target(folder, path):
            return match.group()
        found = next(filter(None, (target(posixpath.dirname(source), path) for source in sources if source)), None)
        if found is None:
            changed.append((match.group(), ""))
            # Words such as "data/hour" look like a path too, and no file will have that name.
            return "\0" + local_path.sub(lambda name: "./" + name[0] if "." in name[0] or name[0] in path else name[0],
                                         match["label"])
        link = f"[{match['label']}]({match['open']}{posixpath.relpath(found, folder or '.')}{match['rest']})"
        changed.append((match.group(), link))
        return "\0" + link

    def command(code: re.Match[str]) -> str:
        def shown(path: re.Match[str]) -> str:
            lost = any(path[0] in before and path[0] not in after for before, after in changed)
            return "./" + path[0] if lost else path[0]

        return local_path.sub(shown, code[0])

    header = FRONTMATTER_RE.match(text)
    start = header.end() if header else 0
    body = _LINK_RE.sub(rewrite, text[start:])
    # The audit accepts a path in a command when the same line has a link with that path. Here the line lost the link,
    # or the link from the folder of the page is too short to have the path.
    body = re.sub(r"[^\n]*\0[^\n]*", lambda line: re.sub(r"`[^`\n]+`", command, line[0]).replace("\0", ""), body)
    return text[:start] + body


def prepare_page(root: Path, page_type: str, title: str, context: str | None = None,
                 output: str | None = None, *, moc_parent: str | None = None) -> tuple[str, str]:
    if not isinstance(title, str) or not title.strip() or any(ord(c) < 32 for c in title):
        raise ValueError("rendered `title` does not match the single-line title contract")
    config = load_config(root)
    registry = load_page_type_registry(root)
    if registry is None:
        raise ValueError("wiki.page-types.yaml not found")
    resolved = resolve_template(root, config, registry, page_type)
    shape = registry.page_types[page_type]
    if moc_parent is not None:
        required = shape.get("required_frontmatter") or ()
        field_types = shape.get("field_types") or {}
        if "moc_parent" not in required and "moc_parent" not in field_types:
            raise ValueError("page type does not declare moc_parent")
        if (
            not isinstance(moc_parent, str)
            or not moc_parent.strip()
            or moc_parent.splitlines() != [moc_parent]
            or any(ord(c) < 32 or ord(c) == 127 for c in moc_parent)
        ):
            raise ValueError("moc_parent must be a non-empty, single-line page reference")
        moc_parent = moc_parent.strip()
        reference_path = PurePosixPath(moc_parent)
        if (
            reference_path.is_absolute()
            or ".." in reference_path.parts
            or "\\" in moc_parent
            or PureWindowsPath(moc_parent).drive
        ):
            raise ValueError("moc_parent must be a page ID or repo-relative Markdown path without traversal")
        from wiki_core.graph.page_graph import resolve_existing_page_reference

        if resolve_existing_page_reference(root, config, moc_parent) is None:
            raise ValueError("moc_parent must resolve to an existing page in the configured memory root")
    context = context or config.default_context
    text = instantiate_template(resolved, title=title, context=context, config=config, moc_parent=moc_parent)
    if page_type == "action":
        from datetime import date
        from wiki_core.action_transition import _parse_document, _render_document
        fm, body = _parse_document(text)
        if fm.get("created_at") == "YYYY-MM-DD":
            fm["created_at"] = date.today().isoformat()
        if fm.get("due_at") == "YYYY-MM-DD":
            fm.pop("due_at")
        if fm.get("owner_kind") == "unassigned" and not fm.get("owner_ref"):
            fm.pop("owner_ref", None)
        text = _render_document(fm, body)
    instructions = page_type == 'context_instructions'
    if instructions and not output:
        raise ValueError('context instructions require an explicit output path')
    output, _ = _safe_output_path(root, str(config.paths["memory_root"]),
                                output or default_output_path(registry, page_type, title),
                                instructions=instructions)
    text = _links_of_the_page(root, config, (resolved.template_path, resolved.overlay_path), output, text)
    errors = _render_errors(root, output, text, shape, page_type=page_type,
                           title=title, context=context, moc_parent=moc_parent)
    if errors:
        raise ValueError("; ".join(errors))
    return output, text


def create_page(root: Path, output: str, text: str) -> None:
    config = load_config(root)
    frontmatter, _ = parse_frontmatter(text)
    instructions = frontmatter.get('page_type') == 'context_instructions'
    _, path = _safe_output_path(root, str(config.paths["memory_root"]), output, instructions=instructions)
    path.parent.mkdir(parents=True, exist_ok=True)
    _, path = _safe_output_path(root, str(config.paths["memory_root"]), output, instructions=instructions)
    _atomic_create(path, text)


def create_action_page(root: Path, *, title: str, context: str,
                       next_action: str, body: str = "", owner_kind: str = "unassigned",
                       owner_ref: str = "") -> dict[str, Any]:
    """Create exactly one action, without a second task store or execution."""
    from wiki_core.action_transition import (
        ActionTransitionError, _assert_no_secrets, _parse_document, _render_document,
        _sha256_text, validate_page_edit,
    )
    config = load_config(root)
    edit = validate_page_edit(dict(title=title, body=body,
                                  owner_kind=owner_kind, owner_ref=owner_ref))
    if not isinstance(context, str) or context not in {config.default_context, *config.contexts}:
        raise ActionTransitionError("invalid_context")
    if not isinstance(next_action, str) or not next_action.strip() or len(next_action) > 2000:
        raise ActionTransitionError("invalid_next_action")
    output, text = prepare_page(root, "action", edit["title"], context)
    fm, _ = _parse_document(text)
    if fm.get("action_state") != "open" or fm.get("action_state_history") not in (None, []) or fm.get("action_dialogue") not in (None, []):
        raise ActionTransitionError("invalid_action_template")
    fm.update({key: value for key, value in edit.items() if key != "body"})
    if fm.get("owner_kind") == "unassigned":
        fm.pop("owner_ref", None)
    fm["next_action"] = next_action.strip()
    fm["attention_basis"] = "Created in the wiki board."
    # A new task starts open and unexecuted. Template provenance/relations stay.
    text = _render_document(fm, edit["body"])
    registry = load_page_type_registry(root)
    errors = _render_errors(root, output, text, registry.page_types["action"],
                           page_type="action", title=edit["title"], context=context)
    if errors:
        raise ActionTransitionError("invalid_action_template")
    _assert_no_secrets(text)
    try:
        create_page(root, output, text)
    except FileExistsError as exc:
        raise ActionTransitionError("action_already_exists") from exc
    return {"ok": True, "page_id": fm["page_id"], "page_ref": output,
            "after_sha256": _sha256_text(text), "created": True}
