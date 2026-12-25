from __future__ import annotations

from pathlib import Path
from typing import Any

from wiki_core.traversal import require_wiki_boundaries, wiki_markdown_files
from wiki_core.config import WikiConfig
from wiki_core.frontmatter import list_values as _list_values
from wiki_core.frontmatter import parse_frontmatter as parse_yaml_frontmatter
from wiki_core.frontmatter import parse_frontmatter_flat as parse_frontmatter
from wiki_core.frontmatter import split_frontmatter
from wiki_core.paths import WikiPaths

# What a `config_ref` may name. One page may hold a source and its rules: the
# reference of the source is then its own path, or that of another source whose
# rules it shares.
CONFIG_PAGE_TYPES = ("source_config", "source")


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def _repo_path(root: Path, source: str, reads=None) -> Path | None:
    path = Path(source)
    if not path.is_absolute():
        path = root / source
    if reads is not None:
        try:
            relative = path.relative_to(root)
        except ValueError:
            raise RuntimeError('selected path unavailable') from None
        from wiki_core.context_policy import safe_path
        try:
            if safe_path(relative.as_posix()) != relative.as_posix():
                raise ValueError('noncanonical')
        except ValueError:
            raise RuntimeError('selected path unavailable') from None
        return path
    try:
        require_wiki_boundaries(root, files=(path,))
    except ValueError:
        return None
    return path


def config_ref_path(root: Path, source: Path) -> Path | None:
    """The page that the ``config_ref`` of a source page names, or None without a usable one.

    YAML reads the value, because the flat parser keeps the comment that may follow
    it on its line. A header that YAML cannot read still has its flat value.
    """
    try:
        values = parse_yaml_frontmatter(source)[0]
    except ValueError:  # Such as a date that does not exist, in another field.
        values = {}
    ref = str((values or parse_frontmatter(source)).get("config_ref") or "").strip()
    return _repo_path(root, ref) if ref else None


def _read_config_page(path: Path, paths: WikiPaths, reads=None) -> dict[str, Any] | None:
    """The rules of a page that a ``config_ref`` names: a configuration page, or a source that holds them."""
    if not (path.is_file() if reads is None else reads.is_file(path)):
        return None
    values = parse_frontmatter(path if reads is None else reads.read_text(path, errors='replace'))
    if values.get("page_type") not in CONFIG_PAGE_TYPES:
        return None
    return {
        "path": paths.rel(path),
        "page_id": str(values.get("page_id") or ""),
        "perspectives_required": _list_values(values.get("perspectives_required")),
        "perspectives_optional": _list_values(values.get("perspectives_optional")),
        "perspectives_skip_with_reason": _list_values(values.get("perspectives_skip_with_reason")),
        "input_channel_ref": str(values.get("input_channel_ref") or "").strip(),
        "process_refs": _list_values(values.get("process_refs")),
        "target_pages": _list_values(values.get("target_pages")),
        "quadrants": _list_values(values.get("quadrants")),
    }


def find_source_config(root: Path, config: WikiConfig, source: str, *, reads=None) -> dict[str, Any] | None:
    """Return the page with the rules that govern a repo-local source page.

    The preferred link is `config_ref` on the source page. It names the source
    itself when one page holds both, or a source_config page. The fallback scans
    the source's own configured sources directory's `config` subtree for a
    source_config page with a matching `source_refs` entry, then the legacy
    global config. It never scans unrelated contexts. Raw files and URLs have no
    source page identity.
    """

    paths = WikiPaths(root, config)
    source_path = _repo_path(root, source, reads)
    if (source_path is None or not (source_path.exists() if reads is None else reads.exists(source_path))
            or source_path.suffix.lower() != ".md"):
        return None

    source_text = source_path if reads is None else reads.read_text(source_path, errors='replace')
    values = parse_frontmatter(source_text)
    if reads is not None:
        # The flat parser conflates an empty scalar and an empty sequence.
        # Preserve the optional empty scalar while rejecting non-text refs;
        # use the already-admitted bytes and never reread the source path.
        typed_values, _ = split_frontmatter(source_text)
        typed_ref = (typed_values or {}).get('config_ref')
        if typed_ref is not None and not isinstance(typed_ref, str):
            raise RuntimeError('explicit source configuration invalid')
        typed_ref = (typed_ref or '').strip()
    source_keys = {key for key in (str(values.get("page_id") or ""), paths.rel(source_path)) if key}

    config_path = (config_ref_path(root, source_path) if reads is None
                   else _repo_path(root, typed_ref, reads) if typed_ref else None)
    if config_path is not None:
        direct = _read_config_page(config_path, paths, reads)
        if direct is not None:
            return direct
        if reads is not None:
            # The guarded caller cannot call an explicit unavailable or invalid
            # input complete merely because a different fallback exists.
            raise RuntimeError('explicit source configuration unavailable')

    local_root = paths.collection_root(source_path, "sources_dirname")
    config_dirs = list(dict.fromkeys(base / "config" for base in (local_root, paths.sources_dir) if base is not None))
    for config_dir in config_dirs:
        if not (config_dir.exists() if reads is None else reads.exists(config_dir)):
            continue
        candidates = (wiki_markdown_files(config_dir, wiki_root=root) if reads is None
                      else reads.markdown(config_dir, root))
        for path in candidates:
            values = parse_frontmatter(path if reads is None else reads.read_text(path, errors='replace'))
            if values.get("page_type") != "source_config":
                continue
            if source_keys & set(_list_values(values.get("source_refs"))):
                return _read_config_page(path, paths, reads)
    return None


def merge_perspectives(
    source_config: dict[str, Any] | None,
    *,
    required: list[str],
    optional: list[str],
    root_required: list[str] | None = None,
    root_optional: list[str] | None = None,
    channel_required: list[str] | None = None,
    channel_optional: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    root_required = root_required or []
    root_optional = root_optional or []
    channel_required = channel_required or []
    channel_optional = channel_optional or []
    skipped = set(source_config.get("perspectives_skip_with_reason") or []) if source_config else set()
    from wiki_core.quadrants import DEFAULT_QUADRANT_MAP
    protected = {item for ids in DEFAULT_QUADRANT_MAP.values() for item in ids} & set(root_required)
    merged_required = _dedupe(
        [
            item
            for item in (
                list(root_required)
                + list(channel_required)
                + list(source_config.get("perspectives_required") or [] if source_config else [])
                + list(required)
            )
            if item not in skipped or item in protected
        ]
    )
    merged_optional = _dedupe(
        [
            value
            for value in (
                list(root_optional)
                + list(channel_optional)
                + list(source_config.get("perspectives_optional") or [] if source_config else [])
                + list(optional)
            )
            if value not in set(merged_required) and value not in skipped
        ]
    )
    return merged_required, merged_optional
