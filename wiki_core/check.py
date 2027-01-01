"""One check of the whole wiki, in one command and with each page read once.

A change used to go through a dozen commands. Each one opened every page again,
and each one named the problem in its own way or only counted it. Here the same
functions of those commands look at the same material, and every problem comes
out as the page, the line, what is wrong and how to fix it. No rule lives here:
a rule belongs to the command that already had it, and this only calls it.

What runs is one list, ``check.run`` in ``wiki.config.yaml``. The group ``wiki``
is for whoever keeps a wiki, ``kit`` for the repository of the kit. Secrets and
personal data are looked for whatever the list says, and the end of the answer
names each key that leaves something off.
"""

from __future__ import annotations

import datetime as dt
import re
import time
import traceback
from collections.abc import Callable, Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Any

from wiki_core import __version__, check_apart
from wiki_core.append_only import Citation
from wiki_core.check_messages import CONFIG_FILE, HOW, NOTES, Problem, explain, stopped, unexplained
from wiki_core.check_reasons import reason_in
from wiki_core.command_names import runs_here
from wiki_core.config import WikiConfig, legacy_access_problem, load_config
from wiki_core.detectors import detector_scan_cache
from wiki_core.frontmatter import frontmatter_parsing_cache, parse_frontmatter, yaml_problem
from wiki_core.git_env import is_partial_clone
from wiki_core.information_relations import authored_relation_errors, body_link_cache
from wiki_core.page_reads import NotUtf8Error, page_reading_cache, pages_read, read_page_text
from wiki_core.paths import WikiPaths
from wiki_core.short_pages import short_text, short_text_problem
from wiki_core.traversal import nested_git_boundary_cache, wiki_markdown_files

SCHEMA_VERSION = "wiki_check.v1"


@dataclass
class Run:
    """What every check of one run shares."""

    audit: ModuleType  # ``scripts.wiki_audit``, whose ``ROOT`` is the wiki that is checked.
    config: WikiConfig
    context: Any  # ``AuditContext``: the messages found and the graph of the pages, built once.

    @property
    def root(self) -> Path:
        return self.audit.ROOT

    @property
    def paths(self) -> WikiPaths:
        return WikiPaths(self.root, self.config)

    @cached_property
    def base(self) -> str | None:
        """The main branch that the change is compared with, if this copy has one."""
        return self.audit._audit_base_ref()

    @cached_property
    def fork(self) -> str:
        """The commit where the change left the main branch, or nothing when this copy does not have it.

        A clone without the whole history may have the two branches and not
        where they part. Git then compares nothing, which is not a change that
        touches nothing.
        """
        return self.audit.run_git(["merge-base", "HEAD", self.base]).strip() if self.base else ""

    @cached_property
    def first_version(self) -> bool:
        """Whether this wiki was created here and has nothing before it, so there is no change to compare.

        A copy of a wiki has the branches of the other place, or has more than
        one branch, or lacks a part of the history. In a copy the main branch is
        only missing, and what the change did to it cannot be taken as nothing.
        """
        git = self.audit.run_git
        branches = set(git(["for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes"]).splitlines())
        current = git(["symbolic-ref", "--quiet", "HEAD"])
        return (not self.base and bool(current) and branches <= {current}
                and git(["rev-parse", "--is-shallow-repository"]) == "false")

    def need_history(self) -> None:
        """Stop what only judges the change when nobody can say what it is."""
        if not self.fork and not self.first_version:
            raise _NoHistory(self.base or "")

    def way_to_the_main_branch(self) -> str | None:
        """The command that brings the main branch to this copy, or ``None`` when it came from nowhere."""
        git = self.audit.run_git
        remotes = git(["remote"]).splitlines()
        if not remotes:
            return None
        remote = "origin" if "origin" in remotes else remotes[0]
        prefix = f"refs/remotes/{remote}/"
        name = git(["symbolic-ref", "--quiet", f"{prefix}HEAD"]).removeprefix(prefix) or "main"
        # In a copy of a folder that had the change open, that name is the change. To fetch it as the main
        # branch would say that nothing changed. A name that does not exist only makes the command fail.
        if name not in {"main", "master"} and (
                name == git(["symbolic-ref", "--quiet", "--short", "HEAD"])
                or git(["rev-parse", "--verify", "--quiet", f"{prefix}{name}"]) == git(["rev-parse", "HEAD"])):
            name = "main"
        whole = "--unshallow " if git(["rev-parse", "--is-shallow-repository"]) == "true" else ""
        return f"git fetch {whole}{remote} {name}:refs/remotes/origin/main"

    @cached_property
    def changed(self) -> frozenset[str]:
        """The files that this change touches, compared with the main branch.

        A page that moved is in it by its two names: the old one may be required.
        """
        return frozenset(self.audit.changed_paths_for_audit(both_names=True, strict=True))

    @cached_property
    def judged(self) -> frozenset[str] | None:
        """The files to judge when only the change matters, or ``None`` for all of them.

        A change of the rules may refuse a page that nobody touched, and without
        the commit where it left the main branch nothing says what changed.
        """
        if not self.fork or any(re.fullmatch(r"wiki\.[\w.-]+\.yaml|\.wiki-packs/.*", rel) for rel in self.changed):
            return None
        new = self.audit.run_git(["ls-files", "--others", "--exclude-standard", "-z"]).split("\0")
        return self.changed | {rel for rel in new if rel}

    @cached_property
    def age_warnings(self) -> list[str]:
        """What the audit says of the age of every page, also when only the change is judged."""
        warnings: list[str] = []
        with self.audit.judging_only(None):
            self.audit.audit_frontmatter([], warnings, self.config)
            self.audit.audit_stale_coverage(warnings, self.config)
        return warnings

    def say(self, *messages: str) -> None:
        self.context.errors.extend(messages)


