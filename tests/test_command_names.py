"""Pages, skills and guides write a command by its name, and a message writes it in the form that runs there.

The wikis are invented. `wiki check` is what the installed command takes. A command that was started by its file says
`python3 scripts/wiki_check.py`, because on that computer the installed command may not exist.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

import scripts._common as common
import scripts.wiki_audit as audit
import wiki_launcher
from scripts import (
    wiki_input_stage,
    wiki_new_ingest,
    wiki_operation_compile,
    wiki_operational_pass,
    wiki_source_registry,
)
from test_wiki_check import PAGES, Wiki, git, page
from test_wiki_launcher import Computer
from wiki_core.action_queue import DERIVED_POINTER, FORMER_POINTER, pointer_errors
from wiki_core.command_names import runs_here
from wiki_core.config import WikiConfig, config_from_mapping, load_config
from wiki_core.consolidate import build_event_markdown
from wiki_core.llm.context_pass import load_prompt
from wiki_core.paths import WikiPaths

ROOT = Path(__file__).resolve().parents[1]
# Python and the file, wherever it is, or the file and an option. A list of words for a program has commas between them.
BY_PATH = re.compile(r"""python[\d.]*(?:\\?\s)+[^\n`,]*?scripts[./]wiki_(\w+) | \bwiki_(\w+)\.py["']?(?:\ +[a-z][\w-]*){0,2}\ +-
                     | (?<![\w./])\./scripts/wiki_(\w+)""", re.VERBOSE)
BY_NAME = re.compile(r"`wiki ([a-z]+(?:-[a-z]+)*)")
START = "../wiki-viva/SKILL.md#start-every-session"
GUIDE = "docs/references/guides/{}.md"
PROMPT = "wiki_core/llm/prompts/context_deep_read.{}.md"
# Where a version still calls a command by its path, and how many times.
LEFT = {
    ".skills/wiki-viva/SKILL.md": 2,  # The only place that says what to do where the command is not installed.
    "wiki_core/action_queue.py": 1,  # The text that a page of a wiki may still have.
    # For a wiki with a copy of the kit, whose sync or whose own program runs the command, installed or not.
    GUIDE.format("wiki-viva-v8-downstream-upgrade"): 6, GUIDE.format("personal-finance-locale-upgrade"): 2,
    GUIDE.format("source-registry-consumer-policy"): 1,
    GUIDE.format("drop-the-copy"): 4,  # What it changes in the pages, and what the copy runs in between and on the way back.
    # What starts by itself: a service, an icon and a container. The page of the desk may have an old service.
    GUIDE.format("local-operator"): 1,
    "docs/references/templates/deploy/web-cockpit/cloud-run.operator.Dockerfile": 1,
    "scripts/wiki_pre_push.py": 1,  # The hook that it wrote before, to know it when it is there.
    "apps/wiki-desk/answers.js": 1,
    # What a model was asked is part of the record of its answer, so these texts do not change.
    PROMPT.format("v1"): 1, PROMPT.format("v2"): 1, PROMPT.format("v3"): 1, PROMPT.format("v4"): 2, PROMPT.format("v5"): 2,
}
COMMANDS = "memories/system/wiki/command-reference.md"
OPERATION = "memories/operations.md"
GENERATED = {
    "memories/system/input-stage.md": wiki_input_stage,
    "memories/system/source-registry.md": wiki_source_registry,
    OPERATION: wiki_operation_compile,
    "memories/system/operational-pass.md": wiki_operational_pass,  # The last one, because it lists the others.
}


@pytest.fixture(scope="module")
def version() -> dict[str, str]:
    """The text of each file that a version of the kit has."""
    asked = wiki_launcher.lines_of((ROOT / wiki_launcher.PROGRAM_FILES).read_text(encoding="utf-8"))
    names = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *asked], check=True, capture_output=True, text=True)
    files = {name: (ROOT / name).read_bytes() for name in names.stdout.split("\0") if name}
    return {name: data.decode("utf-8") for name, data in files.items() if b"\0" not in data}


@pytest.fixture
def wiki(tmp_path) -> Wiki:
    """A wiki without a copy of the kit, whose list of commands is empty."""
    wiki = Wiki(tmp_path / "wiki")
    for name, text in PAGES.items():
        if name.startswith(("memories/", "wiki.config.yaml", ".gitignore")):
            wiki.write(name, text)
    wiki.write(COMMANDS, page("commands", "operational_rule"))
    git(wiki.path, "init", "-q", "-b", "main")
    return wiki


# --- What a version of the kit says ---------------------------------------------------------------------------------


def _by_path(text: str) -> list[str]:
    """The commands that a text calls by the path of their file."""
    return [next(filter(None, found)).replace("_", "-") for found in BY_PATH.findall(text)]


