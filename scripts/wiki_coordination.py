#!/usr/bin/env python3
"""Read coordinator profiles or record a dialogue event."""
from __future__ import annotations
import json
import io
import os
import stat
import sys
from pathlib import Path
from _common import ROOT
from wiki_core.cli_errors import SafeArgumentParser
from wiki_core.config import load_config
from wiki_core.coordination import coordination_index, profile_packet_migration, transition_dialogue_action

class _EventTooLarge(ValueError):
    pass


def _read_dialogue_event(path: Path):
    """Read one bounded event; reject special files before reading on POSIX."""
    flags = os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('event input unavailable')
        if os.fstat(stream.fileno()).st_size > 16_000:
            raise _EventTooLarge('event file exceeds limit')
        raw = stream.read(16_001)
    if len(raw) > 16_000:
        raise _EventTooLarge('event file exceeds limit')
    # Match Path.read_text's platform-default encoding and newline handling.
    with io.TextIOWrapper(io.BytesIO(raw)) as text:
        return json.loads(text.read())


def main() -> None:
    parser = SafeArgumentParser(prog="wiki_coordination.py", description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--profile")
    parser.add_argument("--action-id")
    parser.add_argument("--action-path", help="Exact canonical page path; required for dialogue events.")
    parser.add_argument("--event-file", type=Path, help="Append one dialogue event from a JSON file (trusted local adapter).")
    parser.add_argument("--expected-sha256")
    parser.add_argument("--as-operator", action="store_true", help="Record an operator event rather than a coordinator event.")
    args = parser.parse_args()
    if args.event_file and (not args.profile or not args.action_id or not args.expected_sha256 or not args.action_path):
        parser.error("--event-file requires --profile, --action-id, --action-path and --expected-sha256")
    if (args.expected_sha256 or args.as_operator or args.action_path) and not args.event_file:
        parser.error("write options require --event-file")
    if args.action_id and not args.profile:
        parser.error("--action-id requires --profile")
    if args.profile and not args.event_file:
        print(json.dumps(profile_packet_migration(), ensure_ascii=False))
        return
    root = args.root.resolve()
    if not args.event_file:
        from wiki_core.web.snapshot import build_snapshot
        result = coordination_index(root, build_snapshot(root, load_config(root)))
    if args.event_file:
        try:
            event = _read_dialogue_event(args.event_file)
        except _EventTooLarge:
            parser.error("event file exceeds limit")
        if not isinstance(event, dict) or event.get("coordinator") != args.profile:
            parser.error("event coordinator must equal selected profile")
        result = transition_dialogue_action(
            root, args.action_path, args.action_id, event,
            expected_sha256=args.expected_sha256, as_operator=args.as_operator).to_dict()

    print(json.dumps(result, ensure_ascii=False, indent=2))


def _run_cli() -> None:
    try:
        main()
    except Exception:
        # Direct callers retain original exception types and details. The CLI
        # reports no exception text and does not imply rollback after a write.
        print('coordination failed; if a transition was attempted, inspect action state before retry', file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    _run_cli()
