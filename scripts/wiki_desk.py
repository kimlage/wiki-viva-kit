#!/usr/bin/env python3
"""Open the list of the day as a local, read-only page, or write it to one HTML file."""

from __future__ import annotations

try:
    from scripts._common import ROOT
except ModuleNotFoundError:  # `python3 scripts/wiki_desk.py`
    from _common import ROOT

from wiki_core.web.desk import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main(root=ROOT))
