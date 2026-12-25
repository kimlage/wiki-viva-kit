"""One page holds the source and its rules: its ``config_ref`` is its own path."""
from pathlib import Path

import pytest

from tests.test_explicit_ingestion_context import AQAL, packet_for, selected_repo, write_aqal  # noqa: F401
from tests.test_folder_policy_core import git, repo, write  # noqa: F401
from tests.test_protected_ingestion import prepared_repo  # noqa: F401
from wiki_core.config import WikiConfig
from wiki_core.ingest.explicit_context import connected_ingestion_selection, resolve_explicit_ingestion_context
from wiki_core.source_config import find_source_config

ONE_PAGE = ("---\npage_id: source-a\npage_type: source\nconfig_ref: {ref}\ninput_channel_ref: channel-a\n"
            "perspectives_required:\n  - source-lens\ntarget_pages:\n  - target.md\n---\n# Source A\n")


def approve(root: Path, message: str) -> str:
    git(root, "add", ".")
    git(root, "commit", "-qm", message)
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return git(root, "rev-parse", "HEAD")


def test_find_source_config_accepts_the_source_itself(tmp_path: Path) -> None:
    write(tmp_path, "memories/sources/a.md", ONE_PAGE.format(ref="memories/sources/a.md"))
    found = find_source_config(tmp_path, WikiConfig(contexts=("x",)), "memories/sources/a.md")
    assert (found["path"], found["page_id"]) == ("memories/sources/a.md", "source-a")
    assert (found["input_channel_ref"], found["perspectives_required"]) == ("channel-a", ["source-lens"])


def test_find_source_config_accepts_another_source(tmp_path: Path) -> None:
    write(tmp_path, "memories/sources/common.md", ONE_PAGE.format(ref="memories/sources/common.md"))
    write(tmp_path, "memories/sources/talk.md",
          "---\npage_id: talk\npage_type: source\nconfig_ref: memories/sources/common.md\n---\n# Talk\n")
    found = find_source_config(tmp_path, WikiConfig(contexts=("x",)), "memories/sources/talk.md")
    assert found["page_id"] == "source-a"


def test_guarded_selection_uses_the_source_as_its_own_configuration(selected_repo) -> None:
    root, config = selected_repo
    write(root, "source-page.md", ONE_PAGE.format(ref="source-page.md"))
    approve(root, "one page")
    selection = {"source_page": "source-page.md", "input_channel": "channel.md", "omit_root_entity": True}
    packet = packet_for(root, selection)
    chosen = connected_ingestion_selection(packet, selection)
    assert "source_config" not in chosen and chosen["target_pages"] == ["target.md"]
    resolved = resolve_explicit_ingestion_context(packet, selection, config)
    assert resolved["source_config"]["path"] == "source-page.md"
    assert "source-lens" in resolved["perspectives_required"]
    assert resolved["source_config_association"] == "declared_reference_matched"
    assert [gap for gap in resolved["context_omissions"] if "target.md" in gap] == [
        "Source target target.md not selected."]


def test_protected_ingestion_reads_the_page_that_holds_its_own_rules(prepared_repo) -> None:
    from wiki_core.coordination_context import CoordinationBinding
    from wiki_core.ingest.protected import prepare

    root, _ = prepared_repo
    ref = "memories/sources/synthetic.md"
    lenses = write_aqal(root)
    for name in ("source-lens", "channel-lens"):
        lenses[name] = f"memories/lenses/{name}.md"
        write(root, lenses[name], f"---\npage_id: {name}\npage_type: perspective\n---\n# Lens\n")
    write(root, "memories/channel.md", "---\npage_id: channel-a\npage_type: input_channel\n"
          "perspectives_required: [channel-lens]\n---\n# Channel\n")
    write(root, ref, f"---\npage_id: source-a\npage_type: source\nconfig_ref: {ref}\ninput_channel_ref: channel-a\n"
          "perspectives_required: [source-lens]\n---\n# Source A\n")
    sha = approve(root, "one page")
    for source_ref in ("source.txt", ref):
        request = prepare(
            root, CoordinationBinding((".",), "refs/remotes/origin/main", "wiki.config.yaml"),
            context_id=".", approved_revision=sha, entry_folder=".", entry_index="index.md",
            source_ref=source_ref, source_context="synthetic", perspective_refs=lenses,
            context_selection={"source_page": ref, "input_channel": "memories/channel.md",
                               "omit_root_entity": True})["request"]
        assert request["perspectives_required"] == [*AQAL, "channel-lens", "source-lens"]


def test_a_changed_copy_of_the_page_does_not_bring_its_own_rules() -> None:
    from types import SimpleNamespace
    from wiki_core.ingest.protected import _validate_source_context

    rules = {"path": "source-page.md", "page_id": "source-a", "perspectives_required": ["source-lens"]}
    projected = {"source_config": rules, "input_channel": {"path": "channel.md", "page_id": "channel-a"},
                 "perspectives_required": [*AQAL, "channel-lens", "source-lens"]}
    text = ONE_PAGE.format(ref="source-page.md")
    _validate_source_context(SimpleNamespace(text=text), projected)
    with pytest.raises(ValueError, match="source perspectives require explicit qualification"):
        _validate_source_context(SimpleNamespace(text=text.replace("source-lens", "channel-lens")), projected)


def test_input_stage_follows_the_rules_in_the_page_of_the_source(tmp_path: Path) -> None:
    import datetime as dt

    from tests.test_input_stage import _fixture_repo
    from wiki_core.information_impact import evaluate_information_impact
    from wiki_core.information_relations import authored_graph
    from wiki_core.input_stage import compile_input_stage, render_input_stage_markdown
    from wiki_core.paths import WikiPaths

    today = dt.date(2026, 6, 25)
    config = _fixture_repo(tmp_path)
    ref, old = "memories/sources/team-handbook.md", "memories/sources/config/team-handbook.md"
    two_pages = compile_input_stage(tmp_path, config, generated_at=today)["sources"][0]
    rules = (tmp_path / old).read_text().split("source_refs:\n  - source-team-handbook\n")[1].split("---")[0]
    (tmp_path / old).unlink()
    (tmp_path / ref).write_text((tmp_path / ref).read_text().replace(
        f"config_ref: {old}\n", f"config_ref: {ref}\n{rules}"))

    catalog = compile_input_stage(tmp_path, config, generated_at=today)
    source = catalog["sources"][0]
    assert not [warning for warning in catalog["warnings"] if warning.startswith(ref)]
    assert source["source_config"]["path"] == ref
    for key in ("input_channel", "resolved_perspectives", "target_pages", "quadrants", "input_status"):
        assert source[key] == two_pages[key]

    stage = WikiPaths(tmp_path, config).input_stage_page
    stage.parent.mkdir(parents=True, exist_ok=True)
    stage.write_text(render_input_stage_markdown(catalog, config))
    base = authored_graph(tmp_path, config)
    (tmp_path / ref).write_text((tmp_path / ref).read_text().replace("  - perspective-project\n", ""))
    report = evaluate_information_impact(authored_graph(tmp_path, config), base, {ref}, today=today)
    assert stage.relative_to(tmp_path).as_posix() in {row["path"] for row in report["included"]}
