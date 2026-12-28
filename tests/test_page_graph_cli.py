from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load_script():
    path = ROOT / "scripts" / "wiki_page_graph.py"
    spec = importlib.util.spec_from_file_location("wiki_page_graph_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _stub_clean_graph(monkeypatch: pytest.MonkeyPatch, module) -> None:
    config = SimpleNamespace(audit={}, paths={"memory_root": "memories"})
    monkeypatch.setattr(module, "load_config", lambda _root: config)
    monkeypatch.setattr(module, "build_page_graph", lambda _root, _config: object())
    monkeypatch.setattr(module, "orphan_pages", lambda _graph, _exempt: ())
    monkeypatch.setattr(module, "unreachable_pages", lambda _graph, _root: ())


def test_changed_paths_include_committed_worktree_untracked_and_deleted_paths(
    monkeypatch,
) -> None:
    module = _load_script()
    full_sha = "b" * 40
    responses = {
        (
            "diff",
            "--no-renames",
            "--name-only",
            "-z",
            f"{full_sha}..HEAD",
            "--",
        ): "memories/committed.md\0memories/deleted.md\0",
        ("diff", "--no-renames", "--name-only", "-z", "--"): "memories/unstaged.md\0",
        (
            "diff",
            "--cached",
            "--no-renames",
            "--name-only",
            "-z",
            "--",
        ): "memories/staged.md\0",
        (
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
        ): "memories/untracked.md\0",
        (
            "diff",
            "--no-renames",
            "--name-only",
            "--diff-filter=D",
            "-z",
            f"{full_sha}..HEAD",
            "--",
        ): "memories/deleted.md\0",
        (
            "diff",
            "--no-renames",
            "--name-only",
            "--diff-filter=D",
            "-z",
            "--",
        ): "",
        (
            "diff",
            "--cached",
            "--no-renames",
            "--name-only",
            "--diff-filter=D",
            "-z",
            "--",
        ): "",
    }
    calls: list[list[str]] = []

    def fake_git(args: list[str]) -> str:
        calls.append(args)
        return responses[tuple(args)]

    monkeypatch.setattr(module, "run_git", fake_git)

    changes = module.collect_git_changes(full_sha)
    assert set(changes.paths) == {
        "memories/committed.md",
        "memories/deleted.md",
        "memories/staged.md",
        "memories/unstaged.md",
        "memories/untracked.md",
    }
    assert changes.deleted_paths == frozenset({"memories/deleted.md"})
    assert changes.untracked_paths == frozenset({"memories/untracked.md"})
    assert [
        "ls-files",
        "--others",
        "--exclude-standard",
        "-z",
        "--",
    ] in calls


@pytest.mark.parametrize('change', ['staged', 'committed', 'created_after_base'])
def test_git_changes_include_both_sides_of_rename(tmp_path, change):
    def git(*args):
        return subprocess.run(['git', '-C', str(tmp_path), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    git('init', '-q')
    git('config', 'user.name', 'Synthetic')
    git('config', 'user.email', 'synthetic@example.invalid')
    old = tmp_path / 'archive' / 'member.md'
    new = tmp_path / 'elsewhere' / 'member.md'
    old.parent.mkdir()
    new.parent.mkdir()
    if change != 'created_after_base':
        old.write_text('synthetic content\n')
    else:
        (tmp_path / 'base.md').write_text('base\n')
    git('add', '.')
    git('commit', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    if change == 'created_after_base':
        old.write_text('synthetic content\n')
        git('add', '.')
        git('commit', '-qm', 'add member')
    git('mv', str(old.relative_to(tmp_path)), str(new.relative_to(tmp_path)))
    if change == 'committed':
        git('commit', '-qm', 'move member')
    changes = _load_script().collect_git_changes(base, root=tmp_path)
    assert {'archive/member.md', 'elsewhere/member.md'} <= changes.paths


def test_full_graph_mode_does_not_resolve_or_require_a_base(
    monkeypatch, capsys
) -> None:
    module = _load_script()
    _stub_clean_graph(monkeypatch, module)
    monkeypatch.setattr(sys, "argv", ["wiki_page_graph.py", "--check"])
    monkeypatch.setattr(
        module,
        "collect_git_changes",
        lambda _base: pytest.fail("full graph mode must not resolve an impact base"),
    )

    assert module.main() == 0
    assert "wiki_page_graph: 0 error(s), 0 warning(s)" in capsys.readouterr().out
