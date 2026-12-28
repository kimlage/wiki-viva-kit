"""One page holds the source and its rules: its ``config_ref`` is its own path."""
from pathlib import Path
import pytest

def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

from wiki_core.config import WikiConfig
from wiki_core.source_config import find_source_config

ONE_PAGE = ("---\npage_id: source-a\npage_type: source\nconfig_ref: {ref}\ninput_channel_ref: channel-a\n"
            "perspectives_required:\n  - source-lens\ntarget_pages:\n  - target.md\n---\n# Source A\n")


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


# What the template put after the empty value, in the line that the author fills.
COMMENT = "          # the page that carries this source's `recipe:` block"


@pytest.mark.parametrize("comment", ["", COMMENT], ids=["template", "older template"])
@pytest.mark.parametrize("quote", ['"', ""], ids=["quoted", "plain"])
def test_a_new_source_is_configured_when_only_its_values_are_filled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, comment: str, quote: str,
) -> None:
    from scripts import wiki_new
    from tests.test_wiki_new import _authoring_repo
    from wiki_core.config import load_config
    from wiki_core.input_stage import compile_input_stage, render_input_stage_markdown

    root = _authoring_repo(tmp_path)
    (root / "wiki.config.yaml").write_text((root / "wiki.config.yaml").read_text() + (
        "root_entity:\n  perspective_bundle:\n    required: []\n    optional: []\n"))
    write(root, "memories/system/channel.md", "---\npage_id: channel-a\npage_type: input_channel\n---\n# Channel\n")
    ref = "memories/sources/greenhouse-notes.md"
    monkeypatch.setattr(wiki_new, "ROOT", root)
    monkeypatch.setattr("sys.argv", ["wiki_new.py", "--type", "source", "--title", "Greenhouse notes",
                                     "--context", "system", "--output", ref])
    assert wiki_new.main() == 0

    text = (root / ref).read_text(encoding="utf-8")
    for field, empty, value in (("config_ref", '""', f"{quote}{ref}{quote}{comment}"),
                                ("input_channel_ref", '""', f"{quote}channel-a{quote}"),
                                ("perspectives_required", "[]", "\n  - source-lens")):
        assert text.count(f"\n{field}: {empty}") == 1
        text = text.replace(f"\n{field}: {empty}", f"\n{field}: {value}".replace(": \n", ":\n"))
    write(root, ref, text)

    config = load_config(root)
    catalog = compile_input_stage(root, config, generated_at="2026-06-25")
    assert not [warning for warning in catalog["warnings"] if warning.startswith(ref)]
    [source] = catalog["sources"]
    assert (source["input_status"], source["source_config"]["path"]) == ("configured", ref)
    assert source["resolved_perspectives"]["required"][-1] == "source-lens"
    rows = [line for line in render_input_stage_markdown(catalog, config).splitlines()
            if line.startswith("| [Greenhouse notes]")]
    assert rows and all("| `configured` |" in row for row in rows)


def test_a_header_with_a_date_that_does_not_exist_still_has_its_rules(tmp_path: Path) -> None:
    write(tmp_path, "memories/sources/a.md", ONE_PAGE.format(ref="memories/sources/a.md\nupdated_at: 2026-02-30"))
    assert find_source_config(tmp_path, WikiConfig(contexts=("x",)), "memories/sources/a.md")["page_id"] == "source-a"


def test_a_config_ref_that_names_a_folder_has_no_rules(tmp_path: Path) -> None:
    config, source, folder = WikiConfig(contexts=("x",)), "memories/sources/a.md", "memories/sources/a-folder.md"
    write(tmp_path, source, ONE_PAGE.format(ref=folder))
    (tmp_path / folder).mkdir()
    assert find_source_config(tmp_path, config, source) is None


def test_the_input_stage_warns_when_the_named_source_has_its_rules_in_another_page(tmp_path: Path) -> None:
    from tests.test_input_stage import _fixture_repo
    from wiki_core.input_stage import compile_input_stage, render_input_stage_markdown

    config = _fixture_repo(tmp_path)
    ref, rules = "memories/sources/team-handbook.md", "memories/sources/config/team-handbook.md"
    talk = "memories/sources/talk.md"
    write(tmp_path, talk, f"---\npage_id: talk\npage_type: source\ntitle: Talk\nconfig_ref: {ref}\n---\n# Talk\n")
    write(tmp_path, rules, (tmp_path / rules).read_text().replace(
        "  - source-team-handbook\n", "  - source-team-handbook\n  - talk\n", 1))
    expected = f"{talk}: config_ref names {ref}, which has its rules in {rules}"
    catalog = compile_input_stage(tmp_path, config, generated_at="2026-06-25")
    assert expected in catalog["warnings"]
    assert "which has its rules in" in render_input_stage_markdown(catalog, config)

    write(tmp_path, talk, (tmp_path / talk).read_text().replace(f"config_ref: {ref}", f"config_ref: {rules}"))
    warnings = compile_input_stage(tmp_path, config, generated_at="2026-06-25")["warnings"]
    assert not [warning for warning in warnings if "config_ref names" in warning]
