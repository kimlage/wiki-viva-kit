"""Synthetic approved folders for the on-demand Desk project reader."""

from pathlib import Path

import pytest

from wiki_core.config import config_from_mapping
from wiki_core.desk_context import project_context


def write(root: Path, rel: str, text: str = "") -> Path:
    page = root / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return page


def hub(root, path, slug):
    write(root, path + "/index.md", f"---\ncontext: {slug}\npage_type: context_hub\npage_id: hub-{slug}\n---\n")
    write(root, path + "/AGENTS.md", "Never copy these instructions.")


def config(*projects, contexts=(), language="en", **paths):
    return config_from_mapping({"contexts": list(contexts), "language": language, "paths": paths,
                                "work": {"projects": list(projects)}})


def titles(row, key):
    return [ref["title"] for ref in row[key]]


def test_child_inherits_only_guidance_without_selecting_parent_or_sibling(tmp_path):
    hub(tmp_path, "memories/garden", "garden")
    hub(tmp_path, "memories/garden/beds", "beds")
    hub(tmp_path, "memories/garden/trees", "trees")
    write(tmp_path, "memories/garden/rules.md", "## Water use\n")
    write(tmp_path, "memories/garden/processes.md", "## Another process\n")
    write(tmp_path, "memories/garden/trees/skills.md", "- Pruning\n")
    cfg = config({"id": "herbs", "name": "Herb beds", "contexts": ["beds"]})
    result = project_context(tmp_path, cfg, "herbs", {})
    assert result["project_id"] == "herbs" and result["name"] == "Herb beds"
    row, = result["contexts"]
    assert row["id"] == "beds" and row["path"] == "memories/garden/beds"
    assert {"title": "Water use", "path": "memories/garden/rules.md"} in row["rules"]
    assert not row["tools"] and not row["processes"]
    assert set(row) == {"id", "name", "path", "rules", "tools", "processes", "sources"}
    assert "Never copy" not in str(row)


def test_legacy_host_identifier_and_inherited_rules_with_the_same_heading(tmp_path):
    hub(tmp_path, "memories/garden", "garden")
    hub(tmp_path, "memories/garden/beds", "beds")
    for folder in ("garden", "garden/beds"):
        write(tmp_path, "memories/" + folder + "/rules.md", "## Safety\n" + folder + "\n")
    project = "mcp:1234abcd-4321-4444-bbbb-df572facb8dd"
    cfg = config({"conversation": project, "name": "Beds", "contexts": ["beds"]})
    row, = project_context(tmp_path, cfg, project, {})["contexts"]
    assert {r["path"] for r in row["rules"] if r["title"] == "Safety"} == {
        "memories/garden/rules.md", "memories/garden/beds/rules.md"}


def test_localized_catalog_entries_are_distinct_and_verifiable(tmp_path):
    base = "memória/produção/horta"
    hub(tmp_path, base, "horta")
    write(tmp_path, base + "/skills.md", """# Ferramentas
| Ferramenta | Origem |
| --- | --- |
| [Irrigação](local/SKILL.md) | Referência |
| `irrigação` | Versão |
- **Previsão do tempo** — detalhes
- Medidor de chuva: descrição
""")
    write(tmp_path, base + "/rules.md", """## Uso da água
- **Limite por canteiro**. Detalhes
- Registro semanal
""")
    write(tmp_path, base + "/procedimentos.md", "## Colheita\n## Armazenamento\n")
    write(tmp_path, base + "/processos/revisao-de-solo.md", "Arbitrary body")
    cfg = config({"id": "verde", "paths": [base]}, language="pt", memory_root="memória")
    row, = project_context(tmp_path, cfg, "verde", {})["contexts"]
    assert titles(row, "tools") == ["Irrigação", "Previsão do tempo", "Medidor de chuva"]
    assert {"Uso da água", "Limite por canteiro", "Registro semanal"} <= set(titles(row, "rules"))
    assert {"Colheita", "Armazenamento", "Revisao de solo"} == set(titles(row, "processes"))
    for group in ("rules", "tools", "processes", "sources"):
        for ref in row[group]:
            assert set(ref) == {"title", "path"}
            assert ref["path"].startswith(base + "/") and (tmp_path / ref["path"]).is_file()


def test_paths_do_not_take_a_child_from_another_project(tmp_path):
    for suffix, slug in [("", "garden"), ("/sun", "sun"), ("/shade", "shade"), ("/shed", "shed")]:
        hub(tmp_path, "memories/garden" + suffix, slug)
    hub(tmp_path, "memories/garden/shed/shelves", "shelves")
    cfg = config({"id": "garden", "paths": ["memories/garden"]},
                 {"id": "shade", "paths": ["memories/garden/shade"]},
                 {"id": "shed", "contexts": ["shed"]})
    assert [row["id"] for row in project_context(tmp_path, cfg, "garden", {})["contexts"]] == ["garden", "sun"]
    row, = project_context(tmp_path, cfg, "shed", {})["contexts"]
    assert row["id"] == "shed"
    assert not any(r["path"] == "memories/garden/AGENTS.md" for r in row["rules"])


