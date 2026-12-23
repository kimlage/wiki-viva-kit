"""A link resolved through folders already followed leads where pathlib says."""

from __future__ import annotations

import os
import random
from pathlib import Path

import pytest

from wiki_core import traversal
from wiki_core.traversal import nested_git_boundary_cache, repository_relative

PARTS = ("memories", "topic", "page.md", "missing", "shortcut", "loop", "outside", "alias.md", "..", "..", ".", "",
         "a\0b", "x" * 300)


@pytest.fixture()
def wiki(tmp_path: Path) -> Path:
    root = tmp_path / "wiki"
    (root / "memories" / "topic").mkdir(parents=True)
    (root / "memories" / "topic" / "page.md").write_text("page\n", encoding="utf-8")
    (tmp_path / "outside").mkdir()
    try:
        (root / "shortcut").symlink_to("memories/topic", target_is_directory=True)
        (root / "outside").symlink_to(tmp_path / "outside", target_is_directory=True)
        (root / "alias.md").symlink_to("memories/topic/page.md")
        (root / "loop").symlink_to("loop")
    except OSError:
        pytest.skip("this system does not create symlinks")
    return root


def by_pathlib(path: str, root: Path) -> str | None:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def answer(resolve, path: str, root: Path):
    try:
        return resolve(path, root)
    except (OSError, RuntimeError) as exc:  # A symlink loop, by the version of Python.
        return type(exc)


def test_a_run_answers_as_pathlib_does(wiki: Path) -> None:
    rng = random.Random(3)
    paths = [str(wiki) + "/" + "/".join(rng.choices(PARTS, k=rng.randint(1, 6))) for _ in range(4000)]
    paths += [str(wiki), str(wiki) + "-other/page.md", "/", str(wiki / "memories" / "topic" / "page.md")]
    expected = [answer(by_pathlib, path, wiki) for path in paths]
    assert [answer(repository_relative, path, wiki) for path in paths] == expected
    with nested_git_boundary_cache():
        assert [answer(repository_relative, path, wiki) for path in paths] == expected
        assert [answer(repository_relative, path, wiki) for path in paths] == expected
    assert {"memories/topic/page.md", "memories/topic", "missing", ".", None} <= set(expected)


@pytest.mark.skipif(os.name == "nt", reason="Windows always asks pathlib")
def test_each_folder_is_followed_once_and_the_last_part_every_time(wiki: Path, monkeypatch) -> None:
    looked: list[str] = []
    original = os.lstat
    monkeypatch.setattr(traversal.os, "lstat", lambda path: looked.append(str(path)) or original(path))
    page, topic = str(wiki / "memories/topic/page.md"), str(wiki / "memories/topic")
    with nested_git_boundary_cache():
        for _ in range(3):
            assert repository_relative(page, wiki) == "memories/topic/page.md"
        assert looked.count(topic) == 1 and looked.count(page) == 3
        (wiki / "memories/topic/page.md").unlink()
        (wiki / "memories/topic/page.md").symlink_to(wiki / "alias-target.md")
        assert repository_relative(page, wiki) == "alias-target.md"
