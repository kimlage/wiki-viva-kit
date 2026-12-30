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

from wiki_core.git_env import GitSafetyError, local_git_tree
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


def _workspace(root: Path) -> tuple[str, str]:
    """Pin the commit to the review. A broken checkout must never become an ordinary folder."""
    try:
        for folder in (root, *root.parents):
            try:
                (folder / ".git").lstat()  # includes worktree files and broken links
            except FileNotFoundError:
                if (folder / "HEAD").is_file() and (folder / "objects").is_dir():
                    raise _unavailable()  # bare repository
                continue
            if folder != root:
                raise _unavailable()  # a checkout of the parent would change the working directory
            remote = b"origin" in local_git_tree(root, "remote").splitlines()
            base = "refs/remotes/origin/HEAD" if remote else "HEAD"
            commit = local_git_tree(root, "rev-parse", "--verify", base + "^{commit}").strip()
            if not re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit):
                raise _unavailable()
            return ("origin" if remote else "local"), commit.decode("ascii")
        if root.is_dir():
            return "folder", ""
    except (GitSafetyError, OSError, ValueError):
        pass
    raise _unavailable()


class Dispatch:
    def __init__(self, repo_id: str) -> None:
        self.folder = state_folder(repo_id) / "dispatch"
        self.home = data_file().parent.parent.absolute()
        self.cli = Path.home() / ".t3" / "bin" / "t3"

    def _local(self, selected: str = "") -> tuple[str, list[dict[str, str]], Path | None]:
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
            projects, destination = [], None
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
                    if identity == selected:
                        destination = workspace
            return environment, projects, destination
        except (OSError, sqlite3.Error, ValueError):
            raise _unavailable() from None

    def projects(self) -> list[dict[str, str]]:
        try:
            return self._local()[1]
        except Refused:
            return []

    def _destination(self, project_id: str, binding: str | None) -> tuple[str, tuple[str, str]]:
        environment, projects, root = self._local(project_id)
        project = next((item for item in projects if item["id"] == project_id), None)
        if root is None or project is None or (binding is not None and project["binding"] != binding):
            raise Refused(409, "changed", "Select the local project again.")
        return environment, _workspace(root)

    def workspace(self, project_id: str, binding: str) -> tuple[str, str]:
        return self._destination(project_id, binding)[1]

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
              expected_binding: str | None = None, expected_workspace: tuple[str, str] | None = None) -> dict[str, str | None]:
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
        environment, workspace = self._destination(project_id, expected_binding)
        if expected_workspace is not None and workspace != expected_workspace:
            raise Refused(409, "changed", "Review the workspace again.")
        checkout = ["--worktree", workspace[1]] if workspace[1] else []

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
                [str(self.cli), "thread", "start", project_id, "-", *checkout, "--json", "--base-dir", str(self.home)],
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