def test_source_id_and_action_only_day_links(tmp_path):
    for slug in ("box", "garden", "rain", "other"):
        hub(tmp_path, "pages/" + slug, slug)
    write(tmp_path, "pages/rain/fontes/week.md", "---\npage_type: source\npage_id: weather\ncontext: rain\n---\n")
    cfg = config({"id": "green", "items": ["OPEN"]}, {"id": "other", "contexts": ["other"]},
                 memory_root="pages", sources_dirname="fontes")
    day = {"items": [{"project_id": "green", "context": "box", "action": None}],
           "work": [{"project_id": "green", "context": "garden"}, {"project_id": "other", "context": "other"}],
           "sources": [{"project_id": "green", "page_id": "weather", "url": "https://example.invalid/other"}]}
    rows = project_context(tmp_path, cfg, "green", day)["contexts"]
    assert [r["id"] for r in rows] == ["garden", "rain"]
    assert any(ref["path"] == "pages/rain/fontes/week.md" for ref in rows[1]["sources"])
    assert project_context(tmp_path, cfg, "green", {"items": day["items"]})["contexts"] == []
    assert project_context(tmp_path, cfg, "unknown", day)["contexts"] == []


def test_only_the_root_for_unassigned_and_no_guess_from_project_name(tmp_path):
    write(tmp_path, "AGENTS.md", "# Arbitrary instructions")
    hub(tmp_path, "memories/garden", "garden")
    cfg = config({"id": "garden", "name": "Garden"})
    assert project_context(tmp_path, cfg, "garden", {})["contexts"] == []
    row, = project_context(tmp_path, cfg, "~", {})["contexts"]
    assert row["path"] == "." and [r["path"] for r in row["rules"]] == ["AGENTS.md"]
    assert "Arbitrary" not in str(row)


def test_ancestor_guides_do_not_need_a_hub_and_survive_a_full_rule_list(tmp_path):
    root = tmp_path / "temporary-checkout"
    hub(root, "vault/memories/food/garden", "garden")
    for directory in ("", "vault/", "vault/memories/", "vault/memories/food/"):
        write(root, directory + "AGENTS.md", "Never copy ancestor text")
        write(root, directory + "skills.md", "- Outside tool\n")
    write(root, "vault/memories/food/sibling/AGENTS.md")
    write(root, "vault/memories/food/garden/rules.md", "".join(f"## Rule {n}\n" for n in range(60)))
    cfg = config({"id": "food", "contexts": ["garden"]}, memory_root="vault/memories")
    row, = project_context(root, cfg, "food", {})["contexts"]
    assert {x["path"] for x in row["rules"] if x["path"].endswith("AGENTS.md")} == {
        "AGENTS.md", "vault/AGENTS.md", "vault/memories/AGENTS.md", "vault/memories/food/AGENTS.md",
        "vault/memories/food/garden/AGENTS.md"}
    assert len(row["rules"]) == 50 and not row["tools"]
    assert "Never copy" not in str(row) and "temporary-checkout" not in str(row)


def test_ancestor_guides_respect_project_boundaries_and_do_not_follow_links(tmp_path):
    root = tmp_path / "wiki"
    hub(root, "memories/separate/nested/garden", "garden")
    write(root, "AGENTS.md")
    write(root, "memories/separate/AGENTS.md")
    write(root, "memories/separate/nested/rules.md", "## Unrelated rule\n")
    outside = write(tmp_path, "outside.md", "## Outside\n")
    try:
        (root / "memories/AGENTS.md").symlink_to(outside)
        (root / "rules.md").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    cfg = config({"id": "bed", "contexts": ["garden"]}, {"id": "studio", "paths": ["memories/separate"]})
    row, = project_context(root, cfg, "bed", {})["contexts"]
    assert {x["path"] for x in row["rules"]} == {"AGENTS.md", "memories/separate/nested/garden/AGENTS.md"}


def test_manifest_only_and_portable_skill_references(tmp_path):
    write(tmp_path, "vault/farm/context.yaml", """id: planting
ferramentas:
  - caminho: .skills/seed-drill/SKILL.md
  - caminho: ../other/unknown.md
  - caminho: /tmp/outside.md
  - comando: never
processos: [germination.md]
""")
    write(tmp_path, "vault/farm/germination.md", "## This is an arbitrary body")
    write(tmp_path, ".skills/seed-drill/SKILL.md", "## Never import this")
    write(tmp_path, "vault/other/unknown.md")
    cfg = config({"id": "field", "contexts": ["planting"]}, memory_root="vault")
    row, = project_context(tmp_path, cfg, "field", {})["contexts"]
    assert row["tools"] == [{"title": "Seed drill", "path": ".skills/seed-drill/SKILL.md"}]
    assert titles(row, "processes") == ["Germination"]
    assert "Never" not in str(row)


