"""Parity tests for the canonical frontmatter parser.

The point of ``wiki_core.frontmatter`` is that there is now ONE parser. These
tests pin:
  * the yaml-based :func:`parse_frontmatter` agrees with ``yaml.safe_load`` on
    flat AND nested blocks (including ``affected_pages.must_update`` maps);
  * :func:`split_frontmatter` distinguishes "no block" (``None``) from "empty";
  * the flat parser keeps the string-flattening contract the shape gate needs;
  * :func:`list_values` covers csv-as-single / list / single / None / ``[]``.
"""

from __future__ import annotations

import yaml

import pytest

from wiki_core.frontmatter import (
    list_values,
    parse_frontmatter,
    parse_frontmatter_flat,
    parse_frontmatter_flat_with_errors,
    split_frontmatter,
)


def _doc(block: str, body: str = "\n# Title\n\nbody\n") -> str:
    return f"---\n{block}\n---{body}"


# ---------------------------------------------------------------------------
# parse_frontmatter (yaml) parity
# ---------------------------------------------------------------------------


def test_parse_frontmatter_flat_block_matches_yaml():
    block = (
        "page_id: p-1\n"
        "page_type: dashboard\n"
        "stale_after_days: 7\n"
        "requires_gate: true\n"
        "source_refs:\n"
        "  - a.md\n"
        "  - b.md\n"
    )
    values, body = parse_frontmatter(_doc(block))
    assert values == yaml.safe_load(block)
    assert values["stale_after_days"] == 7  # yaml keeps the int
    assert values["requires_gate"] is True
    assert values["source_refs"] == ["a.md", "b.md"]
    # FRONTMATTER_RE consumes the closing fence's trailing newline, so the body
    # begins at the first content line.
    assert body.startswith("# Title")


def test_parse_frontmatter_nested_map_matches_yaml():
    block = (
        "page_type: ingestion_event\n"
        "affected_pages:\n"
        "  must_update:\n"
        "    - memories/a.md\n"
        "    - memories/b.md\n"
        "  should_review: []\n"
        "impact_closure:\n"
        "  updated: []\n"
        "  no_change: []\n"
        "  blocked: []\n"
    )
    values, _body = parse_frontmatter(_doc(block))
    assert values == yaml.safe_load(block)
    assert values["affected_pages"]["must_update"] == [
        "memories/a.md",
        "memories/b.md",
    ]
    assert values["affected_pages"]["should_review"] == []
    assert isinstance(values["impact_closure"], dict)


def test_parse_frontmatter_inline_flow_map_matches_yaml():
    block = "affected_pages: {must_update: [], should_review: []}\n"
    values, _body = parse_frontmatter(_doc(block))
    assert values == yaml.safe_load(block)
    assert values["affected_pages"] == {"must_update": [], "should_review": []}


def test_parse_frontmatter_no_block_returns_empty_and_full_text():
    text = "# No frontmatter\n\nbody only.\n"
    values, body = parse_frontmatter(text)
    assert values == {}
    assert body == text


def test_parse_frontmatter_accepts_path(tmp_path):
    path = tmp_path / "page.md"
    path.write_text(_doc("page_id: p\npage_type: dashboard"), encoding="utf-8")
    values, _body = parse_frontmatter(path)
    assert values["page_id"] == "p"


def test_yaml_parser_and_splitter_accept_crlf_bytes():
    text = _doc("page_id: crlf\npage_type: root_index").replace("\n", "\r\n")
    values, body = parse_frontmatter(text)
    split_values, split_body = split_frontmatter(text)
    assert values == {"page_id": "crlf", "page_type": "root_index"}
    assert split_values == values
    assert body.startswith("# Title\r\n")
    assert split_body == body


def test_parse_frontmatter_malformed_yaml_is_empty():
    # Unbalanced bracket -> YAMLError -> {} (never raises).
    values, _body = parse_frontmatter(_doc("source_refs: [a, b"))
    assert values == {}


