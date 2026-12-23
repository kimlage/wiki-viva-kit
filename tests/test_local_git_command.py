"""An older Git may read a complete clone, and never downloads for a partial one.

Git learned ``--no-lazy-fetch`` in 2.45 and stops at an option it does not know.
A wiki audit on an older system ended there, without saying why. The older Git
is simulated by a wrapper that refuses the option exactly as Git does.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

import scripts.wiki_audit as audit
from wiki_core import git_env, patch_equivalence
from wiki_core.git_safety import GitSafetyError, resolved_git_executable

pytestmark = pytest.mark.skipif(os.name == "nt", reason="uses a POSIX shell wrapper")


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, text=True, capture_output=True).stdout.strip()


def wrapper(folder: Path, body: str) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "git"
    path.write_text(f"#!/bin/sh\n{body}\nexec {shlex.quote(resolved_git_executable())} \"$@\"\n")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def older_git(tmp_path, monkeypatch):
    path = wrapper(tmp_path / "older", 'if [ "$1" = "--no-lazy-fetch" ]; then echo "unknown option: $1" >&2; exit 129; fi')
    monkeypatch.setattr(git_env, "local_git_executable", lambda: path)
    return path


@pytest.fixture
def source(tmp_path):
    """A wiki whose proposal changed a page, so its base has an older body."""
    root = tmp_path / "source"
    (root / "memories").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    git(root, "config", "uploadpack.allowFilter", "true")
    (root / "wiki.config.yaml").write_text(
        "paths:\n  memory_root: memories\naudit:\n  freshness_scope: impact\n"
        "  freshness_base: origin/main\n  information_impact: use_scoped\n")
    page = root / "memories/first.md"
    text = ("---\npage_id: first\npage_type: action\ncontext: system\nvisibility: private_self\n"
            "updated_at: 2026-01-10\nstale_after_days: 30\naction_state: ready\n---\n\n# First\n\nBase body.\n")
    page.write_text(text)
    git(root, "add", ".")
    git(root, "commit", "-qm", "synthetic base")
    git(root, "checkout", "-qb", "proposal")
    page.write_text(text.replace("Base body.", "Proposed body.").replace("action_state: ready", "action_state: done"))
    git(root, "commit", "-qam", "synthetic proposal")
    return root


def clone(source: Path, name: str, *options: str) -> Path:
    target = source.parent / name
    git(source.parent, "clone", "-q", "--no-local", "--branch", "proposal", *options, source.as_uri(), str(target))
    return target


def missing_objects(root: Path) -> set[str]:
    listing = git(root, "rev-list", "--objects", "--all", "--missing=print")
    return {line for line in listing.splitlines() if line.startswith("?")}


def test_current_git_receives_the_option_and_is_asked_only_once(tmp_path, monkeypatch):
    calls = tmp_path / "calls"
    path = wrapper(tmp_path / "current", f'echo "$1" >> {shlex.quote(str(calls))}')
    monkeypatch.setattr(git_env, "local_git_executable", lambda: path)
    for root in (tmp_path, str(tmp_path), "relative"):
        assert git_env.local_git_command(root) == [path, "--no-lazy-fetch", "-C", str(root)]
    assert calls.read_text().splitlines() == ["--no-lazy-fetch"]
    # A different program at the same path is another Git.
    wrapper(tmp_path / "current", "exit 129")
    with pytest.raises(GitSafetyError, match="configuration is unavailable"):
        git_env.local_git_command(tmp_path)


def test_a_git_that_does_not_work_is_refused_and_asked_again(tmp_path, monkeypatch):
    path = wrapper(tmp_path / "broken", "exit 1")
    monkeypatch.setattr(git_env, "local_git_executable", lambda: path)
    for _ in range(2):
        with pytest.raises(GitSafetyError, match="local Git is unavailable"):
            git_env.local_git_command(tmp_path)


def test_older_git_reads_a_complete_clone_without_the_option(source, older_git):
    complete = clone(source, "complete")
    assert git_env.local_git_command(complete) == [older_git, "-C", str(complete)]
    assert b"Base body." in git_env.local_git_tree(complete, "show", "origin/main:memories/first.md")


@pytest.mark.parametrize(("settings", "partial"), [
    ({"remote.origin.promisor": "true"}, True),
    ({"remote.Fork.With.Dots.promisor": "yes"}, True),
    ({"remote.origin.partialclonefilter": "blob:none"}, True),
    ({"core.repositoryformatversion": "1", "extensions.partialClone": "origin"}, True),
    ({"remote.origin.promisor": "false"}, False),
    ({"remote.origin.promisor": "false", "remote.other.promisor": "1"}, True),
    ({"remote.origin.url": "https://example.invalid/promisor", "branch.promisor.remote": "origin"}, False),
])
def test_older_git_recognizes_every_setting_that_allows_downloads(tmp_path, older_git, settings, partial):
    git(tmp_path, "init", "-q")
    for key, value in settings.items():
        git(tmp_path, "config", key, value)
    if partial:
        with pytest.raises(git_env.PartialCloneError, match="partial clone; use a complete clone or a newer Git"):
            git_env.local_git_command(tmp_path)
    else:
        assert git_env.local_git_command(tmp_path) == [older_git, "-C", str(tmp_path)]


def test_a_setting_without_a_value_counts_as_enabled(tmp_path, older_git):
    git(tmp_path, "init", "-q")
    with (tmp_path / ".git/config").open("a") as stream:
        stream.write('[remote "origin"]\n\tpromisor\n')
    with pytest.raises(git_env.PartialCloneError):
        git_env.local_git_command(tmp_path)


def test_a_partial_clone_downloads_nothing_with_any_git(source, older_git, monkeypatch):
    partial = clone(source, "partial", "--filter=blob:none")
    missing = missing_objects(partial)
    assert missing
    with pytest.raises(git_env.PartialCloneError):
        git_env.local_git_tree(partial, "show", "origin/main:memories/first.md")
    with pytest.raises(patch_equivalence.EquivalenceError, match="partial clone; use a complete clone or a newer Git"):
        patch_equivalence.commit(partial, "HEAD")
    monkeypatch.undo()
    with pytest.raises(GitSafetyError, match="git tree enumeration unavailable"):
        git_env.local_git_tree(partial, "show", "origin/main:memories/first.md")
    assert missing_objects(partial) == missing


NOT_RUN = (
    "ERROR: the next checks did not run: they could download the objects that this partial clone does not have; "
    "use a complete clone\n"
    "wiki_audit: audit coverage unavailable; checks not completed: "
    "action_state_transitions, source_lifecycle_transitions, freshness_budget\n")


def run_audit(root: Path, monkeypatch, capsys) -> tuple[int, str]:
    monkeypatch.setattr(audit, "ROOT", root)
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check", "--only",
                                      "action_state_transitions,source_lifecycle_transitions,freshness_budget"])
    return audit.main(), capsys.readouterr().out


def test_the_audit_of_a_complete_clone_does_not_depend_on_the_git_version(source, monkeypatch, capsys, request):
    complete = clone(source, "complete")
    current = run_audit(complete, monkeypatch, capsys)
    assert "memories/first.md" in current[1] and "coverage unavailable" not in current[1]
    request.getfixturevalue("older_git")
    assert run_audit(complete, monkeypatch, capsys) == current


def test_the_audit_says_why_an_older_git_cannot_read_a_partial_clone(source, older_git, monkeypatch, capsys):
    """Later checks read with plain Git, which would download what was refused."""
    partial = clone(source, "partial", "--filter=blob:none")
    missing = missing_objects(partial)
    assert run_audit(partial, monkeypatch, capsys) == (1, (
        "ERROR: check action_state_transitions stopped: git rev-parse could not read the audit base: "
        "this Git is older than 2.45 and could download objects missing from this partial clone; "
        "use a complete clone or a newer Git\n" + NOT_RUN))
    assert missing_objects(partial) == missing


def test_the_audit_of_a_git_that_does_not_work_still_ends_with_a_report(source, tmp_path, monkeypatch, capsys):
    path = wrapper(tmp_path / "broken", "exit 1")
    monkeypatch.setattr(git_env, "local_git_executable", lambda: path)
    code, output = run_audit(source, monkeypatch, capsys)
    assert code == 1
    assert output.startswith("ERROR: check action_state_transitions stopped: git rev-parse could not read "
                             "the audit base: local Git is unavailable\n")
    assert "wiki_audit: audit coverage unavailable; checks not completed: action_state_transitions" in output