Part = str | Callable[[Run], None]  # The name of a check of the audit, or a function that asks another command.


class _NoHistory(Exception):
    """This copy does not have the commit where the change left the main branch, or not even that branch."""


@dataclass(frozen=True)
class Check:
    name: str
    group: str
    parts: tuple[Part, ...]


def _declared_relations(run: Run) -> None:
    run.say(*authored_relation_errors(run.root, run.config))


def _mentions(run: Run) -> None:
    # The audit only refuses them in what changed, and warns of the rest.
    with run.audit.judging_only(run.changed):
        run.audit.audit_entity_mention_links([], run.config, run.context.errors)


class _ActionsFirst(Exception):
    """A page that lists the actions cannot be built while one of them is wrong."""


def _action_queue(run: Run) -> None:
    from wiki_core.action_queue import read_queue
    run.say(*read_queue(run.root, base=run.fork or None, config=run.config)[1])
    run.need_history()


def _integration(run: Run) -> None:
    """What was read from a source and did not reach the pages of the wiki."""
    from wiki_core.closure import build_ingestion_closure_report
    from wiki_core.consolidate import REQUEST_SUFFIX, pending_consolidations
    from wiki_core.events import events_without_source
    paths = run.paths
    for row in pending_consolidations(run.root, run.config):
        source, state = row["source_id"], row["state"]
        page = row.get("event") or paths.rel(paths.extraction_events / f"{source}{REQUEST_SUFFIX}")
        run.say({"missing_event": f"{page}: deep read of `{source}` is complete but has no event",
                 "missing_consolidated_into": f"{page}: deep read is complete but its event does not say "
                                              "where it was integrated",
                 }.get(state, f"{page}: local request `{source}` has to be emitted again"))
    flags = build_ingestion_closure_report(run.root, run.config)["quality_flags"]
    run.say(*(f"{page}: event without consolidated_into" for page in flags["events_without_consolidated_into"]),
            *(f"{page}: ingested source without a closed event"
              for page in flags["ingested_sources_without_closed_event"]),
            *(f"{page}: event without source_ref or source_refs" for page in events_without_source(paths)))


def _quality(run: Run) -> None:
    """The counters that the wiki limits, told by page instead of by number."""
    from wiki_core.quality import QUALITY_LIMITS, build_quality_report, quality_limit
    report = build_quality_report(run.root, run.config, graph=run.context.page_graph())
    flags = report["quality_flags"]
    pages = {page_id: rel for page_id, (rel, _values) in run.audit.page_catalog([], run.config).items()}
    memory = str(run.config.paths["memory_root"]).rstrip("/")
    told: dict[str, Callable[[Any], str]] = {
        "bad_repetition_blocks": lambda block: _repeated(run, block),
        "low_information_density_pages": lambda page: f"{page}: low information density page",
        "quality_exemption_missing_reason": lambda page: f"{page}: quality_exempt without quality_exempt_reason",
        "relation_pages_without_parent": lambda page: f"{page}: relation page without parent",
        "responsibilities_without_action": lambda page: f"{page}: responsibility without action",
        "orphan_actions": lambda page: f"{page}: action without responsibility",
        "contexts_without_role": lambda name: f"{memory}/{name}: context `{name}` without role",
        "role_responsibility_edge_mismatch": lambda pair: (
            f"{pages.get(pair['role'], memory)}: role `{pair['role']}` and responsibility "
            f"`{pair['responsibility']}` do not name each other"),
    }
    for metric in QUALITY_LIMITS:
        try:
            limit = quality_limit(run.config, metric)
        except ValueError as exc:
            run.say(f"config: {exc}")
            continue
        count = int(report["summary"].get(metric, 0))
        if limit is None or count <= limit:
            continue
        run.say(*map(told[metric], flags[metric]))
        if limit:
            run.say(f"config: {metric}={count} above the limit of {limit}")


