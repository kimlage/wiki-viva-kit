#!/usr/bin/env python3
"""Say what is happening: what waits for the person, what agents are doing, what stopped and what is ready.

Reads the list of the day, the proposals on GitHub and the conversations that a
program of agents keeps on this computer. Writes nothing and calls no model. What
could not be read is said, with the reason. The `work` section of wiki.config.yaml
says where to look. The JSON contract is in docs/references/guides/work.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from pathlib import Path

try:
    from scripts._common import ROOT
except ModuleNotFoundError:  # The file was called by its path.
    from _common import ROOT

from wiki_core.revision_folder import RevisionFolder  # noqa: E402
from wiki_core.work import wiki_work  # noqa: E402
from wiki_core.work_text import render_work  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="the work.v1 payload")
    parser.add_argument("--root", type=Path, default=ROOT, help="content folder with a wiki.config.yaml")
    parser.add_argument("--ref", metavar="REF", help="Git revision to read instead of the files, such as origin/main")
    args = parser.parse_args(argv)
    if not (args.root.is_dir() if args.ref else (args.root / "wiki.config.yaml").is_file()):
        parser.error(f"--root is not the folder of a wiki: {args.root}")
    try:
        with nullcontext() if args.ref is None else RevisionFolder(args.root, args.ref) as revision:
            payload = wiki_work(args.root.resolve(), revision).read()
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else render_work(payload), end="\n" if args.json else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
