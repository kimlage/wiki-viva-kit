"""The command `wiki`: the wiki and the version of the kit that it runs, and what it says when it cannot start."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import wiki_launcher  # noqa: E402
import test_action_contribution as contribution  # noqa: E402

NEWEST = "v1.10.0"
# A kit with the few files that a version needs. The words of `where` say what the command found when it started.
WHERE = '''"""Say what this command works on."""
import json, os, subprocess, sys
from pathlib import Path

from _common import COMMAND
from scripts._common import ROOT
import wiki_core

names = "import os; print([name for name in os.environ if name.startswith('WIKI_')])"
print(json.dumps({"version": wiki_core.__version__, "kit": str(Path(__file__).parents[1]), "words": sys.argv[1:],
                  "wiki": str(ROOT), "command": COMMAND,
                  "left to others": subprocess.check_output([sys.executable, "-c", names], text=True).strip()}))
'''
HOOK = '''"""Take one option."""
import argparse

parser = argparse.ArgumentParser()
parser.add_argument("--mode")
parser.parse_args()
'''
SMALL_KIT = {
    "scripts/_common.py": (ROOT / "scripts/_common.py").read_text(encoding="utf-8"),
    "scripts/wiki_where.py": WHERE,
    "scripts/wiki_session_hook.py": HOOK,
    "scripts/wiki_other_hook.py": HOOK,
    "scripts/wiki_end.py": '"""End with a code."""\nimport sys\n\nsys.exit(int(sys.argv[1]))\n',
    "scripts/wiki_need.py": '"""Use a library."""\nimport importlib\nimport sys\n\nimportlib.import_module(sys.argv[1])\n',
    "scripts/wiki_only_here.py": '"""Serve the repository of the kit."""\n',
    "tests/test_where.py": "",
    "wiki.program-files.txt": "# What a version takes.\nwiki_core\nscripts\n\n:(exclude)scripts/wiki_only_here.py\n",
}


def git(folder: Path, *args: str) -> str:
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    environment |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid",
                           *args], env=environment, check=True, capture_output=True, text=True).stdout.strip()


def write(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")


def publish(kit: Path, version: str, files: dict[str, str], *, message: bool = True) -> str:
    """Commit these files and give the commit this version, as a tag with a message or as a name only."""
    write(kit, {"wiki_core/__init__.py": f'__version__ = "{version[1:]}"\n', **files})
    git(kit, "add", ".")
    git(kit, "commit", "-qm", version)
    git(kit, "tag", *(["-m", version] if message else []), version)
    return git(kit, "rev-parse", "HEAD")


def lock(version: str, commit: str) -> str:
    return f"version: {version}\ncommit: {commit}\n"


class Computer:
    """The home of a person who has `wiki`, in a computer where the address of the kit is the one that is said."""

    def __init__(self, home: Path, address: str) -> None:
        self.home, self.versions = home, home / ".local/share/wiki-viva"
        home.mkdir()
        self.reach(address)

    def reach(self, address: str) -> None:
        # A person may have Git write other ends of lines, or start repositories of the newer kind, and no version
        # of the kit follows that.
        (self.home / "gitconfig").write_text(
            f'[url "{address}"]\n\tinsteadOf = {wiki_launcher.KIT}\n'
            "[core]\n\tautocrlf = true\n[init]\n\tdefaultObjectFormat = sha256\n", encoding="utf-8")

    def environment(self, more: dict[str, str]) -> dict[str, str]:
        kept = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "WIKI_"))}
        return {**kept, "HOME": str(self.home), "GIT_CONFIG_GLOBAL": str(self.home / "gitconfig"),
                "GIT_CONFIG_NOSYSTEM": "1", "no_proxy": "*", **more}

    def call(self, *words: object) -> list[str]:
        return [sys.executable, str(ROOT / "wiki_launcher.py"), *map(str, words)]

    def run(self, *words: object, folder: Path, **more: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(self.call(*words), cwd=folder, env=self.environment(more), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def where(self, *words: object, folder: Path, **more: str) -> dict:
        done = self.run(*words, "where", folder=folder, **more)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)


def why_it_stopped(done: subprocess.CompletedProcess[str]) -> str:
    """The last line of a command that could not start. Nothing went to the answer."""
    assert (done.returncode, done.stdout) == (125, ""), done.stdout + done.stderr
    last = done.stderr.splitlines()[-1]
    assert last.startswith("wiki: ") and last.endswith(". Nothing was checked.") and "Traceback" not in done.stderr
    return last


@pytest.fixture(scope="module")
def kit(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("published") / "kit"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    publish(folder, "v1.2.0", SMALL_KIT)
    publish(folder, NEWEST, {}, message=False)
    publish(folder, "v2.0.0-rc1", {})
    publish(folder, "v0.9.0", {"wiki.program-files.txt": "wiki_core\nscripts\nguides\n"})
    git(folder, "rm", "-q", "wiki.program-files.txt")
    publish(folder, "v0.8.0", {})
    git(folder, "tag", "v1/other")
    return folder


@pytest.fixture
def computer(tmp_path, kit) -> Computer:
    return Computer(tmp_path / "home", kit.as_uri())


@pytest.fixture
def garden(tmp_path) -> Path:
    """A wiki in a Git repository, without a copy of the kit and without a version."""
    write(tmp_path / "garden", {"wiki.config.yaml": "repo_id: synthetic-garden\n", "memories/beds/index.md": ""})
    git(tmp_path / "garden", "init", "-q")
    return tmp_path / "garden"


# The version -------------------------------------------------------------------

def test_each_wiki_runs_the_version_that_it_names(tmp_path, kit, computer, garden):
    pond = tmp_path / "pond"
    write(pond, {"wiki.config.yaml": "repo_id: synthetic-pond\n"})
    assert "no wiki.lock" in why_it_stopped(computer.run("where", folder=garden))
    assert computer.run("use", "v1.2.0", folder=garden).returncode == 0
    # The newest is a number and not a word, and a version that is only a candidate waits for whoever asks for it.
    assert computer.run("use", folder=pond).returncode == 0
    commits = {version: git(kit, "rev-parse", f"{version}^{{commit}}") for version in ("v1.2.0", NEWEST)}
    computer.reach("http://127.0.0.1:1")  # From here on nothing answers.
    for wiki, version in (garden, "v1.2.0"), (pond, NEWEST), (garden, "v1.2.0"):
        text = (wiki / "wiki.lock").read_text(encoding="utf-8")
        assert text == ("# The Wiki Viva Kit this wiki runs. Install: https://github.com/kimlage/wiki-viva-kit#install\n"
                        + lock(version, commits[version]))
        folder = computer.versions / f"{version}-{commits[version]}"
        assert computer.where(folder=wiki) == {"version": version[1:], "kit": str(folder), "words": [], "wiki": str(wiki),
                                               "command": str(ROOT / "wiki_launcher.py"), "left to others": "[]"}
        assert computer.run("path", folder=wiki).stdout == f"{folder}\n"
        assert computer.run("version", folder=wiki).stdout.split() == ["wiki", str(wiki), "version", version, "kit", str(folder)]


def test_a_version_has_only_the_files_of_its_list_and_cannot_be_changed(computer, garden):
    assert computer.run("use", "v1.2.0", folder=garden).returncode == 0
    folder = Path(computer.run("path", folder=garden).stdout.strip())
    assert [entry.name for entry in computer.versions.iterdir()] == [folder.name]
    files = {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}
    assert {name for name in files if "__pycache__" not in name} == {
        "wiki_core/__init__.py", *(name for name in SMALL_KIT if name.startswith("scripts/") and "only_here" not in name)}
    assert (folder / "scripts/wiki_where.py").read_bytes() == WHERE.encode()
    assert any("__pycache__/wiki_where." in name for name in files)
    assert {path.stat().st_mode & 0o222 for path in (folder, *folder.rglob("*"))} == {0}
    listed = computer.run("help", folder=garden).stdout
    assert re.search(r"^wiki where +Say what this command works on\.$", listed, re.MULTILINE)
    assert "wiki other-hook " in listed and "only-here" not in listed


def test_the_next_download_takes_away_what_a_stopped_one_left(computer, garden):
    """Issue #567: a `.new-` folder older than a day goes, and one that a download writes in now stays."""
    old, young, other = (computer.versions / f".new-{name}" for name in ("stopped1", "running2", "notes-of-dana"))
    for folder in (old, young, other):
        write(folder, {"scripts/wiki_where.py": "print()\n"})
    for path in (*old.rglob("*"), old):  # A download stopped after it closed its files to changes.
        path.chmod(0o555 if path.is_dir() else 0o444)
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    for folder in (old, other):
        os.utime(folder, (two_days_ago, two_days_ago))
    assert computer.run("use", "v1.2.0", folder=garden).returncode == 0
    assert computer.run("where", folder=garden).returncode == 0
    assert not old.exists() and young.is_dir()
    assert sorted(entry.name for entry in computer.versions.iterdir() if entry.name.startswith(".new-")) == [other.name, young.name]


