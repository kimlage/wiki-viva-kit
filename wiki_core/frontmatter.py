"""Canonical frontmatter parsing for the wiki toolkit.

For most of the kit's history there were FOUR divergent frontmatter parsers and
FIVE near-identical ``_list_values`` helpers, each with subtle differences. This
module is the single source of truth. The differences that were merged here:

Parsers (previously hand-rolled or ad-hoc ``yaml.safe_load`` wrappers):
  * ``graph.page_graph.parse_frontmatter`` -- hand-rolled, flattened every value
    to a string or a ``list[str]``; returned ``{}`` on a missing/unterminated
    block; wrapped every consumer read in ``str(...)``.
  * ``consolidate._read_frontmatter`` -- ``yaml.safe_load`` over the block;
    returned ``{}`` on error or non-mapping payload.
  * ``migration.split_frontmatter`` -- ``yaml.safe_load`` but distinguished
    "no frontmatter at all" (``None``) from "empty frontmatter" (``{}``) so the
    legacy-migration inventory can tell which pages still need a block.
  * ``scripts/wiki_audit.parse_frontmatter`` -- hand-rolled, memoized, returned a
    ``(values, errors)`` tuple and enforced ``REQUIRED_KEYS``; its string-only
    flattening is LOAD-BEARING for the page-type shape gate (e.g.
    ``stale_after_days: 7`` must stay the string ``"7"`` so a ``string`` field
    type validates -- ``yaml`` would coerce it to ``int`` and break the gate).
  * ``scripts/wiki_audit.parse_yaml_frontmatter`` -- ``yaml.safe_load`` used only
    where nested maps matter (``affected_pages.must_update``,
    ``impact_closure``).

Two strategies survive because they are genuinely different and both needed:

  * :func:`parse_frontmatter` -- ``yaml.safe_load`` based. Returns a real Python
    mapping, so nested maps (``affected_pages.must_update``) and typed scalars
    are preserved. Use this whenever you need structure or types.
  * :func:`parse_frontmatter_flat` -- the hand-rolled flattening parser. Every
    scalar becomes a ``str`` and every ``- item`` block becomes a ``list[str]``.
    Use this for the link graph and the audit shape gate, which depend on the
    "everything is a string" contract.

``list_values`` differences that were merged (the five copies):
  * ``graph.page_graph._list_values`` returned a ``tuple`` and stripped items.
  * ``closure``/``quality``/``source_config._list_values`` returned a ``list``
    and stripped items.
  * ``page_types.list_values`` returned a ``list``, did NOT strip, and filtered
    on truthiness *after* ``str(item)`` (so whitespace-only survived).
  * ``scripts/wiki_audit.list_values`` took ``(values, key)`` (not a value),
    returned the raw list items unstripped, and dropped ``tuple`` support.

The canonical :func:`list_values` returns a ``list[str]``, strips each item, and
drops empties -- the behaviour the overwhelming majority of call sites relied on.
Call sites that needed a ``tuple`` wrap the result; ``page_types`` keeps its own
non-stripping helper for the shape validator (documented at that call site).

``yaml.safe_load`` is the reference for every value and error above. When PyYAML
was built with libyaml, headers that both readers are known to read alike go
through that faster reader (see ``_safe_load``).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from wiki_core.page_reads import read_page_text

__all__ = [
    "FRONTMATTER_RE",
    "FrontmatterProblem",
    "frontmatter_parsing_cache",
    "frontmatter_problem",
    "list_values",
    "parse_frontmatter",
    "parse_frontmatter_flat",
    "parse_yaml_block",
    "split_frontmatter",
    "unquote",
    "yaml_problem",
]

# Matches a leading YAML fence with either LF or CRLF line endings. Snapshot
# compilation reads canonical bytes to hash them, so Windows-authored CRLF must
# parse without normalizing those bytes first.
FRONTMATTER_RE = re.compile(r"\A---(?:\r\n|\n|\r)(.*?)(?:\r\n|\n|\r)---(?:(?:\r\n|\n|\r))?", re.DOTALL)

# Only cache pure YAML parsing during one compilation. File reads and Markdown
# bodies remain current, and no parsed mutable value is shared with a caller.
_MAX_PARSE_CACHE_BYTES = 8 * 1024 * 1024
_MAX_PARSE_CACHE_BLOCK_BYTES = 64 * 1024
_MAX_PARSE_CACHE_ENTRIES = 2048


@dataclass
class _ParseCache:
    values: dict[str, dict[str, Any]] = field(default_factory=dict)
    bytes: int = 0
    # The flat reading of whole texts, by digest of the text.
    flat: dict[bytes, _FlatHeader] = field(default_factory=dict)


_parse_cache: ContextVar[_ParseCache | None] = ContextVar("frontmatter_parse_cache", default=None)


@contextmanager
def frontmatter_parsing_cache() -> Iterator[None]:
    """Reuse the reading of identical headers only within this call's execution context.

    Keys are current contents, never file paths or stat timestamps.
    Nested scopes share the same bounded cache. Leaving the outer scope,
    including on failure, discards it; separate threads have separate caches.
    """
    if _parse_cache.get() is not None:
        yield
        return
    token = _parse_cache.set(_ParseCache())
    try:
        yield
    finally:
        _parse_cache.reset(token)


# What libyaml reads differently from PyYAML's own scanner, or might: tags, tabs,
# characters outside plain printable text, a comment joined to a block scalar
# header, directives, and block nesting deep enough to exhaust a recursive reader.
_REFERENCE_READER_ONLY_RE = re.compile(
    "[^\n\r -~\u00a0-\u2027\u202a-\ud7ff\ue000-\ufefe\uff00-\ufffd\U00010000-\U0010ffff]"
    r"|!|[|>][-+0-9]*#|(?:\A|[\r\n])(?:%|[ ?:-]{65})"
)
_MAX_FAST_FLOW_COLLECTIONS = 64


def _readers_agree(text: str) -> bool:
    """Whether libyaml is known to give ``text`` the reference value, if any."""
    collections = text.count("[") + text.count("{")
    if collections > _MAX_FAST_FLOW_COLLECTIONS or (collections and "?" in text):
        return False
    return _REFERENCE_READER_ONLY_RE.search(text) is None


def _safe_load(text: str) -> Any:
    """``yaml.safe_load``, several times faster for ordinary headers.

    The audit of a large wiki spent more time in the pure Python scanner than in
    any of its checks. The reference reader still reads every text on which the
    two may differ, and reports every error, so no value, exception or message
    depends on how PyYAML was built.
    """
    loader = getattr(yaml, "CSafeLoader", None)
    if loader is not None and _readers_agree(text):
        try:
            return yaml.load(text, Loader=loader)
        except Exception:
            pass  # The reference reader decides, and reports, every error.
    return yaml.safe_load(text)


def parse_yaml_block(block: str) -> Any:
    """``yaml.safe_load`` of a page header, once per text in a parsing scope."""
    cache = _parse_cache.get()
    if cache is not None and block in cache.values:
        return deepcopy(cache.values[block])
    data = _safe_load(block)
    if cache is not None and isinstance(data, dict):
        size = len(block.encode("utf-8"))
        if (
            size <= _MAX_PARSE_CACHE_BLOCK_BYTES
            and cache.bytes + size <= _MAX_PARSE_CACHE_BYTES
            and len(cache.values) < _MAX_PARSE_CACHE_ENTRIES
        ):
            cache.values[block] = deepcopy(data)
            cache.bytes += size
    return data


def _read_text(source: str | Path) -> str:
    if isinstance(source, Path):
        return read_page_text(source, errors="replace")
    return source


def unquote(value: str) -> str:
    """Strip a single matching pair of surrounding quotes.

    ``visibility: "public_candidate"`` must parse to ``public_candidate`` (without
    the quotes) or a public page escapes the PII block (wiki_audit finding 15).
    """
    if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
        # Preserve the flat string contract, while decoding YAML quoting used
        # by canonical page writers (escaped quotes and doubled apostrophes).
        try:
            decoded = _safe_load(value)
        except yaml.YAMLError:
            decoded = None
        return decoded if isinstance(decoded, str) else value[1:-1]
    return value


def list_values(value: Any) -> list[str]:
    """Canonical normalization of a frontmatter value into a ``list[str]``.

    Unifies the five historical ``_list_values`` helpers. Handles:
      * ``None`` -> ``[]``
      * a ``list`` or ``tuple`` -> each item ``str``-cast, stripped, empties dropped
      * a ``str`` -> ``[]`` when blank or the literal ``"[]"``; otherwise a single
        stripped element (NOT split on commas -- CSV splitting lives in
        ``config._parse_contexts``, which has stricter validation)
      * any other scalar -> a single stripped ``str`` element
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or stripped == "[]":
            return []
        return [stripped]
    text = str(value).strip()
    return [text] if text else []