def _repeated(run: Run, block: dict[str, Any]) -> str:
    from wiki_core.quality import paragraph_line
    pages = block["pages"]
    page = next((rel for rel in pages if rel in (run.judged or run.changed)), pages[-1])  # The new copy, if it is one.
    line = paragraph_line(read_page_text(run.root / page, errors="replace"), block["text_preview"])
    return (f"{page}:{line}: the same paragraph is in {len(pages)} pages of this subject and type "
            f"(also {', '.join(rel for rel in pages if rel != page)})")


def _generated(page: str, command: str, problem: Callable[[Run, str], object]) -> Callable[[Run], None]:
    """A page that a command writes: its own ``--check`` answers whether it is the current one.

    A wiki may keep a short text there. Then there is nothing to compare, and the command does not run.
    """
    def part(run: Run) -> None:
        from wiki_core.action_queue import read_queue
        from wiki_core.input_stage import UnknownPerspective
        target = getattr(run.paths, page)
        if (text := short_text(target)) is not None:
            if wrong := short_text_problem(run.paths.rel(target), text, command):
                run.say(wrong)
            return
        try:
            different = problem(run, dt.date.today().isoformat())
        except UnknownPerspective as exc:
            run.say(str(exc))
            return
        except ValueError:
            wrong_actions = read_queue(run.root, config=run.config)[1]
            if not wrong_actions:
                raise
            run.say(*wrong_actions)
            raise _ActionsFirst from None
        if different:
            state = "is out of date" if target.exists() else "is missing"
            run.say(f"{run.paths.rel(target)}: generated page {state}; run " + runs_here(f"`wiki {command} --write`"))
    return part


def _operation_problem(run: Run, _date: str) -> object:
    from scripts.wiki_operation_compile import page_problem
    return page_problem(run.root, run.config)


def _operational_pass_problem(run: Run, date: str) -> object:
    from scripts.wiki_operational_pass import page_problem
    return page_problem(run.root, run.config, date=date)


def _source_registry_problem(run: Run, date: str) -> object:
    from scripts.wiki_source_registry import page_problem
    return page_problem(run.paths, run.config, date=date)


def _input_stage_problem(run: Run, _date: str) -> object:
    from scripts.wiki_input_stage import _check_input_stage
    return _check_input_stage(run.root, run.config)["errors"]


def _freshness_budget(run: Run) -> None:
    if run.config.audit.get("freshness_scope") != "impact":
        run.audit.audit_freshness_budget(run.context.errors, run.age_warnings, run.config)


def _left_from_a_copy(run: Run) -> None:
    """The files of the kit that came back to a wiki that runs it from another folder."""
    from wiki_core.kit_files import left_from_a_copy
    audit = run.audit
    run.say(*(f"{rel}: the same as the file of the kit that runs" if the_same
              else f"{rel}: in the path of a file of the kit that runs"
              for rel, the_same in left_from_a_copy(run.root, audit._judged(audit.tracked_files()))))


def _methodology(run: Run) -> None:
    from scripts.wiki_check_methodology_coverage import run_checks
    run.say(*(f"{row['path']}: methodology: {row.get('detail') or row['name']}"
              for row in run_checks(run.root, config=run.config)["errors"]))


# The parts that judge a change, and see none when they cannot find where it began.
JUDGE_THE_CHANGE: frozenset[Part] = frozenset({"action_state_transitions", "source_lifecycle_transitions",
                                               "repeated_text", _mentions, "log_changed"})

CHECKS: tuple[Check, ...] = (
    Check("secrets", "wiki", ("secrets",)),
    Check("personal_data", "wiki", ("pii", "public_candidates", "promotion_gate")),
    Check("fields", "wiki", ("page_headers", "frontmatter", "page_type_registry")),
    Check("links", "wiki", ("clickable_local_links", "operational_concept_links", "old_paths",
                            "ingestion_absolute_paths")),
    Check("references", "wiki", (_declared_relations, "relations", "duplicate_entity_names")),
    Check("orphans", "wiki", ("page_graph",)),
    Check("actions", "wiki", ("action_state_transitions", _action_queue)),
    Check("sources", "wiki", ("source_lifecycle_transitions", "source_config_perspectives")),
    Check("events", "wiki", ("ingestion_events", "consolidation", "ingestion_proposals_gate_state",
                             "context_pass_gate", "llm_cache_metadata", "perspective_coverage", _integration)),
    Check("repetition", "wiki", ("repeated_text",)),
    Check("quality", "wiki", (_quality,)),
    Check("mentions", "wiki", (_mentions,)),
    Check("storage", "wiki", ("drive_artifact_links",)),
    Check("kit_copy", "wiki", (_left_from_a_copy,)),
    Check("log", "wiki", ("log_changed",)),
    Check("freshness", "wiki", (_freshness_budget,)),
    Check("input_stage", "wiki", (_generated("input_stage_page", "input-stage", _input_stage_problem),)),
    Check("operation_page", "wiki", (_generated("operation_page", "operation-compile", _operation_problem),
                                     "operation_page")),
    Check("operational_pass", "wiki", (_generated("operational_pass_page", "operational-pass",
                                                  _operational_pass_problem),)),
    Check("source_registry", "wiki", (_generated("source_registry_page", "source-registry",
                                                 _source_registry_problem),)),
    Check("commands", "kit", ("command_reference",)),
    Check("prompts", "kit", ("prompt_checksums",)),
    Check("methodology", "kit", (_methodology,)),
)

