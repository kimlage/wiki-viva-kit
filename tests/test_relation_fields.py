"""A page of the ontology has only the relation fields that it uses."""
from __future__ import annotations

from pathlib import Path

import pytest

import scripts.wiki_audit as audit
from test_wiki_check import RELATIONS, Wiki, clean, wiki  # noqa: F401
from wiki_core.config import load_config
from wiki_core.frontmatter import parse_frontmatter
from wiki_core.page_creation import create_page, prepare_page
from wiki_core.page_types import load_page_type_registry
from wiki_core.quality import build_quality_report

KIT = Path(__file__).resolve().parents[1]
ALMANAC = "memories/sources/almanac.md"
# Where these fields are what the page is about.
WITH_ROLES = {"assignment", "responsibility", "role"}


@pytest.mark.parametrize("fields", [("roles", "responsibilities"), tuple(RELATIONS)])
def test_a_page_of_the_ontology_may_leave_out_the_fields_that_it_does_not_use(wiki, fields):  # noqa: F811
    for name in fields:
        wiki.swap(ALMANAC, f"{name}: []\n", "")
    wiki.add("memories/system/log.md", "- 2026-01-11: a synthetic change.\n")
    assert wiki.old(audit, "--check") == 0
    assert wiki.check()["errors"] == []


@pytest.mark.parametrize(("value", "said"), [
    ("role-nobody", "roles references missing page_id `role-nobody`"),
    ("source-method", "roles target `source-method` has unexpected prefix")])
def test_the_value_of_a_field_that_is_there_is_judged_as_before(wiki, value, said):  # noqa: F811
    for name in RELATIONS:
        wiki.swap(ALMANAC, f"{name}: []\n", f"roles:\n  - {value}\n" if name == "roles" else "")
    assert [problem["detail"] for problem in wiki.check()["errors"] if problem["check"] == "references"] == [
        f"{ALMANAC}: {said}"]


def test_a_new_page_of_the_ontology_is_accepted_as_its_template_has_it(tmp_path, monkeypatch):
    """The template of a decision never had all of the fields, and the page made from it was refused."""
    (tmp_path / "wiki.config.yaml").write_text("repo_id: synthetic\nowner_label: Synthetic\n", encoding="utf-8")
    config, pages = load_config(tmp_path), {}
    for name, about in load_page_type_registry(KIT).page_types.items():
        folder = (about.get("allowed_dirs") or [""])[0]
        if about.get("template", "none") == "none" or not audit.ontology_dir_for(f"{folder}/page.md", config):
            continue
        output, text = prepare_page(tmp_path, name, f"Synthetic {name}", "system")
        create_page(tmp_path, output, text)
        pages[output] = name
    assert {"action", "decision", "role", "source"} <= set(pages.values())
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "markdown_files", lambda: sorted(pages))
    monkeypatch.setattr(audit, "primary_pages", lambda _config: ())
    errors: list[str] = []
    audit.audit_frontmatter(errors, [], config)
    assert [error for error in errors if error.partition(":")[0] in pages] == []


def test_only_the_templates_about_roles_have_the_fields_of_a_role():
    folder = KIT / "docs/references/templates/wiki"
    have = set()
    for path in folder.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        header = text.partition("```yaml\n")[2].partition("```")[0] or text
        if any(line.startswith(("roles:", "responsibilities:")) for line in header.splitlines()):
            have.add(path.stem)
    assert have == WITH_ROLES


def _operational_coverage(tmp_path: Path, **pages: str) -> dict:
    (tmp_path / "wiki.config.yaml").write_text("repo_id: synthetic\n", encoding="utf-8")
    for name, fields in pages.items():
        folder, _, page_id = name.partition("_")
        path = tmp_path / f"memories/{folder}/{page_id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\npage_id: {folder}-{page_id}\npage_type: {folder}\n{fields}---\n\n# {page_id}\n", encoding="utf-8")
    return build_quality_report(tmp_path, load_config(tmp_path))["quality_flags"]


def test_an_action_is_without_a_responsibility_only_when_it_says_that_it_should_have_one(tmp_path):
    flags = _operational_coverage(
        tmp_path, action_plain="", action_empty="responsibilities: []\n", action_blank="responsibilities:\n",
        action_listed="responsibilities: []\n", action_named="responsibilities:\n  - responsibility-beds\n",
        responsibility_beds="actions:\n  - action-listed\n", responsibility_paths="actions: []\n")
    assert flags["orphan_actions"] == ["memories/action/blank.md", "memories/action/empty.md"]
    # The page of a responsibility is where the relation is kept, so it is judged with the field or without it.
    assert flags["responsibilities_without_action"] == ["memories/responsibility/paths.md"]
