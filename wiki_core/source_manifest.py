from __future__ import annotations

import datetime as dt
import hashlib
import json
import mimetypes
import os
import stat
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from .extractors.text import DECODED_AS
from .ids import sha256_file, slugify
from .traversal import reject_nested_git


def classify_source(source: str) -> str:
    parsed = urlparse(source)
    if parsed.scheme in {"http", "https"}:
        return "url"
    suffix = Path(source).suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix in {".md", ".markdown", ".txt"}:
        return "markdown"
    if suffix in {".csv", ".tsv"}:
        return "table"
    if suffix in {".xlsx", ".xls"}:
        return "spreadsheet"
    if suffix in {".docx", ".doc"}:
        return "document"
    if suffix in {".eml", ".mbox"}:
        return "email"
    return "file"


def source_origin(source: str, root: Path | None = None) -> dict[str, str]:
    """Identify a locator, not an authenticated account or its permissions."""
    parsed = urlparse(source)
    if parsed.scheme in {"http", "https"}:
        identity = {"kind": "url", "locator": source}
    else:
        path = Path(source).expanduser().resolve()
        if root is not None and path.is_relative_to(root.resolve()):
            identity = {"kind": "repository_path", "locator": path.relative_to(root.resolve()).as_posix()}
        else:
            identity = {"kind": "file_uri", "locator": path.as_uri()}
    raw = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return {**identity, "id": hashlib.sha256(raw.encode("utf-8")).hexdigest()}


def source_id_for(source: str, digest: str | None, *, root: Path | None = None) -> str:
    parsed = urlparse(source)
    name = Path(parsed.path).name or parsed.netloc or "source"
    origin = source_origin(source, root)["id"]
    version = digest[:16] if digest else "unobserved"
    return f"source-v2-{origin}-{slugify(name)[:48]}-{version}"


def sha256_directory_listing(path: Path) -> tuple[str, int]:
    """Hash visible regular-file paths and bytes, independent of checkout times.

    This is a content identity, not just a size inventory. Unreadable entries
    and symbolic links cannot silently become a complete capture of a folder.
    Dotfiles/directories remain excluded by the existing collection contract.
    """
    reject_nested_git(path, include_hidden=False)
    entries: list[str] = []
    def propagate(error: OSError) -> None:
        raise error
    for directory, directories, files in os.walk(path, onerror=propagate, followlinks=False):
        directories[:] = sorted(name for name in directories if not name.startswith("."))
        for name in [*directories, *files]:
            if not name.startswith(".") and (Path(directory) / name).is_symlink():
                raise ValueError("source_directory_symlink: select regular source files")
        for name in sorted(files):
            if name.startswith("."):
                continue
            child = Path(directory) / name
            if not stat.S_ISREG(child.stat().st_mode):
                continue
            rel = child.relative_to(path).as_posix()
            entries.append(json.dumps(["file", rel, sha256_file(child)], ensure_ascii=False))
    entries.sort()
    payload = "\n".join(entries)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest(), len(entries)


def build_manifest(source: str, context: str, *, root: Path | None = None) -> dict[str, object]:
    parsed = urlparse(source)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    source_type = classify_source(source)
    manifest: dict[str, object] = {
        "schema_version": "wiki_source_manifest.v1",
        "source_uri": source,
        "source_origin": source_origin(source, root),
        "source_type": source_type,
        "context": context,
        "captured_at": now,
        "risk_level": "medium" if source_type in {"pdf", "spreadsheet", "document", "email"} else "low",
        "visibility_initial": "private_self",
        "privacy_policy": "extract_private_operational_context_without_access_secrets",
    }
    if parsed.scheme in {"http", "https"}:
        manifest.update(
            {
                "source_id": source_id_for(source, None, root=root),
                "exists": None,
                "hash_sha256": None,
                "size_bytes": None,
                "mime_type": None,
            }
        )
        return manifest

    path = Path(source).expanduser()
    manifest["absolute_path"] = str(path.resolve()) if path.exists() else str(path)
    manifest["exists"] = path.exists()
    manifest["mime_type"] = mimetypes.guess_type(str(path))[0]
    if path.exists():
        stat = path.stat()
        if path.is_dir():
            digest, entry_count = sha256_directory_listing(path)
        else:
            digest = sha256_file(path)
            entry_count = None
        manifest.update(
            {
                "source_id": source_id_for(source, digest, root=root),
                "hash_sha256": digest,
                "size_bytes": stat.st_size,
                "modified_at": dt.datetime.fromtimestamp(stat.st_mtime).replace(microsecond=0).isoformat(),
            }
        )
        if entry_count is not None:
            manifest["entry_count"] = entry_count
    else:
        manifest.update({"source_id": source_id_for(source, None, root=root), "hash_sha256": None, "size_bytes": None})
    return manifest


def write_manifest(manifest: dict[str, object], directory: Path, *, preserve_existing: bool = False) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{manifest['source_id']}.json"
    write_source_artifact(path, manifest, preserve_existing=preserve_existing)
    return path


def extraction_complete(warnings) -> bool:
    """A text read in another encoding is whole. Any other warning means that some is missing."""
    return all(str(warning).startswith(DECODED_AS) for warning in warnings)


def chunk_document(manifest: dict, chunks: list[dict], *, warnings=()) -> dict:
    """The pipeline and extraction CLI persist the same origin/version evidence."""
    return dict(schema_version="wiki_chunks.v1", source_id=manifest["source_id"],
                source_hash_sha256=manifest.get("hash_sha256"),
                source_origin_id=manifest["source_origin"]["id"],
                observed_at=manifest["captured_at"], extraction_complete=extraction_complete(warnings), chunks=chunks)


