"""Serve the desk: a local, read-only page with what waits for the owner.

The page is in ``apps/wiki-desk`` and shows one ``wiki_today.v1`` payload. The
service reads the wiki again for every request, from a folder or from a Git
revision, and writes nothing. It listens on this computer only and answers only
GET, for a fixed list of addresses. ``--export`` puts the page and the payload
in one file that opens without the service. See docs/references/guides/desk.md.
"""

from __future__ import annotations

import argparse
import base64
import errno
import hashlib
import json
import os
import re
import signal
import socketserver
import sys
import tempfile
import threading
import traceback
from collections.abc import Callable
from contextlib import nullcontext
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from wiki_core.revision_folder import RevisionFolder

APP = Path(__file__).resolve().parents[2] / "apps" / "wiki-desk"
DEFAULT_PORT = 8766
SCHEMA_RE = re.compile(r"wiki_today\.v1\b")
# Every address of the service, besides the payload. Nothing else is looked up on the disk.
PAGES = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/desk.css": ("desk.css", "text/css"),
    **{f"/{name}": (name, "text/javascript") for name in ("strings.js", "text.js", "figures.js", "desk.js")},
}
PAYLOAD = "/today.json"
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


def file_reader(path: Path) -> Reader:
    """Read a ready payload, such as the example of the kit."""

    def read() -> dict[str, Any]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not SCHEMA_RE.match(str(payload.get("schema_version"))):
            raise DeskError(f"{path.name} is not a wiki_today.v1 file")
        return payload

    return read


def wiki_reader(root: Path, revision: RevisionFolder | None = None) -> Reader:
    """Read the files in ``root`` or the pages of one revision of its repository."""
    try:
        from wiki_core.today import build_today, repository_facts
    except ModuleNotFoundError as error:
        if error.name != "wiki_core.today":
            raise
        raise DeskError("this version of the kit does not build the list of the day; use --data FILE") from None
    if revision is None:
        return lambda: build_today(root)
    revision.refresh()  # a wrong name stops here, and the first request does not wait for the pages
    lock = threading.Lock()

    def read() -> dict[str, Any]:
        with lock:
            folder = revision.refresh()
            return build_today(folder, repository=repository_facts(root, revision.commit))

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


def write_private(path: Path, text: str) -> None:
    """Replace the file in one step, readable by this user only: it holds pages of the wiki."""
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with open(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


# --- the service --------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    server: DeskServer
    server_version, sys_version = "wiki-desk", ""
    timeout = 30

    def parse_request(self) -> bool:
        """Refuse another host and every method but GET before looking at the address."""
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or not HOST_RE.fullmatch(hosts[0].strip()):
            self.refuse(HTTPStatus.FORBIDDEN, "this service answers only on this computer")
        elif self.command != "GET":
            self.refuse(HTTPStatus.METHOD_NOT_ALLOWED, "this service only reads", Allow="GET")
        else:
            return True
        return False

    def do_GET(self) -> None:
        address = self.path.partition("?")[0]
        if address == PAYLOAD:
            self.payload()
        elif address in PAGES:
            name, kind = PAGES[address]
            self.reply(HTTPStatus.OK, (self.server.app / name).read_bytes(), kind)
        else:
            self.refuse(HTTPStatus.NOT_FOUND, "there is nothing at this address")

    def payload(self) -> None:
        # The browser says when another site asks. Without the header, it is not a browser or it is an old one.
        if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            return self.refuse(HTTPStatus.FORBIDDEN, "the list is only for the desk")
        try:
            body = json.dumps(self.server.read(), ensure_ascii=False).encode()
        except Exception as error:  # the page says what happened, and the service goes on
            if not isinstance(error, (OSError, ValueError)):
                traceback.print_exc()
            return self.refuse(HTTPStatus.SERVICE_UNAVAILABLE, str(error) or type(error).__name__)
        self.reply(HTTPStatus.OK, body, "application/json")

    def refuse(self, status: HTTPStatus, message: str, **headers: str) -> None:
        self.reply(status, json.dumps({"error": {"message": message}}).encode(), "application/json", headers)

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

    def __init__(self, read: Reader, port: int = DEFAULT_PORT, app: Path = APP) -> None:
        self.read, self.app = read, app
        try:
            super().__init__(("127.0.0.1", port), Handler)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            raise DeskError(f"port {port} is in use; choose another one with --port") from None

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # HTTPServer would also look its own name up in the network
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # a closed tab is not an error
            super().handle_error(request, client_address)


def _port(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError(f"use a number from 1 to 65535: {text!r}")
    return int(text)


def main(argv: list[str] | None = None, *, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wiki_desk.py",
        description="Open the list of the day as a local, read-only page. It listens on 127.0.0.1 and writes nothing.",
    )
    parser.add_argument("--root", type=Path, default=root or Path.cwd(), help="content folder with a wiki.config.yaml")
    parser.add_argument("--ref", default="", help="Git revision to read instead of the files, such as origin/main")
    parser.add_argument("--data", type=Path, metavar="FILE", help="show a ready wiki_today.v1 file instead of a wiki")
    parser.add_argument("--port", type=_port, default=DEFAULT_PORT, help=f"port of the page (default: {DEFAULT_PORT})")
    parser.add_argument("--export", type=Path, metavar="FILE", help="write one HTML file with the data inside, and stop")
    args = parser.parse_args(argv)
    if args.data and args.ref:
        parser.error("--data is a ready file, and --ref reads a wiki: use one of them")
    if args.data and not args.data.is_file():
        parser.error(f"--data is not a file: {args.data}")
    if not args.root.is_dir():
        parser.error(f"--root is not a folder: {args.root}")

    root = args.root.resolve()
    # The private folder of --ref lasts as long as the command, also when the system tells it to stop.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        with RevisionFolder(root, args.ref) if args.ref else nullcontext() as revision:
            read = file_reader(args.data) if args.data else wiki_reader(root, revision)
            if args.export:
                write_private(args.export.absolute(), export_page(read()))
                print(f"Wrote {args.export}. It holds the content of the wiki, readable by you only.")
            else:
                with DeskServer(read, args.port) as server:
                    print(f"Desk, read only: http://127.0.0.1:{server.server_port}/", flush=True)
                    server.serve_forever()
    except KeyboardInterrupt:
        print()
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0