# The two readers of PyYAML disagree about each of these.
DISPUTED = {
    "tab after a key": "title:\tPlan",
    "bare tag": "title: !",
    "question mark in a list": "refs: [is-it?ready]",
    "colon before a bracket": "refs: [plan:]",
    "comment against a block sign": "title: |# note\n  Plan",
    "unknown directive": "%PLAN\n--- a",
    "byte order mark": "title: Plan\ufeff",
    "lone surrogate": "title: Plan \ud800",
}
ORDINARY = {
    "days, hours and numbers": "day: 2026-03-18\nat: 2026-03-18T07:00:00-03:00\nn: 017\nhour: 1:30\nready: yes\nnone: ~",
    "nested maps": "a:\n  b:\n    - c: 1\n      d: [x, 'y, z']",
    "scalars of many lines": "a: |\n  one\n  two\nb: >-\n  three\n  four\nc: 'it''s'\nd: \"\\u00e9\"\ne: five\n  six",
    "aliases": "a: &x [1, 2]\nb: *x\nc:\n  <<: {d: 1}",
    "same key twice": "a: 1\na: 2",
    "broken": "a: [b\nc: d",
    "unsafe tag": "a: !!python/object/apply:os.getcwd []",
}


@pytest.mark.parametrize("c_reader", [True, False], ids=["with-c", "without-c"])
@pytest.mark.parametrize("block", [*DISPUTED.values(), *ORDINARY.values()], ids=[*DISPUTED, *ORDINARY])
def test_a_header_reads_the_same_with_and_without_the_c_reader(block, c_reader, monkeypatch):
    try:
        expected = yaml.load(block, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        expected = {}
    if not c_reader:
        monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    values, _body = parse_frontmatter(_doc(block))
    assert values == (expected if isinstance(expected, dict) else {})


@pytest.mark.skipif(not hasattr(yaml, "CSafeLoader"), reason="this PyYAML has no C reader")
def test_an_ordinary_header_is_read_by_the_c_reader(monkeypatch):
    used, load = [], yaml.load
    monkeypatch.setattr(yaml, "load", lambda text, Loader: used.append(Loader) or load(text, Loader=Loader))
    values, _body = parse_frontmatter(_doc("title: Plan, part 2\nrefs: [a, b]\nupdated_at: 2026-03-18"))
    assert values["refs"] == ["a", "b"]
    assert used == [yaml.CSafeLoader]


# ---------------------------------------------------------------------------
# split_frontmatter: None (no block) vs {} (empty)
# ---------------------------------------------------------------------------


def test_split_frontmatter_distinguishes_missing_from_empty():
    missing, _ = split_frontmatter("# legacy page\n\nno frontmatter\n")
    assert missing is None
    empty, _ = split_frontmatter("---\n\n---\n\nbody\n")
    assert empty == {}
    present, _ = split_frontmatter(_doc("page_id: p"))
    assert present == {"page_id": "p"}


# ---------------------------------------------------------------------------
# flat parser: string-flattening contract
# ---------------------------------------------------------------------------


def test_flat_parser_flattens_scalars_to_strings():
    values = parse_frontmatter_flat(
        _doc("page_id: p\nstale_after_days: 7\nvisibility: private_self")
    )
    # The shape gate relies on this: 7 stays the string "7".
    assert values["stale_after_days"] == "7"
    assert values["page_id"] == "p"


def test_flat_parser_strips_quotes():
    # wiki_audit finding 15: quoted visibility must lose the quotes.
    values = parse_frontmatter_flat(_doc('visibility: "public_candidate"'))
    assert values["visibility"] == "public_candidate"


def test_flat_parser_list_block_and_empty_list():
    values = parse_frontmatter_flat(
        _doc("source_refs:\n  - a.md\n  - b.md\nconsolidated_into: []")
    )
    assert values["source_refs"] == ["a.md", "b.md"]
    assert values["consolidated_into"] == []


@pytest.mark.parametrize("value", [
    "[] # no participants yet",
    "[]          # person-... ids; each linked in the body",
    "[]\t# comment after a tab",
    '[] # comment with another #, "quotes", [] and a colon:',
])
def test_flat_parser_accepts_empty_list_with_inline_comment(value):
    values, errors = parse_frontmatter_flat_with_errors(
        _doc(f"participants: {value}\nowner: example")
    )
    assert errors == []
    assert values == {"participants": [], "owner": "example"}


@pytest.mark.parametrize("value, expected", [
    ('"[] # literal text"', "[] # literal text"),
    ("'[] # literal text'", "[] # literal text"),
    ('"Meeting #1"', "Meeting #1"),
    ("'Owner''s # note'", "Owner's # note"),
    ('"Say \\"#\\""', 'Say "#"'),
    ("7", "7"),
    ("true", "true"),
    ("null", "null"),
    ("2026-01-02", "2026-01-02"),
])
def test_flat_parser_comment_support_preserves_scalar_strings(value, expected):
    values, errors = parse_frontmatter_flat_with_errors(_doc(f"title: {value}"))
    assert errors == []
    assert values == {"title": expected}


def test_flat_parser_accepts_yaml_indentless_sequence_entries():
    values, errors = parse_frontmatter_flat_with_errors(
        _doc(
            "source_refs:\n"
            "- a.md\n"
            "- b.md\n"
            "consolidated_into:\n"
            "- memories/index.md"
        )
    )
    assert errors == []
    assert values["source_refs"] == ["a.md", "b.md"]
    assert values["consolidated_into"] == ["memories/index.md"]


def test_flat_parser_missing_and_unterminated_blocks():
    missing = parse_frontmatter_flat("no block here\n")
    assert missing == {}
    unterminated = parse_frontmatter_flat("---\npage_id: p\nno closing fence\n")
    assert unterminated == {}


def test_flat_with_errors_reports_required_keys():
    values, errors = parse_frontmatter_flat_with_errors(
        _doc("page_id: p"), required_keys={"page_id", "page_type"}
    )
    assert values == {"page_id": "p"}
    assert "missing keys: page_type" in errors


def test_flat_parser_accepts_valid_multiline_dialogue_text():
    block = yaml.safe_dump(
        {
            "visibility": "public_candidate",
            "stale_after_days": 7,
            "action_dialogue": [{"text": "Example result.\n\n```sh\nprintf example\n```\n\nStill open."}],
        },
        sort_keys=False,
    )
    structured, _ = parse_frontmatter(_doc(block))
    assert structured["action_dialogue"][0]["text"].endswith("Still open.")
    values, errors = parse_frontmatter_flat_with_errors(_doc(block))
    assert errors == []
    assert values["visibility"] == "public_candidate"
    assert values["stale_after_days"] == "7"


@pytest.mark.parametrize("scalar", [
    "summary: 'First\n  visibility: private_self\n  It''s still prose.'",
    'summary: "First\\\n  visibility: private_self\\\n  still prose."',
    "summary: |-\n  visibility: private_self\n  ```sh\n  example\n  ```",
    "summary: >+\n  visibility: private_self\n  prose",
    "summary: &description |2-\n  visibility: private_self\n  prose",
])
def test_multiline_scalar_cannot_overwrite_root_metadata(scalar):
    raw = _doc("visibility: public_candidate\nstale_after_days: 7\n" + scalar + "\nowner: example")
    structured, _ = parse_frontmatter(raw)
    assert structured["visibility"] == "public_candidate"
    values, errors = parse_frontmatter_flat_with_errors(raw)
    assert errors == []
    assert values["visibility"] == "public_candidate"
    assert values["stale_after_days"] == "7"
    assert values["owner"] == "example"


def test_multiline_scalar_scan_keeps_malformed_yaml_errors():
    raw = _doc("summary: 'unfinished\nnot a metadata line")
    _values, errors = parse_frontmatter_flat_with_errors(raw)
    assert any("invalid frontmatter line" in error for error in errors)


def test_multiline_scalar_scan_handles_recursive_aliases():
    raw = _doc("summary: |\n  ordinary prose\nloop: &loop\n  self: *loop\nvisibility: public_candidate")
    values, errors = parse_frontmatter_flat_with_errors(raw)
    assert errors == []
    assert values["visibility"] == "public_candidate"


@pytest.mark.parametrize("scalar", [
    "summary: &description 'First\n  visibility: private_self\n  tail: ordinary'",
    'summary: !!str "First\n  visibility: private_self\n  tail: ordinary"',
    "summary:\n- 'First\n  visibility: private_self\n  tail: ordinary'",
    "summary: ['First\n  visibility: private_self\n  tail: ordinary']",
    "summary: First\n  visibility:private_self\n  tail:ordinary",
])
@pytest.mark.parametrize("python_loader", [False, True])
def test_scalar_boundaries_do_not_depend_on_prefix_guessing(scalar, python_loader, monkeypatch):
    if python_loader:
        monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    raw = _doc("visibility: public_candidate\n" + scalar + "\nowner: example")
    structured, _ = parse_frontmatter(raw)
    assert structured["visibility"] == "public_candidate"
    values, errors = parse_frontmatter_flat_with_errors(raw)
    assert errors == []
    assert values["visibility"] == "public_candidate"
    assert values["owner"] == "example"


def test_flat_with_errors_structural_messages():
    _v1, e1 = parse_frontmatter_flat_with_errors("no block\n")
    assert "missing frontmatter block" in e1
    _v2, e2 = parse_frontmatter_flat_with_errors("---\nkey: v\nstill open\n")
    assert "unterminated frontmatter block" in e2
    _v3, e3 = parse_frontmatter_flat_with_errors(_doc("page_id: p\nnot a kv line"))
    assert any(err.startswith("invalid frontmatter line:") for err in e3)


# ---------------------------------------------------------------------------
# list_values: csv / list / single / None / []
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, []),
        ([], []),
        ("", []),
        ("[]", []),
        ("   ", []),
        ("single.md", ["single.md"]),
        ("  padded  ", ["padded"]),
        # A CSV STRING is kept as one element (callers that want true CSV use
        # config._parse_contexts). This pins the documented merge decision.
        ("a, b, c", ["a, b, c"]),
        (["a.md", "b.md"], ["a.md", "b.md"]),
        (("a.md", "b.md"), ["a.md", "b.md"]),
        (["a.md", "", "  ", "b.md"], ["a.md", "b.md"]),
        ([1, 2, 3], ["1", "2", "3"]),
        (7, ["7"]),
        (True, ["True"]),
    ],
)
def test_list_values_cases(value, expected):
    assert list_values(value) == expected


