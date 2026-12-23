"""Occurrence-preserving relation inventory shared by impact and information use.

No page/type exemptions: structural edges do not propagate factual freshness.
Untyped Markdown citations remain conservative dependencies. This report is
private operational evidence (paths/IDs), not a sanitized public export.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import posixpath
from urllib.parse import unquote, urlsplit
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
from collections.abc import Container, Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
from typing import Any, NamedTuple

from markdown_it.token import Token

from wiki_core.config import WikiConfig
from wiki_core.detectors import contains_secret_structure
from wiki_core.git_env import local_git_command, local_git_environment
from wiki_core.freshness import freshness_state, is_stale_exempt
from wiki_core.frontmatter import frontmatter_problem, list_values, parse_frontmatter, parse_frontmatter_flat
from wiki_core.graph.page_graph import FRONTMATTER_REF_FIELDS, MARKDOWN_LINK_RE
from wiki_core.markdown_link_roles import parse_role_markdown, project_link_role
from wiki_core.page_reads import read_exact_page_text
from wiki_core.semantic_inventory import (
    RELATION_DIRECTIONS, AuthoredPage, InventoryProblem, _authored_pages, _expected_relations, _page_indexes,
)

# These are relation semantics, never exemptions for whole pages or contexts.
STRUCTURAL = frozenset({"moc_parent", "collection_member", "ownership", "participation"})
ASSOCIATION = frozenset({"related_page", "related_holon", "navigation_link", "record_context_reference"})
REFERENCE = frozenset({"source_ref", "markdown_link", "untyped_reference"})
NAVIGATION_HEADINGS = frozenset({"related", "relacionados", "navigation", "navegação"})


def _path_from_link(root: Path, source_rel: str, href: str) -> str | None:
    """Lexical repository link; never follow a symlink while discovering sources."""
    parsed = urlsplit(href)
    if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.endswith("/"):
        return None
    path = unquote(parsed.path)
    if "\\" in path or any(ord(c) < 32 for c in path):
        return None
    relative = posixpath.normpath(path.lstrip("/") if path.startswith("/")
                                 else posixpath.join(posixpath.dirname(source_rel), path))
    return relative if relative != ".." and not relative.startswith("../") else None


class _InlineLink(NamedTuple):
    """An inline link of one body, before a page resolves its destination."""

    href: str
    line: int
    offset: int
    section: str
    in_navigation_item: bool
    moc_label: str | None
    role: dict | None


class _ReferenceLink(NamedTuple):
    """A link whose destination is defined elsewhere in the same body."""

    href: str
    line: int
    offset: str
    section: str
    role: dict | None


_BodyLinks = tuple[tuple[_InlineLink, ...], tuple[_ReferenceLink, ...]]

# Links kept by one scope. Parser tokens are never kept: they are many times
# larger than the text they describe.
_MAX_CACHED_BODY_LINKS = 250_000


class _BodyLinkCache:
    def __init__(self) -> None:
        self.bodies: dict[bytes, _BodyLinks] = {}
        self.links = 0


_body_link_scope: ContextVar[_BodyLinkCache | None] = ContextVar("wiki_body_links", default=None)


@contextmanager
def body_link_cache() -> Iterator[None]:
    """Parse each Markdown text once within this call's execution context.

    One impact report walks the same text for operational declarations and for
    citations, in the current tree and at its base. Keys are digests of the
    text, never paths or timestamps, so changed content is always parsed.
    Nested scopes share the same cache and leaving the outer one discards it.
    """
    if _body_link_scope.get() is not None:
        yield
        return
    token = _body_link_scope.set(_BodyLinkCache())
    try:
        yield
    finally:
        _body_link_scope.reset(token)


def _body_links(body: str) -> _BodyLinks:
    cache = _body_link_scope.get()
    if cache is None:
        return _parse_body_links(body)
    key = hashlib.sha256(body.encode("utf-8", errors="surrogatepass")).digest()
    if key not in cache.bodies:
        inline, references = parsed = _parse_body_links(body)
        if cache.links + len(inline) + len(references) > _MAX_CACHED_BODY_LINKS:
            return parsed
        cache.bodies[key] = parsed
        cache.links += len(inline) + len(references)
    return cache.bodies[key]


def _navigation_items(tokens: Sequence[Token]) -> Iterator[tuple[Token, Token]]:
    """Each item with a single paragraph in the lists of a navigation section, and the text of that paragraph.

    A nested heading cannot change the enclosing section.
    """
    section = ""
    top_list = None
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0:
            section = _section_title(tokens[index + 1])
        if token.level == 0 and token.type in {"bullet_list_open", "ordered_list_open"}:
            top_list = token.type
        if token.level == 0 and token.type in {"bullet_list_close", "ordered_list_close"}:
            top_list = None
        if (token.type == "list_item_open" and token.level == 1
                and top_list == "bullet_list_open" and section in NAVIGATION_HEADINGS
                and [part.type for part in tokens[index + 1:index + 5]]
                == ["paragraph_open", "inline", "paragraph_close", "list_item_close"]):
            yield token, tokens[index + 2]


def _section_title(heading: Token) -> str:
    return heading.content.strip().casefold()


def _parse_body_links(body: str) -> _BodyLinks:
    """Exclude only complete, positively parsed navigation list items.

    Keep the existing conservative link inventory (including uncertain syntax)
    and use CommonMark block/inline structure solely to prove navigation. A
    factual occurrence elsewhere in the same page is never suppressed by
    matching endpoints.

    The parser is most of the cost of an impact report, so it reads only what
    the answer needs: nothing in a body without a link, and otherwise the
    blocks, plus the text of those that may hold a navigation item with a link,
    a reference to a definition or the role of a link.
    """
    matches = list(MARKDOWN_LINK_RE.finditer(body))
    if not matches and "]:" not in body:  # Neither a link nor a definition that a reference could use.
        return (), ()
    line_ends = [match.start() for match in re.finditer("\n", body)]
    lines = [bisect_left(line_ends, match.start()) for match in matches]

    def with_links(tokens: list[Token], definitions: dict) -> Iterator[Token]:
        for item, text in _navigation_items(tokens):
            first = bisect_left(lines, item.map[0])
            if first < len(lines) and lines[first] < item.map[1]:
                yield text
        if definitions:
            yield from (token for token in tokens if token.type == "inline" and "[" in token.content)

    tokens, authored_roles = parse_role_markdown(body, choose=with_links)
    section_starts: list[int] = []
    section_titles: list[str] = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0:
            section_starts.append(token.map[0])
            section_titles.append(_section_title(tokens[index + 1]))
    navigation_lines: dict[int, list[str | None]] = defaultdict(list)
    for item, text in _navigation_items(tokens):
        depth = 0
        links = 0
        link_only = True
        children = text.children or []
        # Existing MOC conventions also declare structural navigation in the
        # body. This is an exact relation label, not arbitrary text before ':';
        # Evidence/Source/Responsibility labels do not receive this treatment.
        explicit_moc = (bool(children) and children[0].type == "text"
                        and children[0].content.strip().casefold()
                        in {"moc:", "parent moc:", "moc pai:"})
        for child in children[1:] if explicit_moc else children:
            if child.type == "link_open":
                depth += 1
                links += 1
            elif child.type == "link_close":
                depth -= 1
            elif depth:
                continue  # Labels may contain formatting; they are still labels.
            elif child.type in {"softbreak", "hardbreak"}:
                continue
            elif child.type != "text" or re.sub(r"[\s,;.·|/()—–-]", "", child.content):
                link_only = False
        if link_only and links and depth == 0:
            for line in range(*item.map):
                navigation_lines[line].append(children[0].content.strip() if explicit_moc else None)

    def section_at(line: int) -> str:
        index = bisect_right(section_starts, line)
        return section_titles[index - 1] if index else ""

    inline = []
    for match, line in zip(matches, lines):
        labels = navigation_lines.get(line, ())
        inline.append(_InlineLink(
            match.group(1), line, match.start(), section_at(line), bool(labels),
            next((label for label in labels if label is not None), None),
            authored_roles.get((match.start(), match.end()))))

    # Reference-style links are real dependencies too. Their destination is
    # stored in a definition elsewhere, so the legacy inline regex misses them.
    references = []
    for token_index, token in enumerate(tokens):
        if token.type != "inline" or token.map is None:
            continue
        for child_index, child in enumerate(token.children or []):
            if child.type != "link_open" or "label" not in child.meta:
                continue
            # Conservative occurrence location is the entire inline block.
            # Reference-definition edits are separately a whole-page delta.
            references.append(_ReferenceLink(
                child.attrGet("href") or "", token.map[0], f"commonmark:{token_index}:{child_index}",
                section_at(token.map[0]), authored_roles.get(child.meta.get("_wiki_body_link_span"))))
    return tuple(inline), tuple(references)


def _body_occurrences(root: Path, path: str, body: str, navigation_targets: set[str], *, role: str | None = None):
    """Project the links of one body as edges of the page that contains it, or only those that declare ``role``."""
    inline, references = _body_links(body)
    if role is not None:
        inline, references = (tuple(link for link in links if link.role and link.role["role"] == role)
                              for links in (inline, references))
    for link in inline:
        target = _path_from_link(root, path, link.href)
        if not target:
            continue
        explicit_moc = link.moc_label is not None
        navigation = link.in_navigation_item and (explicit_moc or target in navigation_targets)
        edge = dict(source=path, target=target,
                   type="navigation_link" if navigation else "markdown_link",
                   direction="directed", basis="markdown_body", path=path, field="body",
                   body_line=link.line + 1, body_offset=link.offset, section=link.section,
                   body_relation_label=link.moc_label,
                   classification=("explicit_body_moc_navigation" if navigation and explicit_moc
                                   else "local_typed_navigation_item" if navigation
                                   else "conservative_citation"))
        # Edges are mutable and a parsed text may serve several of them.
        yield project_link_role(edge, deepcopy(link.role))
    for link in references:
        target = _path_from_link(root, path, link.href)
        if not target:
            continue
        edge = dict(source=path, target=target, type="markdown_link",
                   direction="directed", basis="markdown_body", path=path, field="body",
                   body_line=link.line + 1, body_offset=link.offset, section=link.section,
                   classification="reference_style_citation")
        yield project_link_role(edge, deepcopy(link.role))


def relation_problem_messages(root: Path, pages: Sequence[AuthoredPage],
                              problems: Iterable[InventoryProblem]) -> list[str]:
    """Name the page, the field and the reference of each unusable declaration.

    This is private evidence for whoever repairs the page; the report that a
    wiki may publish carries the digests. References to a page whose header
    cannot be read fail for that single reason, so they are reported once, on
    the page to repair.
    """
    unreadable: dict[str, str] = {}
    for page in pages:
        if not page.values and frontmatter_problem(root / page.path):
            page_id = parse_frontmatter_flat(root / page.path).get("page_id")
            if isinstance(page_id, str) and page_id:
                unreadable[page_id] = page.path
    waiting: Counter[str] = Counter()
    messages = []
    for problem in problems:
        path = problem.pages[0]
        if problem.kind == "duplicate_page_id":
            named = sorted(problem.pages)
            messages.extend(f"{page}: duplicate page_id `{problem.detail[0]}` also in {previous}"
                            for previous, page in zip(named, named[1:]))
        elif problem.kind == "unresolved_relation":
            _path, field, ref = problem.detail
            if str(ref) in unreadable:
                waiting[str(ref)] += 1
            else:
                messages.append(f"{path}: {field} references {_missing_target(root, path, str(ref))}")
        elif problem.kind == "invalid_relation_case":
            messages.append(f"{path}: relation_cases[{problem.detail[1]}] is incomplete or its target is not a page")
        else:
            messages.append(f"{path}: {problem.kind.replace('_', ' ')} in {problem.detail[1]}")
    messages.extend(f"{unreadable[page_id]}: {count} reference(s) to `{page_id}` cannot be followed "
                    "until the header of this page can be read" for page_id, count in sorted(waiting.items()))
    return messages


# Shown in place of a reference that must not be repeated.
SECRET_REFERENCE = "a value that looks like an access secret instead of a page"


def _missing_target(root: Path, page: str, ref: str) -> str:
    """Quote a reference that is not a page, and say what else it is, if anything."""
    if contains_secret_structure(ref):
        return SECRET_REFERENCE
    shown = " ".join(ref.split())
    shown = f"`{shown if len(shown) <= 200 else shown[:200] + '...'}`"
    if "://" in ref:
        return f"{shown}, which is an address and not a page of the memory"
    if _repository_file(root, "", ref):
        return f"{shown}, which is not a page of the memory"
    if _repository_file(root, page, ref):
        return f"{shown}, which is not written from the root of the repository"
    return f"missing {'page' if '/' in ref else 'page_id'} {shown}"


def _repository_file(root: Path, page: str, ref: str) -> bool:
    """Whether a reference written from the root, or from a page, is a file or a folder here."""
    try:
        relative = _path_from_link(root, page, ref.rstrip("/"))
        return relative is not None and (root / relative).exists()
    except (OSError, ValueError):
        return False  # Not a name that a file could have.


# The fields that may name a page. Most of them also take a person, a code, an
# address or a sentence, so by itself a value that is no page says nothing.
PAGE_FIELDS = (*FRONTMATTER_REF_FIELDS, "config_ref")


def missing_reference_messages(root: Path, config: WikiConfig,
                               judged: Container[tuple[str, str, str]] = frozenset()) -> list[str]:
    """References of the current pages that lead nowhere.

    ``authored_graph`` accepts only pages as targets, and only a wiki with impact
    freshness builds it. This answers for every wiki, so here a file or folder of
    the repository, an address and a path outside it also count as found, and so
    does a local cache, which Git does not carry.

    A field that is not one of its relations is judged only where the value is
    written as the path of a page of the memory. ``judged`` has what the caller
    already read of those fields, as page, field and value.
    """
    pages = _authored_pages(root, config)
    _unique_by_id, by_path, _duplicates = _page_indexes(pages)
    _relations, problems = _expected_relations(pages, {page.page_id: page for page in pages}, by_path, {})
    caches = tuple(str(config.paths[key]).rstrip("/") + "/" for key in ("raw_root", "derived_root"))
    memory = str(config.paths["memory_root"]).rstrip("/") + "/"

    def leads_nowhere(problem: InventoryProblem) -> bool:
        if problem.kind != "unresolved_relation":
            return False
        ref = str(problem.detail[2])
        return not (ref.startswith(("/", *caches)) or "://" in ref
                    or _repository_file(root, "", ref) or _repository_file(root, problem.pages[0], ref))

    said = {tuple(map(str, problem.detail)) for problem in problems if problem.kind == "unresolved_relation"}
    named = (InventoryProblem("unresolved_relation", (page.path, field, ref), (page.path,))
             for page in pages for field in PAGE_FIELDS for ref in list_values(page.values.get(field))
             if _written_as_page(ref, memory))
    others = [problem for problem in named if problem.detail not in said and problem.detail not in judged]
    return relation_problem_messages(root, pages, filter(leads_nowhere, [*problems, *others]))


def _written_as_page(ref: str, memory: str) -> bool:
    """Whether a value has the form of the path of a page, and not of a sentence or a pattern."""
    path = ref.partition("#")[0]
    return path.startswith(memory) and path.endswith(".md") and not re.search(r"[\s<>{}\[\]*?|`,;]", path)


def authored_relation_errors(root: Path, config: WikiConfig) -> list[str]:
    """The declarations that ``authored_graph`` cannot use.

    A link in the body of a page is never one of them, and reading the links is
    most of the work, so a check that only judges the declarations leaves them out.
    """
    return authored_graph(root, config, body_links=False)["errors"]


@body_link_cache()
def authored_graph(root: Path, config: WikiConfig, *, normative_root=None, normative_revision=None,
                   body_links: bool = True) -> dict[str, Any]:
    """Project the existing semantic-inventory model plus real Markdown body links."""
    pages = _authored_pages(root, config)
    _unique_by_id, by_path, duplicates = _page_indexes(pages)
    # Current duplicates block as integrity errors. Historical duplicates must
    # still be readable when the proposed change repairs them. Resolve ambiguous
    # IDs conservatively to every authored path instead of dropping their edges.
    by_id = {p.page_id: p for p in reversed(pages)}
    paths_by_id: dict[str, list[str]] = defaultdict(list)
    def normative_ref(ref):
        # A declaration may point outside memory_root. Resolve only exact Git
        # regular-file metadata: this creates an edge, never read authority.
        import subprocess
        from wiki_core.context_policy import safe_path, PolicyError
        try: ref=safe_path(ref)
        except PolicyError: return []
        if normative_revision is not None and (not isinstance(normative_revision,str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',normative_revision)):
            return []
        args=(['ls-tree','-z',normative_revision,'--',ref] if normative_revision else ['ls-files','--stage','-z','--',ref])
        try: result=subprocess.run([*local_git_command(normative_root or root),'--literal-pathspecs',*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=local_git_environment())
        except OSError: return []
        if result.returncode: return []
        entries=result.stdout.split(b'\0')
        if len(entries)!=2 or not entries[0] or not entries[0].startswith((b'100644 ',b'100755 ')): return []
        if not normative_revision and not entries[0].split(b'\t',1)[0].endswith(b' 0'): return []
        return [ref] if entries[0].split(b'\t',1)[-1] == ref.encode('utf-8') else []
    for page in pages:
        paths_by_id[page.page_id].append(page.path)
    # Source emission duplicates the source_ref dependency in the same direction;
    # the inventory's optional event expansion is unnecessary for this closure.
    relations, unresolved = _expected_relations(pages, by_id, by_path, {})
    edges = []
    errors = relation_problem_messages(root, pages, [*duplicates, *unresolved])
    for source, target, kind, direction, basis, _pid, path, field in sorted(relations):
        if direction != RELATION_DIRECTIONS[kind]:
            errors.append(f"{path}: invalid relation direction in {field}")
            continue
        for a in paths_by_id[source]:
            for b in paths_by_id[target]:
                edges.append(dict(source=a, target=b, type=kind, direction=direction,
                                  basis=basis, path=path, field=field))
    # Any page may have declared the relations above. A page read below only
    # appends edges it declares itself, so its complete set is its entry in this
    # index plus the slice appended while it is being read.
    declared_by_path: dict[str, list[dict]] = defaultdict(list)
    for edge in edges:
        declared_by_path[edge["path"]].append(edge)
    node_values={p.path:p.values for p in pages}
    for page in pages:
        file = root / page.path
        if file.is_symlink():
            errors.append(f"{page.path}: symlink memory cannot establish freshness evidence")
        body = parse_frontmatter(file)[1] if body_links else ""
        declared = declared_by_path.get(page.path, [])
        first_own_edge = len(edges)
        represented = {e["field"] for e in declared}
        for field in FRONTMATTER_REF_FIELDS:
            if field in represented:
                continue
            targets = set()
            for ref in list_values(page.values.get(field)):
                targets.update([ref] if ref in by_path else paths_by_id.get(ref, []))
            for target in sorted(targets):
                if field == "related_holons":
                    # The authored template-block contract uses this field for
                    # contextual reach (relations/culture), separately from
                    # source_refs/evidence. It does not assert factual support.
                    edges.append(dict(source=page.path, target=target, type="related_holon",
                                      direction="directed", basis="frontmatter", path=page.path,
                                      field=field))
                    continue
                if field == "owner":
                    edges.append(dict(source=target, target=page.path, type="ownership",
                                      direction="directed", basis="frontmatter", path=page.path,
                                      field=field))
                    continue
                # Untyped reachability metadata is not silently discarded.
                edges.append(dict(source=page.path, target=target, type="untyped_reference",
                                  direction="directed", basis="frontmatter", path=page.path,
                                  field=field))
        try:
            edges.extend(operational_consumption_edges(root, page.path, page.values, body,
                lambda ref: [ref] if ref in by_path else paths_by_id.get(ref, []),
                resolve_normative=normative_ref))
            edges.extend(projection_input_edges(page.path,page.values,node_values,default_context=config.default_context))
        except RequirementTargetError as exc:
            target = str(exc.target)
            errors.append(f"{page.path}: information_requirements references "
                          + (f"page_id `{target}`, which several pages use" if len(paths_by_id.get(target, ())) > 1
                             else _missing_target(root, page.path, target)))
        except ValueError as exc:
            errors.append(f"{page.path}: {exc}")
        if not body_links:
            continue
        navigation_targets = {
            e["target"] if e["source"] == page.path else e["source"]
            for e in declared + edges[first_own_edge:]
            if e["type"] in STRUCTURAL | {"related_page", "related_holon"}
            and page.path in {e["source"], e["target"]}
        }
        for occurrence in _body_occurrences(root, page.path, body, navigation_targets):
            if occurrence["type"] != "operational_prerequisite":
                edges.append(occurrence)
    return {"documents": {p.path: read_exact_page_text(root / p.path) for p in pages},
            "nodes": {p.path: p.values for p in pages}, "edges": edges,
            "errors": sorted(set(errors))}


def semantic_equal(before: Any, after: Any) -> bool:
    """Do not let bool/number coercion conceal a changed declared fact."""
    if type(before) is not type(after):return False
    if isinstance(before,dict):
        return len(before)==len(after) and all(any(semantic_equal(k,other) and semantic_equal(v,value)
            for other,value in after.items()) for k,v in before.items())
    if isinstance(before,(list,tuple)):
        return len(before)==len(after) and all(semantic_equal(a,b) for a,b in zip(before,after))
    if isinstance(before,(set,frozenset)):
        return len(before)==len(after) and all(any(semantic_equal(a,b) for b in after) for a in before)
    return before==after


def projection_input_edges(consumer: str, values: dict, nodes: dict, *, default_context: str = '') -> list[dict]:
    """Compact producer inputs include candidates excluded by a display filter.

    Selectors only inspect the already loaded wiki. They grant no read, fetch,
    execution or verification capability and store no per-page hash registry.
    """
    declarations=values.get('projection_inputs',[])
    if not isinstance(declarations,list) or len(declarations)>32:
        raise ValueError('invalid projection inputs')
    edges=[]
    for declaration in declarations:
        known={'page_types','paths','fields','contexts','path_prefix','title_fallback','path_depth','file_names',
            'exclude_names','exclude_paths','status_excludes','status_exclude_prefixes','action_state_excludes','missing_fields',
            'path_directory'}
        if (not isinstance(declaration,dict) or 'fields' not in declaration or
            ('page_types' in declaration)==('paths' in declaration) or set(declaration)-known):
            raise ValueError('invalid projection input selector')
        for key in ('page_types','fields','contexts'):
            items=declaration.get(key,[])
            if (not isinstance(items,list) or len(items)>128
                or any(not (item is None and key=='page_types') and (not isinstance(item,str)
                    or not re.fullmatch(r'[a-z][a-z0-9_-]*',item)) for item in items)
                or len(set(items))!=len(items)):
                raise ValueError('invalid projection input fields')
        if not declaration['fields']:raise ValueError('empty projection input fields')
        if 'paths' in declaration:
            refs=declaration['paths']
            if set(declaration)-{'paths','fields'} or not isinstance(refs,list) or not refs or len(refs)>128:
                raise ValueError('invalid explicit projection inputs')
            for ref in refs:
                if (not isinstance(ref,str) or not ref or urlsplit(ref).scheme or ref.startswith('/') or
                    '\\' in ref or '..' in ref.split('/') or any(ord(c)<32 for c in ref) or posixpath.normpath(ref)!=ref):
                    raise ValueError('invalid projection input path')
                if ref!=consumer:
                    edges.append(dict(source=consumer,target=ref,type='projection',direction='directed',
                        basis='frontmatter',path=consumer,field='projection_inputs',
                        consumed_fields=sorted(declaration['fields']),produced_fields=['body','collection']))
            continue
        fallback=declaration.get('title_fallback',False)
        if type(fallback) is not bool and fallback!='blank':raise ValueError('invalid projection title fallback')
        depth=declaration.get('path_depth')
        if depth is not None and (type(depth) is not int or not 1<=depth<=32):raise ValueError('invalid projection path depth')
        for key in ('file_names','exclude_names','exclude_paths','status_excludes','status_exclude_prefixes','action_state_excludes','missing_fields'):
            items=declaration.get(key,[])
            if not isinstance(items,list) or len(items)>128 or any(not isinstance(item,str) or any(ord(c)<32 for c in item) for item in items):
                raise ValueError('invalid projection selection predicate')
        prefix=declaration.get('path_prefix','')
        if not isinstance(prefix,str) or (prefix and (prefix in {'.','..'} or prefix.startswith('/') or '..' in prefix.split('/') or '\\' in prefix
            or any(ord(c)<32 for c in prefix) or posixpath.normpath(prefix)!=prefix.rstrip('/'))):
            raise ValueError('invalid projection path prefix')
        if depth is not None and not prefix:raise ValueError('projection path depth requires a prefix')
        directory=declaration.get('path_directory')
        if 'path_directory' in declaration and (not prefix or not isinstance(directory,str) or not directory
            or directory in {'.','..'} or '/' in directory or '\\' in directory
            or any(ord(c)<32 or ord(c)==127 for c in directory)):
            raise ValueError('invalid projection path directory')
        for name in declaration.get('file_names',[])+declaration.get('exclude_names',[]):
            if not name or '/' in name or '\\' in name or name in {'.','..'}:raise ValueError('invalid projection file name')
        if any(not p for p in declaration.get('status_exclude_prefixes',[])):
            raise ValueError('empty projection status prefix')
        for path,node in sorted(nodes.items()):
            if (path==consumer or (declaration['page_types'] and node.get('page_type') not in declaration['page_types'])
                or (declaration.get('contexts') and (node.get('context') or default_context) not in declaration['contexts'])
                or (prefix and not path.startswith(prefix.rstrip('/')+'/'))
                or (directory is not None and directory not in path[len(prefix.rstrip('/'))+1:].split('/')[:-1])
                or (depth is not None and len(path[len(prefix.rstrip('/'))+1:].split('/'))!=depth)
                or (declaration.get('file_names') and posixpath.basename(path) not in declaration['file_names'])
                or path in declaration.get('exclude_paths',[]) or posixpath.basename(path) in declaration.get('exclude_names',[])
                or any(field in node for field in declaration.get('missing_fields',[]))
                or str(node.get('action_state') or '').strip() in declaration.get('action_state_excludes',[])):continue
            if node.get('status'):
                from wiki_core.action_state import normalize_status_label
                status=normalize_status_label(node['status'])
                if status in declaration.get('status_excludes',[]) or any(status.startswith(p) for p in declaration.get('status_exclude_prefixes',[])):continue
            fields=set(declaration['fields']) | {'page_type'}
            if declaration.get('contexts'):fields.add('context')
            title=str(node.get('title') or '').strip() if fallback=='blank' else node.get('title')
            if fallback and 'title' in fields and not title:fields.add('body')
            edges.append(dict(source=consumer,target=path,type='projection',direction='directed',
                basis='frontmatter',path=consumer,field='projection_inputs',
                consumed_fields=sorted(fields),produced_fields=['body','collection']))
    return edges



def dependency_edges(graph: dict, *, origin: str = "current") -> tuple[list[dict], list[dict]]:
    """One occurrence-preserving normalization for audit, freshness and readers.

    Structural/context/review edges remain in the inventory. They are not
    assertions that the dependent consumes every fact on the linked page.
    Multiple relations between the same endpoints are deliberately retained.
    """
    dependencies, contextual = [], []
    for raw in graph['edges']:
        edge = {**raw, 'origin': origin}
        kind = edge['type']
        if kind in STRUCTURAL | ASSOCIATION | {'review_record'}:
            contextual.append({**edge, 'reason': 'noncurrent_information_relation'})
            continue
        a, b = edge['source'], edge['target']
        prerequisite, dependent = (b, a) if kind in REFERENCE | {'operational_prerequisite', 'projection_state', 'projection', 'historical_support'} else (a, b)
        dependencies.append({**edge, 'prerequisite': prerequisite, 'dependent': dependent,
                             'consumed_fields': edge.get('consumed_fields') or edge.get('requirement', {}).get('fields') or (['action_state'] if kind == 'projection_state' else ['*']),
                             'produced_fields': edge.get('produced_fields') or (['body', 'collection'] if kind == 'projection_state' else ['*']),
                             'temporal_use': edge.get('requirement', {}).get('temporal') or ('current' if kind == 'operational_prerequisite' else 'as_observed' if kind == 'historical_support' else 'unspecified'),
                             **({k: edge['requirement'][k] for k in ('consumed_revision','use','classification') if k in edge.get('requirement', {})})})
    return dependencies, contextual


class RequirementTargetError(ValueError):
    """A requirement names no page, or more than one; the message does not repeat it."""

    def __init__(self, target: Any) -> None:
        super().__init__('information requirement target is missing or ambiguous')
        self.target = target


def information_requirements(values: dict, resolve, *, resolve_normative=None) -> list[dict]:
    """Normalize authored current/historical consumption into the same edges.

    A requirement describes an intended use, not an exception to PR review or
    proof that the source is verified. Unknown fields/targets fail closed.
    """
    raw = values.get('information_requirements', [])
    if not isinstance(raw, list) or len(raw) > 64:
        raise ValueError('information_requirements must be a bounded list')
    result = []
    for entry in raw:
        required = {'target', 'fields', 'temporal', 'max_age_days'}
        if not isinstance(entry, dict) or not required <= set(entry) or set(entry) - (required | {'consumed_revision','use','classification','query','members_digest','selected_digest','query_policy_revision','authority_digest','authority_format','entry_folder','entry_index','source_kind'}):
            raise ValueError('information requirement needs target, fields, temporal, max_age_days')
        if (not isinstance(entry['target'], str) or not isinstance(entry['fields'], list)
                or not entry['fields'] or len(entry['fields']) > 32
                or any(not isinstance(f, str) or not (f == '*' or re.fullmatch(r'[a-z][a-z0-9_]*|field:[a-z][a-z0-9_]*|section:[a-zA-Z][a-zA-Z0-9_.:-]*', f)) for f in entry['fields'])
                or len(set(entry['fields'])) != len(entry['fields'])
                or entry['temporal'] not in {'current', 'historical'}
                or type(entry['max_age_days']) is not int or not 0 <= entry['max_age_days'] <= 3650):
            raise ValueError('invalid information requirement selector or temporal use')
        if ('consumed_revision' in entry and (not isinstance(entry['consumed_revision'], str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', entry['consumed_revision']))):
            raise ValueError('consumed_revision must be a fixed commit SHA')
        if any(k in entry and (not isinstance(entry[k], str) or not entry[k].strip()) for k in ('use','classification')):
            raise ValueError('invalid information use or classification')
        dynamic = {'query','members_digest','selected_digest','query_policy_revision','authority_digest'} & set(entry)
        if ('authority_format' in entry or 'entry_folder' in entry or 'entry_index' in entry) and (
                entry.get('authority_format') != 'folder' or not (dynamic or entry.get('source_kind') == 'mandatory') or
                not isinstance(entry.get('entry_folder'), str) or not isinstance(entry.get('entry_index'), str)):
            raise ValueError('authority format requires a folder receipt')
        if 'authority_format' in entry:
            from wiki_core.context_policy import safe_path
            safe_path(entry['entry_folder'], allow_root=True)
            safe_path(entry['entry_index'])
        if 'source_kind' in entry and (entry['source_kind'] != 'mandatory' or entry.get('use') != 'normative' or entry['fields'] != ['*'] or entry['temporal'] != 'current' or 'consumed_revision' not in entry or dynamic):
            raise ValueError('normative requirement needs current whole pinned input')
        if dynamic:
            from wiki_core.context_selection import normalize_query, requirement_query
            if dynamic != {'query','members_digest','selected_digest','query_policy_revision','authority_digest'} or not {'consumed_revision','use','classification'} <= set(entry) or entry['fields'] != ['*']:
                raise ValueError('query requirement needs pinned collection contract and digests')
            if any(not isinstance(entry[k],str) or not re.fullmatch(r'[0-9a-f]{64}',entry[k]) for k in ('members_digest','selected_digest')):
                raise ValueError('invalid query requirement digest')
            if not isinstance(entry['query_policy_revision'],str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',entry['query_policy_revision']) or not isinstance(entry['authority_digest'],str) or not re.fullmatch(r'[0-9a-f]{64}',entry['authority_digest']):
                raise ValueError('query authority proof required')
            normalized = normalize_query(requirement_query(entry))
            entry = {**entry, 'query': normalized['query']}
        resolver = resolve_normative if entry.get('source_kind') == 'mandatory' and resolve_normative else resolve
        targets = resolver(entry['target'])
        if len(targets) != 1:
            raise RequirementTargetError(entry['target'])
        result.append({**entry, 'target': targets[0]})
    return result


def operational_consumption_edges(root: Path, path: str, values: dict, body: str, resolve, *, resolve_normative=None) -> list[dict]:
    """The same operational declarations feed readers, agents and admission."""
    edges = [dict(source=path, target=r['target'], type='operational_prerequisite',
                  direction='directed', basis='frontmatter', path=path,
                  field='information_requirements', requirement=r)
             for r in information_requirements(values, resolve, resolve_normative=resolve_normative)]
    edges.extend(_body_occurrences(root, path, body, set(), role='operational_prerequisite'))
    return edges
