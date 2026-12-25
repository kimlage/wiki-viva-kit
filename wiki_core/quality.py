from __future__ import annotations

import json
import os
import re
import stat
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import cached_property
from pathlib import Path
from typing import Any

from yaml import YAMLError

from wiki_core.config import DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION, WikiConfig
from wiki_core.events import EVENT_INDEX_FILENAMES
from wiki_core.events import event_pages as _event_pages
from wiki_core.events import is_ingestion_event_page as _is_ingestion_event_page
from wiki_core.frontmatter import list_values as _list_values
from wiki_core.frontmatter import parse_frontmatter_flat as parse_frontmatter
from wiki_core.graph import build_page_graph
from wiki_core.graph.page_graph import DEFAULT_ORPHAN_EXEMPT_TYPES, PageGraph, is_context_instruction
from wiki_core.llm.context_pass import CONTEXT_PASS_SCHEMA_VERSION, read_matching_result
from wiki_core.page_reads import read_page_text
from wiki_core.page_types import PageTypeRegistry, load_page_type_registry
from wiki_core.paths import WikiPaths
from wiki_core.templates import instantiate_template, resolve_template

QUALITY_REPORT_SCHEMA_VERSION = "wiki_quality_report.v1"

WORD_RE = re.compile(r"[A-Za-zÀ-ÿ0-9_]+")
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---\n?", re.DOTALL)
CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
PARAGRAPH_RE = re.compile(r"(?:^[^\n]*\S[^\n]*(?:\n|\Z))+", re.MULTILINE)
# What is not the text of a paragraph: a comment, which nobody sees on the page, and a block of code.
# A short code inside the text is found first, because a sign of comment in it does not start one.
NOT_PROSE_RE = re.compile(
    r"(?P<inline>(?<!`)(?P<ticks>`{1,2})(?!`)(?:(?!\n[ \t]*(?:\n|```|~~~)).)+?(?<!`)(?P=ticks)(?!`))"
    r"|<!--.*?-->|```.*?```|^[ \t]*(?P<fence>~{3,})[^\n]*\n.*?^[ \t]*(?P=fence)~*[ \t]*$", re.DOTALL | re.MULTILINE)
TABLE_RULE_RE = re.compile(r"(?=.*-)(?=.*\|)[|:\-\s]+")

NAV_EXEMPT_TYPES = DEFAULT_ORPHAN_EXEMPT_TYPES | {"ingestion_event"}
QUALITY_EXEMPT_ALL = "all"
RELATION_PAGE_TYPES = frozenset(
    {
        "action",
        "claim",
        "decision",
        "meeting",
        "person",
        "project",
        "source",
        "source_config",
    }
)
HIERARCHY_PARENT_FIELDS = (
    "moc_parent",
    "parent",
    "parent_page",
    "parent_hub",
    "context_hub",
    "hub_ref",
)


def strip_frontmatter(text: str) -> str:
    return FRONTMATTER_RE.sub("", text, count=1)


def strip_code_fences(text: str) -> str:
    return CODE_FENCE_RE.sub("", text)


def words(text: str) -> list[str]:
    return WORD_RE.findall(text)


def estimate_tokens(text: str) -> int:
    # Cheap deterministic approximation: prose tokens are usually close to
    # 1.3x words for mixed Markdown. This is telemetry, not a budget gate.
    return int(len(words(text)) * 1.3)


def useful_lines(body: str) -> list[str]:
    useful: list[str] = []
    for raw in strip_code_fences(body).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line in {"---", "| --- |"}:
            continue
        if line.startswith("<!--"):
            continue
        useful.append(line)
    return useful


def normalize_repeated_block(text: str) -> str:
    text = MARKDOWN_LINK_RE.sub(lambda m: m.group(0)[1:].split("](", 1)[0], text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"(?<![\w./-])\./", "", text)  # A new page writes it before a path that lost its link.
    text = re.sub(r"\s+", " ", text.strip().lower())
    return text


def repeated_blocks_for_page(body: str) -> set[str]:
    return {block for _line, block in _paragraphs(body)}


