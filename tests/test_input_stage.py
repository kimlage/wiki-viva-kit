from __future__ import annotations

import datetime as dt
from dataclasses import replace
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from wiki_core.config import WikiConfig
from wiki_core.input_stage import compile_input_stage, input_context_for_source, render_input_stage_markdown


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _source_page(
    page_id: str,
    title: str,
    ingestion_state: str,
    config_ref: str,
) -> str:
    return (
        "---\n"
        f"page_id: {page_id}\n"
        "page_type: source\n"
        f"title: \"{title}\"\n"
        "context: example\n"
        "visibility: private_self\n"
        "updated_at: 2026-06-25\n"
        "stale_after_days: 45\n"
        "source_type: reference\n"
        f"ingestion_state: {ingestion_state}\n"
        "moc_parent: memories/example/index.md\n"
        f"config_ref: {config_ref}\n"
        "source_refs: []\n"
        "---\n\n"
        f"# {title}\n"
    )


def _source_config_page(page_id: str, source_ref: str) -> str:
    return (
        "---\n"
        f"page_id: {page_id}\n"
        "page_type: source_config\n"
        f"title: \"{page_id}\"\n"
        "context: example\n"
        "visibility: private_self\n"
        "updated_at: 2026-06-25\n"
        "stale_after_days: 90\n"
        "moc_parent: memories/example/index.md\n"
        "source_refs:\n"
        f"  - {source_ref}\n"
        "input_channel_ref: input-channel-team-docs\n"
        "quadrants:\n"
        "  - q4\n"
        "perspectives_required:\n"
        "  - perspective-roles-relationships\n"
        "target_pages:\n"
        "  - memories/example/index.md\n"
        "---\n\n"
        f"# {page_id}\n"
    )


def _fixture_repo(tmp_path: Path) -> WikiConfig:
    cfg = WikiConfig(
        contexts=("example",),
        default_context="example",
        root_entity={
            **WikiConfig().root_entity,
            "page": "memories/example/index.md",
            "entity_type": "team",
            "perspective_bundle": {
                "required": ["perspective-identity-intent"],
                "optional": ["perspective-privacy-publication"],
            },
        },
    )
    _write(
        tmp_path / "memories/example/index.md",
        """---
page_id: root-example-team
page_type: root_entity
title: "Example team"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 30
root_entity_type: team
moc_parent: memories/index.md
primary_contexts:
  - example
input_stage_ref: memories/system/input-stage.md
perspective_bundle_required:
  - perspective-artifacts-evidence
perspective_bundle_optional: []
---

# Example team

## Identity and Scope

## Integral Quadrant Map

## Channels and Input Sources

## Perspective Bundle

## Source Ingestion Map
""",
    )
    _write(
        tmp_path / "memories/input-channels/team-docs.md",
        """---
page_id: input-channel-team-docs
page_type: input_channel
title: "Team docs"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 30
channel_type: document
input_status: configured
moc_parent: memories/example/index.md
quadrants:
  - q2
  - q4
perspectives_required:
  - perspective-systems-processes
source_refs:
  - source-team-handbook
source_config_refs:
  - source-config-team-handbook
process_refs:
  - process-delivery
target_pages:
  - memories/example/index.md
---

# Team docs
""",
    )
    _write(
        tmp_path / "memories/sources/team-handbook.md",
        """---
page_id: source-team-handbook
page_type: source
title: "Team handbook"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 45
source_type: reference
ingestion_state: unread
moc_parent: memories/example/index.md
config_ref: memories/sources/config/team-handbook.md
source_refs: []
---

# Team handbook
""",
    )
    _write(
        tmp_path / "memories/sources/config/team-handbook.md",
        """---
page_id: source-config-team-handbook
page_type: source_config
title: "Team handbook config"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 90
moc_parent: memories/example/index.md
source_refs:
  - source-team-handbook
input_channel_ref: input-channel-team-docs
quadrants:
  - q4
perspectives_required:
  - perspective-roles-relationships
perspectives_optional:
  - perspective-project
target_pages:
  - memories/example/index.md
---

# Team handbook config
""",
    )
    for perspective in ("perspective-identity-intent", "perspective-artifacts-evidence"):
        _write(tmp_path / f"memories/perspectives/{perspective}.md",
               f"---\npage_id: {perspective}\npage_type: perspective\n---\n# Lens\n")
    _write(tmp_path / "memories/perspectives/privacy.md",
           "---\npage_id: perspective-privacy-publication\npage_type: perspective\n---\n# Privacy\n")
    return cfg


def test_compile_input_stage_inherits_root_channel_and_source_config(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)

    catalog = compile_input_stage(tmp_path, cfg, generated_at=dt.date(2026, 6, 25))

    assert catalog["schema_version"] == "wiki_input_stage.v1"
    assert catalog["quadrant_semantics"]["q1"]["semantic_key"] == "interior_individual"
    assert catalog["quadrant_semantics"]["q2"]["aqal_position"] == "It / exterior individual / upper-right"
    assert catalog["quadrant_semantics"]["q3"]["semantic_key"] == "interior_collective"
    assert catalog["quadrant_semantics"]["q4"]["aqal_position"] == "Its / exterior collective / lower-right"
    assert "do not invent consciousness" in catalog["quadrant_semantics"]["q1"]["operational_test"]
    assert "not enough" in catalog["quadrant_semantics"]["q2"]["operational_test"]
    assert "plain people roster" in catalog["quadrant_semantics"]["q3"]["operational_test"]
    assert "artifact/output/evidence" in catalog["quadrant_boundary_rule"]
    assert "as externally administered structure they belong to q4" in catalog["quadrant_boundary_rule"]
    assert catalog["root_entity"]["page_id"] == "root-example-team"
    assert catalog["root_entity"]["entity_type"] == "team"
    assert len(catalog["sources"]) == 1
    source = catalog["sources"][0]
    assert source["input_status"] == "configured"
    assert source["input_channel"]["page_id"] == "input-channel-team-docs"
    assert source["source_config"]["page_id"] == "source-config-team-handbook"
    assert source["quadrants"] == ["q2", "q4"]
    assert source["resolved_perspectives"]["required"] == [
        "perspective-identity-intent",
        "perspective-artifacts-evidence",
        "perspective-roles-relationships",
        "perspective-systems-processes",
    ]
    assert source["resolved_perspectives"]["optional"] == [
        "perspective-privacy-publication",
        "perspective-project",
    ]
    assert source["target_pages"] == ["memories/example/index.md"]
    assert catalog["ready_inputs"] == []