# ---------------------------------------------------------------------------
# Property-based parity with yaml.safe_load (required in the test environment)
# ---------------------------------------------------------------------------

from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

_keys = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=8)
_scalars = st.one_of(
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-./ ", min_size=0, max_size=12),
    st.integers(min_value=-100, max_value=100),
    st.booleans(),
)


@settings(max_examples=200, deadline=None)
@given(st.dictionaries(_keys, _scalars, max_size=6))
def test_parse_frontmatter_parity_flat(mapping):
    block = yaml.safe_dump(mapping, sort_keys=True, allow_unicode=True) if mapping else ""
    text = f"---\n{block}---\n\nbody\n" if block else "---\n\n---\n\nbody\n"
    values, _body = parse_frontmatter(text)
    expected = yaml.safe_load(block) if block else None
    assert values == (expected if isinstance(expected, dict) else {})


@settings(max_examples=100, deadline=None)
@given(
    st.dictionaries(
        _keys,
        st.lists(st.text(alphabet="abcdefghijklmnop0123456789-./", min_size=1, max_size=8), max_size=4),
        max_size=4,
    )
)
def test_parse_frontmatter_parity_nested_lists(mapping):
    block = yaml.safe_dump(mapping, sort_keys=True, allow_unicode=True) if mapping else ""
    text = f"---\n{block}---\n\nbody\n" if block else "---\n\n---\n\nbody\n"
    values, _body = parse_frontmatter(text)
    expected = yaml.safe_load(block) if block else None
    assert values == (expected if isinstance(expected, dict) else {})


@pytest.mark.parametrize("title", ['Review "source": next step', "Owner's task: review", 'Quotes " and apostrophe\' : evidence'])
def test_flat_title_reads_canonical_yaml_quoting_as_the_same_string(title: str):
    text = "---\n" + yaml.safe_dump({"title": title}, allow_unicode=True) + "---\n# Page\n"
    assert parse_frontmatter_flat(text)["title"] == title
