"""The desk: a local, read-only service, one page without a build step and one exported file."""

from __future__ import annotations

import base64
import contextlib
import datetime
import hashlib
import http.client
import json
import os
import re
import socket
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from wiki_core.project_looks import FIGURES
from wiki_core.revision_folder import RevisionFolder
from wiki_core.today import build_today
from wiki_core.web import desk

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = desk.APP / "example" / "today.json"
EXAMPLE_WORK = desk.APP / "example" / "work.json"
SCRIPTS = ("strings.js", "text.js", "figures.js", "projects.js", "desk.js")
LANGUAGES = ("en", "es", "pt")


@contextlib.contextmanager
def _serving(read: desk.Reader, **options: Any) -> Iterator[desk.DeskServer]:
    with desk.DeskServer(read, port=0, **options) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def server() -> Iterator[desk.DeskServer]:
    with _serving(desk.file_reader(EXAMPLE)) as running:
        yield running


def _ask(server: desk.DeskServer, path: str = "/", method: str = "GET", hosts: tuple[str, ...] | None = None,
         **headers: str) -> SimpleNamespace:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    with contextlib.closing(connection):
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for host in (f"127.0.0.1:{server.server_port}",) if hosts is None else hosts:
            connection.putheader("Host", host)
        for name, value in headers.items():
            connection.putheader(name.replace("_", "-"), value)
        connection.endheaders()
        reply = connection.getresponse()
        return SimpleNamespace(status=reply.status, headers=reply.headers, body=reply.read())


# --- the service --------------------------------------------------------------


def test_native_contract_ships_with_the_service_only(server: desk.DeskServer) -> None:
    from wiki_core import __version__

    assert b"native.js" not in _ask(server).body
    page = _ask(server, User_Agent="WebKit WikiVivaDesk/0.1").body
    assert page.index(b"native.js") < page.index(b"desk.js")
    assert f'data-kit="{__version__}"'.encode() in page
    script = _ask(server, "/native.js")
    assert script.status == 200 and script.body == (desk.APP / "native.js").read_bytes()
    assert b"wikiVivaDesk" in script.body and b"wake()" in script.body


def test_it_listens_on_this_computer_only(server: desk.DeskServer) -> None:
    assert server.socket.getsockname()[0] == "127.0.0.1"
    done = subprocess.run([sys.executable, str(ROOT / "scripts/wiki_desk.py"), "--host", "0.0.0.0"], capture_output=True, text=True)
    assert done.returncode == 2 and "unrecognized arguments: --host" in done.stderr


@pytest.mark.parametrize(("path", "kind"), [("/", "text/html"), ("/index.html", "text/html"), ("/desk.css", "text/css"), ("/projects.css", "text/css"),
                                            *((f"/{name}", "text/javascript") for name in SCRIPTS), ("/today.json", "application/json")])
def test_it_serves_the_page_and_the_list_without_a_copy_in_the_browser(server: desk.DeskServer, path: str, kind: str) -> None:
    reply = _ask(server, path)
    assert reply.status == 200
    assert reply.headers["Content-Type"] == f"{kind}; charset=utf-8"
    assert reply.headers["Cache-Control"] == "no-store"
    assert reply.headers["X-Content-Type-Options"] == "nosniff"
    assert reply.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert "Access-Control-Allow-Origin" not in reply.headers
    policy = reply.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "unsafe" not in policy


@pytest.mark.parametrize(("hosts", "status"), [
    (("127.0.0.1",), 200), (("localhost:8766",), 200), (("LocalHost",), 200),
    ((), 403), (("",), 403), (("example.org",), 403), (("example.org:8766",), 403), (("127.0.0.1.example.org",), 403),
    (("localhost.example.org",), 403), (("127.0.0.1@example.org",), 403), (("127.0.0.1:x",), 403), (("0.0.0.0",), 403),
    (("127.0.0.1", "example.org"), 403),
])
def test_another_host_is_refused_for_every_address(server: desk.DeskServer, hosts: tuple[str, ...], status: int) -> None:
    for path in ("/", "/today.json", "/desk.js"):
        reply = _ask(server, path, hosts=hosts)
        assert reply.status == status
        assert status == 200 or b"kiln" not in reply.body


