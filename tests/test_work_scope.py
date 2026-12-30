"""Issue #607 (2026-12-30). Two wikis share one invented T3 installation."""

import json
import sqlite3
from contextlib import closing

import pytest

from test_work import item, today
from test_work_t3_code import DAY, NOW, P, T3, at
from wiki_core import work
from wiki_core.config import load_config
from wiki_core.today import TodayPayload, project_fields
from wiki_core.web import desk_replies
from wiki_core.web.desk_answers import Refused
from wiki_core.work_agents import Unread
from wiki_core.work_service import WorkService


def move(host, key, project):
    with closing(sqlite3.connect(host.file)) as connection, connection:
        connection.execute(f"UPDATE {P}threads SET project_id = ? WHERE thread_id = ?", (project, key))


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv("T3CODE_HOME", str(tmp_path))
    host = T3(tmp_path)
    host.thread("garden", "Same title")
    host.thread("studio", "Same title")
    move(host, "studio", "q")
    host.message("garden", "I need you to: Choose seeds?", 10)
    host.message("studio", "I need you to: Choose paint?", 10)
    return host


def wiki(host, projects, repo="orchard"):
    root = host.file.parent.parent / repo
    root.mkdir(exist_ok=True)
    (root / "wiki.config.yaml").write_text(f"""repo_id: {repo}
language: en
today: {{answers: true, timezone: UTC}}
work:
  agents: t3-code
  agent_replies: true
  agent_projects: {json.dumps(projects)}
  proposals: off
  projects: [{{id: catalogue, conversations: [garden, studio]}}]
""", encoding="utf-8")
    config = load_config(root)
    pages = TodayPayload(today(item("pot"), repo_id=repo, now=NOW.isoformat(), **project_fields(config, {})), config)
    return WorkService(root, lambda: pages, config)


def test_same_catalogue_two_wikis_and_no_assignment(host):
    host.thread("extra")
    host.thread("unknown")
    move(host, "unknown", "")
    host.message("studio", "I need you to: Pay the `pot`?", 50)
    host.message("studio", "Yes", 45, role="user")
    host.thread("finished", settledAt=at(10))
    move(host, "finished", "q")
    for scope, name, expected, question, hidden in [
        (["p"], "orchard", {"garden", "extra"}, "Choose seeds?", "Choose paint?"),
        (["q"], "atelier", {"studio"}, "Choose paint?", "Choose seeds?"),
    ]:
        service = wiki(host, scope, name)
        payload = work.WorkReader(service.root, service.today, service.config).read(NOW)
        day = service.desk_day(fresh=True)[0]
        assert {row["id"] for row in payload["projects"]} == expected
        assert [row["title"] for row in payload["done_today"]] == (["Finished"] if name == "atelier" else [])
        for view in (payload, day):
            assert [row["question"] for row in view["needs_you"] if not row["code"]] == [question]
            [pot] = [row for row in view["needs_you"] if row["code"] == "pot"]
            assert bool(pot["maybe_answered"]) == (name == "atelier")
            assert hidden not in json.dumps(view)
        if name == "orchard":
            assert next(row for row in payload["projects"] if row["id"] == "extra")["project_id"] is None


def test_empty_unknown_missing_and_omitted(host):
    assert set(host.read()) == {"garden", "studio"}
    for scope in ((), ("unknown",), ("P",), ("catalogue",)):
        assert not host.read(agent_projects=scope)
    host.run_sql(f"ALTER TABLE {P}threads RENAME COLUMN project_id TO old")
    with pytest.raises(Unread, match="agents_version"):
        host.read(agent_projects=("p",))
    assert set(host.read()) == {"garden", "studio"}
    host.file.unlink()
    assert not host.read(agent_projects=())


def test_lineage_must_reach_an_allowed_root_before_reading_content(host):
    host.thread("inside", parent="garden")
    host.task("garden", "inside")
    host.run("inside")
    host.thread("leaf", parent="inside", lineage={"rootThreadId": "garden"})
    host.task("inside", "leaf", status="completed", ended=5)
    host.thread("old", settledAt=at(3000))
    host.thread("open", parent="old")
    host.run("open")
    host.thread("hidden", parent="garden", pullRequests=[
        {"url": "https://github.com/o/r/pull/2", "snapshot": {"title": "Hidden", "state": "open"}}])
    move(host, "hidden", "q")
    host.thread("broken", parent="hidden", lineage={"rootThreadId": "garden"})
    host.thread("outside", parent="studio")
    host.thread("side", parent="studio", relation="fork", lineage={"sideChat": True})
    host.thread("fork", parent="studio", relation="fork")
    host.thread("orphan", parent="absent")
    host.thread("wrong", parent="inside", lineage={"rootThreadId": "studio"})
    host.thread("odd", parent="garden", relation="unknown")
    host.thread("cycle", parent="cycle", lineage={"rootThreadId": "garden"})
    host.thread("incomplete")
    host.run_sql(f"UPDATE {P}threads SET payload_json = json_remove(payload_json, '$.lineage.parentThreadId') WHERE thread_id='incomplete'")
    for key in ("hidden", "broken", "outside", "fork", "orphan", "wrong", "odd", "cycle", "absent"):
        host.run(key)
        host.task("garden", key)
    host.task("garden", "studio", status="completed", ended=10, result="Hidden result")
    host.task("inside", "hidden")
    host.task("garden", "leaf")
    host.message("side", "I need you to: Hidden?", 20)
    host.message("hidden", "Hidden", 10)
    host.run_sql(f"UPDATE {P}messages SET payload_json='invalid' WHERE thread_id='hidden'")
    host.background("hidden", {"description": "Hidden", "itemId": "job"})
    host.item("hidden", "user_input_request", "waiting", questions=[{"question": "Hidden?"}])
    (host.file.parent / "usage-model-rates.json").write_text('{"model-a":{"input_cost_per_token":1}}')
    for key in ("garden", "inside", "leaf", "hidden", "broken", "odd", "cycle"):
        host.turn(key, inputTokens=10)
    found = host.read(agent_projects=("p",))
    assert not host.missing
    assert set(found) == {"garden", "inside", "old", "open"}
    assert found["inside"].steps == (1, 1)
    assert found["garden"].spent == (30, True)
    assert "Hidden" not in repr(found)


