"""A real desk that records answers, for the browser tests: an invented wiki, its remote and the service.

It prints one line of JSON when it is ready, and one for each line of JSON that it
reads. The remote, the agent and the wiki are the ones of tests/test_desk_answers.py.
The times are shorter, so that nobody waits for them.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from test_desk_answers import LIST, Place, git  # noqa: E402
from wiki_core.revision_folder import RevisionError, RevisionFolder  # noqa: E402
from wiki_core.web import desk, desk_answers  # noqa: E402
from wiki_core.web.desk_clone import Clone  # noqa: E402

WORDS = {
    "en": ("Question", "Why now", "I would", "Answers", "asks: date", "asks: text"),
    "es": ("Pregunta", "Por qué ahora", "Yo haría", "Respuestas", "pide: fecha", "pide: texto"),
    "pt": ("Pergunta", "Por que agora", "Eu faria", "Respostas", "pede: dia", "pede: texto"),
}


def owner_now() -> dt.datetime:
    return dt.datetime.now(ZoneInfo("America/Bogota"))  # the zone of the invented wiki


def owner_today() -> dt.date:
    return owner_now().date()


def requests(language: str) -> str:
    """Seven items. The first one is due today, whatever today is."""
    question, why, would, answers, date, text = WORDS[language]
    today = owner_today()
    day = {"en": "{:%Y-%m-%d}"}.get(language, "{:%d/%m/%Y}").format
    since = {"en": "since", "es": "desde", "pt": "desde"}[language]
    card = f"""
  - **{question}:** Keep the paid plan or go back to the free one?
  - **{why}:** It renews by itself for $40.
  - **{would}:** cancel, and export the files first.
  - **{answers}:**
    - **Cancel.** The files are exported first.
    - **Keep.** Closes the item.
    - **Another day.** Comes back on that day. ({date})
    - **Another plan.** Say which one. ({text})"""
    return f"""---
page_type: context_note
context: home
updated_at: {today}
---

# Requests

