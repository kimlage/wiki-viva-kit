"""The service of the desk with answers on: who may answer, what it says and the command."""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from test_desk_answers import (  # noqa: F401 - the fixtures are used by name
    NUMBER, PAGE, SECRETS, WORD, Place, added, ask, first_place, git, mark, place, until,
)
from wiki_core.revision_folder import RevisionFolder
from wiki_core.web import desk, desk_state
from wiki_core.web.desk_answers import Answers, Refused
from wiki_core.web.desk_clone import Clone, GitProblem
from wiki_core.web.desk_state import Sessions

ROOT = Path(__file__).resolve().parents[1]


# --- who may answer -----------------------------------------------------------


@contextlib.contextmanager
def serving(answers: Answers | GitProblem | None, read: Any = dict, app: Path = desk.APP) -> Iterator[desk.DeskServer]:
    with desk.DeskServer(getattr(answers, "read", read), port=0, app=app, answers=answers, repo_id="example") as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def send(port: int, path: str, body: Any = None, *, method: str = "", host: str | None = None, **headers: str | None) -> SimpleNamespace:
    """One request as a browser on the desk makes it. A header that is ``None`` is not sent."""
    host = host or f"127.0.0.1:{port}"
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    sent = {"Host": host}
    if body is not None:
        sent |= {"Origin": f"http://{host}", "Content-Type": "application/json", "Content-Length": str(len(data))}
    sent |= {name.replace("_", "-"): value for name, value in headers.items()}
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    with contextlib.closing(connection):
        connection.putrequest(method or ("GET" if body is None else "POST"), path, skip_host=True, skip_accept_encoding=True)
        for name, value in sent.items():
            if value is not None:
                connection.putheader(name, value)
        connection.endheaders(data if body is not None else None)
        reply = connection.getresponse()
        text = reply.read()
        kind = reply.headers.get_content_type()
        return SimpleNamespace(status=reply.status, headers=reply.headers, body=json.loads(text) if kind == "application/json" else text)


