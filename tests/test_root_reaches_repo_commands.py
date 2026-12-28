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