def test_ready_inputs_exclude_configured_sources_until_staged(
    tmp_path: Path,
) -> None:
    cfg = _fixture_repo(tmp_path)
    _write(
        tmp_path / "memories/sources/staged-handbook.md",
        _source_page(
            "source-staged-handbook",
            "Staged handbook",
            "staged",
            "memories/sources/config/staged-handbook.md",
        ),
    )
    _write(
        tmp_path / "memories/sources/config/staged-handbook.md",
        _source_config_page("source-config-staged-handbook", "source-staged-handbook"),
    )
    _write(
        tmp_path / "memories/sources/ready-handbook.md",
        _source_page(
            "source-ready-handbook",
            "Ready handbook",
            "ready_for_ingest",
            "memories/sources/config/ready-handbook.md",
        ),
    )
    _write(
        tmp_path / "memories/sources/config/ready-handbook.md",
        _source_config_page("source-config-ready-handbook", "source-ready-handbook"),
    )

    catalog = compile_input_stage(tmp_path, cfg, generated_at=dt.date(2026, 6, 25))
    ready = {source["source_page_id"]: source["input_status"] for source in catalog["ready_inputs"]}

    assert ready == {
        "source-ready-handbook": "ready_for_ingest",
        "source-staged-handbook": "staged",
    }
    assert next(
        source
        for source in catalog["sources"]
        if source["source_page_id"] == "source-team-handbook"
    )["input_status"] == "configured"

    ready_section = render_input_stage_markdown(catalog, cfg).split("## Ready inputs", 1)[1]
    assert "Team handbook" not in ready_section
    assert "Staged handbook" in ready_section
    assert "Ready handbook" in ready_section


def test_input_context_for_source_returns_request_metadata(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)

    context = input_context_for_source(tmp_path, cfg, "memories/sources/team-handbook.md")

    assert context["root_entity"]["page_id"] == "root-example-team"
    assert context["input_channel"]["page_id"] == "input-channel-team-docs"
    assert context["input_stage_status"] == "configured"
    assert context["quadrant_semantics"]["q2"]["semantic_key"] == "exterior_individual"
    assert "coordinates people" in context["quadrant_boundary_rule"]
    assert "perspective-systems-processes" in context["perspectives_required"]
    assert context["target_pages"] == ["memories/example/index.md"]