ALWAYS = ("secrets", "personal_data")
# In a wiki with this many pages, each of these groups runs in a copy of the process while the others run here.
# No check uses what another one found, and those that use the same reading of the pages are together.
LARGE_WIKI = 500
APART: tuple[tuple[str, ...], ...] = (("secrets", "personal_data", "links", "orphans", "quality"),)
# Keys of ``audit`` that turn on, in the audit alone, a check that the list already asks for here.
ASKED_BY_THE_LIST = ("orphan_check", "reachability_check")


def graph_config(config: WikiConfig) -> WikiConfig:
    """Both the orphans check and an explicit page-graph run request both tests."""
    return replace(config, audit={**config.audit, **dict.fromkeys(ASKED_BY_THE_LIST, True)})


def _keeps_only_text(config: WikiConfig) -> bool:
    policy = config.audit.get("wiki_text_storage")
    return isinstance(policy, dict) and policy.get("enabled") is True


# Keys that still decide if a check of the list has something to do, and when they say yes. The rule of each one
# belongs to the audit. The end of the answer names those that say no, so that nobody takes them as checked.
SWITCHES: tuple[tuple[str, tuple[str, ...], Callable[[WikiConfig], object]], ...] = (
    ("audit.forbid_access_secrets", ("secrets",), lambda config: config.audit.get("forbid_access_secrets", True)),
    ("audit.page_type_registry_check", ("fields",), lambda config: config.audit.get("page_type_registry_check")),
    ("audit.perspective_coverage_check", ("sources", "events"),
     lambda config: config.audit.get("perspective_coverage_check")),
    ("llm.required_context_pass", ("events",), lambda config: config.llm.get("required_context_pass", True)),
    ("audit.mention_links_on_changed", ("mentions",),
     lambda config: str(config.audit.get("mention_links_on_changed")) == "error"),
    ("audit.wiki_text_storage", ("storage",), _keeps_only_text),
    ("approval.require_log_update", ("log",),
     lambda config: config.approval.get("require_log_update", True) is not False),
    ("audit.freshness_budget", ("freshness",), lambda config: config.audit.get("freshness_scope") == "impact"
     or str(config.audit.get("freshness_budget") or 0) != "0"),
)


GROUPS = tuple(dict.fromkeys(check.group for check in CHECKS if check.group))
# Checks of the audit that are not here because they only warn, and why each one stayed there.
ONLY_WARN = {
    "stale_coverage": "lists pages to review; the budget of freshness and the end of the answer count them",
    "obsidian_directory_links": "a preference of one editor",
    "entity_mention_links": "runs as mentions, only on what changed",
    "templates_registry": "a template never breaks what is written",
    "source_recipes": "help to migrate a source",
}


@dataclass(frozen=True)
class Found:
    check: str
    problem: Problem


@dataclass
class Outcome:
    """What one check did: ``done``, ``stopped`` before the end or ``not_run``."""

    name: str
    state: str = "done"
    seconds: float = 0.0
    errors: int = 0
    stops: list[tuple[str, str]] = field(default_factory=list)  # Each reason, and its way out.

    def stop(self, reason: str, how: str) -> None:
        self.state = "stopped"
        if (reason, how) not in self.stops:
            self.stops.append((reason, how))


@dataclass
class _Done:
    """What one check found, before any word is chosen for it."""

    messages: list[str] = field(default_factory=list)
    stops: list[tuple[str, str]] = field(default_factory=list)
    old_entries: list[Citation] = field(default_factory=list)  # What they cite and is gone, which is no error.
    without_base: bool = False  # Whether it took every entry of an append-only page for a new one.
    seconds: float = 0.0
    refused_download: bool = False


@dataclass
class Report:
    root: Path
    branch: str
    kit: Path
    language: str = "en"
    changed_only: bool = False
    found: list[Found] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    outcomes: list[Outcome] = field(default_factory=list)
    old_entries: list[Citation] = field(default_factory=list)
    not_checked: list[str] = field(default_factory=list)
    past_review: int | None = None  # How many pages are past their review date, which refuses nothing.
    pages: int = 0
    seconds: float = 0.0
    command: Path | None = None  # The installed program, or nothing when the file `wiki_check.py` was run.

    @property
    def complete(self) -> bool:
        return all(outcome.state == "done" for outcome in self.outcomes)

    @property
    def ok(self) -> bool:
        return self.complete and not self.found


