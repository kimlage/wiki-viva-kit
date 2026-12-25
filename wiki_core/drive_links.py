"""Drive-aware links for NON-VERSIONED artifacts (project-wide rule).

A local link to a gitignored file may break on GitHub. The manifest
data/drive_artifacts_manifest.json can record existing filename -> view_url
entries, which this helper resolves during page generation. Availability and
authorization of an existing link must be verified independently. Publication
through scripts/wiki_drive_publish.py requires authorization for the files and
destination, with privacy and secret safeguards. Dry-run does not verify Drive.

The two functions for a page take ``root``, the folder of the wiki. A caller may
leave it out only in a wiki with a copy of the kit, where it is the folder of
this code.
"""

from __future__ import annotations

import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "data/drive_artifacts_manifest.json"


@lru_cache(maxsize=None)
def _manifest_files(root: Path) -> dict[str, dict[str, str]]:
    manifest = root / MANIFEST
    if not manifest.exists():
        return {}
    try:
        return dict(json.loads(manifest.read_text(encoding="utf-8")).get("files", {}))
    except (json.JSONDecodeError, OSError):
        return {}


@lru_cache(maxsize=None)
def _tracked_set(root: Path) -> frozenset[str]:
    try:
        # -z: NUL-separated RAW paths. Newline splitting breaks on paths with
        # spaces/accents (git quotes non-ASCII paths unless core.quotePath=false).
        out = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
    except (subprocess.CalledProcessError, OSError):
        return frozenset()
    return frozenset(part.decode("utf-8") for part in out.split(b"\0") if part)


def invalidate_caches() -> None:
    """Clears both lru_caches (manifest + git tracked set).

    Call after publishing to Drive or mutating the git index in-process so the
    next link resolution sees fresh data.
    """
    _manifest_files.cache_clear()
    _tracked_set.cache_clear()


def _wiki(root: Path | None) -> Path:
    """The folder of the wiki. The one of an installed kit is not a wiki, and every link would come out as not published."""
    if root is None and not (ROOT / "wiki.config.yaml").is_file():
        raise ValueError("this kit is not inside a wiki: say the folder of the wiki with root=")
    return Path(root or ROOT)


def drive_view_url(path: Path, *, root: Path | None = None) -> str | None:
    """Drive view_url for ``path``, if published in the manifest; otherwise None."""
    entry = _manifest_files(_wiki(root)).get(Path(path).name)
    return (entry or {}).get("view_url") or None


def drive_aware_md_link(path: Path, base_dir: Path, label: str | None = None, *, root: Path | None = None) -> str:
    """Markdown link for ``path``: Drive if non-versioned and published.

    - File NOT tracked in git (e.g.: data/derived/**) + published on Drive
      -> Drive link (stable on GitHub).
    - Otherwise -> local relative link (the wiki's default behavior).
    """
    path, root = Path(path), _wiki(root)
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        rel = path.name
    if rel not in _tracked_set(root):
        url = drive_view_url(path, root=root)
        if url:
            return f"[{label or path.name + ' (Drive)'}]({url})"
    href = os.path.relpath(path, base_dir).replace(os.sep, "/")
    return f"[{label or rel}]({href})"
