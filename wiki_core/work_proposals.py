"""Read the open proposals and the ones merged today, with the GitHub command of this computer.

One question takes the proposals of all the repositories, and asks only for the
fields that are shown. Nothing is written, here or there.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from wiki_core.detectors.secrets import scan_secrets
from wiki_core.git_env import local_git_environment, local_git_executable
from wiki_core.repo_read import remote_identity
from wiki_core.work_agents import Proposal, Unread, visible

SECONDS = 6
EACH = 50  # the ones that changed last, of each state
REPOSITORY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
_ADDRESS_RE = re.compile(rf"(https://github\.com/{REPOSITORY_RE.pattern}/pull/[1-9][0-9]{{0,9}})(?:[/?#].*)?")
# A service starts with a short PATH, without the folders where people install programs.
_PLACES = ("/opt/homebrew/bin", "/usr/local/bin")


def origin_repository(root: Path) -> str:
    """``owner/name`` of the wiki, when it comes from GitHub."""
    try:
        done = subprocess.run([local_git_executable(), "-C", str(root), "config", "--get", "remote.origin.url"],
                              capture_output=True, text=True, env=local_git_environment(), check=False, timeout=5)
        host, _, name = remote_identity(done.stdout.strip())[0].partition("/")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    return name if host == "github.com" and REPOSITORY_RE.fullmatch(name) else ""


def proposal(title: str | None, address: str | None, state: str, at: dt.datetime | None, hidden: str) -> Proposal | None:
    """A proposal as it may be shown. Nothing, when the address is not the one of a proposal on GitHub or has an access secret."""
    found = _ADDRESS_RE.fullmatch(str(address or ""))
    if found is None or scan_secrets(found.group(1)):
        return None
    return Proposal(visible(str(title or found.group(1)), hidden), found.group(1), state, at)


def _question(repositories: Sequence[str]) -> str:
    def pulls(name: str, state: str, fields: str) -> str:
        return (f"{name}: pullRequests(states: {state}, first: {EACH}, orderBy: {{field: UPDATED_AT, direction: DESC}})"
                f" {{ totalCount nodes {{ title url updatedAt {fields} }} }}")

    return "query {" + " ".join(
        f'r{index}: repository(owner: "{owner}", name: "{name}")'
        f" {{ {pulls('open', 'OPEN', 'isDraft')} {pulls('merged', 'MERGED', 'mergedAt')} }}"
        for index, (owner, name) in enumerate(repository.split("/") for repository in repositories)) + "}"


def _moment(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def read_proposals(
    repositories: Sequence[str], day: dt.datetime, hidden: str, *, seconds: float = SECONDS,
) -> tuple[list[Proposal], list[str], list[str]]:
    """The proposals, the repositories that could not be read and the ones that have more. Raises :class:`Unread` when none could be read."""
    program = shutil.which("gh") or shutil.which("gh", path=os.pathsep.join(_PLACES))
    if program is None:
        raise Unread("proposals_absent")
    try:
        done = subprocess.run([program, "api", "graphql", "-f", f"query={_question(repositories)}"], capture_output=True, text=True,
                              encoding="utf-8", env={**os.environ, "GH_PROMPT_DISABLED": "1"}, stdin=subprocess.DEVNULL, check=False,
                              timeout=seconds)
        # With one repository that does not exist, the others still come, and the command says that it failed.
        data = json.loads(done.stdout).get("data") if done.stdout.strip() else None
    except subprocess.TimeoutExpired:
        raise Unread("proposals_slow") from None
    except (OSError, ValueError, AttributeError):
        raise Unread("proposals_failed") from None
    if not isinstance(data, dict) or not any(data.values()):
        raise Unread("proposals_login" if done.returncode == 4 else "proposals_failed")
    found, missing, cut = [], [], []
    for index, repository in enumerate(repositories):
        rows = data.get(f"r{index}")
        if not isinstance(rows, dict):
            missing.append(repository)
            continue
        opened, merged = rows["open"]["nodes"], rows["merged"]["nodes"]
        found += [proposal(row["title"], row["url"], "draft" if row["isDraft"] else "open", _moment(row["updatedAt"]), hidden) for row in opened]
        found += [proposal(row["title"], row["url"], "merged", at, hidden) for row in merged if (at := _moment(row["mergedAt"])) >= day]
        # The merged ones come by their last change, so one that changed before today is the last that could matter.
        if rows["open"].get("totalCount", 0) > len(opened) or len(merged) >= EACH and _moment(merged[-1]["updatedAt"]) >= day:
            cut.append(repository)
    return [row for row in found if row is not None], missing, cut