def _paragraphs(body: str) -> Iterator[tuple[int, str]]:
    """Each paragraph that may be a copy, as it is compared, and its line in ``body``."""
    prose = NOT_PROSE_RE.sub(lambda found: found["inline"] or "\n" * found.group().count("\n"), body)
    for found in PARAGRAPH_RE.finditer(prose):
        block = _repeatable_block(found.group())
        if block:
            yield prose.count("\n", 0, found.start()) + 1, block


def _repeatable_block(raw: str) -> str:
    """A paragraph as it is compared, or nothing when it is a heading, a table or short."""
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    rule = next((number for number, line in enumerate(lines) if TABLE_RULE_RE.fullmatch(line)), 0)
    block = " ".join(lines[:rule - 1] if rule else lines)  # A table may have its caption on the line above it.
    if not block or block.startswith("#") or block.startswith("|"):
        return ""
    normalized = normalize_repeated_block(block)
    return normalized if len(normalized) >= 120 else ""


def paragraph_line(text: str, start: str) -> int:
    """The line of the first paragraph that, as it is compared, starts like this."""
    body = strip_frontmatter(text)
    header = text.count("\n") - body.count("\n")
    return next((header + line for line, block in _paragraphs(body) if block.startswith(start)), 1)


def copied_paragraphs(
    paths: WikiPaths, pages: Iterable[str], read: Callable[[str], str],
    previous: Mapping[str, str | None], *, min_pages: int,
) -> list[tuple[str, int, list[str]]]:
    """Paragraphs that a change copied until ``min_pages`` pages or more have them.

    ``previous`` has the text of each changed page before the change, ``None``
    when it did not exist. The report below refuses two pages of the same context
    and type; a copy spread over several contexts was only counted there. Text
    that was already repeated, or that only moved, is not answered, and neither are
    a correction of it and what the template of the page brought. Each answer is a
    page that received the paragraph, its line there and every page that has it.
    """
    known = set(pages)
    memory_root = str(paths.config.paths["memory_root"])

    def paragraphs(rel: str, text: str) -> set[str]:
        values = parse_frontmatter(text)
        if (_is_event_rel(paths, rel) or is_context_instruction(rel, memory_root, known)
                or _is_quality_exempt(values, "repetition") or _is_quality_exempt(values, "bad_repetition")):
            return set()
        return repeated_blocks_for_page(strip_frontmatter(text))

    from_template = _TemplateParagraphs(paths)

    def own(blocks: set[str], text: str) -> set[str]:
        return from_template.leave_out(blocks, parse_frontmatter(text)) if blocks else blocks

    before = {rel: paragraphs(rel, text) if text else set() for rel, text in previous.items()}
    after = {rel: paragraphs(rel, read(rel)) for rel in sorted(before.keys() & known)}
    received = {rel: blocks - before[rel] for rel, blocks in after.items()}
    copied = set().union(*received.values())
    if not copied:
        return []
    holders: dict[str, list[str]] = defaultdict(list)
    for rel in sorted(known):
        for block in own(copied & paragraphs(rel, read(rel)), read(rel)):
            holders[block].append(rel)
    held = {rel: own(copied & blocks, previous[rel] or "") for rel, blocks in before.items()}
    answers = []
    for block, rels in holders.items():
        earlier = sum(block in blocks for blocks in held.values()) + sum(rel not in before for rel in rels)
        if len(rels) < min_pages or len(rels) <= earlier:
            continue
        receivers = [rel for rel in rels if block in received.get(rel, ())]
        copies = [rel for rel in receivers if not _mostly_from(block, before[rel] - after[rel])]
        if len(rels) - (len(receivers) - len(copies)) > earlier:
            page = copies[0]
            answers.append((page, paragraph_line(read(page), block), rels))
    return sorted(answers)


