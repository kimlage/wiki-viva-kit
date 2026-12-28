#!/usr/bin/env python3
"""Audit the local Markdown/Git wiki contract."""

# The executable deliberately adds the repository root before importing the
# local package when invoked directly from any checkout.
# ruff: noqa: E402

from __future__ import annotations

import argparse
import codecs
import datetime as dt
import functools
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import traceback
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path, PureWindowsPath
from types import MappingProxyType
from urllib.parse import unquote, urlparse

import yaml


CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))
from scripts._common import ROOT

from wiki_core.append_only import (
    APPEND_ONLY_PAGE_TYPES, Citation, already_there, citations_of_records, is_append_only, is_past_record, lines_of,
)
from wiki_core.traversal import (
    is_in_nested_git, nested_git_boundary_cache, reject_nested_git, repository_relative, wiki_markdown_files,
)
from wiki_core.llm.context_pass import read_matching_result, is_local_folder_request, result_cache_for_request
from wiki_core.command_names import runs_here
from wiki_core.config import WikiConfig, load_config
from wiki_core.action_adoption import (
    ACTION_ADOPTION_RECEIPT_PATH,
    verify_action_adoption_git_contract,
)
from wiki_core.action_queue import pointer_errors
from wiki_core.action_state import resolve_action_state
from wiki_core.action_transition import action_transition_diagnostics
from wiki_core.detectors import contains_secret_structure, detector_scan_cache, scan_file, scan_text
from wiki_core.experience_packs import PackError
from wiki_core.freshness import is_stale, is_stale_exempt
from wiki_core.frontmatter import (
    frontmatter_parsing_cache, frontmatter_problem, parse_frontmatter_flat_with_errors, yaml_problem,
)
from wiki_core.frontmatter import parse_frontmatter as canonical_parse_frontmatter
from wiki_core.gate import STATES as GATE_STATES
from wiki_core.graph import PageGraph, build_page_graph, compute_impact, min_outbound_violations, orphan_pages, unreachable_pages
from wiki_core.graph.page_graph import is_context_instruction
from wiki_core.git_env import PartialCloneError, is_partial_clone
from wiki_core.git_safety import GitSafetyError
from wiki_core.information_relations import SECRET_REFERENCE, body_link_cache, missing_reference_messages
from wiki_core.kit_files import KIT_ROOT, PAGE_TYPES
from wiki_core.markdown_link_roles import parse_role_markdown
from wiki_core.page_reads import NotUtf8Error, read_page_bytes, read_page_text
from wiki_core.page_types import (
    PAGE_TYPES_SCHEMA_VERSION,
    load_page_type_registry,
    template_coverage_error,
    validate_shape,
)
from wiki_core.paths import WikiPaths, local_path_regex, top_level_roots
from wiki_core.process_safety import ProcessSafetyError
from wiki_core.section_anchors import (
    Anchors as SectionAnchors, anchors as section_anchors, example_lines, in_an_example, missing as section_missing)
from wiki_core.short_pages import short_text
from wiki_core.source_config import config_ref_path
from wiki_core.source_lifecycle import (
    source_lifecycle_diagnostics,
    valid_source_id,
    source_lifecycle_transition_diagnostics,
)
from wiki_core.today import page_addresses
from wiki_core.today_answers import replace_answers


class OutdatedCopy(RuntimeError):
    """The selected base exists but its changes are not all in this checkout."""


class AuditPathBoundaryError(ValueError):
    """What a check selected cannot be read inside this repository, and why."""


def _shown_path(path: Path) -> str:
    """A selected path as the reader of the report knows it."""
    path = Path(path)
    if path.name == '_audit_selection_':
        path = path.parent  # Stands for whatever a folder contains.
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def _guard_audit_path(path: Path) -> Path:
    path = Path(path)
    from wiki_core.traversal import is_protected_artifact
    if is_protected_artifact(path):
        raise AuditPathBoundaryError('a protected artifact is read only through its bound command')
    try:
        crossed = is_in_nested_git(path, wiki_root=ROOT)
    except ValueError as exc:
        raise AuditPathBoundaryError(f'{_shown_path(path)}: not a path inside this wiki') from exc
    if crossed:
        raise AuditPathBoundaryError(f'{_shown_path(path)}: a symlink or another repository is in the way')
    return path


def _causes(exc: BaseException) -> Iterator[BaseException]:
    cause: BaseException | None = exc
    while cause is not None:
        yield cause
        cause = cause.__cause__


def _refused_download(exc: BaseException) -> bool:
    """Whether Git did not read something that an ordinary command could download."""
    if not any(isinstance(cause, GitSafetyError) for cause in _causes(exc)):
        return False
    try:
        return is_partial_clone(ROOT)
    except (OSError, GitSafetyError):
        return False  # A Git that does not work downloads nothing either.


def _file_of_the_wiki(name: str | bytes | int | None) -> str:
    """The start of a reason when it is of a file of this wiki; the path of any other file is not told."""
    try:
        return f'{Path(name).relative_to(ROOT).as_posix()}: '
    except (TypeError, ValueError):
        return ''


def _failure_reason(exc: BaseException) -> str:
    """Why a check stopped, in the words of the kit and never in those of a page.

    A library may quote in its message the text it was reading, so an error that
    the kit did not write contributes only what kind of error it is.
    """
    reasons = []
    for cause in _causes(exc):
        if isinstance(cause, (AuditPathBoundaryError, OutdatedCopy, GitSafetyError, ProcessSafetyError)):
            reasons.append(str(cause))
        elif isinstance(cause, subprocess.CalledProcessError):
            reasons.append(f'Git ended with status {cause.returncode}')
        elif isinstance(cause, subprocess.TimeoutExpired):
            reasons.append('Git did not answer in time')
        elif isinstance(cause, UnicodeError):
            place = f'{_shown_path(cause.path)}: ' if isinstance(cause, NotUtf8Error) else ''
            reasons.append(f'{place}the text is not valid UTF-8')
        elif isinstance(cause, OSError):
            reasons.append(f'{_file_of_the_wiki(cause.filename)}{cause.strerror or type(cause).__name__}')
        elif any(Path(frame.filename).parent.name == 'yaml' for frame in traceback.extract_tb(cause.__traceback__)):
            reasons.append('a page header has a value that does not fit its type')
        elif cause is exc:
            reasons.append(f'unexpected {type(cause).__name__}, detailed on the error stream')
    return ': '.join(dict.fromkeys(reasons))


def _audit_read_text(path: Path, *, errors: str = "strict") -> str:
    return read_page_text(_guard_audit_path(path), errors=errors)


def _audit_read_bytes(path: Path) -> bytes:
    return read_page_bytes(_guard_audit_path(path))


def _audit_glob(path: Path, pattern: str):
    path = Path(path)
    _guard_audit_path(path / '_audit_selection_')
    return path.glob(pattern)


REQUIRED_KEYS = {
    "page_id",
    "page_type",
    "context",
    "visibility",
    "updated_at",
    "stale_after_days",
    "sources_policy",
    "gate",
    "sensitive_data_policy",
}


def memory_prefix(config: WikiConfig) -> str:
    """Repo-relative memory root with a trailing slash (prefix-match shape)."""
    return str(config.paths["memory_root"]).rstrip("/") + "/"


def wiki_paths(config: WikiConfig) -> WikiPaths:
    """WikiPaths bound to the CURRENT module ROOT (tests monkeypatch ROOT)."""
    return WikiPaths(ROOT, config)


def context_hub_pages(config: WikiConfig) -> tuple[list[str], list[str]]:
    """Shared editorial discovery, preserving the auditor's primary-page gate."""
    from wiki_core.context_hubs import discover_context_hubs
    by_context, errors = discover_context_hubs(
        ROOT, config, read_page=lambda path: canonical_parse_frontmatter(_guard_audit_path(path)))
    return [path for paths in by_context.values() for path in paths], errors


def primary_pages(config: WikiConfig) -> list[str]:
    """Required method core plus identity-resolved declared context hubs."""
    core = [str(page) for page in (config.audit.get("core_pages") or ())]
    hubs, _ = context_hub_pages(config)
    return core + hubs


# Page-type vocabulary per ontology directory, keyed by the DIRNAME directly
# under the memory root. The dirnames are a SUPERSET of the English defaults and
# the Portuguese names: compatibility so one shared codebase serves localized
# (pt) repo layouts. The page_type values themselves are FROZEN vocabulary
# (persisted in page frontmatter) and must not be renamed.
_ONTOLOGY_DIRNAME_GROUPS: dict[tuple[str, ...], set[str]] = {
    ("ontology", "ontologia"): {"ontology_index", "operational_rule"},
    ("people", "pessoas"): {"ontology_index", "person", "profile"},
    ("holons",): {"ontology_index", "holon"},
    ("roles", "papeis"): {"ontology_index", "role"},
    ("responsibilities", "responsabilidades"): {"ontology_index", "responsibility"},
    ("assignments", "atribuicoes"): {"ontology_index", "assignment"},
    ("projects", "projetos"): {"ontology_index", "project"},
    ("initiatives", "iniciativas"): {"ontology_index", "initiative"},
    ("sources", "fontes"): {"ontology_index", "source", "source_catalog", "artifact", "source_registry", "source_config"},
    ("claims",): {"ontology_index", "claim"},
    ("decisions", "decisoes"): {"ontology_index", "decision"},
    ("insights",): {"ontology_index", "insight"},
    ("actions", "acoes"): {"ontology_index", "action"},
    ("timelines",): {"ontology_index", "timeline"},
    ("evidence", "evidencias"): {"ontology_index", "evidence"},
    ("coverage", "cobertura"): {"ontology_index", "coverage"},
    # External-tool entities (Phase 2): meetings, cards (Jira/tickets) and
    # calendar events, linked to people/decisions/actions/source. Live connectors
    # stay the agent's job; the toolkit only models and audits the entities.
    ("meetings", "reunioes"): {"ontology_index", "meeting"},
    ("cards", "cartoes"): {"ontology_index", "external_card"},
    ("calendar", "calendario"): {"ontology_index", "calendar_event"},
}

ONTOLOGY_DIRNAME_TYPES: dict[str, set[str]] = {
    name: types for names, types in _ONTOLOGY_DIRNAME_GROUPS.items() for name in names
}


def ontology_dir_for(rel: str, config: WikiConfig) -> str | None:
    """Ontology directory (repo-relative) containing `rel`, or None."""
    prefix = memory_prefix(config)
    if not rel.startswith(prefix):
        return None
    head, _, tail = rel[len(prefix):].partition("/")
    if not tail:
        return None  # file directly under the memory root, not in an ontology dir
    if head in ONTOLOGY_DIRNAME_TYPES:
        return prefix + head
    return None


# Generated-id prefixes accepted per relation key. SUPERSET of the English and
# Portuguese prefixes: compatibility so one shared codebase validates localized
# (pt) repos, whose pages already persist pt-generated ids.
RELATION_PREFIXES = {
    "owner": ("person-", "pessoa-", "role-", "papel-", "holon-", "root-"),
    "related_holons": ("holon-",),
    "roles": ("role-", "papel-"),
    "responsibilities": ("responsibility-", "responsabilidade-"),
    "source_refs": ("source-", "sources-", "fonte-", "evidence-", "evidencia-"),
    "claims": ("claim-",),
    "decisions": ("decision-", "decisao-"),
    "actions": ("action-", "acao-"),
}

LINK_AUDIT_FILES = {
    ".github/pull_request_template.md",
    "AGENTS.md",
}


def _compile_local_path_regexes(
    config: WikiConfig,
) -> tuple[re.Pattern[str], re.Pattern[str], re.Pattern[str]]:
    roots = "|".join(re.escape(segment) for segment in top_level_roots(config))
    prefix_re = re.compile(rf"^(?:AGENTS\.md|(?:{roots})(?:/|$))")
    inline_code_re = re.compile(rf"`((?:AGENTS\.md|{roots})(?:/|\b)[^`\n]*)`")
    return prefix_re, inline_code_re, local_path_regex(config)


def build_local_path_regexes(config: WikiConfig) -> None:
    """(Re)build the module-level local-path regexes from the configured roots.

    Kept module-level so the hot loops reuse compiled patterns; main() calls
    this with the loaded config, and tests call it with a fixture config.
    """
    global LOCAL_PATH_PREFIX_RE, INLINE_CODE_LOCAL_PATH_RE, BARE_LOCAL_PATH_RE
    LOCAL_PATH_PREFIX_RE, INLINE_CODE_LOCAL_PATH_RE, BARE_LOCAL_PATH_RE = (
        _compile_local_path_regexes(config)
    )


# Keep import free of worktree configuration reads. The unguarded main path
# binds the actual layout after its boundary check; direct callers using a
# non-default layout must call build_local_path_regexes with their config.
build_local_path_regexes(WikiConfig())

MARKDOWN_LINK_RE = re.compile(
    r"\[[^\]]+\]\((<[^<>\n]*>|[^)\n]+?)(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?\)"
)
MARKDOWN_LINK_LABEL_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
# Fixed: stops at the first space/boundary (the old version swallowed the
# following prose with the space inside the character class, making the check inert).
ABSOLUTE_USER_PATH_RE = re.compile(r"/Users/[A-Za-z0-9._-]+/[^\s)\]]+")
# A traversal disguised as relative that climbs up to the author's home (e.g. ../../../../Downloads/...).
HOME_TRAVERSAL_RE = re.compile(r"(?:\.\./){2,}[^\s)\]]*Downloads[^\s)\]]*")
IMPACT_METADATA_FRONTMATTER_RE = re.compile(
    r"^\s*(updated_at|last_updated|date_modified|modified_at|last_ingested_at|"
    r"source_type|ingestion_state|refresh_policy|refresh_cadence_days|"
    r"next_refresh_at|refresh_trigger|refresh_priority):\s*.+$",
    re.IGNORECASE,
)
IMPACT_METADATA_BODY_RE = re.compile(
    r"^\s*(Atualizado em|Last updated|Updated at):\s*.+$",
    re.IGNORECASE,
)

TEXT_SCAN_SUFFIXES = {".md", ".py", ".yaml", ".yml", ".json", ".txt", ".csv", ".toml", ".ini", ".cfg", ".sh"}
# Files that legitimately contain example secret patterns (fixtures, detector).
SECRET_SCAN_SKIP_PREFIXES = ("tests/", "wiki_core/detectors/")
PUBLIC_VISIBILITIES = {"public", "public_candidate"}
PROMOTION_REQUIRED_FIELDS = (
    "consent_by",
    "promoted_fields",
    "source_visibility",
    "anonymized",
    "approved_gate",
    "revert_plan",
)
# Placeholder phrases from the ingestion generator (multi-word to avoid matching
# substrings of real prose). Includes es, pt and en to support every language.
QUADRANT_PLACEHOLDERS = (
    "a preencher", "explicitar se ausente", "preencher apos leitura",
    "to fill in", "state if absent", "fill in after",
)
# Accepted markers for the quadrants section (pt or en).
QUADRANTS_HEADERS = ("## Cuadrantes", "## Quadrantes", "## Quadrants")
# Caches deliberately unversioned (gitignored): links/evidence_refs pointing to
# them reference a local cache or the original on Drive and are not required in
# the repo (otherwise the auditor would fail on a clean clone/CI).
GITIGNORED_LINK_PREFIXES = ("data/raw", "data/derived")

# Entity mention -> link (warn). Pages of these types (and any page in an ontology
# dir) are "linkable entities": when their title/alias is named in another page's
# prose without a link, the auditor WARNS (never blocks) so the wiki stays
# connected. Conservative to avoid noise: minimum alias length + a common-word
# denylist; matches outside code/links only; one warning per page; one link to the
# entity, anywhere in the page, is enough for all its names.
ENTITY_PAGE_TYPES = {
    "person", "source", "decision", "holon", "role", "responsibility",
    "project", "initiative", "claim", "insight", "action", "timeline",
    "evidence", "assignment", "meeting", "external_card", "calendar_event",
}
ENTITY_CANONICAL_NAME_PAGE_TYPES = ENTITY_PAGE_TYPES - {
    "action", "timeline", "evidence", "assignment",
}
# Generated source events and append-only logs may intentionally preserve raw or
# historical wording. Requiring retroactive link edits there creates audit noise
# and can weaken provenance; canonical pages remain covered by mention links.
MENTION_LINK_EXEMPT_PAGE_TYPES = APPEND_ONLY_PAGE_TYPES
DIRECTORY_LINK_EXEMPT_PAGE_TYPES = APPEND_ONLY_PAGE_TYPES
DRIVE_ARTIFACT_LINK_EXEMPT_PAGE_TYPES = APPEND_ONLY_PAGE_TYPES
MENTION_MIN_ALIAS_LEN = 4
MENTION_COMMON_WORDS = {
    "index", "source", "memory", "memoria", "memorias", "note", "page", "pages",
    "status", "gate", "owner", "system", "sistema", "context", "contexto",
}
ENTITY_TITLE_PREFIX_RE = re.compile(
    r"^(?:pessoa|person|fonte|source|projeto|project|claim|decisao|decision)\s*-\s*",
    re.IGNORECASE,
)

# Strict local mode (--strict-local): requires links to derived/raw artifacts
# (gitignored) to actually exist on disk. Default False for clean clone/CI.
STRICT_LOCAL = False

# --list-stale-gaps: lists each memory page without declared freshness (instead
# of just the total). The check itself does not fail (warning) until the owner
# triages the windows.
LIST_STALE_GAPS = False