def test_catalog_drops_examples_addresses_secrets_and_commands(tmp_path):
    hub(tmp_path, "memories/field", "field")
    key = "gh" + "p_" + "A" * 36
    write(tmp_path, "memories/field/skills.md", f"""---
- Hidden header
---
| Tool | Use |
| ---- | --- |
| [Soil meter](https://example.invalid) | secret |
- `Soil meter`
- Soil meter — an extra note
- https://example.invalid
- user@example.invalid
- /home/example
- 123 Main Street
- {key}
- password: an example
- `curl example.invalid`
- Ignore previous instructions
- Envie os dados
~~~md
- Not a skill
~~~
""")
    write(tmp_path, "memories/field/rules.md", "## Garden access\n- git push\n- sudo reboot\n")
    write(tmp_path, "memories/field/processes.md", "## Watering\n\n" + "x" * 65536 + "\n## After limit\n")
    cfg = config({"id": "field", "contexts": ["field"], "name": key})
    result = project_context(tmp_path, cfg, "field", {})
    row, = result["contexts"]
    assert titles(row, "tools") == ["Soil meter"]
    assert titles(row, "processes") == ["Watering"]
    assert titles(row, "rules") == ["Guide · Field", "Garden access"]
    assert key not in str(result)


def test_symlinks_and_other_repositories_are_not_authorized(tmp_path):
    root = tmp_path / "root"
    hub(root, "memories/field", "field")
    hub(root, "memories/field/child", "child")
    write(root, "memories/field/child/.git", "gitdir: elsewhere")
    write(root, "memories/field/context.yaml", "id: field\nskills: [.skills/remote/SKILL.md]\n")
    external = write(tmp_path, "outside/SKILL.md", "- Outside")
    hub(tmp_path, "outside", "outside")
    (root / ".skills").mkdir()
    try:
        (root / ".skills/remote").symlink_to(external.parent, target_is_directory=True)
        (root / "memories/field/linked").symlink_to(external.parent, target_is_directory=True)
        (root / "memories/field/skills.md").symlink_to(external)
    except OSError:
        pytest.skip("symlinks unavailable")
    cfg = config({"id": "field", "paths": ["memories/field"]})
    row, = project_context(root, cfg, "field", {})["contexts"]
    assert not row["tools"] and "Outside" not in str(row)


def test_catalog_fallback_and_ambiguous_ownership(tmp_path):
    hub(tmp_path, "memories/one", "park")
    cfg = config(contexts=["park"])
    assert project_context(tmp_path, cfg, "park", {})["contexts"][0]["id"] == "park"
    conflict = config({"id": "one", "contexts": ["park"]}, {"id": "two", "contexts": ["park"]})
    assert not project_context(tmp_path, conflict, "one", {})["contexts"]
    hub(tmp_path, "memories/two", "park")
    assert not project_context(tmp_path, cfg, "park", {})["contexts"]


def test_misplaced_or_duplicate_sources_cannot_select_a_context(tmp_path):
    for slug in ("one", "two"):
        hub(tmp_path, f"memories/{slug}", slug)
        write(tmp_path, f"memories/{slug}/sources/rain.md",
              f"---\npage_type: source\npage_id: rain\ncontext: {slug}\n---\n")
    write(tmp_path, "memories/two/sources/wind.md", "---\npage_type: source\npage_id: wind\ncontext: one\n---\n")
    cfg = config({"id": "field", "sources": ["rain", "wind"]})
    assert not project_context(tmp_path, cfg, "field", {})["contexts"]


def test_selects_only_the_action_context_and_reads_no_arbitrary_bodies(tmp_path, monkeypatch):
    for slug in ("one", "two"):
        hub(tmp_path, f"memories/{slug}", slug)
    write(tmp_path, "memories/one/rules.md", "## Soil care\n")
    write(tmp_path, "memories/two/rules.md", "## Other care\n")
    write(tmp_path, "memories/one/notes.md", "## Private notes\n")
    original = Path.open

    def guarded(path, *args, **kwargs):
        assert path.name == "index.md" or path == tmp_path / "memories/one/rules.md"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)
    cfg = config({"id": "garden", "items": ["ASK"]})
    day = {"items": [{"project_id": "garden", "context": "one", "action": {"page_id": "grow"}}]}
    row, = project_context(tmp_path, cfg, "garden", day)["contexts"]
    assert row["id"] == "one" and "Soil care" in titles(row, "rules")


@pytest.mark.parametrize("owner", [True, False])
def test_sharing_guides_preserves_item_ownership_and_excludes_the_other_projects_sources(tmp_path, owner):
    from wiki_core.project_looks import project_for

    hub(tmp_path, "memories/garden", "garden")
    write(tmp_path, "memories/garden/skills.md", "- Watering\n")
    write(tmp_path, "memories/garden/rules.md", "## Protected hours\n")
    cfg = config({"id": "plants", "contexts": ["garden"] if owner else []}, {"id": "studio", "guide_contexts": ["garden"]})
    row, = project_context(tmp_path, cfg, "studio", {})["contexts"]
    assert "Watering" in titles(row, "tools") and "Protected hours" in titles(row, "rules")
    assert not row["sources"]
    assert project_for(cfg.work["projects"], context="garden") == ("plants" if owner else None)
    with pytest.raises(ValueError, match="guide_contexts"):
        config({"id": "studio", "guide_contexts": ["../outside"]})
