"""The Desk can launch a new thread only. No real T3 installation or session."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from wiki_core.web import desk_dispatch as dispatch
from wiki_core.web.desk_answers import Refused

PROJECT = "11111111-1111-4111-8111-111111111111"
OTHER = "project:22222222-2222-4222-8222-222222222222"
THREAD = "mcp:33333333-3333-4333-8333-333333333333"
KEY = "a" * 64
REQUEST = dict(key=KEY, project_id=PROJECT, prompt="Revisar o jardim.\n--wait $(echo flowers)")
STARTED = {"state": "started", "link": f"t3code://threads/local/{THREAD}"}
UNCERTAIN = {"state": "uncertain", "link": None}


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    data = tmp_path / "desktop" / "userdata"
    data.mkdir(parents=True)
    db = data / "statev2.sqlite"
    monkeypatch.setattr(dispatch, "data_file", lambda: db)
    (data / "environment-id").write_text("local\n")
    (data / "server-runtime.json").write_text('{"origin":"http://127.0.0.1:1234","port":1234}')
    client = dispatch.Dispatch("example")
    client.cli.parent.mkdir(parents=True)
    client.cli.touch(mode=0o700)
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("CREATE TABLE projection_projects (project_id TEXT PRIMARY KEY, title, workspace_root, "
                           "archived_at, deleted_at)")
        connection.execute("INSERT INTO projection_projects VALUES (?, 'Garden', ?, NULL, NULL)", (PROJECT, str(tmp_path)))
    calls = []
    response = dict(projectId=PROJECT, threadId=THREAD, runId="run:1")

    def run(argv, **options):
        calls.append((argv, options))
        return SimpleNamespace(stdout=json.dumps(response).encode())

    monkeypatch.setattr(dispatch, "subprocess", SimpleNamespace(run=run, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL))
    return SimpleNamespace(client=client, data=data, db=db, calls=calls, response=response, home=tmp_path)


def test_local_active_names_only(host):
    with closing(sqlite3.connect(host.db)) as connection, connection:
        connection.executemany("INSERT INTO projection_projects VALUES (?, ?, ?, ?, ?)", [
            (OTHER, "Beds", str(host.home), None, None),
            ("--wait", "Option", str(host.home), None, None),
            (".", "Path", str(host.home), None, None),
            ("a:" + PROJECT, "Missing", str(host.home / "absent"), None, None),
            ("b:" + PROJECT, "Removed", str(host.home), None, "yesterday"),
            ("c:" + PROJECT, "Archive", str(host.home), "yesterday", None),
            ("d:" + PROJECT, "password: tiger7783", str(host.home), None, None),
            ("e:" + PROJECT, "/private/path", str(host.home), None, None),
        ])
    projects = host.client.projects()
    assert [(p["id"], p["name"]) for p in projects] == [(OTHER, "Beds"), (PROJECT, "Garden")]
    assert all(set(p) == {"id", "name", "binding"} and re.fullmatch("[0-9a-f]{64}", p["binding"]) for p in projects)
    assert projects[0]["binding"] != projects[1]["binding"] and not host.calls


@pytest.mark.parametrize("change", ["workspace", "environment"])
def test_same_id_cannot_reuse_preview_elsewhere(host, change):
    binding = host.client.projects()[0]["binding"]
    if change == "workspace":
        with closing(sqlite3.connect(host.db)) as connection, connection:
            connection.execute("UPDATE projection_projects SET workspace_root = ?", (str(host.data),))
    else:
        (host.data / "environment-id").write_text("another")
    assert host.client.projects()[0]["binding"] != binding
    with pytest.raises(Refused) as caught:
        host.client.start(**REQUEST, expected_binding=binding)
    assert caught.value.code == "changed" and host.client.receipt(KEY) is None and not host.calls


def test_binding_survives_restart_rename_and_equivalent_path(host):
    binding = host.client.projects()[0]["binding"]
    with closing(sqlite3.connect(host.db)) as connection, connection:
        connection.execute("UPDATE projection_projects SET title = 'Beds', workspace_root = ?",
                           (str(host.home / "desktop" / ".."),))
    restarted = dispatch.Dispatch("example")
    assert restarted.projects() == [{"id": PROJECT, "name": "Beds", "binding": binding}]
    assert restarted.start(**REQUEST, expected_binding=binding) == STARTED


def git(host, *args):
    return subprocess.check_output(["git", "-C", str(host.home), "-c", "user.name=Tests", "-c",
                                    "user.email=tests@example.org", *args], text=True).strip()


@pytest.mark.parametrize("source", ["origin", "local", "folder"])
def test_launch_from_reviewed_workspace(host, source):
    base = ""
    if source != "folder":
        git(host, "init", "-q")
        git(host, "commit", "-qm", "initial", "--allow-empty")
        base = git(host, "rev-parse", "HEAD")
        if source == "origin":
            git(host, "remote", "add", "origin", "https://example.org/test.git")
            git(host, "update-ref", "refs/remotes/origin/release", base)
            git(host, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release")
            git(host, "commit", "-qm", "local only", "--allow-empty")
    binding = host.client.projects()[0]["binding"]
    plan = host.client.workspace(PROJECT, binding)
    assert plan == (source, base)
    assert host.client.start(**REQUEST, expected_binding=binding, expected_workspace=plan) == STARTED
    (argv, options), = host.calls
    assert argv[5:argv.index("--json")] == (["--worktree", base] if base else [])
    assert options["input"] == REQUEST["prompt"].encode()


@pytest.mark.parametrize("change", ["no commit", "missing origin head", "broken metadata", "new checkout"])
def test_unclear_or_changed_workspace_never_falls_back_to_the_project_folder(host, change):
    binding = host.client.projects()[0]["binding"]
    reviewed = host.client.workspace(PROJECT, binding)
    if change == "broken metadata":
        (host.home / ".git").write_text("invalid")
    else:
        git(host, "init", "-q")
        if change != "no commit":
            git(host, "commit", "-qm", "initial", "--allow-empty")
        if change == "missing origin head":
            git(host, "remote", "add", "origin", "https://example.org/test.git")
    with pytest.raises(Refused) as caught:
        host.client.start(**REQUEST, expected_binding=binding, expected_workspace=reviewed)
    assert caught.value.code == ("changed" if change == "new checkout" else "unavailable")
    assert not host.calls and host.client.receipt(KEY) is None


def test_launch_stdin_and_restart(host):
    assert host.client.receipt(KEY) is None
    assert host.client.start(**REQUEST) == STARTED
    (argv, options), = host.calls
    assert argv == [str(host.client.cli), "thread", "start", PROJECT, "-",
                    "--json", "--base-dir", str(host.data.parent)]
    assert options == dict(cwd=host.home, input=REQUEST["prompt"].encode(), stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=12, check=True)
    host.client.cli.unlink()
    restarted = dispatch.Dispatch("example")
    assert restarted.receipt(KEY) == restarted.start(**REQUEST) == STARTED
    assert dispatch.Dispatch("another").receipt(KEY) is None
    assert len(host.calls) == 1
    path, = restarted.folder.iterdir()
    assert path.name == KEY and path.read_text() == STARTED["link"]
    if os.name == "posix":
        assert not path.stat().st_mode & 0o077 and not path.parent.stat().st_mode & 0o077


@pytest.mark.parametrize("change", ["cli", "db", "runtime", "environment", "schema", "remote", "malformed"])
def test_unavailable_before_launch(host, change):
    if change == "cli":
        host.client.cli.unlink()
    elif change == "db":
        host.db.unlink()
    elif change == "schema":
        with closing(sqlite3.connect(host.db)) as connection:
            connection.execute("DROP TABLE projection_projects")
    elif change == "environment":
        (host.data / "environment-id").write_text("../other")
    elif change == "runtime":
        (host.data / "server-runtime.json").unlink()
    elif change == "malformed":
        (host.data / "server-runtime.json").write_text('{"origin":[],"port":1234}')
    else:
        (host.data / "server-runtime.json").write_text('{"origin":"http://example.invalid:1234","port":1234}')
    assert host.client.projects() == []
    with pytest.raises(Refused) as caught:
        host.client.start(**REQUEST)
    assert caught.value.code == "unavailable" and host.client.receipt(KEY) is None and not host.calls
    if change == "db":
        assert not host.db.exists()


@pytest.mark.parametrize("change", ["archived_at", "deleted_at", "project_id", "workspace_root", "path"])
def test_destination_rechecked(host, change):
    assert host.client.projects()
    if change == "path":
        (host.home / PROJECT).mkdir()
    else:
        with closing(sqlite3.connect(host.db)) as connection, connection:
            connection.execute(f"UPDATE projection_projects SET {change} = ?", (OTHER,))
    with pytest.raises(Refused) as caught:
        host.client.start(**REQUEST)
    assert caught.value.code == "changed" and host.client.receipt(KEY) is None and not host.calls


@pytest.mark.parametrize("fields", [dict(key="../other"), dict(project_id="--wait"), dict(project_id="."),
                                    dict(prompt=" "), dict(prompt="123456"), dict(prompt="password: tiger7783")])
def test_bad_input(host, fields):
    with pytest.raises(Refused):
        host.client.start(**dict(REQUEST, **fields))
    assert not host.calls and not host.client.folder.exists()


@pytest.mark.parametrize("fields", [dict(projectId=OTHER), dict(threadId="../other"), dict(threadId=None),
                                    dict(runId=None), dict(runId=""), dict(runId=True)])
def test_unconfirmed_result_never_retried(host, fields):
    host.response.update(fields)
    for _ in range(2):
        with pytest.raises(Refused) as caught:
            dispatch.Dispatch("example").start(**REQUEST)
        assert caught.value.code == "uncertain" and host.client.receipt(KEY) == UNCERTAIN
    assert len(host.calls) == 1


def test_racing_windows_and_timeout(host, monkeypatch):
    def timeout(*args, **kwargs):
        host.calls.append(host.client.receipt(KEY))
        raise subprocess.TimeoutExpired("t3", 12, output=b"private output")

    monkeypatch.setattr(dispatch.subprocess, "run", timeout)

    def start(_):
        with pytest.raises(Refused) as caught:
            dispatch.Dispatch("example").start(**REQUEST)
        assert caught.value.code == "uncertain" and "private" not in str(caught.value)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(start, range(4)))
    assert host.calls == [UNCERTAIN]
    receipt = host.client.folder / KEY
    assert receipt.read_bytes() == b""
    receipt.write_text("https://example.invalid/private")
    start(None)
    assert host.client.receipt(KEY) == UNCERTAIN and host.calls == [UNCERTAIN]


def test_failure_to_store_success_keeps_reservation(host, monkeypatch):
    def fail(*args):
        raise OSError("private error")

    monkeypatch.setattr(dispatch, "write_private", fail)
    for _ in range(2):
        with pytest.raises(Refused) as caught:
            dispatch.Dispatch("example").start(**REQUEST)
        assert caught.value.code == "uncertain" and "private" not in str(caught.value)
    assert len(host.calls) == 1 and host.client.receipt(KEY) == UNCERTAIN


def test_environment_changes_during_launch(host, monkeypatch):
    def changed(*args, **kwargs):
        (host.data / "environment-id").write_text("another")
        return SimpleNamespace(stdout=json.dumps(host.response))

    monkeypatch.setattr(dispatch.subprocess, "run", changed)
    with pytest.raises(Refused) as caught:
        host.client.start(**REQUEST)
    assert caught.value.code == "uncertain" and host.client.receipt(KEY) == UNCERTAIN
