"""Serve the desk: a local page with what waits for the owner.

The page is in ``apps/wiki-desk`` and shows one ``wiki_today.v1`` payload. The
service rechecks the folder or Git revision on every request. It listens on this computer only and answers GET for a fixed list of
addresses. ``/work.json`` has the ``work.v1`` payload of :mod:`wiki_core.work`, with
what the agents of this computer are doing, and the Work page shows it when the wiki
has ``work.agents`` on. ``--export`` puts the page and the payload in one file that opens
without the service. It writes nothing, unless ``today.answers`` is on in the
wiki: then the page may also send answers, which :mod:`wiki_core.web.desk_answers`
puts in the approved branch. Opting into work.agent_replies also allows the owner
to send a message to the local conversation. See docs/references/guides/desk.md.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import errno
import hashlib
import http.client
import json
import os
import re
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from collections.abc import Callable
from contextlib import nullcontext, suppress
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from wiki_core import __version__
from wiki_core.command_names import runs_here
from wiki_core.config import load_config
from wiki_core.refresh import SCHEMA as REFRESH_SCHEMA, Status
from wiki_core.revision_folder import RevisionFolder
from wiki_core.source_lifecycle import valid_source_id
from wiki_core.today import TodayPayload, build_today, owner_zone, repository_facts
from wiki_core.today_dates import in_zone
from wiki_core.web.desk_answers import SCHEMA as ANSWERS_SCHEMA, Answers, Refused
from wiki_core.web.desk_clone import GitProblem
from wiki_core.web.desk_delegate import HOSTS, Delegate
from wiki_core.web.desk_replies import Replies
from wiki_core.web.desk_state import Sessions, private_folder, state_folder, write_private
from wiki_core.work import WORK_SCHEMA_VERSION, wiki_work
from wiki_core.work_service import WorkService

APP = Path(__file__).resolve().parents[2] / "apps" / "wiki-desk"
DEFAULT_PORT = 8766
# Every address of the service, besides the payload. Nothing else is looked up on the disk.
PAGES = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/desk.css": ("desk.css", "text/css"),
    "/projects.css": ("projects.css", "text/css"),
    **{f"/{name}": (name, "text/javascript") for name in ("strings.js", "text.js", "figures.js", "projects.js", "desk.js", "native.js")},
}
PAYLOAD = "/today.json"
REFRESH = "/refresh.json"  # what is known of each source, and of the round that reads them
WORK = "/work.json"  # only for a wiki, because a ready list says nothing about this computer
# The Work page: its style and its script, for a wiki that says which program has its agents.
WORK_PAGES = {"/work.css": ("work.css", "text/css"), "/work.js": ("work.js", "text/javascript")}
# The button that asks an agent to read the sources again, for a wiki with at least one source that says who reads it.
REFRESH_PAGES = {"/refresh.css": ("refresh.css", "text/css"), "/refresh.js": ("refresh.js", "text/javascript")}
FIRST_LOOK_SECONDS = 3  # how long the first page waits to know it
LAST_LOOK_SECONDS = 10  # how long the service waits, when it ends, for a reading that is on its way
REFRESH_CHECK_SECONDS = 300  # how long the page keeps knowing that some source says who reads it, because to know it reads them all
# Only when the wiki has answers on. The key of the session goes in a header, because a cookie is sent to every port.
ANSWERS = "/answers.json"
ANSWERS_SCRIPT = "answers.js"
REPLIES_SCRIPT = "replies.js"
DELEGATE_SCRIPT = "delegate.js"
SESSION_HEADER = "X-Desk-Session"
OPEN_SECONDS = 45  # how long the page with the code stays on the disk, when no browser takes it: less than the code lasts
BODY_LIMIT = 8192
# A page of another site can point its own name at this computer, but it cannot change the Host it sends.
HOST_RE = re.compile(r"(?:127\.0\.0\.1|localhost)(?::\d{1,5})?", re.IGNORECASE)
POLICY = "default-src 'none'; img-src data:; base-uri 'none'; form-action 'none'"
HEADERS = {
    "Content-Security-Policy": f"{POLICY}; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
Reader = Callable[[], dict[str, Any]]


class DeskError(ValueError):
    """The desk cannot start or cannot show this content."""


# --- where the payload comes from ---------------------------------------------


def desk_mark(root: Path, name: str) -> bytes:
    """Read optional artwork once from the local installation, never from a requested URL."""
    if not name:
        return b""
    from wiki_core.web.desk_mac import checked

    try:
        path = checked(root / name)
        if path.is_file():
            with path.open("rb") as source:
                png = source.read(32769)
            if len(png) <= 32768 and png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
                return b"data:image/png;base64," + base64.b64encode(png)
    except (OSError, ValueError):
        pass
    return b""


def file_reader(path: Path, schema: str = "wiki_today.v1") -> Reader:
    """Read a ready payload, such as the example of the kit."""

    def read() -> dict[str, Any]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        name = str(payload.get("schema_version", payload.get("schema"))) if isinstance(payload, dict) else ""
        if not re.match(rf"{re.escape(schema)}\b", name):
            raise DeskError(f"{path.name} is not a {schema} file")
        if schema == REFRESH_SCHEMA:
            for group in ("lines", "outside"):
                rows = payload.get(group, [])
                if not isinstance(rows, list) or not all(_safe_source(row) for row in rows):
                    raise DeskError(f"{path.name}: invalid refresh source id in {group}")
        return payload

    return read


def _safe_source(row: Any) -> bool:
    return (isinstance(row, dict) and valid_source_id(row.get("id")) and isinstance(row.get("with", []), list)
            and all(isinstance(child, dict) and valid_source_id(child.get("id")) for child in row.get("with", [])))


def wiki_reader(root: Path, revision: RevisionFolder | None = None, lock: threading.Lock | None = None) -> Reader:
    """Read the files in ``root`` or the pages of one revision of its repository."""
    if revision is None:
        return lambda: build_today(root)
    revision.refresh()  # a wrong name stops here, and the first request does not wait for the pages
    lock = lock or threading.Lock()

    # A read-only revision has no pending local answers. Recheck Git on every
    # request, and rebuild when the pages, addresses or deadline minute change.
    last = payload = None

    def read() -> dict[str, Any]:
        nonlocal last, payload
        with lock:
            folder = revision.refresh()
            facts = repository_facts(revision.root, revision.commit)
            config = load_config(folder)
            now = in_zone(dt.datetime.now(dt.timezone.utc), owner_zone(config.today["timezone"]))
            version = revision.commit, facts, now.replace(second=0, microsecond=0)
            if last != version:
                payload = build_today(folder, config=config, repository=facts, now=now)
                last = version
            return TodayPayload({**payload, "now": now.isoformat(timespec="seconds")}, config)

    return read


def refresh_reader(root: Path, revision: RevisionFolder | None, lock: threading.Lock,
                   answers: Answers | GitProblem | None = None) -> Reader:
    """What is known of each source, from the pages of the list. Whoever reads a revision holds the lock of it."""
    status = Status(root)
    if isinstance(answers, Answers):
        return lambda: answers.look(lambda pages, facts: status.read(pages, facts=facts))

    def read() -> dict[str, Any]:
        with lock:
            return status.read(revision)

    return read


# --- one file with everything inside ------------------------------------------


def export_page(payload: dict[str, Any], app: Path = APP) -> str:
    """The page with its style, scripts and payload inside. It loads nothing else."""
    hashes: dict[str, list[str]] = {"script": [], "style": []}

    def inside(tag: str, name: str) -> str:
        text = (app / name).read_text(encoding="utf-8")
        if re.search(rf"</{tag}|<!--", text, re.IGNORECASE):
            raise DeskError(f"{name} cannot be put inside a page")
        hashes[tag].append("'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'")
        return f"<{tag}>{text}</{tag}>"

    script = re.compile(r'<script src="([\w-]+\.js)" defer></script>\n')
    page = (app / "index.html").read_text(encoding="utf-8")
    scripts = "".join(inside("script", name) for name in script.findall(page))
    page = re.sub(r'<link rel="stylesheet" href="([\w-]+\.css)">', lambda link: inside("style", link[1]), script.sub("", page))
    # "<" never appears in the data, so no text of the wiki can close the element.
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    policy = POLICY + "".join(f"; {tag}-src {' '.join(found)}" for tag, found in hashes.items())
    head, charset, rest = page.partition('<meta charset="utf-8">\n')
    body, end, tail = rest.rpartition("</body>")
    return "".join((
        head, charset, f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n', body,
        f'<script type="application/json" id="today-data">{data}</script>\n', scripts, "\n", end, tail,
    ))


# --- the service --------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    server: DeskServer
    server_version, sys_version = "wiki-desk", ""
    timeout = 30

    def parse_request(self) -> bool:
        """Refuse another host and every method that the service does not have before looking at the address."""
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or not HOST_RE.fullmatch(hosts[0].strip()):
            self.refuse(HTTPStatus.FORBIDDEN, "this service answers only on this computer")
        elif self.command != "GET" and self.server.answers is None:
            self.refuse(HTTPStatus.METHOD_NOT_ALLOWED, "this service only reads", Allow="GET")
        elif self.command not in ("GET", "POST"):
            self.refuse(HTTPStatus.METHOD_NOT_ALLOWED, "this service has no such method", Allow="GET, POST")
        else:
            return True
        return False

    def do_GET(self) -> None:
        address = self.path.partition("?")[0]
        if address == PAYLOAD:
            self.payload(self.server.read)
        elif address == REFRESH and self.server.refresh is not None:
            self.payload(self.server.refresh)
        elif address == WORK and self.server.work is not None:
            self.payload(self.server.work)
        elif self.path == "/answers.json?identity" and self.server.repo_id:
            self.payload(lambda: {"repo_id": self.server.repo_id})
        elif address == ANSWERS and self.server.answers is not None:
            self.payload(self.answers)
        elif address == ANSWERS and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", self.server.repo_id):
            # Answers are off. A broken list must not prevent the window from recognizing
            # its service and showing the page's explanation. Only a safe ID goes in a header.
            self.refuse(HTTPStatus.NOT_FOUND, "there is nothing at this address", **{"X-Desk-Repo": self.server.repo_id})
        elif address in self.server.pages or address in REFRESH_PAGES and self.server.refreshes():
            name, kind = self.server.pages.get(address) or REFRESH_PAGES[address]
            native = "WikiVivaDesk/" in self.headers.get("User-Agent", "")
            self.reply(HTTPStatus.OK, self.server.page(name, native=native), kind)
        else:
            self.refuse(HTTPStatus.NOT_FOUND, "there is nothing at this address")

    def payload(self, read: Reader) -> None:
        # The browser says when another site asks. Without the header, it is not a browser or it is an old one.
        if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            return self.refuse(HTTPStatus.FORBIDDEN, "the list is only for the desk")
        try:
            body = json.dumps(read(), ensure_ascii=False).encode()
        except Refused as why:
            return self.refuse(HTTPStatus(why.status), str(why), code=why.code)
        except Exception as error:  # the page says what happened, and the service goes on
            if not isinstance(error, (OSError, ValueError)):
                traceback.print_exc()
            return self.refuse(HTTPStatus.SERVICE_UNAVAILABLE, str(error) or type(error).__name__)
        self.reply(HTTPStatus.OK, body, "application/json")

    # -- answers, when the wiki has them on --------------------------------------

    def answers(self) -> dict[str, Any]:
        """What the page has to know: whether it may answer, and where each answer is."""
        answers = self.server.answers
        facts = {"schema_version": ANSWERS_SCHEMA, "repo_id": self.server.repo_id,
                 "how_to_read": runs_here("wiki today --answers --ref origin/main")}
        if isinstance(answers, GitProblem):
            return {**facts, "read_only": {"code": answers.code, "message": str(answers)}, "session": False,
                    "commit": None, "list": None, "waiting": 0, "problem": None, "answers": []}
        return {**facts, "read_only": None, "session": answers.sessions.valid(self.headers.get(SESSION_HEADER, "")), **answers.status()}

    def do_POST(self) -> None:
        self.payload(self.post)

    def post(self) -> dict[str, Any]:
        request, address, answers = self.body(), self.path.partition("?")[0], self.server.answers
        if isinstance(answers, GitProblem):
            raise Refused(409, "read_only", str(answers))
        if address == "/session":
            key = answers.sessions.enter(str(request.get("code") or ""))
            if key is None:
                raise Refused(403, "wrong_code", "this code is wrong, old or already used: open the desk again")
            return {"session": key}
        if not answers.sessions.valid(self.headers.get(SESSION_HEADER, "")):
            raise Refused(401, "no_session", runs_here("open the desk with `wiki desk --open` to answer"))
        if address == "/delegate" and self.server.delegate is not None:
            return self.server.delegate.request(request)
        if address == "/reply" and self.server.replies is not None:
            delivery = self.server.replies.send(request)
            return {"repo_id": self.server.repo_id, "delivery": delivery}
        if address == "/answers":
            answers.add(request)
        elif address == "/answers/undo":
            answers.undo(request)
        elif address == "/answers/retry":
            answers.retry()
        else:
            raise Refused(404, "bad_request", "there is nothing at this address")
        return self.answers()

    def body(self) -> dict[str, Any]:
        """The JSON of the page itself. Another page, another port and a form are refused."""
        length = self.headers.get("Content-Length") or ""
        if not length.isdigit():
            raise Refused(411, "bad_request", "the request does not say its size")
        body = self.rfile.read(min(int(length), 8 * BODY_LIMIT))  # read before any refusal, or the browser does not see it
        host = self.headers["Host"].strip().lower()
        if host not in {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")} \
                or self.headers.get_all("Origin") != [f"http://{host}"]:
            raise Refused(403, "other_site", "answers are only for the desk")
        if len(body) > BODY_LIMIT:
            raise Refused(413, "too_long", f"a request has up to {BODY_LIMIT} bytes")
        if self.headers.get_content_type() != "application/json":
            raise Refused(415, "bad_request", "the request has to be JSON")
        try:
            request = json.loads(body)
        except ValueError:
            request = None
        if not isinstance(request, dict):
            raise Refused(400, "bad_request", "the request is not a JSON object")
        return request

    def refuse(self, status: HTTPStatus, message: str, code: str = "", **headers: str) -> None:
        error = {"message": message, **({"code": code} if code else {})}
        self.reply(status, json.dumps({"error": error}).encode(), "application/json", headers)

    def reply(self, status: HTTPStatus, body: bytes, kind: str, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        facts = {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body))}
        for name, value in {**HEADERS, **facts, **(headers or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """No list of what was opened, and when, is kept."""


class DeskServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, read: Reader, port: int = DEFAULT_PORT, app: Path = APP,
                 answers: Answers | GitProblem | None = None, repo_id: str = "", refresh: Reader | None = None,
                 work: Reader | None = None, work_page: bool = False, mark: bytes = b"", replies: Replies | None = None,
                 delegate: Delegate | None = None) -> None:
        """``answers`` is ``None`` when the wiki has them off, and the reason when they are on and cannot work.

        ``refresh`` reads what is known of the sources, ``work`` what is happening, and ``work_page`` shows the latter in
        a page of its own.
        """
        self.read, self.app, self.answers, self.repo_id = read, app, answers, repo_id
        self.refresh, self.work = refresh, work
        self.replies = replies if isinstance(answers, Answers) else None
        self.delegate = delegate if isinstance(answers, Answers) else None
        self._refreshes: tuple[bool, float] | None = None
        self._closed = False
        self._looking, self._look_again = threading.Lock(), threading.Thread()
        self.mark = mark
        self.pages = dict(PAGES)
        self.pages["/live.js"] = ("live.js", "text/javascript")
        self.pages["/live.css"] = ("live.css", "text/css")
        if answers is not None and (app / ANSWERS_SCRIPT).is_file():
            self.pages[f"/{ANSWERS_SCRIPT}"] = (ANSWERS_SCRIPT, "text/javascript")
            if (app / "answers.css").is_file():
                self.pages["/answers.css"] = ("answers.css", "text/css")
        if self.replies is not None:
            self.read = self.replies.read
            self.pages[f"/{REPLIES_SCRIPT}"] = (REPLIES_SCRIPT, "text/javascript")
        if self.delegate is not None:
            self.pages[f"/{DELEGATE_SCRIPT}"] = (DELEGATE_SCRIPT, "text/javascript")
            self.pages["/delegate.css"] = ("delegate.css", "text/css")
        if work is not None and work_page:
            self.pages.update(WORK_PAGES)
        try:
            super().__init__(("127.0.0.1", port), Handler)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            raise DeskError(f"port {port} is in use; choose another one with --port") from None

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # HTTPServer would also look its own name up in the network
        self.server_name, self.server_port = self.server_address[:2]

    def refreshes(self) -> bool:
        """Whether some source says who reads it, so that the page has a button to ask for a reading."""
        if self.refresh is None or not (self.app / "refresh.js").is_file():
            return False
        with self._looking:  # two pages that open together have one reading
            if self._closed:
                return False
            known = self._refreshes
            if (known is None or time.monotonic() - known[1] > REFRESH_CHECK_SECONDS) and not self._look_again.is_alive():
                # Whoever opens the page does not wait for every source: it has what was known, and the next one what is found now
                self._look_again = threading.Thread(target=self._look, daemon=True)
                self._look_again.start()
            look = self._look_again
        if known is None:
            look.join(FIRST_LOOK_SECONDS)
            alive = look.is_alive()  # A finished thread has already published its result.
            known = self._refreshes
            if known is None:  # nobody knows yet: the button loads, and shows nothing when no source says who reads it
                return alive
        return known[0]

    def server_close(self) -> None:
        with self._looking:
            self._closed = True
        super().server_close()
        if self._look_again.is_alive():  # it reads the private folder of --ref, which is erased next
            self._look_again.join(LAST_LOOK_SECONDS)

    def _look(self) -> None:
        with suppress(Exception):  # without the state of the sources, the page stays as it is, and asks again next time
            self._refreshes = bool(self.refresh().get("lines")), time.monotonic()

    def page(self, name: str, *, native: bool = False) -> bytes:
        """A file of the page. The index asks for the answers, the Work page and the button only when they have something to do."""
        text = (self.app / name).read_bytes()
        if name == "index.html":
            if self.mark:
                text = text.replace(b'href="data:,"', b'href="' + self.mark + b'"')
                text = re.sub(rb'(<div class="brand">\s*)<svg[^>]*>.*?</svg>',
                              rb'\1<img alt="" width="34" height="34" src="' + self.mark + b'">',
                              text, count=1, flags=re.S)
            last, style = b'<script src="desk.js" defer></script>', b'<link rel="stylesheet" href="desk.css">\n'
            if native and (self.app / "native.js").is_file():
                adapter = f'<script src="native.js" data-kit="{__version__}" defer></script>\n'
                text = text.replace(last, adapter.encode() + last)
            for script in ("live.js", ANSWERS_SCRIPT, REPLIES_SCRIPT, "work.js", DELEGATE_SCRIPT):
                if f"/{script}" in self.pages:
                    text = text.replace(last, last.replace(b"desk.js", script.encode()) + b"\n" + last)
            styles = [name for name in ("live", "answers", "work", "refresh", "delegate")
                      if f"/{name}.css" in self.pages or name == "refresh" and self.refreshes()]
            text = text.replace(style, style + b"".join(style.replace(b"desk", name.encode()) for name in styles))
            if "refresh" in styles:  # after desk.js, because it changes some of its functions once they exist
                text = text.replace(last, last + b"\n" + last.replace(b"desk.js", b"refresh.js"))
        return text

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # a closed tab is not an error
            super().handle_error(request, client_address)


def answers_of(root: Path, revision: RevisionFolder | None) -> Answers | GitProblem | None:
    """What records the answers, the reason why nothing can, or ``None`` when the wiki has them off."""
    if not load_config(revision.refresh() if revision else root).today["answers"]:
        return None
    try:
        return Answers(root, revision)
    except GitProblem as why:
        return why


def _browser(url: str, address: str) -> None:
    if sys.platform != "darwin":
        webbrowser.open(url)
        return
    if browser := os.environ.get("BROWSER"):
        for choice in browser.split(os.pathsep):
            with suppress(webbrowser.Error, OSError):
                if choice and webbrowser.get(choice).open(url):
                    return
    else:
        try:
            subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", APP.parent / "wiki-desk-mac/browser.js"],
                           input=url, text=True, capture_output=True, check=True, timeout=30)
            return
        except subprocess.CalledProcessError as error:
            if error.returncode == 77:
                raise DeskError(f"allow browser control in System Settings > Privacy & Security > Automation; "
                                f"open {address} to read") from None
        except (OSError, subprocess.SubprocessError):
            pass
    raise DeskError(f"could not identify or open your browser; open {address} to read, or set BROWSER and try again")


def open_desk(repo_id: str, port: int) -> str:
    """Open the running desk in the browser, with a code that lets it answer. Returns what to tell the person.

    The code goes inside a private page that leads to the desk, because the
    address given to the browser is in the list of processes, for anyone to read.
    """
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.request("GET", ANSWERS)
        reply = connection.getresponse()
        body = reply.read()
        if reply.status != 404:
            found = json.loads(body)
        elif other := reply.getheader("X-Desk-Repo"):
            found = {"repo_id": other, "read_only": {"message": "answers are off in this wiki"}}
        else:  # an older service, or one with a ready file, only says whose it is in the list
            connection.request("GET", PAYLOAD)
            found = {**json.loads(connection.getresponse().read()), "read_only": {"message": "this desk takes no answers"}}
        there = found["repo_id"]
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
        raise DeskError(f"no desk answers on port {port}: start it with {runs_here('`wiki desk --ref origin/main`')}") from error
    finally:
        connection.close()
    address = f"http://127.0.0.1:{port}/"
    if there != repo_id:
        raise DeskError(f"port {port} has the desk of another wiki, {there}: choose another one with --port")
    if found.get("read_only"):
        _browser(address, address)
        return f"Opened {address}, read only: {found['read_only']['message']}."
    sessions = Sessions(private_folder(state_folder(repo_id)))
    code = sessions.new_code()
    with tempfile.TemporaryDirectory(prefix="wiki-desk-") as folder:
        page = Path(folder) / "desk.html"
        write_private(page, '<!doctype html><meta charset="utf-8"><title>Desk</title>\n'
                            f'<meta http-equiv="refresh" content="0;url={address}#{code}">\n')
        last = time.monotonic() + OPEN_SECONDS  # the code is already getting old while the browser opens
        _browser(page.as_uri(), address)
        while (waits := sessions.waits(code)) and time.monotonic() < last:
            time.sleep(0.2)
    if waits:
        raise DeskError("no browser signed in: run the command with --open again")
    return f"Opened {address}. This browser can answer for 90 days, or until {runs_here('`wiki desk --forget`')}."


def _port(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError(f"use a number from 1 to 65535: {text!r}")
    return int(text)


def main(argv: list[str] | None = None, *, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wiki_desk.py",
        description="Open the list of the day as a local page. It listens on 127.0.0.1, and it writes nothing unless "
                    "today.answers is on in the wiki: then the owner can also answer on it.",
    )
    parser.add_argument("--root", type=Path, default=root or Path.cwd(), help="content folder with a wiki.config.yaml")
    parser.add_argument("--ref", metavar="REF", help="Git revision to read instead of the files, such as origin/main")
    parser.add_argument("--data", type=Path, metavar="FILE", help="show a ready wiki_today.v1 file instead of a wiki")
    parser.add_argument("--work", type=Path, metavar="FILE", help="with --data, show also a ready work.v1 file, on the Work page")
    parser.add_argument("--refresh", type=Path, metavar="FILE", help="with --data, show also a ready wiki_refresh.v1 file")
    parser.add_argument("--port", type=_port, default=DEFAULT_PORT, help=f"port of the page (default: {DEFAULT_PORT})")
    does = parser.add_mutually_exclusive_group()
    does.add_argument("--export", type=Path, metavar="FILE", help="write one HTML file with the data inside, and stop")
    does.add_argument("--open", action="store_true", help="open the running desk in the browser, able to answer")
    does.add_argument("--install", action="store_true", help="install the Mac app")
    does.add_argument("--uninstall", action="store_true", help="remove the Mac app and its shortcut")
    parser.add_argument("--shortcut", action="store_true", help="with --install, add a desktop shortcut")
    does.add_argument("--forget", action="store_true", help="end every session: no browser can answer until the next --open")
    args = parser.parse_args(argv)
    if args.shortcut and not args.install:
        parser.error("--shortcut goes with --install")
    if (args.install or args.uninstall) and (args.data or args.ref):
        parser.error("the Mac app uses the wiki and its approved branch")
    if args.data and args.ref is not None:
        parser.error("--data is a ready file, and --ref reads a wiki: use one of them")
    if args.work and not args.data:
        parser.error("--work goes with --data: a wiki already says what is happening")
    if args.refresh and not args.data:
        parser.error("--refresh goes with --data: a wiki already says what is known of its sources")
    for name in ("data", "work", "refresh"):
        if (file := getattr(args, name)) and not file.is_file():
            parser.error(f"--{name} is not a file: {file}")
    if not args.root.is_dir():
        parser.error(f"--root is not a folder: {args.root}")

    root = args.root.resolve()
    # The private folder of --ref lasts as long as the command, also when the system tells it to stop.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    answers = None
    try:
        if args.install or args.uninstall:
            from wiki_core.web.desk_mac import install

            install(args.root.absolute(), args.port, shortcut=args.shortcut, remove=args.uninstall)
            return 0
        if args.open or args.forget:
            repo_id = load_config(root).repo_id
            if args.open:
                print(open_desk(repo_id, args.port))
            else:
                Sessions(state_folder(repo_id)).forget()
                print("Every session ended. To answer again, open the desk with --open.")
            return 0
        with nullcontext() if args.ref is None else RevisionFolder(root, args.ref) as revision:
            lock = threading.Lock()
            read = file_reader(args.data) if args.data else wiki_reader(root, revision, lock)
            if args.export:
                write_private(args.export.absolute(), export_page(read()))
                print(f"Wrote {args.export}. It holds the content of the wiki, readable by you only.")
            else:
                answers = None if args.data else answers_of(root, revision)
                read = answers.read if isinstance(answers, Answers) else read
                refresh = file_reader(args.refresh, REFRESH_SCHEMA) if args.refresh else None if args.data else \
                    refresh_reader(root, revision, lock, answers)
                local = None if args.data else load_config(root)
                repo_id = local.repo_id if local else ""
                mark = desk_mark(root, local.desk_app["mark"]) if local else b""
                work, work_page = file_reader(args.work, WORK_SCHEMA_VERSION) if args.work else None, bool(args.work)
                replies = None
                delegate = None
                if not args.data:
                    service = wiki_work(root, revision, read, WorkService)
                    read, work, work_page = service.list_of_the_day, service.read, service.config.work["agents"] != "off"
                    if isinstance(answers, Answers) and local.work["agent_replies"] and local.today["answers"]:
                        replies = Replies(service, repo_id)
                    if isinstance(answers, Answers) and local.work["executors"] and local.today["answers"]:
                        delegate = Delegate(service, answers, repo_id, HOSTS[local.work["executors"][0]]())
                with DeskServer(read, args.port, answers=answers, replies=replies, repo_id=repo_id, refresh=refresh, work=work,
                                work_page=work_page, mark=mark, delegate=delegate) as server:
                    address = f"http://127.0.0.1:{server.server_port}/"
                    threading.Thread(target=server.refreshes, daemon=True).start()  # so that the first page does not wait for it
                    if isinstance(answers, Answers):
                        answers.start()
                        print(f"Desk: {address} To answer on it, open it with --open.", flush=True)
                    else:
                        print(f"Desk, read only: {address}" + (f" No answers here: {answers}." if answers else ""), flush=True)
                    server.serve_forever()
    except KeyboardInterrupt:
        if args.install or args.uninstall:
            print("Interrupted. Run the command again to finish.", file=sys.stderr)
            return 130
        print()
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    finally:
        if isinstance(answers, Answers):
            answers.close()
    return 0
