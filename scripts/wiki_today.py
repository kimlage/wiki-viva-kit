#!/usr/bin/env python3
"""List what waits for the owner today, from action pages and request lists.

Reads the wiki and writes nothing. The default output is a short Markdown list
to paste in a conversation; the owner answers with the code of an item. The page
format and the JSON contract are in docs/references/guides/today.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from contextlib import nullcontext
from pathlib import Path

try:
    from scripts._common import ROOT
except ModuleNotFoundError:  # The file was called by its path.
    from _common import ROOT

from wiki_core.config import load_config  # noqa: E402
from wiki_core.revision_folder import RevisionFolder  # noqa: E402
from wiki_core.today import build_revision_today, build_today  # noqa: E402
from wiki_core.today_history import lost_answers, only_answers  # noqa: E402
from wiki_core.today_text import render_all, render_answers, render_check, render_item, render_list, today_strings  # noqa: E402


def _moment(text: str) -> dt.datetime:
    try:
        return dt.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", text.strip()))
    except ValueError:
        raise argparse.ArgumentTypeError(f"use YYYY-MM-DDTHH:MM, with or without an offset: {text!r}") from None


def _limit(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 100:
        raise argparse.ArgumentTypeError(f"use a number from 1 to 100: {text!r}")
    return int(text)


def _only_answers(root: Path, revisions: str) -> int:
    came, went, others = only_answers(root, revisions)
    strings = today_strings(load_config(root).language)
    said = strings["not_only_answers" if others else "only_answers"]
    print(said.format(range=revisions, added=came, removed=went, pages=", ".join(others)))
    return 1 if others else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--all", action="store_true", help="everything open, by date")
    output.add_argument("--item", metavar="CODE", help="one item in full, by its code or the page_id of its action")
    output.add_argument("--json", action="store_true", help="the wiki_today.v1 payload")
    output.add_argument("--check", action="store_true", help="reading errors and what is still to prepare")
    output.add_argument("--answers", action="store_true", help="the answers of the owner that wait for an agent")
    output.add_argument("--only-answers", metavar="A..B", help="whether nothing but answers changed between two revisions")
    parser.add_argument("--now", type=_moment, metavar="ISO", help="moment of the list (default: now)")
    parser.add_argument("--max-items", type=_limit, metavar="N", help="size of the short list (default: today.max_items)")
    parser.add_argument("--root", type=Path, default=ROOT, help="content folder with a wiki.config.yaml")
    parser.add_argument("--ref", metavar="REF", help="Git revision to read instead of the files, such as origin/main")
    parser.add_argument("--links", choices=("web", "local", "raw"), default="web",
                        help="page addresses: GitHub, full path on this disk, or as written")
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        parser.error(f"--root is not a folder: {args.root}")
    options = {"now": args.now, "max_items": args.max_items, "links": args.links, "with_sources": args.json}
    try:
        if args.only_answers:
            return _only_answers(args.root, args.only_answers)
        with nullcontext() if args.ref is None else RevisionFolder(args.root, args.ref) as revision:
            payload = build_revision_today(revision, **options) if revision else build_today(args.root, **options)
            if args.check and payload["content"]["commit"]:
                folder, commit = (revision.path, revision.commit) if revision else (args.root, "HEAD")
                payload["warnings"] += lost_answers(folder, args.root, commit)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.check:
        text, passed = render_check(payload)
        print(text, end="")
        return 0 if passed else 1
    if args.item:
        found = render_item(payload, args.item.strip().strip("`"))
        if found is None:
            print(today_strings(payload["language"])["no_item"].format(code=args.item), file=sys.stderr)
            return 2
        print(found, end="")
        return 0
    render = render_all if args.all else render_answers if args.answers else render_list
    print(render(payload), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
