"""The forms of a key that came after the first ones. No whole value is written here: each is joined when the test runs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wiki_core.detectors.secrets import scan_secrets

OPENAI = "sk" + "-"


@pytest.mark.parametrize(("text", "kind"), [
    (OPENAI + "proj-" + "aB3_dE5-gH7" + "iJ9kL1mN3pQ5", "openai_api_key"),
    (OPENAI + "svcacct-" + "x1_Y2-z3" + "A4b5C6d7E8f9", "openai_api_key"),
    (OPENAI + "proj-" + "a1b2c3d4e5" * 3, "openai_api_key"),
    ("-----BEGIN " + "ENCRYPTED PRIVATE KEY-----", "pem_private_key"),
])
def test_a_key_pasted_without_a_name_is_found(text: str, kind: str) -> None:
    assert [found.kind for found in scan_secrets(f"see\n{text}\n")] == [kind]


@pytest.mark.parametrize("text", [
    OPENAI + "proj-review-of-the-garden-plan-2026", OPENAI + "admin-guide-for-the-new-members",
    "task-" + "proj-Review-of-the-Garden-plan-2026",
])
def test_the_name_of_a_page_is_not_a_key(text: str) -> None:
    assert scan_secrets(text) == []