def selected_checks(names: Iterable[object]) -> tuple[tuple[Check, ...], list[str]]:
    """The checks of a list of groups and names, in the order they run, and the names that do not exist."""
    # Older configurations requested the retired impact gate by name.
    wanted = [str(name) for name in names if name != "impact"]
    known = {check.name for check in CHECKS}
    chosen = tuple(check for check in CHECKS
                   if check.name in ALWAYS or check.name in wanted or check.group in wanted and check.group)
    return chosen, [name for name in wanted if name not in known and name not in GROUPS]


def run_check(audit: ModuleType, *, changed_only: bool = False, public_export: bool = False,
              command: str | None = None) -> Report:
    """Check the wiki at ``audit.ROOT`` as its ``wiki.config.yaml`` asks."""
    started = time.monotonic()
    # Two folders of one wiki answer the same way, so the answer says which one it read. It also says which program
    # answered, when that is the installed one, because other programs are called `wiki` too.
    report = Report(audit.ROOT, _branch(audit), audit.CODE_ROOT, changed_only=changed_only)
    if command:
        report.command = Path(command)
    # A text is read, interpreted and scanned once; nothing is remembered after the run.
    with (audit.one_run(), page_reading_cache(), frontmatter_parsing_cache(), body_link_cache(),
          detector_scan_cache(), nested_git_boundary_cache()):
        read_apart = _run(audit, report, public_export)
        if report.past_review is None:
            report.not_checked.append(NOTES[report.language]["not_counted"])
        report.pages = len(pages_read() | read_apart)
    report.seconds = time.monotonic() - started
    return report


def _branch(audit: ModuleType) -> str:
    """The branch in the folder, or the commit when it is on none."""
    try:
        return (audit.run_git(["symbolic-ref", "--quiet", "--short", "HEAD"])
                or audit.run_git(["rev-parse", "--short", "HEAD"]) or "-")
    except (OSError, UnicodeError):  # There is no Git here, or it answers a name that is not text.
        return "-"


def _list_warnings(audit: ModuleType, config: WikiConfig) -> list[dict[str, Any]]:
    """Use the list parser and the audit's guarded page cache. Never consult Git or a live reader here."""
    from wiki_core.frontmatter import FRONTMATTER_RE
    from wiki_core.today_items import read_request_list
    from wiki_core.today_text import table_warnings

    warnings = []
    for rel in config.today["lists"]:
        try:
            text = audit._audit_read_text(audit.ROOT / rel, errors="replace").removeprefix("\ufeff")
        except FileNotFoundError:
            continue  # missing pages have no rows
        header = FRONTMATTER_RE.match(text)
        offset = header.end() if header else 0
        found = read_request_list(text[offset:], language=config.language, page_date=dt.date.today(),
                                  first_line=text.count("\n", 0, offset) + 1)
        warnings.extend(table_warnings(config.language, rel, found.unread_tables))
    return warnings


def _run(audit: ModuleType, report: Report, public_export: bool) -> frozenset[str]:
    """Fill the report, and answer with the pages that only a copy of this process read."""
    root = audit.ROOT
    try:
        audit._guard_audit_path(root / CONFIG_FILE)
        config = load_config(root)
        audit.build_local_path_regexes(config)
    except Exception as exc:  # noqa: BLE001 - without a configuration nothing else can be read
        message, how = _configuration_problem(audit, exc)
        _tell(audit, report, "configuration", [message], "")
        report.outcomes.append(outcome := Outcome("configuration"))
        outcome.stop(NOTES[report.language]["no_configuration"], how)
        return frozenset()
    report.language = config.language
    chosen, unknown = selected_checks(config.check["run"])
    _name_what_is_left_out(report, chosen, config)
    config = graph_config(config)
    context = audit.AuditContext(config, public_export=public_export)
    run = Run(audit, config, context)
    named = {part for check in chosen for part in check.parts if isinstance(part, str)}

    def tell(check: str, messages: Sequence[str]) -> int:
        _tell(audit, report, check, messages, str(config.paths["memory_root"]).rstrip("/"))
        return len(messages)

    # The names of the files say if the check can see the whole wiki. Without that, it opens none.
    if unknown_files := _files_that_git_does_not_tell(audit):
        run.say(unknown_files)
    else:
        audit.audit_nested_repository_boundary(context.errors)
        audit.audit_configured_path_boundaries(context.errors, config)
        audit.audit_selected_path_boundaries(context.errors, config, [row for row in audit.CHECKS if row[0] in named])
    try:
        problem = legacy_access_problem(root, config)
    except PermissionError as exc:
        if not context.errors:
            report.outcomes.append(outcome := Outcome("boundary"))
            outcome.stop(*_why_it_stopped(audit, exc, report.language))
            return frozenset()
        problem = None  # Report the inaccessible folder already found by the boundary check.
    if problem:
        what, how = problem
        report.found.append(Found("configuration", Problem(
            CONFIG_FILE, None, "legacy_denial", what, how, "")))
        report.outcomes.append(Outcome("configuration", state="stopped", errors=1))
        return frozenset()
    if tell("boundary", context.errors):
        report.outcomes.extend(Outcome(check.name, "not_run") for check in chosen)
        return frozenset()
    tell("configuration", [f"config: unknown check `{name}` in check.run" for name in unknown])

    try:
        report.warnings = _list_warnings(audit, config)
    except Exception as exc:  # keep running the mandatory audits even if list coverage fails
        report.outcomes.append(outcome := Outcome("today"))
        outcome.stop(*_why_it_stopped(audit, exc, report.language))
    done, read_apart = _perform_all(run, chosen, report)
    for check in chosen:
        report.outcomes.append(outcome := Outcome(check.name))
        if (found := done.get(check.name)) is None:
            outcome.state = "not_run"
            continue
        for stop in found.stops:
            outcome.stop(*stop)
        started = time.monotonic()
        outcome.errors = tell(check.name, found.messages)
        report.old_entries.extend(found.old_entries)
        outcome.seconds = found.seconds + time.monotonic() - started
    report.old_entries = sorted(set(report.old_entries))  # Two checks may see the same one.
    if report.changed_only and vars(run).get("judged") is not None:
        report.not_checked.append(NOTES[report.language]["unchanged"])
    compared = [check.name for check in chosen if JUDGE_THE_CHANGE.intersection(check.parts)
                or check.name in done and done[check.name].without_base]
    if compared and run.first_version:
        report.not_checked.append(NOTES[report.language]["no_base"].format(names=", ".join(compared)))
    with suppress(Exception):  # Then nobody counted them. Only a check says what is wrong, and refuses the wiki.
        report.past_review = sum(warning.endswith(": stale page") for warning in run.age_warnings)
    return read_apart


