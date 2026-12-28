#!/usr/bin/env python3
"""List the actions of the wiki, and change the state or the text of one.

`list` shows the actions in any state. `wiki action-queue` has only the active
ones, and is the one that checks them against a Git base. `transition` writes
only through the writer of the action board, which records state changes in the page
and refuses a change that the current state does not allow.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._common import ROOT  # noqa: E402
from wiki_core.action_queue import read_actions  # noqa: E402
from wiki_core.action_state import CANONICAL_ACTION_STATES  # noqa: E402
from wiki_core.action_transition import (  # noqa: E402
    UncommittedActionPages, compact_action_receipts, transition_action_page,
)
from wiki_core.config import load_config  # noqa: E402


def _list(args: argparse.Namespace) -> int:
    try:
        rows, errors = read_actions(ROOT)
    except (OSError, ValueError, TypeError) as exc:
        print(f"ERROR: the actions could not be read ({type(exc).__name__})", file=sys.stderr)
        return 1
    rows = [row for row in rows if not args.state or row["state"] in args.state]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print(f"{str(row['state']):<14} {row['page_id']:<60} {row['path']}")
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    print(f"{len(rows)} action(s)", file=sys.stderr)
    return 1 if errors else 0


def _page(name: str) -> str:
    """The page of the action, by its path from the root of the wiki or by its ``page_id``."""
    if (ROOT / name).is_file():
        return name
    rows, errors = read_actions(ROOT)
    found = [row["path"] for row in rows if row["page_id"] == name]
    if not found:
        raise ValueError(f"there is no action with this path or page_id: {name}")
    if repeated := [error for error in errors if error.endswith("duplicate page_id")]:
        raise ValueError(f"{repeated[0]}. Say the path of the action")
    return found[0]


def _text(file: Path) -> str:
    """The new text of the page, with one empty line after the header and one line end at the end, as in any page."""
    text = file.read_text(encoding="utf-8")  # Lines that end in "\r\n" are read as ending in "\n".
    if text.removeprefix("\ufeff").startswith("---\n"):  # A mark of the encoding before the header hides nothing.
        raise ValueError(f"{file} starts with a header. It must have only the text after the header of the page")
    if not text.strip():
        raise ValueError(f"{file} is empty")
    return "\n" + text.strip("\n") + "\n"


def _transition(args: argparse.Namespace) -> int:
    try:
        page = _page(args.page)
        receipt = transition_action_page(
            ROOT, page, args.state, reason=args.reason, require_transition_reason=True,
            next_action=args.next_action, blocked_by=args.blocked_by,
            blocker_reason=args.blocker_reason, completion_receipt=args.completion_receipt,
            cancellation_receipt=args.cancellation_receipt,
            page_edit={"body": _text(args.body_file)} if args.body_file else None,
        )
    except (OSError, ValueError, TypeError) as exc:  # A refusal of the writer is a ValueError.
        if getattr(exc, "code", "") == "missing_transition_reason":
            print("ERROR: give a nonempty --reason for a change of state or terminal proof", file=sys.stderr)
            return 1
        if getattr(exc, "code", "") == "pending_legacy_receipt":
            print("ERROR: merge the pending action change first or finish it with the previous version",
                  file=sys.stderr)
            return 1
        if getattr(exc, "code", "") == "action_base_unavailable":
            name = load_config(ROOT).approval.get("default_branch") or "main"
            print(f"ERROR: this copy lacks {name}, the approved branch, or its history, so an earlier action change "
                  f"may be pending. Run git fetch origin {name}:refs/remotes/origin/{name}, with --unshallow in a "
                  "shallow copy. If that branch has another name, write it in approval.default_branch, in "
                  "wiki.config.yaml", file=sys.stderr)
            return 1
        allowed = getattr(exc, "allowed_next_states", ())
        print(f"ERROR: {exc}" + (f". It can go to: {', '.join(allowed)}" if allowed else ""), file=sys.stderr)
        return 1
    if receipt.changed and not receipt.receipt_id:
        print(f"{page}: updated ({receipt.next_state})")
    elif receipt.changed:
        print(f"{page}: {receipt.previous_state} -> {receipt.next_state} ({receipt.receipt_id})")
    else:
        print(f"{page}: nothing to change")
    return 0


def _compact(args: argparse.Namespace) -> int:
    try:
        rows, errors = read_actions(ROOT)
        if errors:
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
        pages, removed = compact_action_receipts(ROOT, [row["path"] for row in rows], dry_run=args.dry_run)
    except UncommittedActionPages as exc:
        for page in exc.pages:
            print(f"ERROR: {page}: no identical copy verified in HEAD. Commit the page before cleanup.", file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"ERROR: {getattr(exc, 'code', type(exc).__name__)}", file=sys.stderr)
        return 1
    print(f"{'Would remove' if args.dry_run else 'Removed'} {removed} receipt(s) from {pages} action(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    states = sorted(CANONICAL_ACTION_STATES)

    listing = commands.add_parser("list", help="list the actions in any state")
    listing.add_argument("--state", action="append", choices=states, help="only this state; may be repeated")
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(run=_list)

    compact = commands.add_parser("compact-receipts", help="remove historical receipts for ordinary edits")
    compact.add_argument("--dry-run", action="store_true", help="count the changes without writing")
    compact.set_defaults(run=_compact)

    change = commands.add_parser("transition", help="change the state of one action, its next step or its text")
    change.add_argument("page", help="path from the root of the wiki, or page_id")
    change.add_argument("state", choices=states, help="the new state, or the current one to change only the rest")
    change.add_argument("--reason", help="required for a change of state or terminal proof")
    change.add_argument("--next-action")
    change.add_argument("--blocked-by", action="append", help="may be repeated")
    change.add_argument("--blocker-reason")
    change.add_argument("--completion-receipt")
    change.add_argument("--cancellation-receipt")
    change.add_argument("--body-file", type=Path,
                        help="file with the new text of the page: all that comes after the header, with the title")
    change.set_defaults(run=_transition)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
