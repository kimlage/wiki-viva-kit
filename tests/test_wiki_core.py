"""Offline, deterministic tests for the wiki_core living-wiki kit.

No network, no writes outside tmp_path. These tests exercise the real public
APIs of wiki_core (ids, llm cache/context_pass, index, extractors, source
manifest) using only signatures verified against the source.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wiki_core.extractors.text import extract_source
from wiki_core.ids import sha256_text, slugify
from wiki_core.index.sqlite import build_index, sanitize_fts_query, search
from wiki_core.llm.cache import cache_key
from wiki_core.llm.context_pass import (
    DEFAULT_QUADRANTS,
    RESULT_REQUIRED_KEYS,
    build_context_request,
    read_result,
    source_pending,
    validate_result,
    write_result,
)
from wiki_core.source_manifest import build_manifest


# ---------------------------------------------------------------------------
# ids + cache_key
# ---------------------------------------------------------------------------


def test_cache_key_deterministic_and_stable():
    args = ("chunkhash", "v1", "schema.v2", "deep_context")
    first = cache_key(*args)
    second = cache_key(*args)
    assert first == second
    # A sha256 hex digest is 64 lowercase hex chars.
    assert len(first) == 64
    assert all(c in "0123456789abcdef" for c in first)


def test_cache_key_changes_with_any_input():
    # No longer includes the source hash (finding 4): identical chunks dedupe.
    base = cache_key("chunkhash", "v1", "schema.v2", "deep_context")
    variants = [
        cache_key("OTHER", "v1", "schema.v2", "deep_context"),
        cache_key("chunkhash", "v2", "schema.v2", "deep_context"),
        cache_key("chunkhash", "v1", "OTHER", "deep_context"),
        cache_key("chunkhash", "v1", "schema.v2", "OTHER"),
    ]
    for variant in variants:
        assert variant != base
    # All variants are distinct from one another too.
    assert len(set(variants)) == len(variants)


def test_cache_key_independent_of_source():
    # Same chunk_hash -> same key, regardless of source (dedup).
    a = cache_key("samechunk", "v1", "schema.v2", "deep_context")
    b = cache_key("samechunk", "v1", "schema.v2", "deep_context")
    assert a == b


def test_sha256_text_deterministic():
    assert sha256_text("alpha beta") == sha256_text("alpha beta")
    assert sha256_text("a") != sha256_text("b")
    assert len(sha256_text("anything")) == 64


def test_slugify_normalizes():
    assert slugify("Custo / Receita 2026") == "custo-receita-2026"
    assert slugify("  Hello   World  ") == "hello-world"
    # Falls back to a stable default when nothing usable remains.
    assert slugify("///") == "item"
    assert slugify("") == "item"


# ---------------------------------------------------------------------------
# sanitize_fts_query
# ---------------------------------------------------------------------------


def test_sanitize_fts_query_slash_does_not_raise_and_quotes_term():
    out = sanitize_fts_query("alpha/beta")
    # Single token (no spaces) -> one quoted term, slash kept inside the quotes.
    assert out == '"alpha/beta"'


def test_sanitize_fts_query_splits_on_spaces():
    out = sanitize_fts_query("custo - receita")
    assert out == '"custo" "-" "receita"'
    # Three distinct quoted terms.
    assert out.count('"') == 6


def test_sanitize_fts_query_empty():
    assert sanitize_fts_query("") == ""
    assert sanitize_fts_query("    ") == ""


# ---------------------------------------------------------------------------
# index: build + search
# ---------------------------------------------------------------------------


def _write_chunks_json(chunks_dir: Path) -> None:
    chunks_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "source_id": "source-fixture-abc123",
        "chunks": [
            {
                "chunk_id": "chunk-0001",
                "source_id": "source-fixture-abc123",
                "ordinal": 0,
                "hash_sha256": sha256_text("orcamento mensal agregador"),
                "token_estimate": 7,
                "text": "Monthly budget review and reconciliation notes",
            },
            {
                "chunk_id": "chunk-0002",
                "source_id": "source-fixture-abc123",
                "ordinal": 1,
                "hash_sha256": sha256_text("receita salario investimentos"),
                "token_estimate": 5,
                "text": "Receita de salario e investimentos do periodo.",
            },
        ],
    }
    (chunks_dir / "fixture.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def test_build_index_and_search_returns_correct_chunk(tmp_path):
    chunks_dir = tmp_path / "chunks"
    db_path = tmp_path / "index.sqlite"
    _write_chunks_json(chunks_dir)

    stats = build_index(chunks_dir, db_path)
    assert stats == {"sources_indexed": 1, "chunks_indexed": 2}
    assert db_path.exists()

    results = search(db_path, "salario")
    assert len(results) == 1
    assert results[0]["chunk_id"] == "chunk-0002"
    assert "salario" in results[0]["text"].lower()


def test_search_with_slash_does_not_raise(tmp_path):
    chunks_dir = tmp_path / "chunks"
    db_path = tmp_path / "index.sqlite"
    _write_chunks_json(chunks_dir)
    build_index(chunks_dir, db_path)

    # A '/' in the query must not raise sqlite3.OperationalError; it is sanitized.
    results = search(db_path, "alpha/beta")
    assert isinstance(results, list)

    # Empty query and missing index both return [] without raising.
    assert search(db_path, "") == []
    assert search(tmp_path / "does-not-exist.sqlite", "salario") == []


def test_detailed_search_distinguishes_index_state_without_writing(tmp_path, monkeypatch):
    import sqlite3
    from wiki_core.index import sqlite as index
    missing = tmp_path / "absent" / "wiki.sqlite"
    assert index.search_detailed(missing, "budget")["status"] == "index_missing"
    assert not missing.parent.exists()
    invalid = tmp_path / "invalid.sqlite"
    invalid.write_bytes(b"not sqlite")
    assert index.search_detailed(invalid, "budget")["status"] == "index_error"
    empty_schema = tmp_path / "empty.sqlite"
    sqlite3.connect(empty_schema).close()
    assert index.search_detailed(empty_schema, "budget")["status"] == "index_error"
    chunks = tmp_path / "chunks"
    _write_chunks_json(chunks)
    db = tmp_path / "wiki.sqlite"
    build_index(chunks, db)
    before = db.read_bytes()
    monkeypatch.setattr(index, "_connect", lambda *a: pytest.fail("lookup invoked writer"))
    assert index.search_detailed(db, "unmatched")["status"] == "no_matches"
    assert index.search_detailed(db, " ")["status"] == "invalid_query"
    assert index.search_detailed(db, "budget", limit=0)["status"] == "invalid_query"
    found = index.search_detailed(db, "salario")
    assert found["status"] == "ok" and found["hits"][0]["hash_sha256"]
    assert index.search_detailed(db, "alpha/beta")["status"] == "no_matches"
    assert db.read_bytes() == before


def test_find_filters_context_before_limit_and_reports_provenance_gaps(tmp_path):
    from wiki_core.config import WikiConfig
    from wiki_core.find import find
    from wiki_core.paths import WikiPaths
    cfg = WikiConfig()
    paths = WikiPaths(tmp_path, cfg)
    paths.chunks.mkdir(parents=True)
    paths.source_manifests.mkdir()
    for sid, context in [("source-alpha", "work"), ("source-beta", "personal")]:
        text = "unique search phrase"
        (paths.chunks / f"{sid}.json").write_text(json.dumps(dict(source_id=sid, chunks=[
            dict(chunk_id=sid + "-chunk", ordinal=0, hash_sha256=sha256_text(text), token_estimate=3, text=text)])))
        (paths.source_manifests / f"{sid}.json").write_text(json.dumps(dict(
            schema_version="wiki_source_manifest.v1", source_id=sid, context=context,
            source_uri=f"https://example.test/{sid}", hash_sha256="a" * 64, captured_at="2026-01-01")))
    db = paths.indexes / "wiki.sqlite"
    build_index(paths.chunks, db)
    result = find(tmp_path, cfg, "unique search", context="personal", limit=1)
    assert [h["source_id"] for h in result["hits"]] == ["source-beta"]
    assert result["hits"][0]["provenance"]["locator"] == "https://example.test/source-beta"
    assert result["freshness"] == "not_evaluated"
    assert result["coverage"]["index_revision"] == "unknown"
    # Duplicate metadata must not silently select a context or origin.
    (paths.source_manifests / "duplicate.json").write_bytes((paths.source_manifests / "source-beta.json").read_bytes())
    result = find(tmp_path, cfg, "unique", context="personal")
    assert result["status"] == "no_matches" and result["coverage"]["context_scope"] == "partial"
    assert {"source_id": "source-beta", "reason": "metadata_ambiguous"} in result["scope"]["metadata_gaps"]
    (paths.source_manifests / "source-alpha.json").unlink()
    result = find(tmp_path, cfg, "unique", source_id="source-alpha")
    assert result["status"] == "ok"
    assert result["hits"][0]["provenance"]["status"] == "missing"
    (paths.source_manifests / "broken.json").write_text("{broken")
    assert find(tmp_path, cfg, "unique")["scope"]["catalog_issues"]


def test_find_cli_missing_index_does_not_create_files(tmp_path, monkeypatch, capsys):
    from scripts import wiki_find
    monkeypatch.setattr(wiki_find, "ROOT", tmp_path)
    before = list(tmp_path.rglob("*"))
    assert wiki_find.main(["budget", "--context", "system"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "index_missing"
    assert list(tmp_path.rglob("*")) == before


def test_detailed_search_reports_wal_without_creating_sidecars(tmp_path):
    import sqlite3
    from wiki_core.index.sqlite import search_detailed
    db = tmp_path / "wal.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE retained(value)")
    conn.commit()
    conn.close()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    result = search_detailed(db, "anything")
    assert result["status"] == "index_error"
    assert result["error"] == "index_journal_mode_unsupported"
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_find_reports_external_catalog_location_without_reading_it(tmp_path, monkeypatch):
    from dataclasses import replace
    from wiki_core.config import WikiConfig
    from wiki_core.find import find
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_page = outside / "page.md"
    outside_page.write_text("---\npage_id: outside\ncontext: secret\n---\n")
    original_open = Path.open

    def guarded_open(path, *args, **kwargs):
        if path == outside_page:
            pytest.fail("external catalog body must not be opened")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    cfg = WikiConfig()
    cfg = replace(cfg, paths={**cfg.paths, "memory_root": str(outside)})
    result = find(root, cfg, "query")
    assert result["status"] == "index_missing"
    assert result["scope"]["catalog_issues"] == [
        {"kind": "page", "reason": "metadata_path_outside_local_catalog"},
        {"kind": "page", "reason": "page_index_current_state_unavailable"},
    ]


def test_find_refuses_configured_protected_catalog_before_enumeration(tmp_path, monkeypatch):
    from dataclasses import replace
    from wiki_core.config import WikiConfig
    from wiki_core.find import find
    from wiki_core.paths import WikiPaths

    cfg = WikiConfig()
    cfg = replace(cfg, paths={**cfg.paths, 'derived_root': 'data/.WIKI-VIVA-PROTECTED'})
    paths = WikiPaths(tmp_path, cfg)
    paths.source_manifests.mkdir(parents=True)
    manifest = paths.source_manifests / 'synthetic.json'
    manifest.write_text('{"schema_version":"wiki_source_manifest.v1","source_id":"synthetic-protected-id"}')
    original_glob = Path.glob
    original_read = Path.read_text

    def guarded_glob(path, *args, **kwargs):
        if path == paths.source_manifests:
            pytest.fail('protected catalog enumerated')
        return original_glob(path, *args, **kwargs)

    def guarded_read(path, *args, **kwargs):
        if path == manifest:
            pytest.fail('protected manifest opened')
        return original_read(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'glob', guarded_glob)
    monkeypatch.setattr(Path, 'read_text', guarded_read)
    result = find(tmp_path, cfg, 'synthetic')
    assert result['status'] == 'index_error'
    assert result['error'] == 'protected_artifact_requires_bound_dispatch'
    assert not result['hits']
    assert {'kind': 'manifest', 'reason': 'protected_artifact_requires_bound_dispatch'} in result['scope']['catalog_issues']


# ---------------------------------------------------------------------------
# extractors
# ---------------------------------------------------------------------------


def test_extract_csv_yields_rows(tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text(
        "data,valor,categoria\n2026-01-01,100,receita\n2026-01-02,50,custo\n",
        encoding="utf-8",
    )
    doc = extract_source(str(csv_path), "table")

    assert doc.source_type == "table"
    assert doc.warnings == []
    lines = doc.text.splitlines()
    assert lines[0] == "data | valor | categoria"
    assert "2026-01-01 | 100 | receita" in lines
    # Header + two data rows -> 3 table_row units.
    assert len(doc.units) == 3
    assert all(u["kind"] == "table_row" for u in doc.units)


def test_extract_binary_source_warns_and_empty_text(tmp_path):
    bin_path = tmp_path / "blob.bin"
    bin_path.write_bytes(b"\x00\x01\x02\x00\xff\xfe binary garbage \x00")
    # Generic source_type routes through _read_text, which refuses raw binary.
    doc = extract_source(str(bin_path), "file")

    assert doc.text == ""
    assert any(w.startswith("unsupported_binary_source") for w in doc.warnings)


@pytest.mark.parametrize("name, source_type", [("ata.txt", "markdown"), ("extrato.csv", "table")])
@pytest.mark.parametrize("encoding, warnings", [
    ("utf-8", []), ("utf-8-sig", []), ("utf-16", []), ("cp1252", ["decoded_as:cp1252"])])
def test_extract_keeps_accented_letters_of_older_encodings(tmp_path, name, source_type, encoding, warnings):
    path = tmp_path / name
    path.write_bytes("Descrição\nCompra de Pão\n".encode(encoding))
    doc = extract_source(str(path), source_type)

    assert doc.text.split() == ["Descrição", "Compra", "de", "Pão"]
    assert doc.warnings == warnings


def test_extract_csv_refuses_utf16_without_a_mark(tmp_path):
    path = tmp_path / "extrato.csv"
    path.write_bytes("Data,Valor\n".encode("utf-16-le"))
    doc = extract_source(str(path), "table")

    assert (doc.text, doc.units) == ("", [])
    assert doc.warnings == ["unsupported_binary_source:.csv"]


# ---------------------------------------------------------------------------
# context_pass: validate / write+read / build_context_request
# ---------------------------------------------------------------------------


def _complete_result(key: str = "cachekey-1") -> dict:
    quadrants = {q: f"conteudo {q}" for q in DEFAULT_QUADRANTS}
    result = {k: [] for k in RESULT_REQUIRED_KEYS}
    result.update(
        {
            "cache_key": key,
            "source_id": "source-fixture-abc123",
            "chunk_id": "chunk-0001",
            "prompt_version": "v1",
            "schema_version": "schema.v2",
            "model_profile": "deep_context",
            "produced_by": "claude-test",
            "quadrants": quadrants,
            "sensitivity": {"has_pii": False},
        }
    )
    return result


def test_validate_result_accepts_complete_result():
    assert validate_result(_complete_result()) == []


def test_validate_result_rejects_empty_quadrant():
    result = _complete_result()
    result["quadrants"]["interior_individual"] = "   "  # blank after strip
    errors = validate_result(result)
    assert "quadrant_empty:interior_individual" in errors


def test_validate_result_rejects_missing_keys():
    result = _complete_result()
    del result["claims"]
    del result["sensitivity"]
    errors = validate_result(result)
    assert "missing_key:claims" in errors
    assert "sensitivity_missing_has_pii" in errors


def test_write_result_and_read_result_round_trip(tmp_path):
    cache_dir = tmp_path / "llm-cache"
    # cache_key must be a sha256 hex digest (write_result validates the shape).
    key = sha256_text("roundtrip-key")
    result = _complete_result(key=key)
    path = write_result(cache_dir, result)
    assert path.exists()
    assert path.name == f"{key}.json"

    loaded = read_result(cache_dir, key)
    assert loaded == result

    # Missing key -> None, no raise.
    assert read_result(cache_dir, "never-written") is None


def test_write_result_rejects_invalid(tmp_path):
    cache_dir = tmp_path / "llm-cache"
    bad = _complete_result()
    del bad["quadrants"]
    with pytest.raises(ValueError):
        write_result(cache_dir, bad)


def test_build_context_request_marks_result_exists_and_counts_pending(tmp_path):
    cache_dir = tmp_path / "llm-cache"
    manifest = {
        "source_id": "source-fixture-abc123",
        "hash_sha256": "deadbeef" * 8,
    }
    chunks = [
        {
            "chunk_id": "chunk-0001",
            "hash_sha256": sha256_text("primeiro trecho"),
            "token_estimate": 4,
            "text": "primeiro trecho",
        },
        {
            "chunk_id": "chunk-0002",
            "hash_sha256": sha256_text("segundo trecho"),
            "token_estimate": 4,
            "text": "segundo trecho",
        },
    ]
    prompt_version = "v1"
    schema_version = "schema.v2"
    model_profile = "deep_context"

    request = build_context_request(manifest, chunks, cache_dir, prompt_version,
                                    schema_version, model_profile)
    row = request["chunks"][0]
    key0 = row["cache_key"]
    recorded = dict(_complete_result(key=key0), context_sha256=row["context_sha256"],
                    chunk_hash_sha256=row["chunk_hash_sha256"])
    write_result(cache_dir, recorded)
    request = build_context_request(manifest, chunks, cache_dir, prompt_version,
                                    schema_version, model_profile)

    assert request["kind"] == "llm_context_request"
    assert request["pending_llm_calls"] == 1
    assert request["cached_calls"] == 1

    rows = {row["chunk_id"]: row for row in request["chunks"]}
    assert rows["chunk-0001"]["result_exists"] is True
    assert rows["chunk-0002"]["result_exists"] is False
    assert rows["chunk-0001"]["cache_key"] == key0

    # source_pending agrees with the request's pending count.
    pending = source_pending(
        manifest, chunks, cache_dir, prompt_version, schema_version, model_profile
    )
    assert pending == 1


def test_build_context_request_includes_perspectives(tmp_path):
    request = build_context_request(
        {"source_id": "source-x", "hash_sha256": "deadbeef" * 8},
        [
            {
                "chunk_id": "chunk-1",
                "hash_sha256": sha256_text("text"),
                "text": "text",
            }
        ],
        tmp_path / "cache",
        "v3",
        "wiki_llm_context_pass.v4",
        "deep_context",
        perspectives_required=["perspective-technical"],
        perspectives_optional=["perspective-project"],
        root_entity={"page_id": "root-example", "path": "memories/example/index.md"},
        input_channel={"page_id": "input-channel-docs"},
        quadrant_map={"q4": ["perspective-technical"]},
        quadrant_semantics={
            "q4": {
                "semantic_key": "exterior_collective",
                "aqal_position": "Its / exterior collective",
            }
        },
        quadrant_boundary_rule="Tools and workflows are q4 when they coordinate work.",
        target_pages=["memories/example/index.md"],
        input_stage_status="configured",
    )

    assert request["context_pass_schema_version"] == "wiki_llm_context_pass.v4"
    assert request["perspectives_required"] == ["perspective-technical"]
    assert request["perspectives_optional"] == ["perspective-project"]
    assert request["root_entity"]["page_id"] == "root-example"
    assert request["input_channel"]["page_id"] == "input-channel-docs"
    assert request["quadrant_map"] == {"q4": ["perspective-technical"]}
    assert request["quadrant_semantics"]["q4"]["semantic_key"] == "exterior_collective"
    assert request["quadrant_boundary_rule"] == "Tools and workflows are q4 when they coordinate work."
    assert request["target_pages"] == ["memories/example/index.md"]
    assert request["input_stage_status"] == "configured"
    assert "perspectives" in request["result_required_keys"]


def test_validate_result_v4_requires_perspective_status():
    result = _complete_result()
    result["schema_version"] = "wiki_llm_context_pass.v4"
    result["perspectives_required"] = ["perspective-technical"]
    assert "perspectives_not_object" in validate_result(result)

    result["perspectives"] = {"perspective-technical": {"status": "not_applicable"}}
    assert "perspective_missing_reason:perspective-technical" in validate_result(result)

    result["perspectives"] = {
        "perspective-technical": {
            "status": "not_applicable",
            "reason": "No technical content in this chunk.",
        }
    }
    assert validate_result(result) == []


# ---------------------------------------------------------------------------
# source_manifest.build_manifest
# ---------------------------------------------------------------------------


def test_build_manifest_stable_hash_for_local_file(tmp_path):
    src = tmp_path / "nota.md"
    src.write_text("# Nota\nconteudo estavel\n", encoding="utf-8")

    first = build_manifest(str(src), context="teste")
    second = build_manifest(str(src), context="teste")

    assert first["exists"] is True
    assert first["source_id"]
    assert first["hash_sha256"]
    # Same file content -> same source_id and hash across calls.
    assert first["source_id"] == second["source_id"]
    assert first["hash_sha256"] == second["hash_sha256"]

    # Changing the file content changes the hash and the source_id.
    src.write_text("# Nota\nconteudo diferente\n", encoding="utf-8")
    third = build_manifest(str(src), context="teste")
    assert third["hash_sha256"] != first["hash_sha256"]
    assert third["source_id"] != first["source_id"]


def _bound_request(tmp_path, *, manifest=None, **context):
    source = {"source_id": "source-fixture-abc123", "hash_sha256": "a" * 64,
              "context": "system", "source_origin": {"id": "origin-one"}}
    source.update(manifest or {})
    chunks = [{"chunk_id": "chunk-0001", "hash_sha256": sha256_text("same excerpt"), "text": "same excerpt"}]
    return build_context_request(source, chunks, tmp_path / "cache", "v1", "schema.v2", "deep_context", **context)


def _record_bound(tmp_path, request):
    row = request["chunks"][0]
    result = dict(_complete_result(row["cache_key"]), source_id=row["source_id"],
                  chunk_id=row["chunk_id"], context_sha256=row["context_sha256"],
                  chunk_hash_sha256=row["chunk_hash_sha256"])
    write_result(tmp_path / "cache", result)
    return result


@pytest.mark.parametrize("context", [
    {"root_entity": {"page_id": "another-root"}},
    {"target_pages": ["memories/another.md"]},
    {"perspectives_optional": ["legal"]},
    {"perspectives_required": ["legal"]},
    {"input_channel": {"page_id": "another-channel"}},
    {"quadrant_semantics": {"q4": "different interpretation"}},
    {"block_context_package": {"write_policy": "reviewed"}},
])
def test_context_cache_separates_semantic_envelopes(tmp_path, context):
    first = _bound_request(tmp_path)
    _record_bound(tmp_path, first)
    assert _bound_request(tmp_path)["cached_calls"] == 1
    changed = _bound_request(tmp_path, **context)
    assert changed["chunks"][0]["cache_key"] != first["chunks"][0]["cache_key"]
    assert changed["pending_llm_calls"] == 1


@pytest.mark.parametrize("manifest", [
    {"context": "another-domain"}, {"source_origin": {"id": "another-origin"}},
    {"account_id": "synthetic-other-account"}, {"provider_account_id": "provider-other"},
])
def test_context_cache_separates_provenance_without_inferring_account(tmp_path, manifest):
    _record_bound(tmp_path, _bound_request(tmp_path))
    assert _bound_request(tmp_path, manifest=manifest)["pending_llm_calls"] == 1


def test_context_cache_reuses_unchanged_chunk_of_same_origin_and_keeps_read_provenance(tmp_path):
    from wiki_core.llm.context_pass import result_matches_request
    first = _bound_request(tmp_path)
    result = _record_bound(tmp_path, first)
    current = _bound_request(tmp_path, manifest={"source_id": "source-next-version", "hash_sha256": "b" * 64,
                                                "captured_at": "future capture metadata"})
    assert current["cached_calls"] == 1
    assert current["chunks"][0]["result_source_id"] == first["source_id"]
    assert not result_matches_request(result, current, current["chunks"][0], recording=True)


@pytest.mark.parametrize("raw", ["{}", "[]", "null", "{", "true"])
def test_context_cache_invalid_json_shape_never_counts_as_reading(tmp_path, raw):
    from wiki_core.consolidate import deep_read_complete, aggregate_results
    request = _bound_request(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / (request["chunks"][0]["cache_key"] + ".json")).write_text(raw)
    assert _bound_request(tmp_path)["pending_llm_calls"] == 1
    assert not deep_read_complete(request, cache)
    # Aggregation must fail closed if a result is missing or invalid, including
    # when it changes after the preliminary deep-read completeness check.
    with pytest.raises(ValueError, match="deep read result disappeared or is invalid"):
        aggregate_results(request, cache)


def test_context_cache_changed_after_complete_check_cannot_be_aggregated(tmp_path):
    from wiki_core.consolidate import deep_read_complete, aggregate_results
    request = _bound_request(tmp_path)
    _record_bound(tmp_path, request)
    cache = tmp_path / "cache"
    assert deep_read_complete(request, cache)
    (cache / (request["chunks"][0]["cache_key"] + ".json")).write_text("{")
    with pytest.raises(ValueError, match="deep read result disappeared or is invalid"):
        aggregate_results(request, cache)


@pytest.mark.parametrize("field", ["cache_key", "prompt_version", "schema_version", "model_profile",
                                   "context_sha256", "chunk_hash_sha256"])
def test_context_cache_mismatched_metadata_is_pending(tmp_path, field):
    request = _bound_request(tmp_path)
    result = _record_bound(tmp_path, request)
    result[field] = "incorrect"
    (tmp_path / "cache" / (request["chunks"][0]["cache_key"] + ".json")).write_text(json.dumps(result))
    assert _bound_request(tmp_path)["pending_llm_calls"] == 1


def test_context_cache_legacy_key_remains_history_not_new_context_proof(tmp_path):
    key = cache_key(sha256_text("same excerpt"), "v1", "schema.v2", "deep_context")
    write_result(tmp_path / "cache", _complete_result(key))
    assert _bound_request(tmp_path)["pending_llm_calls"] == 1
    assert read_result(tmp_path / "cache", key) is not None


def test_context_request_rejects_text_hash_disagreement(tmp_path):
    with pytest.raises(ValueError, match="context_chunk_hash_mismatch"):
        build_context_request({"source_id": "source"}, [{"chunk_id": "c", "hash_sha256": "a" * 64, "text": "different"}],
                              tmp_path, "v1", "schema.v2", "deep_context")


@pytest.mark.parametrize("field,value", [("claims", {}), ("decisions", None), ("actions", "text"),
                                         ("relationships", {}), ("quadrants", {q: {"text": "invalid"} for q in DEFAULT_QUADRANTS}),
                                         ("sensitivity", {"has_pii": "false"})])
def test_context_result_invalid_collection_types_do_not_close_gate(tmp_path, field, value):
    request = _bound_request(tmp_path)
    result = _record_bound(tmp_path, request)
    result[field] = value
    (tmp_path / "cache" / (request["chunks"][0]["cache_key"] + ".json")).write_text(json.dumps(result))
    assert _bound_request(tmp_path)["pending_llm_calls"] == 1


@pytest.mark.parametrize("change", ["text", "binding", "binding_and_marker"])
def test_persisted_bound_request_cannot_downgrade_or_change_text(tmp_path, change):
    from wiki_core.llm.context_pass import read_matching_result
    request = _bound_request(tmp_path)
    _record_bound(tmp_path, request)
    row = request["chunks"][0]
    if change == "text":
        row["text"] = "a different statement"
    else:
        del row["context_sha256"]
        if change == "binding_and_marker":
            del request["context_binding_version"]
    assert read_matching_result(tmp_path / "cache", request, row) is None


@pytest.mark.parametrize(("table", "first", "last"), [
    ("Data;Valor;Nota\n03/01;12,50;feira\n04/01;3,00;\n", "Data | Valor | Nota", "04/01 | 3,00 | "),
    ("Extrato\nPeriodo;janeiro\nData;Descricao;Valor\n03/01;Feira;12,50\n04/01;Gas;90,00\n", "Extrato", "04/01 | Gas | 90,00"),
    ("day,value,note\n2026-01-03,12.50,a;b\n2026-01-04,3.00,c;d\n", "day | value | note", "2026-01-04 | 3.00 | c;d"),
    ("day,value\n2026-01-03,1;2\n", "day | value", "2026-01-03 | 1;2"),
    ('2026-01-03,"rice; beans; oil"\n2026-01-04,"soap; salt; tea"\n', "2026-01-03 | rice; beans; oil", "2026-01-04 | soap; salt; tea"),
    ("2026-01-03,rice; beans; oil\n2026-01-04,soap; salt; tea\n", "2026-01-03 | rice; beans; oil", "2026-01-04 | soap; salt; tea"),
    ('id,name,price\n1,"Monitor 24""",100.50\n2,TV; black,200.00\n3,Cable,3.00\n', "id | name | price", "3 | Cable | 3.00"),
    ('1;"Monitor 24""";100,50\n2;Cable;3,00\n', '1 | Monitor 24" | 100,50', "2 | Cable | 3,00"),
    ("Banco\nCliente: Ana, Rua 1\n\nData;Desc;Valor\n03/01;A;1,00\n04/01;B;2,50\n", "Banco", "04/01 | B | 2,50"),
    ("name,value\nred; blue,1\n4;5,6\n", "name | value", "4;5 | 6"),
    ("03/01;12,50\n04/01;3,00\n", "03/01 | 12,50", "04/01 | 3,00"),
    ('id,note\n1,"first; second;"\n' + "2,plain text\n" * 12_000, "id | note", "2 | plain text"),
])
def test_a_table_between_semicolons_keeps_its_decimal_commas(tmp_path, table, first, last):
    path = tmp_path / "statement.csv"
    path.write_text(table, encoding="utf-8")
    rows = [unit["text"] for unit in extract_source(str(path), "table").units]
    assert (rows[0], rows[-1]) == (first, last)


def test_a_damaged_byte_does_not_change_the_other_letters_of_a_text(tmp_path):
    path = tmp_path / "people.csv"
    path.write_bytes("José,São Paulo\n".encode() * 20 + "Ana,Maceió\n".encode("cp1252"))
    doc = extract_source(str(path), "table")
    assert doc.text.splitlines()[0] == "José | São Paulo" and doc.text.splitlines()[-1] == "Ana | Macei\ufffd"
    assert doc.warnings == ["decoded_as:utf-8:damaged_bytes"]
