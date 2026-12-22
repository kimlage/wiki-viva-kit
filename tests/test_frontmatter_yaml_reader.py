"""The faster YAML reader may change how long a header takes, never its value.

The audit of a large wiki spent most of its YAML time in PyYAML's pure Python
scanner. libyaml reads the same headers several times faster, but it is not
the same reader: these synthetic cases, and every header the kit ships, are
compared with ``yaml.safe_load``, which stays the reference.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

import wiki_core.frontmatter as frontmatter
from wiki_core.traversal import wiki_markdown_files

ROOT = Path(__file__).resolve().parents[1]
needs_libyaml = pytest.mark.skipif(not hasattr(yaml, "CSafeLoader"), reason="PyYAML built without libyaml")


def outcome(read, text: str) -> tuple[str, str]:
    """A value with its types and order, or the exact error."""
    try:
        return "value", repr(read(text))
    except Exception as exc:
        return type(exc).__name__, str(exc)


def assert_same(text: str) -> None:
    assert outcome(frontmatter._safe_load, text) == outcome(yaml.safe_load, text)


@pytest.fixture
def fast_reads(monkeypatch):
    """Texts handed to libyaml instead of the reference reader."""
    texts: list[str] = []

    class Counted(yaml.CSafeLoader):
        def __init__(self, stream):
            texts.append(stream)
            super().__init__(stream)

    monkeypatch.setattr(yaml, "CSafeLoader", Counted)
    return texts


ORDINARY = {
    "scalars": "a: 7\nb: 1.50\nc: true\nd: no\ne: ~\nf:\ng: 0x1F\nh: 017\ni: 1_000\nj: 1:30\nk: .inf\nl: 1e3\n",
    "dates": "day: 2026-02-28\nmoment: 2026-02-28 10:11:12.5 +5:30\nquoted: '2026-02-28'\n",
    "nested": "affected:\n  must_update:\n  - one\n  - page: two\n    fields: [title, status]\n  none: {}\n",
    "quotes": "a: 'it''s'\nb: \"tab\\t \\x41 \\u00e9 \\U0001F600\"\nc: \"folded\n  text\"\nd: 'folded\n\n  text'\n",
    "blocks": "a: |\n  one\n   two\n\nb: >-\n  folded\n  text\n\n  more\nc: |2+\n   kept\n\n",
    "aliases": "a: &x [1, 2]\nb: *x\nc: &m {k: v}\nd: {<<: *m, j: w}\n",
    "loop": "a: &loop\n  self: *loop\n",
    "comments": "# first\na: b # comment\nc: d#not\ne: 'f # kept' # comment\n",
    "colons": "url: https://example.invalid/a?b=c#d\ntime: 10:30\nwindows: C:\\folder\nspaced : value\n",
    "repeated key": "a: 1\na: 2\n",
    "explicit key": "? a\n: value\n? b c\n",
    "unicode": "título: ação — “citação” \U0001F600\nespaço\u00a0rígido: a\u00a0b\n",
    "windows lines": "a: b\r\nc:\r\n- d\r\ne: |\r\n  text\r\n",
    "old mac lines": "a: b\rc: d\r",
    "not a mapping": "- a\n- b\n",
    "plain text": "just words",
    "empty": "",
    "two documents": "a: b\n...\n",
}

# libyaml reads some of these in another way, or accepts what the reference
# rejects. The others are left to the reference as a precaution.
REFERENCE_ONLY = {
    "comment joined to a literal block": "a: |#note\n  text\n",
    "comment joined to a folded block": "a: >-#note\n  text\n",
    "tab before a value": "a:\t- b\n",
    "tab inside a flow list": "a: [b,\tc]\n",
    "local tag": "a: !local b\n",
    "tag without a value": "a: !\n",
    "typed tag": "a: !!str 7\n",
    "unsafe tag": "a: !!python/object/apply:os.system [synthetic]\n",
    "tag joined to a comma": "a: [!!str, b]\n",
    "question mark in a flow list": "a: [b?c]\n",
    "address in a flow list": "a: [https://example.invalid/?q=1]\n",
    "question mark in a flow map": "{a?b: c}\n",
    "directive": "%YAML 1.1\n",
    "next line character": "a: b\x85c: d\n",
    "line separator": "a: b\u2028c: d\n",
    "paragraph separator": "a: 'b\u2029c'\n",
    "byte order mark": "\ufeffa: b\n",
    "control character": "a: b\x07\n",
    "lone surrogate": "a: \ud800\n",
    "deep compact list": "- " * 70 + "a",
    "deep flow list": "[" * 70 + "]" * 70,
}

INVALID = {
    "unclosed list": "a: [b\n",
    "unclosed quote": "a: 'b\n",
    "colon in a plain value": "a: b: c\n",
    "bad indentation": "a:\n  b: c\n d: e\n",
    "unknown alias": "a: *missing\n",
    "impossible date": "a: 2026-02-30\n",
    "bad escape": 'a: "\\q"\n',
    "unhashable key": "? [a, b]\n: value\n",
    "reserved character": "a: @b\n",
    "key too long": "k" * 1025 + ": v\n",
}


@pytest.mark.parametrize("text", [*ORDINARY.values(), *REFERENCE_ONLY.values(), *INVALID.values()],
                         ids=[*ORDINARY, *REFERENCE_ONLY, *INVALID])
def test_hard_cases_equal_the_reference_reader(text):
    assert_same(text)


@needs_libyaml
def test_ordinary_headers_take_the_fast_path_and_the_others_do_not(fast_reads):
    for name, text in ORDINARY.items():
        frontmatter._safe_load(text)
        assert fast_reads.pop() == text, name
    for name, text in REFERENCE_ONLY.items():
        outcome(frontmatter._safe_load, text)
        assert not fast_reads, name


# Fragments chosen for the places where YAML readers are known to diverge:
# indicators next to spaces, breaks, quotes, comments, anchors and tags.
FRAGMENTS = st.sampled_from([
    "a", "key", "value", "word word", "é", "—", "\U0001F600", "\u00a0", "7", "1.5", "0x1F", "2026-02-28", "true", "~",
    "- ", "-", ": ", ":", "? ", "?", ", ", ",", "[", "]", "{", "}", "'", '"', "\\", "\\n", "\\x41", "#", " #", "# c",
    "|", ">", "|-", ">+", "|2", "&a ", "&a", "*a", "*a ", "!", "!!str ", "!x ", "%", "@", "`", "=", "<<: *a", "...",
    "---", " ", "  ", "\t", "\n", "\n\n", "\n  ", "\n    ", "\n- ", "\n  - ", "\nkey: ", "\r\n", "\r", "x: y", "a:b",
    "a#b", "[a, b]", "{a: b}", "- - a", "- a: b", "it's", "''", '""', "https://example.invalid/?q=1#f", "\u2028", "\x85",
])


@settings(max_examples=600, deadline=None)
@given(st.lists(FRAGMENTS, min_size=1, max_size=14).map("".join))
def test_arbitrary_fragments_equal_the_reference_reader(text):
    assert_same(text)


def test_every_header_shipped_with_the_kit_equals_the_reference_reader():
    headers = {match.group(1) for path in wiki_markdown_files(ROOT)
               if (match := frontmatter.FRONTMATTER_RE.match(path.read_bytes().decode("utf-8", errors="replace")))}
    assert headers
    for header in headers:
        assert_same(header)


def test_without_libyaml_every_text_uses_the_reference_reader(monkeypatch):
    monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    for text in (*ORDINARY.values(), *INVALID.values()):
        assert_same(text)


@needs_libyaml
def test_a_failing_fast_reader_leaves_the_answer_to_the_reference(monkeypatch):
    class Broken(yaml.CSafeLoader):
        def get_single_data(self):
            raise RuntimeError("synthetic fast reader failure")

    monkeypatch.setattr(yaml, "CSafeLoader", Broken)
    assert frontmatter.parse_frontmatter("---\na: [1, two]\n---\nbody") == ({"a": [1, "two"]}, "body")
    assert outcome(frontmatter._safe_load, "a: [b\n")[1] == outcome(yaml.safe_load, "a: [b\n")[1]
