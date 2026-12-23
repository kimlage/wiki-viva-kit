"""What Git tells about the answers in a list: a range that only has answers, and an answer that is gone."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from test_today import Wiki, line, run
from test_today_answers import HANDLED, said
from wiki_core import git_env
from wiki_core.today_history import ANSWER_TRAILER, only_answers

VIOLIN, HOSE = line("Violin", "violin"), line("Hose", "hose")
YES, NO = said("yes"), said("no", "Keep it")


class Repository(Wiki):
    """The small invented wiki, with its commits."""

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=Example", "-c", "user.email=example@example.org", "-c", "commit.gpgSign=false", *args],
            cwd=self.root, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def commit(self, message: str = "change") -> str:
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--message", message)
        return self.git("rev-parse", "HEAD")

    def answers(self, *lines: str, message: str = "change") -> str:
        self.requests(*lines)
        return self.commit(message)


@pytest.fixture
def wiki(tmp_path: Path) -> Repository:
    made = Repository(tmp_path)
    made.git("init", "--quiet", "--initial-branch=main")
    made.answers(VIOLIN, HOSE)
    return made


def use_older_git(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git learned ``--no-lazy-fetch`` in 2.45, and an older one stops at an option that it does not know."""
    older = folder / "older/git"
    older.parent.mkdir()
    refuses = 'for each in "$@"; do [ "$each" = "--no-lazy-fetch" ] && exit 129; done'
    older.write_text(f'#!/bin/sh\n{refuses}\nexec "{shutil.which("git")}" "$@"\n', encoding="utf-8")
    older.chmod(0o755)
    monkeypatch.setattr(git_env, "resolved_git_executable", lambda: str(older))


# --- a range that only has answers --------------------------------------------