- **{day(today)} · Paid plan.** It renews by itself. [Prices](https://example.org/prices) · `paid-plan`, {since} {day(today)}{card}
- **{day(today + dt.timedelta(days=1))} · Kitchen colour.** Two samples are on the wall. `kitchen-colour`, {since} {day(today)}
- **Old lamp.** Sell it or give it away? `old-lamp`, {since} {day(today)}
- **Bike brakes.** The shop asks which part to order. `bike-brakes`, {since} {day(today)}
- **Garden tools.** The neighbour wants to borrow them in spring. `garden-tools`, {since} {day(today)}
- **Choir concert.** Two tickets are on hold. `choir-concert`, {since} {day(today)}
- **Winter tyres.** Store them or sell them? `winter-tyres`, {since} {day(today)}
"""


class Desk:
    def __init__(self, base: Path, language: str, *, conversations: bool = False) -> None:
        self.place = Place(base)
        self.place.make()
        self.place.push({"wiki.config.yaml": self.place.config(language), LIST: requests(language)})
        git(self.place.root, "fetch", "--quiet")
        self.days = 0
        self.here, remote = threading.Event(), Clone._remote
        self.here.set()
        Clone._remote = lambda *args, **options: self.here.wait() and remote(*args, **options)
        build = desk_answers.build_today
        desk_answers.build_today = lambda *args, **options: build(
            *args, now=dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=self.days), **options)
        desk_answers.QUIET_SECONDS, desk_answers.LONGEST_SECONDS, desk_answers.DOWNLOAD_SECONDS = 1, 3, 1
        self.begin()
        self.port = 0
        if conversations:
            self.conversations()
        else:
            self.up(self.answers)

    def begin(self) -> None:
        self.answers = desk_answers.Answers(self.place.root, RevisionFolder(self.place.root, "origin/main"), self.place.base / "state")
        self.answers.start()

    def up(self, answers: Any, replies: Any = None) -> None:
        # The Work page is there too, because both scripts change the functions of the same page.
        work = desk.file_reader(desk.APP / "example/work.json", "work.v1")
        self.server = desk.DeskServer(self.answers.read, self.port, answers=answers, repo_id="example", work=work, work_page=True, replies=replies)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def down(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    # -- what a test asks for ----------------------------------------------------

    def conversations(self) -> None:
        """Install the fake conversation service before binding the ephemeral port."""
        self.messages: list[dict[str, str]] = []

        def send(request: dict[str, str]) -> str:
            self.messages.append(request)
            return "queued"

        self.up(self.answers, SimpleNamespace(read=self.answers.read, send=send))

    def received(self) -> list[dict[str, str]]:
        return self.messages

    def code(self) -> str:
        return self.answers.sessions.new_code()

    def forget(self) -> None:
        self.answers.sessions.forget()

    def start(self, reason: str = "") -> None:
        """Start again, able to record or with the reason why not."""
        self.up(desk_answers.GitProblem(reason, reason) if reason else self.answers)

    def off(self) -> None:
        """The answers were turned off in the wiki, and the service started again without them."""
        self.server.answers = None

    def first(self) -> None:
        """The desk starts as in a new computer, and its copy takes long to come."""
        self.down()
        self.answers.close()
        shutil.rmtree(self.place.base / "state/wiki.git")
        self.here.clear()
        self.begin()
        self.up(self.answers)

    def arrive(self) -> None:
        self.here.set()

    def ask(self) -> None:
        """Another window reads the list after a while, which is a reason to download it again."""
        self.answers._downloaded = 0.0
        self.answers.read()

    def quiet(self, seconds: float) -> None:
        """How long an answer waits before it goes."""
        with self.answers._bell:
            desk_answers.QUIET_SECONDS = desk_answers.LONGEST_SECONDS = seconds
            self.answers._bell.notify_all()

    def later(self, days: int) -> None:
        self.days = days

    def still(self) -> None:
        """All the answers are given in the same minute.

        The service learns the zone of the wiki when it first reads it, which may be later than
        this: its own clock would still be the one of the machine, which may be in another day.
        """
        now = owner_now().replace(second=0, microsecond=0, tzinfo=None)
        self.answers._now = lambda: now

    def page(self) -> str:
        return self.place.page()

    def replace(self, old: str, new: str) -> None:
        """An agent changes the list in the approved branch, on top of what the desk pushed."""
        agent = self.place.agent
        for left in range(5, 0, -1):
            git(agent, "fetch", "--quiet")
            git(agent, "reset", "--quiet", "--hard", "origin/main")
            page = (agent / LIST).read_text(encoding="utf-8")
            assert page.count(old) == 1, old
            (agent / LIST).write_text(page.replace(old, new), encoding="utf-8")
            git(agent, "commit", "--quiet", "--all", "--message", "change")
            try:
                git(agent, "push", "--quiet", "origin", "main")
                return
            except subprocess.CalledProcessError:  # the desk pushed meanwhile
                if left == 1:
                    raise

    def protect(self, on: bool) -> None:
        self.place.protect(on)

    def network(self, on: bool) -> None:
        away = self.place.remote.with_name("away")
        away.rename(self.place.remote) if on else self.place.remote.rename(away)

    def lose(self, on: bool) -> None:
        """The connection falls while the answers go, and nobody says whether they arrived."""

        def push(commit: str) -> bool:
            raise desk_answers.GitProblem("offline", "the remote did not answer")

        desk_answers.DOWNLOAD_SECONDS = 60  # as it is, because to read the page is a reason to try again
        if on:
            self.answers.clone.push = push
        else:
            del self.answers.clone.push

    def unreadable(self, on: bool) -> None:
        """The copy of the desk cannot be read for a while, and the page has the last fetch of the person."""

        def refresh() -> None:
            raise RevisionError("not now")

        if on:
            self.answers._own.refresh = refresh
        else:
            del self.answers._own.refresh

    def kept(self) -> str:
        """Everything that the desk has on the disk, and the approved branch."""
        kept = self.place.base / "state/answers.json"
        return (kept.read_text(encoding="utf-8") if kept.exists() else "") + self.place.page()


def main() -> None:
    base = Path(sys.argv[1])
    for name in [name for name in os.environ if name.startswith(("GIT_", "XDG_"))]:
        del os.environ[name]
    os.environ["HOME"] = str(base / "home")
    made = Desk(base, sys.argv[2], conversations="--conversations" in sys.argv[3:])
    print(json.dumps(f"http://127.0.0.1:{made.port}/"), flush=True)
    for line in sys.stdin:
        name, *args = json.loads(line)
        print(json.dumps(getattr(made, name)(*args)), flush=True)
    made.answers.close()


if __name__ == "__main__":
    main()