def _perform_all(run: Run, chosen: Sequence[Check], report: Report) -> tuple[dict[str, _Done], frozenset[str]]:
    """What each check found, and the pages that only a copy of this process read."""
    def perform(checks: Iterable[Check]) -> tuple[dict[str, _Done], frozenset[str]]:
        done: dict[str, _Done] = {}
        for check in checks:
            done[check.name] = _perform(run, check, report)
            if done[check.name].refused_download:
                break  # In a partial clone, going on could download what the clone left out.
        return done, pages_read()

    apart = _start_apart(run, chosen, report, perform)
    try:
        beside = {check.name for checks, _work in apart for check in checks}
        done, _pages = perform(check for check in chosen if check.name not in beside)
        read: set[str] = set()
        for checks, work in apart:
            answer = work.answer()  # A copy that ended before the end leaves its checks to be done here.
            there, pages = perform(checks) if answer is None else answer
            done.update(there)
            read |= pages
        return done, frozenset(read)
    finally:
        for _checks, work in apart:
            work.stop()


def _start_apart(run: Run, chosen: Sequence[Check], report: Report, perform: Callable[[Sequence[Check]], object],
                 ) -> list[tuple[list[Check], check_apart.Apart]]:
    """Begin the groups of checks that do not wait for the others in a large wiki."""
    groups = [[check for check in chosen if check.name in names] for names in APART]
    groups = [checks for checks in groups if checks][:check_apart.processors() - 1]
    if sum(map(len, groups)) == len(chosen):
        groups = groups[:-1]  # This process does something too.
    if not groups:
        return []
    try:
        pages = wiki_markdown_files(run.paths.memory_root, wiki_root=run.root)
        if len(pages) < LARGE_WIKI or is_partial_clone(run.root):
            return []
        # Known before the copies are made, so that all of them judge the same change and the same
        # content, and nobody asks or reads it twice.
        _known = run.fork, run.first_version, run.judged if report.changed_only else None
    except (OSError, ValueError):
        return []  # The check that needs what could not be read is the one that says it.
    for page in pages:
        with suppress(Exception):
            parse_frontmatter(page)
    started = [(checks, check_apart.start(lambda checks=checks: perform(checks))) for checks in groups]
    return [(checks, work) for checks, work in started if work is not None]


def _perform(run: Run, check: Check, report: Report) -> _Done:
    """Run the parts of one check. One that breaks does not hide what the others found."""
    of_the_audit = dict(run.audit.CHECKS)
    done, errors = _Done(), run.context.errors
    started, before, old = time.monotonic(), len(errors), len(run.context.old_entries)
    for part in check.parts:
        try:
            if part in JUDGE_THE_CHANGE:
                if run.first_version:
                    continue  # The end of the answer says so.
                run.need_history()
            with run.audit.judging_only(run.judged if report.changed_only else None):
                of_the_audit[part](run.context) if isinstance(part, str) else part(run)
        except Exception as exc:  # noqa: BLE001 - one check never hides what the others found
            done.stops.append(_no_history(run, exc, report.language) if isinstance(exc, _NoHistory)
                              else _why_it_stopped(run.audit, exc, report.language))
            if run.audit._refused_download(exc):
                done.refused_download = True
                break
    done.messages = errors[before:]
    done.old_entries = run.context.old_entries[old:]
    try:
        _tell_old_entries_apart(run, done)
    except _NoHistory as exc:
        done.stops.append(_no_history(run, exc, report.language))
    except Exception as exc:  # noqa: BLE001 - what the other parts found is still told
        done.stops.append(_why_it_stopped(run.audit, exc, report.language))
        done.refused_download = done.refused_download or run.audit._refused_download(exc)
    done.seconds = time.monotonic() - started
    return done


