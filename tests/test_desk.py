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
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from wiki_core.revision_folder import RevisionError, RevisionFolder
from wiki_core.web import desk

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = desk.APP / "example" / "today.json"
SCRIPTS = ("strings.js", "text.js", "figures.js", "desk.js")
LANGUAGES = ("en", "es", "pt")


@contextlib.contextmanager
def _serving(read: desk.Reader) -> Iterator[desk.DeskServer]:
    with desk.DeskServer(read, port=0) as server:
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


def test_it_listens_on_this_computer_only(server: desk.DeskServer) -> None:
    assert server.socket.getsockname()[0] == "127.0.0.1"
    done = subprocess.run([sys.executable, str(ROOT / "scripts/wiki_desk.py"), "--host", "0.0.0.0"], capture_output=True, text=True)
    assert done.returncode == 2 and "unrecognized arguments: --host" in done.stderr


@pytest.mark.parametrize(("path", "kind"), [("/", "text/html"), ("/index.html", "text/html"), ("/desk.css", "text/css"),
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
                                     ("--data", str(EXAMPLE), "--ref", "main"), ("--root", "missing")])
def test_a_wrong_option_stops_before_listening(options: tuple[str, ...], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        desk.main(list(options))
    assert stopped.value.code == 2 and "error:" in capsys.readouterr().err


# --- the wiki and its revisions -----------------------------------------------


def _wiki(root: Path) -> Path:
    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "user.name=Example", "-c", "user.email=example@example.org", "-c", "commit.gpgSign=false",
                        *args], cwd=root, check=True, capture_output=True)

    root.mkdir()
    git("init", "--quiet", "--initial-branch=main")
    (root / "wiki.config.yaml").write_text("repo_id: example\n", encoding="utf-8")
    (root / "memories").mkdir()
    (root / "memories/index.md").write_text("approved\n", encoding="utf-8")
    git("add", ".")
    git("commit", "--quiet", "--message", "first")
    git("switch", "--quiet", "--create", "draft")
    (root / "memories/index.md").write_text("draft\n", encoding="utf-8")
    git("commit", "--quiet", "--all", "--message", "second")
    return root


def _fake_builder(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, str]]:
    """Stand in for the reader of the day, which has its own tests."""
    asked: list[tuple[Path, str]] = []

    def repository_facts(root: Path, ref: str = "HEAD") -> str:
        asked.append((root, ref))
        return ref

    def build_today(root: Path, *, repository: str = "") -> dict[str, Any]:
        text = (root / "memories/index.md").read_text(encoding="utf-8").strip()
        return {"schema_version": "wiki_today.v1", "items": [{"code": text}], "content": {"commit": repository}}

    monkeypatch.setitem(sys.modules, "wiki_core.today", SimpleNamespace(build_today=build_today, repository_facts=repository_facts))
    return asked


def test_the_files_of_the_folder_or_the_pages_of_a_revision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked, root = _fake_builder(monkeypatch), _wiki(tmp_path / "wiki")
    (root / "memories/index.md").write_text("not committed\n", encoding="utf-8")
    assert desk.wiki_reader(root)()["items"] == [{"code": "not committed"}]
    with RevisionFolder(root, "main") as revision:
        read = desk.wiki_reader(root, revision)
        first = read(), revision.commit
        subprocess.run(["git", "branch", "--force", "main", "draft"], cwd=root, check=True, capture_output=True)
        second = read(), revision.commit
    assert [(day["items"], day["content"]["commit"]) for day, _ in (first, second)] == [
        ([{"code": "approved"}], first[1]), ([{"code": "draft"}], second[1]),
    ]
    assert asked == [(root, first[1]), (root, second[1])]  # about the repository, and not about the private folder
    assert (root / "memories/index.md").read_text(encoding="utf-8") == "not committed\n"


def test_a_revision_that_does_not_exist_stops_the_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_builder(monkeypatch)
    root = _wiki(tmp_path / "wiki")
    with RevisionFolder(root, "origin/main") as revision, pytest.raises(RevisionError, match="origin/main is not a revision"):
        desk.wiki_reader(root, revision)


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
    assert style == [(desk.APP / "desk.css").read_text(encoding="utf-8")]
    assert not re.search(r"<(?:script|link|img|iframe)[^>]*(?:src|href)=\"(?!data:,)", page.replace(scripts[-1], "").replace(scripts[1], ""))
    # The policy names each script and the style by its content, so nothing that came with the data can run.
    for part in (*scripts, *style):
        assert "sha256-" + base64.b64encode(hashlib.sha256(part.encode()).digest()).decode() in policy
    assert policy.count("sha256-") == 5 and "'self'" not in policy and "unsafe" not in policy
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