def parse_frontmatter(source: str | Path) -> tuple[dict[str, Any], str]:
    """Parse a leading YAML frontmatter block with ``yaml.safe_load``.

    Accepts a file path or raw text. Returns ``(values, body)`` where ``values``
    is the parsed mapping (``{}`` when there is no block or the payload is not a
    mapping) and ``body`` is the remaining Markdown after the block.

    Nested maps and typed scalars are preserved (e.g. ``affected_pages`` stays a
    ``dict``; ``stale_after_days: 7`` stays the int ``7``). Use
    :func:`parse_frontmatter_flat` when you need string-flattened values.
    """
    text = _read_text(source)
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        data = parse_yaml_block(match.group(1))
    except yaml.YAMLError:
        return {}, text[match.end():]
    values = data if isinstance(data, dict) else {}
    return values, text[match.end():]


@dataclass(frozen=True)
class FrontmatterProblem:
    """Why a header cannot be read, and the line of the file where reading stopped."""

    line: int
    reason: str


# A template carries ``{{owner_id}}`` where a page will have a value.
_PLACEHOLDER_RE = re.compile(r"\{\{[^{}\r\n]*\}\}")
_LINE_BREAK_RE = re.compile(r"\r\n|\r|\n")
# A first ``---`` that no reader takes for the start of a header, because of what
# is around it, which is hard to see in an editor.
_MISPLACED_OPENING_RE = re.compile(r"\A[\s\ufeff]*---[^\S\r\n]*(?=[\r\n]|\Z)")
_QUOTED_RE = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*\"""")
# What the reader quotes from its own grammar: one character or the name of a token.
_READER_WORD_RE = re.compile(r"""["'](?:|[^\\]|\\(?:x..|u.{4}|U.{8}|.)|<[a-z ]+>)["']""")


def frontmatter_problem(source: str | Path, *, template: bool = False) -> FrontmatterProblem | None:
    """Say why the header of a page cannot be read; ``None`` when it can.

    :func:`parse_frontmatter` answers ``{}`` for a header that is not valid YAML,
    so the page loses its identity and its relations without a word. The reason
    here is the one of ``yaml.safe_load``, without any text it quotes from the
    page. A page without a header has no problem to report. With ``template``, a
    ``{{placeholder}}`` stands for the value that a page will have.
    """
    text = _read_text(source)
    match = FRONTMATTER_RE.match(text)
    if not match:
        lines = _LINE_BREAK_RE.split(text)
        if lines[0] == "---":
            return None if "---" in lines[1:] else FrontmatterProblem(1, "the block opened by --- is never closed")
        opening = _MISPLACED_OPENING_RE.match(text)
        if opening:
            return FrontmatterProblem(
                len(_LINE_BREAK_RE.findall(opening.group())) + 1,
                "the opening --- must be the whole first line, without a space, a blank line "
                "or an invisible byte order mark around it")
        return None
    if match.group().endswith("---") and match.end() < len(text):
        # The other reader does not stop there: it finds no header, or takes the body for one.
        return FrontmatterProblem(
            len(_LINE_BREAK_RE.findall(match.group())) + 1,
            "the closing --- must be a whole line, without a space or any other text after it")
    block = match.group(1)
    if template:
        block = _PLACEHOLDER_RE.sub(lambda found: "x" * len(found.group()), block)

    return _block_problem(block, lambda offset: len(_LINE_BREAK_RE.findall(text, 0, match.start(1) + offset)) + 1)


def yaml_problem(text: str) -> FrontmatterProblem | None:
    """:func:`frontmatter_problem` for a file that is only YAML, such as the configuration of the wiki."""
    block = text.rstrip("\r\n")  # What never closes is told at the last line, not after it.
    return _block_problem(block, lambda offset: len(_LINE_BREAK_RE.findall(text, 0, offset)) + 1)


def _block_problem(block: str, line_at: Callable[[int], int]) -> FrontmatterProblem | None:
    """Why ``block`` is not a list of fields; ``line_at`` is the line of the file that has one of its characters."""
    try:
        data = parse_yaml_block(block)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        reasons = [_reader_words(exc.problem or "")]
        if exc.context:
            opened = f" (line {line_at(exc.context_mark.index)})" if exc.context_mark else ""
            reasons.insert(0, _reader_words(exc.context) + opened)
        return FrontmatterProblem(line_at(mark.index if mark else 0), ": ".join(filter(None, reasons)))
    except yaml.reader.ReaderError as exc:
        return FrontmatterProblem(line_at(exc.position), "a character that YAML does not allow")
    except RecursionError:
        return FrontmatterProblem(line_at(0), "values nested too deeply to be read")
    except Exception:
        # The constructors of dates and numbers raise their own errors, which
        # may quote the value.
        return FrontmatterProblem(line_at(_unfit_value_offset(block)),
                                  "a value does not fit its type, such as a date that does not exist")
    if data is not None and not isinstance(data, dict):
        return FrontmatterProblem(line_at(0), "expected `field: value` lines")
    return None


def _reader_words(message: str) -> str:
    """A message of the YAML reader without the names it quotes from the text."""
    return _QUOTED_RE.sub(
        lambda found: found.group() if _READER_WORD_RE.fullmatch(found.group()) else "'...'", message)


def _unfit_value_offset(block: str) -> int:
    """Where the first scalar that its own type refuses starts."""
    loader = yaml.SafeLoader(block)
    pending = [loader.get_single_node()]
    seen: set[int] = set()
    while pending:
        node = pending.pop()
        if node is None or id(node) in seen:
            continue  # YAML aliases can share nodes or form a cycle.
        seen.add(id(node))
        if isinstance(node, yaml.MappingNode):
            pending.extend(part for pair in reversed(node.value) for part in reversed(pair))
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(reversed(node.value))
        else:
            try:
                loader.construct_object(node)
            except Exception:
                return node.start_mark.index
    return 0


def split_frontmatter(source: str | Path) -> tuple[dict[str, Any] | None, str]:
    """Like :func:`parse_frontmatter` but distinguishes "no block" from "empty".

    Returns ``(None, body)`` when there is no frontmatter block at all (the legacy
    page-migration inventory uses ``None`` to flag pages that still need one), and
    ``({}, body)`` for an empty-but-present block. A non-mapping payload (rare,
    malformed) also yields ``{}``.
    """
    text = _read_text(source)
    match = FRONTMATTER_RE.match(text)
    if not match:
        return None, text
    data = _safe_load(match.group(1)) or {}
    values = data if isinstance(data, dict) else {}
    return values, text[match.end():]


def parse_frontmatter_flat(source: str | Path) -> dict[str, Any]:
    """Hand-rolled frontmatter parse that flattens every value to a string.

    This is the historical ``graph.page_graph.parse_frontmatter`` /
    ``scripts/wiki_audit.parse_frontmatter`` body loop, made canonical. Scalars
    become ``str``; ``- item`` blocks become ``list[str]``; ``key:`` with no value
    and ``key: []`` both become ``[]``. Returns ``{}`` when the block is missing or
    unterminated.

    The link graph and the page-type shape gate depend on this "everything is a
    string" contract (``yaml`` would coerce ``stale_after_days: 7`` to an int and
    break a ``string`` field-type check), so it must not be swapped for
    :func:`parse_frontmatter`.
    """
    values, _errors = parse_frontmatter_flat_with_errors(source, required_keys=())
    return values


def _multiline_scalar_continuations(lines: list[str]) -> set[int]:
    """Locate scalar content, without changing the flat parser's string values.

    YAML owns scalar boundaries, including anchors, tags, flow and plain folds.
    Compose nodes only: no constructors, typed flat values or source mutation.
    """
    try:
        root = yaml.compose("\n".join(lines), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except yaml.YAMLError:
        return set()  # Preserve structural errors; never repair malformed YAML.
    continuations: set[int] = set()
    seen: set[int] = set()
    pending = [root] if root is not None else []
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue  # YAML aliases can share nodes or form a cycle.
        seen.add(id(node))
        if isinstance(node, yaml.ScalarNode):
            end = node.end_mark.line + bool(node.end_mark.column)
            continuations.update(range(node.start_mark.line + 1, end))
        elif isinstance(node, yaml.MappingNode):
            pending.extend(part for pair in node.value for part in pair)
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
    return continuations


def parse_frontmatter_flat_with_errors(
    source: str | Path, *, required_keys: frozenset[str] | set[str] | tuple[str, ...] = ()
) -> tuple[dict[str, Any], list[str]]:
    """Flat parse that also reports structural errors (the audit gate contract).

    Returns ``(values, errors)``. ``errors`` carries the audit messages
    (``missing frontmatter block``, ``unterminated frontmatter block``,
    ``invalid frontmatter line: ...`` and, when ``required_keys`` is given,
    ``missing keys: ...``). When ``required_keys`` is empty the error list only
    reports structural problems, which is what the non-audit callers ignore.
    """
    values, errors, complete = _flat_header(_read_text(source))
    missing = sorted(set(required_keys) - values.keys()) if complete else ()
    if missing:
        errors.append("missing keys: " + ", ".join(missing))
    return values, errors


_FlatHeader = tuple[dict[str, Any], list[str], bool]


def _flat_header(text: str) -> _FlatHeader:
    """The flat values and the structural errors, read once per text in a parsing scope."""
    cache = _parse_cache.get()
    if cache is None:
        return _parse_flat_header(text)
    key = hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).digest()
    if key not in cache.flat:
        parsed = _parse_flat_header(text)
        if len(cache.flat) >= _MAX_PARSE_CACHE_ENTRIES:
            return parsed
        cache.flat[key] = parsed
    values, errors, complete = cache.flat[key]
    # A list is the only mutable value of the flat contract.
    values = {name: list(value) if isinstance(value, list) else value for name, value in values.items()}
    return values, list(errors), complete


_QUOTED_BEFORE_COMMENT_RE = re.compile(r'''("(?:[^"\\]|\\.)*"|'(?:[^']|'')*')[ \t]+#.*''')


def _flat_scalar(value: str) -> str:
    """The text of a value without the YAML comment after it, and without its quotes.

    As with the quotes, ``visibility: public_candidate # why`` has to read as
    ``public_candidate``, or a public page escapes the PII block.
    """
    value = value.strip()
    if quoted := _QUOTED_BEFORE_COMMENT_RE.fullmatch(value):
        value = quoted[1]
    elif re.fullmatch(r"\[\][ \t]+#.*", value):
        value = "[]"
    elif value[:1] not in tuple("\"'[{&!"):  # There a number sign may be inside quotes.
        value = re.split(r"(?:^|[ \t])#", value, maxsplit=1)[0].rstrip()
    return unquote(value)


def _parse_flat_header(text: str) -> _FlatHeader:
    """The values, the structural errors, and whether the header has its two fences."""
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return {}, ["missing frontmatter block"], False
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return {}, ["unterminated frontmatter block"], False

    values: dict[str, Any] = {}
    errors: list[str] = []
    current_key: str | None = None
    header = lines[1:end]
    continuations = _multiline_scalar_continuations(header)
    for index, raw in enumerate(header):
        if index in continuations:
            continue
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # YAML permits block-sequence entries at the same indentation as their
        # mapping key (the style emitted by ``yaml.safe_dump``):
        #
        #   source_refs:
        #   - source-a
        #
        # Keep the flat parser's string contract while accepting both valid
        # YAML spellings so generated fixtures and hand-authored pages agree.
        if stripped.startswith("- ") and current_key:
            current = values.setdefault(current_key, [])
            if isinstance(current, list):
                current.append(_flat_scalar(stripped[2:]))
            continue
        if ":" not in raw:
            errors.append(f"invalid frontmatter line: {raw}")
            current_key = None
            continue
        key, value = raw.split(":", 1)
        current_key = key.strip()
        value = _flat_scalar(value)
        if value == "[]":
            values[current_key] = []
        elif value:
            values[current_key] = value
        else:
            values[current_key] = []
    return values, errors, True
