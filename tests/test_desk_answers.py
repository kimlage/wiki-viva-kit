"""The answers given on the desk: one line in the approved branch, or the reason why there is none."""

from __future__ import annotations

import contextlib
import datetime as dt
import http.client
import http.server
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from pathlib import Path
from typing import Any

import pytest

from test_today_history import use_older_git
from wiki_core.revision_folder import RevisionError, RevisionFolder
from wiki_core.today_answers import LEAVE_UNTIL, read_answer
from wiki_core.today_history import lost_answers, only_answers
from wiki_core.web import desk, desk_answers, desk_clone
from wiki_core.web.desk_answers import Answers, Entry, Refused, change_page, looks_secret
from wiki_core.web.desk_clone import Clone, GitProblem, _reason

pytest.importorskip("fcntl", reason="answers need macOS or Linux")

ROOT = Path(__file__).resolve().parents[1]
LIST = "memories/home/requests.md"
CONFIG = """repo_id: example
owner_label: Dana Vega
language: {language}
contexts: home
default_context: home
paths: {{memory_root: memories}}
today: {{timezone: America/Bogota, lists: [{lists}], answers: {answers}}}
"""
PAGE = """---
page_type: context_note
context: home
updated_at: 2026-03-18
---

# Requests

- **2026-03-25 · Paid plan.** It renews by itself,
  every year. [Resolve](https://example.org/plan) · `paid-plan`, since 2026-03-10
  - A detail of the text.
  - **Question:** Keep the paid plan?
  - **Already checked:** 3 of 12 months used. (2026-03-18, 09:10)
  - **Answers:**
    - **Cancel.** I export the files.
    - **Keep.** Closes the item.
- **Kitchen colour.** Two samples are on the wall. `kitchen-colour`, since 2026-03-12
- **Old lamp.** Sell it or give it away? `old-lamp`, since 2026-03-12

## Closed

| Code | Item | Closed | Evidence |
|---|---|---|---|
| `lease` | Send the lease | 2026-03-17 | Receipt |
"""
ACTION = """---
page_type: action
page_id: action-permit
title: Ask for the permit
action_state: waiting_human
owner_kind: human
owner_ref: person-dana
context: home
updated_at: 2026-03-17
---
"""


def git(folder: Path, *args: str) -> str:
    person = ("-c", "user.name=An agent", "-c", "user.email=agent@example.org", "-c", "commit.gpgSign=false")
    done = subprocess.run(["git", *person, *args], cwd=folder, check=True, capture_output=True)
    return done.stdout.decode("utf-8", "surrogateescape").rstrip("\n")


class Place:
    """A remote, the folder where the person works, and an agent with a clone of its own."""

    def __init__(self, base: Path) -> None:
        self.base, self.remote, self.root, self.agent = base, base / "remote.git", base / "wiki", base / "agent"

    def make(self) -> None:
        base = self.base
        git(base, "init", "--quiet", "--bare", "--initial-branch=main", str(self.remote))
        git(base, "clone", "--quiet", str(self.remote), str(self.agent))
        git(self.agent, "checkout", "--quiet", "-B", "main")
        self.push({"wiki.config.yaml": self.config(), LIST: PAGE, "memories/home/actions/permit.md": ACTION})
        git(base, "clone", "--quiet", "--no-hardlinks", str(self.remote), str(self.root))
        git(self.root, "config", "user.name", "Dana Vega")
        git(self.root, "config", "user.email", "dana@example.org")

    @staticmethod
    def config(language: str = "en", lists: str = LIST, answers: str = "true") -> str:
        return CONFIG.format(language=language, lists=lists, answers=answers)

    def push(self, pages: dict[str, str | None], message: str = "change") -> str:
        """Somebody else changes the approved branch."""
        if (self.agent / ".git/refs/remotes/origin/main").exists():
            git(self.agent, "fetch", "--quiet")
            git(self.agent, "reset", "--quiet", "--hard", "origin/main")
        for path, text in pages.items():
            target = self.agent / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True) if text is None else target.write_bytes(text.encode())
        git(self.agent, "add", "--all")
        git(self.agent, "commit", "--quiet", "--message", message)
        git(self.agent, "push", "--quiet", "origin", "main")
        return self.head()

    def head(self) -> str:
        return git(self.remote, "rev-parse", "main")

    def page(self, path: str = LIST) -> str:
        return git(self.remote, "show", f"main:{path}") + "\n"

    def protect(self, on: bool = True) -> None:
        hook = self.remote / "hooks/pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho 'changes must go through a pull request' >&2\nexit 1\n", encoding="ascii")
        hook.chmod(0o755)
        if not on:
            hook.unlink()

    @contextlib.contextmanager
    def desk(self, state: str = "state") -> Iterator[Answers]:
        """A desk without its thread, so that each step is asked for."""
        # As in the command, the pages are closed also when the desk cannot begin.
        with RevisionFolder(self.root, "origin/main") as pages:
            made = Answers(self.root, pages, self.base / state)
            try:
                yield made
            finally:
                made.close()


