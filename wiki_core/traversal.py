"""Local wiki traversal without crossing a nested Git repository.

A wiki node is still visited; a child directory with its own .git file or
folder is a separate repository, regardless of the parent's ignore rules.
The selected traversal root itself may be a repository root. Symlinked files
and directories are never followed. This controls discovery, not permissions.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

PROTECTED_ARTIFACT_COMPONENT = '.wiki-viva-protected'

# Folders one run already checked, by wiki root and folder: where the folder is,
# or None when the way to it crosses a symlink or another repository.
_checked_folders: ContextVar[dict[tuple[str, str], Path | None] | None] = ContextVar(
    'wiki_checked_folders', default=None)


@contextmanager
def nested_git_boundary_cache() -> Iterator[None]:
    """Check the folders above selected paths once within this call's context.

    An audit asks about every page in most of its checks, and each question used
    to inspect all folders above the page again. Whether the selected path is
    itself a symlink is still read every time. A folder that becomes another
    repository during the run is noticed by the next run. Nested scopes share
    the memory, leaving the outer one discards it, and without a scope nothing
    is remembered.
    """
    if _checked_folders.get() is not None:
        yield
        return
    token = _checked_folders.set({})
    try:
        yield
    finally:
        _checked_folders.reset(token)


def is_protected_artifact(path: Path) -> bool:
    """Reserved application route; the name itself does not grant access."""
    return any(part.casefold() == PROTECTED_ARTIFACT_COMPONENT for part in Path(path).parts)


def is_in_nested_git(path: Path, *, wiki_root: Path) -> bool:
    """Check a selected path without crossing a nested Git or symlink boundary."""
    path, wiki_root = Path(path), Path(wiki_root)
    checked = _checked_folders.get()
    key = None
    # Relative paths depend on the working directory; `..` is refused below.
    if checked is not None and path.is_absolute() and wiki_root.is_absolute() and path.name != '..':
        folder, name = os.path.split(path)
        key = (str(wiki_root), folder)
        if key in checked:
            return checked[key] is None or (checked[key] / name).is_symlink()
    try:
        relative = path.absolute().relative_to(wiki_root.absolute())
    except ValueError:
        raise ValueError('discovery path outside wiki root') from None
    if '..' in relative.parts:
        raise ValueError('unsafe discovery path')
    if not relative.parts:
        return False
    current = wiki_root.resolve()
    for part in relative.parts[:-1]:
        current /= part
        if current.is_symlink() or os.path.lexists(current / '.git'):
            current = None
            break
    if key is not None:
        checked[key] = current
    return current is None or (current / relative.name).is_symlink()


def require_wiki_boundaries(wiki_root: Path, *, directories=(), files=(), allow_protected: bool = False) -> None:
    """Reject selected paths across a nested repository or symlink before use."""
    root = Path(wiki_root)
    absolute_root, resolved_root = root.absolute(), root.resolve()
    def selected(path):
        if is_protected_artifact(path) and not allow_protected:
            raise ValueError('protected_artifact_requires_bound_dispatch')
        try:
            relative = Path(path).absolute().relative_to(absolute_root)
        except ValueError:
            raise ValueError('derived_path_crosses_repository_boundary') from None
        if '..' in relative.parts:
            raise ValueError('derived_path_crosses_repository_boundary')
        return resolved_root / relative
    for directory in directories:
        if is_in_nested_git(selected(Path(directory) / '_wiki_boundary_'), wiki_root=resolved_root):
            raise ValueError('derived_path_crosses_repository_boundary')
    for path in files:
        if is_in_nested_git(selected(path), wiki_root=resolved_root):
            raise ValueError('derived_path_crosses_repository_boundary')
def require_wiki_path(root: Path, relative: str) -> Path:
    """Select a local path without crossing symlinks or a nested Git root.

    The supplied root is trusted and may itself be relative. This does not
    authorize access or protect against a concurrent filesystem replacement.
    """
    from wiki_core.context_policy import safe_path
    relative = safe_path(relative, allow_root=True)
    if is_protected_artifact(Path(relative)):
        raise ValueError('protected_artifact_requires_bound_dispatch')
    current = Path(root).resolve(strict=True)
    if not current.is_dir():
        raise ValueError('wiki root unavailable')
    if relative == '.':
        return current
    from wiki_core.repository_reader import canonical_path
    canonical_path(relative)
    selected = current / relative
    require_wiki_boundaries(current, directories=(selected,))
    return selected


def reject_nested_git(base: Path, *, include_hidden: bool = True) -> None:
    """Fail a selected directory collection if it contains another repo.

    Selection of the repository root itself remains possible. Failure avoids
    presenting a silently truncated directory capture as complete.
    """
    def fail(error: OSError) -> None:
        raise error
    for directory, subdirs, files in os.walk(base, followlinks=False, onerror=fail):
        current = Path(directory)
        for name in subdirs:
            if name == '.git' or (not include_hidden and name.startswith('.')):
                continue
            path = current / name
            if path.is_symlink():
                raise ValueError('source_directory_symlink: select regular source files')
            if os.path.lexists(path / '.git'):
                raise ValueError('source_directory_nested_repository: select repository explicitly')
        subdirs[:] = [name for name in subdirs if name != '.git' and (include_hidden or not name.startswith('.'))]
        if any((current / name).is_symlink() for name in files if include_hidden or not name.startswith('.')):
            raise ValueError('source_directory_symlink: select regular source files')


def wiki_files(base: Path, *, wiki_root: Path | None = None, suffix: str | None = None,
               max_entries: int | None = None) -> list[Path]:
    """Return regular files under base, pruning nested Git roots.

    If ``wiki_root`` is supplied, check every component between that root and
    base too, so selecting a subdirectory inside a clone does not bypass the
    boundary. A separately selected repository can be traversed as its own root.
    """
    base = Path(base)
    if is_protected_artifact(base):
        return []
    if wiki_root is None and '..' in base.parts:
        return []
    if wiki_root is not None:
        root = Path(wiki_root).absolute()
        try:
            relative = base.absolute().relative_to(root)
        except ValueError:
            return []
        if '..' in relative.parts:
            return []
        current = Path(wiki_root).resolve()
        for name in relative.parts:
            current /= name
            if current.is_symlink() or os.path.lexists(current / '.git'):
                return []
    if base.is_symlink() or not base.is_dir():
        return []
    def fail(error: OSError) -> None:
        raise error
    result: list[Path] = []
    seen_entries = 0
    for directory, subdirs, files in os.walk(base, followlinks=False, onerror=fail):
        seen_entries += len(subdirs) + len(files)
        if max_entries is not None and seen_entries > max_entries:
            raise ValueError('wiki traversal entry limit exceeded')
        current = Path(directory)
        subdirs[:] = sorted(name for name in subdirs
                           if name != '.git'
                           and name.casefold() != PROTECTED_ARTIFACT_COMPONENT
                           and not (current / name).is_symlink()
                           and not os.path.lexists(current / name / '.git'))
        for name in sorted(files):
            path = current / name
            if name != '.git' and (suffix is None or name.endswith(suffix)) and not path.is_symlink() and path.is_file():
                result.append(path)
    return sorted(result)


def wiki_markdown_files(base: Path, *, wiki_root: Path | None = None) -> list[Path]:
    return wiki_files(base, wiki_root=wiki_root, suffix='.md')
