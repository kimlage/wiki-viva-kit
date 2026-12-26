"""Issue #568: the commands with a `--repo` of their own follow `wiki --root <folder>`."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from wiki_core.command_names import folder_of_the_wiki

ROOT = Path(__file__).resolve().parents[1]


def test_the_folder_is_the_wiki_that_the_command_gave_or_else_the_current_one(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delitem(sys.modules, "scripts._common", raising=False)
    assert folder_of_the_wiki() == Path.cwd()
    given = tmp_path / "given"
    monkeypatch.setitem(sys.modules, "scripts._common", SimpleNamespace(COMMAND="/usr/bin/wiki", ROOT=given))
    assert folder_of_the_wiki() == given
    # A file of the kit that is run by its path, not by `wiki`, keeps the current folder.
    monkeypatch.setitem(sys.modules, "scripts._common", SimpleNamespace(COMMAND=None, ROOT=given))
    assert folder_of_the_wiki() == Path.cwd()


@pytest.mark.parametrize("words", [["context", "--approved-revision", "HEAD", "resolve", "example"],
                                   ["context-schedule", "--approved-revision", "HEAD", "--request", os.devnull],
                                   ["context-flow", "--approved-revision", "HEAD", "revalidate", "--consumer", "x", "--context", "example"]])
def test_wiki_root_reaches_a_command_with_its_own_repo(tmp_path, words):
    wiki, elsewhere = tmp_path / "wiki", tmp_path / "elsewhere"
    wiki.mkdir()
    elsewhere.mkdir()  # not in a Git repository
    (wiki / "wiki.config.yaml").write_text("repo_id: synthetic-root\ncontexts: example\n")
    subprocess.run(["git", "-C", str(wiki), "init", "-q", "-b", "main"], check=True)
    done = subprocess.run([sys.executable, "-B", str(ROOT / "wiki_launcher.py"), "--root", str(wiki), *words],
                          cwd=elsewhere, capture_output=True, text=True,
                          env={**os.environ, "WIKI_KIT": str(ROOT), "GIT_CEILING_DIRECTORIES": str(tmp_path)})
    assert "current Git root unavailable" not in done.stdout + done.stderr, done.stdout + done.stderr
