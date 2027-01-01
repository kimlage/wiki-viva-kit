"""An IBAN written in groups of four, as a bank prints it. The numbers are the public examples of the format."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wiki_core.detectors import scan_text


@pytest.mark.parametrize("text", [
    "IBAN " + "PT50 0002 0123 1234 " + "5678 9015 4",
    "IBAN:" + "ES91 2100 0418 4502 " + "0005 1332",
    "NO93 8601 " + "1117 947",
    "Pay to ES91 2100 0418\u00a04502 " + "0005 1332 BIC ABCD THE END.",  # Words in capitals after it.
    "REF1 AB12 CDEF " + "GB82 WEST 1234 " + "5698 7654 32",  # And a code of the same shape before it.
])
def test_iban_in_groups_of_four_positive(text: str) -> None:
    findings = [f for f in scan_text(text) if f.kind == "iban"]
    assert [f.category for f in findings] == ["pii"]
    assert "0418" not in findings[0].excerpt and "1234" not in findings[0].excerpt


@pytest.mark.parametrize("text", [
    "PT50 0002 0123 1234 " + "5678 9015 5",  # A wrong check digit.
    "LOTE AB12 CD34 EF56 GH78 ROOM A101 B202",
    "PT50  0002  0123  1234  " + "5678  9015  4",  # Columns of a table, and not one number.
])
def test_other_groups_of_four_are_not_an_iban(text: str) -> None:
    assert [f for f in scan_text(text) if f.kind == "iban"] == []
