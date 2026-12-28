"""Issue #578: the ingestion skills lead with the local commands, which work in any wiki."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = (".skills/wiki-ingestion-agent/SKILL.md", ".skills/wiki-llm-context-agent/SKILL.md",
          ".skills/wiki-viva/SKILL.md", ".skills/wiki-viva/reference/operating.md")


@pytest.mark.parametrize("name", SKILLS)
def test_local_commands_do_not_send_readers_to_retired_stages(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    protected = min(text.find(word) % (len(text) + 1) for word in ("source-stage", "host-bound"))
    for command in ("wiki ingest --folder", "wiki llm-context-pass --record-result", "wiki consolidate"):
        assert command in text, (name, command)
    assert protected == len(text), name