class _TemplateParagraphs:
    """What the registered template of its type gives to a page when it is created.

    The wiki asks each page of a type to have that text, so nobody copied it. A
    type without a template that can be read gives nothing; saying what is wrong
    with it is of the check of the page types.
    """

    def __init__(self, paths: WikiPaths) -> None:
        self.paths = paths
        self.given: dict[tuple[str, str, str], set[str]] = {}

    @cached_property
    def registry(self) -> PageTypeRegistry | None:
        try:
            return load_page_type_registry(self.paths.root)
        except (OSError, ValueError, YAMLError):
            return None

    def leave_out(self, blocks: set[str], values: Mapping[str, Any]) -> set[str]:
        """The paragraphs of a page, with the values of its header, that did not come from its template."""
        if not blocks or self.registry is None:
            return blocks
        page_type, title, context = (str(values.get(name) or "") for name in ("page_type", "title", "context"))
        key = page_type, title, context
        if key not in self.given:
            try:
                template = resolve_template(self.paths.root, self.paths.config, self.registry, page_type)
                filled = instantiate_template(template, title=title, context=context, config=self.paths.config)
                self.given[key] = repeated_blocks_for_page(strip_frontmatter(filled))
            except (OSError, ValueError):
                self.given[key] = set()
        return blocks - self.given[key]


def _mostly_from(block: str, replaced: Iterable[str]) -> bool:
    """Whether most of a paragraph was in the ones it replaced: a correction, or a part of one.

    Pairs of words are compared, because unrelated texts share many single words.
    """
    def pairs(text: str) -> set[tuple[str, str]]:
        found = words(text)
        return set(zip(found, found[1:]))

    now, earlier = pairs(block), set().union(*map(pairs, replaced))
    return 2 * len(now & earlier) > len(now)


def _quality_exemptions(values: dict[str, Any]) -> set[str]:
    return set(_list_values(values.get("quality_exempt")))


def _is_quality_exempt(values: dict[str, Any], key: str) -> bool:
    exemptions = _quality_exemptions(values)
    return QUALITY_EXEMPT_ALL in exemptions or key in exemptions


def _has_hierarchy_parent(values: dict[str, Any]) -> bool:
    """Return whether a relation page declares its conceptual navigation parent.

    Provenance fields such as ``source_refs`` intentionally do not count here:
    they explain where a fact came from, not where the page belongs in the wiki
    hierarchy. Relation pages should route upward to a MOC/context hub.
    """
    return any(_list_values(values.get(field)) for field in HIERARCHY_PARENT_FIELDS)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _chunk_payloads(paths: WikiPaths) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    from wiki_core.traversal import is_protected_artifact, require_wiki_boundaries, wiki_files
    if is_protected_artifact(paths.chunks):
        raise ValueError('protected artifacts require bound dispatch')
    require_wiki_boundaries(paths.root, directories=(paths.chunks,))
    try:
        mode = paths.chunks.stat().st_mode
    except FileNotFoundError:
        return payloads
    if not stat.S_ISDIR(mode):
        raise NotADirectoryError(paths.chunks)
    for path in wiki_files(paths.chunks, wiki_root=paths.root, suffix='.json'):
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        chunks = data.get("chunks")
        if isinstance(chunks, list):
            payloads.append({"path": path, "source_id": data.get("source_id"), "chunks": chunks})
    return payloads


def _is_event_rel(paths: WikiPaths, rel: str) -> bool:
    if not paths.ingest_events_dir.exists():
        return False
    try:
        prefix = paths.ingest_events_dir.relative_to(paths.root).as_posix().rstrip("/") + "/"
    except ValueError:
        return False
    name = Path(rel).name.lower()
    return rel.startswith(prefix) and name not in EVENT_INDEX_FILENAMES