@pytest.mark.parametrize("method", ["HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "get", "ANYTHING"])
def test_only_get_is_answered(server: desk.DeskServer, method: str) -> None:
    reply = _ask(server, "/today.json", method=method)
    assert (reply.status, reply.headers["Allow"]) == (405, "GET")
    assert method != "HEAD" or reply.body == b""


@pytest.mark.parametrize("path", [
    "/../wiki.config.yaml", "/%2e%2e/%2e%2e/wiki.config.yaml", "/..%2fwiki.config.yaml", "/example/today.json", "/README.md",
    "/desk.css/../example/today.json", "//etc/passwd", "/etc/passwd", "/./desk.css", "/desk.css/", "/DESK.CSS", "/desk.css%00", "/.git/config",
    "http://127.0.0.1/", "/api/snapshot", "/favicon.ico",
])
def test_nothing_outside_the_page_is_served(server: desk.DeskServer, path: str) -> None:
    assert _ask(server, path).status == 404


def test_what_is_happening_has_the_protections_of_the_list() -> None:
    reads: list[int] = []

    def work() -> dict[str, Any]:
        reads.append(1)
        return {"schema": "work.v1", "projects": [{"said": "a private sentence"}]}

    with desk.DeskServer(desk.file_reader(EXAMPLE), port=0, work=work) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            refused = [_ask(server, "/work.json", hosts=("example.org",)), _ask(server, "/work.json", method="POST"),
                       *(_ask(server, "/work.json", Sec_Fetch_Site=site) for site in ("cross-site", "same-site"))]
            assert [reply.status for reply in refused] == [403, 405, 403, 403] and not reads
            assert all(b"private" not in reply.body for reply in refused)
            reply = _ask(server, "/work.json", Sec_Fetch_Site="same-origin")
        finally:
            server.shutdown()
            thread.join()
    assert (reply.status, json.loads(reply.body)["schema"], len(reads)) == (200, "work.v1", 1)
    assert (reply.headers["Cache-Control"], reply.headers["Content-Type"]) == ("no-store", "application/json; charset=utf-8")
    assert "Access-Control-Allow-Origin" not in reply.headers


def test_the_work_page_comes_only_when_there_is_one() -> None:
    read, work = desk.file_reader(EXAMPLE), desk.file_reader(EXAMPLE_WORK, "work.v1")
    with _serving(dict) as bare:
        index = _ask(bare, "/").body
        assert b"live.js" in index and b"live.css" in index
    with _serving(read, work=work) as server:  # a wiki without agents has what is happening, and no page for it
        assert _ask(server, "/").body == index and _ask(server, "/work.json").status == 200
        assert [_ask(server, path).status for path in ("/work.js", "/work.css")] == [404, 404]
    with _serving(read, work=work, work_page=True) as server:
        page = _ask(server, "/").body
        assert page.index(b"desk.css") < page.index(b"work.css") < page.index(b"figures.js") < page.index(b"work.js") < page.index(b"desk.js")
        for name, kind in (("work.js", "text/javascript"), ("work.css", "text/css")):
            reply = _ask(server, f"/{name}")
            assert (reply.status, reply.headers["Content-Type"], reply.body) == (200, f"{kind}; charset=utf-8", (desk.APP / name).read_bytes())
            assert reply.headers["Content-Security-Policy"] and _ask(server, f"/{name}", method="POST").status == 405


@pytest.mark.parametrize("lines", [[], None, "error"])
def test_the_button_comes_only_with_a_source_that_says_who_reads_it(lines: Any) -> None:
    def refresh() -> dict[str, Any]:
        if lines == "error":
            raise OSError("the state cannot be read")
        return {"schema_version": "wiki_refresh.v1", "lines": lines}

    with _serving(dict) as bare:
        index = _ask(bare, "/").body
        assert b"live.js" in index and b"live.css" in index
    with _serving(desk.file_reader(EXAMPLE), refresh=refresh) as server:  # the day of whoever does not use it stays the same
        assert _ask(server, "/").body == index
        assert [_ask(server, path).status for path in ("/refresh.js", "/refresh.css")] == [404, 404]


def test_the_button_loads_after_the_page_that_it_changes() -> None:
    reads, ready = [], desk.file_reader(desk.APP / "example" / "refresh.json", "wiki_refresh.v1")
    work = desk.file_reader(EXAMPLE_WORK, "work.v1")

    def refresh() -> dict[str, Any]:
        reads.append(1)
        return ready()

    with _serving(desk.file_reader(EXAMPLE), refresh=refresh, work=work, work_page=True) as server:
        page = _ask(server, "/").body
        assert _ask(server, "/").body == page and len(reads) == 1  # to know it reads every source, so it is kept a while
        assert page.index(b"desk.css") < page.index(b"work.css") < page.index(b"refresh.css") < page.index(b"<script")
        assert page.index(b"work.js") < page.index(b"desk.js") < page.index(b"refresh.js")
        for name, kind in (("refresh.js", "text/javascript"), ("refresh.css", "text/css")):
            reply = _ask(server, f"/{name}")
            assert (reply.status, reply.headers["Content-Type"], reply.body) == (200, f"{kind}; charset=utf-8", (desk.APP / name).read_bytes())
            assert reply.headers["Content-Security-Policy"] and _ask(server, f"/{name}", Host="example.org").status == 403


def test_who_opens_the_page_does_not_wait_for_the_sources_again(monkeypatch: pytest.MonkeyPatch) -> None:
    ready, reads, go_on = desk.file_reader(desk.APP / "example" / "refresh.json", "wiki_refresh.v1"), [], threading.Event()

    def refresh() -> dict[str, Any]:
        reads.append(1)
        if len(reads) == 1:
            time.sleep(0.2)
            return ready()
        assert go_on.wait(30)
        return {"schema_version": "wiki_refresh.v1", "lines": []}

    with _serving(desk.file_reader(EXAMPLE), refresh=refresh) as server:
        together = [threading.Thread(target=server.refreshes) for _ in range(3)]
        for one in together:
            one.start()
        for one in together:
            one.join()
        assert server.refreshes() and len(reads) == 1
        monkeypatch.setattr(desk, "REFRESH_CHECK_SECONDS", -1)
        for _ in range(2):  # while the next reading does not end
            assert b"refresh.js" in _ask(server, "/").body
        monkeypatch.setattr(desk, "REFRESH_CHECK_SECONDS", 300)
        go_on.set()
        server._look_again.join(30)
        assert b"refresh.js" not in _ask(server, "/").body and len(reads) == 2


def test_the_first_page_does_not_wait_long_and_the_service_ends_after_its_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desk, "FIRST_LOOK_SECONDS", 0.1)
    go_on, ended = threading.Event(), []

    def refresh() -> dict[str, Any]:
        assert go_on.wait(30)
        time.sleep(0.2)
        ended.append(1)
        return {"schema_version": "wiki_refresh.v1", "lines": []}

    with _serving(desk.file_reader(EXAMPLE), refresh=refresh) as server:
        assert b"refresh.js" in _ask(server, "/").body and not ended  # nobody knows yet, and the script shows nothing without a line
        go_on.set()
    assert ended  # what it reads is erased when the service ends, and it is not reading any more


def test_the_first_reading_finishes_just_as_the_page_checks_for_it() -> None:
    with desk.DeskServer(desk.file_reader(EXAMPLE), port=0, refresh=lambda: {}) as server:
        joined = False

        def join(timeout: float) -> None:
            nonlocal joined
            joined = True

        def alive() -> bool:
            if joined:  # The join timed out, but the result is ready by the time is_alive returns.
                server._refreshes = True, time.monotonic()
            return not joined

        server._look_again = SimpleNamespace(is_alive=alive, join=join)
        assert server.refreshes()


def test_a_late_request_cannot_start_a_reading_after_close() -> None:
    reads = []
    server = desk.DeskServer(desk.file_reader(EXAMPLE), port=0, refresh=lambda: reads.append(1) or {"lines": [1]})
    server.server_close()
    assert not server.refreshes()
    assert not reads


def test_a_ready_file_of_the_sources_goes_with_a_ready_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "wiki.config.yaml").write_text("repo_id: garden\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        desk.main(["--root", str(tmp_path), "--refresh", str(desk.APP / "example" / "refresh.json")])
    assert "--refresh goes with --data" in capsys.readouterr().err


@pytest.mark.parametrize("agents", ["off", "t3-code"])
def test_a_wiki_that_says_which_program_has_its_agents_has_the_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agents: str) -> None:
    (tmp_path / "wiki.config.yaml").write_text(f"repo_id: garden\nwork: {{proposals: off, agents: {agents}}}\n", encoding="utf-8")
    given: dict[str, Any] = {}

    def serve(*_: Any, **options: Any) -> None:
        given.update(options)
        raise desk.DeskError("enough")

    monkeypatch.setattr(desk, "DeskServer", serve)
    assert desk.main(["--root", str(tmp_path)]) == 2
    assert given["work_page"] is (agents != "off") and given["work"] is not None