def test_compile_input_stage_treats_source_artifacts_as_canonical_sources(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    _write(
        tmp_path / "memories/input-channels/team-artifacts.md",
        """---
page_id: input-channel-team-artifacts
page_type: input_channel
title: "Team artifacts"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 30
channel_type: artifact
input_status: configured
moc_parent: memories/example/index.md
quadrants:
  - q2
source_refs:
  - source-team-proposal
source_config_refs:
  - source-config-team-proposal
target_pages:
  - memories/example/index.md
---

# Team artifacts
""",
    )
    _write(
        tmp_path / "memories/sources/team-proposal.md",
        """---
page_id: source-team-proposal
page_type: artifact
title: "Team proposal"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 45
source_type: artifact
ingestion_state: ingested
moc_parent: memories/example/index.md
config_ref: memories/sources/config/team-proposal.md
source_refs: []
---

# Team proposal
""",
    )
    _write(
        tmp_path / "memories/sources/config/team-proposal.md",
        """---
page_id: source-config-team-proposal
page_type: source_config
title: "Team proposal config"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 90
moc_parent: memories/example/index.md
source_refs:
  - source-team-proposal
input_channel_ref: input-channel-team-artifacts
quadrants:
  - q2
perspectives_required:
  - perspective-artifacts-evidence
target_pages:
  - memories/example/index.md
---

# Team proposal config
""",
    )

    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")

    artifact = next(
        source
        for source in catalog["sources"]
        if source["source_page_id"] == "source-team-proposal"
    )
    assert artifact["source_type"] == "artifact"
    assert artifact["input_status"] == "integrated"
    assert artifact["input_channel"]["page_id"] == "input-channel-team-artifacts"
    assert not catalog["warnings"]


def test_render_input_stage_markdown_is_stable_and_links(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")

    md = render_input_stage_markdown(catalog, cfg)

    assert "page_type: input_stage" in md
    assert "context: example" in md
    assert "moc_parent: memories/index.md" in md
    assert "[Example team](../example/index.md)" in md
    assert "[Team docs](../input-channels/team-docs.md)" in md
    assert "[Team handbook](../sources/team-handbook.md)" in md
    assert "## Quadrant semantics" in md
    assert "`q2` | `exterior_individual` | It / exterior individual / upper-right" in md
    assert "Boundary rule: Apply the quadrant to the root holon" in md
    assert "as externally administered structure they belong to q4" in md
    assert "perspective-identity-intent" in md


def test_render_input_stage_default_output_matches_existing_bytes(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")
    expected = Path(__file__).parent / "fixtures/input-stage-default.md"

    assert render_input_stage_markdown(catalog, cfg).encode("utf-8") == expected.read_bytes()


@pytest.mark.parametrize("language", ["en", "pt", "es"])
@pytest.mark.parametrize("page", ["input-stage.md", "memories/wiki/private-ops/input-stage.md"])
def test_render_input_stage_links_resolve_from_configured_page(
    tmp_path: Path, language: str, page: str,
) -> None:
    from scripts.wiki_input_stage import _check_input_stage

    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, language=language, root_entity={**cfg.root_entity, "input_stage_page": page})
    (tmp_path / page).parent.mkdir(parents=True, exist_ok=True)
    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")

    md = render_input_stage_markdown(catalog, cfg)
    (tmp_path / page).write_text(md, encoding="utf-8")
    links = dict(re.findall(r"\[([^\]]+)\]\(([^)]+)\)", md))

    for label in ("Example team", "Team docs", "Team handbook", "source-config-team-handbook"):
        assert (tmp_path / page).parent.joinpath(links[label]).is_file()
    assert _check_input_stage(tmp_path, cfg) == {"complete": True, "errors": []}


def test_render_input_stage_links_repo_paths_in_generated_warnings(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    (tmp_path / "memories/sources/config/team-handbook.md").unlink()
    (tmp_path / "memories/input-channels/team-docs.md").unlink()
    _write(
        tmp_path / "memories/input-channels/orphan-channel.md",
        """---
page_id: input-channel-orphan
page_type: input_channel
title: "Orphan channel"
context: example
visibility: private_self
updated_at: 2026-06-25
stale_after_days: 30
channel_type: document
input_status: configured
moc_parent: memories/example/index.md
source_refs:
  - source-not-found
---

# Orphan channel
""",
    )

    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")
    md = render_input_stage_markdown(catalog, cfg)
    assert "wiki-link-role.v1 review_record" in md
    md = re.sub(r"<!-- wiki-link-role\.v[12] .*? -->", "", md)

    assert (
        "- [memories/sources/team-handbook.md](../sources/team-handbook.md): "
        "no source_config linked" in re.sub(r"<!-- wiki-link-role\.v[12] .*? -->", "", md)
    )
    assert (
        "- [memories/sources/team-handbook.md](../sources/team-handbook.md): "
        "no input_channel linked" in md
    )
    assert (
        "- [memories/input-channels/orphan-channel.md]"
        "(../input-channels/orphan-channel.md): source_refs not found: source-not-found"
        in md
    )
    assert "- memories/sources/team-handbook.md:" not in md
    assert "- memories/input-channels/orphan-channel.md:" not in md


def test_render_input_stage_markdown_uses_localized_layout_and_language(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    cfg = WikiConfig(
        language="pt",
        contexts=cfg.contexts,
        default_context="sistema",
        paths={**cfg.paths, "memory_root": "memorias"},
        root_entity={**cfg.root_entity, "input_stage_page": "memorias/sistema/estagio-entrada.md"},
    )
    for perspective in ("perspective-identity-intent", "perspective-privacy-publication"):
        _write(tmp_path / f"memorias/perspectives/{perspective}.md",
               f"---\npage_id: {perspective}\npage_type: perspective\n---\n# Lens\n")
    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")

    md = render_input_stage_markdown(catalog, cfg)

    assert 'title: "Estagio de entrada"' in md
    assert "context: sistema" in md
    assert "moc_parent: memorias/index.md" in md
    assert "## Entidade raiz" in md
    assert "## Semantica dos quadrantes" in md
    assert "## Canais de entrada" in md
    assert "Vista interior do holon raiz" in md
    assert "O fato de algo ser documento ou repositorio nao basta" in md
    assert "cadastro simples de pessoas" in md
    assert "Regra de fronteira: Aplicar o quadrante ao holon raiz" in md
    assert "Apply the quadrant to the root holon" not in md
    assert "Atualizado em: 2026-06-25." in md


def test_render_input_stage_markdown_supports_spanish(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    cfg = WikiConfig(
        language="es",
        contexts=cfg.contexts,
        default_context=cfg.default_context,
        paths=cfg.paths,
        root_entity=cfg.root_entity,
    )
    catalog = compile_input_stage(tmp_path, cfg, generated_at="2026-06-25")

    md = render_input_stage_markdown(catalog, cfg)

    assert 'title: "Etapa de entrada"' in md
    assert "## Entidad raíz" in md
    assert "## Semántica de los cuadrantes" in md
    assert "## Canales de entrada" in md
    assert "Regla de frontera:" in md
    assert "holón raíz" in md
    assert "Actualizado el: 2026-06-25." in md


def _published_stage(tmp_path, cfg, *, legacy=False):
    from wiki_core.input_stage import write_input_stage
    from wiki_core.paths import WikiPaths

    catalog = write_input_stage(tmp_path, cfg, generated_at="2026-06-25")
    paths = WikiPaths(tmp_path, cfg)
    if legacy:
        paths.input_stage_page.write_text(
            render_input_stage_markdown(catalog, cfg, _annotate_targets=False,_annotate_projections=False), encoding="utf-8")
    return paths


@pytest.mark.parametrize("legacy", [False, True])
def test_incremental_write_preserves_publication_identity_and_repairs_cache(tmp_path, legacy):
    from wiki_core.input_stage import write_input_stage

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg, legacy=legacy)
    before = paths.input_stage_page.read_bytes()
    stat = paths.input_stage_page.stat()
    paths.input_stage_catalog.unlink()
    # A missing cache is newly generated today; it cannot date the older MD.
    catalog = write_input_stage(tmp_path, cfg, generated_at="2026-06-26", if_changed=True)
    assert catalog["generated_at"] == "2026-06-26"
    assert paths.input_stage_page.read_bytes() == before
    assert (paths.input_stage_page.stat().st_ino, paths.input_stage_page.stat().st_mtime_ns) == (stat.st_ino, stat.st_mtime_ns)
    cache = paths.input_stage_catalog.read_bytes()
    cache_stat = paths.input_stage_catalog.stat()
    # Both artifacts now remain literally unchanged, at their separate dates.
    write_input_stage(tmp_path, cfg, generated_at="2026-06-27", if_changed=True)
    assert paths.input_stage_page.read_bytes() == before
    assert paths.input_stage_catalog.read_bytes() == cache
    assert (paths.input_stage_catalog.stat().st_ino, paths.input_stage_catalog.stat().st_mtime_ns) == (cache_stat.st_ino, cache_stat.st_mtime_ns)
    assert paths.input_stage_page.stat().st_mtime_ns == stat.st_mtime_ns
    # Default behavior still deliberately regenerates both outputs.
    catalog = write_input_stage(tmp_path, cfg, generated_at="2026-06-28")
    assert catalog["generated_at"] == "2026-06-28"
    assert paths.input_stage_page.read_bytes() != before
    assert b"updated_at: 2026-06-28" in paths.input_stage_page.read_bytes()


@pytest.mark.parametrize("change", ["date", "policy", "prose", "retarget", "source_marker", "mixed", "crlf", "missing"])
def test_incremental_write_never_normalizes_unsupported_publication(tmp_path, change):
    from wiki_core.input_stage import matching_input_stage_catalog, write_input_stage

    cfg = _fixture_repo(tmp_path)
    config_path = tmp_path / "memories/sources/config/team-handbook.md"
    config_path.write_text(config_path.read_text().replace(
        "target_pages:\n  - memories/example/index.md",
        "target_pages:\n  - memories/example/index.md\n  - memories/example/second.md"))
    paths = _published_stage(tmp_path, cfg)
    text = paths.input_stage_page.read_text()
    if change == "date":
        text = text.replace("updated_at: 2026-06-25", "updated_at: 20260625")
    elif change == "policy":
        text = text.replace("stale_after_days: 1", "stale_after_days: 90")
    elif change == "prose":
        text += "\nAdditional processing instruction.\n"
    elif change == "retarget":
        text = text.replace("[Team docs](../input-channels/team-docs.md)", "[Team docs](../different.md)")
    elif change == "source_marker":
        text = text.replace("[Team handbook](../sources/team-handbook.md)",
                            "[Team handbook](../sources/team-handbook.md)<!-- wiki-link-role.v9 navigation -->")
    elif change == "mixed":
        start = text.index("<!-- wiki-link-role.v1")
        end = text.index(" -->", start) + len(" -->")
        text = text[:start] + text[end:]
    elif change == "crlf":
        text = text.replace("\n", "\r\n")
    if change == "missing":
        paths.input_stage_page.unlink()
    else:
        paths.input_stage_page.write_bytes(text.encode())
    current = compile_input_stage(tmp_path, cfg, generated_at="2026-06-26")
    assert matching_input_stage_catalog(current, cfg, paths.input_stage_page.read_bytes()
                                        if paths.input_stage_page.exists() else b"") is None
    write_input_stage(tmp_path, cfg, generated_at="2026-06-26", if_changed=True)
    assert paths.input_stage_page.read_bytes() == render_input_stage_markdown(current, cfg).encode()


@pytest.mark.parametrize("change", ["status", "target", "language"])
def test_incremental_write_generates_new_publication_for_visible_input_change(tmp_path, change):
    from dataclasses import replace
    from wiki_core.input_stage import write_input_stage

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg, legacy=True)
    if change == "status":
        source = tmp_path / "memories/sources/team-handbook.md"
        source.write_text(source.read_text().replace("ingestion_state: unread", "ingestion_state: staged"))
    elif change == "target":
        config_path = tmp_path / "memories/sources/config/team-handbook.md"
        config_path.write_text(config_path.read_text().replace(
            "target_pages:\n  - memories/example/index.md",
            "target_pages:\n  - memories/example/index.md\n  - memories/example/new.md"))
    else:
        cfg = replace(cfg, language="es")
    write_input_stage(tmp_path, cfg, generated_at="2026-06-26", if_changed=True)
    assert b"updated_at: 2026-06-26" in paths.input_stage_page.read_bytes()
    assert "wiki-link-role.v1 change_target" in paths.input_stage_page.read_text()


def test_hidden_model_change_updates_json_at_its_real_date_not_markdown_date(tmp_path):
    from wiki_core.input_stage import matching_input_stage_cache, write_input_stage

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg)
    before = paths.input_stage_page.read_bytes()
    source = tmp_path / "memories/sources/team-handbook.md"
    source.write_text(source.read_text().replace("visibility: private_self", "visibility: public")
                      .replace("source_type: reference", "source_type: reference\nrefresh_cadence_days: 7"))
    current = compile_input_stage(tmp_path, cfg, generated_at="2026-06-26")
    assert matching_input_stage_cache(current, paths.input_stage_catalog.read_bytes()) is None
    catalog = write_input_stage(tmp_path, cfg, generated_at="2026-06-26", if_changed=True)
    assert paths.input_stage_page.read_bytes() == before
    assert catalog["generated_at"] == "2026-06-26"
    assert catalog["sources"][0]["privacy_boundary"] == "public"
    assert catalog["sources"][0]["refresh_cadence_days"] == "7"


def test_cli_json_uses_verified_catalog_date_after_hidden_model_change(tmp_path, monkeypatch, capsys):
    from scripts import wiki_input_stage as cli
    from wiki_core.input_stage import write_input_stage

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg)
    markdown_before = paths.input_stage_page.read_bytes()
    source = tmp_path / "memories/sources/team-handbook.md"
    source.write_text(source.read_text().replace("visibility: private_self", "visibility: public"))
    write_input_stage(tmp_path, cfg, generated_at="2026-06-26", if_changed=True)
    assert paths.input_stage_page.read_bytes() == markdown_before
    stored = json.loads(paths.input_stage_catalog.read_bytes())
    assert stored["generated_at"] == "2026-06-26"
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", "--format", "json"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out) == stored
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", "--format", "markdown"])
    assert cli.main() == 0
    assert capsys.readouterr().out.rstrip("\n") == markdown_before.decode().rstrip("\n")
    assert paths.input_stage_page.read_bytes() == markdown_before
    assert json.loads(paths.input_stage_catalog.read_bytes()) == stored


@pytest.mark.parametrize("corruption", ["model", "invalid_date", "invalid_json"])
def test_cli_json_never_trusts_unverified_catalog(tmp_path, monkeypatch, capsys, corruption):
    from scripts import wiki_input_stage as cli
    from wiki_core.input_stage import write_input_stage

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg)
    source = tmp_path / "memories/sources/team-handbook.md"
    source.write_text(source.read_text().replace("visibility: private_self", "visibility: public"))
    write_input_stage(tmp_path, cfg, generated_at="2026-06-26", if_changed=True)
    invalid = json.loads(paths.input_stage_catalog.read_bytes())
    if corruption == "model":
        invalid["sources"][0]["privacy_boundary"] = "private_self"
    else:
        invalid["generated_at"] = "20260626"
    paths.input_stage_catalog.write_text(
        "not JSON" if corruption == "invalid_json" else json.dumps(invalid, indent=2, sort_keys=True) + "\n")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", "--format", "json"])
    assert cli.main() == 0
    emitted = json.loads(capsys.readouterr().out)
    assert emitted["generated_at"] == "2026-06-25"  # Existing recompile fallback.
    assert emitted["sources"][0]["privacy_boundary"] == "public"
    assert emitted != invalid


