"""A wiki that keeps no page types and no templates uses the ones of the kit, and a file of its own is used whole.

The wikis are invented. ``run`` calls the commands as a wiki outside the kit does, with its folder said to them.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import scripts.wiki_audit as audit
from wiki_core import kit_files, page_creation
from wiki_core._experience_pack_validation import _core_block_packages
from wiki_core.config import load_config
from wiki_core.frontmatter import parse_frontmatter
from wiki_core.kit_files import KIT_ROOT, PAGE_TYPES, TEMPLATE_VIEWS, home_of, with_memory_root
from wiki_core.page_creation import create_page, prepare_page
from wiki_core.page_types import load_page_type_registry
from wiki_core.paths import local_path_regex
from wiki_core.template_sections import validate_section_page
from wiki_core.templates import resolve_template
from wiki_core.templates_registry import load_template_registry

SHAPES = yaml.safe_load((KIT_ROOT / PAGE_TYPES).read_text(encoding="utf-8"))["page_types"]
WITH_TEMPLATE = sorted(name for name, shape in SHAPES.items() if shape["template"] != "none")
TEMPLATE = "docs/references/templates/wiki/{}.md"


def write(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


def new_wiki(root: Path, memory_root: str = "memories", *, check_types: bool = True, more: str = "") -> Path:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    write(root, "wiki.config.yaml", f"""repo_id: synthetic-garden
contexts: garden
default_context: garden
paths:
  memory_root: {memory_root}