def test_a_ready_file_says_nothing_about_what_is_happening(server: desk.DeskServer) -> None:
    assert _ask(server, "/work.json").status == 404


def test_what_is_happening_has_the_list_that_the_desk_shows(tmp_path: Path) -> None:
    (tmp_path / "wiki.config.yaml").write_text("repo_id: garden\nwork: {proposals: off}\n", encoding="utf-8")
    shown = desk.file_reader(EXAMPLE)()
    found = desk.wiki_work(tmp_path, None, lambda: shown, desk.WorkService).read()
    assert [(row["id"], row["state"]) for row in found["readers"]] == [("wiki", "partial" if any(
        row["severity"] == "error" for row in shown["warnings"]) else "ok"), ("proposals", "off"), ("agents", "off")]
    assert {row["code"] for row in found["needs_you"]} <= {item["code"] for item in shown["items"]} and found["needs_you"]


@pytest.mark.parametrize(("site", "status"), [("same-origin", 200), ("none", 200), ("cross-site", 403), ("same-site", 403)])
def test_the_list_is_only_for_the_desk(server: desk.DeskServer, site: str, status: int) -> None:
    assert _ask(server, "/today.json", Sec_Fetch_Site=site).status == status


def test_the_list_is_read_again_for_every_request(tmp_path: Path) -> None:
    ready = tmp_path / "today.json"
    ready.write_text(json.dumps({"schema_version": "wiki_today.v1", "items": []}), encoding="utf-8")
    with _serving(desk.file_reader(ready)) as server:
        assert json.loads(_ask(server, "/today.json").body)["items"] == []
        ready.write_text(json.dumps({"schema_version": "wiki_today.v1", "items": [{"code": "ação"}]}), encoding="utf-8")
        assert json.loads(_ask(server, "/today.json").body)["items"] == [{"code": "ação"}]