@pytest.mark.parametrize("invalid_date", ["20260626", "not-a-date", 20260626])
def test_cli_json_without_markdown_rejects_invalid_cache_date(tmp_path, monkeypatch, capsys, invalid_date):
    from scripts import wiki_input_stage as cli

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg)
    paths.input_stage_page.unlink()
    invalid = json.loads(paths.input_stage_catalog.read_bytes())
    invalid["generated_at"] = invalid_date
    paths.input_stage_catalog.write_text(json.dumps(invalid, indent=2, sort_keys=True) + "\n")
    cache_before = paths.input_stage_catalog.read_bytes()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", "--format", "json"])
    assert cli.main() == 0
    emitted = json.loads(capsys.readouterr().out)
    assert emitted == compile_input_stage(tmp_path, cfg, generated_at=dt.date.today())
    assert paths.input_stage_catalog.read_bytes() == cache_before
    assert not paths.input_stage_page.exists()


def test_cli_json_without_markdown_retains_verified_cache_date(tmp_path, monkeypatch, capsys):
    from scripts import wiki_input_stage as cli

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg)
    paths.input_stage_page.unlink()
    cache_before = paths.input_stage_catalog.read_bytes()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", "--format", "json"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out) == json.loads(cache_before)
    assert paths.input_stage_catalog.read_bytes() == cache_before
    assert not paths.input_stage_page.exists()


