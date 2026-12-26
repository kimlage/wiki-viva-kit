"""Tests for scripts/wiki_action.py: the actions in any state, and one change through the writer of the board."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import wiki_action  # noqa: E402
from wiki_core.action_queue import read_queue  # noqa: E402
from wiki_core.action_transition import action_transition_diagnostics  # noqa: E402
from wiki_core.frontmatter import parse_frontmatter  # noqa: E402

PRUNE, WATER = "memories/garden/actions/prune.md", "memories/garden-shed/actions/water.md"


def action(name: str, state: str, **fields: str) -> str:
    header = {"page_id": f"action-{name}", "page_type": "action", "title": name.capitalize(), "updated_at": "2026-01-02",
              "action_state": state, **fields}
    return "---\n" + "".join(f"{key}: {value}\n" for key, value in header.items()) + f"---\n\n# {name.capitalize()}\n\nThe text.\n"


@pytest.fixture()
def wiki(tmp_path, monkeypatch):
    pages = {
        "wiki.config.yaml": "repo_id: synthetic-garden\n",
        PRUNE: action("prune", "open", next_action="Prune the apple tree"),
        WATER: action("water", "done", completed_at="2026-01-02T10:00:00Z", completion_receipt="Watered on Friday"),
        "memories/garden/actions/index.md": "---\npage_id: actions\npage_type: context_hub\n---\n\n# Actions\n",
    }
    for name, text in pages.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(wiki_action, "ROOT", tmp_path)
    return tmp_path


def test_the_list_has_the_actions_in_any_state_and_the_queue_only_the_active_ones(wiki, capsys):
    assert wiki_action.main(["list"]) == 0
    listed = capsys.readouterr()
    assert [line.split() for line in listed.out.splitlines()] == [["open", "action-prune", PRUNE], ["done", "action-water", WATER]]
    assert listed.err == "2 action(s)\n"

    assert wiki_action.main(["list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [row for row in rows if row["state"] == "open"] == read_queue(wiki)[0] == [
        {"page_id": "action-prune", "path": PRUNE, "title": "Prune", "state": "open", "next_action": "Prune the apple tree"}]
    assert wiki_action.main(["list", "--state", "done", "--state", "blocked"]) == 0
    assert capsys.readouterr().out.split() == ["done", "action-water", WATER]


def test_the_list_says_which_actions_are_wrong_and_still_shows_the_others(wiki, capsys):
    (wiki / WATER).write_text(action("water", "someday"), encoding="utf-8")
    assert wiki_action.main(["list"]) == 1
    listed = capsys.readouterr()
    assert "action-prune" in listed.out and "someday" in listed.out
    assert f"ERROR: {WATER}: invalid action_state\n" in listed.err


@pytest.mark.parametrize("name", [PRUNE, "action-prune"])
def test_a_change_goes_through_the_writer_and_leaves_its_receipt(wiki, capsys, name):
    before = (wiki / PRUNE).read_text(encoding="utf-8")
    call = ["transition", name, "blocked", "--reason", "It rained", "--next-action", "Prune when it is dry",
            "--blocked-by", "action-water", "--blocker-reason", "The ground is wet"]
    assert wiki_action.main(call) == 0
    after = (wiki / PRUNE).read_text(encoding="utf-8")
    header, body = parse_frontmatter(after)
    receipt = header["action_state_history"][-1]
    assert capsys.readouterr().out == f"{PRUNE}: open -> blocked ({receipt['receipt_id']})\n"
    assert (header["action_state"], header["next_action"], header["blocked_by"]) == (
        "blocked", "Prune when it is dry", ["action-water"])
    assert body == parse_frontmatter(before)[1]
    assert action_transition_diagnostics(before, after) == ()


@pytest.mark.parametrize("state", ["in_progress", "open"])
def test_the_text_changes_with_the_state_or_alone(wiki, tmp_path, state):
    before = (wiki / PRUNE).read_text(encoding="utf-8")
    text = tmp_path / "text.md"
    text.write_text("# Prune\n\nThe saw is sharp.\n\n\n", encoding="utf-8")
    assert wiki_action.main(["transition", "action-prune", state, "--reason", "The saw came back", "--body-file", str(text)]) == 0
    after = (wiki / PRUNE).read_text(encoding="utf-8")
    assert after.endswith("\n---\n\n# Prune\n\nThe saw is sharp.\n")
    assert parse_frontmatter(after)[0]["action_state"] == state
    assert action_transition_diagnostics(before, after) == ()


@pytest.mark.parametrize(("call", "why"), [
    (["action-water", "in_progress"], "invalid_transition"),
    (["action-prune", "done"], "missing_completion_receipt"),
    (["action-prune", "open", "--completion-receipt", "Nobody did it"], "completion_receipt_not_allowed"),
    (["action-weed", "open"], "there is no action with this path or page_id: action-weed"),
    (["wiki.config.yaml", "open"], ""),
    (["action-prune", "open", "--body-file", "header.md"], "starts with a header"),
    (["action-prune", "open", "--body-file", "header-crlf.md"], "starts with a header"),
    (["action-prune", "open", "--body-file", "header-bom.md"], "starts with a header"),
    (["action-prune", "open", "--body-file", "empty.md"], "is empty"),
    (["action-prune", "open", "--body-file", "nowhere.md"], "No such file"),
    (["action-water", "done", "--body-file", "text.md"], "terminal_page_read_only"),
])
def test_a_change_that_is_not_valid_is_refused_and_writes_nothing(wiki, monkeypatch, capsys, call, why):
    for name, text in {"header.md": action("prune", "done"), "empty.md": "\n", "text.md": "# Water\n"}.items():
        (wiki / name).write_text(text, encoding="utf-8")
    # The same header, written on another system or by an editor that marks the encoding.
    (wiki / "header-crlf.md").write_bytes(action("prune", "done").replace("\n", "\r\n").encode("utf-8"))
    (wiki / "header-bom.md").write_bytes(("\ufeff" + action("prune", "done")).encode("utf-8"))
    monkeypatch.chdir(wiki)
    before = {page: page.read_bytes() for page in wiki.rglob("*") if page.is_file() and "data" not in page.parts}
    assert wiki_action.main(["transition", *call, "--reason", "Synthetic"]) == 1
    said = capsys.readouterr()
    assert said.out == "" and said.err.startswith("ERROR: ") and why in said.err and len(said.err.splitlines()) == 1
    assert {page: page.read_bytes() for page in wiki.rglob("*") if page.is_file() and "data" not in page.parts} == before


def test_a_refused_state_comes_with_the_ones_that_are_possible(wiki, capsys):
    (wiki / PRUNE).write_text(action("prune", "in_progress", next_action="Prune"), encoding="utf-8")
    assert wiki_action.main(["transition", "action-prune", "open", "--reason", "Synthetic"]) == 1
    assert capsys.readouterr().err.endswith("(invalid_transition). It can go to: blocked, cancelled, done, waiting_human\n")


def test_a_page_id_of_two_actions_asks_for_the_path(wiki, capsys):
    (wiki / "memories/garden/actions/prune-again.md").write_text((wiki / PRUNE).read_text(encoding="utf-8"), encoding="utf-8")
    assert wiki_action.main(["transition", "action-prune", "in_progress", "--reason", "Synthetic"]) == 1
    assert "duplicate page_id. Say the path of the action" in capsys.readouterr().err
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--reason", "Synthetic"]) == 0
