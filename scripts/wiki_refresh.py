#!/usr/bin/env python3
"""Read the sources again in one round, and say when each one was last read.

An agent reads, and this command says what there is to read, keeps what happened
with each source and compares the proposal with the approved list of the day. It
writes nothing in the wiki and reads no source. `status` answers a question such as
"when was the last reading?". See docs/references/guides/refresh.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

try:
    from scripts._common import ROOT
except ModuleNotFoundError:  # The file was called by its path.
    from _common import ROOT

from wiki_core.command_names import runs_here  # noqa: E402
from wiki_core.refresh import Round, Status, words_of_a_mark  # noqa: E402
from wiki_core.refresh_text import REASONS, STATES, render_status  # noqa: E402
from wiki_core.revision_folder import RevisionFolder  # noqa: E402


def _status(args: argparse.Namespace) -> None:
    if args.ref is None:
        found = Status(ROOT).read(links=args.links)
    else:
        with RevisionFolder(ROOT, args.ref) as revision:
            found = Status(ROOT).read(revision, links=args.links)
    print(json.dumps(found, ensure_ascii=False, indent=2) if args.json else render_status(found, dt.datetime.fromisoformat(found["now"])))


def _start(args: argparse.Namespace) -> None:
    found = Round(ROOT).start(args.only)
    if args.json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return
    print(found["guide"])
    print(f"## Words for `mark`\n\n{words_of_a_mark()}\n\n## What to read\n")
    for row in found["left"]:
        together = f" With it: {', '.join(other['id'] for other in row['with'])}." if row["with"] else ""
        login = " Needs the login of the person." if row["by"] == "login" else ""
        rules = "" if row["rules"] == row["path"] else f", and its rules in {row['rules']}"
        print(f"- `{row['id']}`, {row['title']}. Last reading: {row['last_read'] or 'none'}. Page: {row['path']}{rules}.{together}{login}")
    if not found["left"]:
        print("- Nothing.")
    if found["done"]:
        print(f"\nAlready marked today, by a conversation that stopped: {', '.join(found['done'])}.")
    if found["proposal"]:
        print(f"\nThere is an open proposal in the branch {found['proposal']['branch']}. Go on in it, and do not open another one.")
    for problem in found["problems"]:
        print(f"\nTo correct in the page of the source: {problem}")


def _mark(args: argparse.Namespace) -> None:
    sources, state = args.words[:-1], args.words[-1] if args.words else ""
    if args.words and (state not in STATES or not sources):
        raise ValueError(f"write the sources and then one of these: {', '.join(STATES)}")
    found = Round(ROOT).mark(args.round, sources, state, reason=args.reason, note=args.note)
    print(f"{found['asked'] - len(found['left'])} of {found['asked']}." + (f" Left: {', '.join(found['left'])}." if found["left"] else ""))


def _proposal(args: argparse.Namespace) -> None:
    found = Round(ROOT).propose(args.round, args.branch)
    if not found["there"]:
        print(f"origin has no branch {found['branch']}, so the desk shows no proposal. Push the branch, if it was not integrated.")
    elif not any(found["waits"].values()):
        print(f"The approved list of the day already has everything that is in {found['branch']}.")
    else:
        for name, codes in found["waits"].items():
            print(f"{name}: {', '.join(codes) or 'none'}")


def _finish(args: argparse.Namespace) -> None:
    proposal = Round(ROOT).finish(args.round)["proposal"]
    print("The round ended.")
    if proposal:
        print(f"What is in {proposal['branch']} is not in the approved branch yet, and the desk goes on saying so.")
    # The person asked for the round, so the last word is for that person.
    now = Status(ROOT).read()
    print(f"\n{now['round']['label']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    status = commands.add_parser("status", help="when each source was last read, who reads it and what is missing")
    status.add_argument("--ref", metavar="REF", help="Git revision to read instead of the files, such as origin/main")
    status.add_argument("--links", choices=("web", "local", "raw"), default="web", help="form of the links to the pages")
    status.add_argument("--json", action="store_true", help="print the wiki_refresh.v1 payload")
    status.set_defaults(run=_status)

    start = commands.add_parser("start", help="begin a round, or take one that stopped, and show the guide of the agent")
    start.add_argument("--only", metavar="ID", default="", help="page_id of the only source to read")
    start.add_argument("--json", action="store_true")
    start.set_defaults(run=_start)

    mark = commands.add_parser(
        "mark", help="say what happened with one or more sources, or only that the conversation goes on",
        epilog=words_of_a_mark(), formatter_class=argparse.RawDescriptionHelpFormatter)
    mark.add_argument("words", nargs="*", metavar="SOURCE STATE", help="page_id of each source, and the state at the end")
    mark.add_argument("--reason", choices=list(REASONS), default="", help="why it failed")
    mark.add_argument("--note", default="", help="a short sentence, without a title or the words of a message")
    mark.set_defaults(run=_mark)

    proposal = commands.add_parser("proposal", help="compare the list of the day of the branch with the approved one, for the desk")
    proposal.add_argument("--branch", default="", help="branch of the proposal, already in the remote")
    proposal.set_defaults(run=_proposal)

    finish = commands.add_parser("finish", help="end the round, after the proposal was integrated or when nothing is new")
    finish.set_defaults(run=_finish)
    for command in (mark, proposal, finish):
        command.add_argument("--round", required=True, metavar="KEY", help="the one that `start` gave to this conversation")

    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (OSError, ValueError) as error:
        print(runs_here(f"ERROR: {error}"), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