def test_cli_json_without_markdown_rejects_unverified_model_date(tmp_path, monkeypatch, capsys):
    from scripts import wiki_input_stage as cli

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg)
    paths.input_stage_page.unlink()
    invalid = json.loads(paths.input_stage_catalog.read_bytes())
    invalid["sources"][0]["privacy_boundary"] = "public"
    paths.input_stage_catalog.write_text(json.dumps(invalid, indent=2, sort_keys=True) + "\n")
    cache_before = paths.input_stage_catalog.read_bytes()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", "--format", "json"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out) == compile_input_stage(tmp_path, cfg, generated_at=dt.date.today())
    assert paths.input_stage_catalog.read_bytes() == cache_before
    assert not paths.input_stage_page.exists()


def test_cli_checks_independent_output_dates_and_reports_actual_execution(tmp_path, monkeypatch, capsys):
    from scripts import wiki_input_stage as cli

    cfg = _fixture_repo(tmp_path)
    paths = _published_stage(tmp_path, cfg, legacy=True)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", *args])
        return cli.main()
    with pytest.raises(SystemExit) as invalid:
        run("--if-changed")
    assert invalid.value.code == 2
    capsys.readouterr()
    paths.input_stage_catalog.write_text('{"generated_at":"2099-01-01","sources":[]}')
    assert run("--check") == 1  # Contradictory model cannot date or validate MD.
    capsys.readouterr()
    assert run("--write", "--if-changed") == 0
    status = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert status["md_changed"] is False and status["catalog_changed"] is True
    assert status["md_publication_date"] == "2026-06-25"
    assert status["catalog_generation_date"] == dt.date.today().isoformat()
    assert dt.datetime.fromisoformat(status["executed_at"]).tzinfo is not None
    assert run("--check") == 0  # Different valid generation dates are supported.
    paths.input_stage_catalog.unlink()
    assert run("--check") == 0  # Existing policy: ignored cache is optional.


