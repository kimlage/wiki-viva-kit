"""Only the successful main push for the exact kit commit can authorize a tag."""

import json
import subprocess

import pytest

from tools import release

SHA = "a" * 40
GREEN = dict(head_sha=SHA, head_branch="main", event="push", status="completed", conclusion="success")
NOTES = "# Wiki Viva v1.2.3\n\n## Upgrading\n\nNo migration.\n"


@pytest.fixture
def github(monkeypatch):
    runs, writes = [GREEN], []

    def run(*args, body=None):
        if args[:2] == ("git", "rev-parse"):
            return SHA
        if args[:2] == ("git", "show"):
            return NOTES if args[2].endswith(".md") else '__version__ = "1.2.3"'
        if args[:2] == ("gh", "api") and len(args) == 3:
            assert args[2].endswith(f"/actions/workflows/wiki.yml/runs?branch=main&event=push&head_sha={SHA}&per_page=1")
            return json.dumps({"workflow_runs": runs})
        writes.append((args, body))
        return ""

    monkeypatch.setattr(release, "run", run)
    return runs, writes


@pytest.mark.parametrize("change", [None, {"head_sha": "b" * 40}, {"head_branch": "topic"}, {"event": "pull_request"},
                                    {"status": "queued"}, {"status": "in_progress", "conclusion": None},
                                    {"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": "skipped"}])
def test_no_tag_or_release_without_success(github, change):
    runs, writes = github
    runs[:] = [] if change is None else [GREEN | change, GREEN]
    with pytest.raises(SystemExit, match="main push"):
        release.release("v1.2.3", publish=True)
    assert not writes


def test_only_explicit_publication_writes_the_checked_commit_and_notes(github):
    _, writes = github
    release.release("v1.2.3")
    assert not writes
    release.release("v1.2.3", publish=True)
    (tag, _), (create, notes) = writes
    assert tag[-4:] == ("-f", "ref=refs/tags/v1.2.3", "-f", f"sha={SHA}")
    assert create[:4] == ("gh", "release", "create", "v1.2.3") and "--verify-tag" in create and notes == NOTES


def test_a_refusal_to_create_the_tag_stops_the_release(github, monkeypatch):
    original = release.run

    def refuse(*args, **kwargs):
        if "POST" in args:
            raise subprocess.CalledProcessError(1, args)
        return original(*args, **kwargs)

    monkeypatch.setattr(release, "run", refuse)
    with pytest.raises(subprocess.CalledProcessError):
        release.release("v1.2.3", publish=True)
    assert not github[1]