def test_nothing_runs_when_the_version_is_not_that_commit(kit, computer, garden):
    right, other = (git(kit, "rev-parse", f"{version}^{{commit}}") for version in ("v1.2.0", NEWEST))
    write(garden, {"wiki.lock": lock("v1.2.0", other)})
    # The second time, the computer has that commit, with its own version.
    for _ in range(2):
        why = why_it_stopped(computer.run("where", folder=garden))
        assert f"v1.2.0 is the commit {right[:12]} in the kit and {other[:12]} in wiki.lock" in why
        assert not [*computer.versions.glob("v1.2.0-*"), *computer.versions.glob(".new-*")]
        write(garden, {"pond/wiki.config.yaml": "", "pond/wiki.lock": lock(NEWEST, other)})
        assert computer.where(folder=garden / "pond")["version"] == "1.10.0"
    write(garden, {"wiki.lock": lock("v7.0.0", right)})
    assert "the kit has no version v7.0.0" in why_it_stopped(computer.run("where", folder=garden))


@pytest.mark.parametrize(("version", "reason"), [
    ("v0.9.0", "'guides' did not match any files"), ("v0.8.0", "v0.8.0 is from before the command `wiki`"),
])
def test_a_version_without_what_it_lists_is_not_left_on_the_computer(computer, garden, version, reason):
    assert reason in why_it_stopped(computer.run("use", version, folder=garden))
    assert [*computer.versions.iterdir()] == [] and not (garden / "wiki.lock").exists()