def require_capture_not_regressed(path: Path, payload: dict) -> None:
    """An unsuccessful retry must not destroy a complete capture of these bytes."""
    if (payload.get("schema_version") != "wiki_chunks.v1"
            or payload.get("extraction_complete") is True or not path.exists()):
        return
    previous = json.loads(path.read_text(encoding="utf-8"))
    if (isinstance(previous, dict) and previous.get("extraction_complete") is True
            and previous.get("schema_version") == "wiki_chunks.v1"
            and isinstance(previous.get("chunks"), list)
            and all(previous.get(key) == payload.get(key) for key in
                    ("source_id", "source_hash_sha256", "source_origin_id"))):
        raise ValueError("source_capture_incomplete: complete capture retained; retry extraction")


def reusable_capture(paths, manifest: dict, extracted, chunks: list[dict], warnings: list[str], *, max_bytes: int) -> bool:
    """Reuse only a complete matching capture, preserving divergent or partial work."""
    from wiki_core.validation import strict_json_loads
    from wiki_core.traversal import require_wiki_path
    from wiki_core.llm.context_pass import ContextRequestBlocked

    def differs(what: str) -> ValueError:
        return ContextRequestBlocked('source_capture_differs', f'{what}: this source was captured before and was read in another way, '
                                     'maybe by another version. Nothing was changed.')

    source_id = manifest['source_id']
    files = [paths.source_manifests / f'{source_id}.json', paths.source_text / f'{source_id}.json',
             paths.chunks / f'{source_id}.json']
    for path in files:
        require_wiki_path(paths.root, path.relative_to(paths.root).as_posix())
    present = [path.exists() for path in files]
    if not any(present):
        return False
    if extracted is not None and not extraction_complete(warnings):
        raise ContextRequestBlocked('source_reading_incomplete', 'This time the source could not be read whole. '
                                    'The capture that was there is kept. Nothing was changed.')
    if not all(present) or extracted is None:
        raise differs('existing source capture is incomplete')
    values = []
    for path in files:
        if not path.is_file() or path.stat().st_size > max_bytes:
            raise ValueError('existing source capture unavailable')
        with path.open('rb') as stream:
            content = stream.read(max_bytes + 1)
        if len(content) > max_bytes:
            raise ValueError('existing source capture unavailable')
        values.append(strict_json_loads(content.decode('utf-8')))
    old_manifest, old_text, old_chunks = values
    expected_chunks = chunk_document(manifest, chunks, warnings=warnings)
    if (not all(isinstance(item, dict) for item in values)
            or any(old_manifest.get(key) != manifest.get(key) for key in
                   ('schema_version', 'source_id', 'source_origin', 'source_type', 'hash_sha256'))
            or any(old_chunks.get(key) != expected_chunks.get(key) for key in
                   ('schema_version', 'source_id', 'source_hash_sha256', 'source_origin_id', 'extraction_complete', 'chunks'))
            or old_text.get('schema_version') != 'wiki_extracted_text.v1'
            or old_text.get('source_id') != source_id or old_text.get('source_type') != manifest.get('source_type')
            or old_text.get('warnings') != warnings or old_text.get('units') != extracted.units
            or old_text.get('text_characters') != len(extracted.text)):
        raise differs('existing source capture differs')
    return True


def resolve_source_manifest(manifest: dict, manifests: Path, chunks: Path, *, root: Path) -> dict:
    """Resolve old captures without changing their IDs or guessing from a basename.

    New captures take precedence. A legacy filename only locates a candidate;
    its manifest must independently prove the exact origin and content digest.
    This does not transfer context-read results to a different source identity.
    """
    source_id = str(manifest["source_id"])
    if (chunks / f"{source_id}.json").exists():
        return manifest
    source = str(manifest["source_uri"])
    parsed = urlparse(source)
    name = Path(parsed.path).name or parsed.netloc or "source"
    digest = manifest.get("hash_sha256")
    short = str(digest)[:12] if digest else hashlib.sha256(source.encode()).hexdigest()[:12]
    legacy_id = f"source-{slugify(name)}-{short}"
    candidate = manifests / f"{legacy_id}.json"
    if not candidate.exists() and not (chunks / f"{legacy_id}.json").exists():
        return manifest
    try:
        if candidate.is_symlink():
            raise ValueError("symbolic manifest")
        old = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("source_legacy_origin_unverified: restore the original manifest") from exc
    if (not isinstance(old, dict) or old.get("schema_version") != "wiki_source_manifest.v1"
            or old.get("source_id") != legacy_id or old.get("hash_sha256") != digest):
        raise ValueError("source_legacy_identity_conflict: manifest does not match this source")
    locators = [old[k] for k in ("source_uri", "absolute_path") if old.get(k)]
    if not locators or any(not isinstance(value, str) for value in locators):
        raise ValueError("source_legacy_origin_unverified: manifest has no source locator")
    for value in locators:
        if urlparse(value).scheme not in {"http", "https"} and not Path(value).is_absolute():
            value = str(root / value)
        if source_origin(value, root) != manifest["source_origin"]:
            raise ValueError("source_legacy_origin_conflict: matching name and bytes do not prove origin")
    return {**manifest, "source_id": legacy_id, "identity_resolution": "verified_legacy_manifest"}


def write_source_artifact(path: Path, payload: dict, *, preserve_existing: bool = False) -> None:
    """Publish one complete derived JSON; readers never see a truncated write."""
    require_capture_not_regressed(path, payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".source-", suffix=".tmp", delete=False) as out:
            temporary = Path(out.name)
            out.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            out.flush()
            os.fsync(out.fileno())
        if preserve_existing:
            os.link(temporary, path, follow_symlinks=False)
        else:
            os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
