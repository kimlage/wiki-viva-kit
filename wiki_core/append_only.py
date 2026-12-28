"""What was already written in the pages that only grow.

The log of the wiki and the ingestion events say what was true on their day, and
nobody rewrites them. What they cite may go away later, and that is no mistake of
the entry: it is counted and told apart, and it is not an error. What a change
writes there itself is judged as in any other page, and so is every other page.

Use that asked for it: to delete a script that the log cited, whoever kept a wiki
had to rewrite the old entry, which the kit forbids, or to keep the dead file.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from difflib import SequenceMatcher
from itertools import accumulate
from pathlib import Path
from typing import Any, NamedTuple

from wiki_core.check_messages import read_message
from wiki_core.events import CANONICAL_INGESTION_EVENT_PAGE_TYPE, is_ingestion_event_page
from wiki_core.frontmatter import list_values, parse_frontmatter
from wiki_core.information_relations import _body_occurrences, _path_from_link
from wiki_core.page_reads import read_page_text, with_plain_line_ends
from wiki_core.paths import WikiPaths

APPEND_ONLY_PAGE_TYPES = frozenset({CANONICAL_INGESTION_EVENT_PAGE_TYPE, "system_log"})
# The problems, by the code of ``check_messages``, that a page gets when a file appears or goes away
# somewhere else. In an old entry, the only way out of them would be to rewrite it.
OF_THE_FILES = frozenset({"link_broken", "path_not_link", "reference_missing"})
# The links that make a page depend on what the other one says today. The roles that a page declares
# for a use of today, such as ``operational_prerequisite``, are not here: they are no record.
CITATIONS = frozenset({"markdown_link", "historical_support"})


class Citation(NamedTuple):
    """What an entry of an append-only page cites, by the path from the root of the wiki."""

    path: str
    line: int  # 0 in the header, where ``field`` says the place.
    field: str
    cites: str


def is_append_only(path: Path, values: Mapping[str, Any], paths: WikiPaths, *, header: bool = False) -> bool:
    """Whether a page of the memory is the log, another page of its type or an ingestion event.

    The list of the events in their folder is navigation, and stays an ordinary
    page. With ``header``, whether the header is a part of the record too: the one
    of an event is, and a log keeps its parent and its related pages up to date.
    """
    if not path.is_relative_to(paths.memory_root):
        return False  # A template has the type of the pages that are made from it.
    page_type = str(values.get("page_type") or "")
    if page_type == CANONICAL_INGESTION_EVENT_PAGE_TYPE or (
            path.is_relative_to(paths.ingest_events_dir) and is_ingestion_event_page(path, dict(values))):
        return True
    return not header and (path == paths.log_page or page_type in APPEND_ONLY_PAGE_TYPES)


def is_past_record(path: Path, values: Mapping[str, Any], paths: WikiPaths) -> bool:
    """Whether a page only says what was true on its day, so that no date of review applies to it.

    An ingestion event is one, and so is a log other than the one where the wiki writes
    today. Whoever read them again could change nothing there. The log of today has a
    header that is kept up to date, and is reviewed as any other page.
    """
    return path != paths.log_page and is_append_only(path, values, paths)


def lines_of(text: str, *, with_ends: bool = False) -> list[str]:
    """The lines of a page, in every comparison and in every number of a line that is told.

    The audit and the graph of the links split the text here, so an entry is old
    for both or for none. The line ends of another system do not change them.
    """
    return text.splitlines(keepends=with_ends)


def _line_of_a_link(text: str) -> Callable[[Mapping[str, Any]], int]:
    """What gives the number, in ``lines_of``, of the line of a link that the graph found in this page.

    The graph counts only the ends that Markdown knows, from the start of the
    body, and ``lines_of`` also ends a line at a few rare characters. Of a link
    whose address is in another line, it only knows where its text begins.
    """
    body = parse_frontmatter(text)[1]
    header = len(text) - len(body)
    starts = list(accumulate(map(len, lines_of(text, with_ends=True)), initial=0))
    of_the_body = [0, *(end.end() for end in re.finditer("\n", body))]

    def line(edge: Mapping[str, Any]) -> int:
        offset = edge["body_offset"]
        if isinstance(offset, str):
            offset = of_the_body[edge["body_line"] - 1]
        return bisect_right(starts, header + offset)

    return line


def new_lines(before: Sequence[str], now: Sequence[str]) -> frozenset[int]:
    """The numbers of the lines of ``now``, from 1, that ``before`` does not have.

    A line that only changed its place is not new. When there are more equal lines
    than before, the comparison of the two texts says which ones were added.
    """
    count = Counter(before)
    count.subtract(now)
    more = {line for line in now if count[line] < 0}
    if not more:
        return frozenset()
    # A record grows at one end, so what is equal at the two ends is almost all of it.
    shortest = min(len(before), len(now))
    start = next((at for at in range(shortest) if before[at] != now[at]), shortest)
    end = next((at for at in range(shortest - start) if before[-1 - at] != now[-1 - at]), shortest - start)
    middle = SequenceMatcher(None, before[start:len(before) - end], now[start:len(now) - end])
    old = {start + at for block in middle.get_matching_blocks() for at in range(block.b, block.b + block.size)}
    return frozenset(at + 1 for at in range(start, len(now) - end) if now[at] in more and at not in old)


def citations_of_records(messages: Iterable[str], paths: WikiPaths) -> dict[str, Citation]:
    """The messages that say that an append-only page does not match the files, and what each one is about."""
    headers: dict[str, Mapping[str, Any] | None] = {}
    found: dict[str, Citation] = {}
    for message in messages:
        rel, line, rule, groups = read_message(message)
        if rule is None or rule.code not in OF_THE_FILES:
            continue
        page = paths.root / rel
        if rel not in headers:
            headers[rel] = parse_frontmatter(read_page_text(page, errors="replace"))[0] if page.is_file() else None
        if headers[rel] is not None and is_append_only(page, headers[rel], paths, header=line is None):
            cites = groups["target"]
            if rule.code == "link_broken":
                cites = _path_from_link(paths.root, rel, cites.strip("<>").rstrip("/")) or cites
            found[message] = Citation(rel, line or 0, groups.get("field", ""), cites)
    return found


def already_there(found: Iterable[Citation], before: str | None, now: str, paths: WikiPaths) -> set[Citation]:
    """Which citations of one page are of what it already said ``before``, where the change began."""
    if before is None:
        return set()
    values = parse_frontmatter(before)[0]
    new = new_lines(lines_of(before), lines_of(now))

    def declared(field: str) -> set[str]:
        # A message names ``source_refs`` also for what the page wrote in ``source_ref``.
        return {" ".join(value.split()) for name in (field, field.removesuffix("s"))
                for value in list_values(values.get(name))}

    return {citation for citation in found
            if is_append_only(paths.root / citation.path, values, paths, header=not citation.line)
            and (citation.line not in new if citation.line else citation.cites in declared(citation.field))}


def reference_citations(paths: WikiPaths, rel: str, text: str) -> list[Citation]:
    """Links of records whose destination is defined on a separate line."""
    text = with_plain_line_ends(text)
    values, body = parse_frontmatter(text)
    if not is_append_only(paths.root / rel, values, paths):
        return []
    line_of = _line_of_a_link(text)
    return [Citation(rel, line_of(edge), "", edge["target"])
            for edge in _body_occurrences(paths.root, rel, body, set())
            if isinstance(edge["body_offset"], str) and edge["type"] in CITATIONS]


def leave_old_citations(current: dict[str, Any], base: dict[str, Any], paths: WikiPaths) -> list[Citation]:
    """Take a link of an old entry for what ``review_record`` declares, in the two graphs of an impact report.

    The entry says what was seen on its day. It does not use what the other page
    says today, so neither a change nor the end of that page asks anything of it,
    and nobody has to go back to the entry to write that label.
    """
    records = {path for path, values in base["nodes"].items() if is_append_only(paths.root / path, values, paths)}

    def links(graph: dict[str, Any]) -> list[dict[str, Any]]:
        return [edge for edge in graph["edges"] if edge["path"] in records and edge.get("basis") == "markdown_body"]

    def defined_elsewhere(edges: list[dict[str, Any]]) -> Counter[tuple[str, str]]:
        """Links whose address is in another line, which the line of the link does not tell."""
        return Counter((edge["path"], edge["target"]) for edge in edges if isinstance(edge["body_offset"], str))

    of_the_base, of_today = links(base), links(current)
    before, now = defined_elsewhere(of_the_base), defined_elsewhere(of_today)
    in_the_page: dict[str, tuple[Callable[[Mapping[str, Any]], int], frozenset[int]]] = {}
    old: list[Citation] = []
    for edge in of_today:
        path = edge["path"]
        if edge["type"] not in CITATIONS or not is_append_only(paths.root / path, current["nodes"][path], paths):
            continue
        if path not in in_the_page:
            text = with_plain_line_ends(current["documents"][path])  # As the graph read it.
            in_the_page[path] = _line_of_a_link(text), new_lines(lines_of(base["documents"][path]), lines_of(text))
        line_of, new = in_the_page[path]
        line, key = line_of(edge), (path, edge["target"])
        if now[key] > before[key] if isinstance(edge["body_offset"], str) else line in new:
            continue
        old.append(Citation(path, line, "", edge["target"]))
        edge.update(type="review_record", classification="old_entry")
    for edge in of_the_base:
        if edge["type"] in CITATIONS:
            edge.update(type="review_record", classification="old_entry")
    return old