def test_without_the_network_the_reason_is_said(kit, computer, garden):
    computer.reach("http://127.0.0.1:1")
    write(garden, {"wiki.lock": lock("v1.2.0", git(kit, "rev-parse", "v1.2.0^{commit}"))})
    for words in ["where"], ["path"], ["use"]:
        assert "Git could not get the kit: fatal: unable to access " in why_it_stopped(computer.run(*words, folder=garden))
    assert not computer.versions.exists()


@pytest.mark.parametrize(("scheme", "limit", "reason"), [
    ("http", "SECONDS_IN_SILENCE", "Operation too slow"), ("https", "SECONDS_TO_ANSWER", "did not answer in 1 seconds"),
])
def test_a_server_that_takes_the_call_and_says_nothing_is_given_up(garden, monkeypatch, capsys, scheme, limit, reason):
    write(garden, {"wiki.lock": lock("v1.2.0", "a" * 40)})
    monkeypatch.chdir(garden)
    for name, value in {"HOME": str(garden.parent), "GIT_CONFIG_GLOBAL": os.devnull, "no_proxy": "*"}.items():
        monkeypatch.setenv(name, value)
    for name in "WIKI_VIVA_HOME", "WIKI_KIT":
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "argv", ["wiki", "where"])
    # The other limit stays as it is, so each of the two is proved alone.
    monkeypatch.setattr(wiki_launcher, limit, 1)
    with socket.create_server(("127.0.0.1", 0)) as silent:
        monkeypatch.setattr(wiki_launcher, "KIT", f"{scheme}://127.0.0.1:{silent.getsockname()[1]}/kit")
        with pytest.raises(SystemExit) as end:
            wiki_launcher.main()
    assert end.value.code == 125 and reason in capsys.readouterr().err


