"""Start one new local T3 conversation per owner-confirmed Desk item.

The server authenticates the owner and binds the reviewed prompt and project to
the item. Only the item's digest and the resulting local link survive here.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

from wiki_core.web.desk_answers import Refused, looks_like_access_code, looks_secret
from wiki_core.web.desk_state import private_folder, state_folder, write_private
from wiki_core.work_t3_code import data_file

# T3 v0.1.18 resolves other positional arguments as paths. A new thread
# started through the CLI can have an mcp: prefix on its UUID.
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_PROJECT = re.compile(rf"(?:[a-z][a-z0-9-]{{0,31}}:)?{_UUID}", re.I | re.ASCII)
_THREAD = rf"(?:mcp:)?{_UUID}"
_ENVIRONMENT = r"[a-zA-Z0-9_-]{1,64}"
_LINK = re.compile(rf"t3code://threads/{_ENVIRONMENT}/{_THREAD}")


def _unavailable() -> Refused:
    return Refused(503, "unavailable", "The local T3 destination could not be checked.")


def _uncertain() -> Refused:
    return Refused(409, "uncertain", "Check T3 for the new conversation. Do not send again.")


class Dispatch:
    def __init__(self, repo_id: str) -> None:
        self.folder = state_folder(repo_id) / "dispatch"
        self.home = data_file().parent.parent.absolute()
        self.cli = Path.home() / ".t3" / "bin" / "t3"

    def _local(self) -> tuple[str, list[dict[str, str]]]:
        data = self.home / "userdata"
        try:
            if not self.cli.is_file() or not os.access(self.cli, os.X_OK):
                raise _unavailable()
            environment = (data / "environment-id").read_text(encoding="ascii").strip()
            runtime = json.loads((data / "server-runtime.json").read_bytes())
            port = runtime.get("port") if isinstance(runtime, dict) else None
            if (not re.fullmatch(_ENVIRONMENT, environment) or type(port) is not int or not 0 < port <= 65535
                    or runtime.get("origin") not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}")):
                raise _unavailable()
            uri = (data / "statev2.sqlite").resolve().as_uri() + "?mode=ro"
            deadline = time.monotonic() + 1.8
            with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as db:
                db.execute("PRAGMA query_only = 1")
                db.set_progress_handler(lambda: time.monotonic() > deadline, 2000)
                rows = db.execute("SELECT project_id, title, workspace_root FROM projection_projects "
                                  "WHERE archived_at IS NULL AND deleted_at IS NULL ORDER BY title, project_id").fetchall()
            projects = []
            for identity, name, root in rows:
                if (isinstance(identity, str) and _PROJECT.fullmatch(identity)
                        and isinstance(name, str) and name.strip() and name.isprintable() and len(name) <= 256
                        and "/" not in name and "\\" not in name and not looks_secret(name) and not looks_like_access_code(name)
                        and isinstance(root, str) and Path(root).is_absolute()
                        and not os.path.lexists(Path.home() / identity)):
                    try:
                        workspace = Path(root).resolve(strict=True)
                        if not workspace.is_dir():
                            continue
                    except (OSError, RuntimeError, ValueError):
                        continue
                    target = json.dumps([environment, identity, os.path.normcase(workspace)])
                    binding = hashlib.sha256(target.encode()).hexdigest()
                    projects.append({"id": identity, "name": name, "binding": binding})
            return environment, projects
        except (OSError, sqlite3.Error, ValueError):
            raise _unavailable() from None

    def projects(self) -> list[dict[str, str]]:
        try:
            return self._local()[1]
        except Refused:
            return []

    def receipt(self, key: str) -> dict[str, str | None] | None:
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise Refused(400, "bad_request", "Invalid item.")
        try:
            link = (self.folder / key).read_text(encoding="ascii")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError):
            link = ""
        if _LINK.fullmatch(link):
            return {"state": "started", "link": link}
        return {"state": "uncertain", "link": None}

    def start(self, *, key: str, project_id: str, prompt: str,
              expected_binding: str | None = None) -> dict[str, str | None]:
        previous = self.receipt(key)
        if previous:
            if previous["state"] == "started":
                return previous
            raise _uncertain()
        if not isinstance(project_id, str) or not isinstance(prompt, str) or not prompt.strip() or "\0" in prompt:
            raise Refused(400, "bad_request", "A project and a message are required.")
        try:
            body = prompt.encode()
        except UnicodeError:
            raise Refused(400, "bad_request", "Invalid message.") from None
        if looks_like_access_code(prompt) or looks_secret(prompt):
            raise Refused(400, "secret", "Remove sensitive information.")
        environment, projects = self._local()
        project = next((item for item in projects if item["id"] == project_id), None)
        if project is None or (expected_binding is not None and project["binding"] != expected_binding):
            raise Refused(409, "changed", "Select the local project again.")

        # An empty, exclusively created file is already an uncertain receipt.
        # Persist it before launch, even across processes and a Desk restart.
        try:
            path = private_folder(self.folder) / key
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
                os.fsync(file.fileno())
            if os.name == "posix":
                directory = os.open(self.folder, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        except FileExistsError:
            raise _uncertain() from None
        except OSError:
            raise _unavailable() from None

        try:
            result = subprocess.run(
                [str(self.cli), "thread", "start", project_id, "-", "--json", "--base-dir", str(self.home)],
                cwd=Path.home(), input=body, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12, check=True,
            )
            # Without --wait the CLI prints threadId, projectId and nullable runId.
            document = json.loads(result.stdout)
            thread, run = document["threadId"], document["runId"]
            if (document["projectId"] == project_id and re.fullmatch(_THREAD, thread)
                    and isinstance(run, str) and run.strip()
                    and (self.home / "userdata" / "environment-id").read_text(encoding="ascii").strip() == environment):
                link = f"t3code://threads/{environment}/{thread}"
                write_private(path, link)
                return {"state": "started", "link": link}
        except Exception:
            pass  # Never expose CLI output or infer that a failed call had no effect.
        raise _uncertain()
