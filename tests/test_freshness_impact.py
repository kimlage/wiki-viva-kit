"""Synthetic Git-backed proofs of scoped freshness; no consumer/private fixtures."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from functools import partial
from pathlib import Path

import pytest
import yaml

from wiki_core.config import load_config
from wiki_core.freshness_impact import repository_report

TODAY = dt.date(2026, 10, 18)


def page(root: Path, name: str, *, stale=False, body="", **fields):
    path = root / "memories" / f"{name}.md"
    path.parent.mkdir(exist_ok=True, parents=True)
    values = dict(page_id=name, page_type="project", updated_at="2026-01-01" if stale else "2026-10-18",
                  stale_after_days=30, **fields)
    path.write_text("---\n" + yaml.safe_dump(values) + "---\n" + body)
    return path


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "wiki.config.yaml").write_text("audit:\n  freshness_scope: impact\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "fixture@example.invalid")
    git(tmp_path, "config", "user.name", "Synthetic Fixture")
    return tmp_path


def commit(root):
    git(root, "add", ".")
    git(root, "commit", "-qm", "synthetic base")
    return git(root, "rev-parse", "HEAD")


def report(root, base):
    return repository_report(root, load_config(root), base, today=TODAY)


def paths(rows):
    return {r["path"] for r in rows}
