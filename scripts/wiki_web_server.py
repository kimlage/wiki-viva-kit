#!/usr/bin/env python3
"""Serve the local Wiki Viva operator API and an optional client."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._common import ROOT

from wiki_core.web.server import main as server_main


if __name__ == "__main__":
    raise SystemExit(server_main(["--root", str(ROOT), *sys.argv[1:]]))