def test_run_ids_do_not_grant_access_to_another_conversation(host):
    host.message("garden", "Water the beds", 5, role="user")
    host.message("garden", "Watered.", 4, run="same")
    host.message("studio", "Hidden.", 3, run="same")
    assert host.read(agent_projects=("p",))["garden"].asked[0].answer == "Watered."


def test_moved_and_cached_readings(host):
    service = wiki(host, ["p"])
    before = host.read(agent_projects=("p",))
    old = work.WorkReader(service.root, service.today, service.config).readings(NOW, DAY)
    move(host, "garden", "q")
    assert not host.read(agent_projects=("p",), known=before)
    before["garden"].said = "Stale"
    assert host.read(agent_projects=("q",), known=before)["garden"].said != "Stale"
    other = wiki(host, ["q"], "atelier")
    view = work._Work(other.config, other.strings, NOW, old)
    assert not view.payload()["projects"] and view.day_payload()["agents"]["state"] == "unread"


@pytest.mark.parametrize("change", ["moved", "allowed-move", "cli-move", "missing", "reparented", "same"])
def test_direct_reply_binds_the_host_project_and_checks_again(host, tmp_path, monkeypatch, change):
    service = wiki(host, ["p", "q"] if change == "allowed-move" else ["p"])
    monkeypatch.setattr(desk_replies, "state_folder", lambda repo: tmp_path / "state" / repo)
    client = desk_replies.Replies(service, "orchard")
    client.cli = tmp_path / "fake"
    client.cli.touch(mode=0o700)
    day = client._requests(fresh=True)[0]
    key = next(row["reply_id"] for row in day["needs_you"] if row["project"] == "garden")
    request = {"reply_id": key, "text": "Sunflowers"}
    state = dict(threadId="garden", link="https://app.t3.codes/threads/env-1/garden", archived=False, settled=False,
                 pendingRequestCount=0, status="completed", activeRunId=None, projectId="p", parentThreadId=None, relationshipToParent=None)
    calls = []

    def call(command, *args, **kwargs):
        calls.append(command)
        if command == "show":
            return {"thread": state}
        return dict(delivery="started", threadId="garden", runId="new", messageId="receipt")

    monkeypatch.setattr(client, "_call", call)
    if change == "same":
        assert client.send(request) == "started" and calls == ["show", "send"]
        return
    if change in ("moved", "allowed-move"):
        move(host, "garden", "q")
    elif change == "cli-move":
        state.update(projectId="q")
    elif change == "missing":
        del state["projectId"]
    elif change == "reparented":
        state.update(parentThreadId="studio", relationshipToParent="fork")
    with pytest.raises(Refused) as caught:
        client.send(request)
    assert caught.value.code == "changed"
    assert calls == ([] if change in ("moved", "allowed-move") else ["show"])
    assert not list(client.folder.iterdir())


def test_failed_refresh_cannot_restore_a_previous_scoped_reading(host):
    service = wiki(host, ["p"])
    assert [row["id"] for row in service.read(NOW)["projects"]] == ["garden"]
    host.run_sql(f"ALTER TABLE {P}threads RENAME COLUMN project_id TO old")
    payload = service.read(NOW)
    assert not payload["projects"] and "Choose seeds?" not in json.dumps(payload)
    assert next(r["state"] for r in payload["readers"] if r["id"] == "agents") == "unread"


@pytest.mark.parametrize("kind", ["approval_request", "secret_request", "user_input_request", "link_request"])
def test_owner_only_survives_the_projection_of_a_host_request(host, kind):
    host.thread("bed", parent="garden")
    host.task("garden", "bed")
    host.item("bed", kind, "waiting", 1, run=host.run("bed"), label="Garden login", reason="Private reason")
    service = wiki(host, ["p"])
    day = service.desk_day(fresh=True)[0]
    assert any(r.get("owner_only") and r["link"].endswith("/bed") for r in day["needs_you"])


def test_child_leaving_an_allowed_project_changes_the_scope_version(host):
    host.thread("potting", parent="garden")
    host.task("garden", "potting")
    host.item("potting", "secret_request", "waiting", 1, run=host.run("potting"), label="Garden login")
    service = wiki(host, ["p"])
    first = service.read(NOW)
    assert "Garden login" in str(first)
    move(host, "potting", "q")
    second = service.read(NOW)
    assert "Garden login" not in str(second)
    assert first["agent_scope"] != second["agent_scope"]


@pytest.mark.parametrize("active", [False, True])
def test_side_chat_leaving_an_allowed_project_changes_the_scope_version(host, active):
    host.thread("aside", parent="garden", relation="fork", lineage={"sideChat": True})
    if active:
        host.item("aside", "secret_request", "waiting", 1, run=host.run("aside"), label="Garden login")
    else:
        host.message("aside", "I need you to: Garden login", 1)
    service = wiki(host, ["p"])
    first = service.read(NOW)
    assert "Garden login" in str(first)
    move(host, "aside", "q")
    second = service.read(NOW)
    assert "Garden login" not in str(second)
    assert first["agent_scope"] != second["agent_scope"]