def test_from_the_code_to_the_wiki(place: Place) -> None:
    with place.desk() as answers, serving(answers) as server:
        port = server.server_port
        assert send(port, "/answers.json").body == {
            "schema_version": "wiki_desk_answers.v1", "repo_id": "example", "read_only": None, "session": False,
            "commit": answers.status()["commit"], "list": "downloading", "waiting": 0, "problem": None, "answers": [],
            "how_to_read": "python3 scripts/wiki_today.py --answers --ref origin/main",
        }
        code = answers.sessions.new_code()
        entered = send(port, "/session", {"code": code})
        assert entered.status == 200 and set(entered.body) == {"session"}
        session = {"X_Desk_Session": entered.body["session"]}
        item = next(item for item in send(port, "/today.json").body["items"] if item["code"] == "paid-plan")
        key = str(uuid.uuid4())
        answer = {"key": key, "code": "paid-plan", "mark": item["mark"], "label": "Cancel", "day": None, "text": "ok"}
        kept = send(port, "/answers", answer, **session)
        assert kept.status == 200 and kept.body["session"] is True and kept.body["waiting"] == 1
        assert kept.body["answers"] == [{
            "key": key, "code": "paid-plan", "title": "Paid plan", "label": "Cancel", "day": None, "time": None, "text": "ok",
            "at": kept.body["answers"][0]["at"], "state": "saved", "problem": None, "in_wiki_at": None, "undo": True,
        }]
        assert send(port, "/answers/retry", {}, **session).status == 200
        answers.send()
        sent = send(port, "/answers.json", **session).body
        assert (sent["list"], sent["waiting"], sent["answers"][0]["state"]) == (None, 0, "in_wiki")
        assert sent["commit"] == git(place.remote, "rev-parse", "--short", "main")
        gone = send(port, "/answers/undo", {"key": key}, **session)
        assert gone.status == 200 and gone.body["answers"][0]["state"] == "undoing"
        refused = send(port, "/answers", {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": "", "label": "Cancel"}, **session)
        assert (refused.status, refused.body["error"]["code"]) == (409, "changed")
        assert not [name for name in entered.headers if name.lower() in ("set-cookie", "access-control-allow-origin")]


ANSWER = {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": "x", "label": "Cancel"}


STRANGERS = [
    ({"Origin": None}, 403, "other_site"), ({"Origin": "https://example.org"}, 403, "other_site"), ({"Origin": "null"}, 403, "other_site"),
    ({"Origin": "http://127.0.0.1:1"}, 403, "other_site"), ({"Origin": "http://localhost:{port}"}, 403, "other_site"),
    ({"Origin": "https://127.0.0.1:{port}"}, 403, "other_site"), ({"host": "127.0.0.1:1"}, 403, "other_site"),
    ({"host": "127.0.0.1"}, 403, "other_site"), ({"host": "example.org"}, 403, None), ({"Sec_Fetch_Site": "cross-site"}, 403, None),
    ({"Sec_Fetch_Site": "same-site"}, 403, None), ({"X_Desk_Session": None}, 401, "no_session"),
    ({"X_Desk_Session": "wrong"}, 401, "no_session"),
    ({"X_Desk_Session": "../sessions"}, 401, "no_session"), ({"Cookie": "session=x", "X_Desk_Session": None}, 401, "no_session"),
    ({"Content_Type": "text/plain"}, 415, "bad_request"), ({"Content_Type": "application/x-www-form-urlencoded"}, 415, "bad_request"),
    ({"Content_Length": None}, 411, "bad_request"), ({"Content_Length": "x"}, 411, "bad_request"),
    ({"body": b"["}, 400, "bad_request"), ({"body": b"[]"}, 400, "bad_request"), ({"body": b"\xff"}, 400, "bad_request"),
    ({"body": b" " * 8193}, 413, "too_long"), ({"body": b" " * 200_000}, 413, "too_long"),
    ({"method": "PUT"}, 405, None), ({"method": "DELETE"}, 405, None), ({"method": "OPTIONS"}, 405, None),
]


def test_who_is_not_the_desk_is_refused(place: Place) -> None:
    with place.desk() as answers, serving(answers) as server:
        request = {**ANSWER, "mark": mark(answers, "paid-plan")}
        same = {"X_Desk_Session": answers.sessions.enter(answers.sessions.new_code()), "body": request}
        for change, status, code in STRANGERS:
            if origin := change.get("Origin"):
                change = {"Origin": origin.format(port=server.server_port)}
            for path in ("/answers", "/answers/undo", "/answers/retry"):
                with contextlib.suppress(ConnectionError):  # a request without its size, or too big, may be cut
                    reply = send(server.server_port, path, **{**same, **change})
                    assert (reply.status, reply.body["error"].get("code")) == (status, code), change
        assert answers.status()["answers"] == []
        assert send(server.server_port, "/answers", **same).status == 200  # and the desk is not


def test_a_secret_never_reaches_the_disk(place: Place, capfd: pytest.CaptureFixture[str]) -> None:
    with place.desk() as answers, serving(answers) as server:
        session, now = answers.sessions.enter(answers.sessions.new_code()), mark(answers, "paid-plan")
        for text in SECRETS:
            for fields in ({"text": text}, {"label": text}, {"label": "Cancel", "text": f"Fiz.\n{text}\nPronto."}):
                request = {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": now, **fields}
                reply = send(server.server_port, "/answers", request, X_Desk_Session=session)
                assert (reply.status, reply.body["error"]) == (
                    422, {"message": "this looks like a password or a code, and it was not kept", "code": "secret"}), text
        # The name of the answer and the words count together.
        for label, text in (("Senha", WORD), ("Código", NUMBER)):
            with pytest.raises(Refused, match="looks like"):
                ask(answers, label=label, text=text)
    kept = b"".join(str(path).encode() + path.read_bytes() for path in place.base.rglob("*") if path.is_file())
    assert WORD.encode() not in kept and NUMBER.encode() not in kept and b"a1B2" not in kept and b"cd4_ef5" not in kept
    assert "".join(capfd.readouterr()) == ""


def test_a_code_works_once_and_for_a_minute(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers, serving(answers) as server:
        def enter(code: Any, **headers: str | None) -> SimpleNamespace:
            return send(server.server_port, "/session", {"code": code}, **headers)

        code = answers.sessions.new_code()
        assert enter(code, Origin=None).status == 403
        assert [enter(wrong).status for wrong in ("wrong", None, "../x")] == [403] * 3
        first = enter(code)
        assert first.status == 200 and (enter(code).status, enter(code).body["error"]["code"]) == (403, "wrong_code")
        now = time.time()
        late = answers.sessions.new_code()
        monkeypatch.setattr(time, "time", lambda: now + 62)
        assert enter(late).status == 403
        monkeypatch.setattr(time, "time", lambda: now + 89 * 86400)
        assert answers.sessions.valid(first.body["session"])
        monkeypatch.setattr(time, "time", lambda: now + 91 * 86400)
        assert not answers.sessions.valid(first.body["session"])


def test_a_session_outlives_the_desk_and_forget_ends_it(place: Place) -> None:
    with place.desk() as answers:
        code = answers.sessions.new_code()
        key = answers.sessions.enter(code)
        other = answers.sessions.enter(answers.sessions.new_code())
        assert key and other
        unused = answers.sessions.new_code()
        assert answers.sessions.waits(unused) and not answers.sessions.waits(code)
    names = b"".join(str(path).encode() + path.read_bytes() for path in (place.base / "state").rglob("*") if path.is_file())
    assert key.encode() not in names and code.encode() not in names  # only their digests
    with place.desk() as answers:
        assert answers.sessions.valid(key) and answers.sessions.valid(other)
        Sessions(place.base / "state").forget()  # another process
        assert not answers.sessions.valid(key) and not answers.sessions.valid(other) and not answers.sessions.waits(unused)
        Sessions(place.base / "state").forget()


@pytest.mark.parametrize(("change", "ref", "code"), [
    (("remote", "remove", "origin"), "main", "no_remote"), ((), "main", "not_approved"), ((), None, "not_approved"),
    (("config", "--unset", "user.email"), "origin/main", "no_identity"),
])
def test_when_nothing_can_be_recorded_the_reason_is_told(place: Place, change: tuple[str, ...], ref: str | None, code: str) -> None:
    if change:
        git(place.root, *change)
    with contextlib.nullcontext() if ref is None else RevisionFolder(place.root, ref) as revision:
        reason = desk.answers_of(place.root, revision)
        assert isinstance(reason, GitProblem) and reason.code == code
    if not change:
        git(place.root, "checkout", "--quiet", "--detach")
        with RevisionFolder(place.root, "refs/remotes/origin/main") as revision:
            assert Clone(place.root, place.base / "x", "refs/remotes/origin/main").branch == "main"


def test_origin_without_a_fetch_explains_what_is_missing(place: Place) -> None:
    git(place.root, "branch", "-dr", "origin/main")
    reason = desk.answers_of(place.root, None)
    assert isinstance(reason, GitProblem) and reason.code == "not_fetched"


def test_without_git_and_with_answers_off(place: Place) -> None:
    (place.root / ".git").rename(place.base / "git-away")
    reason = desk.answers_of(place.root, None)
    assert isinstance(reason, GitProblem) and reason.code == "no_git"
    (place.root / "wiki.config.yaml").write_text(place.config(answers="false"), encoding="utf-8")
    assert desk.answers_of(place.root, None) is None and not (place.base.parent / "home/.local").exists()


def test_on_without_a_remote_the_page_only_reads_and_says_why(place: Place) -> None:
    reason = GitProblem("no_remote", "the repository has no remote called origin")
    with serving(reason) as server:
        found = send(server.server_port, "/answers.json")
        assert found.body["read_only"] == {"code": "no_remote", "message": "the repository has no remote called origin"}
        assert set(found.body) == {"schema_version", "repo_id", "how_to_read", "read_only", "session", "commit", "list", "waiting",
                                   "problem", "answers"}
        for path in ("/session", "/answers"):
            reply = send(server.server_port, path, ANSWER)
            assert (reply.status, reply.body["error"]["code"]) == (409, "read_only")


def test_off_nothing_changes(place: Place, tmp_path: Path) -> None:
    app = tmp_path / "app"
    app.mkdir()
    for file in desk.APP.iterdir():
        if file.is_file():
            (app / file.name).write_bytes(file.read_bytes())
    (app / "answers.js").write_text('"use strict";\n', encoding="utf-8")
    index = (app / "index.html").read_bytes().replace(
        b'<script src="desk.js"', b'<script src="live.js" defer></script>\n<script src="desk.js"'
    ).replace(b'<link rel="stylesheet" href="desk.css">', b'<link rel="stylesheet" href="desk.css">\n<link rel="stylesheet" href="live.css">')
    with serving(None, app=app) as server:
        assert send(server.server_port, "/").body == index
        for path in ("/answers.json", "/answers.js", "/answers.css"):
            assert send(server.server_port, path).status == 404
        for path in ("/answers", "/session", "/today.json"):
            reply = send(server.server_port, path, ANSWER)
            assert (reply.status, reply.headers["Allow"], reply.body) == (405, "GET", {"error": {"message": "this service only reads"}})
    # Answer styles are optional. Starting the list never needs a writable stylesheet.
    with serving(GitProblem("no_git", "x"), app=app) as server:
        page = send(server.server_port, "/").body
        assert page.replace(b'<script src="answers.js" defer></script>\n', b"").replace(
            b'<link rel="stylesheet" href="answers.css">\n', b"") == index
        assert send(server.server_port, "/answers.css").body == (desk.APP / "answers.css").read_bytes()
        assert page.index(b"answers.js") < page.index(b"desk.js") and send(server.server_port, "/answers.js").status == 200
    (app / "answers.css").unlink()
    with serving(GitProblem("no_git", "x"), app=app) as server:
        page = send(server.server_port, "/").body
        assert b"answers.js" in page and b"answers.css" not in page


# --- the command --------------------------------------------------------------


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as found:
        return found.getsockname()[1]


@contextlib.contextmanager
def running(place: Place, port: int) -> Iterator[subprocess.Popen[str]]:
    command = [sys.executable, str(ROOT / "scripts/wiki_desk.py"), "--root", str(place.root), "--ref", "origin/main", "--port", str(port)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            assert process.stdout
            assert process.stdout.readline() == f"Desk: http://127.0.0.1:{port}/ To answer on it, open it with --open.\n"
            yield process
        finally:
            process.kill()


def desk_command(place: Place, *options: str, **environment: str) -> SimpleNamespace:
    done = subprocess.run([sys.executable, str(ROOT / "scripts/wiki_desk.py"), "--root", str(place.root), *options],
                          capture_output=True, text=True, env={**os.environ, **environment}, timeout=60)
    return SimpleNamespace(code=done.returncode, out=done.stdout, err=done.stderr)


def test_open_answer_kill_and_start_again(place: Place) -> None:
    port, saw = free_port(), place.base / "browser"
    # A browser that keeps what it was given, follows the page and enters.
    browser = place.base / "browser.py"
    browser.write_text(f"""#!{sys.executable}
import http.client, json, re, sys, urllib.parse, urllib.request
page = open(urllib.request.url2pathname(urllib.parse.urlparse(sys.argv[1]).path), encoding="utf-8").read()
port, code = re.search(r"url=http://127\\.0\\.0\\.1:(\\d+)/#([\\w-]+)", page).groups()
ask = http.client.HTTPConnection("127.0.0.1", int(port), timeout=20)
ask.request("POST", "/session", json.dumps({{"code": code}}), {{"Origin": f"http://127.0.0.1:{{port}}", "Content-Type": "application/json"}})
key = json.loads(ask.getresponse().read())["session"]
open({str(saw)!r}, "w", encoding="utf-8").write(json.dumps([sys.argv[1], code, key]))
""", encoding="utf-8")
    browser.chmod(0o755)
    assert "no desk answers on port" in desk_command(place, "--open", "--port", str(port)).err
    with running(place, port) as process:
        opened = desk_command(place, "--open", "--port", str(port), BROWSER=f"{browser} %s")
        assert (opened.code, opened.err) == (0, "") and opened.out.startswith(f"Opened http://127.0.0.1:{port}/. ")
        address, code, session = json.loads(saw.read_text(encoding="utf-8"))
        assert address.startswith("file://") and code not in address and code not in opened.out
        assert not Path(address.removeprefix("file://")).exists()
        item = next(item for item in send(port, "/today.json").body["items"] if item["code"] == "paid-plan")
        kept = send(port, "/answers", {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": item["mark"], "label": "Cancel"},
                    X_Desk_Session=session)
        assert kept.status == 200 and kept.body["waiting"] == 1 and place.page() == PAGE
        process.send_signal(signal.SIGKILL)
        process.wait()
    with running(place, port):
        until(lambda: place.page() != PAGE)
        assert len(added(PAGE, place.page())) == 1
        until(lambda: send(port, "/answers.json").body["answers"][0]["state"] == "in_wiki")
        assert send(port, "/answers.json", X_Desk_Session=session).body["session"] is True
        assert desk_command(place, "--forget").code == 0
        assert send(port, "/answers.json", X_Desk_Session=session).body["session"] is False
    state = place.base.parent / "home/.local/state/wiki-desk/example"
    assert stat.S_IMODE(state.stat().st_mode) == 0o700 and (state / "wiki.git/HEAD").is_file()


def test_the_command_says_when_it_only_reads(place: Place, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desk.DeskServer, "serve_forever", lambda self: None)
    port = str(free_port())
    assert desk.main(["--root", str(place.root), "--port", port]) == 0
    assert capsys.readouterr().out == (f"Desk, read only: http://127.0.0.1:{port}/ No answers here: "
                                       "the page does not show the approved branch: use --ref origin/main.\n")
    (place.root / "wiki.config.yaml").write_text(place.config(answers="false"), encoding="utf-8")
    assert desk.main(["--root", str(place.root), "--port", port]) == 0
    assert capsys.readouterr().out == f"Desk, read only: http://127.0.0.1:{port}/\n"
    assert not (place.base.parent / "home/.local").exists()


def test_open_without_answers_and_with_the_desk_of_another_wiki(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(desk, "_browser", lambda url, _: opened.append(url))
    for answers, said in ((None, "answers are off in this wiki"), (GitProblem("no_remote", "no remote"), "no remote")):
        with serving(answers) as server:
            address = f"http://127.0.0.1:{server.server_port}/"
            assert desk.open_desk("example", server.server_port) == f"Opened {address}, read only: {said}." and opened.pop() == address
            with pytest.raises(desk.DeskError, match="the desk of another wiki, example"):
                desk.open_desk("other", server.server_port)
    assert opened == [] and not (place.base.parent / "home/.local").exists()


@pytest.mark.parametrize(("today", "said"), [
    ({"repo_id": "example"}, None),  # an older service, or one with a ready file
    ({"repo_id": "other"}, "the desk of another wiki, other"),
    ({"schema_version": "garden.v1"}, "no desk answers on port"), ([], "no desk answers on port"), (None, "no desk answers on port"),
])
def test_open_asks_the_list_when_the_address_of_the_answers_does_not_exist(
    place: Place, monkeypatch: pytest.MonkeyPatch, today: Any, said: str | None
) -> None:
    """Any other service of this computer also says that it has no such address."""
    def refuse(handler: desk.Handler, status: Any, message: str, **headers: str) -> None:
        handler.reply(status, b"no such page", "text/plain")

    def read() -> Any:
        if today is None:
            raise ValueError("no list")
        return {"schema_version": "wiki_today.v1", **today} if today else today

    opened: list[str] = []
    monkeypatch.setattr(desk, "_browser", lambda url, _: opened.append(url))
    monkeypatch.setattr(desk.Handler, "refuse", refuse)
    with serving(None, read) as server:
        if said:
            with pytest.raises(desk.DeskError, match=said):
                desk.open_desk("example", server.server_port)
        else:
            assert "read only: this desk takes no answers." in desk.open_desk("example", server.server_port)
    assert len(opened) == (said is None)


def test_open_says_when_no_browser_took_the_code(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desk, "OPEN_SECONDS", 1)
    pages: list[str] = []
    with place.desk() as answers, serving(answers) as server:
        monkeypatch.setattr(desk, "Sessions", lambda _: answers.sessions)
        monkeypatch.setattr(desk, "_browser", lambda url, _: pages.append(url))
        with pytest.raises(desk.DeskError, match="no browser signed in.*--open again"):
            desk.open_desk("example", server.server_port)
        assert len(pages) == 1 and not Path(pages[0].removeprefix("file://")).exists()

        def take(url: str, _: str) -> None:
            code = Path(url.removeprefix("file://")).read_text(encoding="utf-8").partition("#")[2].partition('"')[0]
            assert answers.sessions.enter(code)

        with monkeypatch.context() as slow:  # the code got old while the system opened the browser
            slow.setattr(desk_state, "CODE_SECONDS", -1)
            with pytest.raises(desk.DeskError, match="no browser signed in"):
                desk.open_desk("example", server.server_port)
        monkeypatch.setattr(desk, "_browser", take)  # the code of the first time still waits, and says nothing about this one
        assert "This browser can answer for 90 days" in desk.open_desk("example", server.server_port)


def test_ctrl_c_stops_the_service_quietly(place: Place) -> None:
    with running(place, free_port()) as process:
        process.send_signal(signal.SIGINT)
        out, err = process.communicate(timeout=30)
        assert (process.returncode, out.strip(), err) == (0, "", "")
