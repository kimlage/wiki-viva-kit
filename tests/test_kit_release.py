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
    runs, calls = [GREEN], []
    tags = {"before": "", "after": SHA}

    def run(*args, body=None):
        if args[:2] == ("git", "rev-parse"):
            return SHA
        if args[:2] == ("git", "show"):
            return NOTES if args[2].endswith(".md") else '__version__ = "1.2.3"'
        if args[:2] == ("git", "ls-remote"):
            assert args[3:] == ("refs/tags/v1.2.3", "refs/tags/v1.2.3^{}")
            phase = "after" if "create" in calls else "before"
            calls.append(phase)
            return f"{tags[phase]}\trefs/tags/v1.2.3\n" if tags[phase] else ""
        if args[:2] == ("gh", "api") and len(args) == 3:
            calls.append("check")
            assert args[2].endswith(f"/actions/workflows/wiki.yml/runs?branch=main&event=push&head_sha={SHA}&per_page=1")
            return json.dumps({"workflow_runs": runs})
        assert args[:4] == ("gh", "release", "create", "v1.2.3")
        assert args[args.index("--target") + 1] == SHA and body == NOTES
        calls.append("create")
        return "release URL"

    monkeypatch.setattr(release, "run", run)
    return runs, calls, tags


@pytest.mark.parametrize("change", [None, {"head_sha": "b" * 40}, {"head_branch": "topic"}, {"event": "pull_request"},
                                    {"status": "queued"}, {"status": "in_progress", "conclusion": None},
                                    {"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": "skipped"}])
def test_no_tag_or_release_without_success(github, change):
    runs, calls, _ = github
    runs[:] = [] if change is None else [GREEN | change, GREEN]
    with pytest.raises(SystemExit, match="main push"):
        release.release("v1.2.3", publish=True)
    assert calls == ["before", "check"]


def test_check_is_last_before_creating_the_tag_and_release_together(github):
    _, calls, _ = github
    release.release("v1.2.3", publish=True)
    assert calls == ["before", "check", "create", "after"]


def test_a_new_run_after_the_dry_run_blocks_publication(github):
    runs, calls, _ = github
    release.release("v1.2.3")
    assert calls == ["before", "check"]
    runs.insert(0, GREEN | {"status": "in_progress", "conclusion": None})
    with pytest.raises(SystemExit, match="main push"):
        release.release("v1.2.3", publish=True)
    assert "create" not in calls


@pytest.mark.parametrize("existing", [SHA, "b" * 40])
def test_never_reuse_an_existing_tag(github, existing):
    _, calls, tags = github
    tags["before"] = existing
    with pytest.raises(SystemExit, match="already exists"):
        release.release("v1.2.3", publish=True)
    assert calls == ["before"]


@pytest.mark.parametrize("actual", ["", "b" * 40])
def test_report_a_missing_or_changed_tag_without_moving_it(github, actual):
    _, calls, tags = github
    tags["after"] = actual
    with pytest.raises(SystemExit, match="Release created, but"):
        release.release("v1.2.3", publish=True)
    assert calls == ["before", "check", "create", "after"]


def test_a_failed_publication_never_writes_a_separate_tag(github, monkeypatch):
    original = release.run

    def refuse(*args, **kwargs):
        if args[:3] == ("gh", "release", "create"):
            raise subprocess.CalledProcessError(1, args)
        return original(*args, **kwargs)

    monkeypatch.setattr(release, "run", refuse)
    with pytest.raises(subprocess.CalledProcessError):
        release.release("v1.2.3", publish=True)
    assert github[1] == ["before", "check"]