def test_incremental_publication_keeps_whole_time_hash_consumers_and_real_source_seeds(tmp_path):
    from wiki_core.config import load_config
    from wiki_core.freshness_impact import repository_report
    from wiki_core.input_stage import write_input_stage

    cfg = _fixture_repo(tmp_path)
    (tmp_path / "wiki.config.yaml").write_text(yaml.safe_dump(dict(
        contexts=["example"], default_context="example", root_entity=cfg.root_entity)))
    (tmp_path / ".gitignore").write_text("data/derived/\n")
    _write(tmp_path / "memories/index.md", "---\npage_id: synthetic-index\npage_type: moc\n"
           "updated_at: 2026-10-19\nstale_after_days: 30\n---\n# Synthetic index\n")
    paths = _published_stage(tmp_path, cfg, legacy=True)
    before = paths.input_stage_page.read_bytes()
    for name, claim in (("whole", "Uses this whole artifact"),
                        ("time", "Compilation published on2026-06-25"),
                        ("identity", "Expected SHA256=" + hashlib.sha256(before).hexdigest())):
        _write(tmp_path / f"memories/{name}.md", "---\npage_id: " + name +
               "\npage_type: project\nupdated_at: 2026-01-01\nstale_after_days: 1\n---\n" +
               claim + ": [input stage](system/input-stage.md).\n")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()
    git("init", "-q")
    git("config", "user.name", "Synthetic Fixture")
    git("config", "user.email", "fixture@example.invalid")
    git("add", ".")
    git("commit", "-qm", "synthetic original publication")
    base = git("rev-parse", "HEAD")
    def report():
        return repository_report(tmp_path, load_config(tmp_path), base, today=dt.date(2026, 10, 19))
    write_input_stage(tmp_path, cfg, generated_at="2026-10-19", if_changed=True)
    assert paths.input_stage_page.read_bytes() == before
    assert report()["ok"]  # Nothing was published; stale debt is still debt.
    consumers = {f"memories/{name}.md" for name in ("whole", "time", "identity")}
    write_input_stage(tmp_path, cfg, generated_at="2026-10-19")
    assert consumers <= {r["path"] for r in report()["pending_reviews"]}
    paths.input_stage_page.write_bytes(before)
    source = tmp_path / "memories/sources/team-handbook.md"
    source.write_text(source.read_text().replace("visibility: private_self", "visibility: public")
                      .replace("source_type: reference", "source_type: reference\nrefresh_cadence_days: 7"))
    catalog = write_input_stage(tmp_path, cfg, generated_at="2026-10-19", if_changed=True)
    result = report()
    assert paths.input_stage_page.read_bytes() == before
    assert "memories/sources/team-handbook.md" in result["seeds"]
    assert catalog["sources"][0]["privacy_boundary"] == "public"
    assert catalog["sources"][0]["refresh_cadence_days"] == "7"
    assert consumers <= {r["path"] for r in result["pending_reviews"]}


def _domain_source(tmp_path, context='tax'):
    path = tmp_path/'memories/sources/team-handbook.md'
    # Fixture source filename is selected by type rather than assumed ID/name.
    candidates = list((tmp_path/'memories/sources').glob('*.md'))
    path = next(p for p in candidates if 'page_type: source\n' in p.read_text())
    path.write_text(path.read_text().replace('context: example','context: '+context))
    return path


def _editorial_hub(tmp_path, relative, context='tax', parent='memories/index.md'):
    _write(tmp_path/relative, f'---\npage_id: {Path(relative).stem}-{Path(relative).parent.name}\npage_type: context_hub\ncontext: {context}\nmoc_parent: {parent}\n---\n# Domain hub\n')


def test_input_stage_production_resolves_root_then_nested_domain_hub_once(tmp_path, monkeypatch):
    from wiki_core import context_hubs
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, contexts=(*cfg.contexts, 'tax'))
    source = _domain_source(tmp_path)
    hub = 'memories/domains/finance/taxes/custom-hub.md'
    _editorial_hub(tmp_path, hub)
    # Same-context internal hub must not introduce ambiguity.
    _editorial_hub(tmp_path, 'memories/domains/finance/taxes/inside.md', parent=hub)
    # The chosen domain has no memories/tax/index.md, and its slug need not be
    # an ID of a protected context or a directory name.
    assert not (tmp_path/'memories/tax').exists()
    extra = source.with_name('second-source.md')
    extra.write_text(source.read_text().replace('page_id: source-', 'page_id: second-source-'))
    native = context_hubs.discover_context_hubs
    calls = []
    def counted(*args, **kwargs):
        calls.append(1)
        return native(*args, **kwargs)
    monkeypatch.setattr(context_hubs, 'discover_context_hubs', counted)
    catalog = compile_input_stage(tmp_path,cfg,generated_at='2026-06-25')
    assert calls == [1]
    for row in catalog['sources']:
        assert row['target_pages'][:2] == ['memories/example/index.md',hub]
    assert not any('hub unavailable' in warning for warning in catalog['warnings'])
    consumer = input_context_for_source(tmp_path,cfg,source.relative_to(tmp_path).as_posix())
    assert consumer['target_pages'][:2] == ['memories/example/index.md',hub]
    rendered = render_input_stage_markdown(catalog,cfg)
    assert hub in rendered
    fm = yaml.safe_load(rendered.split('---',2)[1])
    projection = next(r for r in fm['projection_inputs'] if r.get('page_types')==['context_hub'])
    assert projection['path_prefix']=='memories' and projection['fields']==['page_id','page_type','context','moc_parent']


