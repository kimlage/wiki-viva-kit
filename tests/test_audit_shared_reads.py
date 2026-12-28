"""One audit run interprets each text and checks each folder once, and forgets.

A consumer wiki audit asked about the same pages in most of its checks. These
synthetic wikis verify that sharing the answers changes neither the report nor
what the next run sees, and that nothing is shared outside a run.
"""
from __future__ import annotations

import inspect
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import scripts.wiki_audit as audit
import wiki_core.detectors as detectors
import wiki_core.frontmatter as frontmatter
import wiki_core.information_relations as relations
import wiki_core.traversal as traversal
from wiki_core.traversal import is_in_nested_git, nested_git_boundary_cache

SYNTHETIC_CPF = "529.982.247-25"


@pytest.fixture
def tree(tmp_path):
    """Ordinary folders next to every kind of boundary."""
    root = tmp_path / "wiki"
    for name in ("plain/page.md", "plain/deep/page.md", "clone/page.md", "clone/inner/page.md", "worktree/page.md"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("synthetic")
    (root / ".git").mkdir()  # the selected root may itself be a repository
    (root / "clone/.git").mkdir()
    (root / "worktree/.git").write_text("gitdir: ../elsewhere")
    (root / "linked").symlink_to(root / "plain", target_is_directory=True)
    (root / "plain/alias.md").symlink_to(root / "plain/page.md")
    (root / "plain/broken.md").symlink_to(root / "missing")
    return root


def answer(path, root):
    try:
        return is_in_nested_git(path, wiki_root=root)
    except ValueError as exc:
        return str(exc)


def test_remembered_folders_give_the_answers_of_a_fresh_check(tree, monkeypatch):
    monkeypatch.chdir(tree)
    names = ["plain/page.md", "plain/deep/page.md", "plain/deep", "plain", "plain/alias.md", "plain/broken.md",
             "plain/absent.md", "absent/deeper/page.md", "clone", "clone/page.md", "clone/inner/page.md",
             "worktree/page.md", "linked", "linked/page.md", "linked/deep/page.md", "page.md", "",
             "plain/..", "plain/../plain/page.md", "../outside.md", "plain/deep/.."]
    selections = [(tree / name, tree) for name in names]
    selections += [(Path(name), Path(".")) for name in names]                 # relative to the working directory
    selections += [(tree / name, tree / "clone") for name in names]           # another root over the same folders
    selections += [(tree / name, tree / "linked") for name in names]
    selections += [(tree.parent, tree), (tree.parent / "wiki-2/page.md", tree), (str(tree / "clone/page.md"), str(tree))]
    expected = [answer(*selection) for selection in selections]
    assert {True, False, "discovery path outside wiki root", "unsafe discovery path"} <= set(expected)
    with nested_git_boundary_cache():
        assert [answer(*selection) for selection in selections] == expected
        assert [answer(*selection) for selection in reversed(selections)] == expected[::-1]


def test_each_folder_is_inspected_once_and_the_page_itself_every_time(tree, monkeypatch):
    inspected = []
    original = traversal.os.path.lexists
    monkeypatch.setattr(traversal.os.path, "lexists", lambda path: inspected.append(str(path)) or original(path))
    pages = [tree / "plain/deep" / f"page-{number}.md" for number in range(20)]
    for page in pages:
        page.write_text("synthetic")
    with nested_git_boundary_cache():
        assert not any(answer(page, tree) for page in pages)
        assert inspected == [str(tree / "plain/.git"), str(tree / "plain/deep/.git")]
        pages[0].unlink()
        pages[0].symlink_to(tree / "plain/page.md")
        assert answer(pages[0], tree) is True
    assert answer(pages[1], tree) is False
    assert len(inspected) == 4


def test_nothing_is_remembered_after_a_run_or_across_threads(tree):
    page = tree / "plain/deep/page.md"
    with pytest.raises(RuntimeError):
        with nested_git_boundary_cache():
            with nested_git_boundary_cache():
                assert answer(page, tree) is False
            (tree / "plain/deep/.git").mkdir()
            assert answer(page, tree) is False
            with ThreadPoolExecutor(max_workers=1) as pool:
                assert pool.submit(answer, page, tree).result() is True
            raise RuntimeError("synthetic run failed")
    assert answer(page, tree) is True
    (tree / "plain/deep/.git").rmdir()
    assert answer(page, tree) is False


def test_detectors_scan_current_text_once_and_return_independent_lists(tmp_path, monkeypatch):
    scanned = []
    original = detectors._scan_text
    monkeypatch.setattr(detectors, "_scan_text", lambda text: scanned.append(text) or original(text))
    page = tmp_path / "page.md"
    page.write_text(f"CPF: {SYNTHETIC_CPF}\n")
    expected = detectors.scan_file(page)
    assert [finding.kind for finding in expected] == ["cpf"]
    with detectors.detector_scan_cache():
        detectors.scan_file(page).clear()
        assert detectors.scan_file(page) == expected
        assert len(scanned) == 2
        page.write_text("Nothing personal here.\n")
        assert detectors.scan_file(page) == []
        assert len(scanned) == 3
    detectors.scan_file(page)
    assert len(scanned) == 4


def page_text(identity: str, body: str, *, kind: str = "note", extra: str = "") -> str:
    return (f'---\npage_id: "{identity}"\npage_type: {kind}\ncontext: system\nvisibility: private_self\n'
            f"updated_at: 2026-01-10\nstale_after_days: 30\nsources_policy: none\ngate: none\n"
            f"sensitive_data_policy: private\n{extra}---\n\n# {identity}\n\n{body}\n")


@pytest.fixture
def wiki(tmp_path, monkeypatch):
    """A small wiki with problems for many checks, changed after its base."""
    root = tmp_path / "wiki"
    memories = root / "memories"
    (memories / "system/actions").mkdir(parents=True)

    def git(*args):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    (root / "wiki.config.yaml").write_text(
        "paths:\n  memory_root: memories\naudit:\n  orphan_check: true\n  reachability_check: true\n"
        "  reachability_root: memories/index.md\n  min_outbound_links: 1\n  freshness_scope: impact\n"
        "  freshness_base: main\n  information_impact: use_scoped\n  legacy_docs_prefixes: [docs/old/]\n")
    (memories / "index.md").write_text(page_text("root", "- [System](system/index.md)\n- [Lost](missing.md)\n", kind="root_index"))
    (memories / "system/index.md").write_text(page_text("system", "- [One](one.md)\n- [Two](two.md)\n", kind="context_hub"))
    (memories / "system/one.md").write_text(page_text("one", f"CPF: {SYNTHETIC_CPF}\n\nSee [Two](two.md).", extra="moc_parent: system\n"))
    (memories / "system/two.md").write_text(page_text("two", "See docs/old/plan.md.", extra="moc_parent: system\nrelated_pages: [one]\n"))
    (memories / "system/broken.md").write_text("---\npage_id: broken\ntitle: [open\n---\n# Broken\n")
    (memories / "system/actions/first.md").write_text(
        page_text("first", "An action.", kind="action", extra="status: open\naction_state: ready\n"))
    git("init", "-q", "-b", "main")
    git("config", "user.name", "Synthetic")
    git("config", "user.email", "synthetic@example.invalid")
    git("add", ".")
    git("commit", "-qm", "synthetic base")
    git("checkout", "-qb", "proposal")
    two = memories / "system/two.md"
    two.write_text(two.read_text() + "\nChanged.\n")
    first = memories / "system/actions/first.md"
    first.write_text(first.read_text().replace("action_state: ready", "action_state: done"))
    git("commit", "-qam", "synthetic change")
    monkeypatch.setattr(audit, "ROOT", root)
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check"])
    return root


def run(capsys) -> tuple[int, str]:
    return audit.main(), capsys.readouterr().out


@pytest.mark.parametrize("arguments", [[], ["--public-export"], ["--only", "templates_registry,page_graph,action_state_transitions"]])
def test_the_report_is_the_one_of_a_run_that_shares_nothing(wiki, capsys, monkeypatch, arguments):
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check", *arguments])
    shared = run(capsys)
    assert shared[0] == 1 and "ERROR: " in shared[1]
    monkeypatch.setattr(audit, "_run_global_audit", inspect.unwrap(audit._run_global_audit))
    monkeypatch.setattr(audit.AuditContext, "page_graph", lambda ctx: audit.build_page_graph(audit.ROOT, ctx.config))
    assert run(capsys) == shared


def test_one_run_interprets_each_text_once(wiki, capsys, monkeypatch):
    calls = Counter()

    def count(module, name, key):
        original = getattr(module, name)

        def counted(*args, **kwargs):
            calls[name, key(*args)] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(module, name, counted)

    count(detectors, "_scan_text", lambda text: text)
    count(relations, "parse_role_markdown", lambda body: body)
    count(audit, "build_page_graph", lambda root, config: root)
    count(frontmatter, "_safe_load", lambda text: text)
    run(capsys)
    assert {name for name, _key in calls} == {"_scan_text", "parse_role_markdown", "build_page_graph", "_safe_load"}
    header = frontmatter.FRONTMATTER_RE.match((wiki / "memories/system/one.md").read_text()).group(1)
    assert calls["_safe_load", header] == 1
    # Values too small to be worth keeping, and a header that does not parse,
    # may be read again.
    assert {name for (name, _key), times in calls.items() if times > 1} <= {"_safe_load"}


def test_the_next_run_sees_what_changed(wiki, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["wiki_audit.py", "--check", "--only", "frontmatter,secrets"])
    first = run(capsys)
    assert "possible aws_access_key" not in first[1]
    page = wiki / "memories/system/one.md"
    original = page.read_text()
    page.write_text(original + "AKIA" + "IOSFODNN7EXAMPLE\n")
    line = len(original.splitlines()) + 1
    assert f"memories/system/one.md:{line}: possible aws_access_key secret" in run(capsys)[1]
    (wiki / "memories/system/.git").mkdir()
    code, output = run(capsys)
    assert code == 1 and "audit coverage unavailable; checks not completed" in output
    (wiki / "memories/system/.git").rmdir()
    page.write_text(original)
    assert run(capsys) == first
