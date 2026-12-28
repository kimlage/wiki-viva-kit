"""Tests for scripts/wiki_action.py: the actions in any state, and one change through the writer of the board."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import wiki_action  # noqa: E402
from wiki_core.action_queue import read_queue  # noqa: E402
from wiki_core.action_transition import (  # noqa: E402
    ActionTransitionError, action_transition_diagnostics, integrate_action_body, transition_action_page,
)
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


def _git(root, *args):
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
                    "-c", "core.autocrlf=false", "-c", "user.name=Fixture",
                    "-c", "user.email=fixture@example.invalid", *args], cwd=root, check=True)


def _commit(root):
    if not (root / ".git").exists():
        _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "memories")
    _git(root, "commit", "-qm", "Synthetic action baseline")


def test_compact_receipts_only_accepts_the_exact_state_history(wiki, capsys):
    from wiki_core.action_transition import transition_action_page, _render_document

    path = wiki / PRUNE
    for i, (state, fields) in enumerate([
        ("open", {"next_action": "Read"}), ("in_progress", {"reason": "Started"}),
        ("in_progress", {"next_action": "Review"}), ("done", {"completion_receipt": "Evidence"}),
    ]):
        transition_action_page(wiki, PRUNE, state, board_proof=True,
                               recorded_at=f"2026-01-03T12:00:0{i}Z", **fields)
    _commit(wiki)
    before = path.read_text()
    assert wiki_action.main(["compact-receipts", "--dry-run"]) == 0
    assert "Would remove 2 receipt(s) from 1 action(s)" in capsys.readouterr().out
    assert path.read_text() == before
    assert wiki_action.main(["compact-receipts"]) == 0
    after = path.read_text()
    fm, body = parse_frontmatter(after)
    assert [e["to"] for e in fm["action_state_history"]] == ["in_progress", "done"]
    assert fm["action_state_history"][0]["reason"] == "Started"
    assert fm["completion_receipt"] == "Evidence"
    assert action_transition_diagnostics(before, after) == ()
    assert action_transition_diagnostics(before, after.replace("Evidence", "Fake"))
    assert action_transition_diagnostics(before, after + "Changed")
    assert action_transition_diagnostics(before, _render_document({**fm, "action_state_history": []}, body))
    assert wiki_action.main(["compact-receipts"]) == 0
    assert path.read_text() == after
    path.write_text(before.replace("reason: Started", "reason: Forged"))
    assert wiki_action.main(["compact-receipts"]) == 1
    assert path.read_text() == before.replace("reason: Started", "reason: Forged")


def test_compaction_keeps_dialogue_and_refuses_a_concurrent_edit(wiki, monkeypatch):
    from contextlib import contextmanager
    import wiki_core.action_transition as writer

    path = wiki / PRUNE
    writer.transition_action_page(wiki, PRUNE, "open", dialogue_actor="coordinator:example",
        dialogue_event={"event_id": "garden-note", "kind": "comment", "coordinator": "example", "text": "Ready"})
    before = path.read_text()
    _commit(wiki)
    lock = writer._action_file_lock

    @contextmanager
    def concurrent(root, ref):
        with lock(root, ref):
            path.write_text(before + "Concurrent change\n")
            yield

    with monkeypatch.context() as patch:
        patch.setattr(writer, "_action_file_lock", concurrent)
        assert wiki_action.main(["compact-receipts"]) == 1
    assert path.read_text() == before + "Concurrent change\n"
    _commit(wiki)
    assert wiki_action.main(["compact-receipts"]) == 0
    assert parse_frontmatter(path)[0]["action_dialogue"] == parse_frontmatter(before)[0]["action_dialogue"]
    assert parse_frontmatter(path)[0]["action_state_history"] == []


def test_compaction_preserves_surrounding_yaml_and_exact_body(wiki):
    from wiki_core.action_transition import transition_action_page

    path = wiki / PRUNE
    transition_action_page(wiki, PRUNE, "open", next_action="Read", board_proof=True)
    text = path.read_text().replace("title: Prune", "title: 'Prune'  # local note")
    suffix = "\n# Notes for the next field\nlocal:  42\n---\n\n# Prune\n\nThe text.\n"
    before = text.split("\n---\n")[0] + suffix
    path.write_bytes(before.replace("\n", "\r\n").encode())
    _commit(wiki)
    assert wiki_action.main(["compact-receipts"]) == 0
    expected = before.split("action_state_history:")[0] + "action_state_history: []" + suffix
    assert path.read_bytes() == expected.replace("\n", "\r\n").encode()


@pytest.mark.parametrize("preview", [True, False])
def test_review_dirty_staged_and_untracked_candidates_block_the_whole_cleanup(wiki, capsys, preview):
    files = [PRUNE, "memories/garden/actions/rake.md", "memories/garden/actions/weed.md"]
    for name in files[:2]:
        if name != PRUNE:
            (wiki / name).write_text(action("rake", "open", next_action="Inspect"))
        transition_action_page(wiki, name, "open", next_action="Read", board_proof=True)
    _commit(wiki)
    for step in ("Review", "Read"):
        transition_action_page(wiki, files[1], "open", next_action=step, board_proof=True, reason="Local reason")
    _git(wiki, "add", files[1])
    (wiki / files[2]).write_text(action("weed", "open", next_action="Inspect"))
    transition_action_page(wiki, files[2], "open", next_action="Read", board_proof=True)
    before = [(wiki / name).read_bytes() for name in files]
    assert wiki_action.main(["compact-receipts"] + (["--dry-run"] if preview else [])) == 1
    errors = capsys.readouterr().err
    assert all(name in errors for name in files[1:]) and "HEAD" in errors
    assert "Local reason" not in errors
    assert [(wiki / name).read_bytes() for name in files] == before


def test_review_resumes_after_one_complete_write_without_rewriting_it(wiki, monkeypatch, capsys):
    import wiki_core.action_transition as writer

    second = "memories/garden/actions/rake.md"
    (wiki / second).write_text(action("rake", "open", next_action="Inspect"))
    for name in [PRUNE, second]:
        transition_action_page(wiki, name, "open", board_proof=True, next_action="Read")
    _commit(wiki)
    write = writer._atomic_write

    def stop_after_write(path, text):
        write(path, text)
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(writer, "_atomic_write", stop_after_write)
        assert wiki_action.main(["compact-receipts"]) == 1
    first = (wiki / PRUNE).read_bytes()
    assert not parse_frontmatter(wiki / PRUNE)[0]["action_state_history"]
    assert wiki_action.main(["compact-receipts"]) == 0
    assert "Removed 1 receipt(s) from 1 action(s)" in capsys.readouterr().out
    assert (wiki / PRUNE).read_bytes() == first and not read_queue(wiki, base="HEAD")[1]


def test_review_contribution_key_survives_compaction_and_a_new_commit(wiki):
    path = wiki / PRUNE
    transition_action_page(wiki, PRUNE, "open", board_proof=True, next_action="Read")

    def deliver(text):
        integrate_action_body(wiki, PRUNE, text, expected_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                              contribution={"effect_key": "review-1", "material_sha256": "a" * 64})

    deliver("# Prune\n\nReviewed.\n")
    _commit(wiki)
    assert wiki_action.main(["compact-receipts"]) == 0
    assert not read_queue(wiki, base="HEAD")[1]
    _commit(wiki)
    before = path.read_bytes()
    with pytest.raises(ActionTransitionError, match="contribution_effect_already_recorded"):
        deliver("# Prune\n\nSecond submission.\n")
    assert path.read_bytes() == before


@pytest.mark.parametrize("version", [6, 7])
@pytest.mark.parametrize("edit", [
    ["done", "--reason", "Finished", "--completion-receipt", "Verified", "--body-file", "b.md"],
    ["blocked", "--reason", "Pause", "--blocker-reason", "Rain"],
    ["in_progress", "--next-action", "Review"],
    ["in_progress", "--body-file", "b.md"],
])
def test_pending_legacy_receipt_blocks_every_new_writer_edit(wiki, capsys, monkeypatch, version, edit):
    monkeypatch.chdir(wiki)
    _commit(wiki)
    _git(wiki, "update-ref", "refs/remotes/origin/main", "HEAD")
    path = wiki / PRUNE
    (wiki / "b.md").write_text("# Prune\n\nSecond.\n")
    body = "\n# Prune\n\nFirst.\n" if version == 6 else "\r\n# Prune\r\n\r\nFirst.\r\n"
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True, reason="Started",
                           page_edit={"body": body})
    before = path.read_bytes()
    assert parse_frontmatter(path)[0]["action_state_history"][-1]["schema_version"].endswith(f".v{version}")
    assert wiki_action.main(["transition", "action-prune", *edit]) == 1
    assert "previous version" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert not read_queue(wiki, base="origin/main")[1]


def test_pending_legacy_receipt_behind_a_v8_is_still_pending(wiki, capsys, monkeypatch):
    _commit(wiki)
    _git(wiki, "update-ref", "refs/remotes/origin/main", "HEAD")
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True, page_edit={"body": "# First\n"})
    # Reproduce a mixed chain written by a previous candidate, which did not check the base.
    with monkeypatch.context() as earlier:
        earlier.setattr("wiki_core.action_transition._check_pending_legacy_edit", lambda *_: None)
        transition_action_page(wiki, PRUNE, "blocked", blocker_reason="Rain")
    before = (wiki / PRUNE).read_bytes()
    assert not read_queue(wiki, base="origin/main")[1]
    text = wiki / "b.md"
    text.write_text("# Second\n")
    assert wiki_action.main(["transition", "action-prune", "blocked", "--body-file", str(text)]) == 1
    assert "previous version" in capsys.readouterr().err
    assert (wiki / PRUNE).read_bytes() == before


def test_pending_legacy_receipt_in_a_nested_wiki(wiki, monkeypatch):
    root = wiki / "team/wiki"
    root.mkdir(parents=True)
    (wiki / "memories").rename(root / "memories")
    (wiki / "wiki.config.yaml").rename(root / "wiki.config.yaml")
    _git(wiki, "init", "-q", "-b", "main")
    _git(wiki, "add", "team")
    _git(wiki, "commit", "-qm", "Baseline")
    _git(wiki, "update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.setattr(wiki_action, "ROOT", root)
    transition_action_page(root, PRUNE, "in_progress", board_proof=True, next_action="First")
    before = (root / PRUNE).read_bytes()
    assert wiki_action.main(["transition", "action-prune", "in_progress", "--next-action", "Review"]) == 1
    assert (root / PRUNE).read_bytes() == before
    assert not read_queue(root, base="origin/main")[1]


def test_merged_legacy_receipt_follows_action_id_across_rename(wiki):
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True, next_action="First")
    _commit(wiki)
    _git(wiki, "update-ref", "refs/remotes/origin/main", "HEAD")
    renamed = PRUNE.replace("prune.md", "pruning.md")
    _git(wiki, "mv", PRUNE, renamed)
    assert wiki_action.main(["transition", "action-prune", "in_progress", "--next-action", "Review"]) == 0
    assert parse_frontmatter(wiki / renamed)[0]["next_action"] == "Review"
    assert not read_queue(wiki, base="origin/main")[1]


@pytest.mark.parametrize("committed", [False, True])
def test_local_main_detects_pending_v6_transition(wiki, capsys, committed):
    _commit(wiki)
    _git(wiki, "switch", "-qc", "proposal")
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True, reason="Started", next_action="First")
    if committed:
        _commit(wiki)
    before = (wiki / PRUNE).read_bytes()
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--reason", "Prepare", "--next-action", "Second"]) == 1
    assert "merge" in capsys.readouterr().err
    assert (wiki / PRUNE).read_bytes() == before


def test_remote_merge_base_takes_precedence_over_local_main(wiki):
    _commit(wiki)
    _git(wiki, "update-ref", "refs/remotes/origin/main", "HEAD")
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True)
    _commit(wiki)
    before = (wiki / PRUNE).read_bytes()
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--next-action", "Review"]) == 1
    assert (wiki / PRUNE).read_bytes() == before


@pytest.mark.parametrize("shallow", [False, True])
def test_a_copy_without_the_main_branch_refuses_until_it_arrives(wiki, tmp_path, capsys, monkeypatch, shallow):
    _commit(wiki)
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True, next_action="First")
    _commit(wiki)
    _git(wiki, "switch", "-qc", "proposal")
    _git(wiki, "add", "wiki.config.yaml")
    _git(wiki, "commit", "-qm", "Proposal")
    copy = tmp_path / "copy"
    depth = ["--depth", "1"] if shallow else []
    _git(wiki, "clone", "-q", "--single-branch", "-b", "proposal", *depth, wiki.as_uri(), str(copy))
    monkeypatch.setattr(wiki_action, "ROOT", copy)
    transition_action_page(copy, PRUNE, "in_progress", board_proof=True, next_action="Pending")
    path = copy / PRUNE
    edit = ["transition", "action-prune", "done", "--reason", "Finished", "--completion-receipt", "Verified"]
    pending = path.read_bytes()
    assert wiki_action.main(edit) == 1
    assert "git fetch origin main" in capsys.readouterr().err
    assert path.read_bytes() == pending
    _git(copy, "fetch", "-q", *(["--unshallow"] if shallow else []), "origin", "main:refs/remotes/origin/main")
    assert wiki_action.main(edit) == 1
    assert "previous version" in capsys.readouterr().err
    assert path.read_bytes() == pending
    _git(copy, "restore", PRUNE)
    assert wiki_action.main(["transition", "action-prune", "in_progress", "--next-action", "Review"]) == 0
    assert not read_queue(copy, base="origin/main")[1]


@pytest.mark.parametrize("branch", ["master", "trunk"])
def test_an_approved_branch_of_another_name_keeps_the_merged_actions_editable(wiki, tmp_path, capsys, monkeypatch, branch):
    _git(wiki, "init", "-q", "-b", branch)
    transition_action_page(wiki, PRUNE, "open", board_proof=True, next_action="Inspect again")
    _git(wiki, "add", "-A")
    _git(wiki, "commit", "-qm", "An older receipt")
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--reason", "Started"]) == 0
    _git(wiki, "commit", "-qam", "A newer receipt after it")
    copy = tmp_path / "copy"
    _git(wiki, "clone", "-q", wiki.as_uri(), str(copy))
    _git(copy, "switch", "-qc", "proposal")
    monkeypatch.setattr(wiki_action, "ROOT", copy)
    edit = ["transition", "action-prune", "in_progress", "--next-action", "Review"]
    capsys.readouterr()
    if branch == "trunk":
        before = (copy / PRUNE).read_bytes()
        assert wiki_action.main(edit) == 1
        assert "approval.default_branch" in capsys.readouterr().err
        assert (copy / PRUNE).read_bytes() == before
        with (copy / "wiki.config.yaml").open("a") as config:
            config.write("approval:\n  default_branch: trunk\n")
    assert wiki_action.main(edit) == 0
    assert not read_queue(copy, base=f"origin/{branch}")[1]
    _git(copy, "restore", PRUNE)
    transition_action_page(copy, PRUNE, "in_progress", board_proof=True, next_action="Pending")
    assert wiki_action.main(edit) == 1
    assert "previous version" in capsys.readouterr().err


def test_a_stale_branch_does_not_stand_in_for_the_configured_one(wiki, capsys):
    (wiki / "wiki.config.yaml").write_text("repo_id: synthetic-garden\napproval:\n  default_branch: trunk\n")
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True)
    _commit(wiki)
    before = (wiki / PRUNE).read_bytes()
    edit = ["transition", PRUNE, "in_progress", "--next-action", "Review"]
    for step in (["branch", "-m", "proposal"], ["branch", "main"]):  # Alone, and then beside a stale branch.
        _git(wiki, *step)
        assert wiki_action.main(edit) == 1
        assert "git fetch origin trunk:refs/remotes/origin/trunk" in capsys.readouterr().err
        assert (wiki / PRUNE).read_bytes() == before
    _git(wiki, "branch", "trunk")
    assert wiki_action.main(edit) == 0


def test_an_unreadable_base_inventory_refuses_the_edit(wiki, capsys, monkeypatch):
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True)
    _commit(wiki)
    before = (wiki / PRUNE).read_bytes()
    monkeypatch.setattr("wiki_core.action_queue.base_actions", lambda *_: (None, ["unavailable"]))
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--next-action", "Review"]) == 1
    assert "git fetch origin main" in capsys.readouterr().err
    assert (wiki / PRUNE).read_bytes() == before


def test_a_wiki_made_here_compares_with_its_only_branch(wiki):
    _git(wiki, "init", "-q", "-b", "garden")
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True)
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--next-action", "First"]) == 0
    _git(wiki, "add", "-A")
    _git(wiki, "commit", "-qm", "First version")
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--next-action", "Second"]) == 0
    transition_action_page(wiki, PRUNE, "blocked", board_proof=True, blocker_reason="Rain")
    assert wiki_action.main(["transition", PRUNE, "blocked", "--next-action", "Third"]) == 1


def test_without_git_the_new_writer_can_still_edit_a_legacy_action(wiki):
    transition_action_page(wiki, PRUNE, "in_progress", board_proof=True)
    assert wiki_action.main(["transition", PRUNE, "in_progress", "--next-action", "Review"]) == 0


def test_review_simple_edit_needs_no_reason(wiki):
    assert wiki_action.main(["transition", PRUNE, "open", "--next-action", "Review"]) == 0
    fm = parse_frontmatter(wiki / PRUNE)[0]
    assert fm["next_action"] == "Review" and not fm.get("action_state_history")


@pytest.mark.parametrize("request_args", [["in_progress"], ["done", "--completion-receipt", "Evidence"],
                                          ["cancelled", "--cancellation-receipt", "Duplicate"]])
@pytest.mark.parametrize("reason", [[], ["--reason", "  "]])
def test_review_state_change_requires_a_nonempty_reason(wiki, request_args, reason, capsys):
    before = (wiki / PRUNE).read_bytes()
    assert wiki_action.main(["transition", PRUNE, *request_args, *reason]) == 1
    assert "--reason" in capsys.readouterr().err
    assert (wiki / PRUNE).read_bytes() == before


@pytest.mark.parametrize(("state", "field"), [("done", "completion_receipt"), ("cancelled", "cancellation_receipt")])
def test_legacy_step_compatibility_never_relaxes_terminal_evidence(wiki, state, field):
    path = wiki / PRUNE
    original = path.read_text()
    transition_action_page(wiki, PRUNE, state, board_proof=True, reason="Closed", **{field: "Original proof"})
    closed = path.read_text()
    assert action_transition_diagnostics(original, closed) == ()
    changed = closed.replace("Original proof", "Altered proof")
    assert action_transition_diagnostics(original, changed)[0].code == "action_transition_receipt_support_mismatch"