@pytest.mark.parametrize('case', ['missing','ambiguous','cycle'])
def test_input_stage_missing_or_ambiguous_domain_never_silently_selects_hub(tmp_path,case):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, contexts=(*cfg.contexts, 'tax'))
    _domain_source(tmp_path)
    if case == 'ambiguous':
        _editorial_hub(tmp_path,'memories/nested/first.md')
        _editorial_hub(tmp_path,'memories/nested/second.md')
    elif case == 'cycle':
        _editorial_hub(tmp_path,'memories/nested/first.md',parent='memories/nested/second.md')
        _editorial_hub(tmp_path,'memories/nested/second.md',parent='memories/nested/first.md')
    catalog = compile_input_stage(tmp_path,cfg)
    row = catalog['sources'][0]
    assert row['target_pages'][0]=='memories/example/index.md'
    assert not any(p.startswith('memories/nested/') for p in row['target_pages'])
    assert any('context tax: context hub unavailable' in w for w in catalog['warnings'])
    if case == 'ambiguous':
        assert any('multiple context hubs' in w for w in catalog['warnings'])
    if case == 'cycle':
        assert any('cyclic context hub ancestry' in w for w in catalog['warnings'])


@pytest.mark.parametrize('memory_root', ['/tmp','../outside','memories/../outside'])
def test_input_stage_invalid_memory_path_rejected_before_page_read(tmp_path,monkeypatch,memory_root):
    from wiki_core import input_stage
    cfg = _fixture_repo(tmp_path)
    cfg.paths['memory_root']=memory_root
    monkeypatch.setattr(input_stage,'_read_page',lambda *a: pytest.fail('unsafe page read'))
    with pytest.raises(ValueError,match='unsafe context memory root'):
        compile_input_stage(tmp_path,cfg)


def test_input_stage_keeps_declared_flat_context_hub(tmp_path):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, contexts=(*cfg.contexts, 'tax'))
    _domain_source(tmp_path)
    _editorial_hub(tmp_path,'memories/tax/index.md')
    catalog = compile_input_stage(tmp_path,cfg)
    assert catalog['sources'][0]['target_pages'][:2] == ['memories/example/index.md','memories/tax/index.md']


def test_input_stage_symlink_memory_root_rejected_before_page_read(tmp_path, monkeypatch):
    from wiki_core import input_stage
    cfg = _fixture_repo(tmp_path)
    memory = tmp_path/'memories'
    saved = tmp_path/'original-memories'
    memory.rename(saved)
    memory.symlink_to(saved,target_is_directory=True)
    monkeypatch.setattr(input_stage,'_read_page',lambda *a: pytest.fail('symlink memory read'))
    with pytest.raises(ValueError,match='unsafe context memory root'):
        compile_input_stage(tmp_path,cfg)


@pytest.mark.parametrize('registered', [False, True])
def test_administrative_default_requires_hub_only_when_registered_domain(tmp_path, registered):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, default_context='administration')
    if registered:
        cfg = replace(cfg, contexts=(*cfg.contexts, 'administration'))
    _domain_source(tmp_path,context='administration')
    catalog = compile_input_stage(tmp_path,cfg)
    warnings = [w for w in catalog['warnings'] if 'context administration:' in w]
    assert bool(warnings) is registered
    if registered:
        assert any('hub unavailable' in w for w in warnings)
    assert catalog['sources'][0]['target_pages'][0] == 'memories/example/index.md'


def test_ambiguous_administrative_hub_is_reported_and_never_selected(tmp_path):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, default_context='administration')
    _domain_source(tmp_path,context='administration')
    _editorial_hub(tmp_path,'memories/admin/first.md',context='administration')
    _editorial_hub(tmp_path,'memories/admin/second.md',context='administration')
    catalog = compile_input_stage(tmp_path,cfg)
    assert any('multiple context hubs' in w for w in catalog['warnings'])
    assert not any(p.startswith('memories/admin/') for p in catalog['sources'][0]['target_pages'])


def test_unexpected_source_context_is_reported_without_inventing_domain(tmp_path):
    cfg = _fixture_repo(tmp_path)
    _domain_source(tmp_path,context='unregistered')
    _editorial_hub(tmp_path,'memories/elsewhere/hub.md',context='unregistered')
    catalog=compile_input_stage(tmp_path,cfg)
    assert any('context unregistered: undeclared editorial context' == w for w in catalog['warnings'])
    assert 'memories/elsewhere/hub.md' not in catalog['sources'][0]['target_pages']


@pytest.mark.parametrize('metadata', [
    {'page_type':'context_hub','context':'other','page_id':'wrong'},
    {'page_type':'context_hub','context':'tax'},
    {'page_type':'context_hub','context':'tax','page_id':'   '},
    {'page_type':'context_hub','context':'tax','page_id':123},
    {'page_type':'context_hub','context':'tax','page_id':['invalid-id']},
    {'page_type':'context_hub','context':['tax'],'page_id':'invalid-context'},
    {'page_type':'context_hub','context':'tax','page_id':'bad\nidentifier'},
])
def test_input_stage_never_promotes_ineligible_named_fallback(tmp_path, metadata):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, contexts=(*cfg.contexts, 'tax'))
    source = _domain_source(tmp_path)
    fallback = 'memories/tax/index.md'
    _write(tmp_path/fallback,'---\n'+yaml.safe_dump(metadata)+'---\n# Ineligible fallback\n')
    catalog = compile_input_stage(tmp_path,cfg)
    assert fallback not in catalog['sources'][0]['target_pages']
    assert any('context tax: context hub unavailable' in w for w in catalog['warnings'])
    consumer = input_context_for_source(tmp_path,cfg,source.relative_to(tmp_path).as_posix())
    assert fallback not in consumer['target_pages']