def test_only_these_files_call_a_command_by_its_path(version):
    # A version does not have the commands of the sync and of the demo. They run in a clone of the kit, always by their path.
    only_there = set(wiki_launcher.commands(ROOT)) - _commands_of(version)
    assert only_there == {"build-demo", "sync-from-kit"}
    found = {name: sum(command not in only_there for command in _by_path(text)) for name, text in version.items()}
    assert {name: count for name, count in found.items() if count} == LEFT


def _commands_of(version: dict[str, str]) -> set[str]:
    return {name.removeprefix("scripts/wiki_").removesuffix(".py").replace("_", "-") for name in version
            if re.fullmatch(r"scripts/wiki_\w+\.py", name)}


@pytest.mark.parametrize("text", [
    "python3 scripts/wiki_check.py", "python scripts/wiki_check.py", "python3.12 ./scripts/wiki_check.py", "./scripts/wiki_check.py",
    "python3 -m scripts.wiki_check", 'python3 "$(git rev-parse --show-toplevel)/scripts/wiki_check.py"', "python3 \\\n  scripts/wiki_check.py",
    "`wiki_check.py --json`", "`scripts/wiki_check.py --json`", '"$py" "$root/scripts/wiki_check.py" --json', "wiki_check.py all --json"])
def test_each_way_to_call_a_command_by_its_path_is_found(text):
    assert _by_path(text) == ["check"]


@pytest.mark.parametrize("text", [
    "`wiki check --json`", "`wiki_check.py` and `--json`", "The files are `scripts/wiki_*.py`.", "`scripts/wiki_check.py` has them.",
    'argv: ["python3", "scripts/wiki_check.py", "--json"]', "argv: [python3, scripts/wiki_check.py, --json]"])
def test_what_only_names_a_file_or_is_a_list_for_a_program_is_not(text):
    assert _by_path(text) == []


def _without_blocks(text: str) -> tuple[str, str]:
    """The text and the blocks of code of a page."""
    parts: tuple[list[str], list[str]] = ([], [])
    inside = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            inside = not inside
        else:
            parts[inside].append(line)
    return "\n".join(parts[0]), "\n".join(parts[1])


def test_every_command_that_is_named_exists(version):
    known = {*_commands_of(version), "use", "path", "version", "help"}
    named = {}
    for name, text in version.items():
        blocks = _without_blocks(text)[1] if name.endswith(".md") else ""
        named[name] = {*BY_NAME.findall(text), *re.findall(r"^\s*wiki ([a-z]+(?:-[a-z]+)*)", blocks, re.MULTILINE)}
    assert {name: words - known for name, words in named.items() if words - known} == {}
    assert len(set().union(*named.values())) > 40


def test_what_the_sync_runs_in_a_copy_does_not_need_the_installed_command(version):
    assert [name for name, text in version.items() if re.search(r"--c3-command[ =]+[\"']?wiki ", text)] == []


def test_a_skill_that_names_a_command_leads_to_what_to_do_without_it(version):
    skills = {name: text for name, text in version.items() if name.endswith("/SKILL.md") and BY_NAME.search(text)}
    assert [name for name, text in skills.items() if f"]({START})" not in text] == [".skills/wiki-viva/SKILL.md"]
    assert "\n## Start every session\n" in skills[".skills/wiki-viva/SKILL.md"] and len(skills) == 6


def test_a_skill_or_a_guide_links_only_to_what_the_version_has(version):
    folders = {parent.as_posix() for name in version for parent in Path(name).parents}
    lost = []
    for name, text in version.items():
        if not name.endswith(".md") or not name.startswith((".skills/", "docs/references/guides/", "scripts/")):
            continue
        for address in re.findall(r"\]\(([\w./:-]+)", _without_blocks(text)[0]):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), address))
            if re.fullmatch(r".*/scripts/[a-z_]+\.py", f"/{target}"):
                lost.append(f"{name}: {address} is a command, and not its name")
            elif "://" not in address and not {target} & {*version, *folders}:
                lost.append(f"{name}: {address}")
    assert lost == []


# --- What the generators write --------------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_the_pages_have_the_names_and_stay_the_same_the_second_time(wiki, monkeypatch, language):
    wiki.swap("wiki.config.yaml", "contexts: garden", f"language: {language}\ncontexts: garden")
    for command in GENERATED.values():
        monkeypatch.setattr(command, "ROOT", wiki.path)

    def generate() -> dict[str, str]:
        for command in GENERATED.values():
            assert wiki.old(command, "--write") == 0
        return {name: wiki.read(name) for name in GENERATED}

    first, second = generate(), generate()
    assert [name for name, text in first.items() if "scripts/" in text or "python3" in text] == []
    assert {word for text in first.values() for word in BY_NAME.findall(text)} == {
        "input-stage", "source-registry", "operation-compile", "operational-pass", "consolidate", "ingestion-closure-report"}
    # This page has the minute, and what is only on this computer. Its own check leaves both out.
    for pages in (first, second):
        pages[OPERATION] = wiki_operation_compile.stable_cockpit_view(pages[OPERATION])
    assert first == second
    assert [name for name, command in GENERATED.items() if wiki.old(command, "--check")] == []