def test_a_reading_that_fails_is_explained_and_the_service_goes_on(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    ready = tmp_path / "today.json"
    ready.write_text('{"schema_version": "other.v1"}', encoding="utf-8")
    with _serving(desk.file_reader(ready)) as server:
        reply = _ask(server, "/today.json")
        assert (reply.status, reply.headers["Content-Type"]) == (503, "application/json; charset=utf-8")
        assert json.loads(reply.body) == {"error": {"message": "today.json is not a wiki_today.v1 file"}}
        ready.write_text("{", encoding="utf-8")
        assert _ask(server, "/today.json").status == 503
        ready.unlink()
        assert _ask(server, "/today.json").status == 503
        assert _ask(server, "/").status == 200
    assert capfd.readouterr().err == ""

    def broken() -> dict[str, Any]:
        raise KeyError("due")

    with _serving(broken) as server:
        assert json.loads(_ask(server, "/today.json").body) == {"error": {"message": "'due'"}}
    assert "KeyError: 'due'" in capfd.readouterr().err  # a defect of the program is not hidden from whoever started it


def test_a_browser_that_goes_away_leaves_no_noise(server: desk.DeskServer, capfd: pytest.CaptureFixture[str]) -> None:
    for _ in range(5):
        with socket.create_connection(("127.0.0.1", server.server_port), timeout=10) as gone:
            gone.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
            gone.sendall(b"GET /today.json HTTP/1.1\r\nHost: localhost\r\n\r\n")
    assert _ask(server, "/").status == 200
    assert capfd.readouterr().err == ""


def test_a_port_in_use_is_explained(server: desk.DeskServer) -> None:
    with pytest.raises(desk.DeskError, match=f"port {server.server_port} is in use"):
        desk.DeskServer(dict, port=server.server_port)


@pytest.mark.parametrize("options", [("--port", "0"), ("--port", "70000"), ("--port", "x"), ("--data", "missing.json"),
                                     ("--data", str(EXAMPLE), "--ref", "main"), ("--root", "missing"),
                                     ("--work", str(EXAMPLE_WORK)), ("--data", str(EXAMPLE), "--work", "missing.json")])
def test_a_wrong_option_stops_before_listening(options: tuple[str, ...], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        desk.main(list(options))
    assert stopped.value.code == 2 and "error:" in capsys.readouterr().err


# --- one file with everything inside ------------------------------------------


def _parts(page: str) -> tuple[dict[str, Any], list[str], str]:
    data = re.findall(r'<script type="application/json" id="today-data">(.*?)</script>', page, re.DOTALL)
    assert len(data) == 1
    policy = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', page)
    assert policy
    return json.loads(data[0]), re.findall(r"<script>(.*?)</script>", page, re.DOTALL), policy[1]


def test_the_exported_file_needs_nothing_else(tmp_path: Path) -> None:
    payload = desk.file_reader(EXAMPLE)()
    page = desk.export_page(payload)
    data, scripts, policy = _parts(page)
    style = re.findall(r"<style>(.*?)</style>", page, re.DOTALL)
    assert data == payload
    assert scripts == [(desk.APP / name).read_text(encoding="utf-8") for name in SCRIPTS]
    assert style == [(desk.APP / name).read_text(encoding="utf-8") for name in ("desk.css", "projects.css")]
    assert not re.search(r"<(?:script|link|img|iframe)[^>]*(?:src|href)=\"(?!data:,)", page.replace(scripts[-1], "").replace(scripts[1], ""))
    # The policy names each script and the style by its content, so nothing that came with the data can run.
    for part in (*scripts, *style):
        assert "sha256-" + base64.b64encode(hashlib.sha256(part.encode()).digest()).decode() in policy
    assert policy.count("sha256-") == len(scripts) + len(style) and "'self'" not in policy and "unsafe" not in policy
    assert page.index("Content-Security-Policy") < page.index("<style>") < page.index("today-data") < page.index("<script>")


def test_text_of_the_wiki_cannot_leave_the_data(tmp_path: Path) -> None:
    hostile = "</script><script>alert(1)</script><!-- <b>&amp; \u2028 \" ' \\"
    page = desk.export_page({"schema_version": "wiki_today.v1", "items": [{"code": "x", "text": hostile}]})
    data, scripts, _policy = _parts(page)
    assert data["items"][0]["text"] == hostile
    assert len(scripts) == len(SCRIPTS) and "alert(1)<" not in page


def test_the_export_is_written_by_the_command_for_this_user_only(tmp_path: Path) -> None:
    target = tmp_path / "desk.html"
    target.write_text("old", encoding="utf-8")
    done = subprocess.run([sys.executable, str(ROOT / "scripts/wiki_desk.py"), "--data", str(EXAMPLE), "--export", "desk.html"],
                          cwd=tmp_path, capture_output=True, text=True)
    assert (done.returncode, done.stderr) == (0, "")
    assert _parts(target.read_text(encoding="utf-8"))[0]["repo_id"] == "example-wiki"
    assert [path.name for path in tmp_path.iterdir()] == ["desk.html"]
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


# --- the page -----------------------------------------------------------------


def _strings() -> dict[str, list[str]]:
    text = (desk.APP / "strings.js").read_text(encoding="utf-8")
    return json.loads(text.split("=", 1)[1].rstrip().removesuffix(";"))


def _answer_strings(name: str = desk.ANSWERS_SCRIPT) -> dict[str, list[str]]:
    text = (desk.APP / name).read_text(encoding="utf-8")
    return json.loads("{" + text.split("Object.assign(DESK_STRINGS, {", 1)[1].split("\n});", 1)[0] + "}")


def test_the_page_is_small_and_loads_only_its_own_files() -> None:
    names = ("index.html", "desk.css", *[name for name in SCRIPTS if name != "projects.js"])
    projects = ("projects.css", "projects.js")
    # Limit optional features separately. Exported files need neither the live service nor the drafts.
    live = ("live.js", "live.css")
    delegate = (desk.DELEGATE_SCRIPT, "delegate.css")
    assert sum((desk.APP / name).stat().st_size for name in projects) < 48_500
    assert sum((desk.APP / name).stat().st_size for name in names) < 111_500
    assert sum((desk.APP / name).stat().st_size for name in live) < 10_000
    assert sum((desk.APP / name).stat().st_size for name in delegate) < 14_500
    index = (desk.APP / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'<script src="([^"]+)" defer></script>', index) == list(SCRIPTS)
    assert not re.search(r"<style|<script(?! src=)|\son\w+=|\sstyle=", index)
    assert all(name not in index for name in (*live, *delegate))
    # The answers have a limit of their own, and the page does not know the file: the service adds it.
    answers = (desk.ANSWERS_SCRIPT, "answers.css")
    assert sum((desk.APP / name).stat().st_size for name in answers) <= 25_000
    assert all(name not in index for name in answers)
    assert (desk.APP / desk.REPLIES_SCRIPT).stat().st_size <= 7_000 and desk.REPLIES_SCRIPT not in index
    work = ("work.js", "work.css")
    assert sum((desk.APP / name).stat().st_size for name in work) < 73_000 and "work" not in index
    button = ("refresh.js", "refresh.css")
    assert (desk.APP / "refresh.js").stat().st_size <= 14_000 and "refresh" not in index
    for name in (*names, *projects, *live, *delegate, *answers, desk.REPLIES_SCRIPT, *work, *button):
        text = (desk.APP / name).read_text(encoding="utf-8")
        if name == "desk.js":
            # A user-activated documentation link, never loaded by the page.
            guide = 'anchor("https://github.com/kimlage/wiki-viva-kit/blob/main/docs/references/guides/work.md#where-it-looks", h("workGuide"))'
            assert text.count(guide) == 1
            text = text.replace(guide, "")
        assert not re.search(r"@import|url\(|(?<!https\?:)//(?:[\w-]+\.)+\w{2,}", text), name
        assert not re.search(r"\beval\(|new Function|\.write\(", text), name


def test_the_ready_figures_are_the_ones_that_the_page_draws() -> None:
    text = (desk.APP / "figures.js").read_text(encoding="utf-8")
    drawn = re.findall(r'^  (\w+): "\d ', text, re.MULTILINE) + re.findall(r"^    (\w+)(?:\(\) \{|: \(\) =>)", text, re.MULTILINE)
    assert sorted(drawn) == sorted(FIGURES)


def test_the_work_page_has_its_own_words() -> None:
    strings, code = _answer_strings("work.js"), (desk.APP / "work.js").read_text(encoding="utf-8").split("\n});", 1)[1]
    assert not strings.keys() & (_strings().keys() | _answer_strings().keys())  # one of the same name would change the other pages
    prefixes = {*re.findall(r"`(\w+_)\$\{", code)}
    for key, texts in strings.items():
        assert len(texts) == len(LANGUAGES) and all(text.strip() == text and text for text in texts), key
        assert len({tuple(sorted(re.findall(r"\{\w+\}", text))) for text in texts}) == 1, key
        base = re.sub(r"_(?:one|other)$", "", key)
        assert f'"{base}"' in code or any(key.startswith(prefix) for prefix in prefixes), f"{key} is not used"
    # The page would show the name of a text that does not exist.
    asked = {name for call in re.findall(r"\b[th]\(([^()`]*)", code) for name in re.findall(r"(?:^|[?:]\s*)\"(\w+)\"", call)}
    assert len(asked) > 70 and not asked - (strings.keys() | _strings().keys())
    counted = {f"{name}_{end}" for name in re.findall(r'\bmany\("(\w+)"', code) for end in ("one", "other")}
    assert counted and not counted - (strings.keys() | _strings().keys())


def test_the_button_has_its_own_words() -> None:
    strings, code = _answer_strings("refresh.js"), (desk.APP / "refresh.js").read_text(encoding="utf-8").split("\n});", 1)[1]
    assert not strings.keys() & (_strings().keys() | _answer_strings().keys() | _answer_strings("work.js").keys())
    for key, texts in strings.items():
        assert len(texts) == len(LANGUAGES) and all(text.strip() == text and text for text in texts), key
        assert len({tuple(sorted(re.findall(r"\{\w+\}", text))) for text in texts}) == 1, key
        assert f'"{key}"' in code, f"{key} is not used"


@pytest.mark.parametrize("answers", [False, True])
def test_every_text_exists_in_the_three_languages_and_is_used(answers: bool) -> None:
    strings = _answer_strings() if answers else _strings()
    code = "".join((desk.APP / name).read_text(encoding="utf-8") for name in ("text.js", "desk.js"))
    code += (desk.APP / "projects.js").read_text(encoding="utf-8").split("\n});", 1)[1]
    # What the card does with an answer names two of its texts: "copy", or "record" when the wiki takes answers.
    verbs = re.findall(r"`\$\{verb\(i\)\}(_\w+)`", code)
    code += "".join(f" {'record' if answers else 'copy'}{end}" for end in verbs)
    code += (desk.APP / desk.ANSWERS_SCRIPT).read_text(encoding="utf-8").split("\n});", 1)[1] if answers else ""
    for key, texts in strings.items():
        assert len(texts) == len(LANGUAGES) and all(text.strip() == text and text for text in texts), key
        assert len({tuple(sorted(re.findall(r"\{\w+\}", text))) for text in texts}) == 1, key
    assert f'LANGUAGES = {json.dumps(list(LANGUAGES))}' in code
    # Keys are written whole, or built from a prefix (`state_${...}`) or a count (`days` with _one and _other).
    prefixes = set(re.findall(r"`(\w+_)\$\{", code)) | {f"{kind}_" for kind in re.findall(r'reason\("(\w+)"', code)}
    for key in strings:
        base = re.sub(r"_(?:one|other|note)$", "", key)
        assert re.search(rf"\b{base}\b", code) or any(key.startswith(prefix) for prefix in prefixes), f"{key} is not used"


def test_live_and_operation_labels_in_all_languages():
    known = set(_strings()) | set(_answer_strings()) | set(_answer_strings("work.js")) | set(_answer_strings("refresh.js"))
    for script in ("live.js", desk.DELEGATE_SCRIPT):
        entries = _answer_strings(script)
        assert entries and not entries.keys() & known
        for key, translations in entries.items():
            assert len(translations) == len(LANGUAGES) and all(item.strip() for item in translations), key
            assert len({tuple(sorted(re.findall(r"\{\w+\}", item))) for item in translations}) == 1, key
        known.update(entries.keys())


def test_every_reason_of_the_service_has_words() -> None:
    folder = ROOT / "wiki_core/web"
    source = "".join((folder / name).read_text(encoding="utf-8") for name in ("desk_answers.py", "desk_clone.py"))
    codes = set(re.findall(r'GitProblem\(\s*"(\w+)"', source))
    said = {key.partition("_")[2] for key in _answer_strings() if key.startswith(("problem_", "off_"))}
    assert codes == said and len(codes) > 10


def test_only_the_lines_of_the_wiki_are_called_answered() -> None:
    claims = re.compile(r"\b(?:answered|recorded|saved|sent|done|respond[ie]d\w+|contestad\w+|gravad\w+|grabad\w+|guardad\w+|salv[ao]\w*"
                        r"|enviad\w+|registrad\w+|feit[ao]s?|hech[ao]s?)\b", re.IGNORECASE)
    # These name what the wiki has. A copied answer is only copied, and a draft says that the wiki does not have it.
    assert {key for key, texts in _strings().items() for text in texts if claims.search(text)} == {"answered", "record_answered", "draftKept"}


def test_the_example_of_the_work_is_what_a_reading_gives() -> None:
    guide = (ROOT / "docs/references/guides/work.md").read_text(encoding="utf-8")
    promised = json.loads(re.search(r'^```json\n(\{"schema": "work\.v1".*?)^```', guide, re.MULTILINE | re.DOTALL)[1])
    example = desk.file_reader(EXAMPLE_WORK, "work.v1")()
    assert example.keys() == promised.keys()
    for name in ("readers", "projects", "needs_you", "done_today", "next", "under_way"):
        assert {frozenset(row) for row in example[name]} == {frozenset(promised[name][0])}, name
    for name in ("asked", "tasks"):
        assert {frozenset(row) for project in example["projects"] for row in project[name]} == {frozenset(promised["projects"][0][name][0])}, name
    codes = {item["code"] for item in desk.file_reader(EXAMPLE)()["items"]}
    assert {row["code"] for row in example["needs_you"] if row["code"]} <= codes
    assert example["needs_you_counts"] == {"blocking": sum(row["blocking"] for row in example["needs_you"]),
                                           "other": sum(not row["blocking"] for row in example["needs_you"])}


def test_the_example_shows_every_case() -> None:
    example = desk.file_reader(EXAMPLE)()
    items = {item["code"]: item for item in example["items"]}
    away = {*example["snoozed"], *example["answered"]}
    waiting = [code for code in items if code not in {*example["with_others"], *away}
               or items[code]["due"]["bucket"] in ("overdue", "today") and code not in away]
    counts = example["counts"]
    assert len(items) == len(example["items"]) == 27
    assert counts["open"] == len(waiting) and counts["front"] == len(example["front"]) == 7
    assert counts["incomplete"] == sum(not items[code]["complete"] for code in waiting)
    assert counts["snoozed"] == len(example["snoozed"]) and counts["waiting_on_others"] == len(example["with_others"])
    assert counts["answered"] == len(example["answered"]) and counts["to_handle"] == len(example["to_handle"])
    # An answer that waits, one that put the item off past its date, and an item that is back with what was done.
    assert example["to_handle"] == ["museum-visit"] and [items[code]["after_due"] for code in example["answered"]] == [False, True]
    assert [row["kind"] for row in items["photo-rights"]["history"]] == ["answered", "handled"] and "photo-rights" in example["front"]
    assert counts["work"] == len(example["work"]) and set(example["undated"]) <= set(items)
    assert {item["due"]["bucket"] for item in items.values()} == {"overdue", "today", "tomorrow", "week", "later", "undated"}
    assert {answer["asks"] for item in items.values() for answer in item["answers"]} == {None, "date", "time", "text"}
    assert any(len(item["question"]) > 130 for item in items.values()) and any(len(item["links"]) > 8 for item in items.values())
    assert any(not item["answers"] for item in items.values()) and any(len(item["text"]) > 1500 for item in items.values())
    for item in items.values():
        parts = {"question", "why", "recommendation", "answers"}
        assert item["complete"] == (not item["missing"]) and set(item["missing"]) <= parts, item["code"]
    assert {source["last_read"] is None for source in example["sources"]} == {True, False}
    assert example["resolved"] and example["warnings"]


# --- with the real reader of the day ------------------------------------------

REAL_WIKI = {
    "wiki.config.yaml": """
repo_id: example
owner_label: Dana Vega
contexts: home,studio
default_context: home
paths:
  memory_root: memories
today: {"timezone": "America/Bogota", "lists": ["memories/home/requests.md"]}
""",
    "memories/home/requests.md": """
---
page_type: context_note
context: home
updated_at: 2026-03-18
---

## Waiting

- **Wednesday, 2026-03-18, 17:40 · Paid plan.** It renews by itself, see [prices](https://example.org/prices). [Resolve](https://example.org/plan) · [Verify](sources/mail.md) · `paid-plan`, since 2026-03-10
  - **Answered:** «ask for the price first» (2026-03-17, 18:05, on the desk)
  - **Handled:** The price goes up. (2026-03-17, 19:40, [prices](https://example.org/prices))
  - **Question:** Keep the paid plan or go back to the free one?
  - **Why now:** It renews at that time for $40.
  - **Already checked:** 3 of 12 months used. (2026-03-18, 09:10, [usage](https://example.org/usage))
  - **I would:** cancel, and export the files first.
  - **Answers:**
    - **Cancel.** I export the files.
    - **Decide later.** Comes back on the day you pick. (asks: date)
- **Colour of the kitchen.** It has no code, and the reader says so.

## Closed

| Code | Item | Closed | Evidence |
|---|---|---|---|
| `lease` | Send the lease | 2026-03-17 | [Receipt](sources/mail.md) |
""",
    "memories/home/sources/mail.md": """
---
page_type: source
page_id: source-mail
title: Mail
platform: gmail
last_ingested_at: 2026-03-17
---
""",
    "memories/studio/actions/kiln.md": """
---
page_type: action
page_id: action-kiln
title: Repair the kiln
action_state: in_progress
owner_kind: agent
owner_ref: agent-studio
next_action: Order the part
context: studio
updated_at: 2026-03-17
---
""",
    "memories/studio/actions/permit.md": """
---
page_type: action
page_id: action-permit
title: Ask for the permit
action_state: waiting_human
owner_kind: human
owner_ref: person-dana
context: studio
updated_at: 2026-03-17
---
""",
}


def _fields(value: Any, name: str = "") -> set[str]:
    """The names of all the fields, such as ``.items[].due.bucket``."""
    if isinstance(value, dict):
        return {f"{name}.{key}" for key in value}.union(*(_fields(child, f"{name}.{key}") for key, child in value.items()))
    return set().union(*(_fields(child, f"{name}[]") for child in value)) if isinstance(value, list) else set()


@pytest.fixture
def real_wiki(tmp_path: Path) -> Path:
    for path, text in REAL_WIKI.items():
        target = tmp_path / "wiki" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text.lstrip("\n"), encoding="utf-8")
    return tmp_path / "wiki"


def test_the_example_has_the_fields_that_the_reader_of_the_day_writes(real_wiki: Path) -> None:
    day = build_today(real_wiki, now=datetime.datetime(2026, 3, 18, 7))
    # The frozen file also exercises clients with data from before the optional project fields.
    extra = {".areas", ".project_catalog"}
    extra.update(f".project_catalog[].{key}"
                 for key in ("id", "name", "area", "short", "color", "figure"))
    extra.update(f".{name}[].{key}" for name in ("items", "work", "sources", "resolved") for key in ("project", "project_id"))
    extra.update(f".counts.{key}" for key in ("today", "tomorrow", "week", "later", "no_date", "total"))
    assert _fields(desk.file_reader(EXAMPLE)()) | extra == _fields(day)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=Example", "-c", "user.email=example@example.org", "-c", "commit.gpgSign=false",
                           *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repository(real_wiki: Path) -> Path:
    _git(real_wiki, "init", "--quiet", "--initial-branch=main")
    _git(real_wiki, "remote", "add", "origin", "https://github.com/example/wiki.git")
    _git(real_wiki, "add", ".")
    _git(real_wiki, "commit", "--quiet", "--message", "first")
    return real_wiki


def test_the_files_of_the_folder_or_the_pages_of_a_revision(repository: Path) -> None:
    def codes(read: desk.Reader) -> set[str]:
        return {item["code"] for item in read()["items"]}

    requests = repository / "memories/home/requests.md"
    approved = requests.read_text(encoding="utf-8")
    requests.write_text(approved.replace("`paid-plan`", "`another-plan`"), encoding="utf-8")
    with RevisionFolder(repository, "main") as revision:
        read = desk.wiki_reader(repository, revision)
        assert "paid-plan" in codes(read) and "another-plan" in codes(desk.wiki_reader(repository))
        # A new commit of the branch is in the next reading, without starting the service again.
        _git(repository, "commit", "--quiet", "--all", "--message", "second")
        assert "another-plan" in codes(read) and read()["content"]["commit"] == _git(repository, "rev-parse", "--short", "main")


def test_the_list_of_a_revision_is_about_the_repository(repository: Path) -> None:
    (repository / "memories/home/requests.md").write_text("---\npage_type: context_note\n---\n", encoding="utf-8")
    with RevisionFolder(repository, "main") as revision, _serving(desk.wiki_reader(repository, revision)) as server:
        reply = _ask(server, "/today.json")
        folder = str(revision.path)
    day = json.loads(reply.body)
    assert reply.status == 200 and {"paid-plan", "action-permit"} <= {item["code"] for item in day["items"]}
    assert day["content"]["commit"] == _git(repository, "rev-parse", "--short", "main")
    assert day["items"][0]["page"]["url"].startswith("https://github.com/example/wiki/blob/main/memories/home/requests.md")
    assert folder.encode() not in reply.body


@pytest.mark.parametrize("ref", ["origin/main", ""])
def test_a_revision_that_does_not_exist_stops_the_start(repository: Path, ref: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert desk.main(["--root", str(repository), "--ref", ref, "--port", "1"]) == 2
    assert capsys.readouterr().err.startswith("ERROR: ")


def test_the_desk_and_the_command_show_the_same_list(repository: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from scripts import wiki_today

    target = tmp_path / "desk.html"
    assert desk.main(["--root", str(repository), "--ref", "main", "--export", str(target)]) == 0
    capsys.readouterr()
    shown = _parts(target.read_text(encoding="utf-8"))[0]
    assert wiki_today.main(["--root", str(repository), "--ref", "main", "--now", shown["now"], "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == shown


@pytest.mark.parametrize("field", ["lines", "outside", "with"])
def test_review_saved_refresh_rejects_bad_ids(tmp_path, field):
    path = tmp_path / "refresh.json"
    bad = [{"id": "Mail Folder"}]
    path.write_text(json.dumps({"schema_version": desk.REFRESH_SCHEMA,
                                **({"lines": [{"id": "ok", "with": bad}]} if field == "with" else {field: bad})}))
    with pytest.raises(desk.DeskError):
        desk.file_reader(path, desk.REFRESH_SCHEMA)()


def test_review_button_rejects_invalid_source_ids():
    import shutil

    if not shutil.which("node"):
        pytest.skip("requires Node")
    source = (desk.APP / "refresh.js").read_text()
    one = next(line for line in source.splitlines() if "const one = id =>" in line)
    code = 'const R = {data:{request:{one:{text:"--only {source}",link:"{source}"}}}};' + one
    script = r"""
    for (const bad of ['Mail Folder', 'mail\n', '-arg', 'a&b', 'a'.repeat(122), null])
      if (one(bad)) throw Error('accepted invalid id');
    if (one('source-mail').text !== '--only source-mail') throw Error('rejected a valid id');
    """
    subprocess.run(["node", "-e", code + script], check=True)


def test_round_two_config_travels_with_revision(repository, monkeypatch):
    from wiki_core import work
    from wiki_core.work_agents import Thread, Agents, Question

    cfg = repository / "wiki.config.yaml"
    original = cfg.read_text()
    calls = []
    def agents(*args):
        calls.append(True)
        return Agents([Thread("garden", "Garden", questions=[Question("Choose?", "", None)])])
    monkeypatch.setitem(work.AGENT_READERS, "t3-code", agents)
    with RevisionFolder(repository, "main") as rev:
        reader = None
        for key, mode in (("red", "t3-code"), ("blue", "t3-code"), ("green", "off")):
            cfg.write_text(original + f"\nwork:\n  agents: {mode}\n  proposals: off\n  projects: [{{id: {key}, conversations: [garden]}}]\n")
            _git(repository, "commit", "-qam", key)
            reader = reader or work.wiki_work(repository, rev, desk.wiki_reader(repository, rev), desk.WorkService)
            before = len(calls)
            reader.list_of_the_day()
            if mode != "off":
                reader._agents.get(5, fresh=True)
            day = reader.list_of_the_day()
            data = reader.read()
            assert day["project_catalog"] == data["project_catalog"]
            if mode == "off":
                assert len(calls) == before and data["projects"] == []
            else:
                assert data["projects"][0]["project_id"] == key
                assert next(r for r in day["needs_you"] if r["project"])["project_id"] == key