def test_the_page_is_small_and_loads_only_its_own_files() -> None:
    names = ("index.html", "desk.css", *SCRIPTS)
    assert sum((desk.APP / name).stat().st_size for name in names) < 100_000
    index = (desk.APP / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'<script src="([^"]+)" defer></script>', index) == list(SCRIPTS)
    assert not re.search(r"<style|<script(?! src=)|\son\w+=|\sstyle=", index)
    for name in names:
        text = (desk.APP / name).read_text(encoding="utf-8")
        assert not re.search(r"@import|url\(|(?<!https\?:)//(?:[\w-]+\.)+\w{2,}", text), name
        assert not re.search(r"\beval\(|new Function|\.write\(", text), name


def test_every_text_exists_in_the_three_languages_and_is_used() -> None:
    strings = _strings()
    code = "".join((desk.APP / name).read_text(encoding="utf-8") for name in ("text.js", "desk.js"))
    for key, texts in strings.items():
        assert len(texts) == len(LANGUAGES) and all(text.strip() == text and text for text in texts), key
        assert len({tuple(sorted(re.findall(r"\{\w+\}", text))) for text in texts}) == 1, key
    assert f'LANGUAGES = {json.dumps(list(LANGUAGES))}' in code
    # Keys are written whole, or built from a prefix (`state_${...}`) or a count (`days` with _one and _other).
    prefixes = set(re.findall(r"`(\w+_)\$\{", code))
    for key in strings:
        base = re.sub(r"_(?:one|other|note)$", "", key)
        assert re.search(rf"\b{base}\b", code) or any(key.startswith(prefix) for prefix in prefixes), f"{key} is not used"


def test_no_text_says_that_something_was_answered_or_recorded() -> None:
    claims = re.compile(r"\b(?:answered|recorded|saved|sent|done|respond[ie]d\w+|contestad\w+|gravad\w+|grabad\w+|guardad\w+|salv[ao]\w*"
                        r"|enviad\w+|registrad\w+|feit[ao]s?|hech[ao]s?)\b", re.IGNORECASE)
    assert {key: text for key, texts in _strings().items() for text in texts if claims.search(text)} == {}


def test_the_example_shows_every_case() -> None:
    example = desk.file_reader(EXAMPLE)()
    items = {item["code"]: item for item in example["items"]}
    waiting = [code for code in items if code not in {*example["with_others"], *example["snoozed"]}
               or items[code]["due"]["bucket"] in ("overdue", "today") and code not in example["snoozed"]]
    counts = example["counts"]
    assert len(items) == len(example["items"]) == 25
    assert counts["open"] == len(waiting) and counts["front"] == len(example["front"]) == 7
    assert counts["incomplete"] == sum(not items[code]["complete"] for code in waiting)
    assert counts["snoozed"] == len(example["snoozed"]) and counts["waiting_on_others"] == len(example["with_others"])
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
    pytest.importorskip("wiki_core.today")
    for path, text in REAL_WIKI.items():
        target = tmp_path / "wiki" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text.lstrip("\n"), encoding="utf-8")
    return tmp_path / "wiki"


def test_the_example_has_the_fields_that_the_reader_of_the_day_writes(real_wiki: Path) -> None:
    from wiki_core.today import build_today

    day = build_today(real_wiki, now=datetime.datetime(2026, 3, 18, 7))
    assert _fields(desk.file_reader(EXAMPLE)()) == _fields(day)


def test_the_list_of_a_revision_is_about_the_repository(real_wiki: Path) -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=Example", "-c", "user.email=example@example.org", "-c", "commit.gpgSign=false",
                               *args], cwd=real_wiki, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "--quiet", "--initial-branch=main")
    git("remote", "add", "origin", "https://github.com/example/wiki.git")
    git("add", ".")
    git("commit", "--quiet", "--message", "first")
    (real_wiki / "memories/home/requests.md").write_text("---\npage_type: context_note\n---\n", encoding="utf-8")
    with RevisionFolder(real_wiki, "main") as revision, _serving(desk.wiki_reader(real_wiki, revision)) as server:
        reply = _ask(server, "/today.json")
        folder = str(revision.path)
    day = json.loads(reply.body)
    assert reply.status == 200 and {"paid-plan", "action-permit"} <= {item["code"] for item in day["items"]}
    assert day["content"]["commit"] == git("rev-parse", "--short", "main")
    assert day["items"][0]["page"]["url"].startswith("https://github.com/example/wiki/blob/main/memories/home/requests.md")
    assert folder.encode() not in reply.body