@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_an_event_and_a_proposal_have_the_names(language):
    day = dt.date(2026, 1, 10)
    event = build_event_markdown({"source_id": "source-almanac"}, config=WikiConfig(language=language), context="garden",
                                 date=day, source_ref="source-almanac")
    proposal = wiki_new_ingest.build_proposal("https://example.invalid/almanac.html", "system", day, "draft", language)
    assert (BY_NAME.findall(event), BY_NAME.findall(proposal)) == (["consolidate"], ["llm-context-pass"])
    assert "scripts/" not in event + proposal


@pytest.mark.parametrize(("body", "accepted"), [
    (DERIVED_POINTER, True), (FORMER_POINTER, True), (DERIVED_POINTER.replace("action-queue", "action-list"), False)])
def test_a_wiki_may_keep_the_page_that_has_the_path(wiki, body, accepted):
    wiki.write("memories/actions/pending.md", f"---\npage_id: pending\npage_type: coverage\n---\n\n{body}\n")
    assert (pointer_errors(wiki.path, WikiPaths(wiki.path, load_config(wiki.path))) == []) is accepted


# --- What a message says --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "by_path"), [
    ("run `wiki input-stage --write`", "run `python3 scripts/wiki_input_stage.py --write`"),
    ("`wiki check` and `wiki audit --check`", "`python3 scripts/wiki_check.py` and `python3 scripts/wiki_audit.py --check`"),
    ("wiki today --answers", "python3 scripts/wiki_today.py --answers"),
    ("Remove the rest.\n\n  wiki gc --apply\n", "Remove the rest.\n\n  python3 scripts/wiki_gc.py --apply\n"),
    ("The wiki check is old. This wiki has `wiki.config.yaml`.", "The wiki check is old. This wiki has `wiki.config.yaml`."),
])
def test_a_message_has_the_form_that_runs_there(monkeypatch, text, by_path):
    monkeypatch.setattr(common, "COMMAND", Path("/synthetic/bin/wiki"))
    assert runs_here(text) == text
    monkeypatch.setattr(common, "COMMAND", None)
    assert runs_here(text) == by_path
    monkeypatch.delitem(sys.modules, "scripts._common")
    assert runs_here(text) == by_path


def test_the_examples_in_the_help_have_that_form_too(version):
    example = re.compile(r"^ +wiki [a-z]", re.MULTILINE)
    commands = [name for name, text in version.items()
                if name.startswith("scripts/wiki_") and example.search(ast.get_docstring(ast.parse(text)) or "")]
    helps = {name: subprocess.run([sys.executable, str(ROOT / name), "--help"], check=True, capture_output=True, text=True).stdout
             for name in commands}
    assert helps and [name for name, text in helps.items() if example.search(text) or not BY_PATH.search(text)] == []


@pytest.mark.parametrize("installed", [True, False])
def test_what_a_person_reads_has_only_the_form_of_what_was_started(wiki, tmp_path, installed):
    computer = Computer(tmp_path / "home", (tmp_path / "no-kit").as_uri())

    def said(command: str, *words: str, event: dict | None = None) -> str:
        call, more = computer.call(command, *words), {"WIKI_KIT": str(ROOT)}
        if not installed:
            call = [sys.executable, str(ROOT / f"scripts/wiki_{command.replace('-', '_')}.py"), *words]
            more = {"WIKI_INSTALLED_CONTENT_ROOT": str(wiki.path)}
        done = subprocess.run(call, cwd=wiki.path, env=computer.environment(more), input=json.dumps(event),
                              capture_output=True, text=True)
        assert done.returncode == (command == "check"), done.stderr
        return done.stdout

    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [input_stage, source_registry, operation_page]")
    check = said("check")
    for _ in range(20):  # The hook gives Git half a second to find the repository, and a busy computer needs more.
        hook = said("session-hook", "--timeout", "60", event={"hook_event_name": "Stop", "cwd": str(wiki.path)})
        if "root unavailable" not in hook:
            break
    for text in (check, hook):
        assert (bool(BY_NAME.search(text)), bool(BY_PATH.search(text))) == (installed, not installed), text


# --- What the audit asks --------------------------------------------------------------------------------------------


def _errors(wiki: Wiki, monkeypatch, check: Callable[[list[str], WikiConfig], None]) -> list[str]:
    monkeypatch.setattr(audit, "ROOT", wiki.path)
    errors: list[str] = []
    with audit.one_run():
        check(errors, load_config(wiki.path))
    return errors


