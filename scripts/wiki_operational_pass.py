#!/usr/bin/env python3
"""Compile the operational pass across sources, actions and contexts."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))
from scripts._common import ROOT

from wiki_core.command_names import runs_here
from wiki_core.config import WikiConfig, load_config
from wiki_core.operational_pass import (
    build_operational_pass_page,
    build_operational_pass_report,
    read_markdown_page,
    report_to_dict,
)
from wiki_core.page_reads import read_page_text
from wiki_core.paths import WikiPaths
from wiki_core.short_pages import checked, not_written, short_text, short_text_problem


def _recorded_date(path: Path, root: Path, fallback: str) -> str:
    if not path.exists():
        return fallback
    page = read_markdown_page(path, root, "system")
    return page.updated_at or fallback


def page_problem(root: Path, config: WikiConfig, *, date: str, contexts: tuple[str, ...] = (),
                 target_path: Path | None = None) -> str | None:
    """Why the committed page is not the one of these sources, or ``None`` when it is."""
    paths = WikiPaths(root, config)
    target = root / target_path if target_path is not None else paths.operational_pass_page
    if (text := short_text(target)) is not None:
        return short_text_problem(paths.rel(target), text, "operational-pass")
    if not target.exists():
        return f"{paths.rel(target)}: missing (run {runs_here('`wiki operational-pass --write`')})"
    expected = build_operational_pass_page(root, config, updated_at=_recorded_date(target, root, date),
                                           contexts=contexts, target_path=target_path)
    if expected != read_page_text(target):
        return f"{paths.rel(target)}: operational pass out of date; run {runs_here('`wiki operational-pass --write`')}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the configured operational-pass page")
    parser.add_argument("--check", action="store_true", help="fail if the generated page is out of date")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", help="write to a repo-relative path instead of the configured page")
    parser.add_argument("--date", default=dt.date.today().isoformat())
    parser.add_argument("--context", action="append", default=[], help="restrict to one context; repeatable")
    args = parser.parse_args()

    config = load_config(ROOT)
    paths = WikiPaths(ROOT, config)
    target_path = Path(args.output) if args.output else None
    target = ROOT / target_path if target_path is not None else paths.operational_pass_page
    contexts = tuple(args.context)

    if (args.write or args.output) and not args.check and short_text(target) is not None:
        print(not_written(paths.rel(target), "operational-pass"), file=sys.stderr)
        return 1

    if args.format == "json":
        as_of = dt.date.fromisoformat(args.date)
        report = build_operational_pass_report(
            ROOT,
            config,
            as_of=as_of,
            contexts=contexts,
            exclude_path=target_path,
        )
        payload = json.dumps(report_to_dict(report), ensure_ascii=False, indent=2)
        if args.write or args.output:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload + "\n", encoding="utf-8")
            print(paths.rel(target))
            return 0
        print(payload)
        return 0

    if args.check:
        problem = page_problem(ROOT, config, date=args.date, contexts=contexts, target_path=target_path)
        if problem:
            print(problem, file=sys.stderr)
            return 1
        rel = paths.rel(target)
        print(checked(rel, target, f"{rel}: operational pass up to date."))
        return 0

    page = build_operational_pass_page(
        ROOT,
        config,
        updated_at=args.date,
        contexts=contexts,
        target_path=target_path,
    )
    if args.write or args.output:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page, encoding="utf-8")
        print(paths.rel(target))
        return 0
    print(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
