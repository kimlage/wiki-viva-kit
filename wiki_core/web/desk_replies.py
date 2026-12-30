"""One confirmed message to the conversation that asked, through the local T3 CLI.

The caller authenticates the owner. A reply is neither an approval nor an answer
in Git. Keep only an opaque receipt per request, even across service restarts.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from wiki_core.web.desk_answers import Refused, asks_for_secret, looks_like_access_code, looks_secret
from wiki_core.web.desk_state import private_folder, state_folder, write_private
from wiki_core.work_agents import Thread
from wiki_core.work_service import WorkService
from wiki_core.work_t3_code import ScopedThread, data_file

_LINK = re.compile(r"t3code://threads/([\w-]{1,64})/((?:mcp:)?[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127})")
_DELIVERIES = ("started", "queued")


def _digest(*parts: str | None) -> str:
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _unavailable() -> Refused:
    return Refused(503, "unavailable", "The local conversation could not be checked.")


def _changed() -> Refused:
    return Refused(409, "changed", "Check the request in its conversation.")


def _uncertain() -> Refused:
    return Refused(409, "uncertain", "Check the conversation before sending again.")


class Replies:
    def __init__(self, service: WorkService, repo_id: str) -> None:
        self.service, self.repo_id = service, repo_id
        # The same T3 request can appear in more than one wiki on this host.
        # A dot prefix is outside the namespace of repository ids.
        self.folder = private_folder(state_folder(repo_id).parent / ".t3-replies")
        self.home = data_file().parent.parent.absolute()
        self.cli = Path.home() / ".t3" / "bin" / "t3"
        service.reply_paths = (self.folder, self.cli)
        service.confirmed_reply = self._confirmed

    def _receipt(self, thread: Thread) -> Path | None:
        question = thread.closing
        link = _LINK.fullmatch(thread.link or "")
        if (not link or link[2] != thread.id or thread.parent or not question or question.owner_only
                or question.codes or not question.since or question.since.tzinfo is None):
            return None
        # Reuse the old timestamp slot as a directory. Older clients see an
        # existing marker and cannot repeat a send. Each message has its own file.
        slot = _digest(thread.link, question.since.astimezone(dt.timezone.utc).isoformat())
        return self.folder / slot / _digest(slot, question.event, question.text)

    def _confirmed(self, thread: Thread) -> tuple[str, dt.datetime] | None:
        receipt = self._receipt(thread)
        if receipt is not None:
            try:
                with receipt.open(encoding="ascii") as file:
                    state = file.read(8)
                    if state in _DELIVERIES:
                        return state, dt.datetime.fromtimestamp(os.fstat(file.fileno()).st_mtime, dt.timezone.utc)
            except (OSError, UnicodeError, ValueError, OverflowError):
                pass
        return None

    def read(self) -> dict[str, Any]:
        return self._requests(fresh=False)[0]

    def _requests(self, *, fresh: bool) -> tuple[dict[str, Any], dict[str, tuple[Thread, Path]]]:
        day, threads = self.service.desk_day(fresh=fresh)
        targets = {}
        if day.get("repo_id") != self.repo_id or not self.cli.is_file() or not os.access(self.cli, os.X_OK):
            return day, targets
        for row in day.get("needs_you", []):
            thread = threads.get(row["project"])
            if not thread or thread.parent or row["code"] or row.get("origins") or row.get("maybe_answered") or row.get("owner_only"):
                continue
            # A single closing line from the main conversation, never an interactive
            # question, approval, link, credential request or a link from Markdown.
            question = thread.closing
            receipt = self._receipt(thread)
            if (not receipt or row["link"] != thread.link or not question
                    or question.text != row["question"] or not thread.title or not row.get("project_id")
                    or len(thread.questions) != 1 or thread.questions[0] is not question
                    or question.text.endswith("…") or asks_for_secret(question.text)
                    or self.service.strings["hidden"] in (thread.title, question.text)):
                continue
            row["reply_to"] = thread.title
            if receipt.exists() or receipt.parent.is_file():
                # A legacy marker has no message identity. Keep the question
                # visible and block retries until the owner checks the conversation.
                row["delivery"] = "uncertain"
            elif thread.status == "idle":
                # The wiki catalogue can keep the same label after a move on the host.
                source = (thread.host_project, thread.host_parent, thread.host_relation) if isinstance(thread, ScopedThread) else ()
                key = _digest(self.repo_id, receipt.name, question.text, thread.title, row["project_id"], *source)
                row["reply_id"] = key
                targets[key] = thread, receipt
        return day, targets

    def _call(self, *args: str, body: bytes = b"") -> dict[str, Any]:
        # Use the desktop installation. No shell, PATH lookup, untrusted working
        # directory, text in the argument list or command output in logs.
        result = subprocess.run([str(self.cli), "thread", *args, "--json", "--base-dir", str(self.home)],
                                input=body, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                cwd=Path.home(), timeout=12, check=True)
        document = json.loads(result.stdout)
        if not isinstance(document, dict):
            raise ValueError()
        return document

    def send(self, request: dict[str, Any]) -> str:
        key, text = request.get("reply_id"), request.get("text")
        if set(request) != {"reply_id", "text"} or not isinstance(key, str) or not isinstance(text, str) or not text.strip():
            raise Refused(400, "bad_request", "A request and a reply are required.")
        try:
            body = text.encode()
        except UnicodeError:
            raise Refused(400, "bad_request", "Invalid text.") from None
        if len(body) > 4000:
            raise Refused(413, "too_long", "A reply has up to 4000 bytes.")
        try:
            day, targets = self._requests(fresh=True)
            if day.get("agents", {}).get("state") == "unread":
                raise _unavailable()
            if key not in targets:
                raise _changed()
            thread, receipt = targets[key]
            if looks_like_access_code(text) or looks_secret(text, thread.closing.text):
                raise Refused(400, "secret", "Remove sensitive information.")
            current = self._call("show", "--messages", "0", thread.id)["thread"]
            # The CLI would otherwise answer a pending form instead of posting
            # the message. Leave every live turn and every form in the host.
            if (current.get("threadId") != thread.id or current.get("link") != thread.link.replace("t3code://", "https://app.t3.codes/")
                    or current.get("pendingRequestCount") != 0 or current.get("activeRunId") or current.get("readOnly")
                    or current.get("archived") is not False or current.get("settled") is not False
                    or current.get("status") not in ("completed", "idle")):
                raise _changed()
            if isinstance(thread, ScopedThread) and (
                    current.get("projectId") != thread.host_project or current.get("parentThreadId", "") != thread.host_parent
                    or current.get("relationshipToParent", "") != thread.host_relation):
                raise _changed()
            # Reserve before the irreversible step. Even a crash or a second
            # window must leave this request unable to dispatch twice.
            private_folder(receipt.parent)
            with receipt.open("x", encoding="ascii") as file:
                file.write("uncertain")
                file.flush()
                os.fsync(file.fileno())
            os.utime(self.folder, None)  # invalidate other desks even within a shared timestamp
        except Refused:
            raise
        except FileExistsError:
            raise _uncertain() from None
        except Exception:
            raise _unavailable() from None
        try:
            result = self._call("send", thread.id, "-", body=body)
            if (result.get("threadId") == thread.id and result.get("messageId") and result.get("runId")
                    and result.get("delivery") in _DELIVERIES):
                write_private(receipt, result["delivery"])
                return result["delivery"]
        except Exception:
            pass
        raise _uncertain()
