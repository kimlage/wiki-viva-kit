"""The pages of a Git revision reach a private folder, and the repository stays as it was."""

from __future__ import annotations

import os
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from wiki_core import git_env
from wiki_core.revision_folder import RevisionError, RevisionFolder

IDENTITY = ("-c", "user.name=Example", "-c", "user.email=example@example.org", "-c", "commit.gpgSign=false")


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *IDENTITY, *args], cwd=root, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _commit(root: Path, pages: dict[str, str | None]) -> str:
    for name, text in pages.items():
        path = root / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "--message", "pages")
    return _git(root, "rev-parse", "HEAD")


def _files(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8")
            for path in folder.rglob("*") if path.is_file()}


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    root = tmp_path / "wiki"
    root.mkdir()
    _git(root, "init", "--quiet", "--initial-branch=main")
    _commit(root, {"wiki.config.yaml": "repo_id: example\n", "memories/index.md": "# Início\n", "memories/a/one.md": "one\n"})
    return root


def test_the_revision_is_read_and_not_the_files_of_whoever_works_there(repository: Path) -> None:
    (repository / "memories/link.md").symlink_to("/etc/hosts")
    commit = _commit(repository, {"tool.py": "print()\n", "photo.png": "not a page", "memories/note.txt": "no"})
    expected = {"wiki.config.yaml": "repo_id: example\n", "memories/index.md": "# Início\n", "memories/a/one.md": "one\n"}
    _git(repository, "switch", "--quiet", "--create", "other")
    _commit(repository, {"memories/index.md": "# Other branch\n"})
    (repository / "memories/a/one.md").write_text("not committed\n", encoding="utf-8")
    (repository / "memories/a/new.md").write_text("not added\n", encoding="utf-8")

    with RevisionFolder(repository, "main") as revision:
        # Pages and configuration only: no code, no attachment, and a link to another file is not followed.
        assert _files(revision.refresh()) == expected
        assert revision.commit == commit
        assert not any(path.is_symlink() for path in revision.path.rglob("*"))


def test_the_repository_stays_as_it_was(repository: Path) -> None:
    _git(repository, "switch", "--quiet", "--create", "other")
    (repository / "memories/index.md").write_text("half done\n", encoding="utf-8")
    _git(repository, "add", "memories/index.md")
    (repository / "memories/a/one.md").write_text("not added\n", encoding="utf-8")

    def state() -> list[tuple[str, int, int, bytes]]:
        return sorted((path.relative_to(repository).as_posix(), path.stat().st_mtime_ns, path.stat().st_ino, path.read_bytes())
                      for path in repository.rglob("*") if path.is_file())

    before = state()
    with RevisionFolder(repository, "main") as revision:
        revision.refresh()
        revision.refresh()
    assert state() == before
    assert _git(repository, "branch", "--show-current") == "other"


def test_a_new_commit_changes_only_what_it_touched(repository: Path) -> None:
    with RevisionFolder(repository, "main") as revision:
        folder = revision.refresh()
        kept = (folder / "wiki.config.yaml").stat()
        _commit(repository, {"memories/index.md": "# Changed\n", "memories/a/one.md": None, "memories/b/two.md": "two\n"})
        assert revision.refresh() == folder
        assert _files(folder) == {"wiki.config.yaml": "repo_id: example\n", "memories/index.md": "# Changed\n", "memories/b/two.md": "two\n"}
        assert not (folder / "memories/a").exists()
        now = (folder / "wiki.config.yaml").stat()
        assert (now.st_ino, now.st_mtime_ns) == (kept.st_ino, kept.st_mtime_ns)


@pytest.mark.parametrize("lost", ["memories/index.md", "wiki.config.yaml", "memories/a", "."])
@pytest.mark.parametrize("new_commit", [False, True])
def test_what_the_system_removed_from_the_folder_comes_back(repository: Path, lost: str, new_commit: bool) -> None:
    with RevisionFolder(repository, "main") as revision:
        folder = revision.refresh()
        expected = _files(folder)
        gone = folder / lost
        shutil.rmtree(gone) if gone.is_dir() else gone.unlink()
        if new_commit:
            _commit(repository, {"memories/a/one.md": None, "memories/b/two.md": "two\n"})
            expected = {**expected, "memories/b/two.md": "two\n"}
            del expected["memories/a/one.md"]
        folder = revision.refresh()
        assert _files(folder) == expected
        if os.name == "posix":
            assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert revision.refresh() == folder
    assert not folder.exists()


def test_a_page_and_a_folder_can_exchange_names(repository: Path) -> None:
    with RevisionFolder(repository, "main") as revision:
        folder = revision.refresh()
        _commit(repository, {"memories/a/one.md": None})
        _commit(repository, {"memories/a/one.md/inside.md": "inside\n"})
        assert _files(revision.refresh())["memories/a/one.md/inside.md"] == "inside\n"
        _commit(repository, {"memories/a/one.md/inside.md": None})
        (repository / "memories/a/one.md").rmdir()
        _commit(repository, {"memories/a/one.md": "a page again\n"})
        revision.refresh()
        assert (folder / "memories/a/one.md").read_text(encoding="utf-8") == "a page again\n"


@pytest.mark.parametrize("ref", ["", "--output=x", "-", "main x", "main:wiki.config.yaml", "main\n", "missing", "origin/main"])
def test_a_name_that_is_not_a_revision_is_refused(repository: Path, ref: str) -> None:
    with pytest.raises(RevisionError), RevisionFolder(repository, ref) as revision:
        revision.refresh()


def test_a_folder_without_a_repository_says_so(tmp_path: Path) -> None:
    with RevisionFolder(tmp_path, "main") as revision, pytest.raises(RevisionError, match="main is not a revision of the repository in"):
        revision.refresh()


def test_an_incomplete_copy_fails_and_the_next_try_is_whole(repository: Path) -> None:
    blob = _git(repository, "rev-parse", "main:memories/index.md")
    stored = repository / ".git/objects" / blob[:2] / blob[2:]
    away = repository.parent / "away"
    stored.rename(away)
    with RevisionFolder(repository, "main") as revision:
        with pytest.raises(RevisionError, match="not complete"):
            revision.refresh()
        assert revision.commit == ""
        away.rename(stored)
        assert _files(revision.refresh())["memories/index.md"] == "# Início\n"


@pytest.fixture
def older_git(tmp_path: Path, monkeypatch) -> None:
    """A Git from before 2.45, which stops at the option that forbids a download."""
    path = tmp_path / "older-git"
    path.write_text("#!/bin/sh\n[ \"$1\" = --no-lazy-fetch ] && exit 129\n"
                    f"exec {shlex.quote(git_env.local_git_executable())} \"$@\"\n", encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setattr(git_env, "local_git_executable", lambda: str(path))


@pytest.mark.skipif(os.name == "nt", reason="the older Git is a shell script")
def test_an_older_git_reads_a_whole_copy_and_refuses_a_partial_one(repository: Path, older_git) -> None:
    with RevisionFolder(repository, "main") as revision:
        assert "memories/index.md" in _files(revision.refresh())
    _git(repository, "config", "remote.origin.promisor", "true")
    _git(repository, "config", "remote.origin.partialclonefilter", "blob:none")
    with RevisionFolder(repository, "main") as revision, pytest.raises(git_env.PartialCloneError, match="older than 2.45"):
        revision.refresh()


def test_the_folder_is_only_for_this_user_and_goes_away(repository: Path) -> None:
    with RevisionFolder(repository, "main") as revision:
        folder = revision.refresh()
        if os.name == "posix":
            assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert not folder.exists()