def _tell_old_entries_apart(run: Run, done: _Done) -> None:
    """Take out of the problems what an old entry of the log or of the events cites and is gone.

    Nobody rewrites an old entry. When this copy cannot say which ones are old,
    the check stops instead of asking for that. In a wiki that has nothing before
    it, all of them are new.
    """
    messages, old, unknown, unread = run.audit.old_entries_apart(done.messages, run.config)
    if unknown and run.first_version:
        done.without_base = True
        return
    done.messages = messages
    done.old_entries += old
    if unread:
        raise unread
    if unknown:
        run.need_history()


def _files_that_git_does_not_tell(audit: ModuleType) -> str | None:
    """Why Git cannot list the files of the wiki, which is no mistake of its configuration."""
    try:
        audit._audit_git_inventory()
        return None
    except audit.AuditPathBoundaryError:
        try:
            inside = audit.run_git(["rev-parse", "--is-inside-work-tree"]) == "true"
        except OSError:  # This computer does not have Git.
            inside = True
        return ".git: " + ("Git did not say which files this wiki has" if inside
                           else "this folder is not in a Git repository")


def _configuration_problem(audit: ModuleType, exc: Exception) -> tuple[str, str]:
    """What is wrong with the configuration, and the way out of the check."""
    how = HOW["en"]["stopped"]
    if isinstance(exc, ValueError) and str(exc).startswith("config: "):
        return str(exc), how
    if not isinstance(exc, audit.AuditPathBoundaryError):
        try:
            problem = yaml_problem(read_page_text(audit.ROOT / CONFIG_FILE))
        except NotUtf8Error:
            return f"{CONFIG_FILE}: this file is not valid UTF-8", how
        except PermissionError:
            return f"{CONFIG_FILE}: no permission to open it, so what it has was not read", HOW["en"]["permission"]
        except OSError:
            problem = None
        if problem:
            return f"{CONFIG_FILE}:{problem.line}: invalid YAML: {problem.reason}", how
    reason, how = _why_it_stopped(audit, exc, "en")
    return f"config: {reason}", how


def _why_it_stopped(audit: ModuleType, exc: Exception, language: str) -> tuple[str, str]:
    """The reason, and the way out."""
    ways = HOW[language]
    if isinstance(exc, _ActionsFirst):
        return NOTES[language]["actions_first"], ways["stopped"]
    reason = reason_in(language, audit._failure_reason(exc))
    if isinstance(exc, audit.OutdatedCopy):
        return reason, ways["update_copy"]
    if isinstance(exc, audit.AuditPathBoundaryError):
        return reason, ways["stopped"]
    if isinstance(exc, NotUtf8Error):
        return reason, ways["encoding"]
    if isinstance(exc, PermissionError):
        return reason, ways["permission"]
    traceback.print_exception(exc)
    return reason, ways["stopped_detail"]


def _no_history(run: Run, exc: _NoHistory, language: str) -> tuple[str, str]:
    """Why nobody can say what the change is, and what brings that to this copy."""
    if str(exc):
        return NOTES[language]["no_history"].format(base=exc), HOW[language]["history"]
    command = run.way_to_the_main_branch()
    return NOTES[language]["no_main_branch"], (HOW[language]["main_branch"].format(command=command) if command
                                               else HOW[language]["main_branch_name"])


def _tell(audit: ModuleType, report: Report, check: str, messages: Sequence[str], memory_root: str) -> None:
    """Explain the new messages. Two commands that see the same problem say it once."""
    def read(rel: str) -> str | None:
        path = audit.ROOT / rel
        try:
            audit._guard_audit_path(path)
            readable = path.suffix in {".md", ".yaml", ".yml", ".json"} and path.is_file()
            return read_page_text(path, errors="replace") if readable else None
        except (OSError, ValueError, RuntimeError):
            return None

    said = {(found.problem.path, found.problem.line, found.problem.what) for found in report.found}
    for message in messages:
        try:
            problem = explain(message, language=report.language, memory_root=memory_root, read=read)
        except Exception as exc:  # noqa: BLE001 - the problem is still there when its words fail
            traceback.print_exception(exc)
            problem = unexplained(message, language=report.language, memory_root=memory_root)
        key = (problem.path, problem.line, problem.what)
        if key not in said:
            said.add(key)
            report.found.append(Found(check, problem))


