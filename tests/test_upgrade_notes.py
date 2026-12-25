"""What the notes of a version tell a wiki to write passes in the check of that wiki."""
from __future__ import annotations

import re
from pathlib import Path

from test_wiki_check import TOLD, Wiki, clean, wiki  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def _with_a_copy_of_the_command(wiki: Wiki, line: str) -> list[str]:  # noqa: F811
    wiki.write("scripts/wiki_check.py", '"""Synthetic."""\n')
    wiki.add("memories/system/wiki/command-reference.md", "- [wiki_check.py](../../../scripts/wiki_check.py)\n")
    wiki.write("AGENTS.md", f"# Garden\n\n{line}\n")
    return [f"{problem['path']}: {problem['detail']}" for problem in wiki.check()["errors"]]


def test_the_line_for_the_instructions_of_a_wiki_passes_in_its_check(wiki):  # noqa: F811
    notes = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    [line] = re.findall(r"add this line to the `AGENTS\.md`.*?```markdown\n(.*?)\n```", notes, re.DOTALL)
    assert "`python3 scripts/wiki_check.py`" in line
    wiki.add("memories/system/log.md", TOLD)
    assert _with_a_copy_of_the_command(wiki, line) == []
    # Without the link, as the notes had it before, the check of that wiki refuses the line.
    [problem] = _with_a_copy_of_the_command(wiki, line.replace(" ([file](scripts/wiki_check.py))", ""))
    assert problem.startswith("AGENTS.md: ")