def test_input_stage_malformed_frontmatter_fallback_remains_missing(tmp_path):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, contexts=(*cfg.contexts, 'tax'))
    _domain_source(tmp_path)
    _write(tmp_path/'memories/tax/index.md','---\npage_type: context_hub\ncontext: tax\npage_id: [unterminated\n---\n')
    catalog=compile_input_stage(tmp_path,cfg)
    assert 'memories/tax/index.md' not in catalog['sources'][0]['target_pages']
    assert any('context tax: context hub unavailable' in w for w in catalog['warnings'])


def test_flat_root_entity_exception_requires_explicit_configuration(tmp_path):
    cfg = _fixture_repo(tmp_path)
    cfg = replace(cfg, root_entity={**cfg.root_entity,'page':''})
    catalog=compile_input_stage(tmp_path,cfg)
    # The discovered root remains the first root target, but cannot silently
    # satisfy the configured domain's separate hub requirement by its filename.
    assert catalog['sources'][0]['target_pages']==['memories/example/index.md']
    assert any('context example: context hub unavailable' in w for w in catalog['warnings'])


def test_anchor_bundles_follow_destination_chain_and_reject_unknown_ids(tmp_path: Path) -> None:
    cfg = _fixture_repo(tmp_path)
    _write(tmp_path / 'memories/perspectives/finance.md',
           '---\npage_id: perspective-finance\npage_type: perspective\n---\n# Finance\n')
    _write(tmp_path / 'memories/perspectives/operations.md',
           '---\npage_id: perspective-operations\npage_type: perspective\n---\n# Operations\n')
    _write(tmp_path / 'memories/other/index.md',
           '---\npage_id: other\npage_type: context_hub\n'
           'moc_parent: memories/example/index.md\n'
           'perspective_bundle_required: [perspective-operations]\n---\n# Other\n')
    _write(tmp_path / 'memories/company/index.md',
           '---\npage_id: company\npage_type: context_hub\ncontext: example\n'
           'moc_parent: memories/example/index.md\n'
           'perspective_bundle_optional: [perspective-finance]\n---\n# Company\n')
    _write(tmp_path / 'memories/company/project.md',
           '---\npage_id: project\npage_type: project\n'
           'moc_parent: company\n'
           'perspective_bundle_required: [perspective-finance]\n---\n# Project\n')
    _write(tmp_path / 'memories/company/output.md',
           '---\npage_id: output\npage_type: claim\nmoc_parent: project\n---\n# Output\n')
    config = tmp_path / 'memories/sources/config/team-handbook.md'
    config.write_text(config.read_text().replace('  - memories/example/index.md\n---',
                                                 '  - memories/company/output.md\n---'))
    source = compile_input_stage(tmp_path, cfg)['sources'][0]
    required = source['resolved_perspectives']['required']
    assert {'perspective-identity-intent', 'perspective-artifacts-evidence',
            'perspective-roles-relationships', 'perspective-systems-processes',
            'perspective-finance'} <= set(required)
    assert 'perspective-finance' not in source['resolved_perspectives']['optional']
    assert 'perspective-operations' not in required
    assert 'perspective-finance' in input_context_for_source(tmp_path, cfg, 'source-team-handbook')['perspectives_required']
    project = tmp_path / 'memories/company/project.md'
    project.write_text(project.read_text().replace('perspective-finance', 'perspective-missing'))
    with pytest.raises(ValueError, match='unknown perspective id.*perspective-missing'):
        compile_input_stage(tmp_path, cfg)


@pytest.mark.parametrize("option", ["--write", "--check", "--ready"])
def test_cli_names_a_perspective_without_a_page_and_how_to_create_it(tmp_path, monkeypatch, capsys, option):
    from scripts import wiki_input_stage as cli

    cfg = _fixture_repo(tmp_path)
    (tmp_path / "memories/example/area.md").write_text(
        "---\npage_id: area\npage_type: context_hub\nperspective_bundle_required: [perspective-missing]\n---\n# Area\n")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda root: cfg)
    monkeypatch.setattr(sys, "argv", ["wiki_input_stage.py", option])
    assert cli.main() == 1
    said = capsys.readouterr().err
    assert said.startswith("ERROR: memories/example/area.md: unknown perspective id(s): perspective-missing")
    assert " --type perspective --title " in said


def test_root_aqal_perspectives_cannot_be_skipped(tmp_path: Path) -> None:
    from wiki_core.source_config import merge_perspectives

    cfg = _fixture_repo(tmp_path)
    config = tmp_path / 'memories/sources/config/team-handbook.md'
    config.write_text(config.read_text().replace(
        'perspectives_optional:\n',
        'perspectives_skip_with_reason: [perspective-identity-intent]\nperspectives_optional:\n'))
    source = compile_input_stage(tmp_path, cfg)['sources'][0]
    resolved = source['resolved_perspectives']
    assert 'perspective-identity-intent' in resolved['required']
    assert 'perspective-identity-intent' not in resolved['skipped']
    required, _ = merge_perspectives(source['source_config'], required=[], optional=[],
                                     root_required=resolved['required'])
    assert 'perspective-identity-intent' in required