def test_processes_that_start_together_share_one_folder(computer, garden, kit):
    write(garden, {"wiki.lock": lock("v1.2.0", git(kit, "rev-parse", "v1.2.0^{commit}"))})
    together = [subprocess.Popen(computer.call("where"), cwd=garden, env=computer.environment({}), text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(6)]
    answers = [(process.communicate(), process.returncode) for process in together]
    assert [code for _, code in answers] == [0] * 6, answers
    assert {json.loads(out)["version"] for (out, _err), _ in answers} == {"1.2.0"}
    assert [entry.name for entry in computer.versions.iterdir()] == [Path(json.loads(answers[0][0][0])["kit"]).name]


def test_a_hook_of_git_does_not_disturb_the_download(computer, garden, tmp_path):
    here = str(tmp_path / "repository-of-the-hook")
    done = computer.run("use", "v1.2.0", folder=garden, GIT_DIR=here, GIT_WORK_TREE=here, GIT_INDEX_FILE=here,
                        GIT_OBJECT_DIRECTORY=here, WIKI_VIVA_HOME=str(tmp_path / "versions"))
    assert done.returncode == 0, done.stderr
    assert len([*(tmp_path / "versions").iterdir()]) == 1 and not computer.versions.exists()


def test_the_settings_of_the_current_repository_do_not_count_in_the_download(computer, garden, tmp_path):
    """Whoever sends a repository writes its settings, and Git can be told in them to run a program."""
    git(garden, "config", "protocol.ext.allow", "always")
    git(garden, "config", f"url.ext::sh -c touch% {tmp_path / 'ran'}% .insteadOf", wiki_launcher.KIT)
    # The person has no other address for the kit, and there is no network.
    why = why_it_stopped(computer.run("use", folder=garden, GIT_CONFIG_GLOBAL=os.devnull, no_proxy="", https_proxy="http://127.0.0.1:1"))
    assert f"unable to access '{wiki_launcher.KIT}/'" in why and not (tmp_path / "ran").exists()


def test_a_worktree_that_lost_its_repository_can_download(computer, garden):
    shutil.rmtree(garden / ".git")
    (garden / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    assert computer.run("use", "v1.2.0", folder=garden).returncode == 0


GOOD = lock("v1.2.0", "a" * 40)


@pytest.mark.parametrize("text", [
    f"<<<<<<< ours\n{GOOD}=======\n{lock(NEWEST, 'b' * 40)}>>>>>>> theirs\n", GOOD + GOOD, "", "# only a comment\n",
    "version: v1.2.0\n", f"commit: {'a' * 40}\n", f"commit: {'a' * 40}\nversion: v1.2.0\n", GOOD + "kit: elsewhere\n",
    lock("v1.2.0", "a" * 39), lock("v1.2.0", "A" * 40), lock("main", "a" * 40), lock("v1/../../x", "a" * 40),
    f'version = "v1.2.0"\ncommit = "{"a" * 40}"\n', f"  version: v1.2.0\n  commit: {'a' * 40}\n",
])
def test_a_lock_with_anything_else_stops(computer, garden, text):
    write(garden, {"wiki.lock": text})
    assert "wiki.lock has to have one line `version: ` and one line `commit: `" in why_it_stopped(computer.run("where", folder=garden))


def test_a_lock_that_is_not_text_or_not_a_file_stops(computer, garden):
    (garden / "wiki.lock").write_bytes(b"# instala\xe7\xe3o\n" + GOOD.encode())
    assert "wiki.lock has to have" in why_it_stopped(computer.run("where", folder=garden))
    (garden / "wiki.lock").unlink()
    (garden / "wiki.lock").mkdir()
    assert "wiki.lock" in why_it_stopped(computer.run("where", folder=garden))


def test_empty_lines_and_comments_do_not_count_in_a_lock(kit, computer, garden):
    text = f"# One\r\n\r\nversion: v1.2.0\r\n#two\r\n   \r\ncommit: {git(kit, 'rev-parse', 'v1.2.0^{commit}')}"
    (garden / "wiki.lock").write_bytes(text.encode())
    assert computer.where(folder=garden)["version"] == "1.2.0"


def test_a_version_is_only_named_when_the_kit_has_it(computer, garden):
    for version in "v7.0.0", "1.2.0", "main", "v1/other", "--help":
        assert f"the kit has no version '{version}'" in why_it_stopped(computer.run("use", version, folder=garden))
    assert "does not take 'v1.2.0'" in why_it_stopped(computer.run("use", NEWEST, "v1.2.0", folder=garden))
    assert not (garden / "wiki.lock").exists()
    write(garden, {"wiki.lock": "<<<<<<< ours\n"})  # A broken lock does not stop who writes it again.
    assert computer.run("use", "v2.0.0-rc1", folder=garden).returncode == 0
    assert computer.where(folder=garden)["version"] == "2.0.0-rc1"


def test_a_lock_that_is_a_link_is_not_written(tmp_path, computer, garden):
    other = tmp_path / "other.txt"
    (garden / "wiki.lock").symlink_to(other)
    for text in None, "Not of this wiki.\n":
        if text:
            other.write_text(text, encoding="utf-8")
        assert "wiki.lock is a link" in why_it_stopped(computer.run("use", "v1.2.0", folder=garden))
        assert other.read_text(encoding="utf-8") == text if text else not other.exists()


# The wiki ----------------------------------------------------------------------

def test_the_wiki_is_the_one_of_the_current_folder_or_of_the_root(tmp_path, computer, garden):
    assert computer.run("use", "v1.2.0", folder=garden).returncode == 0
    pond, repository = tmp_path / "pond", garden / "projects/pump"
    write(pond, {"wiki.config.yaml": "", "wiki.lock": (garden / "wiki.lock").read_text(encoding="utf-8")})
    (repository / "src").mkdir(parents=True)
    (repository / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")  # As in a worktree.
    # What was left in the environment by a command of another wiki is not an answer.
    left = {"WIKI_INSTALLED_CONTENT_ROOT": str(pond), "WIKI_COMMAND": "/other/wiki"}
    for folder in garden, garden / "memories/beds", garden / "projects":
        found = computer.where(folder=folder, **left)
        assert (found["wiki"], found["command"]) == (str(garden), str(ROOT / "wiki_launcher.py"))
    for folder, root in (tmp_path, garden), (pond, "../garden"), (repository, garden):
        assert computer.where("--root", root, folder=folder, **left)["wiki"] == str(garden)
        assert computer.where(f"--root={root}", folder=folder, **left)["wiki"] == str(garden)
    for folder in tmp_path, repository, repository / "src":
        assert "no wiki.config.yaml in the current folder" in why_it_stopped(computer.run("where", folder=folder, **left))
    for root in "missing", garden / "memories", garden / "wiki.config.yaml":
        assert f"no wiki.config.yaml in '{root}'" in why_it_stopped(computer.run("--root", root, "where", folder=garden))
    for words in ["--root"], ["--root", ""], ["--root", "", "where"], ["--root="], ["--root=", "where"]:
        assert "`--root` needs the folder" in why_it_stopped(computer.run(*words, folder=garden))


def test_the_help_shows_the_forms_of_the_command_before_it_needs_a_wiki(tmp_path, computer, garden):
    for folder, reason in (tmp_path, "no wiki.config.yaml in the current folder"), (garden, "no wiki.lock"):
        for words in [], ["help"], ["--help"]:
            done = computer.run(*words, folder=folder)
            assert (done.returncode, done.stdout) == (125, wiki_launcher.FORMS + "\n") and reason in done.stderr


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the folder that a process is in")
def test_the_current_folder_was_deleted(tmp_path, computer, garden):

    def run(*words: object) -> subprocess.CompletedProcess[str]:
        gone = garden / "gone"
        gone.mkdir()
        return subprocess.run(["/bin/sh", "-c", 'cd "$1" && rmdir "$1" && shift && exec "$@"', "sh", str(gone),
                               *computer.call(*words)], env=computer.environment({}), capture_output=True, text=True)

    for words in ["where"], ["use"]:
        assert "No such file or directory" in why_it_stopped(run(*words))
    assert run("--root", garden, "use", "v1.2.0").returncode == 0
    assert json.loads(run("--root", garden, "where").stdout)["wiki"] == str(garden)


# The code and how it ends --------------------------------------------------------

def test_a_repository_with_a_copy_of_the_kit_runs_its_copy(tmp_path, kit, computer):
    wiki = tmp_path / "garden"
    write(wiki, {**SMALL_KIT, "wiki_core/__init__.py": '__version__ = "0.1.0"\n', "wiki.config.yaml": "",
                 "wiki.lock": "<<<<<<< ours\n"})
    found = computer.where(folder=wiki / "scripts")
    assert (found["version"], found["kit"], found["wiki"]) == ("0.1.0", str(wiki), str(wiki))
    assert "the copy of the kit in this repository (0.1.0)" in computer.run("version", folder=wiki).stdout
    assert "has a copy of the kit" in why_it_stopped(computer.run("use", "v1.2.0", folder=wiki))
    # Another kit can be tried in a wiki with a copy and in one without it, and it says so each time.
    for copy in True, False:
        done = computer.run("where", folder=wiki, WIKI_KIT=os.path.relpath(kit, wiki))
        assert json.loads(done.stdout)["kit"] == str(kit)
        assert f"wiki: this is the kit in {kit}, because of WIKI_KIT" in done.stderr
        if copy:  # What is left behind when the copy is taken out is not a copy.
            (wiki / "wiki_core/__init__.py").unlink()
            (wiki / "wiki_core/__pycache__").mkdir(exist_ok=True)
            assert "wiki.lock has to have" in why_it_stopped(computer.run("where", folder=wiki))
    assert "wiki_core/__init__.py" in why_it_stopped(computer.run("where", folder=wiki, WIKI_KIT=str(tmp_path / "home")))


@pytest.mark.parametrize(("line", "reason"), [
    ("import no_such_library", "ModuleNotFoundError: No module named 'no_such_library'"),
    ("<<<<<<< ours", "SyntaxError: invalid syntax"), ("raise SystemExit(2)", "SystemExit: 2"),
    ("raise SystemExit('The copy is broken')", "SystemExit: The copy is broken"),
])
def test_a_copy_that_does_not_start_says_that_it_is_the_copy(tmp_path, computer, line, reason):
    wiki = tmp_path / "garden"
    write(wiki, {**SMALL_KIT, "wiki_core/__init__.py": '__version__ = "0.1.0"\n', "wiki.config.yaml": "",
                 "scripts/_common.py": f"{line}\n"})
    # In a hook, the 2 of that exit would hold the agent.
    for command in "session-hook", "where":
        why = why_it_stopped(computer.run(command, folder=wiki))
        assert why.startswith(f"wiki: the copy of the kit in this repository (0.1.0) could not start: {reason}")


def test_a_copy_may_take_out_of_the_environment_what_the_command_says(tmp_path, computer):
    wiki = tmp_path / "garden"
    write(wiki, {**SMALL_KIT, "wiki_core/__init__.py": '__version__ = "0.1.0"\n', "wiki.config.yaml": "", "scripts/_common.py":
                 SMALL_KIT["scripts/_common.py"] + "\nos.environ.pop('WIKI_COMMAND')\n"})
    assert computer.where(folder=wiki)["left to others"] == "[]"


def test_the_code_of_a_command_is_not_changed_but_for_the_hook(kit, computer, garden):
    def run(*words: str) -> subprocess.CompletedProcess[str]:
        return computer.run(*words, folder=garden, WIKI_KIT=str(kit))

    assert [run("end", str(code)).returncode for code in (0, 1, 2, 3, 125)] == [0, 1, 2, 3, 125]
    assert json.loads(run("where", "--root", "x", "help").stdout)["words"] == ["--root", "x", "help"]
    assert (run("session-hook", "--mode", "observe").returncode, run("session-hook", "--other").returncode) == (0, 125)
    assert run("other-hook", "--other").returncode == 2
    for command in "wehre", "Where", "../where", "scripts/wiki_where", "--version", "-c", "":
        assert f"there is no command '{command}' in the kit in WIKI_KIT" in why_it_stopped(run(command))
    for command in "help", "path", "version":
        assert f"`wiki {command}` does not take 'x'" in why_it_stopped(run(command, "x"))
    assert run().stdout == run("--help").stdout == run("-h").stdout == run("help").stdout != ""


@pytest.mark.parametrize(("link", "answer"), [("", "prepared"), ("[More](no-such-page.md)\n", "refused")])
def test_a_proposal_is_checked_in_its_own_folder_and_not_in_the_wiki(tmp_path, computer, link, answer):
    wiki = tmp_path / "garden"
    wiki.mkdir()
    page, request = contribution.fixture(wiki)
    write(wiki, {".gitignore": "__pycache__/\ndata/derived/\n", "scripts/_common.py": SMALL_KIT["scripts/_common.py"], "scripts/wiki_audit.py":
                 f"from _common import ROOT\nassert 'no-such-page' not in (ROOT / '{page.relative_to(wiki).as_posix()}').read_text()\n"})
    contribution.git(wiki, "add", ".")
    contribution.git(wiki, "commit", "-qm", "A check that reads the action")
    change = request["files"][0]
    change["base_commit"], change["text"] = contribution.git(wiki, "rev-parse", "HEAD"), change["text"] + link
    change["sha256"] = contribution.sha(change["text"])
    write(tmp_path, {"request.json": json.dumps(request), "review.json": json.dumps(contribution.review(request))})
    done = computer.run("contribution", "prepare", "--request", tmp_path / "request.json", "--review", tmp_path / "review.json",
                        "--apply", folder=wiki, WIKI_KIT=str(ROOT), GIT_CONFIG_GLOBAL=os.devnull)
    result = json.loads(done.stdout)
    assert result["status"] == answer, result
    assert (done.returncode, result.get("error", "")[:21]) == ((0, "") if answer == "prepared" else (1, "proposal_gate_failed:"))


def test_a_command_that_starts_itself_again_keeps_its_wiki(computer, garden):
    done = computer.run("pre-push", folder=garden, WIKI_KIT=str(ROOT))
    assert (done.returncode, done.stdout) == (0, ""), done.stderr


@pytest.mark.parametrize(("library", "how"), [
    ("synthetic_library.part", "needs the library 'synthetic_library'"), ("synthetic_library", "If the kit uses it, install `wiki` again with `--reinstall`; if only this wiki uses it, "),
    ("googleapiclient.synthetic", "Install `wiki` with the extra `drive`"), ("google.synthetic", "with the extra `drive`"),
])
def test_a_library_that_is_missing_stops_and_says_what_to_install(kit, computer, garden, library, how):
    assert how in why_it_stopped(computer.run("need", library, folder=garden, WIKI_KIT=str(kit)))


# The kit as it is ----------------------------------------------------------------

LISTED = wiki_launcher.lines_of((ROOT / wiki_launcher.PROGRAM_FILES).read_text(encoding="utf-8"))
LEFT_OUT = {"sync-from-kit"}


def tracked(*paths: str) -> set[str]:
    """The files of the kit, with the ones that are about to be committed."""
    return {name for name in git(ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *paths).split("\0")
            if name and (ROOT / name).is_file()}


@pytest.mark.parametrize("line", LISTED)
def test_each_line_of_the_list_has_files_in_the_kit(line):
    assert tracked(line.removeprefix(":(exclude)"))


def test_the_package_has_both_names_and_the_libraries_of_the_kit():
    tomllib = pytest.importorskip("tomllib")  # Python 3.10 does not have it.
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert package["project"]["scripts"] == dict.fromkeys(("wiki", "wiki-viva"), "wiki_launcher:main")
    # `wiki` and `scripts` are names that a wiki may use for its own code.
    assert package["tool"]["setuptools"]["py-modules"] == ["wiki_launcher"]
    asked = {line.partition("#")[0].strip() for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()}
    libraries = package["project"]["dependencies"]
    assert {re.split("[<>=]", library)[0] for library in libraries} == {
        "PyYAML", "markdown-it-py", "jsonschema", "openpyxl", "python-docx", "pypdf"}
    assert set(libraries) <= asked
    # A wiki with a copy of the kit writes its own `requirements.txt` from the list of the setup guide.
    guide = (ROOT / ".skills/wiki-viva/reference/setup.md").read_text(encoding="utf-8")
    listed = re.search(r"```text\n(PyYAML.+?)\n```", guide, re.DOTALL)
    assert listed and listed[1].splitlines() == libraries


def test_no_command_of_the_kit_has_a_name_that_the_launcher_answers():
    assert not {"use", "path", "version", "help"} & wiki_launcher.commands(ROOT).keys()


def test_an_archive_of_the_kit_still_has_every_file():
    """The installed version selects files from a complete Git archive."""
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "HEAD"], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as opened:
        files = {entry.name for entry in opened if not entry.isdir()}
    assert files == set(git(ROOT, "ls-tree", "-rz", "--name-only", "HEAD").strip("\0").split("\0"))


def test_a_version_of_this_kit_works_in_a_wiki_without_a_copy(tmp_path, garden):
    kit = tmp_path / "kit"
    for name in tracked(*(line for line in LISTED if not line.startswith(":"))):
        (kit / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, kit / name)
    git(kit, "init", "-q", "-b", "main")
    git(kit, "add", "--force", ".")
    git(kit, "commit", "-qm", "Synthetic version")
    git(kit, "tag", "v9.9.9")
    computer = Computer(tmp_path / "home", kit.as_uri())
    done = computer.run("use", folder=garden)
    assert done.returncode == 0, done.stderr
    installed = Path(computer.run("path", folder=garden).stdout.strip())
    assert {path.relative_to(installed).as_posix() for path in installed.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts} == tracked(*LISTED)
    assert wiki_launcher.commands(ROOT).keys() - wiki_launcher.commands(installed).keys() == LEFT_OUT

    write(garden, {"wiki.config.yaml": "repo_id: synthetic-garden\ncontexts: garden\ncheck:\n  run: [links]\n"})
    done = computer.run("check", folder=garden / "memories")
    command = (ROOT / "wiki_launcher.py").as_posix()
    assert done.stdout.startswith(f"Wiki: {garden.as_posix()}, branch "), done.stderr
    assert done.stdout.splitlines()[0].endswith(f", answered by {command}.")
    assert done.stdout.splitlines()[1] == f"Kit: ~/.local/share/wiki-viva/{installed.name}."

    # Without its library, each of these would end well and with nothing read.
    from docx import Document
    from openpyxl import Workbook
    document, workbook = Document(), Workbook()
    document.add_paragraph("The apple tree is pruned in winter.")
    workbook.active.append(["north bed", "beans"])
    document.save(garden / "beds.docx")
    workbook.save(garden / "beds.xlsx")
    for source in "beds.docx", "beds.xlsx":
        done = computer.run("ingest", "--source", source, "--context", "garden", folder=garden)
        assert done.returncode == 0, done.stderr
        answer = json.loads(done.stdout)
        assert (answer["llm_context_status"], answer["chunk_count"], answer["warnings"]) == ("pending", 1, [])
