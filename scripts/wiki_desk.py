#!/usr/bin/env python3
"""Open the list of the day as a local page, or write it to one HTML file.

It writes nothing in the wiki, unless ``today.answers`` is on and the owner answers.
"""

from __future__ import annotations

try:
    from scripts._common import ROOT
except ModuleNotFoundError:  # The file was called by its path.
    from _common import ROOT

from wiki_core.web.desk import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main(root=ROOT))
