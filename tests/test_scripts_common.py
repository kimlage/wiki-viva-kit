"""Tests for scripts/_common.py: it makes wiki_core importable from any script,
and it says which wiki a command works on, or stops when nobody can tell."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts._common import CONFIG_FILE, ROOT as COMMON_ROOT  # noqa: E402

TODAY = ROOT / "scripts/wiki_today.py"
SAID = "WIKI_INSTALLED_CONTENT_ROOT"
# These read the current folder, or only what is written in the call, and wiki_check.py takes the wiki of
# wiki_audit.py. The subject of wiki_build_demo.py is always the kit. Any other command follows the rule.
WITHOUT_A_ROOT_OF_ITS_OWN = {
    "wiki_build_demo", "wiki_check", "wiki_context", "wiki_context_flow", "wiki_context_schedule", "wiki_repo_read",
    "wiki_session_hook", "wiki_sync_from_kit", "wiki_sync_guarded", "wiki_template_sections",
}
# Each command is opened as Python opens a file by its path, with nothing left from the one before.
OPEN_EVERY_COMMAND = """
import json, runpy, sys
from pathlib import Path
scripts, before, found = Path(sys.argv[1]), list(sys.path), {}
for command in sorted(scripts.glob("wiki_*.py")):
    sys.path[:] = [str(scripts), *before]
    for name in [name for name in sys.modules if name == "_common" or name.split(".")[0] == "scripts"]:
        del sys.modules[name]
    root = runpy.run_path(str(command)).get("ROOT")
    found[command.stem] = root and str(root)