audit:
  page_type_registry_check: {str(check_types).lower()}
{more}""")
    return root


@pytest.fixture
def wiki(tmp_path: Path) -> Path:
    return new_wiki(tmp_path)


def own_types(root: Path, **shapes: dict) -> None:
    write(root, PAGE_TYPES, yaml.safe_dump({"schema_version": "wiki_page_types.v1", "page_types": shapes}))


def create(root: Path, page_type: str, title: str = "") -> str:
    memory = load_config(root).paths["memory_root"]
    place = f"{memory}/garden/AGENTS.md" if page_type == "context_instructions" else None
    output, text = prepare_page(root, page_type, title or f"New {page_type.replace('_', ' ')}", output=place)
    create_page(root, output, text)
    return output


def run(root: Path, script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(KIT_ROOT / "scripts" / script), *args], cwd=root, text=True,
                          capture_output=True, env={**os.environ, "WIKI_INSTALLED_CONTENT_ROOT": str(root)})


def audit_errors(root: Path, monkeypatch, check: str) -> list[str]:
    monkeypatch.setattr(audit, "ROOT", root)
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check", "--only", check])
    with contextlib.redirect_stdout(io.StringIO()) as said:
        code = audit.main()
    errors = [line.removeprefix("ERROR: ") for line in said.getvalue().splitlines() if line.startswith("ERROR: ")]
    assert code == bool(errors)
    return errors


def type_errors(root: Path, monkeypatch) -> list[str]:
    return audit_errors(root, monkeypatch, "page_type_registry")


def link_errors(root: Path, monkeypatch) -> list[str]:
    return audit_errors(root, monkeypatch, "clickable_local_links")


def write_what_the_templates_name(root: Path, memory_root: str) -> None:
    """The files and folders that the templates of the kit name, in a link or as text, and that the wiki lacks."""
    folder = (KIT_ROOT / TEMPLATE).parent
    for template in folder.glob("*.md"):
        text = with_memory_root(template.read_text(encoding="utf-8"), memory_root)
        links = [posixpath.normpath(posixpath.join(posixpath.dirname(TEMPLATE), href.split("#")[0]))
                 for href in audit.MARKDOWN_LINK_RE.findall(text) if not audit.is_external_link(href)]
        for name in [*links, *local_path_regex(load_config(root)).findall(text)]:
            if not Path(name).suffix:
                (root / name).mkdir(parents=True, exist_ok=True)
            elif not (root / name).exists():
                write(root, name, "# Synthetic\n")


# --- The files of the kit -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("memory_root", ["memories", "notes", "docs/memory"])
def test_a_wiki_without_any_template_creates_a_page_of_each_type(tmp_path, monkeypatch, memory_root):
    root = new_wiki(tmp_path, memory_root)
    assert WITH_TEMPLATE and len(WITH_TEMPLATE) < len(SHAPES)
    created = {name: create(root, name) for name in WITH_TEMPLATE}
    for name, output in created.items():
        folders = [memory_root + folder.removeprefix("memories") for folder in SHAPES[name].get("allowed_dirs", [])]
        assert name == "context_instructions" or Path(output).parent.as_posix() == folders[0]

    answer = json.loads(run(root, "wiki_check.py", "--json").stdout)
    assert answer["pages_read"] == len(created)
    assert {"fields", "links"} <= {check["name"] for check in answer["checks"] if check["state"] == "done"}
    # What is left is to fill the pages in, and to have the pages that every wiki has.
    codes = {row["code"] for row in answer["errors"]}
    assert codes and not codes & {"link_broken", "path_not_link", "type_folder", "type_unknown", "types_file"}

    # The day that the wiki has the files whose links the pages lost, nobody has to correct the pages.
    write_what_the_templates_name(root, memory_root)
    assert (root / "AGENTS.md").is_file() and (root / memory_root / "people/index.md").is_file()
    assert link_errors(root, monkeypatch) == []


def test_the_parent_in_a_template_of_the_kit_has_the_folder_of_this_wiki(tmp_path):
    root = new_wiki(tmp_path, "notes")
    write(root, "notes/index.md", "# Index\n")
    _output, text = prepare_page(root, "journal_entry", "A quiet day")
    assert parse_frontmatter(text)[0]["moc_parent"] == "notes/index.md"
    assert "- MOC: [index.md](index.md)\n" in text
    # The template of a wiki is written as the wiki wants it.
    write(root, TEMPLATE.format("journal"), (KIT_ROOT / TEMPLATE.format("journal")).read_text(encoding="utf-8"))
    _output, text = prepare_page(root, "journal_entry", "A quiet day")
    assert parse_frontmatter(text)[0]["moc_parent"] == "memories/index.md"


def test_a_skill_and_instructions_are_created_without_a_template(wiki):
    assert "\nskill_type: agent\n" in (wiki / create(wiki, "skill")).read_text(encoding="utf-8")
    text = (wiki / create(wiki, "context_instructions")).read_text(encoding="utf-8")
    contract = resolve_template(wiki, load_config(wiki), load_page_type_registry(wiki), "context_instructions")
    assert validate_section_page(text, contract.section_contract) == []


def test_the_views_and_the_blocks_of_the_kit_serve_a_wiki_without_them(wiki):
    shipped = yaml.safe_load((KIT_ROOT / TEMPLATE_VIEWS).read_text(encoding="utf-8"))
    assert set(load_template_registry(wiki).raw_types) == set(shipped["types"])
    assert _core_block_packages(wiki) == set(shipped["packages"])
    # What a wiki adds in its local file still goes on top.
    write(wiki, "wiki.templates.local.yaml", "types:\n  recipe:\n    extends: page_base\n")
    assert set(load_template_registry(wiki).raw_types) == {*shipped["types"], "recipe"}
    write(wiki, TEMPLATE_VIEWS, "schema_version: wiki_templates.v2\ntypes:\n  bed: {}\npackages:\n  own: {}\n")
    assert set(load_template_registry(wiki).raw_types) == {"bed", "recipe"}
    assert _core_block_packages(wiki) == {"own"}


# --- The files of the wiki ----------------------------------------------------------------------------------------


def test_a_file_of_the_wiki_is_used_whole(wiki):
    write(wiki, TEMPLATE.format("decision"), "---\npage_id: {{page_id}}\n---\n\n# {{title}}\n")
    own_types(wiki, decision={"template": TEMPLATE.format("decision"), "allowed_dirs": ["memories/choices"]},
              project={"template": TEMPLATE.format("project"), "allowed_dirs": ["memories/works"]})
    registry = load_page_type_registry(wiki)
    assert registry.path == wiki / PAGE_TYPES
    # Neither the other types of the kit nor the other fields of these two.
    assert registry.page_types == {
        "decision": {"template": TEMPLATE.format("decision"), "allowed_dirs": ["memories/choices"]},
        "project": {"template": TEMPLATE.format("project"), "allowed_dirs": ["memories/works"]}}
    with pytest.raises(ValueError, match="unknown page_type: person"):
        prepare_page(wiki, "person", "Someone")
    output, text = prepare_page(wiki, "decision", "Which seeds")
    assert output == "memories/choices/which-seeds.md" and text.endswith("---\n\n# Which seeds\n")
    # A type of the wiki may name a template that only the kit has.
    output, text = prepare_page(wiki, "project", "New bed")
    assert output == "memories/works/new-bed.md" and "## " in text


def test_a_wiki_inside_the_folder_of_the_kit_uses_its_own_files(tmp_path, monkeypatch):
    kit = tmp_path / "kit"
    for name in (PAGE_TYPES, TEMPLATE.format("gate"), TEMPLATE.format("claim")):
        write(kit, name, "from the kit\n")
    inside = new_wiki(kit / "examples/garden")
    write(inside, PAGE_TYPES, "{}\n")
    write(inside, TEMPLATE.format("gate"), "from the wiki\n")
    monkeypatch.setattr(kit_files, "KIT_ROOT", kit)
    assert home_of(inside, PAGE_TYPES) == home_of(inside, TEMPLATE.format("gate")) == inside
    assert home_of(inside, TEMPLATE.format("claim")) == kit


@pytest.mark.parametrize("name", [
    "memories/index.md", "wiki.config.yaml", "docs/references/guides/today.md", "docs/README.md",
    "docs/references/templates/../guides/today.md"])
def test_no_other_file_comes_from_the_kit(wiki, name):
    (wiki / "wiki.config.yaml").unlink()
    (wiki / "docs/references/templates").mkdir(parents=True)
    assert (KIT_ROOT / name).is_file() and not (wiki / name).exists()
    assert home_of(wiki, name) == wiki


@pytest.mark.parametrize(("link", "name"), [
    (PAGE_TYPES, PAGE_TYPES), (TEMPLATE_VIEWS, TEMPLATE_VIEWS), (TEMPLATE.format("gate"), TEMPLATE.format("gate")),
    ("docs/references/templates", TEMPLATE.format("gate"))])
def test_a_broken_link_of_the_wiki_is_not_replaced_by_the_kit(wiki, link, name):
    (wiki / link).parent.mkdir(parents=True, exist_ok=True)
    (wiki / link).symlink_to(wiki / "nowhere")
    assert home_of(wiki, name) == wiki


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser opens any folder")
def test_templates_of_the_wiki_that_cannot_be_read_are_not_replaced_by_the_kit(wiki):
    """`Path.exists` raises for a folder without permission until Python 3.13, and says that it is missing since 3.14."""
    name = TEMPLATE.format("gate")
    write(wiki, name, "from the wiki\n")
    (wiki / "docs/references/templates").chmod(0)
    try:
        assert home_of(wiki, name) == wiki
    finally:
        (wiki / "docs/references/templates").chmod(0o755)


def test_a_file_in_the_place_of_the_folder_of_the_templates_is_not_replaced_by_the_kit(wiki):
    write(wiki, "docs/references/templates", "not a folder\n")
    assert home_of(wiki, TEMPLATE.format("gate")) == wiki


def test_broken_page_types_stop_the_creation_and_the_audit(tmp_path, monkeypatch):
    wiki = new_wiki(tmp_path, check_types=False)
    (wiki / PAGE_TYPES).symlink_to(wiki / "nowhere")
    with pytest.raises(ValueError, match="wiki.page-types.yaml not found"):
        prepare_page(wiki, "project", "New bed")
    errors = type_errors(wiki, monkeypatch)
    assert errors and all(row.startswith("wiki.page-types.yaml: ") and "symlink" in row for row in errors)


# --- What the audit says ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("check_types", [False, True])
def test_a_type_whose_template_does_not_exist_is_always_an_error(tmp_path, monkeypatch, check_types):
    root = new_wiki(tmp_path, check_types=check_types)
    own_types(root, bed={"template": TEMPLATE.format("bed")}, path={}, gate={"template": TEMPLATE.format("gate")},
              shed={"template": "none"}, note={"template": "none", "template_none_reason": "written by hand"})
    missing = [
        f"wiki.page-types.yaml: page_type `bed` template does not exist: {TEMPLATE.format('bed')}",
        "wiki.page-types.yaml: page_type `path` has no template",
        "wiki.page-types.yaml: page_type `shed` has template: none without template_none_reason"]
    # What a type requires of its pages is asked only with the key on.
    write(root, "memories/rose.md", "---\npage_id: rose\npage_type: flower\n---\n\n# Rose\n")
    unknown = ["memories/rose.md: page_type `flower` is not declared in wiki.page-types.yaml"] if check_types else []
    assert type_errors(root, monkeypatch) == missing + unknown


@pytest.mark.parametrize("check_types", [False, True])
def test_the_types_of_the_kit_have_no_error_in_a_wiki_without_them(tmp_path, monkeypatch, check_types):
    root = new_wiki(tmp_path, check_types=check_types)
    assert type_errors(root, monkeypatch) == []


def test_a_copy_of_the_code_without_the_page_types_answers_as_before(tmp_path, monkeypatch):
    """The sync takes the code and not the page types, so there the folder of the kit is the one of the wiki."""
    root = new_wiki(tmp_path, check_types=False)
    monkeypatch.setattr(kit_files, "KIT_ROOT", root)
    assert load_page_type_registry(root) is None
    assert type_errors(root, monkeypatch) == []
    new_wiki(root)
    assert type_errors(root, monkeypatch) == ["wiki.page-types.yaml: missing page type registry"]


def test_page_types_that_cannot_be_read_say_the_line(tmp_path, monkeypatch):
    root = new_wiki(tmp_path, check_types=False)
    write(root, PAGE_TYPES, "schema_version: wiki_page_types.v1\npage_types: [bed\n")
    [error] = type_errors(root, monkeypatch)
    assert re.match(r"wiki\.page-types\.yaml:\d: invalid YAML: ", error)
    write(root, PAGE_TYPES, "schema_version: other.v1\n")
    assert type_errors(root, monkeypatch) == ["wiki.page-types.yaml: schema_version must be wiki_page_types.v1"]


# --- The links of a new page --------------------------------------------------------------------------------------

LINKED = "docs/shapes/bed.md"


@pytest.mark.parametrize(("before", "after"), [
    # It already works from the folder of the page.
    ("[beds](index.md)", "[beds](index.md)"),
    ("[up](../index.md#beds)", "[up](../index.md#beds)"),
    # It only works from the folder of the template.
    ("[the guide](guide.md)", "[the guide](../../docs/shapes/guide.md)"),
    ("[the guide](guide.md#water)", "[the guide](../../docs/shapes/guide.md#water)"),
    ("[spaces](a%20plan.md)", "[spaces](../../docs/shapes/a%20plan.md)"),
    ("[spaces](<a plan.md#may>)", "[spaces](<../../docs/shapes/a plan.md#may>)"),
    ('[the guide](guide.md "How to")', '[the guide](../../docs/shapes/guide.md "How to")'),
    ("[a copy](guide(1).md#may(1)) (new)", "a copy (new)"),
    ("[![bed](bed.png)](guide.md)", "[![bed](bed.png)](../../docs/shapes/guide.md)"),
    ("[a guide\nin two lines](guide.md)", "[a guide\nin two lines](../../docs/shapes/guide.md)"),
    # Nobody has it.
    ("See [the plan](plan.md).", "See the plan."),
    ("See [the plan](plan.md#may), [`the shed`](<../the shed.md> \"Old\") and [out](../../../../out.md).",
     "See the plan, `the shed` and out."),
    ("[![bed](bed.png)](plan.md)", "![bed](bed.png)"),
    # A path is not left as it was: the audit asks for a link in its place as soon as the file exists.
    ("See [memories/people/index.md](../../memories/people/index.md).", "See ./memories/people/index.md."),
    ("[`AGENTS.md`](../../AGENTS.md) and [both/and](plan.md)", "`./AGENTS.md` and both/and"),
    ("Run `python3 scripts/water.py` ([script](../../scripts/water.py)).", "Run `python3 ./scripts/water.py` (script)."),
    ("Run `python3 scripts/water.py`, not [this](plan.md).", "Run `python3 scripts/water.py`, not this."),
    ("[data/hour of scripts/water.py](plan.md)", "data/hour of ./scripts/water.py"),
    ("Run `cat docs/shapes/guide.md` ([guide](guide.md), [it](../../docs/shapes/guide.md)).",
     "Run `cat docs/shapes/guide.md` ([guide](../../docs/shapes/guide.md), [it](../../docs/shapes/guide.md))."),
    # The page that is being created is in the wiki too, and so is its folder.
    ("[this page](../../memories/beds/north.md#may) and [this one](../../memories/beds/)",) * 2,
    # The audit does not read a block of code, and it does read a comment and a code in a line.
    ("```md\n[the plan](plan.md) [the guide](guide.md)\n```\n[the plan](plan.md)",
     "```md\n[the plan](plan.md) [the guide](guide.md)\n```\nthe plan"),
    ("[the plan](plan.md)\n\n  ~~~\n[the guide](guide.md)", "the plan\n\n  ~~~\n[the guide](guide.md)"),
    ("<!-- [the plan](plan.md) --> `[the guide](guide.md)`", "<!-- the plan --> `[the guide](../../docs/shapes/guide.md)`"),
    # It is not a link to a file of the wiki.
    ("![bed](bed.png)", "![bed](bed.png)"),
    ("[site](https://example.invalid/plan.md) [mail](mailto:ana@example.invalid)",) * 2,
    ("[beds](#beds) [host](//example.invalid/a.md) [root](/docs/plan.md)",) * 2,
    ("- [ ] (water) [x] and [[plan]]", "- [ ] (water) [x] and [[plan]]"),
])
def test_a_link_of_the_template_is_written_from_the_page(wiki, before, after):
    own_types(wiki, bed={"template": LINKED, "allowed_dirs": ["memories/beds"], "required_frontmatter": ["page_id"]})
    write(wiki, LINKED, "---\npage_id: {{page_id}}\n---\n\n# {{title}}\n\n" + before + "\n")
    for name in ("memories/index.md", "memories/beds/index.md", "docs/shapes/guide.md", "docs/shapes/a plan.md"):
        write(wiki, name, "# Synthetic\n")
    output, text = prepare_page(wiki, "bed", "North")
    assert output == "memories/beds/north.md"
    assert text.endswith("---\n\n# North\n\n" + after + "\n")


def test_a_path_that_lost_its_link_is_accepted_also_when_the_file_exists(wiki, monkeypatch):
    own_types(wiki, bed={"template": LINKED, "allowed_dirs": ["memories/beds"]})
    write(wiki, LINKED, """---