@pytest.fixture(scope="module")
def first_place(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("first")
    Place(base).make()
    return base


@pytest.fixture
def place(first_place: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Place:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for name in [name for name in os.environ if name.startswith(("GIT_", "XDG_"))]:
        monkeypatch.delenv(name)
    base = tmp_path / "place"
    shutil.copytree(first_place, base)
    for folder in ("wiki", "agent"):
        config = base / folder / ".git/config"
        config.write_text(config.read_text(encoding="utf-8").replace(str(first_place), str(base)), encoding="utf-8")
    return Place(base)


def mark(answers: Answers, code: str) -> str:
    return next(item["mark"] for item in answers.read()["items"] if item["code"] == code)


def ask(answers: Answers, code: str = "paid-plan", label: str = "Cancel", **fields: str) -> str:
    """Answer an item as it is on the page now, and return the key of the answer."""
    key = str(uuid.uuid4())
    answers.add({"key": key, "code": code, "mark": mark(answers, code), "label": label, **fields})
    return key


def rows(answers: Answers) -> dict[str, tuple[str, str | None]]:
    return {row["code"]: (row["state"], row["problem"]) for row in answers.status()["answers"]}


def added(before: str, after: str) -> list[str]:
    """The lines that came in, when nothing else changed."""
    old, new = before.split("\n"), after.split("\n")
    came = []
    for line in new:
        if old and line == old[0]:
            old.pop(0)
        else:
            came.append(line)
    assert not old
    return came


# --- one line, and the same file after undoing it -----------------------------


def test_an_answer_is_one_line_and_undoing_it_gives_the_same_file(place: Place) -> None:
    first = place.head()
    with place.desk() as answers:
        key = ask(answers, text="export the photos\nfirst")
        assert place.head() == first and rows(answers) == {"paid-plan": ("saved", None)}
        answers.send()
        line, = added(PAGE, place.page())
        said = r"  - \*\*Answered:\*\* \*\*Cancel\.\*\* «export the photos ↵ first» \(\d{4}-\d\d-\d\d, \d\d:\d\d, on the desk\)"
        assert re.fullmatch(said, line)
        text = place.page().split("\n")
        assert text[text.index(line) - 1] == "  - A detail of the text." and "**Question:**" in text[text.index(line) + 1]
        second = place.head()
        assert only_answers(place.remote, f"{first}..{second}") == (1, 0, [])
        assert git(place.remote, "log", "-1", "--format=%an <%ae> %cn <%ce>%n%B", "main").rstrip() == (
            "Dana Vega <dana@example.org> Dana Vega <dana@example.org>\n"
            f"Update the answers given on the desk\n\nAnswer-Key: {key}\nAnswer-Via: desk"
        )
        row, = answers.status()["answers"]
        assert (row["key"], row["state"], row["undo"], row["text"]) == (key, "in_wiki", True, "export the photos\nfirst")
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", row["in_wiki_at"])

        answers.undo({"key": key})
        assert rows(answers) == {"paid-plan": ("undoing", None)}
        answers.send()
        assert place.page() == PAGE and rows(answers) == {}
        assert git(place.remote, "log", "-1", "--format=%B", "main").rstrip().endswith(f"Answer-Undone: {key}\nAnswer-Via: desk")
        assert only_answers(place.remote, f"{second}..main") == (0, 1, [])
    with RevisionFolder(place.remote, "main") as pages:
        assert lost_answers(pages.refresh(), place.remote, "main") == []


def test_an_answer_that_was_not_sent_leaves_no_commit(place: Place) -> None:
    first = place.head()
    with place.desk() as answers:
        answers.undo({"key": ask(answers)})
        assert rows(answers) == {} and "Cancel" not in (place.base / "state/answers.json").read_text(encoding="utf-8")
        answers.send()
    assert place.head() == first


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
@pytest.mark.parametrize(("page", "at"), [
    ("- **One.** Text. `one`", 1),
    ("- **One.** Text. `one`\n", 1),
    ("- **One.** Text\n  that goes on. `one`\n\n## Closed\n", 2),
    ("- **One.** Text\nthat goes on. `one`\n\n  Another paragraph,\n  of two lines.\n\nAnd something else.\n", 5),
    ("- **One.** Text. `one`\n  - **Question:** Yes?\n", 1),
    ("- **One.** Text. `one`\n    - a detail\n    - **Question:** Yes?\n", 2),
    ("- **One.** Text. `one`\n    - a detail\n    - another\n", 3),
    ("- **One.** Text. `one`\n\t- **Question:** Yes?\n\t- **Why now:** Soon.\n", 1),
    ("- **One.** Text. `one`\n\n  - **Question:** Yes?\n\n", 2),
    ("- **One.** Text. `one`\n  - **Answered:** «no» (2026-03-10, 07:12, on the desk)\n  - **Handled:** Seen. (2026-03-11)\n"
     "    - with a detail\n  - **Question:** Yes?\n", 4),
    ("- **One.** Text. `one`\n  - **Question:** Yes?\n  - **Answered:** «no» (2026-03-10, 07:12, on the desk)\n", 3),
    ("- **One.** Text. `one`\n  ```\n  - code\n  ```\n- **Two.** `two`\n", 4),
    ("- **Zero.** `zero`\n- **One.** Text. `one`\n<!-- a note -->\n- **Two.** `two`\n", 2),
])
def test_where_the_line_goes_in_any_page_and_that_the_page_comes_back(page: str, at: int, ending: str) -> None:
    page = page.replace("\n", ending)
    number = next(index for index, text in enumerate(page.split("\n"), 1) if "One." in text)
    entry = Entry(key="k", code="one", title="One", mark="", line="**Answered:** **Yes.** (2026-03-18, 07:12, on the desk)",
                  label="Yes", day=None, time=None, text="", at="2026-03-18T07:12", queued=0)
    changed, refused = change_page(page, [(number, entry)], "en")
    assert refused == {} and changed.split("\n")[at].strip() == f"- {entry.line}"
    assert added(page, changed) == [changed.split("\n")[at]]
    assert changed.split("\n")[at].endswith("\r") is page.split("\n")[at - 1].endswith("\r")
    entry.state = "undoing"
    assert change_page(changed, [(number, entry)], "en") == (page, {})
    assert change_page(page, [(number, entry)], "en") == (page, {"k": "absent"})


def test_several_answers_go_in_one_commit(place: Place) -> None:
    first = place.head()
    with place.desk() as answers:
        ask(answers)
        ask(answers, "old-lamp", "", text="give it to Lee")
        ask(answers, "kitchen-colour", LEAVE_UNTIL["en"], day="2099-01-02")
        answers.send()
        assert git(place.remote, "rev-list", "--count", f"{first}..main") == "1"
        assert only_answers(place.remote, f"{first}..main") == (3, 0, [])
        day = answers.read()
        assert day["answered"] == ["paid-plan", "kitchen-colour", "old-lamp"] and day["counts"]["open"] == 1
        assert next(item for item in day["items"] if item["code"] == "kitchen-colour")["comes_back"] == "2099-01-02"
        assert set(rows(answers).values()) == {("in_wiki", None)}


def test_the_page_has_what_is_still_on_its_way(place: Place) -> None:
    with place.desk() as answers:
        before = answers.read()
        ask(answers)
        now = answers.read()
        assert before["answered"] == [] and now["answered"] == ["paid-plan"]
        item = next(item for item in now["items"] if item["code"] == "paid-plan")
        assert [(row["kind"], row["label"], row["pending"]) for row in item["history"]] == [("answered", "Cancel", True)]
        # What this desk wrote does not change the item, so the same page may answer again.
        assert item["mark"] == next(item for item in before["items"] if item["code"] == "paid-plan")["mark"]
        assert now["content"]["commit"] == git(place.remote, "rev-parse", "--short", "main") == answers.status()["commit"]


def test_another_answer_takes_the_place_of_the_one_that_was_not_sent(place: Place) -> None:
    with place.desk() as answers:
        ask(answers)
        ask(answers, label="Keep")
        assert [row["label"] for row in answers.status()["answers"]] == ["Keep"]
        answers.send()
        line, = added(PAGE, place.page())
        assert "**Keep.**" in line
        # Once it is in the wiki, both lines stay, and the last word counts.
        ask(answers)
        answers.send()
        assert [read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())] == ["Keep", "Cancel"]


def test_an_older_git_makes_the_copy_and_sends_it(place: Place, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use_older_git(tmp_path, monkeypatch)
    clone = Clone(place.root, tmp_path / "wiki.git", "origin/main")
    parent = clone.download()
    page = place.page().encode()
    commit = clone.commit(parent, {LIST: page.replace(b"\n# ", b"\n\n# ", 1)}, "change")
    assert clone.push(commit) and clone.download() == commit == place.head()
    assert clone.ready and clone.has(parent) and clone.went_on(parent) and not clone.mend()
    assert only_answers(clone.path, f"{parent}..{commit}") == (0, 0, [LIST])


def test_the_language_of_the_wiki(place: Place) -> None:
    place.push({"wiki.config.yaml": place.config("pt")})
    git(place.root, "fetch", "--quiet")
    with place.desk() as answers:
        ask(answers, label=LEAVE_UNTIL["pt"], day="2099-01-02")
        answers.send()
    line, = added(PAGE, place.page())
    assert re.fullmatch(r"  - \*\*Respondido:\*\* \*\*Deixar para\.\*\* 02/01/2099 \(\d\d/\d\d/\d{4}, \d+h(\d\d)?, na tela\)", line)


def test_the_page_and_the_service_use_the_same_words_to_put_an_item_off() -> None:
    strings = json.loads((desk.APP / "strings.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().removesuffix(";"))
    assert strings["a_later"] == [LEAVE_UNTIL[language] for language in ("en", "es", "pt")]


# --- the approved branch moves, and other people write in it ------------------


def moving(answers: Answers, monkeypatch: pytest.MonkeyPatch, *moves: Any) -> list[str]:
    """Before each push, do the next of ``moves``: what happens between the download and the push."""
    push, pushed, left = answers.clone.push, [], list(moves)

    def late(commit: str) -> bool:
        if left:
            left.pop(0)()
        pushed.append(commit)
        return push(commit)

    monkeypatch.setattr(answers.clone, "push", late)
    return pushed


def test_a_branch_that_moves_gets_the_answer_on_top(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        ask(answers)
        pushed = moving(answers, monkeypatch, *[lambda: place.push({"notes.md": place.head()})] * 3)
        answers.send()
        assert len(pushed) == 4 and len(added(PAGE, place.page())) == 1 and rows(answers) == {"paid-plan": ("in_wiki", None)}
    assert git(place.remote, "log", "--format=%an", "-3", "main").split("\n") == ["Dana Vega", "An agent", "An agent"]


def test_a_branch_that_never_stops_moving_is_tried_five_times(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        ask(answers)
        pushed = moving(answers, monkeypatch, *[lambda: place.push({"notes.md": place.head()})] * 5)
        answers.attempt(answers.send)
        assert len(pushed) == 5 and place.page() == PAGE and rows(answers) == {"paid-plan": ("saved", None)}
        assert answers.status()["problem"] == {
            "code": "busy", "message": "the approved branch moved 5 times while the answers were being sent", "stopped": False,
        }
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}


def test_a_protected_branch_stops_and_explains(place: Place) -> None:
    with place.desk() as answers:
        key = ask(answers)
        place.protect()
        answers.attempt(answers.send)
        problem = answers.status()["problem"]
        assert (problem["code"], problem["stopped"]) == ("protected", True) and "pre-receive hook declined" in problem["message"]
        assert rows(answers) == {"paid-plan": ("saved", None)} and answers._due() == float("inf")
        answers.attempt(answers._download, sending=False)  # to open the page again does not send again
        assert answers.status()["problem"]["code"] == "protected"
        place.protect(False)
        answers.retry()
        assert answers._due() <= time.time() and answers.status()["problem"] is None  # until this try fails too
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}
        assert place.page().count(read_answer_line(place)) == 1 and git(place.remote, "log", "--format=%B").count(key) == 1


def read_answer_line(place: Place) -> str:
    return next(line for line in place.page().split("\n") if "**Answered:**" in line)


def test_only_the_branch_says_that_an_answer_is_in_the_wiki(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        ask(answers)
        with monkeypatch.context() as remote:
            remote.setattr(answers.clone, "push", lambda commit: True)  # it says yes, and the branch is the same
            answers.attempt(answers.send)
        assert answers.status()["problem"]["code"] == "offline" and rows(answers) == {"paid-plan": ("saved", None)}
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and len(added(PAGE, place.page())) == 1


def test_a_commit_with_more_than_answers_is_not_sent(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    def defect(page: str, *args: Any) -> tuple[str, dict[str, str]]:
        changed, refused = change_page(page, *args)
        return changed.replace("Sell it", "Burn it"), refused

    first = place.head()
    with place.desk() as answers:
        ask(answers)
        with monkeypatch.context() as wrong:
            wrong.setattr(desk_answers, "change_page", defect)
            answers.attempt(answers.send)
        assert answers.status()["problem"]["code"] == "failed" and LIST in answers.status()["problem"]["message"]
        assert place.head() == first and rows(answers) == {"paid-plan": ("saved", None)}


def test_without_the_network_the_answer_waits(place: Place) -> None:
    with place.desk() as answers:
        ask(answers)
        answers.attempt(answers.send)
        away = place.remote.rename(place.base / "away.git")
        ask(answers, "old-lamp")
        pauses = []
        for _ in range(8):
            answers.attempt(answers.send)
            pauses.append(answers._not_before - time.time())
        assert answers.status()["problem"]["code"] == "offline" and rows(answers)["old-lamp"] == ("saved", None)
        assert [round(pause, -1) for pause in pauses] == [30, 60, 120, 240, 480, 900, 900, 900]
        assert answers.read()["answered"] == ["paid-plan", "old-lamp"]  # the page goes on
        away.rename(place.remote)
        answers.attempt(answers._download, sending=False)  # the page was opened again, and the network is back
        assert answers.status()["problem"] is None and answers._not_before == 0
        answers.attempt(answers.send)
        assert rows(answers) == {"paid-plan": ("in_wiki", None), "old-lamp": ("in_wiki", None)}


def test_the_first_start_without_the_network_reads_what_the_person_has(place: Place) -> None:
    away = place.remote.rename(place.base / "away.git")
    with place.desk() as answers:
        assert answers.clone.ready is False and answers.status()["list"] == "downloading"
        answers.attempt(answers._download, sending=False)
        assert answers.status()["list"] == "old" and answers.status()["problem"]["code"] == "offline"
        ask(answers)
        assert answers.status()["list"] == "old" and answers.status()["problem"] is None  # nobody downloads it yet
        answers.attempt(answers.send)
        assert answers.status()["problem"]["code"] == "offline" and answers.read()["answered"] == ["paid-plan"]
        away.rename(place.remote)
        answers.attempt(answers.send)
        assert answers.clone.ready and len(added(PAGE, place.page())) == 1 and answers.status()["list"] is None


@pytest.mark.parametrize(("status", "code"), [(401, "credential"), (403, "credential"), (404, "credential"), (502, "offline")])
def test_a_remote_that_does_not_let_the_person_in(place: Place, status: int, code: str) -> None:
    class Closed(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(status)
            if status == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="wiki"')
            self.end_headers()

        def log_message(self, *_: Any) -> None: ...

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Closed) as closed:
        serving = threading.Thread(target=closed.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        serving.start()
        word = "pass" + "word77"
        user = f"dana:{word}@" if status == 403 else ""
        git(place.root, "remote", "set-url", "origin", f"http://{user}127.0.0.1:{closed.server_port}/wiki.git")
        with place.desk() as answers:
            ask(answers)
            answers.attempt(answers.send)
            problem = answers.status()["problem"]
            assert problem["code"] == code and problem["stopped"] is (code == "credential")
            assert word not in problem["message"] and rows(answers) == {"paid-plan": ("saved", None)}
        closed.shutdown()
        serving.join(timeout=20)
        assert str(GitProblem("offline", "no way to https://" + f"dana:{word}" + "@example.org/x")) == "no way to https://example.org/x"
    # The address may have a password. It is not copied.
    assert not [path for path in (place.base / "state").rglob("*") if path.is_file() and word.encode() in path.read_bytes()]


def test_what_was_not_sent_before_a_crash_goes_at_the_next_start(place: Place) -> None:
    with place.desk() as answers:
        ask(answers)
        assert answers._due() > time.time() + 15
    with place.desk() as answers:
        assert rows(answers) == {"paid-plan": ("saved", None)} and answers._due() <= time.time()
        answers.send()
    assert len(added(PAGE, place.page())) == 1


@pytest.mark.parametrize("then", ["", "undo", "answer again"])
def test_a_remote_that_does_not_say_whether_it_took_the_answer(place: Place, monkeypatch: pytest.MonkeyPatch, then: str) -> None:
    with place.desk() as answers:
        key, remote = ask(answers), answers.clone._remote

        def silent(*args: str, **options: Any) -> tuple[int, str, str]:
            done = remote(*args, **options)
            return done if args[0] == "fetch" else (1, "!\tx:y\t[remote failure] (remote failed to report status)\nDone\n", "")

        with monkeypatch.context() as lost:
            lost.setattr(answers.clone, "_remote", silent)
            answers.attempt(answers.send)
        problem = answers.status()["problem"]
        assert (problem["code"], problem["stopped"]) == ("offline", False) and len(added(PAGE, place.page())) == 1
        if then == "undo":
            answers.undo({"key": key})
        elif then:
            ask(answers, label="Keep")
        answers.attempt(answers.send)
        labels = [read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())]
        assert labels == {"": ["Cancel"], "undo": [], "answer again": ["Cancel", "Keep"]}[then]
        assert answers.status()["problem"] is None and set(rows(answers).values()) <= {("in_wiki", None)}


@pytest.mark.parametrize("then", ["", "undo", "answer again"])
@pytest.mark.parametrize("arrives", [True, False])
def test_a_push_that_outlives_the_desk(place: Place, monkeypatch: pytest.MonkeyPatch, then: str, arrives: bool) -> None:
    def stopped(commit: str) -> bool:
        pushed.append(commit)
        raise SystemExit  # the desk ends, and Git goes on by itself

    pushed: list[str] = []
    with place.desk() as answers:
        key = ask(answers)
        monkeypatch.setattr(answers.clone, "push", stopped)
        with pytest.raises(SystemExit):
            answers.send()
    with place.desk() as answers:
        if then == "undo":
            answers.undo({"key": key})
            answers.attempt(answers.send)
            # Nobody knows yet whether it will arrive, so it is not forgotten. The wiki did answer, and is asked again soon.
            for _ in range(3):
                assert rows(answers) == {"paid-plan": ("undoing", None)} and answers.status()["problem"]["code"] == "late"
                assert 0 < answers._not_before - time.time() <= 30
                answers.attempt(answers.send)
        elif then:
            ask(answers, label="Keep")
        if arrives:
            git(place.base / "state/wiki.git", "push", "--quiet", str(place.remote), f"{pushed[0]}:refs/heads/main")
            assert len(added(PAGE, place.page())) == 1
        else:
            now = time.time()
            monkeypatch.setattr(time, "time", lambda: now + desk_answers.LATE_SECONDS + 1)
        answers.attempt(answers.send)
        labels = [read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())]
        assert labels == {"": ["Cancel"], "undo": [], "answer again": ["Cancel", "Keep"][not arrives:]}[then]
        assert answers.status()["problem"] is None and set(rows(answers).values()) <= {("in_wiki", None)}


@pytest.mark.parametrize("then", ["undo", "answer again"])
@pytest.mark.parametrize("who", ["an agent", "another answer"])
def test_a_push_cannot_arrive_once_the_branch_went_on_without_it(
    place: Place, monkeypatch: pytest.MonkeyPatch, then: str, who: str
) -> None:
    def lost(commit: str) -> bool:
        pushed.append(commit)
        raise GitProblem("offline", "nobody knows")

    pushed: list[str] = []
    with place.desk() as answers:
        key = ask(answers)
        with monkeypatch.context() as network:
            network.setattr(answers.clone, "push", lost)
            answers.attempt(answers.send)
        if then == "undo":
            answers.undo({"key": key})
        else:
            ask(answers, label="Keep")
        if who == "an agent":
            place.push({"notes.md": "more\n"})
        else:
            ask(answers, "old-lamp")
            answers.attempt(answers.send)
        answers.attempt(answers.send)
        # What was taken back is not held any longer, and the page has nothing left to say about it.
        assert answers.status()["problem"] is None and answers.status()["waiting"] == 0 and answers._due() == float("inf")
        assert key not in answers._entries
        late = subprocess.run(["git", "push", "--quiet", str(place.remote), f"{pushed[0]}:refs/heads/main"],
                              cwd=place.base / "state/wiki.git", capture_output=True)
        assert late.returncode != 0
        answers._download()
        labels = {read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())}
        assert "Cancel" not in {row["label"] for row in answers.status()["answers"] if row["code"] == "paid-plan"}
        assert labels == ({"Keep"} if then == "answer again" else set()) | ({"Cancel"} if who == "another answer" else set())


def test_a_branch_that_went_back_does_not_say_that_a_push_is_lost(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    def lost(commit: str) -> bool:
        raise GitProblem("offline", "nobody knows")

    first = place.head()
    place.push({"notes.md": "more\n"})
    with place.desk() as answers:
        key = ask(answers)
        monkeypatch.setattr(answers.clone, "push", lost)
        answers.attempt(answers.send)
        answers.undo({"key": key})
        git(place.remote, "update-ref", "refs/heads/main", first)  # whoever did it may put it forward again
        answers.attempt(answers.send)
        assert rows(answers) == {"paid-plan": ("undoing", None)} and answers.status()["problem"]["code"] == "late"


@pytest.mark.parametrize("then", ["", "undo", "answer again"])
def test_what_was_sent_right_before_a_crash_is_not_sent_twice(place: Place, monkeypatch: pytest.MonkeyPatch, then: str) -> None:
    def stopped(commit: str) -> bool:
        assert push(commit)
        raise SystemExit  # the branch has it, and nobody noted that

    with place.desk() as answers:
        key, push = ask(answers), answers.clone.push
        monkeypatch.setattr(answers.clone, "push", stopped)
        with pytest.raises(SystemExit):
            answers.send()
    assert len(added(PAGE, place.page())) == 1
    with place.desk() as answers:
        assert rows(answers) == {"paid-plan": ("saved", None)}
        if then == "undo":
            answers.undo({"key": key})
        elif then:
            ask(answers, label="Keep")
        answers.send()
        labels = [read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())]
        assert labels == {"": ["Cancel"], "undo": [], "answer again": ["Cancel", "Keep"]}[then]
        assert set(rows(answers).values()) <= {("in_wiki", None)}


def test_the_same_key_is_one_answer(place: Place) -> None:
    with place.desk() as answers:
        request = {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": mark(answers, "paid-plan"), "label": "Cancel"}
        answers.add(request)
        answers.add(request)
        answers.send()
        answers.add(request)
        assert rows(answers) == {"paid-plan": ("in_wiki", None)}
        with pytest.raises(Refused) as refused:
            answers.add({**request, "label": "Keep"})
        assert refused.value.code == "repeated_key"
        answers.send()
    assert len(added(PAGE, place.page())) == 1


def test_taken_back_while_it_was_being_sent(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        key = ask(answers)
        moving(answers, monkeypatch, lambda: answers.undo({"key": key}))
        answers.send()
        assert len(added(PAGE, place.page())) == 1 and rows(answers) == {"paid-plan": ("undoing", None)}
        answers.send()
        assert place.page() == PAGE and rows(answers) == {}


def test_taken_back_right_before_it_is_sent(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        key, commit = ask(answers), answers.clone.commit
        ask(answers, "old-lamp")

        def slow(*args: Any) -> str:
            monkeypatch.undo()
            answers.undo({"key": key})
            return commit(*args)

        monkeypatch.setattr(answers.clone, "commit", slow)
        answers.send()
        assert rows(answers) == {"old-lamp": ("in_wiki", None)} and len(added(PAGE, place.page())) == 1


def test_answered_again_while_it_was_being_sent(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        ask(answers)
        moving(answers, monkeypatch, lambda: ask(answers, label="Keep"))
        answers.send()
        assert [(row["label"], row["state"]) for row in answers.status()["answers"]] == [("Cancel", "in_wiki"), ("Keep", "saved")]
        answers.send()
        assert [read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())] == ["Cancel", "Keep"]


@pytest.mark.parametrize("arrived", [True, False])
@pytest.mark.parametrize("handled", [True, False])
def test_an_answer_that_was_already_changed_is_undone_too(
    place: Place, monkeypatch: pytest.MonkeyPatch, arrived: bool, handled: bool
) -> None:
    def unheard(commit: str) -> bool:
        if arrived:
            assert push(commit)
        raise GitProblem("offline", "nobody knows")

    with place.desk() as answers:
        key, push = ask(answers), answers.clone.push
        with monkeypatch.context() as network:
            network.setattr(answers.clone, "push", unheard)
            answers.attempt(answers.send)
        ask(answers, label="Keep")
        # A window that was open before does not know about the second answer.
        answers.undo({"key": key})
        assert [(row["label"], row["state"]) for row in answers.status()["answers"]] == [("Cancel", "undoing"), ("Keep", "saved")]
        page = PAGE
        if arrived and handled:
            line = read_answer_line(place)
            page = place.page().replace(line, f"{line}\n  - **Handled:** It ends on March 25. (2026-03-18, 09:40)")
            place.push({LIST: page})
        for _ in range(3):
            answers.attempt(answers.send)
        assert answers.status()["problem"] is None and answers.status()["waiting"] == 0
        if arrived and handled:  # it says why, and the second one waits for the owner to look at the item again
            assert [(row["state"], row["problem"]) for row in answers.status()["answers"]] == [("in_wiki", "handled"), ("refused", "changed")]
            assert place.page() == page
        else:
            assert [read_answer(line.strip()[2:]).label for line in added(PAGE, place.page())] == ["Keep"]
            assert rows(answers) == {"paid-plan": ("in_wiki", None)}


def test_two_desks_on_the_same_item(place: Place) -> None:
    with place.desk("one") as one, place.desk("two") as two:
        ask(one)
        ask(two, label="Keep")
        ask(two, "old-lamp")
        one.send()
        two.send()
        # The second one did not see the first answer, so the owner confirms. The other item is not held.
        assert rows(two) == {"paid-plan": ("refused", "changed"), "old-lamp": ("in_wiki", None)}
        assert [row["label"] for row in two.status()["answers"] if row["state"] == "refused"] == ["Keep"]
        ask(two, label="Keep")
        two.send()
        assert rows(two)["paid-plan"] == ("in_wiki", None) and len(added(PAGE, place.page())) == 3
        with pytest.raises(Refused, match="no answer of this desk"):
            one.undo({"key": two.status()["answers"][0]["key"]})


def test_two_desks_at_the_same_moment(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk("one") as one, place.desk("two") as two:
        ask(one)
        ask(two, label="Keep")
        moving(two, monkeypatch, one.send)
        two.send()
        assert rows(one) == {"paid-plan": ("in_wiki", None)} and rows(two) == {"paid-plan": ("refused", "changed")}
    assert len(added(PAGE, place.page())) == 1


@pytest.mark.parametrize(("page", "problem"), [
    (PAGE.replace("Keep the paid plan?", "Keep it for one more year?"), "changed"),
    (PAGE.replace("2026-03-25", "2026-03-24"), "changed"),
    (PAGE.replace("- **Paid", "- **Paid").replace("every year.", "every month."), "changed"),
    (PAGE.replace("  - **Question:** Keep", "  - **Handled:** It ended. (2026-03-18)\n  - **Question:** Keep"), "changed"),
    (re.sub(r"- \*\*2026-03-25(?s:.*?)(?=- \*\*Kitchen)", "", PAGE), "gone"),
    (PAGE.replace("3 of 12 months used", "4 of 12 months used").replace("https://example.org/plan", "https://example.org/other"), None),
    (PAGE.replace("- **Old lamp.**", "- **New one.** `new-one`, since 2026-03-18\n- **Old lamp.**"), None),
])
def test_an_item_that_changed_meanwhile(place: Place, page: str, problem: str | None) -> None:
    with place.desk() as answers:
        ask(answers)
        ask(answers, "kitchen-colour", text="the blue one")
        assert page != PAGE
        place.push({LIST: page})
        answers.send()
        assert rows(answers) == {"paid-plan": ("refused", problem) if problem else ("in_wiki", None), "kitchen-colour": ("in_wiki", None)}
        assert len(added(page, place.page())) == (1 if problem else 2)
        if problem:
            key = answers.status()["answers"][0]["key"]
            answers.undo({"key": key})
            assert "paid-plan" not in rows(answers)


def test_a_list_with_another_name(place: Place) -> None:
    with place.desk() as answers:
        ask(answers)
        moved = "memories/home/what-i-need.md"
        place.push({LIST: None, moved: PAGE, "wiki.config.yaml": place.config(lists=moved)})
        answers.send()
        assert len(added(PAGE, place.page(moved))) == 1 and rows(answers) == {"paid-plan": ("in_wiki", None)}


def test_the_page_keeps_its_mode(place: Place) -> None:
    git(place.agent, "update-index", "--chmod=+x", LIST)
    git(place.agent, "commit", "--quiet", "--message", "mode")
    git(place.agent, "push", "--quiet", "origin", "main")
    with place.desk() as answers:
        ask(answers)
        answers.send()
    assert len(added(PAGE, place.page())) == 1 and git(place.remote, "ls-tree", "main", LIST).startswith("100755")


def test_what_an_agent_handled_is_not_undone(place: Place) -> None:
    with place.desk() as answers:
        key = ask(answers)
        answers.send()
        line = read_answer_line(place)
        handled = place.page().replace(line, f"{line}\n  - **Handled:** It ends on March 25. (2026-03-18, 09:40)")
        answers.undo({"key": key})
        place.push({LIST: handled})  # at the same time
        answers.send()
        assert place.page() == handled and rows(answers) == {"paid-plan": ("in_wiki", "handled")}
        assert answers.status()["answers"][0]["undo"] is False
    with place.desk() as answers:  # it is told until the owner puts it away
        assert rows(answers) == {"paid-plan": ("in_wiki", "handled")}
        answers.undo({"key": key})
        assert rows(answers) == {} and answers._due() == float("inf")
        with pytest.raises(Refused) as refused:
            answers.undo({"key": key})
        assert refused.value.code == "handled"
        ask(answers, label="Keep")
        answers.send()
        assert len(added(handled, place.page())) == 1


OTHER = "- **New plan.** Another thing. `paid-plan`, since 2026-03-18\n"


@pytest.mark.parametrize("change", [
    lambda page: page.replace("`paid-plan`", "`plan-2026`"),
    lambda page: page.replace("- **2026-03-25", f"{OTHER}- **2026-03-25"),
    lambda page: page.replace("`paid-plan`", "`plan-2026`").replace("## Closed", f"{OTHER}\n## Closed"),
])
def test_an_answer_is_undone_also_when_its_item_has_another_code(place: Place, change: Any) -> None:
    with place.desk() as answers:
        keys = [ask(answers), ask(answers, "old-lamp")]
        answers.send()
        answers.undo({"key": keys[0]})
        place.push({LIST: change(place.page())})
        # The same words in the same minute are in another item, which keeps them.
        answers.send()
        assert len(added(change(PAGE), place.page())) == 1 and rows(answers) == {"old-lamp": ("in_wiki", None)}
        assert "`old-lamp`" in place.page().split(read_answer_line(place))[0].rstrip().split("\n")[-1]


TWIN = "- **Paid plan.** The one of the studio. `studio-plan`, since 2026-03-18\n"


@pytest.mark.parametrize("change", [
    # Two items have the title, and both have the words.
    lambda page: page.replace("`studio-plan`", "`house-plan`"),
    # Only the other one has it now, and it has its own answer.
    lambda page: page.replace("**Paid plan.** The one of the studio. `studio-plan`", "**House plan.** The one of the studio. `house-plan`"),
])
def test_of_two_items_that_may_have_the_answer_none_is_chosen(place: Place, monkeypatch: pytest.MonkeyPatch, change: Any) -> None:
    place.push({LIST: PAGE.replace("- **Kitchen", f"{TWIN}- **Kitchen")})
    git(place.root, "fetch", "--quiet")
    with place.desk() as answers:
        monkeypatch.setattr(answers, "_now", lambda: dt.datetime(2026, 3, 18, 9, 5))
        _first, second = ask(answers), ask(answers, "studio-plan")
        answers.send()
        answers.undo({"key": second})
        page = change(place.page())
        assert page.count(read_answer_line(place)) == 2
        place.push({LIST: page})
        answers.send()
        assert place.page() == page
        assert rows(answers) == {"paid-plan": ("in_wiki", None), "studio-plan": ("in_wiki", "gone")}


def test_an_answer_whose_item_has_another_code_is_still_shown(place: Place) -> None:
    with place.desk() as answers:
        key = ask(answers)
        answers.send()
        place.push({LIST: place.page().replace("`paid-plan`", "`plan-2026`")})
        answers._download()
        assert rows(answers) == {"plan-2026": ("in_wiki", None)}
        answers.undo({"key": key})
        assert "plan-2026" in answers.read()["front"]
        answers.send()
        assert place.page() == PAGE.replace("`paid-plan`", "`plan-2026`") and rows(answers) == {}


@pytest.mark.parametrize("change", [
    lambda page: re.sub(r"- \*\*2026-03-25(?s:.*?)(?=- \*\*Kitchen)", "", page),
    # Neither the code nor the title says that it is the same item, and the answer is still there.
    lambda page: page.replace("`paid-plan`", "`plan-2026`").replace("Paid plan", "The plan"),
    lambda page: page.replace("Paid plan", "The plan").replace("- **2026-03-25", f"{OTHER}- **2026-03-25"),
])
def test_what_could_not_be_undone_is_told_until_it_is_put_away(place: Place, change: Any) -> None:
    with place.desk() as answers:
        key = ask(answers)
        answers.send()
        answers.undo({"key": key})
        page = change(place.page())
        place.push({LIST: page})
        answers.send()
        assert place.page() == page and rows(answers) == {"paid-plan": ("in_wiki", "gone")}
        assert answers._due() == float("inf") and answers.status()["waiting"] == 0
        with contextlib.suppress(StopIteration):
            ask(answers)  # to answer the item of that code again is to know it
            assert rows(answers) == {"paid-plan": ("saved", None)}
            return
        answers.undo({"key": key})
        assert rows(answers) == {}
        with pytest.raises(Refused) as refused:
            answers.undo({"key": key})
        assert refused.value.code == "gone"


def test_an_answer_that_was_taken_back_needs_another_key(place: Place) -> None:
    with place.desk() as answers:
        request = {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": mark(answers, "paid-plan"), "label": "Cancel"}
        answers.add(request)
        answers.send()
        answers.undo({"key": request["key"]})
        with pytest.raises(Refused) as refused:
            answers.add(request)
        assert refused.value.code == "repeated_key"
        answers.send()
        assert place.page() == PAGE and rows(answers) == {}
        # Nothing here remembers it now, and the approved branch says that it was undone.
        answers.add(request)
        answers.send()
        assert len(added(PAGE, place.page())) == 1 and rows(answers) == {"paid-plan": ("in_wiki", None)}


def spoil(place: Place, what: str) -> None:
    """Empty one object in the copy of the desk, as a computer that lost its power may do."""
    copy = place.base / "state/wiki.git"
    if what == "all of it":
        return shutil.rmtree(copy)
    name = git(copy, "rev-parse", what)
    broken = copy / "objects" / name[:2] / name[2:]
    broken.chmod(0o600)
    broken.write_bytes(b"")


COPIED = ["all of it", "origin/main", "origin/main^{tree}", "origin/main:memories/home", f"origin/main:{LIST}", "origin/main:wiki.config.yaml",
          "origin/main~1", f"origin/main~1:{LIST}"]


@pytest.mark.parametrize(("what", "when"), [
    *((what, when) for what in COPIED for when in ("running", "started again")),
    ("origin/main:memories/home", "the branch moved"), (f"origin/main:{LIST}", "the branch moved"),
])
def test_a_copy_that_cannot_be_read_is_made_again(place: Place, what: str, when: str) -> None:
    page = PAGE.replace("Two samples", "Three samples")
    place.push({LIST: page})
    git(place.root, "fetch", "--quiet")
    with contextlib.ExitStack() as stack:
        answers = stack.enter_context(place.desk())
        answers._download()
        ask(answers)
        if when == "started again":
            stack.pop_all().close()
        spoil(place, what)
        if when == "started again":
            answers = stack.enter_context(place.desk())
        elif when == "the branch moved":
            page = page.replace("Three samples", "Four samples")
            place.push({LIST: page})
        assert answers.read()["answered"] == ["paid-plan"] and rows(answers) == {"paid-plan": ("saved", None)}
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}
        assert len(added(page, place.page())) == 1
        assert answers.read()["content"]["commit"] == git(place.remote, "rev-parse", "--short", "main")
        assert sorted(path.name for path in (place.base / "state").iterdir()) == ["answers.json", "lock", "wiki.git"]


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser opens any file")
@pytest.mark.parametrize("what", ["origin/main", "origin/main^{tree}", "origin/main:memories/home", f"origin/main:{LIST}"])
def test_a_file_of_the_copy_that_cannot_be_opened_is_not_a_wrong_password(place: Place, what: str) -> None:
    with place.desk() as answers:
        answers._download()
        ask(answers)
        copy = place.base / "state/wiki.git"
        name = git(copy, "rev-parse", what)
        (copy / "objects" / name[:2] / name[2:]).chmod(0)
        page = PAGE.replace("Two samples", "Three samples")
        place.push({LIST: page})
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}
        assert len(added(page, place.page())) == 1


@pytest.mark.parametrize(("said", "code"), [
    ("git@example.org: Permission denied (publickey).\nfatal: Could not read from remote repository.", "credential"),
    ('Load key "/home/dana/.ssh/id": Permission denied\ngit@example.org: Permission denied (publickey).', "credential"),
    ("remote: Permission denied\nfatal: unable to access the remote", "credential"),
    ("remote: Permission to dana/wiki.git denied to lee.\nfatal: The requested URL returned error: 403", "credential"),
    ("error: unable to open loose object 1a2b3c4d: Permission denied\nfatal: bad object 1a2b3c4d", "failed"),
    ("error: cannot lock ref 'refs/remotes/origin/main': Unable to create '/x/main.lock': Permission denied", "failed"),
    ("ssh: Could not resolve hostname example.org\nfatal: Could not read from remote repository.", "offline"),
])
def test_who_was_not_let_in(said: str, code: str) -> None:
    assert _reason(said).code == code


def test_the_thread_makes_the_copy_again_and_goes_back_to_it(place: Place) -> None:
    with place.desk() as answers:
        answers._download()
        spoil(place, f"origin/main:{LIST}")
    with place.desk() as answers:
        assert answers._pages is answers._person and answers.read()["front"]
        answers.start()
        until(lambda: answers._pages is answers._own)
        assert answers.read()["front"] and answers.status()["problem"] is None


def test_a_copy_that_cannot_be_read_waits_for_the_network(place: Place) -> None:
    with place.desk() as answers:
        ask(answers, "old-lamp")
        answers.send()
        git(place.root, "fetch", "--quiet")
        ask(answers)
        place.push({LIST: place.page().replace("Two samples", "Three samples")})
        answers._download()
        spoil(place, f"origin/main:{LIST}")
        away = place.remote.rename(place.base / "away.git")
        answers._own.close()  # the system took the pages that nobody changed for days
        for _ in range(2):
            # What the person has is older, and it has the list.
            assert answers.read()["answered"] == ["paid-plan", "old-lamp"] and rows(answers)["paid-plan"] == ("saved", None)
            answers.attempt(answers.send)
            assert answers.status()["problem"]["code"] == "offline"
        away.rename(place.remote)
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and set(rows(answers).values()) == {("in_wiki", None)}
        assert "Three samples" in place.page() and place.page().count("**Answered:**") == 2


def test_the_copy_is_tried_again_at_every_reading(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the network nothing makes the copy again, and the one of the desk may only have failed once."""
    def fails() -> None:
        raise RevisionError("not now")

    with place.desk() as answers:
        ask(answers)
        answers.send()
        place.remote.rename(place.base / "away.git")
        assert answers.status()["list"] is None
        with monkeypatch.context() as once:
            once.setattr(answers._own, "refresh", fails)
            assert answers._asked is True
            answers.attempt(answers._download, sending=False)
            # The person did not download the answer, and so the list is an old one. The page says so.
            assert answers.read()["answered"] == [] and answers.status()["list"] == "old"
            assert answers._asked is True  # the thread is asked for another copy, once
            answers._asked = False
            assert answers.read()["answered"] == [] and answers._asked is False
        assert answers.read()["answered"] == ["paid-plan"] and rows(answers) == {"paid-plan": ("in_wiki", None)}
        assert answers.status()["list"] is None


def test_what_a_stopped_computer_left_half_written_does_not_hold_the_answer(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    def stopped(commit: str) -> bool:
        made.append(commit)
        raise SystemExit

    made: list[str] = []
    with place.desk() as answers:
        ask(answers)
        monkeypatch.setattr(answers.clone, "push", stopped)
        with pytest.raises(SystemExit):
            answers.send()
    # The next try writes the same page, and Git does not write again what it thinks it has.
    spoil(place, f"{made[0]}:{LIST}")
    with place.desk() as answers:
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}
    assert len(added(PAGE, place.page())) == 1


def test_a_copy_that_a_stopped_computer_left_half_made_is_removed(place: Place, tmp_path: Path) -> None:
    state, others = place.base / "state", tmp_path / "others"
    with place.desk() as answers:
        ask(answers)
        answers._download()
    shutil.copytree(state / "wiki.git", state / "wiki-new.git")
    with place.desk() as answers:
        assert not (state / "wiki-new.git").exists() and answers.clone.ready
        answers.send()
    assert len(added(PAGE, place.page())) == 1
    # What is not a folder of the desk stays as it is.
    others.mkdir()
    (others / "notes.md").write_text("mine", encoding="utf-8")
    (state / "wiki-new.git").symlink_to(others)
    with place.desk():
        assert (state / "wiki-new.git").is_symlink() and (others / "notes.md").read_text(encoding="utf-8") == "mine"


def whole_copies(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The name of each copy that is downloaded from the beginning."""
    remote, made = Clone._remote, []

    def noted(clone: Clone, *args: str, **options: Any) -> tuple[int, str, str]:
        if options.get("seconds") == desk_clone.FIRST_SECONDS:
            made.append(clone.path.name)
        return remote(clone, *args, **options)

    monkeypatch.setattr(Clone, "_remote", noted)
    return made


@pytest.mark.parametrize("started", ["running", "started again"])
@pytest.mark.parametrize("name", ["wiki.git", "wiki-new.git"])
def test_a_link_in_the_place_of_the_copy_is_told_and_nothing_goes_into_what_it_points_to(
    place: Place, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, started: str
) -> None:
    state, others = place.base / "state", tmp_path / "others"
    others.mkdir()
    (others / "notes.md").write_text("mine", encoding="utf-8")
    (others / "packed-refs.lock").write_text("mine", encoding="utf-8")
    with contextlib.ExitStack() as stack:
        answers = stack.enter_context(place.desk())
        answers._download()
        ask(answers)
        if name == "wiki.git":
            shutil.rmtree(state / name)
        else:
            spoil(place, f"origin/main:{LIST}")
        (state / name).symlink_to(others)
        before = seen(others)
        if started == "started again":
            stack.pop_all().close()
            answers = stack.enter_context(place.desk())
        copies = whole_copies(monkeypatch)
        for _ in range(3):
            answers.attempt(answers.send)
        problem = answers.status()["problem"]
        assert problem["code"] == "failed" and f"{name} is a link" in problem["message"] and copies == []
        assert seen(others) == before and (state / name).is_symlink() and rows(answers) == {"paid-plan": ("saved", None)}
        # Once the person takes the link away, the answer goes.
        (state / name).unlink()
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}
        assert len(copies) == 1 and seen(others) == before


@pytest.mark.parametrize("started", ["running", "started again"])
@pytest.mark.parametrize("what", ["a file", "it cannot be moved"])
def test_a_copy_that_cannot_be_replaced_is_told_and_not_downloaded_each_time(
    place: Place, monkeypatch: pytest.MonkeyPatch, what: str, started: str
) -> None:
    copy, rename, held = place.base / "state/wiki.git", Path.rename, what != "a file"

    def cannot(path: Path, target: Path) -> Path:
        if held and path == copy:
            raise PermissionError(1, "Operation not permitted", str(path))
        return rename(path, target)

    with contextlib.ExitStack() as stack:
        answers = stack.enter_context(place.desk())
        answers._download()
        ask(answers)
        if what == "a file":
            shutil.rmtree(copy)
            copy.write_text("mine", encoding="utf-8")
        else:
            spoil(place, f"origin/main:{LIST}")
        monkeypatch.setattr(Path, "rename", cannot)
        if started == "started again":
            stack.pop_all().close()
            answers = stack.enter_context(place.desk())
        copies = whole_copies(monkeypatch)
        for _ in range(4):
            answers.attempt(answers.send)
        problem = answers.status()["problem"]
        assert problem["code"] == "failed" and str(copy) in problem["message"] and copies == []
        assert rows(answers) == {"paid-plan": ("saved", None)}
        held = False
        if what == "a file":
            assert copy.read_text(encoding="utf-8") == "mine"
            copy.unlink()
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and len(copies) == 1 and len(added(PAGE, place.page())) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser opens any folder")
@pytest.mark.parametrize("started", ["running", "started again"])
@pytest.mark.parametrize("folder", ["", "objects", "refs"])
def test_a_copy_that_lost_its_permissions_is_made_again_once(
    place: Place, monkeypatch: pytest.MonkeyPatch, folder: str, started: str
) -> None:
    with contextlib.ExitStack() as stack:
        answers = stack.enter_context(place.desk())
        answers._download()
        ask(answers)
        (place.base / "state/wiki.git" / folder).chmod(0)
        if started == "started again":
            stack.pop_all().close()
            answers = stack.enter_context(place.desk())
        copies = whole_copies(monkeypatch)
        for _ in range(3):
            answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}
        assert len(copies) == 1 and len(added(PAGE, place.page())) == 1
        assert sorted(path.name for path in (place.base / "state").iterdir()) == ["answers.json", "lock", "wiki.git"]


def test_a_problem_with_a_copy_that_can_be_read_does_not_download_it_again(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        ask(answers)
        answers._download()
        copy = answers.clone.path.stat().st_ino
        for step in (lambda: 1 / 0, lambda: place.remote.rename(place.base / "away.git"), answers.send):
            answers.attempt(step)
        assert answers.status()["problem"]["code"] == "offline" and answers.clone.path.stat().st_ino == copy


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("author", [
    "A <a@example.org> 1700000000 +051800", "A <a@example.org 1700000000 +0000", "A <a@example.org> 01700000000 +0000", "<a@example.org> 1700000000 +0000",
])
def test_an_old_commit_that_git_does_not_like_is_not_a_broken_copy(
    place: Place, monkeypatch: pytest.MonkeyPatch, author: str, known: bool
) -> None:
    """A history from many years and programs may have one, and to download it again brings it again."""
    head = place.head()
    old = f"tree {git(place.remote, 'rev-parse', 'main^{tree}')}\nparent {head}\nauthor {author}\ncommitter A <a@example.org> 1700000000 +0000\n\nold\n"
    made = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin", "--literally"], cwd=place.remote, input=old.encode(),
                          capture_output=True, check=True).stdout.decode().strip()
    git(place.remote, "update-ref", "refs/heads/main", made)
    place.push({"notes.md": "more\n"})
    if not known:  # another version of Git may say it in another way
        monkeypatch.setattr(desk_clone, "_FORM_RE", re.compile("(?!)"))
    with place.desk() as answers:
        ask(answers)
        answers._download()
        first, copies = answers.clone.path.stat().st_ino, []
        with monkeypatch.context() as network:
            network.setattr(answers.clone, "push", lambda commit: (_ for _ in ()).throw(GitProblem("offline", "nobody knows")))
            for _ in range(4):
                answers.attempt(answers.send)
                copies.append(answers.clone.path.stat().st_ino)
        assert answers.status()["problem"]["code"] == "offline" and rows(answers) == {"paid-plan": ("saved", None)}
        assert len(set(copies)) == 1 and (copies[0] == first) is known
        # What is broken after that is still made again.
        spoil(place, f"origin/main:{LIST}")
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and len(added(PAGE, place.page())) == 1


def test_an_answer_goes_to_the_address_where_the_person_pushes(place: Place) -> None:
    """A repository may be read at one address and take commits at another, as `git push` does by hand."""
    writes = place.base / "writes.git"
    git(place.base, "clone", "--quiet", "--bare", str(place.remote), str(writes))
    git(place.root, "remote", "set-url", "--push", "origin", "../writes.git")
    place.protect()  # the other address does not take commits
    with place.desk() as answers:
        ask(answers)
        answers.attempt(answers.send)
        assert place.page() == PAGE and len(added(PAGE, git(writes, "show", f"main:{LIST}") + "\n")) == 1
        assert rows(answers) == {"paid-plan": ("saved", None)}  # it counts only when the approved branch has it
        git(place.remote, "fetch", "--quiet", str(writes), "main:main")
        answers.attempt(answers.send)
        assert answers.status()["problem"] is None and rows(answers) == {"paid-plan": ("in_wiki", None)}


def test_answers_turned_off_in_the_approved_branch_stay_on_the_disk(place: Place) -> None:
    with place.desk() as answers:
        ask(answers)
        place.push({"wiki.config.yaml": place.config(answers="false")})
        answers.attempt(answers.send)
        assert answers.status()["problem"]["code"] == "off" and place.page() == PAGE
        with pytest.raises(Refused, match="answers are off"):
            ask(answers, "old-lamp")


# --- what may be answered -----------------------------------------------------


REFUSED = [
    ({"code": "no-such-item"}, "gone"), ({"code": "action-permit"}, "action_only"), ({"mark": "0" * 16 + "-" + "0" * 16}, "changed"),
    ({"mark": ""}, "changed"), ({"code": ""}, "bad_request"), ({"key": "1"}, "bad_request"), ({"key": "../x"}, "bad_request"),
    ({"label": ""}, "bad_request"), ({"label": "\u200e"}, "bad_request"), ({"label": 7}, "bad_request"), ({"text": ["x"]}, "bad_request"),
    ({"path": LIST}, "bad_request"), ({"day": "18/03/2026"}, "bad_request"), ({"day": "2026-02-30"}, "bad_request"),
    ({"time": "7h"}, "bad_request"),
    ({"text": "x" * 2001}, "too_long"), ({"label": "x" * 301}, "too_long"),
    ({"label": "Leave until"}, "past_day"), ({"label": "Leave until", "day": "2020-01-01"}, "past_day"), ({"code": "\ud800"}, "gone"),
]


def test_what_is_refused_is_not_kept(place: Place) -> None:
    with place.desk() as answers:
        request = {"key": str(uuid.uuid4()), "code": "paid-plan", "mark": mark(answers, "paid-plan"), "label": "Cancel"}
        for change, code in REFUSED:
            with pytest.raises(Refused) as refused:
                answers.add({**request, **change})
            assert refused.value.code == code, change
        assert rows(answers) == {} and not (place.base / "state/answers.json").exists()


def test_an_answer_that_the_disk_did_not_take_does_not_exist(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: Any) -> None:
        raise OSError("no space left")

    with place.desk() as answers:
        ask(answers)
        with monkeypatch.context() as disk:
            disk.setattr(desk_answers, "write_private", full)
            with pytest.raises(OSError):
                ask(answers, label="Keep")
            with pytest.raises(OSError):
                answers.undo({"key": answers.status()["answers"][0]["key"]})
        assert [row["label"] for row in answers.status()["answers"]] == ["Cancel"]


def test_an_answer_can_be_undone_after_the_desk_starts_again(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        key = ask(answers)
        answers.send()
    for _ in range(2):
        with place.desk() as answers:
            assert rows(answers) == {"paid-plan": ("in_wiki", None)} and answers._due() == float("inf")
            answers.retry()
    now = time.time()
    with monkeypatch.context() as later:
        later.setattr(time, "time", lambda: now + 91 * 86400)
        with place.desk() as answers:
            assert rows(answers) == {}  # it is no longer kept here, and stays in the wiki
    with place.desk() as answers:
        answers.undo({"key": key})
        answers.send()
    assert place.page() == PAGE


def test_what_the_answer_asked_for_goes_with_it(place: Place) -> None:
    with place.desk() as answers:
        ask(answers, day="2020-01-02", time="09:30", text="x" * 2000)
        answers.send()
        found = read_answer(added(PAGE, place.page())[0].strip()[2:])
        assert found and (found.day, found.time, len(found.text)) == (dt.date(2020, 1, 2), dt.time(9, 30), 2000)


WORD = "gira" + "ssol77"
NUMBER = "48" + "2913"
CARD = "7" + "31"
LONG = "4111 1111 " + "1111 1111"  # the number that every shop uses to try a payment
SECRETS = [
    f"a senha é {WORD}", f"senha: {WORD}", f"A senha do wifi é {WORD}, tá?", f"senha do wifi {WORD}", f"Senha nova = {WORD}",
    "a senha é gira" + "ssol", f"o código é {NUMBER}", f"código {NUMBER}", f"código de acesso: {NUMBER}",
    f"Chegou o código {NUMBER} agora",
    f"o código que recebi por SMS é {NUMBER}", f"o código foi 482 {NUMBER[3:]}", f"código 482 {NUMBER[3:]}", f"{NUMBER} é o código",
    "PIN 48" + "21", f"pin: {NUMBER}", f"token {WORD}", f"o token é {WORD}", f"chave {WORD}{NUMBER}", f"a chave da API é {WORD}",
    f"la contraseña es {WORD}",
    f"clave {NUMBER}", f"the password is {WORD}", f"my PIN is {NUMBER}", f"{NUMBER} is the code", f"veja https://example.org/x?token={WORD}",
    f"https://example.org/entrar?id=2&code={NUMBER}", f"https://example.org/#access_token={WORD}", "sk-" + "proj-aB3" + "-cd4_ef5-gh6-ij7",
    # What goes between the word and the value, and what follows it.
    "senha do gov.br: gira" + "ssol", f"senha do e-mail dana@example.org: {WORD}", f"senha do https://example.org/entrar: {WORD}",
    f"Senha - {WORD}", f"Senha – {WORD}", f"senha nova -> {WORD}", f"senha → {WORD}", f"mudei a senha para {WORD}",
    f"troquei a senha pra {WORD}", f"changed the password to {WORD}", f"la contraseña ahora es {WORD}, úsala",
    "minha senha é gira" + "ssol, pode usar", "a senha é gira" + "ssol e o usuário é dana", "the password is sun" + "flower and it works",
    f"senha padrão {WORD}", f"senha nova do wifi {WORD}", f"código gov.br {NUMBER}", f"código - {NUMBER}", f"use {WORD} como senha",
    f"use {WORD} as the password", f"{WORD} (senha)", f"{NUMBER} (código do gov.br)", f"usa {WORD} como contraseña",
    # The names that programs give.
    f"client_secret={WORD}", "client_secret=gira" + "ssol", f"apikey={WORD}", f"api_key: {WORD}", f"DB_PASSWORD={WORD}", f"access_token={WORD}",
    f"secret: {WORD}", f"minha_senha = {WORD}",
    # Short words, and the code of a card, which is a short number.
    f"cód. {NUMBER}", f"Cód.: {NUMBER}", f"o cod é {NUMBER}", f"cvv {CARD}", f"CVV: {CARD}", f"o CVC do cartão é {CARD}4", f"{CARD} é o cvv",
    f"cvv2 - {CARD}", f"código de segurança {CARD}", f"o código de segurança do cartão é {CARD}.", f"Cód. de segurança: {CARD}",
    f"el código de seguridad es {CARD}", f"the security code is {CARD}", f"{CARD} (código de segurança)",
    "senha: não sei, acho que gira" + "ssol", f"senha: não lembro se {WORD}",
    # CVC is also a travel agency. It is the code beside its number, or in a sentence about a card.
    f"CVC {CARD}", f"CVC: {CARD}, validade 12/28", f"CVC={CARD}", f"a CVC é {CARD}", f"o CVC é {CARD} e vence em 12/28", f"{CARD} é o CVC",
    f"{CARD} (CVC)", f"Cartão final 4321, CVC {CARD}, validade 12/28", f"meu cartão tem CVC {CARD}4 e vence logo", f"a CVC do cartão: {CARD}",
    f"el CVC es {CARD}, vence en diciembre", f"mi tarjeta tiene CVC {CARD} y vence pronto", f"the CVC is {CARD}, right?",
    f"my card has CVC {CARD} and expires soon", f"CVC {CARD}, validade 12/28", f"cvc {CARD} vence 12/28", f"CVC {CARD} exp 12/28",
    f"CVC - {CARD}", f"CVC – {CARD}", f"CVC -> {CARD}", f"CVC {CARD}, expires next year", f"CVC {CARD}. Validade 12/28",
    f"CVC {CARD}, válida hasta 12/28", f"CVC {CARD} caduca en diciembre", f"CVC {CARD}, valid until 12/28", f"CVC {CARD}4 val 12/28",
    f"CVC ({CARD}) 12/2028", f"CVC: é {CARD}, val. 12/28", f"a CVC {CARD}, validade 12/28", f"validade 12/28, CVC {CARD}, nome Dana",
    f"Cartão final 4321. CVC {CARD}, nome Dana", f"CVC number is {CARD}", f"o CVC número {CARD}", f"CVC {CARD}, 12-28",
    # Whose it is, when the sentence goes on after the number
    *(f"{whose} CVC {CARD}{after}" for whose, after in (
        ("meu", ", obrigado"), ("o", ", obrigado"), ("use o", " para pagar"), ("seu", " serve"), ("o", "4, obrigado"),
        ("my", ", thanks"), ("your", " works"), ("el", " para pagar"), ("mi", ", gracias"), ("su", ", gracias"), ("usa tu", " aquí"),
    )),
    # When the card expires, in other ways to write a month and a year, and on another line
    *(f"CVC {CARD}{after}" for after in (
        " 1228", " 12 28", " 12.28", " 122028", " 12 2028", " 03.2029", "4 1228", "4 12 28", ", nome Dana, 12 28", ", nome Dana\n1228",
        ", dezembro de 2028", ", dezembro de 28", ", dez/28", ", março 2029", ", marco de 2029", " diciembre de 2028", ", setiembre del 2028",
        ", December 2028", " Dec 2028, Dana", ", nome Dana\nvalidade 12/28", ", nome Dana\ncartão final 4321",
    )),
    f"cartão final 4321\nCVC {CARD}, nome Dana", f"tarjeta final 4321\nCVC {CARD}, nombre Dana", f"my card ends in 4321\nCVC {CARD}, name Dana",
    f"12 28, CVC {CARD}, nome Dana", f"dezembro de 2028, CVC {CARD}, nome Dana",
    f"CVC_{CARD}", f"cvc_{CARD}, Dana", f"CVC ({CARD})", f"CVC({CARD}), obrigado", f"{CARD} cvc", f"{CARD} CVC.",
    f"código de segurança do meu cartão novo {CARD}", f"código de segurança do Visa {CARD}", f"código de segurança do banco {CARD}", f"security code of the card {CARD}",
    "o código de segurança do prédio é 45" + "21", f"o código de segurança do prédio: {CARD}",
    # A short code that came, that lets somebody in or that says nothing else.
    "cód. 45" + "21", "Cód.: 45" + "21.", "cód. de verificação 45" + "21", "Cód. de acesso 45" + "21 chegou", "Chegou o cód. 45" + "21 agora",
    "cód. 45" + "21 veio por SMS", "o cód. do wifi é 45" + "21", "o código do pedido chegou, e o código do banco é 45" + "21",
    f"código do pedido 4521 e a senha é {WORD}",
    # After "cód." a number is a secret, unless the line says whose it is or that it was settled.
    *(line.format("48" + "21") for line in (
        "O cód. {} abre o portão da casa", "cód. {} do cofre", "digite o cód. {} para entrar no banco", "cód. {}3 do alarme",
        "el cód. {} abre la puerta", "cód. {} do Google", "Cód. {} vale 5 minutos", "cód. {} da tranca", "cód. {} já abre o portão",
        "cód. {} entregue ao porteiro", "cód. {} já foi trocado", "el cód. {} ya funciona", "cód. {} já foi pago e abre o portão",
        "cód. {} do pedido chegou por SMS", "código da reserva: {}, para abrir a porta", "the booking code {} opens the door",
        "código do cliente para entrar {}", "código de acesso do cliente {}", "o código do pedido é 4521 e o do cofre é {}",
        "el código de la reserva {} abre la puerta", "códigos reserva {}9921",
        "cód. {} resolvido: era o do portão", "o código do pedido chegou por SMS: {}13",
        # The code of a booking, of a client or of an order, in a line that has a door
        "código da reserva {} para a porta", "código da reserva {}, porta da frente", "código do cliente {} da porta", "wifi: código da reserva {}",
        "booking code {} for the front door", "código de la reserva {} para la puerta", "código da reserva {}, portão da garagem",
        "código do cliente {} na portaria", "código da reserva {}: cadeado", "o código da reserva é {}, na fechadura", "código da reserva {} para os portões",
        "gate: booking code {}", "the code of the booking is {}, for the lock", "customer code {} on the keypad", "booking code {} for both doors",
        "wi-fi, booking code {}", "garage: client code {}", "código de la reserva {} para el portón", "código de la reserva {}, garaje",
        "código de cliente {} para la cerradura", "candado: código de la reserva {}", "código do pedido {} deixaram na porta",
    )),
    # The number of a card.
    LONG, f"meu cartão é {LONG}", LONG.replace(" ", ""), f"tarjeta {LONG.replace(' ', '-')}, vence 12/28", f"card {LONG.replace(' ', '.')}",
    "3782 822463 " + "10005",
    *(f"meu cartão é {LONG.replace(' ', sign)}, vence 12/28" for sign in ("  ", "/", ",", "_", " - ", ", ", " / ", "|", "\t")),
    *(sign.join(groups) for sign in ("", " ", "  ", "/", ",", "_") for groups in (
        ("3782", "822463", "1000" + "5"), ("3056", "930902", "590" + "4"), ("3852", "000002", "323" + "7"), ("4222", "222", "222", "22" + "2"),
        ("4222", "2222", "2222", "2"), ("5555", "5555", "5555", "444" + "4"), ("6799", "9901", "0000", "0000", "01" + "9"),
    )),
    f"{LONG} 1228 {CARD}", f"pedido {LONG}", f"cartão {LONG}, 2028, 1234", "código de barras do cartão 4222222222" + "222",
    "sk-" + "ant-api03-" + "a1B2" * 8, "AK" + "IA" + "ABCDEFGH23456789", "gh" + "p_" + "a1B2c3D4e5" * 4, f"code:\u200b {NUMBER}",
]


@pytest.mark.parametrize("text", SECRETS)
def test_what_looks_like_a_secret(text: str) -> None:
    assert looks_secret(text) and looks_secret(f"Fiz.\n{text}\nPronto.")


def test_a_number_alone_is_a_secret_only_when_a_code_was_asked_for() -> None:
    assert looks_secret(NUMBER, "Qual é o código que chegou?") and looks_secret("48-29-13", "Which PIN works?")
    assert not looks_secret(NUMBER, "Quantos quilômetros o carro tem?") and not looks_secret("20/03/2026", "Quando chega o código?")
    assert not looks_secret("Pedi outro", "Qual é o código que chegou?")
    assert looks_secret(CARD, "Qual é o código de segurança do cartão?") and looks_secret(CARD + "4", "What is the CVV?")
    assert not looks_secret(CARD, "Qual é o código da sala?") and not looks_secret("20/03", "Quando chega o código de segurança?")
    assert looks_secret(CARD, "Qual é o CVC do cartão?") and looks_secret(CARD, "What is the CVC on the card?")
    assert not looks_secret("1450", "Viagem com a CVC: quanto custou?") and not looks_secret("4521", "Qual é o cód. do pedido?")
    assert not looks_secret("28013", "¿Cuál es el código postal?") and not looks_secret("90210", "What is the zip code?")
    assert not looks_secret("48291", "Qual é o código do cliente?") and not looks_secret("QB12345", "¿Cuál es el código de la reserva?")


@pytest.mark.parametrize(("text", "asked"), [
    (f"{WORD}, network Home", "What is the wifi password?"), (f"It is {WORD} with a capital G", "What is the wifi password?"),
    (f"rede Casa, {WORD}", "Qual é a senha do wifi?"), (f"Chegou agora: {NUMBER}", "Qual é o código que chegou?"),
    (f"{NUMBER} just now", "Which code did you get?"), ("48" + "21 ou 48" + "22", "Qual é o PIN?"),
    (f"Llegó el 20/03/2026: 482 {NUMBER[3:]}", "¿Cuál es el código?"), (f"R$ 45,00 {NUMBER}", "Qual é o código que chegou?"),
    (f"{CARD}, it expires soon", "What is the CVC?"), (f"o de trás é {CARD}", "Qual é o código de segurança do cartão?"),
])
def test_a_secret_among_other_words_is_refused_when_it_was_asked_for(text: str, asked: str) -> None:
    assert not looks_secret(text, "How did it go?") and looks_secret(text, asked) and looks_secret(f"Pronto.\n{text}", asked)


@pytest.mark.parametrize("text", [
    "Ainda não chegou, peça outro", "Chega em 20/03/2026, às 17h40", "Liguei no dia 2026-03-18 (14:30) e pedi outro", "Paguei R$ 1200 por ele", "I have 2 of them",
])
def test_words_a_date_or_a_price_may_answer_a_question_about_a_code(text: str) -> None:
    for asked in ("Quando chega o código que pedi?", "When does the password arrive?", "Quando chega o código de segurança do cartão?"):
        assert not looks_secret(text, asked)


@pytest.mark.parametrize(("text", "asked"), [
    (f"{CARD}1 no teclado", "Código do portão?"), (f"{NUMBER} acabou de aparecer", "Passe o código do SMS"),
    (f"{NUMBER} just now", "Can you share the SMS code?"), (f"{NUMBER} agora", "Código do SMS Qual é?"),
    (f"{NUMBER}, toque forte", "Gate code What is it?"), (f"{NUMBER} apareceu agora", "Preciso do código que apareceu no celular"),
    (f"É #{CARD}1 no teclado", "Qual é o código do portão?"), ("20" + "15, na porta da frente", "Qual é o PIN?"),
    ("Feito, ficou " + WORD, "Trocar a senha do wifi?"), ("Done, now it is " + WORD, "Change the wifi password?"),
    ("Listo, quedó " + WORD, "¿Cambiar la contraseña del wifi?"), (f"{WORD}, anotei aqui", "Renovar o token. Qual é o novo?"), (f"{NUMBER} na tela", "Qual é o código do app?"),
])
def test_a_secret_among_other_words_is_refused_however_it_was_asked_for(text: str, asked: str) -> None:
    assert not looks_secret(text, "How did it go?") and looks_secret(text, asked)


@pytest.mark.parametrize(("text", "asked"), [
    ("Veja a PR 1234 antes", "Revisar o código do jogo"), ("Compare with the 1500 lines of the old one", "Review the code of the app"),
    ("Apague os 1500 arquivos", "Limpar o código antigo"), ("A de 2019, que custou 1200 reais", "Qual chave do carro levar?"),
    ("Troco em 2027, veja a issue #1234", "Trocar a senha do portal?"), ("Sí, hasta 1200 pesos", "¿Compro la llave nueva?"),
    ("Sim, até 1º/04", "Renovar o token do GitHub?"), ("Sim, até 20-03-2026", "Renovar o token do GitHub?"),
    ("Yes, see https://github.com/example/app/pull/12", "Renew the token of the service?"), ("Sim, até 03/2027", "Trocar a senha?"),
    ("Sim, às 14:30h", "Trocar a senha?"), ("Entre 9h e 18h30min", "Trocar a senha?"), ("Yes, before 5:30pm", "Reset the password?"),
    ("Yes, March 20th", "Reset the password?"), ("Sí, el 20.03.2026", "¿Cambio la contraseña?"), ("Custa 1200,00", "Trocar a senha do portal?"),
    ("Até 20000 tokens", "Posso gastar mais tokens nesta tarefa?"), ("Use o GPT-5 para isso", "Os tokens acabaram. Qual modelo uso?"),
    ("Está no 1Password", "Onde está a senha do portal?"), ("O João, 11 98888-7777", "Quem tem a chave do apartamento?"),
    ("Entre 10h-12h", "Quando chega a chave nova?"), ("Between 10:00-12:00", "When does the new key arrive?"), ("Foi 1200€", "Quanto custou a chave nova?"),
    ("Publique a 12.0.1 hoje", "Qual versão do código publicar?"), ("Feito, ficou pronta em 20/03", "Trocar a senha do wifi?"),
    ("Chega às 14:30h de 20-03-2026, ou em março de 2027", "Quando chega a senha nova?"),
])
def test_a_number_that_says_what_it_is_does_not_answer_a_question_about_a_code(text: str, asked: str) -> None:
    assert not looks_secret(text, asked)


def test_what_only_goes_to_a_conversation_is_refused_when_it_is_the_code_itself() -> None:
    asked = "Which code did you get?"
    assert looks_secret(NUMBER, asked, kept=False) and not looks_secret(f"See the {NUMBER} lines", asked, kept=False)


@pytest.mark.parametrize("asked", ["What is the CVC?", "Qual é o CVC?", "¿Cuál es el CVC?", "Paid plan: CVC", "CVC (3 digits)?", "Qual é o valor do CVC?"])
def test_a_number_alone_is_the_code_of_the_card_when_a_question_asked_for_it(asked: str) -> None:
    assert all(looks_secret(text, asked) for text in ("12" + "3", CARD + "4", f"{CARD}.", f"é {CARD}", f"it's {CARD}"))
    assert not looks_secret("not now", asked) and not looks_secret("20/03", asked)


@pytest.mark.parametrize("asked", ["Pacote CVC: quanto custou?", "How much did the CVC trip cost?", "Falta pagar a CVC?", "¿Cuánto costó el viaje de CVC?"])
def test_a_number_alone_is_a_price_when_the_question_is_about_the_agency(asked: str) -> None:
    assert not looks_secret("1890", asked)


def test_a_number_that_answers_a_question_about_a_code_is_not_kept(place: Place) -> None:
    place.push({LIST: PAGE.replace("Keep the paid plan?", "Which code did you get?")})
    git(place.root, "fetch", "--quiet")
    with place.desk() as answers:
        with pytest.raises(Refused, match="was not kept"):
            ask(answers, label="", text=NUMBER)
        with pytest.raises(Refused, match="was not kept"):
            ask(answers, label="", text=f"{NUMBER}, on the phone")
        assert rows(answers) == {}


@pytest.mark.parametrize("text", [
    "já troquei a senha", "Trocar a senha até 20/03/2026", "a senha foi trocada ontem", "a senha vence às 17h40",
    "preciso de uma senha nova",
    "o código ainda não chegou", "peça outro código e me avise", "a chave está com o Lee", "leve a chave 2", "O token expirou",
    "o PIN eu mando por telefone", "the code did not arrive", "I changed the password on 2026-03-18", "la clave es hablar antes",
    "pay $40 with the key account", "resposta no item 12, dia 20/03", "liguei para o suporte às 9h10 e pedi o código",
    "https://example.org/plans?page=2&sort=price", "sk-learn e sk-image servem", "pague R$ 1.250,00",
    "troquei a senha em https://example.org/ajuda", "a senha eu mudo no gov.br. Falta isso: ligar para o Lee", "a senha - que já troquei - funciona",
    "o código do pedido - entrega 20/03/2026", "a chave - com o Lee", "mudei a senha para outra", "mandei a senha para o Lee",
    "a senha expira em 2027", "a chave fica no 1204", "peça o código até 17h40", "a senha mudou 2 vezes", "escolhi o azul como chave da sala",
    "keep it secret", "the secret is to start early", "o segredo é começar cedo, sem pressa", "a API key do projeto antigo já foi apagada",
    "paguei em 12/03/2026 (a senha mudou depois)", "Trocar a senha → feito", "usei 2 chaves (a chave nova é a azul)",
    "senha: não sei", "Senha do wifi: não lembro.", "contraseña: no sé", "Password: I don't know", "senha: ainda não sei",
    "a chave: R$ 45,00", "chave nova R$ 1200", "a cópia da chave é R$ 45,00", "chave - R$ 1.250,00", "a key $ 1200", "chave: 45,00",
    "o código de segurança ainda não chegou", "o cvv não aparece no cartão", "o cód. do pedido ainda não chegou", "o cvv mudou 2 vezes",
    "a sala 731 tem código de segurança", "o código de segurança venceu 2026-03-18",
    # A travel agency
    "Pacote da CVC sai 1890", "a CVC respondeu, 450 por dia", "CVC 3200 reais", "fechei com a CVC por 1890", "O pacote da CVC é 1890 por pessoa",
    "Pacote da CVC sai 1890 no cartão", "CVC 3200 reais no cartão", "CVC respondeu: 1890 à vista", "la CVC cuesta 1890 por persona",
    "the CVC trip costs 1890 in total", "Pagar a CVC 1890, vence 12/03", "o boleto da CVC 1890 vence dia 12", "a CVC - 1890 por pessoa",
    "CVC 3200 reais, vence 12/03", "CVC 3200, 10-15 dias de viagem", "a loja CVC número 731 fica no centro",
    "Paguei a CVC 450 em dezembro de 2026", "CVC 1890, dezembro de 2026", "CVC 1890, viagem em dezembro de 2026", "CVC 450 em dezembro de 2026",
    "CVC 450 por pessoa, dezembro de 2026", "CVC 450 para 10 de dezembro de 2026", "CVC 450, 10 dez 2026", "CVC 450, saída 10.12.2026",
    "CVC 1890, Decolar 1230", "a CVC 450, a Decolar 1230", "Viagem em março de 2027, CVC 450 por pessoa", "CVC 3200 trip in December 2026",
    "la CVC 450 por persona en diciembre de 2026", "Paguei no cartão.\nCVC 1890, hotel 450", "Paguei a CVC no cartão.\nO hotel saiu 450",
    "CVC 450, hotel 300\nO boleto vence dia 12", "CVC 1890, hotel 450\nO boleto vence 10/12",
    "opções: CVC (1890), Decolar (1750)", "CVC (450 por dia)", "a CVC (731) fica no centro", "paguei 450 CVC", "orçamento_CVC_2026.pdf",
    # The code of an order, of a product, of a client, of a booking, of a flight or of a place
    "O cód. do pedido é 4521", "O código do pedido é 452198", "Cód. 4521 já foi pago", "Cód. 4521 e cód. 4522 já foram pagos", "cód. barras 7891000",
    "código de barras: 7891000100103", "cód. do produto 88120", "código postal 28013", "o código de rastreio é QB123456789BR",
    "el cód. del pedido es 4521", "el código de barras 7891000", "el código de seguimiento es QB12345678", "the order code is 4521",
    "the code of the order is 4521", "zip code 90210", "the bar code is 7891000",
    "cód. 4521 do pedido", "cód. 88120 do produto", "código do cliente 48291", "o código da reserva é QB12345", "código do voo LA3456",
    "cód. CEP 01310100", "el código de cliente 48291", "el código de la reserva es QB12345", "the customer code is 48291",
    "the booking code is QB12345", "flight code LA3456", "Cód. 4521, 4522 e 4523 já foram pagos", "Cód. 4521 já paguei",
    "el cód. 4521 ya fue pagado", "cód. 4521 cancelado", "Cód. 4521 já foi pago no banco, é importante",
    "mandei o código do pedido 4521 por whats", "código do pedido 4521, entrar em contato com a loja",
    "código de segurança do prédio 101", "código de seguridad del edificio 101", "security code of the building 101",
    # Long numbers that are not the one of a card
    "pedido 4111 1111 1111 1112", "3520 0114 2001 6600 0187 5500 1000 0000 4611 7876 5432", "protocolo 2026031200001234",
    "+55 11 91234-5678", "whatsapp 5511912345678", "+49151123456" + "86", "4004-1234, 3003-4320", "(11) 3222-1111 / (11) 3222-2222",
    "processo 0001234-56.2026.8.26.0100", "código de barras: 4006381333931", "EAN 4000000000" + "006", "CNPJ 11.222.333/0001-81",
    "CNPJ 361234560001" + "97", "23793.38128 60007.827136 95000.063305 1 96610000005000", "2026, 2027, 2028 e 2029", "3000-3500, 4000-4500",
    "a senha está com o Lee, ligue às 9h10", "a chave do carro está na gaveta do quarto 12", "the key point is the price of 2026-03-18",
])
def test_an_ordinary_sentence_is_not_a_secret(text: str) -> None:
    assert not looks_secret(text)


# --- the folder of the person -------------------------------------------------


def seen(folder: Path) -> dict[str, tuple[bytes, float]]:
    return {str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mtime) for path in folder.rglob("*") if path.is_file()}


def test_the_folder_the_branch_and_the_index_of_the_person_stay_as_they_are(place: Place) -> None:
    git(place.root, "switch", "--quiet", "--create", "wiki/half-done")
    (place.root / LIST).write_text(PAGE.replace("Two samples", "Three samples"), encoding="utf-8")
    git(place.root, "add", LIST)
    (place.root / LIST).write_text("half written", encoding="utf-8")
    (place.root / "loose.md").write_text("not added", encoding="utf-8")
    hook = place.root / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="ascii")
    hook.chmod(0o755)
    (place.base.parent / "home").mkdir()
    # Also of every repository, and in the way of the newer versions of Git.
    (place.base.parent / "home/.gitconfig").write_text(
        f'[core]\n\thooksPath = {hook.parent}\n[hook "guard"]\n\tevent = pre-push\n\tcommand = exit 1\n', encoding="utf-8",
    )
    before = seen(place.root)
    with place.desk() as answers:
        key = ask(answers)
        answers.send()
        answers.undo({"key": key})
        answers.send()
        ask(answers, "old-lamp")
        answers.send()
    assert len(added(PAGE, place.page())) == 1 and seen(place.root) == before


def test_what_is_on_the_disk_is_only_for_this_user(place: Place) -> None:
    with place.desk() as answers:
        ask(answers)
        answers.send()
        answers.sessions.new_code()
        state = place.base / "state"
        assert stat.S_IMODE(state.stat().st_mode) == 0o700
        kept = [path for path in state.iterdir() if path.is_file() and path.name != "lock"]
        assert [path.name for path in kept] == ["answers.json"] and stat.S_IMODE(kept[0].stat().st_mode) == 0o600
        with pytest.raises(GitProblem, match="another desk of this computer"), place.desk():
            pass
    with place.desk():
        pass


# --- when it sends ------------------------------------------------------------


@pytest.mark.parametrize(("queued", "due"), [([100], 120), ([100, 115], 135), ([100, 115, 130, 145, 155], 160), ([], float("inf"))])
def test_soon_after_the_last_answer_and_not_long_after_the_first(place: Place, queued: list[float], due: float) -> None:
    with place.desk() as answers:
        for number, moment in enumerate(queued):
            answers._entries[str(number)] = Entry(str(number), "x", "", "", "", "", None, None, "", "", queued=moment)
        assert answers._due() == due


def until(check: Any, seconds: float = 20) -> None:
    last = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < last, "it did not happen"
        time.sleep(0.05)


def test_a_computer_that_slept_tries_soon(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    with place.desk() as answers:
        ask(answers)
        clock, tried = [time.time()], []

        def sleep(seconds: float | None) -> None:
            assert seconds and seconds <= 5
            clock[0] += 30_000 if not tried and clock[0] > begun + 60 else seconds

        def attempt(*_: Any) -> None:
            if answers._asked:  # the one of the start
                answers._asked = False
                answers._failures, answers._not_before = 9, clock[0] + 900
            else:
                tried.append((round(clock[0] - begun), answers._failures))
                answers._closing = True

        begun = clock[0]
        monkeypatch.setattr(desk_answers.time, "time", lambda: clock[0])
        monkeypatch.setattr(answers._bell, "wait", sleep)
        monkeypatch.setattr(answers, "attempt", attempt)
        answers._work()
        assert len(tried) == 1 and tried[0][0] >= 30_000 and tried[0][1] == 0


def test_the_thread_sends_by_itself_and_goes_on_after_a_problem(place: Place, monkeypatch: pytest.MonkeyPatch,
                                                                capfd: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(desk_answers, "QUIET_SECONDS", 0.2)
    with place.desk() as answers:
        answers.start()
        until(lambda: answers.clone.ready)
        monkeypatch.setattr(answers, "_prepare", lambda: 1 / 0)
        ask(answers)
        until(lambda: answers.problem)
        assert (answers.problem.code, str(answers.problem)) == ("failed", "division by zero")
        monkeypatch.undo()
        answers.retry()
        until(lambda: rows(answers) == {"paid-plan": ("in_wiki", None)})
        # To open the page brings what others changed, once a minute.
        place.push({LIST: place.page().replace("Old lamp", "Very old lamp")})
        titles = lambda: [item["title"] for item in answers.read()["items"]]  # noqa: E731
        assert "Very old lamp" not in titles()
        answers._downloaded = 0
        assert "Very old lamp" in titles()
    assert "ZeroDivisionError" in capfd.readouterr().err  # a defect of the program is not hidden
    assert not answers._thread.is_alive()


def test_a_slow_download_signals_completion_while_the_previous_revision_is_readable(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    with place.desk() as answers:
        before = answers._download()
        assert not answers.status().get("checking")
        place.push({LIST: place.page().replace("Old lamp", "Very old lamp")})
        entered, release = threading.Event(), threading.Event()
        download = answers.clone.download

        def slow():
            entered.set()
            assert release.wait(timeout=20)
            return download()

        monkeypatch.setattr(answers.clone, "download", slow)
        answers.start()
        try:
            assert entered.wait(timeout=20)
            status = answers.status()
            assert status["checking"] and status["list"] is None
            assert before.startswith(status["commit"])
        finally:
            release.set()
        until(lambda: not answers.status().get("checking"))
        assert not before.startswith(answers.status()["commit"])


def test_a_reading_at_the_end_of_a_try_that_failed_gets_another_try(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    away = place.remote.rename(place.base / "away.git")
    monkeypatch.setattr(desk_answers, "READ_WAIT_SECONDS", 0)
    with place.desk() as answers:
        mend = answers.clone.mend

        def slow() -> bool:
            """The network is back, and the page is opened, while the desk still looks at its copy."""
            monkeypatch.setattr(answers.clone, "mend", mend)
            away.rename(place.remote)
            answers._downloaded = 0
            answers.read()
            return mend()

        monkeypatch.setattr(answers.clone, "mend", slow)
        answers.start()
        until(lambda: (now := answers.status())["list"] is None and now["problem"] is None)


@pytest.mark.parametrize("waits", [True, False])
@pytest.mark.parametrize("back", [True, False])
def test_to_try_again_while_a_try_fails_gets_another_try(place: Place, monkeypatch: pytest.MonkeyPatch, waits: bool, back: bool) -> None:
    """Also when no answer waits. If the network is not back, the next try says so."""
    monkeypatch.setattr(desk_answers, "QUIET_SECONDS", 0)
    away = place.base / "away.git"
    with place.desk() as answers:
        answers.start()
        until(lambda: answers.clone.ready and not answers._asked)
        place.remote.rename(away)
        mend, asked, looks = answers.clone.mend, threading.Event(), []

        def slow() -> bool:
            """The person tries again while the desk still looks at its copy."""
            monkeypatch.setattr(answers.clone, "mend", mend)
            if back:
                away.rename(place.remote)
            answers.retry()
            looks.append(answers._looks)
            asked.set()
            return mend()

        monkeypatch.setattr(answers.clone, "mend", slow)
        if waits:
            ask(answers)
        else:
            answers._downloaded = 0
            answers.read()
        assert asked.wait(20)
        until(lambda: answers._looks > looks[0])
        if back:
            until(lambda: answers.status()["waiting"] == 0 and answers.status()["problem"] is None)
            assert rows(answers) == ({"paid-plan": ("in_wiki", None)} if waits else {})
        else:
            until(lambda: answers.problem and answers.problem.code == "offline")


def test_the_index_of_the_items_follows_the_day_of_the_owner(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    """Issue #563: the machine is a day ahead of the owner, in Bogota. The index changes with the day of the owner."""
    utc = {"now": dt.datetime(2026, 3, 26, 2, 0, tzinfo=dt.timezone.utc)}  # 21:00 of the 25th in Bogota

    class Machine(dt.date):
        @classmethod
        def today(cls) -> dt.date:
            return dt.date(2026, 3, 26)

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> dt.datetime:
            return utc["now"].astimezone(tz) if tz else utc["now"].replace(tzinfo=None)

    monkeypatch.setattr(desk_answers, "dt", SimpleNamespace(**{**vars(dt), "date": Machine, "datetime": Clock}))
    built: list[int] = []
    with place.desk() as answers:
        answers.read()  # the pages are there, and the index of the 25th
        answers._index()
        build = answers._build
        monkeypatch.setattr(answers, "_build", lambda *args, **kwargs: built.append(1) or build(*args, **kwargs))
        answers._index()
        assert built == []
        utc["now"] = dt.datetime(2026, 3, 26, 6, 0, tzinfo=dt.timezone.utc)  # the 26th has begun in Bogota too
        answers._index()
        assert built == [1]
