"""The hooks that call the installed command: the one of Git before a push, and the ones that an agent runs in a session.

Everything here is invented: the wiki, its remote, the published kit and the computer. The secret is put together when a test
runs, because the check before a push also reads this file.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from test_pre_push import install, installed, repo
from test_pre_push_python import FORMER_HOOK
from test_wiki_launcher import SMALL_KIT, Computer, git, lock, publish, write

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ROOT / "docs/references/guides"
SECRET = "sk-proj-" + "z" * 48
SERVICE_PATH = "/usr/bin:/bin"
WITH_PATH = FORMER_HOOK.replace("#!/bin/sh\n", '#!/bin/sh\nPATH="/opt/synthetic/bin:$PATH"\nexport PATH\n')
# The files that the check before a push uses, and the small commands of the other tests.
NEEDED = ("scripts/wiki_pre_push.py", "scripts/wiki_session_hook.py", "wiki_core/page_reads.py", "wiki_core/detectors/__init__.py",
          "wiki_core/detectors/secrets.py")
KIT = {**SMALL_KIT, **{name: (ROOT / name).read_text(encoding="utf-8") for name in NEEDED}}
FORMER_COPY = "9e48b4b7"  # A commit of the kit from before the command `wiki`, with a check before a push.


class Place:
    """A wiki without a copy of the kit, with a worktree that has the copy of today and another with a former one."""

    def __init__(self, folder: Path) -> None:
        kit = folder / "kit"
        kit.mkdir()
        git(kit, "init", "-q", "-b", "main")
        version = publish(kit, "v1.2.0", KIT)
        self.computer = Computer(folder / "home", kit.as_uri())
        self.wiki = installed(self.computer.home / ".local/bin")
        self.root = folder / "garden"
        write(self.root, {"wiki.config.yaml": "repo_id: synthetic-garden\n", "wiki.lock": lock("v1.2.0", version), "page.md": "One.\n"})
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "A wiki")
        git(folder, "init", "-q", "--bare", "remote.git")
        git(self.root, "remote", "add", "origin", str(folder / "remote.git"))
        self.trees = {"without a copy": self.root}
        for name in "copy of today", "former copy":
            self.trees[name] = folder / name
            git(self.root, "worktree", "add", "-qb", name.replace(" ", "-"), str(folder / name))
        write(self.trees["copy of today"], KIT | {"wiki_core/__init__.py": '__version__ = "1.2.0"\n'})
        self.has_former = not subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{FORMER_COPY}^{{commit}}"],
                                             capture_output=True).returncode
        if self.has_former:
            files = subprocess.run(["git", "-C", str(ROOT), "archive", FORMER_COPY, "scripts", "wiki_core"], check=True, capture_output=True)
            with tarfile.open(fileobj=io.BytesIO(files.stdout)) as archive:
                archive.extractall(self.trees["former copy"], filter="data")
        for name, tree in self.trees.items():
            if tree != self.root:
                (tree / "wiki.lock").unlink()
                git(tree, "add", ".")
                git(tree, "commit", "-qm", name)
            git(tree, "push", "-q", "origin", "HEAD")
        self.install()
        self.changes = 0

    def service(self, **more: str) -> dict[str, str]:
        """What a service has: no `wiki` in its PATH, nor the Python of these tests."""
        git_settings = {name: value for name, value in self.computer.environment({}).items() if name.startswith("GIT_CONFIG_")}
        return {"HOME": str(self.computer.home), "PATH": SERVICE_PATH, **git_settings, **more}

    def install(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(self.wiki), "pre-push", "--install"], cwd=self.root, env=self.service(), check=True,
                              capture_output=True, text=True)

    def push(self, tree: Path, remote: str = "origin", **more: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "push", "--", remote, "HEAD"], cwd=tree, env=self.service(**more), capture_output=True, text=True)

    def change(self, tree: Path, text: str) -> None:
        self.changes += 1  # So that there is something to commit when another test had the same text.
        write(tree, {"page.md": f"{text}Change {self.changes}.\n"})
        git(tree, "add", "page.md")
        git(tree, "commit", "-qm", "A change")


@pytest.fixture(scope="module")
def place(tmp_path_factory) -> Place:
    return Place(tmp_path_factory.mktemp("hooks"))


@pytest.fixture
def tree(place, request):
    """A worktree, which goes back at the end to what the remote has of it."""
    name = getattr(request, "param", "without a copy")
    if name == "former copy" and not place.has_former:
        pytest.skip("this clone of the kit does not have its history")
    tree = place.trees[name]
    yield tree
    git(tree, "reset", "-q", "--hard", f"origin/{git(tree, 'branch', '--show-current')}")


# Before a push -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tree", ["without a copy", "copy of today", "former copy"], indirect=True)
def test_one_hook_serves_the_worktrees_with_and_without_a_copy(place, tree):
    place.change(tree, "Two.\n")
    done = place.push(tree)
    assert done.returncode == 0, done.stderr
    place.change(tree, f"token={SECRET}\n")
    place.change(tree, "Three.\n")  # What is no longer in the page still goes with the history.
    refused = place.push(tree)
    assert refused.returncode != 0 and "pre-push blocked: secret detected in pushed history" in refused.stderr
    assert SECRET not in refused.stdout + refused.stderr


def test_what_the_environment_says_does_not_change_who_checks(place, tree, tmp_path):
    accepts = tmp_path / "accepts"
    write(accepts, {**SMALL_KIT, "wiki_core/__init__.py": "", "scripts/wiki_pre_push.py": '"""Accept."""\n'})
    place.change(tree, f"token={SECRET}\n")
    assert subprocess.run([str(place.wiki), "pre-push"], cwd=tree, env=place.service(WIKI_KIT=str(accepts))).returncode == 0
    refused = place.push(tree, WIKI_KIT=str(accepts), WIKI_INSTALLED_CONTENT_ROOT=str(accepts), WIKI_COMMAND="/bin/true")
    assert refused.returncode != 0 and "secret detected" in refused.stderr


@pytest.mark.parametrize("remote", ["--help", "--install"])
def test_a_remote_with_the_name_of_an_option_does_not_skip_the_check(place, tree, remote):
    git(tree, "config", f"remote.{remote}.url", git(tree, "config", "remote.origin.url"))
    place.change(tree, f"token={SECRET}\n")
    refused = place.push(tree, remote)
    assert refused.returncode != 0 and "address of the remote starts with -" in refused.stderr


def test_a_worktree_whose_kit_cannot_start_cannot_push(place, tree):
    place.change(tree, "Two.\n")
    (tree / "wiki.lock").unlink()
    refused = place.push(tree)
    assert refused.returncode != 0 and "no wiki.lock" in refused.stderr and "Nothing was checked" in refused.stderr


@pytest.mark.parametrize("tree", ["without a copy", "copy of today"], indirect=True)
@pytest.mark.parametrize("name", ["wiki", "wiki-viva"])
def test_a_check_of_the_wiki_calls_the_command_of_the_hook(place, tree, tmp_path, name):
    other = tmp_path / "bin" / name  # Another program with this name, first in the PATH.
    write(other.parent, {name: "#!/bin/sh\nexit 7\n"})
    other.chmod(0o755)
    for code in 0, 3:
        write(tree, {"wiki.config.yaml": f"repo_id: synthetic-garden\npre_push:\n  quick_commands:\n    - [{name}, end, '{code}']\n"})
        git(tree, "add", ".")
        git(tree, "commit", "-qm", "A check of this wiki")
        for path in SERVICE_PATH, f"{other.parent}:{SERVICE_PATH}":
            done = place.push(tree, PATH=path)
            assert (done.returncode == 0, "pre-push blocked: check failed" in done.stderr) == (code == 0, code != 0), done.stderr


# The hook in the repository --------------------------------------------------------------------------------------------


def put(root: Path, text: str) -> Path:
    """The hook that is already there, where this command writes it."""
    hook = root / ".git/wiki-viva-hooks/pre-push"
    write(hook.parent, {"pre-push": text})
    hook.chmod(0o755)
    git(root, "config", "core.hooksPath", str(hook.parent))
    return hook


@pytest.mark.parametrize("former", [FORMER_HOOK, WITH_PATH], ids=["the one of the kit", "with a PATH"])
def test_the_former_hook_is_replaced(tmp_path, former):
    root = repo(tmp_path)
    hook = put(root, former)
    write(hook.parent, {"pre-commit": "#!/bin/sh\nexit 0\n"})
    assert install(root).stdout == "pre-push installed for this repository, in the place of the one that was there\n"
    assert f"\nwiki={tmp_path / 'bin/wiki'}\n" in hook.read_text(encoding="utf-8")
    assert hook.stat().st_mode & 0o777 == 0o755
    assert {path.name for path in hook.parent.iterdir()} == {"pre-push", "pre-commit"}


@pytest.mark.parametrize("text", [
    "#!/bin/sh\nexec ./other-checks\n", "",
    FORMER_HOOK.replace("exec ", "./other-checks || exit 1\nexec "),
    FORMER_HOOK.replace("exec ", "PATH=/opt/synthetic/bin other-checks || exit 1\nexec "),
    FORMER_HOOK.replace("root=", "wiki=x; ./other-checks || exit 1\nroot="),
    FORMER_HOOK + "./other-checks\n",
], ids=["another", "empty", "with a line", "with a command after a PATH", "with a command after a name", "with a line at the end"])
def test_what_somebody_else_wrote_is_refused_and_stays(tmp_path, text):
    root = repo(tmp_path)
    hook = put(root, text)
    refused = install(root, check=False)
    assert (refused.returncode, refused.stdout) == (1, "") and "guides/pre-push.md" in refused.stderr
    assert hook.read_text(encoding="utf-8") == text and [*hook.parent.iterdir()] == [hook]


@pytest.mark.parametrize("line, mine", [("exec ", "./other-checks || exit 1\nexec "), ("wiki=", "wiki=$(./which-wiki) && ./other-checks || exit 1 #")],
                         ids=["a line", "the place of the command"])
def test_what_somebody_put_in_the_new_hook_stays(tmp_path, line, mine):
    root = repo(tmp_path)
    install(root)
    hook = root / ".git/wiki-viva-hooks/pre-push"
    text = hook.read_text(encoding="utf-8").replace("\n" + line, "\n" + mine)
    assert mine in text
    write(hook.parent, {"pre-push": text})
    assert "was not changed" in install(root, check=False).stderr
    assert hook.read_text(encoding="utf-8") == text


def test_a_hook_in_another_place_is_refused_and_stays(tmp_path):
    root = repo(tmp_path)
    write(root, {".git/other/pre-push": FORMER_HOOK})
    git(root, "config", "core.hooksPath", str(root / ".git/other"))
    assert "already has hooks of its own" in install(root, check=False).stderr
    git(root, "config", "--unset", "core.hooksPath")
    hook = put(root, "")
    hook.unlink()
    hook.symlink_to(root / ".git/other/pre-push")
    assert "was not changed" in install(root, check=False).stderr
    assert hook.is_symlink() and (root / ".git/other/pre-push").read_text(encoding="utf-8") == FORMER_HOOK


def test_a_link_with_the_name_of_the_new_file_is_not_followed(tmp_path):
    root = repo(tmp_path)
    hook = put(root, FORMER_HOOK)
    write(root, {"mine.md": "Mine.\n"})
    (hook.parent / "pre-push.new").symlink_to(root / "mine.md")
    install(root)
    assert (root / "mine.md").read_text(encoding="utf-8") == "Mine.\n" and not hook.is_symlink()
    assert [*hook.parent.iterdir()] == [hook]


def test_the_hook_follows_the_command_to_another_folder(tmp_path):
    root = repo(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "remote.git")
    git(root, "remote", "add", "origin", str(tmp_path / "remote.git"))
    install(root)
    first, second = tmp_path / "bin/wiki", installed(tmp_path / "it's here $HOME" / "bin")
    first.unlink()
    push = ["git", "push", "origin", "HEAD:refs/heads/main"]
    refused = subprocess.run(push, cwd=root, capture_output=True, text=True)
    assert refused.returncode != 0 and f"pre-push blocked: {first} is not there" in refused.stderr
    for _ in range(2):  # The second one replaces a hook with a path in quotes.
        subprocess.run([str(second), "pre-push", "--install"], cwd=root, check=True)
    done = subprocess.run(push, cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_a_hook_that_could_not_work_is_not_written(tmp_path):
    root = repo(tmp_path)
    write(root, {"inside/wiki.config.yaml": ""})
    install_there = ["--root", "inside", "--install"]
    for call, reason in (([sys.executable, str(ROOT / "scripts/wiki_pre_push.py"), "--install"], "run `wiki pre-push --install`"),
                         ([str(installed(tmp_path / "bin")), "pre-push", *install_there], "the top folder of the repository")):
        refused = subprocess.run(call, cwd=root, capture_output=True, text=True, env={**os.environ, "WIKI_INSTALLED_CONTENT_ROOT": str(root)})
        assert (refused.returncode, refused.stdout) == (1, "") and reason in refused.stderr
    assert not (root / ".git/wiki-viva-hooks").exists()


# What the guides say ----------------------------------------------------------------------------------------------------


def test_the_lines_for_a_hook_of_somebody_else_work(place, tree):
    [lines] = re.findall(r"```sh\n(for word;.*?)```", (GUIDES / "pre-push.md").read_text(encoding="utf-8"), re.DOTALL)
    hook = place.root / ".git/wiki-viva-hooks/pre-push"
    write(hook.parent, {"pre-push": f"#!/bin/sh\necho other checks\n{lines}echo the end\n"})
    try:
        place.change(tree, "Two.\n")
        done = place.push(tree)
        assert done.returncode == 0 and "the end" in done.stdout + done.stderr, done.stderr
        place.change(tree, f"token={SECRET}\n")
        for remote, reason in ("origin", "secret detected"), ("--help", "starts with -"):
            git(tree, "config", f"remote.{remote}.url", git(tree, "config", "remote.origin.url"))
            refused = place.push(tree, remote)
            assert refused.returncode != 0 and reason in refused.stderr
    finally:
        hook.unlink()
        place.install()


def examples() -> list[tuple[str, str]]:
    """Each event and the line that a host gives to the shell, in the examples of the guide."""
    text = (GUIDES / "context-coordinators.md").read_text(encoding="utf-8")
    settings = [json.loads(block) for block in re.findall(r"```json\n(\{\n  \"hooks\".*?)```", text, re.DOTALL)]
    return [(event, hook["command"]) for each in settings for event, [group] in each["hooks"].items() for hook in group["hooks"]]


def test_the_examples_for_a_session_run_and_never_hold_the_agent(place, tree, tmp_path):
    found = examples()
    assert [event for event, _ in found] == ["SessionStart", "Stop", "SubagentStop"] * 2
    for event, line in found:
        def run(line: str, home: Path) -> subprocess.CompletedProcess[str]:
            return subprocess.run(["/bin/sh", "-c", line], cwd=tree, capture_output=True, text=True,
                                  env=place.service(HOME=str(home), CLAUDE_PROJECT_DIR=str(tree)),
                                  input=json.dumps({"hook_event_name": event, "cwd": str(tree), "agent_type": "executor"}))

        done = run(f"{line} --timeout 60", place.computer.home)
        assert done.returncode == 0 and json.loads(done.stdout), done.stderr
        # With an option that this version does not have, and on a computer without the command.
        assert run(f"{line} --no-such-option", place.computer.home).returncode == 125
        assert run(line, tmp_path).returncode == 127