def _commands(wiki: Wiki, monkeypatch, *listed: str) -> list[str]:
    """What the audit says of a wiki whose page of commands lists these."""
    wiki.write(COMMANDS, page("commands", "operational_rule", "\n".join(f"- {name}" for name in listed)))
    return [error.removeprefix(f"{COMMANDS}: ") for error in _errors(wiki, monkeypatch, audit.audit_command_reference)]


def test_the_page_of_commands_has_to_list_only_the_ones_of_the_wiki(wiki, monkeypatch):
    assert _commands(wiki, monkeypatch) == []
    # `wiki_retired.py` came in a copy, and this kit does not have it. `tools/wiki_check.py` is another command with
    # the name of one of the kit.
    for name in ("scripts/wiki_check.py", "scripts/wiki_retired.py", "scripts/wiki_beds.py", "tools/wiki_check.py"):
        wiki.write(name, '"""Synthetic."""\n')
    wiki.write("kit.lock", "managed_files:\n  scripts/wiki_check.py: 0a1b\n  scripts/wiki_retired.py: 2c3d\n")
    assert _commands(wiki, monkeypatch) == ["undocumented CLI: wiki_beds.py", "undocumented CLI: wiki_check.py"]
    assert _commands(wiki, monkeypatch, "wiki_beds.py", "wiki_check.py") == []
    # The ones of the kit may be there, also when the wiki has no file of theirs.
    assert _commands(wiki, monkeypatch, "wiki_beds.py", "wiki_check.py", "wiki_retired.py", "wiki_today.py") == []
    assert _commands(wiki, monkeypatch, "wiki_beds.py", "wiki_check.py", "wiki_no_such.py") == [
        "documented but nonexistent CLI: wiki_no_such.py"]


@pytest.mark.parametrize("lock", ["managed_files: [", "managed_files: 3\n", "[]\n", "", "synced_at: 2026-02-30\nmanaged_files: {}\n"])
def test_a_list_of_the_copy_that_cannot_be_read_leaves_the_commands_to_the_wiki(wiki, monkeypatch, lock):
    wiki.write("scripts/wiki_retired.py", '"""Synthetic."""\n')
    wiki.write("kit.lock", lock)
    assert _commands(wiki, monkeypatch) == ["undocumented CLI: wiki_retired.py"]


def test_the_kit_lists_all_of_its_commands(wiki, monkeypatch):
    wiki.write("scripts/wiki_check.py", '"""Synthetic."""\n')
    assert _commands(wiki, monkeypatch) == []
    monkeypatch.setattr(audit, "KIT_ROOT", wiki.path)
    assert _commands(wiki, monkeypatch) == ["undocumented CLI: wiki_check.py"]


def test_the_guide_gives_an_agent_a_path_of_the_kit_that_the_check_accepts(wiki, monkeypatch):
    form, path = re.search(r"`(\$\(wiki path\)/([^`]+))`", _drop_the_copy()).groups()
    assert (ROOT / path).is_file() and not (wiki.path / path).exists()

    def refused(text: str) -> bool:
        wiki.write("AGENTS.md", f"# Synthetic\n\nRead {text}.\n")
        return any(error.startswith("AGENTS.md:3: ") for error in _errors(wiki, monkeypatch, audit.audit_clickable_local_links))

    assert not refused(f"`{form}`")
    assert refused(f"the folder that `wiki path` shows, in `{path}`")


def test_the_guide_asks_for_a_deep_read_that_a_wiki_without_a_copy_can_follow():
    written = yaml.safe_load(re.search(r"```yaml\n(llm:.*?)```", _drop_the_copy(), re.DOTALL)[1])
    asked = config_from_mapping(written).llm["prompt_versions"]["context_deep_read"]
    assert _by_path(load_prompt("context_deep_read", asked)) == []
    # What a wiki that writes none gets. When it no longer calls a command by its path, the guide has one thing less to ask.
    unwritten = config_from_mapping({}).llm["prompt_versions"]["context_deep_read"]
    assert unwritten == "v4"
    assert _by_path(load_prompt("context_deep_read", unwritten))
    assert "--source-stage" not in load_prompt("context_deep_read", asked)


def _drop_the_copy() -> str:
    return (ROOT / GUIDE.format("drop-the-copy")).read_text(encoding="utf-8")


def test_only_a_skill_may_name_the_instructions_without_a_link(wiki, monkeypatch):
    wiki.write("AGENTS.md", "# Synthetic\n")
    for name in (".skills/garden/SKILL.md", "memories/garden/beds.md"):
        wiki.write(name, page("beds", body="Read the `AGENTS.md` of your wiki."))
    errors = _errors(wiki, monkeypatch, audit.audit_clickable_local_links)
    assert {error.partition(":")[0] for error in errors if "`AGENTS.md`" in error} == {"memories/garden/beds.md"}