page_id: {{page_id}}
---

# {{title}}

- [memories/people/index.md](../../memories/people/index.md), [`scripts/water.py`](../../scripts/water.py) and
  [see AGENTS.md first](../../AGENTS.md).
- Run `python3 scripts/water.py --bed data/raw/beds.csv` ([script](../../scripts/water.py), [beds](../../data/raw/beds.csv)).
""")
    create(wiki, "bed", "North")
    assert link_errors(wiki, monkeypatch) == []
    for name in ("memories/people/index.md", "scripts/water.py", "AGENTS.md", "data/raw/beds.csv"):
        write(wiki, name, "# Synthetic\n")
    assert link_errors(wiki, monkeypatch) == []


def test_a_command_is_accepted_when_the_link_beside_it_becomes_shorter(wiki, monkeypatch):
    """From the folder of the page, the link does not have the path that the command names."""
    deeper = "docs/shapes/garden/bed.md"
    own_types(wiki, bed={"template": deeper, "allowed_dirs": ["memories/beds"]})
    write(wiki, deeper, "---\npage_id: {{page_id}}\n---\n\n# {{title}}\n\n"
          "Run `cat memories/people/index.md` ([people](../../../memories/people/index.md)).\n")
    write(wiki, "memories/people/index.md", "# Synthetic\n")
    page = (wiki / create(wiki, "bed", "North")).read_text(encoding="utf-8")
    assert "Run `cat ./memories/people/index.md` ([people](../people/index.md))." in page
    assert link_errors(wiki, monkeypatch) == []


def test_a_page_that_its_own_template_names_has_the_link_to_itself(wiki, monkeypatch):
    output, text = prepare_page(wiki, "context_hub", "Garden", output="memories/index.md")
    create_page(wiki, output, text)
    assert "- Parent MOC: [memories/index.md](index.md)\n" in text
    assert link_errors(wiki, monkeypatch) == []


def test_a_link_of_the_overlay_is_found_from_its_folder(tmp_path):
    root = new_wiki(tmp_path, more="templates: {page_type_overrides: {bed: {overlay: docs/overlays/bed.md}}}\n")
    own_types(root, bed={"template": LINKED, "allowed_dirs": ["memories/beds"]})
    write(root, LINKED, "---\npage_id: {{page_id}}\n---\n\n# {{title}}\n")
    write(root, "docs/overlays/bed.md", "[rota](rota.md)\n")
    write(root, "docs/overlays/rota.md", "# Rota\n")
    assert prepare_page(root, "bed", "North")[1].endswith("# North\n\n[rota](../../docs/overlays/rota.md)\n")


def test_the_title_stays_as_the_person_wrote_it(wiki):
    title = "Read [the plan](plan.md) again"
    _output, text = prepare_page(wiki, "project", title)
    assert parse_frontmatter(text)[0]["title"] == title


def test_a_page_is_not_created_with_a_link_that_the_check_refuses(wiki, monkeypatch):
    """The same page, without the step that writes its links, is the proof that the first test looks at them."""
    monkeypatch.setattr(page_creation, "_links_of_the_page", lambda *values: values[-1])
    create(wiki, "decision")
    create(wiki, "journal_entry")
    lines = run(wiki, "wiki_audit.py", "--check", "--only", "clickable_local_links").stdout.splitlines()
    assert any("markdown link target does not exist: `insight.md`" in line for line in lines)