def run_git(args: list[str]) -> str:
    try:
        output = subprocess.check_output(
            ["git", *args],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        # Blob contents and NUL-separated paths must retain exact bytes;
        # only ordinary textual command metadata may be trimmed.
        return output if args and (args[0] == "show" or "-z" in args) else output.strip()
    except subprocess.CalledProcessError:
        return ""


def changed_paths_for_audit(*, both_names: bool = False, strict: bool = False) -> set[str]:
    """Current diff against the likely PR base plus working tree changes.

    Of a file that moved, Git tells only the new name, unless ``both_names``. A
    comparison that Git could not make has no paths, or stops the check with
    ``strict``: nobody can say that such a change touches nothing.
    """
    diffs = [["--name-only"], ["--cached", "--name-only"]]
    for base in ("origin/main", "main"):
        if run_git(["rev-parse", "--verify", "--quiet", base]):
            diffs.append(["--name-only", f"{base}...HEAD"])
            break
    # Without -z, Git would quote a name with an accent and no check would find the page. Without
    # --relative, it would tell the paths of a wiki below the top of its repository from that top.
    options = ["-z", "--relative", "--no-renames"] if both_names else ["-z", "--relative"]
    ask = _git_diff if strict else run_git
    return {path for args in diffs for path in ask(["diff", *options, *args]).split("\0") if path}


def _git_diff(args: list[str]) -> str:
    """``run_git`` for a comparison whose failure is not an empty answer."""
    result = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if result.returncode:
        raise AuditPathBoundaryError("git diff could not read the audit base; it takes a copy with the whole history")
    return result.stdout


@functools.lru_cache(maxsize=1)
def _audit_base_ref() -> str | None:
    for base in ("origin/main", "main"):
        if run_git(["rev-parse", "--verify", "--quiet", base]):
            return base
    return None


# What changed pages were at the audit base, or at another commit, read together.
# ``None`` is a page that it does not have; what is not here is asked by itself.
_base_page_bodies: ContextVar[Mapping[tuple[str, str], bytes | None]] = ContextVar(
    'wiki_audit_base_page_bodies', default=MappingProxyType({}))


def _is_plain_git_name(rel: str) -> bool:
    """Whether Git prints this name as it is and reads it back as one path."""
    return (rel.isascii() and rel.isprintable() and rel == rel.strip()
            and not rel.startswith(':') and '"' not in rel and '\\' not in rel)


@contextmanager
def _audit_base_batch(paths: Iterable[str], base: str | None = None) -> Iterator[None]:
    """Prepare ``_text_at_audit_base`` for the changed pages with few processes.

    Each answer equals the one of the single commands. They still run for a name
    that is not plain, for a wiki below the top of its repository and for every
    page of a batch that could not be completed.
    """
    from wiki_core.git_env import git_tree_blobs, read_git_blobs

    def read(args: Sequence[str], input_bytes: bytes | None) -> bytes:
        return subprocess.run(["git", *args], cwd=ROOT, input=input_bytes, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout

    base = base or _audit_base_ref()
    selected = [rel for rel in paths if _is_plain_git_name(rel)]
    bodies: dict[tuple[str, str], bytes | None] = {}
    if base and selected:
        try:
            if not read(["rev-parse", "--show-prefix"], None).strip():
                blobs = git_tree_blobs(read(["ls-tree", "-r", "-z", base], None))
                present = [rel for rel in selected if rel in blobs]
                contents = list(read_git_blobs(read, [blobs[rel] for rel in present]))
                texts = {**dict.fromkeys(selected), **dict(zip(present, contents))}
                bodies = {(base, rel): text for rel, text in texts.items()}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    token = _base_page_bodies.set(bodies)
    try:
        yield
    finally:
        _base_page_bodies.reset(token)


@functools.lru_cache(maxsize=None)
def _text_at_audit_base(rel: str, base: str | None = None, *, errors: str = "strict") -> str | None:
    base = base or _audit_base_ref()
    if not base:
        return None
    prepared = _base_page_bodies.get()
    if (base, rel) in prepared:
        raw = prepared[base, rel]
        return None if raw is None else raw.decode("utf-8", errors)
    # Without -z, Git would quote a name with an accent and the page would look new.
    if rel not in run_git(["ls-tree", "-r", "-z", "--name-only", base, "--", rel]).split("\0"):
        return None
    try:
        return subprocess.check_output(
            ["git", "show", f"{base}:./{rel}"],  # The path of the lines above starts at the wiki, and not at the top.
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", errors)
    except subprocess.CalledProcessError:
        return None


def _record_at(commit: str, rel: str) -> str | None:
    """What an append-only page was at a commit, or ``None`` when that commit does not have it.

    The other checks take a page that Git does not hand over for one that was not
    there. Here that would ask to rewrite every old entry, so it stops and names
    the page. A lost letter is read as in the page of today.
    """
    text = _text_at_audit_base(rel, commit, errors="replace")
    if text is not None:
        return text
    there = subprocess.run(["git", "ls-tree", "-r", "-z", "--name-only", commit, "--", rel], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if there.returncode == 0 and rel not in os.fsdecode(there.stdout).split("\0"):
        return None
    left_out = PartialCloneError("this partial clone does not have it; use a complete clone")
    raise AuditPathBoundaryError(f'{rel}: this page could not be read at the audit base') from (
        left_out if _refused_download(left_out) else None)


def old_entries_apart(
    errors: list[str], config: WikiConfig
) -> tuple[list[str], list[Citation], list[str], Exception | None]:
    """The errors to tell, what the old entries of the append-only pages cite, and the errors that nobody can place.

    Nobody can say if an entry is old in a copy without the commit where the
    change left the main branch, or without the text that the page had there. The
    last answer is why that text could not be read.
    """
    paths = wiki_paths(config)
    found = citations_of_records(errors, paths)
    if not found:
        return errors, [], [], None
    others = [message for message in errors if message not in found]
    base = _audit_base_ref()
    start = run_git(["merge-base", "HEAD", base]) if base else ""
    if not start:
        return others, [], list(found), None
    old: set[Citation] = set()
    pages = sorted({citation.path for citation in found.values()})
    with _audit_base_batch(pages, start):
        for rel in pages:
            try:
                before = _record_at(start, rel)
            except AuditPathBoundaryError as exc:
                return others, [], list(found), exc
            old |= already_there((citation for citation in found.values() if citation.path == rel), before,
                                 _audit_read_text(ROOT / rel, errors="replace"), paths)
    return [message for message in errors if found.get(message) not in old], sorted(old), [], None


def _history_git_tree(*args: str, input_bytes: bytes | None = None) -> bytes:
    """Run bounded local Git for historical inventory and blob reads."""
    from wiki_core.git_env import local_git_tree
    try:
        return local_git_tree(ROOT, '-c', 'core.fsmonitor=false',
                              '-c', 'core.untrackedCache=false',
                              '-c', 'core.hooksPath=/dev/null',
                              '-c', 'core.useReplaceRefs=false', *args, input_bytes=input_bytes)
    except (OSError, ValueError) as exc:
        raise AuditPathBoundaryError(f'git {args[0]} could not read the audit base') from exc


def _history_base_sha(base: str) -> str:
    try:
        sha = _history_git_tree('rev-parse', '--verify', f'{base}^{{commit}}').decode('ascii').strip()
    except UnicodeError as exc:
        raise AuditPathBoundaryError(f'the audit base {base} is not a commit') from exc
    if not re.fullmatch(r'(?:[a-f0-9]{40}|[a-f0-9]{64})', sha):
        raise AuditPathBoundaryError(f'the audit base {base} is not a commit')
    return sha


def _historical_markdown_paths(base_sha: str, canonical_prefix: str) -> list[str]:
    """Select Markdown paths from tree metadata, before searching any blob.

    This bounds the legacy audit's search; it does not authorize any path or
    establish a context-policy boundary. The caller must qualify the complete
    selection independently before invoking this legacy check.
    """
    raw = _history_git_tree('ls-tree', '-r', '-z', '--name-only', base_sha)
    if raw and not raw.endswith(b'\0'):
        raise AuditPathBoundaryError('Git listed only part of the audit base')
    try:
        paths = [item.decode('utf-8') for item in raw.split(b'\0') if item]
    except UnicodeError as exc:
        raise AuditPathBoundaryError('the audit base has a file name that cannot be read') from exc
    if len(paths) != len(set(paths)):
        raise AuditPathBoundaryError('Git listed a file of the audit base twice')
    selected = sorted(rel for rel in paths if rel.endswith('.md') and rel.startswith(canonical_prefix))
    # A literal backslash can be reinterpreted as a separator on Windows.
    for rel in selected:
        if '\\' in rel:
            raise AuditPathBoundaryError(f'{rel}: the file name has a backslash in the audit base')
    return selected


def _grep_selected_history(base_sha: str, pattern: str, paths: list[str]) -> set[str]:
    """Search only exact selected Git paths; never use an empty pathspec."""
    from wiki_core.git_env import local_git_command, local_git_environment
    if not paths:
        return set()
    if len(paths) != len(set(paths)) or any('\\' in rel for rel in paths):
        raise AuditPathBoundaryError('the audit base cannot be searched by these file names')
    unexpected = 'git grep answered something else about the audit base'
    matches: set[str] = set()
    batch: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal size
        if not batch:
            return
        try:
            argv = [*local_git_command(ROOT),
                    '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false',
                    '-c', 'core.hooksPath=/dev/null', '-c', 'core.useReplaceRefs=false',
                    'grep', '--no-textconv', '--no-recurse-submodules', '-l', '-z', '-E', pattern, base_sha, '--',
                    *(':(literal)' + item for item in batch)]
            result = subprocess.run(argv, capture_output=True, env=local_git_environment(), timeout=30)
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            raise AuditPathBoundaryError('git grep could not search the audit base') from exc
        if result.returncode not in (0, 1):
            raise AuditPathBoundaryError('git grep could not search the audit base: '
                                         f'Git ended with status {result.returncode}')
        if ((result.returncode == 1 and result.stdout) or (result.returncode == 0 and not result.stdout)
                or (result.stdout and not result.stdout.endswith(b'\0')) or len(result.stdout) > 1_000_000):
            raise AuditPathBoundaryError(unexpected)
        prefix = (base_sha + ':').encode('ascii')
        allowed = set(batch)
        for entry in result.stdout.split(b'\0'):
            if not entry:
                continue
            if not entry.startswith(prefix):
                raise AuditPathBoundaryError(unexpected)
            try:
                rel = entry[len(prefix):].decode('utf-8')
            except UnicodeError as exc:
                raise AuditPathBoundaryError(unexpected) from exc
            if rel not in allowed or rel in matches:
                raise AuditPathBoundaryError(unexpected)
            matches.add(rel)
        batch.clear()
        size = 0

    for rel in paths:
        encoded_size = len(rel.encode('utf-8')) + len(':(literal)')
        if encoded_size > 6000:
            raise AuditPathBoundaryError(f'{rel}: the file name is too long to search in the audit base')
        # A command of Windows takes some 32,000 characters. Starting Git costs far more than what it searches.
        if len(batch) >= 512 or size + encoded_size > 20_000:
            flush()
        batch.append(rel)
        size += encoded_size
    flush()
    return matches


# Bodies of the historical selection being audited, by revision and path. Only
# ``_history_batch`` fills it, and leaving that block empties it again.
_history_bodies: ContextVar[Mapping[tuple[str, str], bytes]] = ContextVar(
    'wiki_audit_history_bodies', default=MappingProxyType({}))


@contextmanager
def _history_batch(base_sha: str, paths: Iterable[str]) -> Iterator[None]:
    """Read the selected bodies together, for ``_history_text`` to return.

    A wiki has far more base pages than it has checks, and one Git process per
    page dominated the audit. The batch only changes how the same bytes are
    obtained: when it is not complete it is dropped, and ``_history_text``
    reads each page by itself and reports what is unavailable.
    """
    from wiki_core.git_env import git_tree_blobs, read_git_blobs
    selected = sorted(paths)
    bodies: dict[tuple[str, str], bytes] = {}
    if selected:
        try:
            blobs = git_tree_blobs(_history_git_tree('ls-tree', '-r', '-z', '--full-tree', base_sha))
            contents = read_git_blobs(
                lambda args, input_bytes: _history_git_tree(*args, input_bytes=input_bytes),
                [blobs[rel] for rel in selected])
            bodies = {(base_sha, rel): raw for rel, raw in zip(selected, contents)}
        except (KeyError, ValueError):
            pass
    token = _history_bodies.set(bodies)
    try:
        yield
    finally:
        _history_bodies.reset(token)


def _history_text(base_sha: str, rel: str) -> str:
    raw = _history_bodies.get().get((base_sha, rel))
    try:
        if raw is None:
            raw = _history_git_tree('show', f'{base_sha}:{rel}')
        return raw.decode('utf-8')
    except (AuditPathBoundaryError, UnicodeError) as exc:
        raise AuditPathBoundaryError(f'{rel}: this page could not be read at the audit base') from exc


def _action_candidate_texts_by_path_at_ref(base: str) -> dict[str, str]:
    """Read every base action candidate without trusting one textual spelling.

    Valid YAML may carry comments or flow style, while malformed action
    frontmatter still needs a path-level fail-closed record. Enumerating the
    base Markdown tree avoids turning either case into apparent new content.
    """

    if not base:
        return {}
    canonical_prefix = memory_prefix(load_config(ROOT))
    base_sha = _history_base_sha(base)
    tree_paths = set(_historical_markdown_paths(base_sha, canonical_prefix))
    matched_paths = _grep_selected_history(base_sha, r"page_type[[:space:]]*:", sorted(tree_paths))
    action_directory_paths = {
        rel
        for rel in tree_paths
        if any(part in {"actions", "acoes"} for part in Path(rel).parts[:-1])
    }

    candidates: dict[str, str] = {}
    selected = matched_paths | action_directory_paths
    with _history_batch(base_sha, selected):
        for rel in sorted(selected):
            if not rel.endswith(".md"):
                continue
            text = _history_text(base_sha, rel)
            values, _body = canonical_parse_frontmatter(text)
            flat_values, _errors = parse_frontmatter_flat_with_errors(text)
            action_directory = rel in action_directory_paths
            if (
                str(values.get("page_type") or "") == "action"
                or str(flat_values.get("page_type") or "") == "action"
                or action_directory
            ):
                candidates[rel] = text
    if _history_base_sha(base) != base_sha:
        raise AuditPathBoundaryError(f'the audit base {base} moved during the audit; run it again')
    return dict(sorted(candidates.items()))


@functools.lru_cache(maxsize=1)
def _base_action_candidate_texts_by_path() -> dict[str, str]:
    base = _audit_base_ref()
    return _action_candidate_texts_by_path_at_ref(base) if base else {}


def _action_texts_by_page_id_from_candidates(
    candidates_by_path: dict[str, str],
) -> dict[str, tuple[tuple[str, str], ...]]:
    grouped: dict[str, list[tuple[str, str]]] = {}
    for rel, text in candidates_by_path.items():
        values, _body = canonical_parse_frontmatter(text)
        if str(values.get("page_type") or "") != "action":
            continue
        page_id = str(values.get("page_id") or "").strip()
        if page_id:
            grouped.setdefault(page_id, []).append((rel, text))
    return {
        page_id: tuple(sorted(candidates))
        for page_id, candidates in grouped.items()
    }


@functools.lru_cache(maxsize=1)
def _base_action_texts_by_page_id() -> dict[str, tuple[tuple[str, str], ...]]:
    """Index valid base action identity so renames cannot bypass the gate."""

    return _action_texts_by_page_id_from_candidates(
        _base_action_candidate_texts_by_path()
    )


def _malformed_actions_from_candidates(
    candidates_by_path: dict[str, str],
) -> dict[str, str]:
    malformed: dict[str, str] = {}
    for rel, text in candidates_by_path.items():
        values, _body = canonical_parse_frontmatter(text)
        page_id = str(values.get("page_id") or "").strip()
        if str(values.get("page_type") or "") == "action" and page_id:
            continue
        flat_values, _errors = parse_frontmatter_flat_with_errors(text)
        # Action directories also contain explicit indexes/queues. A valid
        # non-action page there is not a malformed action and must not acquire
        # a fictional lifecycle merely because of its parent directory.
        flat_page_type = str(flat_values.get("page_type") or "").strip()
        if flat_page_type and flat_page_type != "action":
            continue
        malformed[rel] = str(flat_values.get("page_id") or "").strip()
    return malformed


@functools.lru_cache(maxsize=1)
def _malformed_base_actions() -> dict[str, str]:
    """Base action candidates that cannot establish canonical identity."""

    return _malformed_actions_from_candidates(
        _base_action_candidate_texts_by_path()
    )


@functools.lru_cache(maxsize=1)
def _base_source_texts_by_page_id() -> dict[str, tuple[tuple[str, str], ...]]:
    """Index source identity at the audit base so renames cannot bypass policy."""

    base = _audit_base_ref()
    if not base:
        return {}
    canonical_prefix = memory_prefix(load_config(ROOT))
    grouped: dict[str, list[tuple[str, str]]] = {}
    base_sha = _history_base_sha(base)
    paths = _historical_markdown_paths(base_sha, canonical_prefix)
    matches = _grep_selected_history(base_sha, r"^page_type:[[:space:]]*['\"]?source['\"]?[[:space:]]*$", paths)
    with _history_batch(base_sha, matches):
        for rel in sorted(matches):
            text = _history_text(base_sha, rel)
            values, _body = canonical_parse_frontmatter(text)
            if str(values.get("page_type") or "") != "source":
                continue
            page_id = str(values.get("page_id") or "").strip()
            if page_id:
                grouped.setdefault(page_id, []).append((rel, text))
    if _history_base_sha(base) != base_sha:
        raise AuditPathBoundaryError(f'the audit base {base} moved during the audit; run it again')
    return {
        page_id: tuple(sorted(candidates))
        for page_id, candidates in grouped.items()
    }


def _semantic_impact_text(text: str) -> str:
    """Text used by impact propagation.

    Impact review is about downstream meaning. Link retargeting, date stamps and
    markdown reflow are validated elsewhere, so they should not force every
    backlink to be re-reviewed.
    """
    normalized: list[str] = []
    in_frontmatter = False
    for index, line in enumerate(text.splitlines()):
        if index == 0 and line.strip() == "---":
            in_frontmatter = True
            continue
        if in_frontmatter and line.strip() == "---":
            in_frontmatter = False
            continue
        if in_frontmatter and IMPACT_METADATA_FRONTMATTER_RE.match(line):
            continue
        if IMPACT_METADATA_BODY_RE.match(line):
            continue
        normalized.append(MARKDOWN_LINK_LABEL_RE.sub(lambda match: match.group(1), line))
    return re.sub(r"\s+", " ", "\n".join(normalized)).strip()



def _logical_comment_only(previous: str, current: str) -> bool:
    """Recognize a single logical comment without asserting physical preimage proof.

    Legacy v4 writers normalized input newlines; v7 can bind a logical Git
    revision while its physical checkout preimage is unavailable to this audit.
    This classification never supplies a CAS value or an exact-byte receipt.
    """
    from wiki_core.action_transition import (
        ActionTransitionError, _comment_payload_matches, _comment_suffix_preserves_content, _logical_eol,
        _parse_document, _render_document, action_transition_diagnostics,
        operational_comment_receipt,
    )
    if operational_comment_receipt(previous, current) is not None:
        return True
    before, after = _logical_eol(previous), _logical_eol(current)
    try:
        old_fm, old_body = _parse_document(before)
        new_fm, new_body = _parse_document(after)
        old_history = old_fm.get('action_state_history') or []
        new_history = new_fm.get('action_state_history') or []
        if (not isinstance(old_history, list) or not isinstance(new_history, list)
                or len(new_history) != len(old_history) + 1
                or not isinstance(new_history[-1], dict)):
            return False
        version = new_history[-1].get('schema_version')
        if version == 'wiki_action_transition_receipt.v4':
            return operational_comment_receipt(before, after) is not None
        if version != 'wiki_action_transition_receipt.v7':
            return False
        return (_comment_suffix_preserves_content(old_fm, new_fm, old_body, new_body)
                and _comment_payload_matches(new_history[-1], new_fm)
                and not action_transition_diagnostics(before, after)
                and _render_document(new_fm, new_body) == after)
    except (ActionTransitionError, TypeError, ValueError):
        return False


def _link_or_metadata_only_change(rel: str) -> bool:
    if not rel.endswith(".md"):
        return False
    current = ROOT / rel
    if not current.exists():
        return False
    previous = _text_at_audit_base(rel)
    if previous is None:
        return False
    try:
        current_text = _audit_read_bytes(current).decode("utf-8")
    except UnicodeDecodeError:
        return False
    # A logical comment is not a physical preimage witness. Physical changes
    # remain visible to integrity, authorization and CAS.
    if _logical_comment_only(previous, current_text):
        return True
    return _semantic_impact_text(previous) == _semantic_impact_text(current_text)


def _impact_relevant_changed_paths() -> set[str]:
    changed = changed_paths_for_audit()
    pages = [rel for rel in changed if rel.endswith(".md") and (ROOT / rel).exists()]
    with _audit_base_batch(pages):
        return {rel for rel in changed if not _link_or_metadata_only_change(rel)}


def _action_adoption_baseline(
    errors: list[str], config: WikiConfig
) -> tuple[str | None, bool]:
    """Return a one-PR pre-gate action base, or an invalid-receipt flag.

    A receipt already present at the PR base is inert and immutable: normal
    action auditing resumes against that PR base. Only a newly added, fully
    verified receipt can substitute its exact pre-gate baseline once.
    """

    rel = ACTION_ADOPTION_RECEIPT_PATH
    path = ROOT / rel
    previous_text = _text_at_audit_base(rel)
    if previous_text is not None:
        if not path.is_file():
            errors.append(
                f"{rel}: action adoption receipt cannot be deleted "
                "[action_adoption_receipt_deleted]"
            )
            return None, True
        current_bytes = _audit_read_bytes(path)
        if current_bytes != previous_text.encode("utf-8"):
            errors.append(
                f"{rel}: action adoption receipt is immutable "
                "[action_adoption_receipt_rewritten]"
            )
            return None, True
        return None, False
    if not path.is_file():
        return None, False

    try:
        receipt = yaml.safe_load(_audit_read_text(path)) or {}
    except yaml.YAMLError:
        receipt = {}
    if not isinstance(receipt, dict):
        errors.append(
            f"{rel}: action adoption receipt must be a mapping "
            "[invalid_action_adoption_receipt]"
        )
        return None, True
    base_ref = _audit_base_ref()
    audit_base_commit = run_git(["rev-parse", base_ref]) if base_ref else ""
    findings = verify_action_adoption_git_contract(
        ROOT,
        receipt,
        repo_id=config.repo_id,
        memory_root=str(config.paths["memory_root"]),
        audit_base_commit=audit_base_commit,
    )
    if findings:
        for finding in findings:
            errors.append(
                f"{rel}: {finding} [invalid_action_adoption_receipt]"
            )
        return None, True
    return str(receipt.get("baseline_commit") or ""), False


def audit_action_state_transitions(errors: list[str]) -> None:
    """Reject unaudited lifecycle edits to existing action pages.

    Read compatibility remains in ``resolve_action_state``.  This gate is only
    about writes: when an action already exists at the PR base, a changed
    semantic ``action_state`` must carry the append-only receipt chain emitted
    by the central writer. Equivalent legacy-to-canonical adoption remains a
    migration no-op and is not blocked. Structural retirement is permitted
    only for a valid canonical terminal action already present at that base.
    """

    config = load_config(ROOT)
    adoption_base, adoption_invalid = _action_adoption_baseline(errors, config)
    if adoption_invalid:
        return
    if adoption_base:
        base_candidates = _action_candidate_texts_by_path_at_ref(adoption_base)
        base_by_page_id = _action_texts_by_page_id_from_candidates(base_candidates)
        malformed_base_actions = _malformed_actions_from_candidates(base_candidates)
    else:
        base_by_page_id = _base_action_texts_by_page_id()
        malformed_base_actions = _malformed_base_actions()
    base_by_path = {
        base_rel: text
        for candidates in base_by_page_id.values()
        for base_rel, text in candidates
    }
    base_page_id_by_path = {
        base_rel: page_id
        for page_id, candidates in base_by_page_id.items()
        for base_rel, _text in candidates
    }
    # Portable documentation and synthetic fixtures may contain authored
    # action examples. The lifecycle writer governs only canonical pages under
    # the consumer's configured memory root.
    canonical_prefix = memory_prefix(config)
    changed = {
        rel
        for rel in changed_paths_for_audit()
        if rel.startswith(canonical_prefix)
    }
    untracked = set(run_git(["ls-files", "--others", "--exclude-standard", "-z"]).split("\0"))
    untracked = {rel for rel in untracked if rel.startswith(canonical_prefix)}
    current_action_locations: dict[str, set[str]] = {}
    for rel in sorted(changed | untracked):
        if not rel.endswith(".md") or not (ROOT / rel).is_file():
            continue
        values, _body = canonical_parse_frontmatter(
            _audit_read_text(ROOT / rel, errors="replace")
        )
        if str(values.get("page_type") or "") != "action":
            continue
        page_id = str(values.get("page_id") or "").strip()
        if page_id:
            current_action_locations.setdefault(page_id, set()).add(rel)

    for rel in sorted(changed | untracked):
        if not rel.endswith(".md"):
            continue
        current_path = ROOT / rel
        if rel in malformed_base_actions:
            errors.append(
                f"{rel}: existing base action has malformed or incomplete "
                "frontmatter; repair must preserve and validate its lifecycle origin "
                "[malformed_base_action]"
            )
            continue
        if not current_path.is_file():
            base_page_id = base_page_id_by_path.get(rel)
            if base_page_id and base_page_id not in current_action_locations:
                if len(base_by_page_id[base_page_id]) != 1:
                    errors.append(
                        f"{rel}: action page_id matches multiple base actions; "
                        "retirement lifecycle origin is ambiguous "
                        "[ambiguous_base_action_identity]"
                    )
                    continue
                previous_text = base_by_path[rel]
                previous_values, _body = canonical_parse_frontmatter(previous_text)
                resolution = resolve_action_state(previous_values)
                if resolution.source == "action_state" and resolution.terminal:
                    # Retirement removes only a live projection. The approved
                    # Git base retains the terminal facts and receipt history.
                    # Read the base, never an intermediate working-tree cancel.
                    for diagnostic in action_transition_diagnostics(
                        previous_text, previous_text
                    ):
                        errors.append(
                            f"{rel}: {diagnostic.message} [{diagnostic.code}]"
                        )
                    continue
                errors.append(
                    f"{rel}: only an action already canonically terminal at the "
                    "audit base can be retired; transition it with a receipt "
                    "and approve that change before deleting the page "
                    "[action_page_deleted]"
                )
            continue
        try:
            current_text = _audit_read_bytes(current_path).decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"{rel}: action is not valid UTF-8 [invalid_action_utf8]")
            continue
        current_values, _body = canonical_parse_frontmatter(current_text)
        current_is_action = str(current_values.get("page_type") or "") == "action"
        previous_text = base_by_path.get(rel)
        if previous_text is None:
            if not current_is_action:
                continue
            page_id = str(current_values.get("page_id") or "").strip()
            candidates = base_by_page_id.get(page_id, ())
            if len(candidates) > 1:
                errors.append(
                    f"{rel}: action page_id matches multiple base actions; "
                    "rename/copy lifecycle origin is ambiguous "
                    "[ambiguous_base_action_identity]"
                )
                continue
            if candidates:
                _previous_rel, previous_text = candidates[0]
            else:
                # New action creation has no prior lifecycle edge. Its
                # canonical initial state is enforced by the shape gate. It
                # cannot fabricate pre-creation transition history.
                history = current_values.get("action_state_history")
                if history not in (None, []):
                    errors.append(
                        f"{rel}: a new action cannot author historical transition "
                        "receipts [new_action_history_not_allowed]"
                    )
                continue
        for diagnostic in action_transition_diagnostics(previous_text, current_text):
            errors.append(f"{rel}: {diagnostic.message} [{diagnostic.code}]")


def audit_source_lifecycle_transitions(errors: list[str]) -> None:
    """Reject source lifecycle edits that bypass transition/receipt policy.

    New source pages have no prior edge and are validated by the frontmatter
    contract. Existing pages are matched by path and then stable ``page_id`` so
    a rename cannot turn a transition into an apparent creation.
    """

    base_by_page_id = _base_source_texts_by_page_id()
    base_by_path = {
        base_rel: text
        for candidates in base_by_page_id.values()
        for base_rel, text in candidates
    }
    changed = changed_paths_for_audit()
    for rel in sorted(changed):
        if not rel.endswith(".md"):
            continue
        current_path = ROOT / rel
        if not current_path.is_file():
            continue
        current_text = _audit_read_text(current_path, errors="replace")
        current_values, _body = canonical_parse_frontmatter(current_text)
        if str(current_values.get("page_type") or "") != "source":
            continue
        previous_text = base_by_path.get(rel)
        if previous_text is None:
            page_id = str(current_values.get("page_id") or "").strip()
            candidates = base_by_page_id.get(page_id, ())
            if len(candidates) > 1:
                errors.append(
                    f"{rel}: source page_id matches multiple base sources; "
                    "lifecycle origin is ambiguous "
                    "[ambiguous_base_source_identity]"
                )
                continue
            if candidates:
                _previous_rel, previous_text = candidates[0]
            else:
                continue
        for diagnostic in source_lifecycle_transition_diagnostics(
            previous_text, current_text
        ):
            errors.append(f"{rel}: {diagnostic.message} [{diagnostic.code}]")


@functools.lru_cache(maxsize=1)
def _audit_git_inventory() -> list[str]:
    """Read exact tracked and non-ignored working-tree names, never file bodies."""
    names = set()
    for args in (['git', 'ls-files', '-z'],
                 ['git', 'ls-files', '--others', '--exclude-standard', '-z']):
        try:
            data = subprocess.check_output(args, cwd=ROOT, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise AuditPathBoundaryError('Git path inventory unavailable; audit coverage cannot be established') from exc
        if data and not data.endswith(b'\0'):
            raise AuditPathBoundaryError('Git path inventory unavailable; audit coverage cannot be established')
        names.update(os.fsdecode(raw) for raw in data.split(b'\0') if raw)
    return sorted(names)


@functools.lru_cache(maxsize=1)
def tracked_files() -> list[str]:
    return [rel for rel in _audit_git_inventory() if (ROOT / rel).exists()]


# The files that the checks of one page at a time look at, or None for all.
_judged_paths: ContextVar[frozenset[str] | None] = ContextVar('wiki_audit_judged_paths', default=None)


@contextmanager
def judging_only(paths: Iterable[str] | None) -> Iterator[None]:
    """Limit the checks that judge each file by itself to these files.

    A check that compares pages, or follows what leads from one to another,
    still sees every page: a change may break what it did not touch.
    """
    token = _judged_paths.set(None if paths is None else frozenset(paths))
    try:
        yield
    finally:
        _judged_paths.reset(token)


def _judged(files: list[str]) -> list[str]:
    only = _judged_paths.get()
    return files if only is None else [rel for rel in files if rel in only]


def _closed_folder(path: Path) -> str:
    """What to say when nobody can follow a path to its end: the first folder that does not open."""
    folders = [folder for folder in reversed(path.parents) if folder == ROOT or ROOT in folder.parents]
    closed = next((folder for folder in folders if not os.access(folder, os.X_OK)), path)
    return f'{_shown_path(closed)}: no permission to open it, so what it has was not read'


def audit_nested_repository_boundary(errors: list[str]) -> None:
    """Reject selected working-tree paths crossing a boundary before body reads."""
    try:
        inventory = _audit_git_inventory()
    except AuditPathBoundaryError as exc:
        errors.append(_failure_reason(exc))
        return
    for rel in inventory:
        try:
            nested = is_in_nested_git(ROOT / rel, wiki_root=ROOT)
        except ValueError:
            errors.append(f'{rel}: invalid path; audit coverage unavailable')
            continue
        except PermissionError:
            if (closed := _closed_folder(ROOT / rel)) not in errors:
                errors.append(closed)
            continue
        if nested:
            errors.append(f'{rel}: nested repository or symlink boundary limits audit coverage; inspect it separately')


def audit_configured_path_boundaries(errors: list[str], config: WikiConfig) -> None:
    """Check configured audit locations without opening their contents."""
    refs = {str(value) for key, value in config.paths.items()
            if isinstance(value, str) and value and (key.endswith('_root') or key.endswith('_page'))}
    paths = wiki_paths(config)
    for name in ('memory_root', 'references_root', 'raw_root', 'derived_root', 'skills_root',
                 'system_dir', 'ingest_dir', 'ingest_events_dir', 'ingest_archive_dir',
                 'decisions_dir', 'actions_dir', 'sources_dir', 'pending_actions_file',
                 'log_page', 'operation_page', 'operational_pass_page', 'command_reference_page',
                 'source_registry_page', 'input_stage_page', 'templates_root'):
        try:
            refs.add(str(getattr(paths, name).relative_to(ROOT)))
        except (KeyError, TypeError, ValueError):
            errors.append('configured audit location is invalid')
    for section, keys in ((config.coverage, ('methodology_source_page', 'coverage_matrix_page')),
                          (config.root_entity, ('page', 'input_stage_page')),
                          (config.templates, ('overlays_root',))):
        for key in keys:
            value = section.get(key)
            if isinstance(value, str) and value:
                refs.add(value)
    refs.update(str(value) for value in (config.audit.get('core_pages') or ()) if isinstance(value, str) and value)
    custody = config.audit.get('wiki_text_storage')
    if isinstance(custody, dict) and isinstance(custody.get('roots'), list):
        refs.update(value for value in custody['roots'] if isinstance(value, str) and value)
    concepts = config.audit.get('operational_concept_links')
    if isinstance(concepts, dict):
        for page, targets in concepts.items():
            if isinstance(page, str) and page:
                refs.add(page)
            if isinstance(targets, dict):
                refs.update(value for value in targets if isinstance(value, str) and value)
    for rel in sorted(refs):
        try:
            # Include the configured location itself when it is a directory.
            nested = is_in_nested_git(ROOT / rel / '_audit_selection_', wiki_root=ROOT)
        except ValueError:
            errors.append(f"{rel}: invalid configured path for audit")
            continue
        except PermissionError:
            if (closed := _closed_folder(ROOT / rel / '_audit_selection_')) not in errors:
                errors.append(closed)
            continue
        if nested:
            errors.append(f"{rel}: configured path crosses a nested repository or symlink boundary")


def audit_selected_path_boundaries(errors: list[str], config: WikiConfig, selected: tuple) -> None:
    """Fence fixed and derived locations actually selected by the audit."""
    names = {name for name, _run in selected}
    paths = wiki_paths(config)
    locations: list[Path] = []
    if 'prompt_checksums' in names:
        locations.append(ROOT / PROMPTS_DIR_REL / '_audit_selection_')
    custody = config.audit.get('wiki_text_storage')
    if 'drive_artifact_links' in names and isinstance(custody, dict) and custody.get('enabled') is True:
        locations.append(ROOT / 'data/drive_artifacts_manifest.json')
    if 'action_state_transitions' in names:
        locations.append(ROOT / ACTION_ADOPTION_RECEIPT_PATH)
    if 'page_type_registry' in names:
        locations.extend(ROOT / name for name in (PAGE_TYPES, 'wiki.packs.lock.yaml'))
    if 'templates_registry' in names:
        locations.extend(ROOT / name for name in ('wiki.templates.yaml', 'wiki.templates.local.yaml'))
    if names & {'context_pass_gate', 'perspective_coverage'}:
        locations.extend((paths.extraction_events / '_audit_selection_', paths.chunks / '_audit_selection_',
                          paths.llm_cache / '_audit_selection_', paths.llm_cache / 'local-folder' / '_audit_selection_'))
    if 'llm_cache_metadata' in names:
        locations.extend((paths.llm_cache / '_audit_selection_', paths.llm_cache / 'local-folder' / '_audit_selection_'))
    for location in locations:
        try:
            _guard_audit_path(location)
        except AuditPathBoundaryError:
            errors.append(f'{_shown_path(location)}: selected audit path crosses a repository or symlink boundary')
        except PermissionError:
            if (closed := _closed_folder(location)) not in errors:
                errors.append(closed)


def markdown_files() -> list[str]:
    return [rel for rel in tracked_files() if rel.endswith(".md")
            and not is_in_nested_git(ROOT / rel, wiki_root=ROOT)]


def link_audit_files(config: WikiConfig) -> list[str]:
    paths = wiki_paths(config)
    prefixes = (
        memory_prefix(config),
        paths.rel(paths.templates_root) + "/",
        paths.rel(paths.skills_root) + "/",
    )
    files = []
    for rel in markdown_files():
        if rel.startswith(prefixes) or rel in LINK_AUDIT_FILES:
            files.append(rel)
    return sorted(files)


@functools.lru_cache(maxsize=None)
def parse_frontmatter(path: Path) -> tuple[dict[str, object], list[str]]:
    # Memoized per path: several audit_* checks re-parse the same pages within a
    # single run (frontmatter, stale coverage, relations, PII, promotion...).
    # The file set does not change during a run; main() clears the cache.
    #
    # Delegates to the canonical flat parser (string-flattening is LOAD-BEARING
    # for the shape gate); REQUIRED_KEYS is enforced here as the audit contract.
    return parse_frontmatter_flat_with_errors(_guard_audit_path(path), required_keys=REQUIRED_KEYS)


def parse_yaml_frontmatter(path: Path) -> dict[str, object]:
    # Structured (yaml) read for nested maps the flat parser can't represent
    # (affected_pages.must_update, impact_closure).
    values, _body = canonical_parse_frontmatter(_guard_audit_path(path))
    return values


def list_values(values: dict[str, object], key: str) -> list[str]:
    # Audit-local: takes (values, key) and does NOT strip items (the audit gate
    # compares raw frontmatter text). Distinct from the canonical
    # wiki_core.frontmatter.list_values, which strips and takes a bare value.
    value = values.get(key)
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if item]
    if isinstance(value, str):
        if value == "[]":
            return []
        return [value]
    return []


def body_lines_without_frontmatter(text: str) -> list[tuple[int, str]]:
    lines = lines_of(text)
    start = 0
    if lines and lines[0] == "---":
        try:
            start = lines[1:].index("---") + 2
        except ValueError:
            start = 0
    body = []
    in_fence = False
    for offset, line in enumerate(lines[start:], start + 1):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not in_fence:
            body.append((offset, line))
    return body


def _without_answers(text: str) -> str:
    """A page with each answer of the owner blank: nobody may edit those words to add a link."""
    return replace_answers(text, lambda _answer: "")


def is_external_link(href: str) -> bool:
    parsed = urlparse(href)
    return bool(parsed.scheme) or href.startswith("#")


def local_link_target_path(source_rel: str, href: str) -> Path | None:
    # Markdown angle destinations delimit the destination; they are not part
    # of the URL or local filename. Only unwrap a complete pair so malformed
    # input cannot acquire an external scheme merely by dropping a delimiter.
    if href.startswith("<") and href.endswith(">") and "<" not in href[1:-1] and ">" not in href[1:-1]:
        href = href[1:-1]
    href = href.split("#", 1)[0]
    if not href:
        return None
    if is_external_link(href):
        return None
    href = unquote(href)
    if href.startswith("/"):
        target = ROOT / href.lstrip("/")
    else:
        target = (ROOT / source_rel).parent / href
    rel = repository_relative(target, ROOT)
    if rel is None:
        # Link points outside the repo (e.g. ~/Downloads): it is not a versioned
        # artifact, so the auditor does not validate its existence. (The non-
        # portability of these links is handled in separate content cleanup.)
        return None
    if rel.startswith(GITIGNORED_LINK_PREFIXES):
        # By default we tolerate links to derived/raw artifacts (gitignored): a
        # clean clone/CI does not have them. In --strict-local we require them to
        # actually exist on disk (catches a dangling derived reference in a real env).
        return target if STRICT_LOCAL else None
    return target


def local_link_target_exists(source_rel: str, href: str) -> bool:
    target = local_link_target_path(source_rel, href)
    if target is None:
        return True
    return target.exists()


def local_link_target_is_directory(source_rel: str, href: str) -> bool:
    target = local_link_target_path(source_rel, href)
    return bool(target and target.exists() and target.is_dir())


def bare_local_path_exists(value: str) -> bool:
    if value == "AGENTS.md":
        return (ROOT / value).exists()
    if "*" in value:
        value = value.split("*", 1)[0]
    return (ROOT / value.rstrip("/")).exists()


def local_paths_in_text(value: str) -> list[str]:
    paths: list[str] = []
    for match in BARE_LOCAL_PATH_RE.finditer(value):
        candidate = match.group(1)
        if bare_local_path_exists(candidate):
            paths.append(candidate)
    return paths


def line_has_link_for_path(line: str, value: str) -> bool:
    basename = value.rsplit("/", 1)[-1]
    for match in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", line):
        label = match.group(1)
        href = unquote(match.group(2))
        if value in label or value in href:
            return True
        # A Drive link satisfies when the label carries the file NAME
        # (general rule: unversioned artifact points to Drive).
        if basename and basename in label and "drive.google.com" in href:
            return True
    return False


def page_catalog(errors: list[str], config: WikiConfig) -> dict[str, tuple[str, dict[str, object]]]:
    prefix = memory_prefix(config)
    catalog: dict[str, tuple[str, dict[str, object]]] = {}
    for rel in markdown_files():
        if not rel.startswith(prefix):
            continue
        values, _ = parse_frontmatter(ROOT / rel)
        page_id = values.get("page_id")
        if not isinstance(page_id, str) or not page_id:
            continue
        if page_id in catalog:
            duplicate = f"{rel}: duplicate page_id `{page_id}` also in {catalog[page_id][0]}"
            if duplicate not in errors:  # The impact graph may have named it already.
                errors.append(duplicate)
        catalog[page_id] = (rel, values)
    return catalog


HEADER_START_RE = re.compile(r"\A---\n[A-Za-z_][\w-]*[ \t]*:")
UPDATED_AT_LINE_RE = re.compile(r"^updated_at[ \t]*:", re.MULTILINE)


def _calendar_day(value: object) -> dt.date | None:
    """The day that a header value states, or None when it does not state one."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def audit_page_headers(errors: list[str], config: WikiConfig) -> None:
    """Every page header can be read, and no page was updated in the future.

    Every reader of the kit takes an invalid header for an empty one, so the
    page would lose its identity, its relations and its freshness in silence.
    Outside the memory, a Markdown file may open with a horizontal rule and a
    template has ``{{placeholders}}``; neither is a mistake. Source captures are
    kept as they came and test fixtures may be wrong on purpose. A file of the copy
    of the kit is not for the wiki to correct: the sync refuses a copy that the wiki
    changed, and so does the tool that takes the copy out. One that the wiki changed
    is judged as any other.
    """
    memory = memory_prefix(config)
    exempt = ("tests/", *(str(config.paths[key]).rstrip("/") + "/" for key in ("raw_root", "derived_root")))
    today = dt.date.today()
    copied = _copied_from_the_kit()
    for rel in _judged(markdown_files()):
        in_memory = rel.startswith(memory)
        if rel.startswith(exempt) or (rel in copied and not in_memory and _is_as_listed(rel, copied[rel])):
            continue
        text = _audit_read_text(ROOT / rel, errors="replace")
        if not in_memory and not HEADER_START_RE.match(text):
            continue
        problem = frontmatter_problem(text, template=not in_memory)
        if problem:
            errors.append(f"{rel}:{problem.line}: invalid YAML header: {problem.reason}")
            continue
        values, _body = canonical_parse_frontmatter(text)
        updated_at = _calendar_day(values.get("updated_at"))
        # It may already be tomorrow where the page was written.
        if updated_at and updated_at > today + dt.timedelta(days=1):
            found = UPDATED_AT_LINE_RE.search(text)
            line = text.count("\n", 0, found.start()) + 1 if found else 1
            errors.append(f"{rel}:{line}: updated_at {updated_at} is in the future (today is {today})")


def audit_frontmatter(errors: list[str], warnings: list[str], config: WikiConfig) -> None:
    today = dt.date.today()
    hubs, hub_errors = context_hub_pages(config)
    errors.extend(hub_errors)
    pages = set(str(page) for page in (config.audit.get("core_pages") or ())) | set(hubs)
    pages.update(rel for rel in markdown_files() if ontology_dir_for(rel, config))
    paths = WikiPaths(ROOT, config)
    if paths.pending_actions_file.exists() or paths.pending_actions_file.is_symlink():
        try:
            _guard_audit_path(paths.pending_actions_file)
            errors.extend(pointer_errors(ROOT, paths))
        except AuditPathBoundaryError:
            errors.append(f"{paths.rel(paths.pending_actions_file)}: invalid queue path")
    for rel in _judged(sorted(pages)):
        path = ROOT / rel
        try:
            nested = is_in_nested_git(path, wiki_root=ROOT)
        except ValueError:
            errors.append(f"{rel}: invalid primary page path")
            continue
        if nested:
            errors.append(f"{rel}: nested repository must be inspected separately")
            continue
        if not path.exists():
            errors.append(f"{rel}: missing primary page")
            continue
        values, page_errors = parse_frontmatter(path)
        for error in page_errors:
            errors.append(f"{rel}: {error}")
        if not values:
            continue

        # Lifecycle vocabulary errors otherwise surface only when the complete
        # snapshot is published.  Diagnose them at the authored source page,
        # before unrelated date/shape early exits can hide the actionable field.
        if str(values.get("page_type") or "") == "source":
            structured_values = parse_yaml_frontmatter(path)
            if not valid_source_id(structured_values.get("page_id")):
                errors.append(f"{rel}: invalid page_id")
            for diagnostic in source_lifecycle_diagnostics(structured_values):
                target = errors if diagnostic.severity == "error" else warnings
                target.append(f"{rel}: {diagnostic.message}")

        try:
            updated_at = dt.date.fromisoformat(str(values["updated_at"]))
            stale_after = int(str(values["stale_after_days"]))
        except (KeyError, ValueError):
            errors.append(f"{rel}: invalid updated_at or stale_after_days")
            continue
        if (not is_stale_exempt(values.get("stale_exempt")) and is_stale(updated_at, stale_after, today)
                and not is_past_record(path, values, paths)):
            warnings.append(f"{rel}: stale page")


# Extension relaxed to [A-Za-z0-9]{1,8}: the old [a-z]{2,4} missed .jsonl,
# .sqlite and other longer/mixed-case extensions, letting unversioned-artifact
# links escape the audit.
LOCAL_ARTIFACT_LINK_RE = re.compile(
    r"\]\((?:\.\./)+data/(?:raw|derived)/[^)]*\.[A-Za-z0-9]{1,8}\)"
)


def audit_freshness_budget(
    errors: list[str], warnings: list[str], config: WikiConfig, *,
    base_ref: str | None = None, report_path: Path | None = None,
    documentary_only: dict[str, str] | None = None,
    freshness_reviews: dict[str, dict[str, str]] | None = None,
    query_context: str | None = None, query_policy_revision: str | None = None, query_head: str | None = None,
    old_entries: list[Citation] | None = None,
) -> None:
    """Freshness budget with a gate that BITES (P1 of the critical review).

    Isolated staleness is a warning; but when the total of stale pages exceeds the
    budget (`audit.freshness_budget` in the config), it becomes an ERROR — it forces
    triage before the freshness debt piles up beyond what the owner can review.
    The daily cron (manual addition) reuses this same gate.
    """
    scope = config.audit.get("freshness_scope", "global")
    if any((query_context, query_policy_revision, query_head)) and scope != "impact":
        errors.append("query audit options require impact freshness")
        return
    if config.audit.get('information_impact') == 'use_scoped' and scope != 'impact':
        errors.append('use-scoped information impact requires an explicit impact review base')
        return
    if scope not in ("global", "impact"):
        errors.append("config: audit.freshness_scope must be global or impact")
        return
    if scope == "impact":
        from wiki_core.freshness_impact import repository_report
        from scripts.wiki_page_graph import GitCommandError
        base = base_ref or str(config.audit.get("freshness_base") or "")
        try:
            report = repository_report(ROOT, config, base,
                                       documentary_only=documentary_only, freshness_reviews=freshness_reviews,
                                       query_context=query_context, query_policy_revision=query_policy_revision, query_head=query_head)
            if report_path:
                # Never replace an existing canonical file with a diagnostic.
                try:
                    report_path.absolute().relative_to(ROOT.absolute())
                except ValueError:
                    pass  # An explicitly selected external report keeps its existing behavior.
                else:
                    _guard_audit_path(report_path)
                with report_path.open("x", encoding="utf-8") as stream:
                    json.dump(report, stream, indent=2, sort_keys=True, ensure_ascii=False)
                    stream.write("\n")
        except AuditPathBoundaryError:
            raise
        except (GitCommandError, OSError, ValueError) as exc:
            if isinstance(exc, GitCommandError) and exc.returncode == 1 and exc.git_args[:2] == ("merge-base", "--is-ancestor"):
                raise OutdatedCopy(f"this copy is behind `{base}`") from None
            errors.append(f"freshness impact evidence unavailable: {exc}")
            return
        for row in report["blockers"]:
            errors.append(f"{row['path']}: {row['state']} in freshness impact ({row['reason']}; seed={row['seed']})")
        errors.extend(report["relation_errors"])
        if old_entries is not None:
            old_entries.extend(Citation(**row) for row in report["old_entries"])
        for row in report.get("pending_reviews", []):
            if row.get("reason") == "legacy_query_retired":
                warnings.append(f"{row['path']}: obsolete historical query retired; no revalidation performed")
        for row in report.get("reviewed_findings", []):
            message = (f"{row['path']}: stale; reviewed {row['disposition']} for this proposal "
                       f"(evidence={row['evidence']}; date unchanged)")
            generic = f"{row['path']}: stale page"
            if generic in warnings:
                warnings[warnings.index(generic)] = message
            else:
                warnings.append(message)
        for row in report["unrelated_debt"]:
            message = f"{row['path']}: {row['state']} outside freshness impact (reported, nonblocking)"
            generic = f"{row['path']}: stale page"
            # Frontmatter/coverage already report the same stale page. Enrich
            # that diagnostic with its scope instead of counting the debt twice.
            # Unknown evidence and other diagnostics remain independent.
            if row["state"] == "stale" and generic in warnings:
                warnings[warnings.index(generic)] = message
            else:
                warnings.append(message)
        return
    if report_path or base_ref or documentary_only or freshness_reviews:
        errors.append("freshness impact options require audit.freshness_scope: impact")
        return
    try:
        budget = int(str(config.audit.get("freshness_budget", 0) or 0))
    except (TypeError, ValueError):
        errors.append("config: audit.freshness_budget invalid (integer expected)")
        return
    if budget <= 0:
        return
    stale = sum(1 for w in warnings if w.endswith(": stale page"))
    if stale > budget:
        errors.append(
            f"freshness budget exceeded: {stale} stale page(s) > budget {budget} "
            "(triage/update pages or adjust stale_after_days/audit.freshness_budget)"
        )


def _copied_from_the_kit() -> dict[str, object]:
    """What `kit.lock` says of each file in a wiki with a copy of the kit. A list that cannot be read has none."""
    path = ROOT / "kit.lock"
    if not path.is_file():
        return {}
    try:
        lock = yaml.load(_audit_read_text(path), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except (yaml.YAMLError, ValueError):  # A date that does not exist is a ValueError, and so is NotUtf8Error.
        return {}
    files = lock.get("managed_files") if isinstance(lock, dict) else None
    return files if isinstance(files, dict) else {}


def _is_as_listed(rel: str, row: object) -> bool:
    """Whether a file has the content that `kit.lock` lists for it, also with the line ends of another system."""
    listed = row.get("sha256") if isinstance(row, dict) else None
    content = _audit_read_bytes(ROOT / rel)
    return listed in [hashlib.sha256(data).hexdigest() for data in (content, content.replace(b"\r\n", b"\n"))]


def audit_command_reference(errors: list[str], config: WikiConfig) -> None:
    """Doc-code gate of the meta-wiki (P2): the command reference must not drift.

    Every tracked `wiki_*.py` CLI that is of this wiki must be cited in the configured
    command-reference page, and every `wiki_*.py` cited there must exist, here or in the
    kit that runs. Cheap to maintain (one row in the table) and kills silent doc-code drift.

    The commands of the kit are in the guide of the kit, so a wiki does not have to repeat
    them. They are the paths that `kit.lock` lists in a wiki with a copy, and the ones that
    the kit has when it runs from another folder. In the kit itself, all of them are its own.
    """
    ref_rel = str(config.paths["command_reference_page"])
    ref_path = ROOT / ref_rel
    tracked = {rel for rel in tracked_files() if Path(rel).name.startswith("wiki_") and rel.endswith(".py")}
    of_the_kit = set(_copied_from_the_kit())
    if not KIT_ROOT.samefile(ROOT):
        of_the_kit |= {path.relative_to(KIT_ROOT).as_posix() for path in KIT_ROOT.glob("scripts/wiki_*.py")}
    own = {Path(rel).name for rel in tracked - of_the_kit}
    if not ref_path.exists():
        # FAIL LOUD: with wiki CLIs tracked, a missing reference page means the
        # doc-code gate cannot run at all (it used to no-op silently). With no
        # wiki CLIs tracked the gate is inapplicable and stays quiet.
        if own:
            errors.append(
                f"{ref_rel}: missing command reference page "
                f"({len(own)} tracked wiki CLI(s) to document)"
            )
        return
    text = _audit_read_text(ref_path)
    mentioned = set(re.findall(r"\b(wiki_[a-z0-9_]+\.py)\b", text))
    for name in sorted(own - mentioned):
        errors.append(f"{ref_rel}: undocumented CLI: {name}")
    for name in sorted(mentioned - {Path(rel).name for rel in tracked | of_the_kit}):
        errors.append(f"{ref_rel}: documented but nonexistent CLI: {name}")


def audit_drive_artifact_links(warnings: list[str], config: WikiConfig) -> None:
    """General rule: the wiki must not link to an unversioned local FILE.

    A link to a file under data/raw/** or data/derived/** (gitignored) breaks on
    GitHub. Use an authorized stable external link for such content, including
    manifest links published through `scripts/wiki_drive_publish.py` within the
    authorized file and destination scope. Links to
    VERSIONED files inside data/ (e.g. manifest, versioned rules) are ok.
    Aggregated warning (extensive historical legacy); the list comes out with --list-stale-gaps.
    """
    tracked = set(tracked_files())
    prefix = memory_prefix(config)
    offenders: dict[str, int] = {}
    for rel in markdown_files():
        if not rel.startswith(prefix):
            continue
        values, _ = parse_frontmatter(ROOT / rel)
        page_type = str(values.get("page_type", ""))
        if page_type in DRIVE_ARTIFACT_LINK_EXEMPT_PAGE_TYPES:
            continue
        text = _audit_read_text(ROOT / rel)
        count = 0
        for match in LOCAL_ARTIFACT_LINK_RE.finditer(text):
            target = re.sub(r"^\]\(", "", match.group(0)).rstrip(")")
            normalized = re.sub(r"^(\.\./)+", "", target)
            normalized = normalized.replace("%20", " ").replace("%28", "(").replace("%29", ")")
            if normalized in tracked:
                continue  # versioned file: local link works on GitHub
            count += 1
        if count:
            offenders[rel] = count
    if not offenders:
        return
    total = sum(offenders.values())
    if LIST_STALE_GAPS:
        for rel, count in sorted(offenders.items()):
            warnings.append(
                f"{rel}: {count} local link(s) to unversioned artifact; "
                f"use an authorized stable external link or publish with {runs_here('`wiki drive-publish`')} "
                "within the authorized file and destination scope"
            )
    else:
        warnings.append(
            f"{total} link(s) to unversioned local artifact in {len(offenders)} page(s); "
            f"use an authorized stable external link or publish with {runs_here('`wiki drive-publish`')} "
            "within the authorized file and destination scope. "
            "Use --list-stale-gaps to list."
        )


def audit_wiki_text_storage(errors: list[str], config: WikiConfig) -> None:
    """Opt-in content custody check, independent of extension or Git tracking.

    Scope is explicitly selected content roots, never application resource
    directories by default. UTF-8 technical configuration remains valid; a
    capture declared external in the existing artifact manifest does not.
    This check reports only: it neither uploads nor removes any source.
    """
    policy = config.audit.get("wiki_text_storage")
    if policy is None:
        return
    if (not isinstance(policy, dict) or set(policy) != {"enabled", "roots"}
            or type(policy.get("enabled")) is not bool):
        errors.append("audit.wiki_text_storage requires boolean enabled and explicit roots")
        return
    roots = policy.get("roots")

    def normalized(value):
        path = Path(value) if isinstance(value, str) else None
        return bool(path and value and not path.is_absolute() and path.as_posix() == value
                    and value != "." and not any(v in {".", ".."} for v in path.parts)
                    and "\\" not in value)

    if (not isinstance(roots, list) or not roots or any(not normalized(v) for v in roots)
            or len(set(roots)) != len(roots)):
        errors.append("audit.wiki_text_storage roots must be unique normalized repository-relative paths")
        return
    if not policy["enabled"]:
        return
    root = ROOT.resolve()
    for rel in roots:
        path = ROOT / rel
        if (path.is_symlink() or not path.is_dir() or not path.resolve().is_relative_to(root)
                or is_in_nested_git(path / '_audit_selection_', wiki_root=ROOT)):
            errors.append(f"audit.wiki_text_storage invalid content root: {rel}")
            return
    external = set()
    manifest = ROOT / "data/drive_artifacts_manifest.json"
    if manifest.exists() or manifest.is_symlink():
        try:
            if manifest.is_symlink() or not manifest.resolve().is_relative_to(root):
                raise ValueError("manifest must be a contained regular file")
            descriptor = os.open(_guard_audit_path(manifest), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "r", encoding="utf-8") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("manifest must be regular")
                values = json.load(stream)["files"]
            if not isinstance(values, dict) or any(not isinstance(v, dict) for v in values.values()):
                raise ValueError("invalid manifest files")
            for entry in values.values():
                # Older publisher entries need not declare a source path.
                # A present declaration must never silently disappear.
                if "source_path" not in entry:
                    continue
                source = entry["source_path"]
                if not isinstance(source, str) or not source or "\0" in source:
                    raise ValueError("invalid declared source path")
                path = Path(source)
                if path.is_absolute():
                    if str(path) != source or any(v in {".", ".."} for v in path.parts):
                        raise ValueError("non-normalized absolute source path")
                    # Publisher-compatible absolute paths outside this checkout
                    # are metadata only: do not open or resolve them. Absolute
                    # declarations inside this checkout still guard that file.
                    for checkout in (ROOT.absolute(), root):
                        if path.is_relative_to(checkout):
                            external.add(path.relative_to(checkout).as_posix())
                elif PureWindowsPath(source).is_absolute():
                    windows = PureWindowsPath(source)
                    if str(windows) != source or any(v in {".", ".."} for v in windows.parts):
                        raise ValueError("non-normalized Windows source path")
                elif normalized(source):
                    external.add(source)
                else:
                    raise ValueError("invalid relative source path")
        except AuditPathBoundaryError:
            raise
        except (OSError, UnicodeError, ValueError, KeyError, TypeError):
            errors.append("audit.wiki_text_storage cannot validate external artifact manifest")
            return
    # Use raw NUL-separated Git paths rather than the legacy display-oriented
    # tracked_files() helper: spaces/accents must not make a source disappear.
    paths = set()
    for args in (["ls-files", "-z"], ["ls-files", "--others", "-z"]):
        result = subprocess.run(["git", *args, "--", *[":(literal)" + v for v in roots]],
                                cwd=ROOT, capture_output=True)
        if result.returncode:
            errors.append("audit.wiki_text_storage Git content inventory unavailable")
            return
        paths.update(v.decode("utf-8", errors="surrogateescape") for v in result.stdout.split(b"\0") if v)
    for rel in sorted(paths):
        if not any(rel == v or rel.startswith(v + "/") for v in roots):
            continue
        path = ROOT / rel
        if not path.exists() and not path.is_symlink():
            continue  # removal in this candidate; ordinary link audit still applies
        if not path.is_symlink() and is_in_nested_git(path, wiki_root=ROOT):
            errors.append(f"{rel}: nested repository must be inspected separately")
            continue
        if rel in external:
            errors.append(f"{rel}: externally catalogued source must remain outside wiki content")
            continue
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError("not a contained regular file")
            descriptor = os.open(_guard_audit_path(path), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("not a regular file")
                decoder = codecs.getincrementaldecoder("utf-8")()
                first = True
                while data := stream.read(65536):
                    if b"\0" in data or (first and data.lstrip().startswith(b"%PDF-")):
                        raise ValueError("source container or binary content")
                    decoder.decode(data)
                    first = False
                decoder.decode(b"", final=True)
        except AuditPathBoundaryError:
            raise
        except (OSError, UnicodeError, ValueError):
            errors.append(f"{rel}: wiki content must be text; preserve original externally and cite its verified reference")


def audit_stale_coverage(warnings: list[str], config: WikiConfig) -> None:
    """Freshness coverage for ALL memory pages.

    `audit_frontmatter` only evaluates freshness on primary_pages + ontology; ~36% of
    pages had `stale_after_days` but were never checked (an old page outside that
    set never warned). Here we evaluate the freshness of every memory page that has
    the field, and list those without `stale_after_days` nor `stale_exempt: true`.
    Does not fail (warning) — explicit per-page opt-out. An ingestion event and a closed
    log say what was true on their day, so they have no date of review.
    """
    prefix = memory_prefix(config)
    paths = wiki_paths(config)
    today = dt.date.today()
    already = set(primary_pages(config))
    already.update(rel for rel in markdown_files() if ontology_dir_for(rel, config))
    gaps: list[str] = []
    for rel in markdown_files():
        if not rel.startswith(prefix) or rel in already:
            continue
        values, _ = parse_frontmatter(ROOT / rel)
        if not values:
            continue
        exempt = is_stale_exempt(values.get("stale_exempt"))
        if "stale_after_days" not in values:
            if not exempt and not is_past_record(ROOT / rel, values, paths):
                gaps.append(rel)
            continue
        if exempt:
            continue
        try:
            updated_at = dt.date.fromisoformat(str(values["updated_at"]))
            stale_after = int(str(values["stale_after_days"]))
        except (KeyError, ValueError):
            warnings.append(f"{rel}: invalid updated_at or stale_after_days")
            continue
        if is_stale(updated_at, stale_after, today) and not is_past_record(ROOT / rel, values, paths):
            warnings.append(f"{rel}: stale page")
    if not gaps:
        return
    if LIST_STALE_GAPS:
        for rel in sorted(gaps):
            warnings.append(f"{rel}: no declared freshness (stale_after_days) nor stale_exempt")
    else:
        warnings.append(
            f"{len(gaps)} memory page(s) with no declared freshness "
            "(stale_after_days) nor stale_exempt; run --list-stale-gaps to list"
        )


def audit_relations(errors: list[str], config: WikiConfig) -> None:
    catalog = page_catalog(errors, config)
    page_ids = set(catalog)
    judged: set[tuple[str, str, str]] = set()

    def report_missing(rel: str, key: str, target: str, said: str = "references missing page_id") -> None:
        judged.add((rel, key, target))
        shown = f"references {SECRET_REFERENCE}" if contains_secret_structure(target) else f"{said} `{target}`"
        if f"{rel}: {key} {shown}" not in errors:
            errors.append(f"{rel}: {key} {shown}")

    for rel in markdown_files():
        if not ontology_dir_for(rel, config):
            continue
        values, _ = parse_frontmatter(ROOT / rel)
        for key, prefixes in RELATION_PREFIXES.items():
            for target in list_values(values, key):
                if target not in page_ids:
                    report_missing(rel, key, target)
                elif prefixes and not target.startswith(prefixes):
                    errors.append(f"{rel}: {key} target `{target}` has unexpected prefix")
        for target in list_values(values, "evidence_refs"):
            if target.startswith(("http://", "https://", "/")):
                continue  # URL or external/machine absolute path (unversioned)
            if target.startswith(GITIGNORED_LINK_PREFIXES):
                continue  # unversioned cache (data/raw, data/derived)
            if not os.path.exists(ROOT / target):  # A token may be too long for a file name.
                report_missing(rel, "evidence_refs", target, "path does not exist:")

        # Claim conflict/supersede vocabulary (consolidation): optional fields,
        # but when present they must point at real claim pages — and supersede
        # must be reciprocal so the graph of versions stays honest.
        for key in ("supersedes", "conflicts_with"):
            for target in list_values(values, key):
                if target not in page_ids:
                    report_missing(rel, key, target)
                elif not target.startswith("claim-"):
                    errors.append(f"{rel}: {key} target `{target}` has unexpected prefix")
        superseded_by = str(values.get("superseded_by") or "").strip()
        if superseded_by:
            if superseded_by not in page_ids:
                report_missing(rel, "superseded_by", superseded_by)
            elif not superseded_by.startswith("claim-"):
                errors.append(f"{rel}: superseded_by target `{superseded_by}` has unexpected prefix")
        this_id = str(values.get("page_id") or "")
        for target in list_values(values, "supersedes"):
            if target in catalog:
                other_rel, other_values = catalog[target]
                other_back = str(other_values.get("superseded_by") or "").strip()
                if other_back and other_back != this_id:
                    shown = SECRET_REFERENCE if contains_secret_structure(other_back) else f"`{other_back}`"
                    errors.append(
                        f"{rel}: supersedes `{target}` but {other_rel} declares "
                        f"superseded_by {shown} (non-reciprocal supersede)"
                    )

    # The fields above are read in the folders of the ontology. The relations
    # that any other page declares are held to the same rule, and in the rest of
    # the fields the path of a page that does not exist.
    errors.extend(message for message in missing_reference_messages(ROOT, config, judged) if message not in errors)


# Retired pre-wiki layout of this project family. `docs/memories/` is the
# English twin of `docs/memorias/` — superset so one shared codebase guards
# localized (pt) repos and the English defaults alike. This is the DEFAULT for a
# consumer that does not declare its own layout: a repo that never had this
# layout and keeps legitimate sources under one of these paths (for example a
# year folder `docs/2026/`) declares `audit.legacy_docs_prefixes` explicitly.
LEGACY_DOCS_PREFIXES = ("docs/2026/", "docs/memorias/", "docs/memories/")
LEGACY_DOCS_MARKERS = tuple(prefix.rstrip("/") for prefix in LEGACY_DOCS_PREFIXES)
_LEGACY_PREFIX_KEY = "audit.legacy_docs_prefixes"


def legacy_docs_prefixes(config: WikiConfig, errors: list[str] | None = None) -> tuple[str, ...]:
    """Retired docs prefixes for this consumer; fail closed to the default.

    Absent key -> kit default (consumers that migrated keep full protection).
    A declared list replaces the default: each entry is a relative POSIX
    directory prefix; an empty list declares that the repo has no retired docs
    layout. Any malformed value is reported and the default stays in force.
    """
    if "legacy_docs_prefixes" not in config.audit:
        return LEGACY_DOCS_PREFIXES
    raw = config.audit.get("legacy_docs_prefixes")
    invalid = not isinstance(raw, list)
    prefixes: list[str] = []
    for item in raw if isinstance(raw, list) else ():
        value = item.strip() if isinstance(item, str) else ""
        parts = value.rstrip("/").split("/")
        if (not value or value.startswith("/") or "\\" in value
                or any(part in {"", ".", ".."} for part in parts)):
            invalid = True
            break
        prefixes.append(value.rstrip("/") + "/")
    if invalid:
        if errors is not None:
            errors.append(
                f"wiki.config.yaml: {_LEGACY_PREFIX_KEY} must be a list of relative "
                "directory prefixes; using the kit default"
            )
        return LEGACY_DOCS_PREFIXES
    return tuple(dict.fromkeys(prefixes))


def audit_old_paths(errors: list[str], config: WikiConfig) -> None:
    allowed = {str(rel) for rel in (config.audit.get("allowed_old_path_references") or ())}
    prefixes = legacy_docs_prefixes(config, errors)
    markers = tuple(prefix.rstrip("/") for prefix in prefixes)
    if not prefixes:
        return
    for rel in tracked_files():
        if rel.startswith(prefixes):
            errors.append(f"{rel}: old docs path is still tracked")
        if not rel.endswith(".md"):
            continue
        path = ROOT / rel
        if is_in_nested_git(path, wiki_root=ROOT):
            continue
        text = _without_answers(_audit_read_text(path, errors="replace"))
        if any(marker in text for marker in markers) and rel not in allowed:
            errors.append(f"{rel}: old docs path reference outside migration history")


def _scannable_text_files() -> list[str]:
    files = []
    for rel in tracked_files():
        if rel.startswith(SECRET_SCAN_SKIP_PREFIXES):
            continue
        if is_in_nested_git(ROOT / rel, wiki_root=ROOT):
            continue
        if Path(rel).suffix.lower() in TEXT_SCAN_SUFFIXES:
            files.append(rel)
    return files


def audit_secrets(errors: list[str], config: WikiConfig) -> None:
    """Credentials/secrets can never be versioned (absolute block, any file)."""
    if not config.audit.get("forbid_access_secrets", True):
        return
    for rel in _judged(_scannable_text_files()):
        findings = scan_file(_guard_audit_path(ROOT / rel))
        if rel.endswith(".md"):
            # The escaped words of an answer would hide a token with "_" in it.
            text = _audit_read_text(ROOT / rel, errors="replace")
            shown = replace_answers(text, lambda answer: f"{answer.label} {answer.text}".replace("\n", " "))
            findings += scan_text(shown) if shown != text else []
        messages = [
            f"{rel}:{finding.line}: possible {finding.kind} secret ({finding.excerpt})"
            for finding in findings if finding.category == "secret"
        ]
        errors.extend(dict.fromkeys(messages))


def _context_bound_audit_inventory() -> list[str]:
    """Get a complete bounded inventory using the authority Git environment."""
    from wiki_core.git_env import local_git_tree

    def git(*args: str) -> bytes:
        # `ls-files` can otherwise execute a repository-configured fsmonitor.
        return local_git_tree(ROOT, '-c', 'core.fsmonitor=false',
                              '-c', 'core.untrackedCache=false',
                              '-c', 'core.hooksPath=/dev/null',
                              '-c', 'core.useReplaceRefs=false', *args)

    top = git('rev-parse', '--show-toplevel').rstrip(b'\r\n')
    if not top or Path(os.fsdecode(top)).resolve(strict=True) != ROOT.resolve(strict=True):
        raise AuditPathBoundaryError('qualified audit requires the Git root')
    names = set()
    for args in (('ls-files', '-z'), ('ls-files', '--others', '--exclude-standard', '-z')):
        data = git(*args)
        if data and not data.endswith(b'\0'):
            raise AuditPathBoundaryError('qualified audit inventory unavailable')
        names.update(os.fsdecode(raw) for raw in data.split(b'\0') if raw)
    return sorted(names)


def audit_context_bound_secrets(context_id: str, approved_revision: str, approved_selection: str) -> int:
    """Run only the secrets selection after explicit host/policy qualification.

    This is not an operating-system access boundary or a global wiki audit.
    The independently configured host must authorize the policy bootstrap and
    Git path inventory. Any unavailable or denied candidate stops the gate.
    """
    from wiki_core.context_packet import _check_trusted_binding, qualify_folder_context
    from wiki_core.coordination_context import CoordinationBinding, _policy
    from wiki_core.context_policy import revision

    def unavailable() -> int:
        print('ERROR: context-bound secrets selection denied or unavailable')
        print('wiki_audit: secrets coverage unavailable; check not completed')
        return 1

    try:
        binding = CoordinationBinding.from_environment()
        if binding is None or binding.manifest != 'wiki.config.yaml':
            return unavailable()
        policy = _policy(ROOT, binding, context_id, approved_revision)
        _check_trusted_binding(ROOT, policy, context_id, binding)

        # The Git inventory may itself consult ignore files. Refuse before
        # inventory unless the approved policy has a single root context,
        # root-wide reads, and no contextual read denies anywhere. This is
        # deliberately stricter than a per-target authorization.
        if (context_id != '.' or set(policy.contexts) != {'.'}
                or '.' not in policy.effective['.']['read']
                or any(item['deny']['read'] for item in policy.effective.values())):
            return unavailable()

        # Inventory consists of path metadata; never open a selected target
        # before the entire candidate selection passes this authorization.
        inventory = _context_bound_audit_inventory()
        candidates = [rel for rel in inventory if not rel.startswith(SECRET_SCAN_SKIP_PREFIXES)
                      and Path(rel).suffix.lower() in TEXT_SCAN_SUFFIXES]
        # The host must independently approve this exact path list. A digest
        # binds the selection; it does not itself authenticate that approval.
        selection_contract = {'schema_version': 'wiki.audit-secrets-selection/v1',
                              'context_id': context_id, 'policy_revision': approved_revision,
                              'trusted_ref': binding.trusted_ref, 'check': 'secrets', 'paths': candidates}
        selection_bytes = json.dumps(selection_contract, sort_keys=True, ensure_ascii=True,
                                     separators=(',', ':')).encode('utf-8')
        selection_sha256 = hashlib.sha256(selection_bytes).hexdigest()
        if selection_sha256 != approved_selection:
            return unavailable()
        for rel in candidates:
            if (policy.owner_of(rel) != context_id or
                    policy._connection(context_id, context_id, rel, 'interpretation', 'context', qualified=False) != 'approved'):
                return unavailable()
        # The existing context qualifier reads the approved instruction/index
        # only after checking their own policy; they are bootstrap inputs.
        entry_index = policy._context_indexes.get(context_id)
        if not entry_index:
            return unavailable()
        qualify_folder_context(ROOT, policy, context_id, context_id, entry_index, 1_000_000)

        # Refuse boundaries rather than silently dropping an inventoried path.
        for rel in inventory:
            path = ROOT / rel
            # Git may report an untracked nested repository as a directory
            # entry ending in `/`, rather than enumerating its inner files.
            if is_in_nested_git(path, wiki_root=ROOT):
                return unavailable()
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue  # Eligible missing targets are refused below.
            if stat.S_ISDIR(mode) and is_in_nested_git(path / '_audit_selection_', wiki_root=ROOT):
                return unavailable()
        selected = []
        states = {}
        for rel in candidates:
            path = _guard_audit_path(ROOT / rel)
            state = path.stat()
            if not stat.S_ISREG(state.st_mode):
                return unavailable()
            states[rel] = (state.st_dev, state.st_ino, state.st_mode, state.st_size, state.st_mtime_ns, state.st_ctime_ns)
            selected.append(rel)

        def still_current() -> bool:
            if revision(ROOT, binding.trusted_ref) != approved_revision:
                return False
            return _context_bound_audit_inventory() == inventory

        if not still_current():
            return unavailable()
        errors = []
        for rel in selected:
            # Recheck the pinned authority and boundary immediately before
            # each read. The host must prevent concurrent filesystem swaps.
            if revision(ROOT, binding.trusted_ref) != approved_revision:
                return unavailable()
            if (policy.owner_of(rel) != context_id or
                    policy.connection(context_id, context_id, rel, 'interpretation', 'context') != 'approved'):
                return unavailable()
            path = _guard_audit_path(ROOT / rel)
            current = path.stat()
            if (current.st_dev, current.st_ino, current.st_mode, current.st_size, current.st_mtime_ns, current.st_ctime_ns) != states[rel]:
                return unavailable()
            for finding in scan_file(path, reject_binary=True):
                if finding.category == 'secret':
                    errors.append(f"{rel}:{finding.line}: possible {finding.kind} secret ({finding.excerpt})")
        if not still_current():
            return unavailable()
        for rel in candidates:
            path = _guard_audit_path(ROOT / rel)
            current = path.stat()
            if (current.st_dev, current.st_ino, current.st_mode, current.st_size, current.st_mtime_ns, current.st_ctime_ns) != states[rel]:
                return unavailable()
        for error in errors:
            print(f'ERROR: {error}')
        print(f'wiki_audit: context-bound secrets check: {len(errors)} error(s); '
              f'{len(candidates)} selected; selection_sha256={selection_sha256}; not a global audit')
        return 1 if errors else 0
    except (OSError, ValueError, KeyError, TypeError):
        return unavailable()


def audit_context_bound_history(*, context_id, approved_revision, base, head, branch,
                                normative_paths, check, inventory_sha256=None,
                                plan_sha256=None, plan_only=False):
    """Run only the admitted base-history search, never a full audit check.

    The host must independently qualify bootstrap, actor, history, output and
    concurrency. Matching digests bind a selection but do not authenticate it.
    """
    from wiki_core.audit_history_selection import (plan_base_markdown, precheck_history_refs,
                                                    search_base_markdown)
    from wiki_core.audit_r1_inventory import inventory
    from wiki_core.config import config_from_mapping
    from wiki_core.context_policy import git_file, safe_path
    from wiki_core.coordination_context import CoordinationBinding

    binding = CoordinationBinding.from_environment()
    precheck_history_refs(ROOT, binding, approved_revision=approved_revision,
                          base=base, head=head, branch=branch)
    snapshot = inventory(ROOT, binding, context_id=context_id, approved_revision=approved_revision,
                         base=base, head=head, branch=branch, normative_paths=normative_paths)
    # The approved configuration is a separately host-admitted bootstrap read;
    # the candidate worktree never chooses the selection root.
    approved_config = git_file(ROOT, approved_revision, 'wiki.config.yaml')
    config = config_from_mapping(yaml.safe_load(approved_config.decode('utf-8')))
    configured_root = config.paths['memory_root']
    if not isinstance(configured_root, str) or not configured_root:
        raise ValueError('history memory root unavailable')
    memory_root = safe_path(configured_root.rstrip('/'))
    plan = plan_base_markdown(snapshot, check=check, memory_root=memory_root)
    if plan_only:
        return {'state': 'selection_only', 'scope': 'base_markdown_history_search_only',
                'inventory_sha256': snapshot['inventory_sha256'], 'plan': plan,
                'gate_state': 'blocked_incomplete_coverage', 'global_audit': 'not_performed',
                'bootstrap': 'external_not_verified', 'host_admission': 'external_not_verified'}
    report = search_base_markdown(ROOT, binding, context_id=context_id,
        approved_revision=approved_revision, base=base, head=head, branch=branch,
        normative_paths=normative_paths, inventory_sha256=inventory_sha256,
        plan_sha256=plan_sha256, check=check, memory_root=memory_root,
        admit=lambda candidate: candidate['plan_sha256'] == plan_sha256)
    # The complete transition check is not run; a match list would reveal
    # content-derived paths without adding gate coverage to this CLI report.
    report.pop('matching_paths', None)
    report['scope'] = 'base_markdown_history_search_only'
    report['gate_state'] = 'blocked_incomplete_coverage'
    report['bootstrap'] = 'external_not_verified'
    return report


def audit_pii(errors: list[str], warnings: list[str], config: WikiConfig, public_export: bool = False) -> None:
    """Personal data (PII) is WELCOME in private pages of this personal repo:
    it produces neither error nor warning -- storing CPF/CNPJ, amounts, counterparties
    and dates is the very purpose of operational memory. PII only becomes an error at the
    PUBLIC BOUNDARY: public/public_candidate page or export (`--public-export`). Access
    secrets are handled separately (audit_secrets), with an absolute block everywhere."""
    prefix = memory_prefix(config)
    for rel in _judged(markdown_files()):
        if not rel.startswith(prefix):
            continue
        values, _ = parse_frontmatter(ROOT / rel)
        visibility = str(values.get("visibility", config.default_visibility))
        pii = [f for f in scan_file(_guard_audit_path(ROOT / rel)) if f.category == "pii"]
        if not pii:
            continue
        if public_export or visibility in PUBLIC_VISIBILITIES:
            for finding in pii:
                errors.append(f"{rel}:{finding.line}: PII in {visibility} page: {finding.kind} ({finding.excerpt})")
        elif not config.private_sensitive_allowed:
            # Optional strict mode (opt-in): only when the owner disables PII in private.
            for finding in pii:
                errors.append(f"{rel}:{finding.line}: PII with private_sensitive_allowed=false: {finding.kind} ({finding.excerpt})")
        # Default case (private_sensitive_allowed=true): PII in a private page is
        # expected in personal operational memory -- silent, no error nor warning.


def audit_clickable_local_links(errors: list[str], config: WikiConfig) -> None:
    # Direct callers also need the selected layout, without reading the
    # worktree configuration as a module-import side effect.
    build_local_path_regexes(config)
    files = link_audit_files(config)
    known_paths = set(files)
    skills = str(config.paths["skills_root"]).rstrip("/") + "/"
    sections: dict[str, SectionAnchors] = {}  # The anchors of each page that a link points into, read once.
    for rel in files:
        # A skill names the instructions of the wiki that uses it. A link would lead to the ones beside the skill.
        instruction = rel.startswith(skills) or is_context_instruction(rel, memory_prefix(config), known_paths)
        path = ROOT / rel
        text = _without_answers(_audit_read_text(path, errors="replace"))
        as_written: bool | None = None
        for lineno, line in body_lines_without_frontmatter(text):
            for match in MARKDOWN_LINK_RE.finditer(line):
                href = match.group(1)
                if not local_link_target_exists(rel, href):
                    errors.append(f"{rel}:{lineno}: markdown link target does not exist: `{href}`")
                elif "#" in href:
                    if as_written is None:
                        as_written = _keeps_its_links_as_written(path, config)
                    lacks, closest = (False, None) if as_written else _missing_section(rel, href, sections)
                    if lacks and (in_an_example(line, match.start()) or lineno in example_lines(text)):
                        continue  # A link in a code or in a comment is written to be read, and leads nowhere.
                    if closest:
                        errors.append(f"{rel}:{lineno}: markdown link section does not exist: `{href}`; the closest is `#{closest}`")
                    elif lacks:
                        errors.append(f"{rel}:{lineno}: markdown link section does not exist: `{href}`")

            for match in INLINE_CODE_LOCAL_PATH_RE.finditer(line):
                value = match.group(1)
                if instruction and value in {"AGENTS.md", "AGENTS.override.md"}:
                    continue
                if LOCAL_PATH_PREFIX_RE.match(value):
                    errors.append(
                        f"{rel}:{lineno}: local path must be a markdown link, not inline code: `{value}`"
                    )

            for match in INLINE_CODE_RE.finditer(line):
                code = match.group(0).strip("`")
                if instruction and code in {"AGENTS.md", "AGENTS.override.md"}:
                    continue
                for value in local_paths_in_text(code):
                    if not line_has_link_for_path(line, value):
                        errors.append(
                            f"{rel}:{lineno}: command mentions local path without same-line link: `{value}`"
                        )

            without_links = MARKDOWN_LINK_RE.sub("", line)
            without_links_or_code = INLINE_CODE_RE.sub("", without_links)
            for match in BARE_LOCAL_PATH_RE.finditer(without_links_or_code):
                value = match.group(1)
                if instruction and Path(rel).name == "CLAUDE.md" and line.strip() == "@AGENTS.md":
                    continue
                if bare_local_path_exists(value):
                    errors.append(
                        f"{rel}:{lineno}: local path must be a markdown link: `{value}`"
                    )


# Pages that tell what happened on a day: what they point to was right on that day, and nobody rewrites them.
DAY_RECORD_PAGE_TYPES = frozenset({"journal_entry", "meeting"})


def _keeps_its_links_as_written(path: Path, config: WikiConfig) -> bool:
    """The log, the ingestion events and the records of a day keep the sections they named."""
    values, _errors = parse_frontmatter(path)
    return (str(values.get("page_type") or "") in DAY_RECORD_PAGE_TYPES
            or is_append_only(path, values, wiki_paths(config)))


def _missing_section(rel: str, href: str, sections: dict[str, SectionAnchors]) -> tuple[bool, str | None]:
    """Whether a link leads to a section that its Markdown page does not have, and the most similar one that it has."""
    destination = href[1:-1] if href.startswith("<") and href.endswith(">") else href
    page, _, anchor = destination.partition("#")
    if page:
        target = local_link_target_path(rel, page) if "?" not in page and not is_external_link(page) else None
        if target is None or target.suffix.lower() != ".md" or not target.is_file():
            return False, None
        page = repository_relative(target, ROOT)
        if page is None:
            return False, None
    else:
        page = rel
    if page not in sections:
        try:
            sections[page] = section_anchors(_audit_read_text(ROOT / page, errors="replace"))
        except (OSError, ValueError):
            return False, None
    return section_missing(anchor, sections[page])


def audit_obsidian_directory_links(warnings: list[str], config: WikiConfig) -> None:
    """Warn on Markdown links that point to directories.

    GitHub can render a directory target, but Obsidian treats many of these as a
    note creation request. The portable pattern is to link a concrete index file
    such as README.md or index.md.
    """
    offenders: dict[str, int] = {}
    events_prefix = wiki_paths(config).ingest_events_dir.relative_to(ROOT).as_posix().rstrip("/") + "/"
    for rel in link_audit_files(config):
        values, _ = parse_frontmatter(ROOT / rel)
        page_type = str(values.get("page_type") or "")
        if page_type in DIRECTORY_LINK_EXEMPT_PAGE_TYPES or rel.startswith(events_prefix):
            continue
        path = ROOT / rel
        text = _audit_read_text(path, errors="replace")
        count = 0
        for _lineno, line in body_lines_without_frontmatter(text):
            for match in MARKDOWN_LINK_RE.finditer(line):
                if local_link_target_is_directory(rel, match.group(1)):
                    count += 1
        if count:
            offenders[rel] = count
    if not offenders:
        return
    total = sum(offenders.values())
    if LIST_STALE_GAPS:
        for rel, count in sorted(offenders.items()):
            warnings.append(
                f"{rel}: {count} markdown link(s) point to directories; "
                "link an index file for Obsidian navigation"
            )
    else:
        warnings.append(
            f"{total} markdown link(s) point to directories in {len(offenders)} file(s); "
            "link README.md/index.md for Obsidian navigation. Use --list-stale-gaps to list."
        )


def _entity_alias_map(
    catalog: dict[str, tuple[str, dict[str, object]]], config: WikiConfig
) -> dict[str, tuple[str, str]]:
    """Map lowercased alias/title -> (target_rel, display_name) for linkable
    entities (ontology pages or ENTITY_PAGE_TYPES). Short/common names are dropped."""
    out: dict[str, tuple[str, str]] = {}
    for _page_id, (rel, values) in catalog.items():
        directory = ontology_dir_for(rel, config)
        page_type = str(values.get("page_type", ""))
        if not directory and page_type not in ENTITY_PAGE_TYPES:
            continue
        names: list[str] = []
        title = values.get("title")
        if isinstance(title, str):
            names.append(title)
        names.extend(list_values(values, "aliases"))
        for name in names:
            name = name.strip()
            if len(name) < MENTION_MIN_ALIAS_LEN:
                continue
            low = name.lower()
            if low in MENTION_COMMON_WORDS:
                continue
            out.setdefault(low, (rel, name))
    return out


def _first_markdown_heading(path: Path) -> str:
    for _lineno, line in body_lines_without_frontmatter(_audit_read_text(path, errors="replace")):
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return ""


def _canonical_entity_name(value: str) -> str:
    value = ENTITY_TITLE_PREFIX_RE.sub("", value.strip())
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^\w\s-]", " ", value, flags=re.UNICODE)
    value = re.sub(r"[_\s-]+", " ", value).strip().lower()
    return value


def _entity_identity_names(rel: str, values: dict[str, object]) -> list[str]:
    names: list[str] = []
    title = values.get("title")
    if isinstance(title, str):
        names.append(title)
    names.extend(list_values(values, "aliases"))
    heading = _first_markdown_heading(ROOT / rel)
    if heading:
        names.append(heading)
    return names


def audit_duplicate_entity_names(errors: list[str], config: WikiConfig) -> None:
    """Block duplicate canonical entity pages.

    Broken navigation is not always a missing file: two person/project/source
    pages can both resolve while splitting the same real entity. This gate keeps
    the entity graph canonical by failing on repeated normalized names.
    """
    seen: dict[str, dict[str, str]] = {}
    catalog = page_catalog(errors, config)
    for _page_id, (rel, values) in catalog.items():
        page_type = str(values.get("page_type", ""))
        if page_type not in ENTITY_CANONICAL_NAME_PAGE_TYPES:
            continue
        for display in _entity_identity_names(rel, values):
            canonical = _canonical_entity_name(display)
            if len(canonical) < MENTION_MIN_ALIAS_LEN or canonical in MENTION_COMMON_WORDS:
                continue
            seen.setdefault(canonical, {}).setdefault(rel, display.strip())
    for canonical, by_rel in sorted(seen.items()):
        if len(by_rel) < 2:
            continue
        locations = ", ".join(
            f"{rel} (`{display}`)" for rel, display in sorted(by_rel.items())
        )
        errors.append(f"duplicate entity canonical name `{canonical}`: {locations}")


def _pages_linked_in(rel: str, text: str, target_of: Callable[[str, str], str | None]) -> set[str | None]:
    """Every page of the wiki that the body of a page links to, by its path or by its full address.

    Only what the reader of the page sees as a link is one: not what is in a comment or in code.
    """
    tokens, _roles = parse_role_markdown(canonical_parse_frontmatter(text)[1])
    return {target_of(str(child.attrGet("href")), rel)
            for token in tokens for child in token.children or () if child.type == "link_open"}


def audit_entity_mention_links(
    warnings: list[str], config: WikiConfig, errors: list[str] | None = None
) -> None:
    """Warn on legacy unlinked entity mentions, and optionally error on regressions.

    One link to the page of an entity, anywhere in the body, is enough for the other
    times that the body names it.

    `audit.mention_links_on_changed: error` escalates only for pages touched in the
    current diff; old stock remains warning-only to avoid gate fatigue.
    """
    prefix = memory_prefix(config)
    alias_map = _entity_alias_map(page_catalog([], config), config)
    if not alias_map:
        return
    changed = changed_paths_for_audit()
    escalate_changed = str(config.audit.get("mention_links_on_changed", "warning")) == "error"
    events_prefix = wiki_paths(config).ingest_events_dir.relative_to(ROOT).as_posix().rstrip("/") + "/"
    pattern = re.compile(
        r"(?<![\w-])(" + "|".join(re.escape(a) for a in sorted(alias_map, key=len, reverse=True)) + r")(?![\w-])",
        re.IGNORECASE,
    )
    addresses = None  # asks Git where the wiki is published, so only when a name has no link
    for rel in _judged(markdown_files()):
        if not rel.startswith(prefix):
            continue
        text = _without_answers(_audit_read_text(ROOT / rel, errors="replace"))
        found: dict[str, str] = {}
        for _lineno, line in body_lines_without_frontmatter(text):
            stripped = INLINE_CODE_RE.sub("", MARKDOWN_LINK_RE.sub("", line))
            for match in pattern.finditer(stripped):
                target_rel, display = alias_map[match.group(1).lower()]
                if target_rel == rel:
                    continue
                found.setdefault(display, target_rel)
        if found:
            addresses = addresses or page_addresses(ROOT, config)
            linked = _pages_linked_in(rel, text, addresses.target)
            found = {name: target for name, target in found.items() if target not in linked}
        if found:
            items = ", ".join(f"{name} ({target})" for name, target in sorted(found.items()))
            message = f"{rel}: names known entities without a link: {items}"
            values, _ = parse_frontmatter(ROOT / rel)
            page_type = str(values.get("page_type") or "")
            is_ingestion_event = rel.startswith(events_prefix)
            if page_type in MENTION_LINK_EXEMPT_PAGE_TYPES or is_ingestion_event:
                continue
            if (
                errors is not None
                and escalate_changed
                and rel in changed
                and page_type != "system_log"
                and not is_ingestion_event
            ):
                errors.append(message)
            else:
                warnings.append(message)


def _string_items(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [value.strip()] if value.strip() and value.strip() != "[]" else []
    return [str(value).strip()] if str(value).strip() else []


def _unlinked_line_text(line: str) -> str:
    return INLINE_CODE_RE.sub("", MARKDOWN_LINK_RE.sub("", line))


def _concept_pattern(term: str) -> re.Pattern[str]:
    return re.compile(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", re.IGNORECASE)


def _line_links_target(source_rel: str, line: str, target_rel: str) -> bool:
    for match in MARKDOWN_LINK_RE.finditer(line):
        target = local_link_target_path(source_rel, match.group(1))
        if target is None:
            continue
        rel = repository_relative(target, ROOT)
        if rel is None:
            continue
        if rel == target_rel:
            return True
        if target_rel.endswith("/index.md"):
            target_dir = target_rel.rsplit("/", 1)[0] + "/"
            if rel.startswith(target_dir):
                return True
    return False


def audit_operational_concept_links(errors: list[str], config: WikiConfig) -> None:
    """Require configured context hubs to link recurring operational concepts.

    Entity mention checks cover named pages. This smaller gate covers generic
    process nouns ("source", "claim", "action", "meeting"...) where the target is
    a deliberate operational index. It is opt-in per page to avoid global noise.
    """
    raw = config.audit.get("operational_concept_links") or {}
    if raw in ({}, []):
        return
    if not isinstance(raw, dict):
        errors.append("config: audit.operational_concept_links must be a map")
        return

    for page_rel, targets in sorted(raw.items()):
        page_rel = str(page_rel).strip()
        if not page_rel:
            errors.append("config: audit.operational_concept_links contains empty page path")
            continue
        if not isinstance(targets, dict):
            errors.append(f"config: audit.operational_concept_links.{page_rel} must be a map")
            continue

        page_path = ROOT / page_rel
        if not page_path.exists():
            errors.append(f"{page_rel}: configured operational concept audit page does not exist")
            continue

        linked_targets: dict[str, set[str]] = {}
        for target_rel, terms in sorted(targets.items()):
            target_rel = str(target_rel).strip()
            if not target_rel:
                errors.append(f"{page_rel}: operational concept target is empty")
                continue
            if not (ROOT / target_rel).exists():
                errors.append(f"{page_rel}: operational concept target does not exist: `{target_rel}`")
                continue
            for term in _string_items(terms):
                linked_targets.setdefault(target_rel, set()).add(term)

        if not linked_targets:
            continue

        offenders: dict[str, set[str]] = {}
        text = _without_answers(_audit_read_text(page_path, errors="replace"))
        for _lineno, line in body_lines_without_frontmatter(text):
            if line.lstrip().startswith("#"):
                continue
            stripped = _unlinked_line_text(line)
            for target_rel, terms in linked_targets.items():
                if _line_links_target(page_rel, line, target_rel):
                    continue
                for term in terms:
                    if _concept_pattern(term).search(stripped):
                        offenders.setdefault(target_rel, set()).add(term)

        for target_rel, terms in sorted(offenders.items()):
            joined = ", ".join(f"`{term}`" for term in sorted(terms, key=str.lower))
            errors.append(
                f"{page_rel}: operational concepts without links to `{target_rel}`: {joined}"
            )


def audit_page_graph(errors: list[str], warnings: list[str], config: WikiConfig,
                     page_graph: Callable[[], PageGraph] | None = None) -> None:
    graph = page_graph() if page_graph else build_page_graph(ROOT, config)
    known_paths = set(graph.nodes)
    instruction_paths = {rel for rel in graph.nodes if is_context_instruction(rel, graph.memory_root, known_paths)}
    audit_config = config.audit
    if audit_config.get("orphan_check", False):
        extra_exempt = set(audit_config.get("orphan_exempt_types") or [])
        for rel in orphan_pages(graph, extra_exempt):
            if rel in instruction_paths:
                continue
            errors.append(f"{rel}: orphan memory page (no inbound body/frontmatter link)")
    if audit_config.get("reachability_check", False):
        root_page = str(
            audit_config.get("reachability_root")
            or f"{memory_prefix(config).rstrip('/')}/index.md"
        )
        for rel in unreachable_pages(graph, root_page):
            if rel in instruction_paths:
                continue
            errors.append(f"{rel}: unreachable from {root_page}")
    try:
        minimum = int(str(audit_config.get("min_outbound_links", 0) or 0))
    except ValueError:
        errors.append("config: audit.min_outbound_links invalid (integer expected)")
        minimum = 0
    if minimum > 0:
        extra_exempt = set(audit_config.get("orphan_exempt_types") or [])
        for rel in min_outbound_violations(graph, minimum=minimum, exempt_types=extra_exempt):
            if rel in instruction_paths:
                continue
            warnings.append(f"{rel}: fewer than {minimum} outbound graph links")


def _added_lines_for_path(rel: str) -> list[str]:
    lines: list[str] = []
    diffs = [
        ["diff", "--unified=0", "--", rel],
        ["diff", "--cached", "--unified=0", "--", rel],
    ]
    # Use the same single PR base as changed_paths_for_audit. Unioning an
    # older local main would count an already-approved ACK as newly authored.
    base = _audit_base_ref()
    if base:
        diffs.append(["diff", "--unified=0", f"{base}...HEAD", "--", rel])
    for args in diffs:
        for line in run_git(args).splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                lines.append(line[1:])
    return lines


def _impact_ack_lines(config: WikiConfig) -> list[str]:
    """Lines that this proposal adds to the impact ack ledger."""
    ledger = ROOT / str(config.paths.get("impact_acks_page") or "")
    if not str(config.paths.get("impact_acks_page") or "").strip():
        ledger = wiki_paths(config).ingest_dir / "impact-acks.md"
    try:
        ledger_rel = ledger.relative_to(ROOT).as_posix()
    except ValueError:
        return []
    tracked = bool(run_git(["ls-files", "--error-unmatch", ledger_rel]))
    if not ledger.exists() and not tracked:
        return []
    return (
        _audit_read_text(ledger, errors="replace").splitlines()
        if ledger.exists() and not tracked
        else _added_lines_for_path(ledger_rel)
    )


def _impact_ack_added(config: WikiConfig, affected_rel: str, lines: list[str] | None = None) -> bool:
    for line in _impact_ack_lines(config) if lines is None else lines:
        low = line.lower()
        if affected_rel not in line:
            continue
        if ("afetada:" in low or "affected:" in low) and (
            "sem_impacto:" in low or "no_change:" in low or "reason:" in low
        ):
            return True
    return False


def audit_impact(errors: list[str], config: WikiConfig,
                 page_graph: Callable[[], PageGraph] | None = None) -> None:
    if config.audit.get('information_impact') == 'use_scoped':
        return audit_freshness_budget(errors, [], config,
            base_ref=str(config.audit.get('freshness_base') or ''))
    if not config.audit.get("impact_check", False):
        return
    graph = page_graph() if page_graph else build_page_graph(ROOT, config)
    changed_all = changed_paths_for_audit()
    changed = _impact_relevant_changed_paths()
    result = compute_impact(
        graph,
        changed,
        exempt_types=set(config.audit.get("impact_exempt_types") or []),
    )
    if not result.changed_pages:
        return
    ack_lines: list[str] | None = None  # one ledger answers for every page
    for affected in result.affected_pages:
        if affected in changed_all:
            previous = _text_at_audit_base(affected)
            current = ROOT / affected
            # Receiving a comment cannot discharge an incoming factual impact.
            try:
                current_text = _audit_read_bytes(current).decode("utf-8") if current.is_file() else None
            except UnicodeDecodeError:
                current_text = None
            if previous is None:
                continue
            if current_text is not None and not _logical_comment_only(previous, current_text):
                continue
        if ack_lines is None:
            ack_lines = _impact_ack_lines(config)
        if _impact_ack_added(config, affected, ack_lines):
            continue
        refs = ", ".join(result.references.get(affected, ()))
        errors.append(
            f"{affected}: impacted by changed page(s) {refs}; update it in this diff "
            "or add a new reasoned line to the impact ack ledger"
        )


def audit_page_type_registry(errors: list[str], config: WikiConfig) -> None:
    try:
        from wiki_core.experience_packs import load_lock
        from wiki_core._experience_pack_common import DEFAULT_LOCK, RECEIPT_ROOT
        _guard_audit_path(ROOT / PAGE_TYPES)
        _guard_audit_path(ROOT / DEFAULT_LOCK)
        lock = load_lock(ROOT)
        # The delegated validator recursively reads selected active packs and
        # their receipts. Check all of those trees before it opens any of them.
        for pack_id, entry in sorted(lock['packs'].items()):
            if entry.get('status') != 'active':
                continue
            for selected in (ROOT / str(entry['installed_path']), ROOT / RECEIPT_ROOT / pack_id):
                _guard_audit_path(selected / '_audit_selection_')
                try:
                    if selected.exists():
                        reject_nested_git(selected)
                except (OSError, RuntimeError, ValueError) as exc:
                    raise AuditPathBoundaryError(f'the pack {pack_id} crosses a repository boundary') from exc
        registry = load_page_type_registry(ROOT)
    except PackError as exc:
        errors.append(
            "wiki.packs.lock.yaml: active experience-pack page types failed closed "
            f"({exc.code})"
        )
        return
    except (yaml.YAMLError, ValueError, TypeError, AttributeError):
        # The file is read by itself only to say what is wrong with it.
        own = ROOT / PAGE_TYPES
        problem = yaml_problem(_audit_read_text(own)) if own.exists() else None
        if problem is None:
            raise
        errors.append(f"{PAGE_TYPES}:{problem.line}: invalid YAML: {problem.reason}")
        return
    if registry is None:  # Only in a wiki that has the code of the kit inside it, and not the types.
        if config.audit.get("page_type_registry_check", False):
            errors.append(f"{PAGE_TYPES}: missing page type registry")
        return
    if registry.schema_version != PAGE_TYPES_SCHEMA_VERSION:
        errors.append(
            f"{PAGE_TYPES}: schema_version must be {PAGE_TYPES_SCHEMA_VERSION}"
        )
    for page_type, shape in sorted(registry.page_types.items()):
        template = shape.get('template')
        if template and template != 'none':
            _guard_audit_path(ROOT / str(template))
        error = template_coverage_error(ROOT, page_type, shape)
        if error:
            errors.append(f"{PAGE_TYPES}: {error}")
    if not config.audit.get("page_type_registry_check", False):
        return  # What each type requires of a page is asked only where the wiki turned it on.

    prefix = memory_prefix(config)
    used_types: set[str] = set()
    for rel in _judged(markdown_files()):
        if not rel.startswith(prefix):
            continue
        path = ROOT / rel
        values, _ = parse_frontmatter(path)
        page_type = str(values.get("page_type") or "").strip()
        if not page_type:
            continue
        used_types.add(page_type)
        shape = registry.page_types.get(page_type)
        if shape is None:
            errors.append(f"{rel}: page_type `{page_type}` is not declared in wiki.page-types.yaml")
            continue
        shape_values = dict(values)
        object_fields = [
            str(field)
            for field, expected in (shape.get("field_types") or {}).items()
            if str(expected) == "object"
        ]
        structured_fields = [*object_fields]
        if "action_state_history" in (shape.get("field_types") or {}):
            structured_fields.append("action_state_history")
        if page_type == "action":
            structured_fields.append("action_dialogue")
        if structured_fields:
            structured_values = parse_yaml_frontmatter(path)
            for field in structured_fields:
                if field in structured_values:
                    shape_values[field] = structured_values[field]
        errors.extend(validate_shape(ROOT, rel, shape_values, _audit_read_text(path), shape))

    unused = sorted(set(registry.page_types) - used_types)
    for page_type in unused:
        # Notify through warning would be noisy here; unused types are allowed for
        # downstream repos once the shared kit grows a richer base registry.
        _ = page_type


# Consolidation gate: ingestion is only DONE when the wiki's concepts reflect
# the new information. New-style events (generated by wiki_consolidate.py,
# identified by a `source_id:` in the frontmatter) must declare the pages they
# were consolidated into, and each of those pages must reference the source
# back (referential proof of integration — content judgment stays human).
CLAIMS_HEADERS = ("## Claims candidatos", "## Candidate claims", "## Afirmaciones candidatas")
EMPTY_BULLETS = ("- (nenhum)", "- (none)", "- (ninguno)")


def _claims_section_bullets(text: str) -> list[str]:
    lines = text.splitlines()
    bullets: list[str] = []
    inside = False
    for line in lines:
        if line.strip().startswith("## "):
            inside = line.strip() in CLAIMS_HEADERS
            continue
        if inside and line.strip().startswith("- "):
            if line.strip() not in EMPTY_BULLETS:
                bullets.append(line.strip())
    return bullets


def audit_consolidation(errors: list[str], warnings: list[str], config: WikiConfig) -> None:
    paths = wiki_paths(config)
    events_dir = paths.ingest_events_dir
    if not events_dir.is_dir():
        return
    legacy_unconsolidated = 0
    for event in sorted(_audit_glob(events_dir, "*.md")):
        if event.name == "README.md":
            continue
        rel = paths.rel(event)
        values, _ = parse_frontmatter(event)
        source_id = str(values.get("source_id") or "").strip()
        consolidated = list_values(values, "consolidated_into")
        if not source_id:
            # Legacy event (pre-consolidation flow): nudge, never block.
            if not consolidated:
                legacy_unconsolidated += 1
            continue
        if not consolidated:
            errors.append(
                f"{rel}: event has no consolidated_into — integrate the new "
                "information into the target pages and list them (ingesting is "
                "integrating, not cataloging)"
            )
        source_refs = set(list_values(values, "source_refs"))
        source_ref = str(values.get("source_ref") or "").strip()
        if source_ref:
            source_refs.add(source_ref)
        non_source_targets = 0
        for target in consolidated:
            target_path = ROOT / target
            if not target_path.exists():
                errors.append(f"{rel}: consolidated_into path does not exist: `{target}`")
                non_source_targets += 1  # Nobody can say that a page that is gone was the page of a source.
                continue
            target_values, _ = parse_frontmatter(target_path)
            if target == paths.rel(paths.pending_actions_file):
                # Historical events are immutable: an explicit, repository-local
                # history binding supplies the reverse source references, but
                # only for the exact derived pointer, never a materialized queue.
                history_rel = config.action_queue.get("history_page") if isinstance(config.action_queue, dict) else None
                try:
                    from wiki_core.context_policy import safe_path
                    if pointer_errors(ROOT, paths):
                        raise ValueError("invalid pointer")
                    history_rel = safe_path(history_rel)
                    memory_rel = safe_path(config.paths["memory_root"])
                    events_rel = paths.rel(paths.ingest_events_dir)
                    if (not history_rel.startswith(memory_rel + "/") or
                            not history_rel.endswith(".md") or history_rel == target or
                            history_rel.startswith(events_rel + "/")):
                        raise ValueError("invalid history binding")
                    history_path = _guard_audit_path(ROOT / history_rel)
                    if not history_path.is_file():
                        raise ValueError("history unavailable")
                    history_values, history_errors = parse_frontmatter(history_path)
                    structured_history = parse_yaml_frontmatter(history_path)
                    history_refs = structured_history.get("source_refs")
                    if (history_errors or str(history_values.get("page_type") or "") in {"source", "ingestion_event"}
                            or structured_history.get("page_type") != history_values.get("page_type")
                            or not isinstance(history_refs, list)
                            or any(not isinstance(ref, str) or not ref.strip() for ref in history_refs)):
                        raise ValueError("invalid history page")
                    if not source_refs:
                        raise ValueError("event source references missing")
                except (ValueError, OSError, TypeError):
                    errors.append(f"{rel}: queue history provenance unavailable or invalid")
                    continue
                non_source_targets += 1
                if not set(history_refs).intersection(source_refs):
                    errors.append(f"{rel}: queue history does not reference the source back")
                continue
            # A source page is provenance identity, not a derivative of
            # itself or of every peer named by a multi-source event.
            # Requiring source_refs here creates the exact cycles the
            # snapshot contract correctly rejects. The event plus the
            # source lifecycle closure remain the auditable connection.
            if str(target_values.get("page_type") or "") == "source":
                continue
            non_source_targets += 1
            if source_refs:
                target_refs = set(list_values(target_values, "source_refs"))
                if not (target_refs & source_refs):
                    errors.append(
                        f"{rel}: consolidated_into `{target}` does not reference the "
                        f"source back (source_refs missing any of: {', '.join(sorted(source_refs))})"
                    )
        if consolidated and non_source_targets == 0:
            errors.append(
                f"{rel}: consolidated_into contains only source identity pages; "
                "integration requires at least one non-source target "
                "[source_only_consolidation]"
            )
        bullets = _claims_section_bullets(_audit_read_text(event, errors="replace"))
        claims_linked = list_values(values, "claims")
        no_claim_reason = str(values.get("sem_claim") or values.get("no_claim") or "").strip()
        if bullets and not claims_linked and not no_claim_reason:
            errors.append(
                f"{rel}: candidate claims present but none linked (`claims:`) and no "
                "explicit `sem_claim: <reason>` — claim breakdown cannot be skipped silently"
            )
    if legacy_unconsolidated:
        warnings.append(
            f"{legacy_unconsolidated} legacy event(s) without consolidated_into; "
            f"close them when revisiting those sources ({runs_here('`wiki consolidate --check`')})"
        )


def audit_log_changed(errors: list[str], config: WikiConfig) -> None:
    if config.approval.get("require_log_update", True) is False:
        return
    paths = wiki_paths(config)
    prefix = memory_prefix(config)
    log_rel = paths.rel(paths.log_page)
    # A page that left the memory is a change to tell, and a log that moved away tells nothing.
    changed = changed_paths_for_audit(both_names=True, strict=True)
    memory_changes = {p for p in changed if p.startswith(prefix) and p != log_rel}
    if memory_changes and not (log_rel in changed and paths.log_page.is_file()):
        errors.append(f"{prefix.rstrip('/')} changed without updating {log_rel}")


# Two pages of the same context and type are already refused by the quality
# report. From three pages on, a paragraph is a copy wherever the pages are.
REPEATED_TEXT_MIN_PAGES = 3


def audit_repeated_text(errors: list[str], config: WikiConfig) -> None:
    """A proposal does not copy one paragraph into several pages.

    Only what the proposal adds counts, so text repeated before it stays as debt
    of the quality report. A page that must repeat a text lists ``repetition``
    in its ``quality_exempt``, with the reason, as it does for that report.
    """
    from wiki_core.quality import copied_paragraphs
    base = _audit_base_ref()
    if not base:
        return
    changed: set[str] = set()
    for args in (["diff", "--name-only", "--relative", "--no-renames", "-z", f"{base}...HEAD"],
                 ["diff", "--name-only", "--relative", "--no-renames", "-z", "HEAD"],
                 ["ls-files", "--others", "--exclude-standard", "-z"]):
        changed.update((_git_diff if args[0] == "diff" else run_git)(args).split("\0"))
    prefix = memory_prefix(config)
    changed = {rel for rel in changed if rel.startswith(prefix) and rel.endswith(".md")}
    if not changed:
        return
    # What the main branch took out after that is not a copy that the proposal made.
    start = run_git(["merge-base", base, "HEAD"]) or base
    previous = {}
    with _audit_base_batch(changed, start):
        for rel in changed:
            try:
                previous[rel] = _text_at_audit_base(rel, start)
            except UnicodeError as exc:
                raise AuditPathBoundaryError(f'{rel}: this page could not be read at the audit base') from exc
    for rel, line, holders in copied_paragraphs(
        wiki_paths(config), [rel for rel in markdown_files() if rel.startswith(prefix)],
        lambda rel: _audit_read_text(ROOT / rel, errors="replace"),
        previous, min_pages=REPEATED_TEXT_MIN_PAGES,
    ):
        others = [other for other in holders if other != rel]
        shown = ", ".join(others[:4]) + (f" and {len(others) - 4} more" if len(others) > 4 else "")
        errors.append(f"{rel}:{line}: this paragraph is now in {len(holders)} pages (also {shown}); "
                      "keep it in one and link to it from the others; a page that must repeat it lists "
                      "`repetition` in `quality_exempt` and says why in `quality_exempt_reason`")


def audit_operation_page(errors: list[str], warnings: list[str], config: WikiConfig) -> None:
    rel = str(config.paths["operation_page"])
    path = ROOT / rel
    if not path.exists():
        errors.append(f"{rel}: missing operation cockpit")
        return
    values, page_errors = parse_frontmatter(path)
    for error in page_errors:
        errors.append(f"{rel}: {error}")
    if values.get("page_type") != "dashboard":
        errors.append(f"{rel}: page_type must be `dashboard`")
    if str(values.get("purpose", "")).strip() == "":
        errors.append(f"{rel}: missing purpose")
    if short_text(_guard_audit_path(path)) is not None:
        return  # The command shows the cockpit of now, and the date is only the one of the text.
    try:
        updated_at = dt.date.fromisoformat(str(values.get("updated_at")))
        stale_after = int(str(values.get("stale_after_days", "0")))
    except ValueError:
        errors.append(f"{rel}: invalid operation updated_at or stale_after_days")
        return
    if stale_after != 1:
        errors.append(f"{rel}: stale_after_days must be 1")
    stale_diagnostics = {
        f"{rel}: stale page",
        f"{rel}: stale outside freshness impact (reported, nonblocking)",
    }
    if updated_at < dt.date.today() and not stale_diagnostics.intersection(warnings):
        warnings.append(f"{rel}: operation cockpit is not from today")


def audit_ingestion_events(errors: list[str], config: WikiConfig) -> None:
    paths = wiki_paths(config)
    event_dir = paths.ingest_events_dir
    if not event_dir.exists():
        errors.append(f"{paths.rel(event_dir)}: missing normalized event directory")
        return
    # The four quadrants, each accepted in es, pt or en.
    quadrant_concepts = [
        ("Interior individual",),
        ("Exterior individual",),
        ("Interior colectivo", "Interior coletivo", "Interior collective"),
        ("Exterior colectivo", "Exterior coletivo", "Exterior collective"),
    ]
    for path in sorted(_audit_glob(event_dir, "*.md")):
        rel = path.relative_to(ROOT).as_posix()
        if path.name == "README.md":
            continue
        text = _audit_read_text(path, errors="replace")
        if not any(h in text for h in QUADRANTS_HEADERS):
            errors.append(f"{rel}: missing quadrants section")
        for variants in quadrant_concepts:
            present = next((v for v in variants if v in text), None)
            if present is None:
                errors.append(f"{rel}: missing quadrant `{variants[0]}`")
                continue
            # Content: the quadrant's table cell cannot be empty/placeholder.
            for line in text.splitlines():
                if line.lstrip().startswith("|") and present in line:
                    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                    content = " ".join(cells[1:]).strip().lower()
                    if not content or any(ph in content for ph in QUADRANT_PLACEHOLDERS):
                        errors.append(f"{rel}: quadrant `{present}` not filled (placeholder/empty)")
                    break


def audit_ingestion_absolute_paths(errors: list[str], config: WikiConfig) -> None:
    # Missing ingest dir is reported loudly by audit_ingestion_events (the
    # events dir lives under it); here it just makes this check inapplicable.
    ingest_dir = wiki_paths(config).ingest_dir
    if not ingest_dir.exists():
        return
    for path in sorted(wiki_markdown_files(ingest_dir, wiki_root=ROOT)):
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in body_lines_without_frontmatter(_audit_read_text(path, errors="replace")):
            without_links = MARKDOWN_LINK_RE.sub("", line)
            for match in ABSOLUTE_USER_PATH_RE.finditer(without_links):
                absolute = match.group(0).rstrip(".,)")
                if not line_has_link_for_path(line, Path(absolute).name):
                    errors.append(f"{rel}:{lineno}: absolute local source path must be a markdown link: `{absolute}`")
            if HOME_TRAVERSAL_RE.search(without_links):
                errors.append(f"{rel}:{lineno}: path traversal to home Downloads is not portable")


# Keywords proving a publication/redaction checklist exists on the page.
# Superset of Portuguese and English terms: compatibility for localized repos.
PUBLIC_CHECKLIST_KEYWORDS = ("redacao", "redaction", "publicacao", "publication", "checklist")


def audit_public_candidates(errors: list[str], config: WikiConfig) -> None:
    """Scans ALL public_candidate pages (not just the diff): requires a redaction
    checklist and that no secret/PII is exposed."""
    prefix = memory_prefix(config)
    for rel in markdown_files():
        if not rel.startswith(prefix):
            continue
        path = ROOT / rel
        values, _ = parse_frontmatter(path)
        if values.get("visibility") != "public_candidate":
            continue
        low = _audit_read_text(path, errors="replace").lower()
        if not any(keyword in low for keyword in PUBLIC_CHECKLIST_KEYWORDS):
            errors.append(f"{rel}: public_candidate missing publication/redaction checklist")
        for finding in scan_file(_guard_audit_path(path)):
            if finding.category in {"secret", "pii"}:
                errors.append(f"{rel}:{finding.line}: public_candidate contains {finding.category} {finding.kind} ({finding.excerpt})")


def audit_ingestion_proposals_gate_state(errors: list[str], config: WikiConfig) -> None:
    """Every ingestion proposal (flat in the configured ingest dir) must carry
    a valid gate_state — the live gate only works if the proposals enter it.

    Missing ingest dir is reported loudly by audit_ingestion_events."""
    ingest_dir = wiki_paths(config).ingest_dir
    if not ingest_dir.is_dir():
        return
    for path in sorted(_audit_glob(ingest_dir, "*.md")):
        if path.name in {"README.md", "impact-acks.md"}:
            continue
        rel = path.relative_to(ROOT).as_posix()
        values, _ = parse_frontmatter(path)
        state = values.get("gate_state")
        if not state:
            errors.append(f"{rel}: ingestion proposal without gate_state")
        elif str(state) not in GATE_STATES:
            errors.append(f"{rel}: invalid gate_state `{state}`")


def audit_promotion_gate(errors: list[str], config: WikiConfig) -> None:
    """Visibility promotion (public page or marked promoted_from) requires the
    v5 consent/anonymization/revert fields."""
    prefix = memory_prefix(config)
    for rel in markdown_files():
        if not rel.startswith(prefix):
            continue
        values, _ = parse_frontmatter(ROOT / rel)
        if "promoted_from" not in values and str(values.get("visibility")) != "public":
            continue
        missing = [field for field in PROMOTION_REQUIRED_FIELDS if field not in values]
        if missing:
            errors.append(f"{rel}: visibility promotion without required fields: {', '.join(missing)}")


def audit_context_pass_gate(
    errors: list[str], config: WikiConfig, warnings: list[str] | None = None
) -> None:
    """LLM pass honesty gate: with required_context_pass=true, no source with an
    emitted context package may have a chunk without a recorded result.

    ORPHAN requests are skipped (aggregated warning, not error): a request whose
    source_id starts with `query-` (ad-hoc search, no chunks file) or whose
    chunks file <derived_root>/chunks/<source_id>.json no longer exists
    (source re-edited/gc'd) would otherwise lock the gate red permanently.
    """
    if not config.llm.get("required_context_pass", True):
        return
    paths = wiki_paths(config)
    req_dir = paths.extraction_events
    cache_dir = paths.llm_cache
    chunks_dir = paths.chunks
    if not req_dir.exists():
        return
    suffix = "-llm-context-request.json"
    orphans: list[str] = []
    for path in sorted(_audit_glob(req_dir, f"*{suffix}")):
        rel = path.relative_to(ROOT).as_posix()
        try:
            _guard_audit_path(path)
            if re.fullmatch(r'folder-[0-9a-f]{64}-[0-9a-f]{64}-llm-context-request\.json', path.name):
                from wiki_core.llm.context_pass import load_local_request
                data = load_local_request(paths, path)
            else:
                data = json.loads(_audit_read_text(path))
        except AuditPathBoundaryError:
            raise
        except (ValueError, OSError):
            # Corrupt JSON must NOT disarm the gate silently (finding 12):
            # deleting/corrupting the request closed the gate with no error.
            errors.append(f"{rel}: unreadable LLM pass request (invalid JSON)")
            continue
        source_id = str(data.get("source_id") or path.name[: -len(suffix)])
        if source_id.startswith("query-") or not (chunks_dir / f"{source_id}.json").exists():
            if data.get('folder_request_id'):
                errors.append(f'{rel}: retained local request has no source capture')
                continue
            orphans.append(rel)
            continue
        try:
            pending = [
                chunk for chunk in data.get("chunks", [])
                if read_matching_result(cache_dir, data, chunk,
                    root=ROOT if is_local_folder_request(data) else None) is None
            ]
        except (ValueError, OSError):
            errors.append(f'{rel}: local result cache unavailable or unsafe')
            continue
        if pending:
            errors.append(
                f"{rel}: pending LLM pass in {len(pending)} chunk(s) with required_context_pass=true"
            )
    if orphans and warnings is not None:
        warnings.append(
            f"{len(orphans)} orphan LLM context request(s) skipped by the gate "
            "(query-scoped or chunks file gone; source re-edited/gc'd): "
            + ", ".join(orphans)
        )


PROMPTS_DIR_REL = "wiki_core/llm/prompts"
PROMPT_CHECKSUMS_NAME = ".checksums"
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def audit_prompt_checksums(errors: list[str]) -> None:
    """Versioned prompts must not drift silently.

    `wiki_core/llm/prompts/.checksums` pins `sha256  filename` for every prompt.
    The auditor ERRORS when a prompt's sha does not match: a prompt change is a
    conscious decision — either update the checksum in the same PR, or bump the
    prompt version (new file + new pinned line).
    """
    prompts_dir = ROOT / PROMPTS_DIR_REL
    _guard_audit_path(prompts_dir / '_audit_selection_')
    if not prompts_dir.is_dir():
        return
    rel_checksums = f"{PROMPTS_DIR_REL}/{PROMPT_CHECKSUMS_NAME}"
    prompts = sorted(p.name for p in _audit_glob(prompts_dir, "*.md"))
    checksums_path = prompts_dir / PROMPT_CHECKSUMS_NAME
    if not checksums_path.exists():
        if prompts:
            errors.append(
                f"{rel_checksums}: missing prompt checksums file "
                "(pin `sha256  filename` for each prompt)"
            )
        return
    pinned: dict[str, str] = {}
    for lineno, raw in enumerate(_audit_read_text(checksums_path).splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 2 or not SHA256_RE.fullmatch(parts[0]):
            errors.append(
                f"{rel_checksums}:{lineno}: invalid checksum line (expected `sha256  filename`)"
            )
            continue
        pinned[parts[1]] = parts[0]
    for name in prompts:
        actual = hashlib.sha256(_audit_read_bytes(prompts_dir / name)).hexdigest()
        expected = pinned.get(name)
        if expected is None:
            errors.append(
                f"{PROMPTS_DIR_REL}/{name}: prompt not pinned in {PROMPT_CHECKSUMS_NAME} "
                "(add its `sha256  filename` line)"
            )
        elif actual != expected:
            errors.append(
                f"{PROMPTS_DIR_REL}/{name}: prompt checksum mismatch — prompt changed "
                "without a conscious decision (update .checksums in the same PR or "
                "bump the prompt version)"
            )
    for name in sorted(set(pinned) - set(prompts)):
        errors.append(f"{rel_checksums}: pinned prompt does not exist: {name}")


def audit_llm_cache_metadata(errors: list[str], config: WikiConfig | None = None) -> None:
    # `config` is optional for callers auditing a default-layout tree (e.g. the
    # e2e gate test); without it the layout resolves from the config at ROOT.
    cache_dir = wiki_paths(config or load_config(ROOT)).llm_cache
    if not cache_dir.exists():
        return
    paths = list(_audit_glob(cache_dir, '*.json'))
    local_cache = cache_dir / 'local-folder'
    try:
        from wiki_core.traversal import require_wiki_boundaries
        require_wiki_boundaries(ROOT, directories=(local_cache,))
        local_paths = list(_audit_glob(local_cache, '*.json'))
        require_wiki_boundaries(ROOT, files=local_paths)
        paths.extend(local_paths)
    except AuditPathBoundaryError:
        raise
    except (ValueError, OSError):
        errors.append('local result cache unavailable or unsafe')
    for path in sorted(paths):
        rel = path.relative_to(ROOT).as_posix()
        text = _audit_read_text(path, errors="replace")
        for required in ("prompt_version", "schema_version", "cache_key"):
            if required not in text:
                errors.append(f"{rel}: cache result missing `{required}`")


def audit_perspective_coverage(errors: list[str], config: WikiConfig) -> None:
    if not config.audit.get("perspective_coverage_check", False):
        return
    paths = wiki_paths(config)
    req_dir = paths.extraction_events
    cache_dir = paths.llm_cache
    if not req_dir.exists():
        return
    catalog = page_catalog([], config)
    perspective_ids = {
        page_id
        for page_id, (_rel, values) in catalog.items()
        if str(values.get("page_type") or "") == "perspective"
    }
    for request_path in sorted(_audit_glob(req_dir, "*-llm-context-request.json")):
        rel = request_path.relative_to(ROOT).as_posix()
        try:
            request = json.loads(_audit_read_text(request_path))
        except json.JSONDecodeError:
            continue
        required = [str(item) for item in request.get("perspectives_required") or []]
        if not required:
            continue
        for perspective_id in required:
            if perspective_id not in perspective_ids:
                errors.append(f"{rel}: required perspective `{perspective_id}` is not a perspective page")
        for chunk in request.get("chunks", []):
            key = str(chunk.get("cache_key") or "")
            result_path = result_cache_for_request(cache_dir, request) / f"{key}.json"
            if is_local_folder_request(request):
                try:
                    from wiki_core.traversal import require_wiki_boundaries
                    require_wiki_boundaries(ROOT, files=(result_path,))
                except (ValueError, OSError):
                    errors.append(f'{rel}: local result cache unavailable or unsafe')
                    continue
            if not result_path.exists():
                continue
            try:
                result = json.loads(_audit_read_text(result_path))
            except json.JSONDecodeError:
                errors.append(f"{result_path.relative_to(ROOT).as_posix()}: invalid JSON")
                continue
            perspectives = result.get("perspectives")
            if not isinstance(perspectives, dict):
                errors.append(f"{result_path.relative_to(ROOT).as_posix()}: missing perspectives object")
                continue
            for perspective_id in required:
                block = perspectives.get(perspective_id)
                if not isinstance(block, dict):
                    errors.append(
                        f"{result_path.relative_to(ROOT).as_posix()}: missing required perspective `{perspective_id}`"
                    )
                    continue
                status = str(block.get("status") or "")
                if not status:
                    errors.append(
                        f"{result_path.relative_to(ROOT).as_posix()}: perspective `{perspective_id}` missing status"
                    )


def _source_rule_pages(pages: dict[str, dict[str, object]]) -> set[str]:
    """The pages with the rules of a source, among ``pages`` (path to header).

    They are the ``source_config`` pages and each source that a ``config_ref``
    names, which is its own when one page holds both. The folder says nothing: a
    wiki may keep them anywhere.
    """
    named = {path.relative_to(ROOT).as_posix() for rel, values in pages.items() if values.get("page_type") == "source"
             and (path := config_ref_path(ROOT, _guard_audit_path(ROOT / rel)))}
    return {rel for rel, values in pages.items() if values.get("page_type") == "source_config"
            or values.get("page_type") == "source" and rel in named}


def audit_source_config_perspectives(errors: list[str], config: WikiConfig) -> None:
    if not config.audit.get("perspective_coverage_check", False):
        return
    catalog = page_catalog([], config)
    perspective_ids = {
        page_id
        for page_id, (_rel, values) in catalog.items()
        if str(values.get("page_type") or "") == "perspective"
    }

    bundle = (config.root_entity or {}).get("perspective_bundle") or {}
    if isinstance(bundle, dict):
        for field in ("required", "optional"):
            raw_ids = bundle.get(field)
            perspective_ids_from_config = raw_ids if isinstance(raw_ids, list) else []
            for perspective_id in [str(item) for item in perspective_ids_from_config if item]:
                if perspective_id not in perspective_ids:
                    errors.append(
                        "config root_entity.perspective_bundle."
                        f"{field} `{perspective_id}` is not a perspective page"
                    )

    fields_by_type = {
        "root_entity": ("perspective_bundle_required", "perspective_bundle_optional"),
        "input_channel": ("perspectives_required", "perspectives_optional"),
        "source_config": ("perspectives_required", "perspectives_optional"),
    }
    rules = _source_rule_pages(dict(catalog.values()))
    for _page_id, (rel, values) in sorted(catalog.items()):
        page_type = "source_config" if rel in rules else str(values.get("page_type") or "")
        fields = list(fields_by_type.get(page_type, ()))
        for field in ("perspective_bundle_required", "perspective_bundle_optional"):
            if field in values and field not in fields:
                fields.append(field)
        for field in fields:
            for perspective_id in list_values(values, field):
                if perspective_id not in perspective_ids:
                    errors.append(f"{rel}: {field} `{perspective_id}` is not a perspective page")


def _closure_pages(value: object) -> tuple[set[str], dict[str, str]]:
    pages: set[str] = set()
    reasons: dict[str, str] = {}
    if not isinstance(value, list):
        return pages, reasons
    for item in value:
        if isinstance(item, str):
            pages.add(item)
        elif isinstance(item, dict):
            page = str(item.get("page") or item.get("path") or "").strip()
            if page:
                pages.add(page)
                reasons[page] = str(item.get("reason") or "").strip()
    return pages, reasons


def audit_impact_closure(errors: list[str], config: WikiConfig) -> None:
    if not config.audit.get("impact_closure_check", False):
        return
    events_dir = wiki_paths(config).ingest_events_dir
    if not events_dir.is_dir():
        return
    for path in sorted(_audit_glob(events_dir, "*.md")):
        if path.name == "README.md":
            continue
        rel = path.relative_to(ROOT).as_posix()
        values = parse_yaml_frontmatter(path)
        affected = values.get("affected_pages")
        if not isinstance(affected, dict):
            continue
        must_update = {str(item) for item in affected.get("must_update") or []}
        if not must_update:
            continue
        closure = values.get("impact_closure")
        if not isinstance(closure, dict):
            errors.append(f"{rel}: affected_pages.must_update present without impact_closure")
            continue
        updated, _ = _closure_pages(closure.get("updated"))
        no_change, no_change_reasons = _closure_pages(closure.get("no_change"))
        blocked, blocked_reasons = _closure_pages(closure.get("blocked"))
        closed = updated | no_change | blocked
        for page in sorted(must_update - closed):
            errors.append(f"{rel}: must_update `{page}` is not closed in impact_closure")
        for page in sorted(no_change):
            if not no_change_reasons.get(page):
                errors.append(f"{rel}: impact_closure.no_change `{page}` missing reason")
        for page in sorted(blocked):
            if not blocked_reasons.get(page):
                errors.append(f"{rel}: impact_closure.blocked `{page}` missing reason")


def audit_templates_registry(warnings: list[str], config: WikiConfig,
                             page_graph: Callable[[], PageGraph] | None = None) -> None:
    """WARN if wiki.templates.yaml composes a primitive outside the fixed
    vocabulary, an unknown facet, or a dangling `extends`. Template authoring
    is not data corruption — a typo here should nudge, never block the gate."""
    _guard_audit_path(ROOT / 'wiki.templates.yaml')
    _guard_audit_path(ROOT / 'wiki.templates.local.yaml')
    try:
        from wiki_core.templates_registry import (
            load_template_registry,
            validate_template_registry,
        )
    except Exception:  # noqa: BLE001 - module optional in older repos
        return
    registry = load_template_registry(ROOT, config)
    if registry.path is None:
        return  # a wiki without a templates registry keeps the old reader
    for problem in validate_template_registry(registry):
        warnings.append(f"wiki.templates.yaml: {problem}")
    # v2 blocks: an unknown surface/provider/landmark, a block on a non-anchor
    # page, or a reference to an undefined block — all WARN, same philosophy.
    try:
        from wiki_core.template_blocks import load_block_world, validate_blocks
    except Exception:  # noqa: BLE001 - module optional in older repos
        return
    try:
        world = load_block_world(ROOT, config, graph=page_graph() if page_graph else None)
    except Exception as exc:  # noqa: BLE001 - never block the gate on a load error
        warnings.append(f"wiki.templates.yaml blocks: could not load ({exc})")
        return
    for problem in validate_blocks(world):
        warnings.append(f"blocks: {problem}")


def audit_source_recipes(warnings: list[str], config: WikiConfig) -> None:
    """WARN on a malformed source recipe (structure, unknown platform/pipeline,
    unselected stream without a reason) and — critically — on any credential in
    a recipe, in the page that holds it. Sources without a recipe yet are silent
    (migration is assisted)."""
    try:
        from wiki_core.source_recipe import (
            extract_recipe_mapping,
            parse_recipe,
            validate_recipe,
        )
    except Exception:  # noqa: BLE001
        return
    for rel in sorted(_source_rule_pages({rel: parse_frontmatter(ROOT / rel)[0] for rel in markdown_files()})):
        mapping = extract_recipe_mapping(_audit_read_text(ROOT / rel))
        if mapping is None:
            continue
        for problem in validate_recipe(parse_recipe(mapping)):
            warnings.append(f"{rel}: recipe: {problem}")


class AuditContext:
    """Shared state threaded through every registered check.

    Bundles the mutable `errors`/`warnings` accumulators, the loaded
    `config`, and the run-time flag (`public_export`) that a couple of checks
    need. Keeping this in one object lets the CHECKS registry stay declarative:
    each runner takes a single `ctx` argument and forwards exactly the same
    positional/keyword arguments the old hand-written main() used.
    """

    __slots__ = ("errors", "warnings", "config", "public_export", "freshness_base", "freshness_report", "documentary_only", "freshness_reviews", "information_audited", "query_context", "query_policy_revision", "query_head", "_page_graph", "old_entries")

    def __init__(self, config: WikiConfig, public_export: bool = False) -> None:
        self._page_graph: PageGraph | None = None
        self.information_audited = False
        self.query_context = self.query_policy_revision = self.query_head = None
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.old_entries: list[Citation] = []  # What cites a file that is gone and nobody may rewrite.
        self.config = config
        self.public_export = public_export
        self.freshness_base: str | None = None
        self.freshness_report: Path | None = None
        self.documentary_only: dict[str, str] = {}
        self.freshness_reviews: dict[str, dict[str, str]] = {}

    def page_graph(self) -> PageGraph:
        """The link graph of the audited tree, built once for the checks that use it."""
        if self._page_graph is None:
            self._page_graph = build_page_graph(ROOT, self.config)
        return self._page_graph


def _run_freshness_check(ctx):
    scoped = ctx.config.audit.get('information_impact') == 'use_scoped'
    if scoped and ctx.information_audited:
        return
    # Also when it stops: the impact check would only stop again for the same reason.
    ctx.information_audited = scoped
    audit_freshness_budget(ctx.errors, ctx.warnings, ctx.config,
        base_ref=ctx.freshness_base, report_path=ctx.freshness_report,
        documentary_only=ctx.documentary_only, freshness_reviews=ctx.freshness_reviews,
        query_context=ctx.query_context, query_policy_revision=ctx.query_policy_revision, query_head=ctx.query_head,
        old_entries=ctx.old_entries)


def _run_impact_check(ctx):
    if ctx.config.audit.get('information_impact') == 'use_scoped':
        # The same authority also runs with --only impact. No backlinks/ACK
        # fallback can bypass or contradict scoped information obligations.
        return _run_freshness_check(ctx)
    return audit_impact(ctx.errors, ctx.config, ctx.page_graph)


# Declarative audit registry: ordered (name, runner) pairs. The order and the
# exact arguments each runner forwards MUST match the historical hand-written
# call sequence in main() -- the 8 honesty gates depend on identical behavior
# (same checks, same order, same output, same exit code). Adding a check means
# appending an entry; --only filters this list without reordering it.
#
# Each runner receives the shared AuditContext and dispatches to the underlying
# audit_* function with its original signature. Checks that emit errors and
# warnings, errors-only, or warnings-only all funnel through the same ctx
# accumulators, preserving the errors-vs-warnings separation (warnings never
# block).
CHECKS: tuple[tuple[str, "callable"], ...] = (
    ("page_headers", lambda ctx: audit_page_headers(ctx.errors, ctx.config)),
    ("frontmatter", lambda ctx: audit_frontmatter(ctx.errors, ctx.warnings, ctx.config)),
    ("action_state_transitions", lambda ctx: audit_action_state_transitions(ctx.errors)),
    ("source_lifecycle_transitions", lambda ctx: audit_source_lifecycle_transitions(ctx.errors)),
    ("stale_coverage", lambda ctx: audit_stale_coverage(ctx.warnings, ctx.config)),
    ("freshness_budget", _run_freshness_check),
    ("drive_artifact_links", lambda ctx: (audit_drive_artifact_links(ctx.warnings, ctx.config),
                                        audit_wiki_text_storage(ctx.errors, ctx.config))),
    ("command_reference", lambda ctx: audit_command_reference(ctx.errors, ctx.config)),
    ("relations", lambda ctx: audit_relations(ctx.errors, ctx.config)),
    ("old_paths", lambda ctx: audit_old_paths(ctx.errors, ctx.config)),
    ("secrets", lambda ctx: audit_secrets(ctx.errors, ctx.config)),
    ("pii", lambda ctx: audit_pii(ctx.errors, ctx.warnings, ctx.config, public_export=ctx.public_export)),
    ("clickable_local_links", lambda ctx: audit_clickable_local_links(ctx.errors, ctx.config)),
    ("obsidian_directory_links", lambda ctx: audit_obsidian_directory_links(ctx.warnings, ctx.config)),
    ("page_graph", lambda ctx: audit_page_graph(ctx.errors, ctx.warnings, ctx.config, ctx.page_graph)),
    ("page_type_registry", lambda ctx: audit_page_type_registry(ctx.errors, ctx.config)),
    ("duplicate_entity_names", lambda ctx: audit_duplicate_entity_names(ctx.errors, ctx.config)),
    ("entity_mention_links", lambda ctx: audit_entity_mention_links(ctx.warnings, ctx.config, ctx.errors)),
    ("operational_concept_links", lambda ctx: audit_operational_concept_links(ctx.errors, ctx.config)),
    ("impact", _run_impact_check),
    ("operation_page", lambda ctx: audit_operation_page(ctx.errors, ctx.warnings, ctx.config)),
    ("ingestion_events", lambda ctx: audit_ingestion_events(ctx.errors, ctx.config)),
    ("consolidation", lambda ctx: audit_consolidation(ctx.errors, ctx.warnings, ctx.config)),
    ("ingestion_proposals_gate_state", lambda ctx: audit_ingestion_proposals_gate_state(ctx.errors, ctx.config)),
    ("ingestion_absolute_paths", lambda ctx: audit_ingestion_absolute_paths(ctx.errors, ctx.config)),
    ("public_candidates", lambda ctx: audit_public_candidates(ctx.errors, ctx.config)),
    ("promotion_gate", lambda ctx: audit_promotion_gate(ctx.errors, ctx.config)),
    ("context_pass_gate", lambda ctx: audit_context_pass_gate(ctx.errors, ctx.config, ctx.warnings)),
    ("prompt_checksums", lambda ctx: audit_prompt_checksums(ctx.errors)),
    ("llm_cache_metadata", lambda ctx: audit_llm_cache_metadata(ctx.errors, ctx.config)),
    ("source_config_perspectives", lambda ctx: audit_source_config_perspectives(ctx.errors, ctx.config)),
    ("perspective_coverage", lambda ctx: audit_perspective_coverage(ctx.errors, ctx.config)),
    ("templates_registry", lambda ctx: audit_templates_registry(ctx.warnings, ctx.config, ctx.page_graph)),
    ("source_recipes", lambda ctx: audit_source_recipes(ctx.warnings, ctx.config)),
    ("impact_closure", lambda ctx: audit_impact_closure(ctx.errors, ctx.config)),
    ("log_changed", lambda ctx: audit_log_changed(ctx.errors, ctx.config)),
    ("repeated_text", lambda ctx: audit_repeated_text(ctx.errors, ctx.config)),
)

# Ordered names only -- introspectable without building a context (used by
# --only validation and the registry coverage test).
CHECK_NAMES: tuple[str, ...] = tuple(name for name, _ in CHECKS)


def _tell_old_entries_apart(ctx: AuditContext, told: int) -> None:
    """Leave as errors, of the ones after the first ``told``, those that an old entry does not have."""
    errors, old, unknown, unread = old_entries_apart(ctx.errors[told:], ctx.config)
    if unknown and _audit_base_ref():
        ctx.errors[told:] = errors
        raise unread or AuditPathBoundaryError(
            "git merge-base could not read the audit base; it takes a copy with the whole history to say if "
            f"{len(unknown)} citation(s) of append-only pages are old")
    if unknown:  # As the other checks of the audit, it does not stop in a copy without any main branch.
        ctx.warnings.append(f"{len(unknown)} citation(s) of append-only pages were judged as new: this copy has no "
                            "main branch to compare with")
        return
    ctx.errors[told:] = errors
    ctx.old_entries.extend(old)


def _old_entry_warnings(old: list[Citation]) -> list[str]:
    """What old entries cite and is gone is no error, and it is never left unsaid."""
    old = sorted(set(old))
    if LIST_STALE_GAPS or not old:
        return [f"{citation.path}{f':{citation.line}' if citation.line else f': {citation.field}'}: `{citation.cites}` "
                "no longer matches the files; the old entry stays as it was written" for citation in old]
    return [f"{len(old)} citation(s) in old entries of append-only pages no longer match the files; "
            "the entries stay as they were written. Use --list-stale-gaps to list."]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="return non-zero on errors")
    parser.add_argument(
        "--public-export",
        action="store_true",
        help="pre-publication mode: error for PII on ANY page (not just public ones)",
    )
    parser.add_argument(
        "--strict-local",
        action="store_true",
        help="real-environment mode: require links to derived/raw artifacts to exist on disk",
    )
    parser.add_argument(
        "--list-stale-gaps",
        action="store_true",
        help="lists each memory page without declared freshness (instead of the total)",
    )
    parser.add_argument(
        "--only",
        metavar="NAME[,NAME...]",
        help=(
            "run only the named checks (comma-separated), in registry order; "
            "speeds up the dev loop. Names match the CHECKS registry; use "
            "--list-checks to see them."
        ),
    )
    parser.add_argument(
        "--list-checks",
        action="store_true",
        help="print the registered check names in run order and exit",
    )
    parser.add_argument("--documentary-only", action="append", default=[], metavar="PATH=RATIONALE",
                        help="Reviewed documentary-only edit; suppress this seed, never dependencies; repeatable")
    parser.add_argument("--freshness-reviewed", action="append", default=[],
                        metavar="PATH=DISPOSITION|EVIDENCE|RATIONALE|LIMITS",
                        help="Independently reviewed age finding, scoped to this proposal; repeatable")
    parser.add_argument("--freshness-base", help="exact ancestor ref/SHA for configured impact freshness")
    parser.add_argument("--freshness-report", type=Path, help="write impact evidence to a NEW JSON file (may contain private paths)")
    parser.add_argument("--query-context", help="trusted global integration operator only; context limits query recomputation, not the global audit or its private output")
    parser.add_argument("--query-policy-revision", help="exact current trusted policy SHA")
    parser.add_argument("--query-head", help="exact clean proposal HEAD SHA")
    parser.add_argument("--context-guard", help="host-bound context for a bounded audit route")
    parser.add_argument("--context-policy-revision", help="exact current approved policy SHA for the bounded route")
    parser.add_argument("--context-selection-sha256", help="externally approved SHA-256 of the versioned selection contract")
    parser.add_argument('--context-base', help='approved base full Git revision for bounded history search')
    parser.add_argument('--context-head', help='candidate head full Git revision for bounded history search')
    parser.add_argument('--context-branch', help='candidate wiki branch for bounded history search')
    parser.add_argument('--context-normative', action='append', default=[], help='host-declared normative path; include wiki.config.yaml')
    parser.add_argument('--context-inventory-sha256', help='externally admitted R1 inventory digest')
    parser.add_argument('--context-plan', action='store_true', help='prepare history selection only; not an audit check')
    args = parser.parse_args()

    # A guarded request must never fall back to the unqualified global audit.
    # Dispatch before loading the worktree configuration or running checks.
    # An explicitly supplied empty value is still a request for a guarded
    # route, and must not fall through to the unrestricted audit.
    history_options = (args.context_base, args.context_head, args.context_branch,
                       args.context_inventory_sha256)
    history_options_present = (any(value is not None for value in history_options)
                               or bool(args.context_normative) or args.context_plan)
    incompatible_modes = (args.public_export or args.strict_local or args.list_stale_gaps or args.list_checks
                          or args.documentary_only or args.freshness_reviewed
                          or any(value is not None for value in
                                 (args.freshness_base, args.freshness_report, args.query_context,
                                  args.query_policy_revision, args.query_head)))
    if (args.context_guard is not None or args.context_policy_revision is not None
            or args.context_selection_sha256 is not None or history_options_present):
        history_checks = ('action_state_transitions', 'source_lifecycle_transitions')
        if args.only in history_checks:
            common_ok = (args.check and args.context_guard and args.context_policy_revision
                and args.context_base and args.context_head and args.context_branch and args.context_normative
                and all(path.strip() for path in args.context_normative)
                and not incompatible_modes)
            digests_ok = ((args.context_plan and args.context_inventory_sha256 is None and args.context_selection_sha256 is None)
                or (not args.context_plan and all(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value)
                    for value in (args.context_inventory_sha256, args.context_selection_sha256))))
            if not common_ok or not digests_ok:
                print('ERROR: bounded history search requires one check, context, revisions, branch and normative scope')
                print('wiki_audit: transition check coverage unavailable; check not completed')
                return 1
            try:
                output = audit_context_bound_history(context_id=args.context_guard,
                    approved_revision=args.context_policy_revision, base=args.context_base,
                    head=args.context_head, branch=args.context_branch, normative_paths=args.context_normative,
                    check=args.only, inventory_sha256=args.context_inventory_sha256,
                    plan_sha256=args.context_selection_sha256, plan_only=args.context_plan)
            except (ValueError, OSError, RuntimeError, TypeError, KeyError):
                output = {'state': 'refused', 'scope': 'base_markdown_history_search_only',
                          'gate_state': 'blocked_incomplete_coverage', 'global_audit': 'not_performed',
                          'bootstrap': 'external_not_verified', 'host_admission': 'external_not_verified'}
            print(json.dumps(output, ensure_ascii=False, sort_keys=True))
            # Neither a plan nor this candidate search executes the transition
            # check or proves host admission, so neither can pass its gate.
            return 1
        if (not args.context_guard or not args.context_policy_revision
                or not isinstance(args.context_selection_sha256, str)
                or not re.fullmatch(r'[0-9a-f]{64}', args.context_selection_sha256) or args.only != 'secrets'
                or history_options_present
                or incompatible_modes):
            print('ERROR: context-bound mode requires only the secrets check and an approved context, policy and selection digest')
            print('wiki_audit: secrets coverage unavailable; check not completed')
            return 1
        return audit_context_bound_secrets(args.context_guard, args.context_policy_revision, args.context_selection_sha256)

    if args.list_checks:
        for name in CHECK_NAMES:
            print(name)
        return 0

    selected = CHECKS
    if args.only:
        requested = [name.strip() for name in args.only.split(",") if name.strip()]
        unknown = [name for name in requested if name not in CHECK_NAMES]
        if unknown:
            known = ", ".join(CHECK_NAMES)
            parser.error(f"unknown check(s): {', '.join(unknown)}. known: {known}")
        wanted = set(requested)
        # Preserve registry order regardless of the order names were passed.
        selected = tuple((name, run) for name, run in CHECKS if name in wanted)

    query_options = (args.query_context, args.query_policy_revision, args.query_head)
    if any(query_options) and not all(query_options):
        parser.error("query audit requires --query-context, --query-policy-revision and --query-head")
    if any(query_options) and not any(name in {"freshness_budget", "impact"} for name, _ in selected):
        parser.error("query audit requires the freshness_budget or impact check")

    return _run_global_audit(parser, args, selected)


def forget_previous_run() -> None:
    """Start from the files and the base as they are now."""
    _audit_base_ref.cache_clear()
    _text_at_audit_base.cache_clear()
    _base_action_candidate_texts_by_path.cache_clear()
    _base_action_texts_by_page_id.cache_clear()
    _malformed_base_actions.cache_clear()
    _base_source_texts_by_page_id.cache_clear()
    _audit_git_inventory.cache_clear()
    tracked_files.cache_clear()
    parse_frontmatter.cache_clear()


@contextmanager
def one_run() -> Iterator[None]:
    """Remember the files and the base only while one run of the checks lasts."""
    forget_previous_run()
    try:
        yield
    finally:
        forget_previous_run()


# Most checks ask about the same pages. During one run each text is interpreted
# once and each folder is checked once; nothing is remembered after the run. The
# guarded routes above keep checking their boundaries before every read.
@one_run()
@frontmatter_parsing_cache()
@body_link_cache()
@detector_scan_cache()
@nested_git_boundary_cache()
def _run_global_audit(parser: argparse.ArgumentParser, args: argparse.Namespace, selected) -> int:
    global STRICT_LOCAL, LIST_STALE_GAPS
    STRICT_LOCAL = args.strict_local
    LIST_STALE_GAPS = args.list_stale_gaps

    try:
        _guard_audit_path(ROOT / 'wiki.config.yaml')
    except AuditPathBoundaryError as exc:
        print(f'ERROR: audit configuration crosses a repository or symlink boundary ({_failure_reason(exc)})')
        print('wiki_audit: audit coverage unavailable; checks not completed')
        return 1
    config = load_config(ROOT)
    build_local_path_regexes(config)

    ctx = AuditContext(config, public_export=args.public_export)
    for declaration in args.documentary_only:
        path, separator, rationale = declaration.partition("=")
        if not separator or not rationale.strip() or path in ctx.documentary_only:
            parser.error("--documentary-only requires a unique PATH=RATIONALE")
        ctx.documentary_only[path] = rationale
    for declaration in args.freshness_reviewed:
        path, separator, value = declaration.partition("=")
        fields = value.split("|", 3)
        if (not separator or not path or path in ctx.freshness_reviews
                or len(fields) != 4 or any(not field.strip() for field in fields)):
            parser.error("--freshness-reviewed requires a unique PATH=DISPOSITION|EVIDENCE|RATIONALE|LIMITS")
        ctx.freshness_reviews[path] = dict(zip(("disposition", "evidence", "rationale", "limits"), fields))
    ctx.query_context, ctx.query_policy_revision, ctx.query_head = args.query_context, args.query_policy_revision, args.query_head
    ctx.freshness_base = args.freshness_base
    ctx.freshness_report = args.freshness_report
    # This coverage boundary applies even when optional checks are disabled or
    # --only selects a single audit. Inventory paths are metadata, not bodies.
    audit_nested_repository_boundary(ctx.errors)
    audit_configured_path_boundaries(ctx.errors, config)
    audit_selected_path_boundaries(ctx.errors, config, selected)
    if ctx.freshness_report is not None:
        try:
            ctx.freshness_report.absolute().relative_to(ROOT.absolute())
        except ValueError:
            pass
        else:
            try:
                _guard_audit_path(ctx.freshness_report)
            except AuditPathBoundaryError:
                ctx.errors.append('audit report path crosses a repository or symlink boundary')
    if ctx.errors:
        for error in ctx.errors:
            print(f"ERROR: {error}")
        print("wiki_audit: audit coverage unavailable; checks not completed")
        return 1
    stopped: list[str] = []
    for position, (name, run) in enumerate(selected):
        told = len(ctx.errors)
        refused = False
        # What a check found before it stopped may be of an old entry too.
        for part in (run, lambda ctx: _tell_old_entries_apart(ctx, told)):
            try:
                part(ctx)
            except Exception as exc:  # noqa: BLE001 - one check never hides what the others found
                if not isinstance(exc, (AuditPathBoundaryError, OutdatedCopy)):
                    traceback.print_exc()
                ctx.errors.append(f"check {name} stopped: {_failure_reason(exc)}")
                if name not in stopped:
                    stopped.append(name)
                refused = _refused_download(exc)
                if refused:
                    break
        following = [name for name, _run in selected[position + 1:]]
        if following and refused:
            ctx.errors.append("the next checks did not run: they could download the objects that this "
                              "partial clone does not have; use a complete clone")
            stopped.extend(following)
            break
    errors = ctx.errors
    warnings = [*ctx.warnings, *_old_entry_warnings(ctx.old_entries)]

    for warning in warnings:
        print(f"WARN: {warning}")
    for error in errors:
        print(f"ERROR: {error}")
    if stopped:
        print(f"wiki_audit: audit coverage unavailable; checks not completed: {', '.join(stopped)}")
        return 1
    print(f"wiki_audit: {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if args.check and errors else 0


if __name__ == "__main__":
    sys.exit(main())