def test_an_older_git_finds_the_same(wiki: Repository, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    use_older_git(wiki.root / ".git", monkeypatch)
    wiki.answers(VIOLIN, YES, HOSE)
    assert only_answers(wiki.root, "HEAD~1..HEAD") == (1, 0, []) and check(wiki, capsys) == (0, [])
    wiki.answers(VIOLIN, HOSE)
    code, [lost] = check(wiki, capsys)
    assert code == 1 and "is gone, and nobody undid it: Violin" in lost
    # It cannot promise that it downloads nothing, and says so instead of reading.
    wiki.git("config", "remote.origin.promisor", "true")
    code, out, _err = run(wiki, capsys, "--check")
    assert code == 0 and "the history of this list could not be read" in out


def test_a_range_with_answers_and_nothing_else(wiki: Repository, capsys: pytest.CaptureFixture[str]) -> None:
    first = wiki.git("rev-parse", "HEAD")
    wiki.answers(VIOLIN, YES, HOSE)
    second = wiki.answers(VIOLIN, YES, HOSE, said("[a](b.md)\n& c"), NO)
    assert only_answers(wiki.root, f"{first}..{second}") == (3, 0, [])
    third = wiki.answers(VIOLIN, HOSE, NO)
    assert only_answers(wiki.root, f"{second}..{third}") == (0, 2, [])
    assert only_answers(wiki.root, f"{first}..main") == (1, 0, []) and only_answers(wiki.root, "main..main") == (0, 0, [])
    assert run(wiki, capsys, "--only-answers", f"{first}..main") == (
        0, f"Between {first}..main there is nothing but answers: 1 in and 0 out.\n", "",
    )


@pytest.mark.parametrize("change", [
    lambda wiki: wiki.requests(line("Violin", "violin", "2026-03-20"), YES, HOSE),
    lambda wiki: wiki.requests(VIOLIN, YES, HANDLED, HOSE),
    lambda wiki: wiki.requests(VIOLIN, YES + " and more", HOSE),
    lambda wiki: wiki.requests(VIOLIN, YES, HOSE, updated_at="2026-03-19"),
    lambda wiki: (wiki.requests(VIOLIN, YES, HOSE), (wiki.root / "memories/home/requests.md").chmod(0o755)),
    lambda wiki: (wiki.root / "memories/home/requests.md").unlink(),
])
def test_any_other_change_to_a_list_is_named(wiki: Repository, change) -> None:
    change(wiki)
    wiki.commit()
    came, went, others = only_answers(wiki.root, "HEAD~1..HEAD")
    assert others == ["memories/home/requests.md"]


OPEN = "- **Violin.** It is out of tune,\n  since the winter. `violin`, since 2026-03-10"


@pytest.mark.parametrize("before, after", [
    ([OPEN, HOSE], [OPEN.replace("\n", f"\n{YES}\n"), HOSE]),  # inside the text of the item, which loses its code
    ([VIOLIN, "", "Some words."], [VIOLIN, "", "Some words.", YES]),
    ([VIOLIN, "", "| Code | Closed |", "|---|---|", "| `hose` | 2026-03-17 |"],
     [VIOLIN, "", "| Code | Closed |", "|---|---|", YES, "| `hose` | 2026-03-17 |"]),
])
def test_an_answer_that_is_not_in_its_place_is_another_change(wiki: Repository, before: list[str], after: list[str]) -> None:
    wiki.answers(*before)
    wiki.answers(*after)
    assert only_answers(wiki.root, "HEAD~1..HEAD")[2] == ["memories/home/requests.md"]


def test_an_answer_in_the_header_of_the_page_is_another_change(wiki: Repository) -> None:
    page = wiki.root / "memories/home/requests.md"
    for tags in ("  - garden", f"  - garden\n{YES}"):
        wiki.requests(VIOLIN)
        page.write_text(page.read_text(encoding="utf-8").replace("---\n", f"---\ntags:\n{tags}\n", 1), encoding="utf-8")
        wiki.commit()
    assert only_answers(wiki.root, "HEAD~1..HEAD")[2] == ["memories/home/requests.md"]


def test_an_answer_that_goes_to_another_item_is_counted(wiki: Repository) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.answers(VIOLIN, HOSE, YES)
    assert only_answers(wiki.root, "HEAD~1..HEAD") == (1, 1, [])


def test_a_change_to_any_other_file_is_named(wiki: Repository, capsys: pytest.CaptureFixture[str]) -> None:
    wiki.page("home/notes.md", "page_type: context_note", YES + "\n")
    wiki.write("wiki.config.yaml", (wiki.root / "wiki.config.yaml").read_text(encoding="utf-8") + "# note\n")
    wiki.answers(VIOLIN, YES, HOSE)
    assert only_answers(wiki.root, "HEAD~1..HEAD") == (1, 0, ["memories/home/notes.md", "wiki.config.yaml"])
    code, out, _err = run(wiki, capsys, "--only-answers", "HEAD~1..HEAD")
    assert code == 1 and "memories/home/notes.md, wiki.config.yaml" in out


def test_the_lists_are_the_ones_of_the_last_commit(wiki: Repository) -> None:
    # A page that stops being a list cannot take answers, whatever the files of this folder say.
    config = (wiki.root / "wiki.config.yaml").read_text(encoding="utf-8")
    wiki.write("wiki.config.yaml", config.replace("home/requests.md", "home/other.md"))
    wiki.commit()
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.write("wiki.config.yaml", config)
    assert only_answers(wiki.root, "HEAD~1..HEAD")[2] == ["memories/home/requests.md"]


@pytest.mark.parametrize("revisions", ["HEAD..HEAD~1", "HEAD~1...HEAD", "HEAD", "..HEAD", "HEAD..", "HEAD..none", "--all..HEAD", "a..b..c"])
def test_a_range_that_does_not_say_what_came_after_is_refused(
    wiki: Repository, capsys: pytest.CaptureFixture[str], revisions: str
) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    code, out, err = run(wiki, capsys, f"--only-answers={revisions}")
    assert (code, out) == (2, "") and err.startswith("ERROR: ")


# --- an answer that is gone ---------------------------------------------------


def check(wiki: Repository, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, list[str]]:
    code, out, _err = run(wiki, capsys, "--check", *args)
    return code, [row for row in out.splitlines() if "nobody undid it" in row]


def test_an_answer_that_is_gone_from_an_open_item_is_an_error(
    wiki: Repository, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki.answers(VIOLIN, YES, HOSE, NO)
    assert check(wiki, capsys) == (0, [])
    wiki.answers(VIOLIN, HOSE, NO)
    lost = ["ERROR memories/home/requests.md:7: an answer that was in this open item is gone, and nobody undid it: Violin"]
    assert check(wiki, capsys) == (1, lost) == check(wiki, capsys, "--ref", "main")
    # The words of the owner cannot be written again by somebody else.
    wiki.answers(VIOLIN, said("yes, but later"), HOSE, NO)
    assert check(wiki, capsys) == (1, lost)
    # It counts for the item, wherever the item is now, and it is enough to put the line back.
    wiki.answers("## This week", "", HOSE, NO, line("The old violin", "violin", "2026-03-20"), YES, said("yes, but later"))
    assert check(wiki, capsys) == (0, [])


def test_an_answer_may_go_with_its_item_or_be_undone(wiki: Repository, capsys: pytest.CaptureFixture[str]) -> None:
    wiki.answers(VIOLIN, YES, HOSE, NO)
    wiki.answers(HOSE, NO, "", "| Code | Item | Closed | Evidence |", "|---|---|---|---|", "| `violin` | Violin | 2026-03-18 | Seen. |")
    assert check(wiki, capsys) == (0, [])
    wiki.answers(HOSE, message=f"Undo\n\n{ANSWER_TRAILER}: desk")
    assert check(wiki, capsys) == (0, [])


def test_an_item_that_was_closed_may_open_again_with_the_same_code(
    wiki: Repository, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.answers(VIOLIN, YES, HANDLED, HOSE)
    closed = ["", "| Code | Item | Closed | Evidence |", "|---|---|---|---|", "| `violin` | Violin | 2026-03-18 | Seen. |"]
    wiki.answers(HOSE, *closed)
    wiki.answers(HOSE, line("Violin again", "violin"), *closed)
    assert check(wiki, capsys) == (0, [])
    # What was said about the new one is looked for like any other.
    wiki.answers(HOSE, line("Violin again", "violin"), NO, *closed)
    wiki.answers(HOSE, line("Violin again", "violin"), *closed)
    assert check(wiki, capsys)[0] == 1


CLOSED = ["", "| Code | Item | Closed | Evidence |", "|---|---|---|---|", "| `violin` | Violin | 2026-03-18 | Seen. |"]


def test_an_answer_is_looked_for_in_the_item_that_took_another_code(wiki: Repository, capsys: pytest.CaptureFixture[str]) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.answers(line("Violin", "old-violin"), HOSE)
    lost = ["ERROR memories/home/requests.md:7: an answer that was in this open item is gone, and nobody undid it: Violin"]
    assert check(wiki, capsys) == (1, lost)
    # It is enough to put the line back, and then it is an answer of the new code.
    wiki.answers(line("Violin", "old-violin"), YES, HOSE)
    assert check(wiki, capsys) == (0, [])
    wiki.answers(HOSE)
    assert check(wiki, capsys) == (0, [])


@pytest.mark.parametrize("after", [
    [line("Violin", "old-violin"), YES, HOSE],  # the line went with it
    [line("Violin", "violin-april"), HOSE, *CLOSED],  # one was closed, and the next one opened
    [line("Viola", "viola"), HOSE],  # another item
])
def test_a_new_item_does_not_owe_the_answer_of_another(wiki: Repository, capsys: pytest.CaptureFixture[str], after: list[str]) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.answers(*after)
    assert check(wiki, capsys) == (0, [])


@pytest.mark.parametrize("page", ["home/requests.md", "studio/requests.md"])
def test_the_row_of_a_closed_item_may_come_later(tmp_path: Path, capsys: pytest.CaptureFixture[str], page: str) -> None:
    wiki = Repository(tmp_path, lists=["memories/home/requests.md", "memories/studio/requests.md"])
    wiki.git("init", "--quiet", "--initial-branch=main")
    wiki.requests(HOSE, path="studio/requests.md")
    wiki.answers(VIOLIN, YES)
    wiki.answers(line("Violin", "violin-april"))
    assert check(wiki, capsys)[0] == 1
    if page.startswith("studio"):
        wiki.requests(HOSE, *CLOSED, path=page)
        wiki.commit()
    else:
        wiki.answers(line("Violin", "violin-april"), *CLOSED)
    assert check(wiki, capsys) == (0, []) == check(wiki, capsys, "--ref", "main")
    # What is said about the next one, and then lost, is still looked for.
    wiki.answers(line("Violin", "violin-april"), NO, *CLOSED)
    wiki.answers(line("Violin", "violin-april"), *CLOSED)
    assert check(wiki, capsys)[0] == 1


def test_an_item_with_the_same_title_that_was_already_there_does_not_owe_it(
    wiki: Repository, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki.answers(VIOLIN, YES, line("Violin", "other-violin"), HOSE)
    wiki.answers(line("Violin", "other-violin"), HOSE)
    assert check(wiki, capsys) == (0, [])


def test_an_undone_answer_is_not_looked_for_in_another_code(wiki: Repository, capsys: pytest.CaptureFixture[str]) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.answers(VIOLIN, HOSE, message=f"Undo\n\n{ANSWER_TRAILER}: desk")
    wiki.answers(line("Violin", "old-violin"), HOSE)
    assert check(wiki, capsys) == (0, [])


def test_an_item_that_goes_to_another_list_is_not_closed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wiki = Repository(tmp_path, lists=["memories/home/requests.md", "memories/studio/requests.md"])
    wiki.git("init", "--quiet", "--initial-branch=main")
    wiki.requests(HOSE, path="studio/requests.md")
    wiki.answers(VIOLIN, YES)
    wiki.requests(HOSE, VIOLIN, path="studio/requests.md")
    wiki.answers("Nothing here.")
    code, lost = check(wiki, capsys)
    assert code == 1 and "memories/studio/requests.md" in lost[0]


def test_an_answer_on_its_way_out_of_the_folder_is_seen_before_the_commit(
    wiki: Repository, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.requests(VIOLIN, HOSE)
    assert check(wiki, capsys)[0] == 1 and check(wiki, capsys, "--ref", "main")[0] == 0


def test_an_answer_lost_in_a_conflict_is_found(wiki: Repository, capsys: pytest.CaptureFixture[str]) -> None:
    wiki.git("switch", "--quiet", "--create", "wiki/title")
    wiki.answers(line("Old violin", "violin"), HOSE)
    wiki.git("switch", "--quiet", "main")
    wiki.answers(VIOLIN, YES, HOSE)
    # The merge keeps the side of the proposal, and so the answer is gone from the approved branch.
    wiki.git("merge", "--quiet", "--strategy-option=theirs", "wiki/title", "--message", "Merge")
    wiki.requests(line("Old violin", "violin"), HOSE)
    wiki.git("add", "--all")
    wiki.git("commit", "--quiet", "--amend", "--no-edit")
    code, lost = check(wiki, capsys)
    assert code == 1 and lost[0].endswith("Old violin")


def test_a_history_that_is_not_all_here_does_not_hide_the_other_problems(
    wiki: Repository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki.answers(VIOLIN, YES, HOSE)
    wiki.answers(VIOLIN, YES, HOSE, "- **No code.** Text.")
    wiki.git("config", "uploadpack.allowFilter", "true")
    part = Repository.__new__(Repository)
    part.root = tmp_path / "part"
    wiki.git("clone", "--quiet", "--filter=blob:none", f"file://{wiki.root}", str(part.root))
    code, out, err = run(part, capsys, "--check")
    assert (code, err) == (1, "") and "this item has no code" in out
    assert "WARNING memories/home/requests.md:1: the history of this list could not be read" in out
    code, out, err = run(part, capsys, "--only-answers", "HEAD~2..HEAD~1")
    assert (code, out) == (2, "") and err.startswith("ERROR: ")


def test_a_folder_without_git_is_still_checked(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wiki = Wiki(tmp_path)
    wiki.requests(VIOLIN, YES)
    code, out, err = run(wiki, capsys, "--check")
    assert (code, err) == (0, "") and "1 item" in out
