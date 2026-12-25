from __future__ import annotations

import subprocess
from pathlib import Path

from wiki_core.config import WikiConfig
from wiki_core.short_pages import MARK
from wiki_core.web.commands import (
    build_operator_command_cards,
    is_allowed_argv,
    run_action,
)
from wiki_core.web.snapshot import build_snapshot


def _init_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, capture_output=True)


def test_action_cards_expose_safe_git_and_gate_actions() -> None:
    payload = build_operator_command_cards(WikiConfig(repo_id="test"))
    action_ids = {action["id"] for action in payload["actions"]}

    assert {"git-status", "review-local-changes", "run-honesty-gates", "pr-summary"} <= action_ids
    assert all("commands" in action for action in payload["actions"])


def test_allowlist_rejects_arbitrary_shell_and_destructive_git() -> None:
    assert is_allowed_argv(["git", "status", "--short", "--branch"])
    assert is_allowed_argv(["python3", "scripts/wiki_audit.py", "--check"])
    assert not is_allowed_argv(["sh", "-c", "echo unsafe"])
    assert not is_allowed_argv(["git", "reset", "--hard"])
    assert not is_allowed_argv(["python3", "scripts/wiki_audit.py", "--write"])


def test_run_action_executes_read_action_and_supports_dry_run(tmp_path: Path) -> None:
    _init_repo(tmp_path)

    status = run_action(tmp_path, WikiConfig(repo_id="test"), "git-status", dry_run=False)
    assert status["ok"] is True
    assert status["results"][0]["dry_run"] is False

    dry = run_action(tmp_path, WikiConfig(repo_id="test"), "refresh-cockpit-write")
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert dry["results"][0]["stdout"] == "dry run: command not executed"


def test_the_button_that_writes_the_home_view_is_only_for_a_page_with_contents(tmp_path: Path) -> None:
    config = WikiConfig(repo_id="test")
    page = tmp_path / "memories/operations.md"
    page.parent.mkdir()

    def offered(text: str) -> set[str]:
        page.write_text(text, encoding="utf-8")
        return {action["id"] for action in build_operator_command_cards(config, tmp_path)["actions"]}

    everything = {action["id"] for action in build_operator_command_cards(config)["actions"]}
    assert offered("# Operations\n\nThe contents.\n") == everything
    # There the command refuses to write, and the check still has an answer.
    assert offered(f"# Operations\n\n{MARK}\nRun `wiki operation-compile`.\n") == everything - {"refresh-cockpit-write"}
    assert "refresh-cockpit-check" in everything
    assert run_action(tmp_path, config, "refresh-cockpit-write")["error"] == "unknown action"


def test_the_snapshot_has_the_buttons_that_the_wiki_accepts(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "wiki.config.yaml").write_text("repo_id: test\n", encoding="utf-8")
    page = tmp_path / "memories/operations.md"
    page.parent.mkdir()

    def offered(text: str) -> set[str]:
        page.write_text(f"---\npage_id: operations\npage_type: dashboard\n---\n\n# Operations\n\n{text}\n", encoding="utf-8")
        return {action["id"] for action in build_snapshot(tmp_path)["actions.json"]["actions"]}

    assert offered("The contents.") - offered(f"{MARK}\nRun `wiki operation-compile`.") == {"refresh-cockpit-write"}


def test_run_action_rejects_unknown_action(tmp_path: Path) -> None:
    result = run_action(tmp_path, WikiConfig(repo_id="test"), "nope")

    assert result["ok"] is False
    assert result["error"] == "unknown action"
