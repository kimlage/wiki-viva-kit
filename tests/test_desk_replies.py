"""Deliver only to a freshly checked, local, existing conversation. Never run the real host."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_desk import _serving
from test_desk_answers import Place, first_place, place  # noqa: F401
from test_desk_service import send
from wiki_core import work
from wiki_core.config import load_config
from wiki_core.today import TodayPayload, project_fields
from wiki_core.web import desk_replies as replies
from wiki_core.web.desk_answers import Refused
from wiki_core.work_agents import Agents, Question, Thread
from wiki_core.work_service import WorkService

NOW = dt.datetime(2026, 3, 18, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def garden(tmp_path, monkeypatch):
    (tmp_path / "wiki.config.yaml").write_text("""repo_id: example
language: en
today: {answers: true}
work:
  agents: t3-code
  agent_replies: true
  proposals: off
  projects: [{id: orchard, conversations: [garden]}]
""")
    config = load_config(tmp_path)
    today = TodayPayload({"now": NOW.isoformat(), "repo_id": "example", "items": [], "counts": {"open": 0},
                          "warnings": [], **project_fields(config, {})}, config)
    question = Question("Where to plant?", "", NOW)
    thread = Thread("garden", "Garden beds", "t3code://threads/local/garden", questions=[question], closing=question)
    monkeypatch.setitem(work.AGENT_READERS, "t3-code", lambda *_: Agents([thread]))
    monkeypatch.setattr(replies, "state_folder", lambda repo: tmp_path / repo)
    service = WorkService(tmp_path, lambda: today, config)
    client = replies.Replies(service, "example")
    client.cli = tmp_path / "t3"
    client.cli.write_text("#!/bin/sh\nexit 1\n")
    client.cli.chmod(0o700)
    client.home = tmp_path
    state = dict(threadId="garden", link="https://app.t3.codes/threads/local/garden", archived=False,
                 settled=False, pendingRequestCount=0, status="completed", activeRunId=None)
    result = dict(delivery="started", threadId="garden", runId="new", messageId="receipt")
    sent = []

    def call(*args, body=b""):
        if args[0] == "show":
            assert args == ("show", "--messages", "0", "garden") and not body
            return {"thread": state}
        assert args == ("send", "garden", "-")
        sent.append(body)
        return result

    monkeypatch.setattr(client, "_call", call)
    row = client._requests(fresh=True)[0]["needs_you"][0]
    assert row["reply_to"] == "Garden beds"
    return SimpleNamespace(client=client, state=state, sent=sent, result=result, thread=thread, today=today,
                           request={"reply_id": row["reply_id"], "text": "Perto da água.\nNa sombra."})


def test_authenticated_post_and_readback_after_restart(garden, place: Place):
    g = garden
    with place.desk() as answers, _serving(dict, answers=answers, repo_id="example", replies=g.client) as server:
        port = server.server_port
        page = send(port, "/").body
        assert page.index(b"answers.js") < page.index(b"replies.js") < page.index(b"desk.js")
        assert send(port, "/reply", g.request).status == 401
        session = {"X_Desk_Session": answers.sessions.enter(answers.sessions.new_code())}
        assert send(port, "/reply", g.request, Origin="http://other.example", **session).status == 403
        assert send(port, "/reply", dict(g.request, thread="other"), **session).status == 400
        assert send(port, "/reply", dict(g.request, reply_id="0" * 64), **session).status == 409
        assert not g.sent
        assert send(port, "/reply", g.request, **session).body == {"repo_id": "example", "delivery": "started"}
        assert send(port, "/reply", g.request, **session).status == 409
        assert not answers.status()["answers"]
    assert g.sent == [g.request["text"].encode()]
    other = replies.Replies(g.client.service, "example")
    other.cli = g.client.cli
    day = other._requests(fresh=True)[0]
    assert not day["needs_you"] and day["counts"]["total"] == 0
    row = day["sent_replies"][0]
    assert row["delivery"] == "started" and "reply_id" not in row and row["delivered_at"]
    assert [file.read_text() for file in other.folder.glob("*/*")] == ["started"]
    with _serving(dict, replies=g.client) as server:
        assert b"replies.js" not in send(server.server_port, "/").body
        assert send(server.server_port, "/reply", g.request).status == 405


@pytest.mark.parametrize("change", ["title", "link", "question", "disabled", "form", "working", "closed", "another"])
def test_a_stale_view_is_not_authority(garden, change):
    g = garden
    if change == "title":
        g.thread.title = "Other"
    if change == "link":
        g.thread.link = "t3code://threads/local/different"
    if change == "question":
        g.thread.closing.text = "Other question"
    if change == "disabled":
        g.today.config.work["agent_replies"] = False
    if change == "form":
        g.thread.closing = None
    if change == "working":
        g.thread.status = "working"
    if change == "closed":
        g.thread.questions.clear()
    if change == "another":
        g.thread.questions.append(Question("Allow?", "", NOW))
    with pytest.raises(Refused) as caught:
        g.client.send(g.request)
    assert caught.value.code == "changed" and not g.sent


@pytest.mark.parametrize("change", [dict(pendingRequestCount=1), dict(archived=True), dict(settled=True), dict(status="running"),
                                    dict(threadId="other"), dict(readOnly=True), dict(activeRunId="run"), dict(link="other")])
def test_recheck_on_the_host(garden, change):
    garden.state.update(change)
    with pytest.raises(Refused) as caught:
        garden.client.send(garden.request)
    assert caught.value.code == "changed" and not garden.sent


@pytest.mark.parametrize(("value", "code"), [(" ", "bad_request"), ("á" * 2001, "too_long"), ("password: tiger7783", "secret")])
def test_rejected_text_stays_here(garden, value, code):
    with pytest.raises(Refused) as caught:
        garden.client.send(dict(garden.request, text=value))
    assert caught.value.code == code and not garden.sent


def test_two_windows_and_a_lost_receipt(garden):
    garden.result.clear()
    def attempt(_):
        with pytest.raises(Refused) as caught:
            garden.client.send(garden.request)
        return caught.value.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(attempt, range(2))) <= {"uncertain", "changed"}
    assert len(garden.sent) == 1
    row = garden.client._requests(fresh=True)[0]["needs_you"][0]
    assert row["delivery"] == "uncertain" and "reply_id" not in row


def test_cli_only_gets_text_on_stdin(garden, monkeypatch):
    g = garden
    def fake(argv, **kwargs):
        assert argv[0] == str(g.client.cli) and argv[1] == "thread"
        assert argv[-3:] == ["--json", "--base-dir", str(g.client.home)]
        assert kwargs["stderr"] == subprocess.DEVNULL and kwargs["timeout"] > 0 and not kwargs.get("shell")
        if argv[2] == "show":
            assert not kwargs["input"]
            return SimpleNamespace(stdout=json.dumps({"thread": g.state}))
        assert argv[2:-3] == ["send", "garden", "-"] and kwargs["input"] == g.request["text"].encode()
        return SimpleNamespace(stdout=json.dumps(dict(g.result, delivery="queued")))
    monkeypatch.delattr(g.client, "_call")
    monkeypatch.setattr(subprocess, "run", fake)
    assert g.client.send(g.request) == "queued"


@pytest.mark.parametrize("question", [
    "Qual é o TOTP do autenticador?", "Quais são os seis dígitos que você recebeu por SMS para entrar?",
    "HOTP?", "Enter the digits for sign in", "¿Qué llegó por SMS?", "One-time value?",
    "Qual é a senha do Wi-Fi?", "Send the access key", "¿Cuál es tu contraseña?",
    "Confirme o código do aplicativo", "Your API key?", "Provide a passphrase",
    "Qual é a se\u200bnha?", "What are the credentials?", "A long request…",
])
def test_no_text_reply_to_credential_requests(garden, question):
    garden.thread.closing.text = question
    row = garden.client._requests(fresh=True)[0]["needs_you"][0]
    assert "reply_id" not in row
    with pytest.raises(Refused):
        garden.client.send(dict(garden.request, text="Sunflower"))
    assert not garden.sent


@pytest.mark.parametrize("uncertain", [True, False])
def test_one_attempt_across_wikis_even_when_their_titles_and_time_zones_differ(garden, monkeypatch, uncertain):
    g = garden
    if uncertain:
        g.result.clear()
        with pytest.raises(Refused) as error:
            g.client.send(g.request)
        assert error.value.code == "uncertain"
    else:
        assert g.client.send(g.request) == "started"
    g.today["repo_id"] = "second"
    g.thread.title = "Other name"
    g.thread.closing.since = NOW.astimezone(dt.timezone(dt.timedelta(hours=-3)))
    other = replies.Replies(g.client.service, "second")
    other.cli = g.client.cli
    monkeypatch.setattr(other, "_call", g.client._call)
    row = other._requests(fresh=True)[0]["needs_you" if uncertain else "sent_replies"][0]
    assert "reply_id" not in row and row["delivery"] == ("uncertain" if uncertain else "started")
    with pytest.raises(Refused):
        other.send(g.request)
    assert len(g.sent) == 1


def test_legacy_timestamp_receipt_cannot_hide_a_request_or_dispatch_twice(garden):
    g = garden
    legacy = g.client.folder / replies._digest(g.thread.link, NOW.isoformat())
    legacy.write_text("started")
    g.thread.closing.text = "Which pot?"
    day, targets = g.client._requests(fresh=True)
    assert not targets and day["needs_you"][0]["delivery"] == "uncertain" and day["counts"]["total"] == 1
    with pytest.raises(Refused):
        g.client.send(g.request)
    assert not g.sent


@pytest.mark.parametrize("delivery", ["started", "queued"])
@pytest.mark.parametrize("next_question", ["Choose the seeds", "Choose a pot"])
def test_uuid_order_cannot_hide_a_new_request_at_the_same_time(garden, tmp_path, monkeypatch, delivery, next_question):
    from test_work import today
    from test_work_t3_code import T3, NOW as clock, at

    monkeypatch.setenv("T3CODE_HOME", str(tmp_path))
    monkeypatch.setitem(work.AGENT_READERS, "t3-code", work.read_t3_code)
    host = T3(tmp_path)
    thread = host.thread("garden")
    garden.today.update(today(now=clock.isoformat()))
    service = garden.client.service
    def ask(key, question):
        host.add("messages", message_id=key, thread_id=thread, role="assistant", streaming=0, created_at=at(5),
                 updated_at=at(5), payload_json={"text": "I need you to: " + question, "createdBy": "agent"})
    ask("ff111111-1111-4111-8111-111111111111", "Choose the seeds")
    row, = garden.client._requests(fresh=True)[0]["needs_you"]
    garden.state["link"] = row["link"].replace("t3code://", "https://app.t3.codes/")
    garden.result["delivery"] = delivery
    previous = dict(garden.request, reply_id=row["reply_id"])
    assert garden.client.send(previous) == delivery
    assert not service.read(clock)["needs_you"]
    ask("aa222222-2222-4222-8222-222222222222", next_question)
    assert service.read(clock)["needs_you"][0]["event"] != row["event"]
    current, = garden.client._requests(fresh=True)[0]["needs_you"]
    assert current["question"] == next_question and current["reply_id"] != previous["reply_id"]
    with pytest.raises(Refused):
        garden.client.send(previous)
    assert len(garden.sent) == 1


@pytest.mark.parametrize("delivery", ["started", "queued"])
def test_failed_reply_stays_retired_when_another_run_starts(garden, tmp_path, monkeypatch, delivery):
    from test_work import today
    from test_work_t3_code import T3, NOW as clock

    monkeypatch.setenv("T3CODE_HOME", str(tmp_path))
    monkeypatch.setitem(work.AGENT_READERS, "t3-code", work.read_t3_code)
    host = T3(tmp_path)
    name = host.thread("garden")
    host.message(name, "I need you to: Choose the seeds", 10)
    garden.today.update(today(now=clock.isoformat()))
    garden.result["delivery"] = delivery

    def reply():
        row, = garden.client._requests(fresh=True)[0]["needs_you"]
        garden.state["link"] = row["link"].replace("t3code://", "https://app.t3.codes/")
        assert garden.client.send(dict(garden.request, reply_id=row["reply_id"])) == delivery

    def sent():
        pages = garden.client._requests(fresh=True)[0], garden.client.service.read(clock)
        assert all(not page["needs_you"] for page in pages)
        return [len(page.get("sent_replies", [])) for page in pages]

    reply()
    assert sent() == [1, 1]
    host.run(name, "failed", ago=9, ended=8)
    assert sent() == [0, 0]
    host.run(name, "completed", ago=7, ended=6)
    assert sent() == [0, 0]
    host.message(name, "I need you to: Choose the seeds", 5)
    reply()
    assert sent() == [1, 1]
    host.run(name, "failed", ago=4, ended=3)
    host.run(name, "running", ago=2)
    assert sent() == [0, 0]
    assert len(garden.sent) == 2


@pytest.mark.parametrize("outcome", [
    "started", "queued", "ready", "another", "failed", "uncertain", "form", "same time", "same words", "after ready",
])
def test_receipt_retires_only_the_closing_question_in_day_and_work(garden, tmp_path, monkeypatch, outcome):
    from test_work import item, today
    from test_work_t3_code import T3, NOW as clock

    g = garden
    monkeypatch.setenv("T3CODE_HOME", str(tmp_path))
    monkeypatch.setitem(work.AGENT_READERS, "t3-code", work.read_t3_code)
    host = T3(tmp_path)
    name = host.thread("garden")
    host.message(name, "I need you to: Choose the seeds", 10)
    g.today.update(today(item("pot"), now=clock.isoformat()))
    service = g.client.service
    row = next(r for r in g.client._requests(fresh=True)[0]["needs_you"] if not r["code"])
    request = dict(g.request, reply_id=row["reply_id"])
    g.state["link"] = row["link"].replace("t3code://", "https://app.t3.codes/")
    if outcome == "uncertain":
        g.result.clear()
        with pytest.raises(Refused, match="Check the conversation"):
            g.client.send(request)
    else:
        g.result["delivery"] = "queued" if outcome == "queued" else "started"
        g.client.send(request)
    host.message(name, "Use beans", 9, role="user", by="agent")
    if outcome in ("ready", "after ready"):
        host.message(name, "For you: Beans planted.", 8)
        if outcome == "after ready":
            assert not g.client._requests(fresh=True)[0].get("sent_replies")
            host.message(name, "Later report. " * 30, 7)
    elif outcome == "another":
        host.message(name, "I need you to: Choose a pot", 8)
    elif outcome in ("same time", "same words"):
        host.message(name, "I need you to: " + ("Choose a pot" if outcome == "same time" else "Choose the seeds"), 10)
    elif outcome == "failed":
        host.run(name, "failed", ago=9, ended=8)
    elif outcome == "form":
        host.item(name, "user_input_request", "waiting", questions=[{"question": "Which size?"}])
    day = g.client._requests(fresh=True)[0]
    current = service.read(clock)
    waiting = outcome in ("uncertain", "another", "form", "same time", "same words")
    for page in (current, day):
        assert page["counts"]["total"] == 1 + waiting
        assert [r["code"] for r in page["needs_you"] if r["code"]] == ["pot"]
        assert bool(page.get("sent_replies")) == (outcome in ("started", "queued", "form"))
        if outcome in ("another", "same time"):
            assert "Choose a pot" in page["needs_you"][0]["question"]
        assert "Use beans" not in str(page)
    if outcome == "uncertain":
        assert day["needs_you"][0]["delivery"] == "uncertain"
    if outcome == "form":
        assert "reply_id" not in day["needs_you"][0]
    assert (current["projects"][0]["state"] == "needs_you") == waiting
    if outcome == "failed":
        assert current["projects"][0]["state"] == "stuck"
    if outcome in ("same time", "same words"):
        other = day["needs_you"][0]
        assert other["event"] != row["event"] and other["reply_id"] != row["reply_id"]
        with pytest.raises(Refused):
            g.client.send(request)
        assert g.client.send(dict(request, reply_id=other["reply_id"])) == "started"
        assert len(g.sent) == 2 and len(list(g.client.folder.glob("*/*"))) == 2


@pytest.mark.parametrize("text", ["000000", "000 000", "00-00-00", "００００００", "00\u200b00 00", "١٢٣٤"])
def test_a_bare_access_code_never_leaves_the_desk(garden, text):
    with pytest.raises(Refused) as error:
        garden.client.send(dict(garden.request, text=text))
    assert error.value.code == "secret" and not garden.sent


def test_a_thread_started_by_the_host_can_receive_a_reviewed_reply(garden):
    key = "mcp:01234567-1234-4123-8123-123456789012"
    garden.thread.id = key
    garden.thread.link = "t3code://threads/local/" + key
    garden.client.service.config.work["projects"] = ({"id": "orchard", "conversations": (key,)},)
    day, targets = garden.client._requests(fresh=True)
    assert day["needs_you"][0]["reply_id"] in targets
    assert not garden.sent