print(json.dumps(found))
"""


def test_common_imports_clean_and_bootstraps_path() -> None:
    # ROOT points at the repo root (parent of scripts/).
    assert COMMON_ROOT == ROOT
    assert (COMMON_ROOT / "scripts" / "_common.py").exists()
    # Importing the module made the repo root importable.
    assert str(COMMON_ROOT) in sys.path


def test_common_imports_via_spec_loader() -> None:
    # The scripts are loaded by some tests through spec_from_file_location; make
    # sure _common can be exec'd that way too without raising.
    spec = importlib.util.spec_from_file_location(
        "scripts._common", ROOT / "scripts" / "_common.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ROOT == ROOT


# Which wiki a command works on ----------------------------------------------

def _wiki(folder: Path, config: str = "") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CONFIG_FILE).write_text(config or f"repo_id: synthetic-{folder.name}\n", encoding="utf-8")
    return folder


def _where(folder: Path) -> Path:
    """A command that says its wiki, in a folder that has the code of the kit."""
    (folder / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/_common.py", folder / "scripts")
    command = folder / "scripts/wiki_where.py"
    command.write_text("from _common import ROOT\nprint(ROOT)\n", encoding="utf-8")
    return command


def _run(command: Path, *args: str, folder: Path, said: object = None) -> subprocess.CompletedProcess[str]:
    env = {name: value for name, value in os.environ.items() if name != SAID}
    if said is not None:
        env[SAID] = str(said)
    return subprocess.run([sys.executable, str(command), *args], cwd=folder, env=env, capture_output=True, text=True)


def _read(done: subprocess.CompletedProcess[str]) -> Path:
    assert done.returncode == 0, done.stderr
    return Path(done.stdout.strip())


def _why_it_stopped(done: subprocess.CompletedProcess[str]) -> str:
    """The one line of a command that could not start."""
    assert (done.returncode, done.stdout) == (125, ""), done.stderr
    assert done.stderr.startswith("wiki: ") and done.stderr.endswith(". Nothing was checked.\n")
    assert len(done.stderr.splitlines()) == 1
    return done.stderr


def test_every_command_works_on_the_wiki_that_was_said(tmp_path):
    wiki = _wiki(tmp_path / "garden")
    done = subprocess.run([sys.executable, "-c", OPEN_EVERY_COMMAND, str(ROOT / "scripts")], cwd=tmp_path,
                          env={**os.environ, SAID: str(wiki)}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert WITHOUT_A_ROOT_OF_ITS_OWN < found.keys()
    assert {name for name, root in found.items() if root is None} == WITHOUT_A_ROOT_OF_ITS_OWN
    assert {name: root for name, root in found.items() if root not in (None, str(wiki))} == {}


def test_a_command_called_from_another_wiki_stops_and_names_both(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "nobody"))
    wiki = _wiki(tmp_path / "garden")
    (wiki / "memories").mkdir()
    for folder in (wiki, wiki / "memories"):
        why = _why_it_stopped(_run(TODAY, folder=folder))
        assert f"the wiki in {ROOT}, " in why and f"the wiki in {wiki}. " in why and "--root" in why


def test_the_message_does_not_have_the_folder_of_the_person(tmp_path, monkeypatch):
    kit, wiki = _wiki(tmp_path / "home/kit"), _wiki(tmp_path / "home/garden")
    (tmp_path / "link").symlink_to(tmp_path / "home", target_is_directory=True)
    for home in "home", "link":
        monkeypatch.setenv("HOME", str(tmp_path / home))
        why = _why_it_stopped(_run(_where(kit) if home == "home" else kit / "scripts/wiki_where.py", folder=wiki))
        assert "the wiki in ~/kit, " in why and "the wiki in ~/garden. " in why and str(tmp_path) not in why


def test_the_folder_written_in_the_call_is_the_answer(tmp_path):
    wiki, other, command = _wiki(tmp_path / "garden"), _wiki(tmp_path / "pond"), _where(_wiki(tmp_path / "kit"))
    (wiki / "memories").mkdir()
    for call in (["--root", str(wiki)], [f"--root={wiki}"]):
        done = _run(TODAY, *call, "--json", folder=other)
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["repo_id"] == "synthetic-garden"
    for call in (["--root", str(wiki)], [f"--root={wiki}"], ["--root", "../garden"], ["--root", str(other), f"--root={wiki}"],
                 ["--root", str(other), "--root", str(wiki)]):
        assert _read(_run(command, *call, folder=other)) == wiki
    # Nothing after it is the same as nothing written, and the command complains of its own call.
    for call in (["--root"], ["--root="], ["--root", ""]):
        assert _read(_run(command, *call, folder=command.parent)) == tmp_path / "kit"
        _why_it_stopped(_run(command, *call, folder=other))


def test_the_folder_written_for_another_program_is_not_an_answer(tmp_path):
    kit, wiki = _wiki(tmp_path / "kit"), _wiki(tmp_path / "garden")
    _where(kit)
    program = tmp_path / "program.py"
    program.write_text(f"import sys\nsys.path.insert(0, {str(kit)!r})\nfrom scripts._common import ROOT\nprint(ROOT)\n",
                       encoding="utf-8")
    assert _read(_run(program, "--root", str(wiki), folder=tmp_path)) == kit


def test_a_written_folder_that_is_a_loop_of_links_is_left_to_the_command(tmp_path):
    wiki, loop = _wiki(tmp_path / "garden"), tmp_path / "synthetic-loop"
    loop.symlink_to(loop.name)
    command = ROOT / "scripts/wiki_coordination.py"
    call = ("--context-id", "root", "--approved-revision", "a" * 40, "--packet-request", "synthetic.json")
    for folder in (tmp_path, ROOT, wiki):
        done = _run(command, "--root", str(loop), *call, folder=folder)
        assert done.returncode == 1 or folder == wiki and done.returncode == 125, done.stderr
        answer = done.stdout + done.stderr
        assert answer and "Traceback" not in answer and loop.name not in answer


@pytest.mark.parametrize("same", ["repo_id: garden", "repo_id: 'garden'", 'repo_id:   "garden"  # the name', "repo_id: garden\t# the name",
                                  "\ufeffrepo_id: garden"])
def test_two_folders_of_one_wiki_are_the_same_wiki(tmp_path, same):
    command = _where(_wiki(tmp_path / "kit", "language: en\nrepo_id: garden\n"))
    # The mark of the encoding, which some editors write, is only a mark in the first place of the file.
    start = "" if same.startswith("\ufeff") else "# repo_id: other\n"
    worktree = _wiki(tmp_path / "worktree", f"{start}{same}\r\nlanguage: pt\n")
    assert _read(_run(command, folder=worktree)) == tmp_path / "kit"


@pytest.mark.parametrize(("one", "other"), [
    ("language: en\n", "language: en\n"), ("repo_id:\n", "repo_id:\n"), ("repo_id: # none\n", 'repo_id: ""\n'),
    ("repo_id: garden\n", "language: en\n"), ("repo_id: garden\n", "repo_id: garden-2\n"),
    ("repo_id: garden#1\n", "repo_id: garden#2\n"), ("repo_id: my garden\n", "repo_id: my pond\n"),
    ("repo_id: garden\n", "today:\n  repo_id: garden\n"),
])
def test_two_wikis_that_do_not_say_one_name_are_different(tmp_path, one, other):
    command, wiki = _where(_wiki(tmp_path / "kit", one)), _wiki(tmp_path / "garden", other)
    assert _read(_run(command, folder=tmp_path / "kit/scripts")) == tmp_path / "kit"
    why = _why_it_stopped(_run(command, folder=wiki))
    assert str(tmp_path / "kit") in why and str(wiki) in why


@pytest.mark.parametrize("mark", ["folder", "file"])
def test_a_repository_inside_the_folder_of_a_wiki_is_not_that_wiki(tmp_path, mark):
    wiki, repository = _wiki(tmp_path / "garden"), tmp_path / "garden/projects/pump"
    (wiki / ".git").mkdir()
    (repository / "src").mkdir(parents=True)
    # A worktree has a file in the place of the folder.
    (repository / ".git").mkdir() if mark == "folder" else (repository / ".git").write_text("gitdir: elsewhere\n")
    loose, of_a_wiki = _where(tmp_path / "code"), _where(_wiki(tmp_path / "kit"))
    assert _read(_run(loose, folder=wiki / "projects")) == wiki
    _why_it_stopped(_run(of_a_wiki, folder=wiki / "projects"))
    for folder in (repository, repository / "src"):
        assert CONFIG_FILE in _why_it_stopped(_run(loose, folder=folder))
        assert _read(_run(of_a_wiki, folder=folder)) == tmp_path / "kit"


def test_code_outside_a_wiki_works_on_the_wiki_of_the_current_folder(tmp_path):
    command, wiki = _where(tmp_path / "code"), _wiki(tmp_path / "garden")
    (wiki / "memories/beds").mkdir(parents=True)
    for folder in (wiki, wiki / "memories/beds"):
        assert _read(_run(command, folder=folder)) == wiki
    assert CONFIG_FILE in _why_it_stopped(_run(command, folder=tmp_path))


def test_a_said_folder_is_a_wiki_or_the_command_does_not_start(tmp_path):
    wiki, pond, empty = _wiki(tmp_path / "garden"), _wiki(tmp_path / "pond"), tmp_path / "empty"
    empty.mkdir()
    command = _where(_wiki(tmp_path / "kit"))
    link = tmp_path / "link"
    link.symlink_to(wiki, target_is_directory=True)
    for said in (wiki, link, "../garden"):
        # It is what ROOT is, also with a folder written in the call. In the commands that have the option, ROOT is
        # only what they work on without it, as the test below says.
        assert _read(_run(command, "--root", str(pond), folder=pond, said=said)) == wiki
    for said in (tmp_path / "missing", empty, wiki / CONFIG_FILE, ""):
        for folder in (wiki, tmp_path):
            assert f"{SAID} is '{said}'" in _why_it_stopped(_run(command, "--root", str(wiki), folder=folder, said=said))


def test_the_folder_written_in_the_call_is_more_than_the_said_one_in_a_command_that_takes_it(tmp_path):
    wiki, pond = _wiki(tmp_path / "garden"), _wiki(tmp_path / "pond")
    (wiki / "memories").mkdir()
    (pond / "memories").mkdir()
    for call, answer in ([], "synthetic-garden"), (["--root", str(pond)], "synthetic-pond"):
        done = _run(TODAY, *call, "--json", folder=tmp_path, said=wiki)
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["repo_id"] == answer


@pytest.mark.parametrize("name", ["pack", "vercel_preview", "web_deploy_bundle", "web_server", "web_snapshot"])
def test_a_command_opens_when_python_does_not_look_in_its_folder(tmp_path, name):
    env = {key: value for key, value in os.environ.items() if key != SAID}
    done = subprocess.run([sys.executable, "-I", str(ROOT / f"scripts/wiki_{name}.py"), "--help"], cwd=tmp_path,
                          env=env, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout.startswith("usage: "), done.stderr


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the folder that a process is in")
def test_the_current_folder_was_deleted(tmp_path):
    env = {name: value for name, value in os.environ.items() if name != SAID}
    inside, outside = _where(_wiki(tmp_path / "kit")), _where(tmp_path / "code")

    def run(*command: object) -> subprocess.CompletedProcess[str]:
        gone = tmp_path / "gone"
        gone.mkdir()
        return subprocess.run(["/bin/sh", "-c", 'cd "$1" && rmdir "$1" && shift && exec "$@"', "sh", str(gone),
                               sys.executable, *map(str, command)], env=env, capture_output=True, text=True)

    assert _read(run(inside)) == tmp_path / "kit"
    _why_it_stopped(run(outside))
    assert _read(run(outside, "--root", tmp_path / "kit")) == tmp_path / "kit"
    # A program that is not a file has no folder of its own to compare.
    assert _read(run("-c", f"import sys\nsys.path.insert(0, {str(tmp_path / 'kit')!r})\n"
                     "from scripts._common import ROOT\nprint(ROOT)")) == tmp_path / "kit"


# Whose code a program imports ------------------------------------------------

def test_a_script_of_the_wiki_finds_the_code_of_the_wiki_and_a_command_of_the_kit_does_not(tmp_path):
    """The same script and the same call, in a wiki with the copy of the kit and in one without it."""
    kit, copied, alone = tmp_path / "kit", _wiki(tmp_path / "copied"), _wiki(tmp_path / "alone")
    for code, wiki in ((copied, copied), (kit, alone)):
        command = _where(code)
        (code / "wiki_core").mkdir()
        (code / "wiki_core/__init__.py").write_text("NAME = 'kit'\n", encoding="utf-8")
        (wiki / "scripts").mkdir(exist_ok=True)
        (wiki / "garden_costs").mkdir()
        (wiki / "garden_costs/__init__.py").write_text("SEEDS = 12\n", encoding="utf-8")
        script = wiki / "scripts/costs.py"
        script.write_text("import sys\nfrom scripts._common import ROOT\nfrom garden_costs import SEEDS\n"
                          "from wiki_core import NAME\nprint(ROOT, SEEDS, NAME, sys.path.count(str(ROOT)))\n",
                          encoding="utf-8")
        env = {**{k: v for k, v in os.environ.items() if k not in (SAID, "WIKI_COMMAND")}, "PYTHONPATH": str(code)}
        done = subprocess.run([sys.executable, "scripts/costs.py"], cwd=wiki, env=env, capture_output=True, text=True)
        assert (done.stdout, done.returncode) == (f"{wiki} 12 kit 1\n", 0), done.stderr
        if code is wiki:
            continue
        # A file of the wiki with the name of one of the kit or of a library is not the one that is imported.
        for name in "wiki_core", "json":
            (wiki / name).mkdir()
            (wiki / name / "__init__.py").write_text("NAME = 'wiki'\n", encoding="utf-8")
        script.write_text(script.read_text(encoding="utf-8") + "import json\nprint(json.dumps(NAME))\n", encoding="utf-8")
        done = subprocess.run([sys.executable, "scripts/costs.py"], cwd=wiki, env=env, capture_output=True, text=True)
        assert (done.stdout, done.returncode) == (f'{wiki} 12 kit 1\n"kit"\n', 0), done.stderr
        # A command of the kit, by its file or by the installed `wiki`, has no code of the wiki.
        command.write_text("import sys\nfrom _common import ROOT\nassert str(ROOT) not in sys.path\nimport garden_costs\n",
                           encoding="utf-8")
        elsewhere = tmp_path / "bin/wiki"
        elsewhere.parent.mkdir()
        elsewhere.write_text(f"import runpy, sys\nsys.path.insert(0, {str(kit / 'scripts')!r})\n"
                             f"runpy.run_path({str(command)!r}, run_name='__main__')\n", encoding="utf-8")
        for program, by in ((command, {}), (elsewhere, {"WIKI_COMMAND": str(elsewhere)})):
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "WIKI_COMMAND")} | by
            done = subprocess.run([sys.executable, str(program)], cwd=wiki, env={**env, SAID: str(wiki)},
                                  capture_output=True, text=True)
            assert "No module named 'garden_costs'" in done.stderr, (program, done.stdout, done.stderr)


@pytest.mark.parametrize("flag", ["-c", "-", None])
def test_code_with_no_file_gets_no_code_of_the_wiki_wherever_it_runs(tmp_path, flag):
    """`python -c`, `python -` and code on the input have no file: the answer must not hang on the current folder."""
    kit, wiki = tmp_path / "kit", _wiki(tmp_path / "alone")
    _where(kit)
    inside = kit / "docs"
    inside.mkdir()
    code = f"import sys\nsys.path.insert(0, {str(kit / 'scripts')!r})\nfrom _common import ROOT\nprint(str(ROOT) in sys.path)\n"
    argv = [sys.executable] + ([flag, code] if flag == "-c" else [flag] if flag else [])
    env = {**{k: v for k, v in os.environ.items() if k not in (SAID, "WIKI_COMMAND", "PYTHONPATH")}, SAID: str(wiki)}
    for folder in (wiki, inside):
        done = subprocess.run(argv, cwd=folder, env=env, capture_output=True, text=True,
                              input=None if flag == "-c" else code)
        assert (done.stdout, done.returncode) == ("False\n", 0), (folder, done.stderr)