def operational_coverage(
    root: Path,
    graph: PageGraph,
    contexts: tuple[str, ...],
    *,
    default_context: str = "system",
) -> dict[str, Any]:
    """Deterministic coverage of the operational model (Fase 5).

    Pure over the page graph: it crosses the ``responsibilities`` / ``roles`` /
    ``actions`` frontmatter lists to surface four gaps. Telemetry only -- the
    gate (opt-in, loose thresholds) lives in ``scripts/wiki_quality_report.py``.

    An action whose header does not have ``responsibilities`` is not a gap: a wiki
    uses roles and responsibilities only where they help. The empty field is one,
    because it says that the action should have a responsibility and has none.
    """
    roles: dict[str, dict[str, Any]] = {}
    resps: dict[str, dict[str, Any]] = {}
    acts: dict[str, dict[str, Any]] = {}
    role_contexts: dict[str, set[str]] = defaultdict(set)
    for rel, node in graph.nodes.items():
        if node.page_type not in {"role", "responsibility", "action"}:
            continue
        values = parse_frontmatter(root / rel)
        page_id = str(values.get("page_id") or "").strip()
        if not page_id:
            continue
        record = {
            "rel": rel,
            "page_id": page_id,
            "context": node.context,
            "roles": tuple(_list_values(values.get("roles"))),
            "responsibilities": tuple(_list_values(values.get("responsibilities"))),
            "actions": tuple(_list_values(values.get("actions"))),
            "asks": "responsibilities" in values,
        }
        if node.page_type == "role":
            roles[page_id] = record
            role_contexts[node.context].add(page_id)
        elif node.page_type == "responsibility":
            resps[page_id] = record
        else:
            acts[page_id] = record

    # An action references a responsibility iff either side lists the other.
    resp_has_action: dict[str, bool] = {pid: bool(r["actions"]) for pid, r in resps.items()}
    action_has_resp: dict[str, bool] = {pid: bool(a["responsibilities"]) for pid, a in acts.items()}
    for aid, action in acts.items():
        for rid in action["responsibilities"]:
            if rid in resp_has_action:
                resp_has_action[rid] = True
        if any(aid in r["actions"] for r in resps.values()):
            action_has_resp[aid] = True

    responsibilities_without_action = sorted(
        resps[pid]["rel"] for pid, has in resp_has_action.items() if not has
    )
    orphan_actions = sorted(
        acts[pid]["rel"] for pid, has in action_has_resp.items() if not has and acts[pid]["asks"]
    )
    contexts_without_role = sorted(
        ctx for ctx in contexts if ctx != default_context and not role_contexts.get(ctx)
    )

    mismatches: list[dict[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for rid, role in roles.items():
        for resp_id in role["responsibilities"]:
            resp = resps.get(resp_id)
            if resp is not None and rid not in resp["roles"]:
                key = (rid, resp_id)
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    mismatches.append({"role": rid, "responsibility": resp_id})
    for resp_id, resp in resps.items():
        for rid in resp["roles"]:
            role = roles.get(rid)
            if role is not None and resp_id not in role["responsibilities"]:
                key = (rid, resp_id)
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    mismatches.append({"role": rid, "responsibility": resp_id})
    mismatches.sort(key=lambda m: (m["role"], m["responsibility"]))

    return {
        "responsibilities_without_action": responsibilities_without_action,
        "contexts_without_role": contexts_without_role,
        "orphan_actions": orphan_actions,
        "role_responsibility_edge_mismatch": mismatches,
    }


# The counters that a wiki may limit: the key of ``audit`` that holds the limit,
# and the limit without it. ``None`` means that the counter is only reported.
QUALITY_LIMITS: dict[str, tuple[str | None, int | None]] = {
    "bad_repetition_blocks": ("quality_max_bad_repetition", 0),
    "low_information_density_pages": ("quality_max_low_density", 0),
    "quality_exemption_missing_reason": (None, 0),
    # Operational model coverage (Fase 5). Telemetry first: it only bites once a
    # repository opts in. Loose by design.
    "relation_pages_without_parent": ("quality_max_relation_pages_without_parent", None),
    "responsibilities_without_action": ("quality_max_responsibilities_without_action", None),
    "contexts_without_role": ("quality_max_contexts_without_role", None),
    "orphan_actions": ("quality_max_orphan_actions", None),
    "role_responsibility_edge_mismatch": ("quality_max_role_responsibility_mismatch", None),
}


def quality_limit(config: WikiConfig, metric: str, override: int | None = None) -> int | None:
    """The highest accepted count, or ``None`` without a limit; ``ValueError`` when it is not a number."""
    key, default = QUALITY_LIMITS[metric]
    limit = override if override is not None else config.audit.get(key, default) if key else default
    if limit is None and default is None:
        return None
    try:
        return int(limit)
    except (TypeError, ValueError):
        raise ValueError(f"invalid quality limit for {metric}") from None


def build_quality_report(
    root: Path, config: WikiConfig, *, graph: PageGraph | None = None,
) -> dict[str, Any]:
    paths = WikiPaths(root, config)
    graph = graph if graph is not None else build_page_graph(root, config)
    pages: list[dict[str, Any]] = []
    blocks_by_rel: dict[str, set[str]] = {}
    frontmatter_by_rel: dict[str, dict[str, Any]] = {}
    quality_exempt_pages: list[dict[str, str]] = []
    quality_exemption_missing_reason: list[str] = []
    known_paths = set(graph.nodes)
    instruction_paths = {rel for rel in known_paths if is_context_instruction(rel, graph.memory_root, known_paths)}

    for rel, node in graph.nodes.items():
        page_path = root / rel
        values = parse_frontmatter(page_path)
        frontmatter_by_rel[rel] = values
        text = read_page_text(page_path, errors="replace")
        body = strip_frontmatter(text)
        body_words = len(words(body))
        useful = useful_lines(body)
        outbound = len(node.outbound_links)
        body_links = len(node.outbound_body_links)
        pages.append(
            {
                "path": rel,
                "page_type": node.page_type,
                "context": node.context,
                "words": body_words,
                "estimated_tokens": estimate_tokens(body),
                "useful_lines": len(useful),
                "outbound_links": outbound,
                "body_links": body_links,
                "link_density_per_1000_words": round(outbound / max(body_words, 1) * 1000, 2),
                "information_density_per_1000_words": round(len(useful) / max(body_words, 1) * 1000, 2),
                "quality_exempt": sorted(_quality_exemptions(values)),
            }
        )
        if _quality_exemptions(values):
            reason = str(values.get("quality_exempt_reason") or "").strip()
            quality_exempt_pages.append(
                {
                    "path": rel,
                    "exemptions": ", ".join(sorted(_quality_exemptions(values))),
                    "reason": reason,
                }
            )
            if not reason:
                quality_exemption_missing_reason.append(rel)
        if not _is_event_rel(paths, rel) and rel not in instruction_paths:
            blocks_by_rel[rel] = repeated_blocks_for_page(body)

    times = Counter(block for blocks in blocks_by_rel.values() for block in blocks)
    from_template = _TemplateParagraphs(paths)
    repeated_index: dict[str, list[str]] = defaultdict(list)
    for rel, blocks in blocks_by_rel.items():
        shared = {block for block in blocks if times[block] > 1}
        for block in from_template.leave_out(shared, frontmatter_by_rel[rel]):
            repeated_index[block].append(rel)

    by_type = Counter(page["page_type"] for page in pages)
    by_context = Counter(page["context"] for page in pages)
    low_density_pages = [
        page["path"]
        for page in pages
        if page["path"] not in instruction_paths and page["page_type"] not in NAV_EXEMPT_TYPES and page["useful_lines"] < 3
        and not _is_quality_exempt(frontmatter_by_rel.get(page["path"], {}), "low_density")
    ]
    thin_link_pages = [
        page["path"]
        for page in pages
        if page["path"] not in instruction_paths and page["page_type"] not in NAV_EXEMPT_TYPES and page["outbound_links"] < 1
    ]
    relation_pages_without_parent = [
        page["path"]
        for page in pages
        if page["path"] not in instruction_paths and page["page_type"] in RELATION_PAGE_TYPES
        and not _has_hierarchy_parent(frontmatter_by_rel.get(page["path"], {}))
        and not _is_quality_exempt(
            frontmatter_by_rel.get(page["path"], {}), "hierarchy_parent"
        )
    ]

    repeated_blocks: list[dict[str, Any]] = []
    bad_repetition: list[dict[str, Any]] = []
    repetition_unknown_metadata: list[dict[str, Any]] = []
    for block, rels in sorted(repeated_index.items()):
        unique_rels = sorted(set(rels))
        repeated_rels = [
            rel
            for rel in unique_rels
            if not _is_quality_exempt(frontmatter_by_rel.get(rel, {}), "repetition")
            and not _is_quality_exempt(frontmatter_by_rel.get(rel, {}), "bad_repetition")
        ]
        if len(repeated_rels) < 2:
            continue
        unique_rels = repeated_rels
        if len(unique_rels) < 2:
            continue
        contexts = {graph.nodes[rel].context for rel in unique_rels if rel in graph.nodes}
        types = {graph.nodes[rel].page_type for rel in unique_rels if rel in graph.nodes}
        record = {
            "text_preview": block[:180],
            "pages": unique_rels,
            "contexts": sorted(contexts),
            "page_types": sorted(types),
        }
        repeated_blocks.append(record)
        unknown_metadata_pages = [
            rel
            for rel in unique_rels
            if not graph.nodes[rel].context or not graph.nodes[rel].page_type
        ]
        if unknown_metadata_pages:
            repetition_unknown_metadata.append(
                {**record, "unknown_metadata_pages": unknown_metadata_pages}
            )
        grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
        for rel in unique_rels:
            node = graph.nodes.get(rel)
            # Empty metadata means the relationship is unknown, not that two
            # pages share a context/type. Keep the block in repeated_blocks,
            # but require both known fields before classifying it as bad.
            if node and node.context and node.page_type:
                grouped[(node.context, node.page_type)].append(rel)
        for (context, page_type), group_rels in sorted(grouped.items()):
            if len(group_rels) > 1:
                bad_repetition.append(
                    {
                        **record,
                        "pages": sorted(group_rels),
                        "contexts": [context],
                        "page_types": [page_type],
                    }
                )

    chunk_payloads = _chunk_payloads(paths)
    prompt_version = str(dict(config.llm.get("prompt_versions", {})).get(
        "context_deep_read", DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION))
    schema_version = CONTEXT_PASS_SCHEMA_VERSION
    model_profile = str(config.llm.get("default_model_profile", "deep_context"))
    requests = {}
    from wiki_core.traversal import require_wiki_boundaries
    require_wiki_boundaries(paths.root, directories=(paths.extraction_events,))
    try:
        with os.scandir(paths.extraction_events) as entries:
            request_paths = [Path(entry.path) for entry in entries
                             if entry.name.endswith('-llm-context-request.json')
                             and entry.is_file(follow_symlinks=False)]
    except FileNotFoundError:
        request_paths = []
    for request_path in sorted(request_paths):
        try:
            if re.fullmatch(r'folder-[0-9a-f]{64}-[0-9a-f]{64}-llm-context-request\.json', request_path.name):
                from wiki_core.llm.context_pass import load_local_request
                request = load_local_request(paths, request_path)
            else:
                request = json.loads(request_path.read_text(encoding="utf-8"))
        except ValueError:
            if request_path.name.startswith('folder-'):
                raise
            continue
        if isinstance(request, dict) and isinstance(request.get("chunks"), list):
            requests.setdefault(str(request.get("source_id") or ""), []).append(request)
    source_costs: list[dict[str, Any]] = []
    total_chunks = 0
    interpretation_chunks = 0
    total_tokens = 0
    cached_calls = 0
    pending_calls = 0
    for payload in chunk_payloads:
        source_chunks = [c for c in payload["chunks"] if isinstance(c, dict)]
        total_chunks += len(source_chunks)
        for request in requests.get(str(payload.get("source_id") or ""), [{}]):
            request_id = request.get('folder_request_id')
            if any(request.get(field) != expected for field, expected in (
                    ("prompt_version", prompt_version), ("schema_version", schema_version),
                    ("model_profile", model_profile))):
                request = {}
            rows = {row.get("chunk_id"): row for row in request.get("chunks", []) if isinstance(row, dict)}
            source_tokens = 0
            source_cached = 0
            source_pending = 0
            for chunk in source_chunks:
                interpretation_chunks += 1
                try:
                    token_estimate = int(chunk.get("token_estimate") or 0)
                except (TypeError, ValueError):
                    token_estimate = estimate_tokens(str(chunk.get("text") or ""))
                source_tokens += token_estimate
                row = rows.get(chunk.get("chunk_id"))
                if (row is not None
                        and row.get("chunk_hash_sha256", chunk.get("hash_sha256")) == chunk.get("hash_sha256")
                        and read_matching_result(paths.llm_cache, request, row,
                            root=paths.root) is not None):
                    source_cached += 1
                else:
                    source_pending += 1
            total_tokens += source_tokens
            cached_calls += source_cached
            pending_calls += source_pending
            source_costs.append(
                {
                    "source_id": str(payload.get("source_id") or ""),
                    **({"folder_request_id": request_id} if request_id else {}),
                    "chunks": len(source_chunks),
                    "estimated_tokens": source_tokens,
                    "cached_calls": source_cached,
                    "pending_calls": source_pending,
                }
            )

    events_total = 0
    events_without_consolidated_into: list[str] = []
    events_without_impact_closure: list[str] = []
    for path in _event_pages(paths):
        rel = path.relative_to(root).as_posix()
        values = parse_frontmatter(path)
        if not _is_ingestion_event_page(path, values):
            continue
        events_total += 1
        consolidated = _list_values(values.get("consolidated_into"))
        if not consolidated:
            events_without_consolidated_into.append(rel)
        text = read_page_text(path, errors="replace")
        if "affected_pages:" in text and "impact_closure:" not in text:
            events_without_impact_closure.append(rel)

    coverage = operational_coverage(
        root, graph, config.contexts, default_context=config.default_context
    )

    return {
        "schema_version": QUALITY_REPORT_SCHEMA_VERSION,
        "repo_id": config.repo_id,
        "memory_root": config.paths["memory_root"],
        "summary": {
            "pages_total": len(pages),
            "page_types": dict(sorted(by_type.items())),
            "contexts": dict(sorted(by_context.items())),
            "low_information_density_pages": len(low_density_pages),
            "thin_link_pages": len(thin_link_pages),
            "relation_pages_without_parent": len(relation_pages_without_parent),
            "repeated_blocks": len(repeated_blocks),
            "bad_repetition_blocks": len(bad_repetition),
            "ingestion_events": events_total,
            "events_without_consolidated_into": len(events_without_consolidated_into),
            "events_without_impact_closure": len(events_without_impact_closure),
            "quality_exempt_pages": len(quality_exempt_pages),
            "quality_exemption_missing_reason": len(quality_exemption_missing_reason),
            "responsibilities_without_action": len(coverage["responsibilities_without_action"]),
            "contexts_without_role": len(coverage["contexts_without_role"]),
            "orphan_actions": len(coverage["orphan_actions"]),
            "role_responsibility_edge_mismatch": len(coverage["role_responsibility_edge_mismatch"]),
            "chunk_sources": len(chunk_payloads),
            "chunks_total": total_chunks,
            "interpretation_chunks": interpretation_chunks,
            "estimated_context_tokens": total_tokens,
            "cached_calls": cached_calls,
            "pending_calls": pending_calls,
            "cache_reuse_rate": round(cached_calls / max(interpretation_chunks, 1), 4),
        },
        "cost_telemetry": {
            "prompt_version": prompt_version,
            "schema_version": schema_version,
            "model_profile": model_profile,
            "source_costs": source_costs,
            "note": "Telemetry only. The quality report does not enforce a hard budget.",
        },
        "quality_flags": {
            "low_information_density_pages": low_density_pages,
            "thin_link_pages": thin_link_pages,
            "relation_pages_without_parent": relation_pages_without_parent,
            "bad_repetition_blocks": bad_repetition,
            "repeated_blocks": repeated_blocks,
            **({"repetition_unknown_metadata": repetition_unknown_metadata} if repetition_unknown_metadata else {}),
            "events_without_consolidated_into": events_without_consolidated_into,
            "events_without_impact_closure": events_without_impact_closure,
            "quality_exempt_pages": quality_exempt_pages,
            "quality_exemption_missing_reason": quality_exemption_missing_reason,
            "responsibilities_without_action": coverage["responsibilities_without_action"],
            "contexts_without_role": coverage["contexts_without_role"],
            "orphan_actions": coverage["orphan_actions"],
            "role_responsibility_edge_mismatch": coverage["role_responsibility_edge_mismatch"],
        },
        "pages": pages,
    }


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    cost = report["cost_telemetry"]
    lines = [
        "# Wiki quality and cost report",
        "",
        f"Schema: `{report['schema_version']}`.",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
    ]
    for key in (
        "pages_total",
        "low_information_density_pages",
        "thin_link_pages",
        "relation_pages_without_parent",
        "repeated_blocks",
        "bad_repetition_blocks",
        "ingestion_events",
        "events_without_consolidated_into",
        "events_without_impact_closure",
        "quality_exempt_pages",
        "quality_exemption_missing_reason",
        "responsibilities_without_action",
        "contexts_without_role",
        "orphan_actions",
        "role_responsibility_edge_mismatch",
        "chunk_sources",
        "chunks_total",
        "estimated_context_tokens",
        "cached_calls",
        "pending_calls",
        "cache_reuse_rate",
    ):
        lines.append(f"| `{key}` | {summary[key]} |")

    lines.extend(
        [
            "",
            "## Cost Telemetry",
            "",
            f"- Prompt version: `{cost['prompt_version']}`.",
            f"- Schema version: `{cost['schema_version']}`.",
            f"- Model profile: `{cost['model_profile']}`.",
            "- Cost is measured for control and comparison; the quality report does not enforce a hard budget.",
            "",
            "| Source | Chunks | Estimated tokens | Cached | Pending |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for source in cost["source_costs"]:
        source_id = source["source_id"] or "(unknown)"
        lines.append(
            f"| `{source_id}` | {source['chunks']} | {source['estimated_tokens']} | "
            f"{source['cached_calls']} | {source['pending_calls']} |"
        )
    if not cost["source_costs"]:
        lines.append("| _(none)_ | 0 | 0 | 0 | 0 |")

    flags = report["quality_flags"]
    lines.extend(["", "## Quality Flags", ""])
    for title, key in (
        ("Low information density pages", "low_information_density_pages"),
        ("Thin link pages", "thin_link_pages"),
        ("Relation pages without parent", "relation_pages_without_parent"),
        ("Events without consolidated_into", "events_without_consolidated_into"),
        ("Events without impact_closure", "events_without_impact_closure"),
        ("Quality exemptions missing reason", "quality_exemption_missing_reason"),
    ):
        lines.extend([f"### {title}", ""])
        values = flags[key]
        if values:
            lines.extend(f"- `{value}`" for value in values[:50])
        else:
            lines.append("- None.")
        lines.append("")

    lines.extend(["### Operational model coverage", ""])
    for title, key in (
        ("Responsibilities without action", "responsibilities_without_action"),
        ("Contexts without role", "contexts_without_role"),
        ("Orphan actions", "orphan_actions"),
    ):
        lines.extend([f"#### {title}", ""])
        values = flags[key]
        if values:
            lines.extend(f"- `{value}`" for value in values[:50])
        else:
            lines.append("- None.")
        lines.append("")
    lines.extend(["#### Role/responsibility edge mismatch", ""])
    if flags["role_responsibility_edge_mismatch"]:
        for item in flags["role_responsibility_edge_mismatch"][:50]:
            lines.append(f"- `{item['role']}` <-> `{item['responsibility']}`")
    else:
        lines.append("- None.")
    lines.append("")

    lines.extend(["### Bad repetition blocks", ""])
    if flags["bad_repetition_blocks"]:
        for item in flags["bad_repetition_blocks"][:20]:
            pages = ", ".join(f"`{page}`" for page in item["pages"])
            lines.append(f"- {item['text_preview']}... ({pages})")
    else:
        lines.append("- None.")
    lines.extend(["", "### Repeated blocks with unknown context or page type", ""])
    unknown_repetitions = flags.get("repetition_unknown_metadata", [])
    if unknown_repetitions:
        for item in unknown_repetitions[:20]:
            pages = ", ".join(f"`{page}`" for page in item["pages"])
            unknown = ", ".join(f"`{page}`" for page in item["unknown_metadata_pages"])
            lines.append(f"- {item['text_preview']}... ({pages}; unknown metadata: {unknown})")
        if len(unknown_repetitions) > 20:
            omitted = len(unknown_repetitions) - 20
            lines.append(f"- {omitted} additional blocks omitted; use `--format json` for the complete list.")
    else:
        lines.append("- None.")
    lines.extend(["", "### Quality exempt pages", ""])
    if flags["quality_exempt_pages"]:
        for item in flags["quality_exempt_pages"][:50]:
            lines.append(
                f"- `{item['path']}` ({item['exemptions']}): {item['reason'] or 'missing reason'}"
            )
    else:
        lines.append("- None.")
    lines.append("")
    return "\n".join(lines)
