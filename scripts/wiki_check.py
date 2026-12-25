#!/usr/bin/env python3
"""Check the whole wiki in one run: the page, the line, what is wrong and how to fix it.

What runs is listed in ``check.run`` of ``wiki.config.yaml``. The commands that
already checked one thing each still work; the guide
``docs/references/guides/wiki-check.md`` says which one covers what.

It ends with an error when something is wrong or when a check stopped before
the end.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))

from scripts import wiki_audit
from scripts._common import COMMAND
from wiki_core.check import render_text, report_to_dict, run_check


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="answer for another tool, with the exact message too")
    parser.add_argument("--changed", action="store_true",
                        help="judge page by page only what changed since the main branch; what depends on "
                             "the whole wiki, such as links and references, still sees every page")
    parser.add_argument("--public-export", action="store_true",
                        help="before publishing: personal data is an error in any page")
    args = parser.parse_args(argv)
    report = run_check(wiki_audit, changed_only=args.changed, public_export=args.public_export, command=COMMAND)
    if args.json:
        print(json.dumps(report_to_dict(report), ensure_ascii=False, indent=2))
    else:
        print(render_text(report), end="")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