def _name_what_is_left_out(report: Report, chosen: Sequence[Check], config: WikiConfig) -> None:
    notes = NOTES[report.language]
    names = {check.name for check in chosen}
    report.not_checked.append(notes["truth"])
    others = [check.name for check in CHECKS if check.name not in names]
    if others:
        report.not_checked.append(notes["others"].format(names=", ".join(others)))
    off = [f"`{key}` ({', '.join(name for name in inside if name in names)})" for key, inside, is_on in SWITCHES
           if names & set(inside) and not is_on(config)]
    if off:
        report.not_checked.append(notes["off"].format(keys=", ".join(off)))


def render_text(report: Report) -> str:
    """One line for each problem, together by file, and what was read and left out at the end."""
    notes = NOTES[report.language]
    read = {"root": _from_home(report.root), "branch": report.branch, "version": __version__}
    if report.command is None:
        lines = [notes["where"].format(**read)]
    else:  # An installed program may be a link. Its own folder is the one that says which program it is.
        command = _from_home(report.command.parent.resolve() / report.command.name)
        lines = [notes["answered_by"].format(**read, command=command)]
    if report.kit != report.root:
        lines.append(notes["kit"].format(kit=_from_home(report.kit)))
    lines.append("")
    previous = None
    for found in _by_file(report):
        problem = found.problem
        if previous not in (None, problem.path):
            lines.append("")
        previous = problem.path
        place = problem.path if problem.line is None else f"{problem.path}:{problem.line}"
        lines.append(f"{place} \u00b7 {problem.what} \u00b7 {problem.how}")
    if report.warnings:
        lines.append(notes["warnings"].format(count=len(report.warnings)))
    for warning in report.warnings:
        lines.append(f"{warning['path']}:{warning['line']} · {warning['message']}")
    if report.found or report.warnings:
        lines.append("")
    together: dict[tuple[str, str], list[str]] = {}
    for outcome in report.outcomes:
        for stop in outcome.stops:
            together.setdefault(stop, []).append(outcome.name)
    for (reason, how), names in together.items():
        lines.append(f"{stopped(names, reason, language=report.language)} \u00b7 {how}")
    left = [outcome.name for outcome in report.outcomes if outcome.state == "not_run"]
    if left:
        lines.append(notes["not_run"].format(names=", ".join(left)))
    files = len({found.problem.path for found in report.found})
    if report.found:
        lines.append(notes["problems"].format(problems=len(report.found), files=files))
    elif report.complete and not report.warnings:
        lines.append(notes["clean"])
    if not report.complete:
        lines.append(notes["incomplete"])
    if report.old_entries:
        lines.append(runs_here(notes["old_entries"]).format(count=len(report.old_entries)))
    if report.past_review:
        lines.append(runs_here(notes["past_review"]).format(count=report.past_review))
    lines.append(notes["read"].format(pages=report.pages, seconds=f"{report.seconds:.1f}"))
    lines.append(notes["not_checked"])
    lines.extend(f"- {note}" for note in report.not_checked)
    return "".join(f"{_shown(line)}\n" for line in lines)


def _from_home(folder: Path) -> str:
    """The folder without the name of the person, because this answer is copied to other places."""
    try:
        return Path("~", folder.relative_to(Path.home().resolve())).as_posix()
    except (ValueError, OSError, RuntimeError):  # It is in another place, or this process has no home.
        return folder.as_posix()


def _shown(line: str) -> str:
    """A line with what a page or a file name wrote in it, without what would command the terminal."""
    return line if line.isprintable() else "".join(
        letter if letter.isprintable() else repr(letter)[1:-1] for letter in line)


def report_to_dict(report: Report) -> dict[str, Any]:
    """The same report for another tool. ``detail`` is the exact message of the command that found it."""
    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(report.root),
        "branch": report.branch,
        "kit": str(report.kit),
        "kit_version": __version__,
        "command": str(report.command) if report.command else None,
        "language": report.language,
        "ok": report.ok,
        "complete": report.complete,
        "changed_only": report.changed_only,
        "pages_read": report.pages,
        "warnings": report.warnings,
        "seconds": round(report.seconds, 2),
        "errors": [{"path": found.problem.path, "line": found.problem.line, "check": found.check,
                    "code": found.problem.code, "what": found.problem.what, "how": found.problem.how,
                    "detail": found.problem.detail} for found in _by_file(report)],
        "checks": [{"name": outcome.name, "state": outcome.state, "errors": outcome.errors,
                    "seconds": round(outcome.seconds, 2), "reason": "; ".join(reason for reason, _how in outcome.stops)}
                   for outcome in report.outcomes],
        "old_entries": [{**citation._asdict(), "line": citation.line or None} for citation in report.old_entries],
        "past_review": report.past_review,
        "not_checked": report.not_checked,
    }


def _by_file(report: Report) -> list[Found]:
    return sorted(report.found, key=lambda found: (found.problem.path, found.problem.line or 0))
