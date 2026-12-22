"""One parse per text must leave every link occurrence exactly where it was.

An impact report used to parse each body four times and to count its lines from
the start for every link. These synthetic pages compare the shared inventory
with a plain recount and check that reuse never outlives or mixes reports.
"""
from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import wiki_core.frontmatter as frontmatter
import wiki_core.information_relations as relations
from wiki_core.config import WikiConfig, load_config
from wiki_core.freshness_impact import repository_report
from wiki_core.markdown_link_roles import declare_projection

ROOT = Path('/synthetic')
BLOCKS = st.sampled_from([
    '# Overview\n', '## Related\n', '## Evidence\n', '### Nested heading\n', 'Setext\n---\n', '\n', '\n\n',
    '- [A](a.md)\n', '- [B](b.md), [C](/memories/c.md)\n', '* [D](sub/d.md) with text\n',
    '- MOC: [A](a.md)\n', '- Evidence: [A](a.md)\n', '1. [A](a.md)\n', '> [Quoted](b.md)\n',
    'Text [A](a.md), [B](<b.md>) and [external](https://example.invalid/x).\n',
    '[Reference][r]\n', '[r]: c.md\n', '[label over\ntwo lines](a.md)\n', '```\n[code](a.md)\n```\n',
    'Windows line [A](a.md)\r\n', 'Separator \u2028 [A](a.md)\n', 'last [A](a.md)',
])


def edges(body: str, targets=frozenset()) -> list[dict]:
    return list(relations._body_occurrences(ROOT, 'memories/page.md', body, set(targets)))


def expected_section(body: str, line: int) -> str:
    """The last top-level heading at or before a line, found without an index."""
    tokens, _roles = relations.parse_role_markdown(body)
    headings = [(token.map[0], tokens[index + 1].content.strip().casefold())
                for index, token in enumerate(tokens) if token.type == 'heading_open' and token.level == 0]
    return ([''] + [title for start, title in headings if start < line])[-1]


@settings(max_examples=150, deadline=None)
@given(st.lists(BLOCKS, max_size=12).map(''.join))
def test_positions_and_sections_equal_a_plain_recount(body):
    found = edges(body)
    for edge in found:
        assert edge['section'] == expected_section(body, edge['body_line'])
        if isinstance(edge['body_offset'], int):
            assert edge['body_line'] == body[:edge['body_offset']].count('\n') + 1
            assert body[edge['body_offset']] == '['
    with relations.body_link_cache():
        assert edges(body) == edges(body) == found


def test_navigation_items_are_typed_only_inside_their_own_lines():
    body = ('# Page\n[A](a.md)\n\n## Related\n\n- [A](a.md)\n- [B](b.md)\n- Parent MOC: [C](c.md)\n'
            '- [A](a.md) explains the result\n\n[A](a.md)\n')
    found = edges(body, {'memories/a.md'})
    assert [(edge['body_line'], edge['type'], edge['body_relation_label']) for edge in found] == [
        (2, 'markdown_link', None), (6, 'navigation_link', None), (7, 'markdown_link', None),
        (8, 'navigation_link', 'Parent MOC:'), (9, 'markdown_link', None), (11, 'markdown_link', None)]


@pytest.fixture
def parses(monkeypatch):
    calls: list[str] = []
    original = relations.parse_role_markdown

    def counted(body):
        calls.append(body)
        return original(body)

    monkeypatch.setattr(relations, 'parse_role_markdown', counted)
    return calls


def test_reuse_is_by_text_and_ends_with_the_scope(parses):
    with pytest.raises(RuntimeError):
        with relations.body_link_cache():
            edges('[A](a.md)\n')
            edges('[A](a.md)\n', {'memories/a.md'})
            assert len(parses) == 1
            edges('[A](b.md)\n')
            assert len(parses) == 2
            with relations.body_link_cache():
                edges('[A](a.md)\n')
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(edges, '[A](a.md)\n').result()
            assert len(parses) == 3
            raise RuntimeError('synthetic report failed')
    edges('[A](a.md)\n')
    edges('[A](a.md)\n')
    assert len(parses) == 5


def test_a_full_cache_parses_again_instead_of_answering_less(parses, monkeypatch):
    monkeypatch.setattr(relations, '_MAX_CACHED_BODY_LINKS', 1)
    with relations.body_link_cache():
        for _ in range(2):
            assert len(edges('[A](a.md) [B](b.md)\n')) == 2
            assert len(edges('[A](a.md)\n')) == 1
    assert len(parses) == 3


def test_edges_of_one_text_do_not_share_mutable_declarations():
    body = declare_projection('[A](a.md)', consumes=['title', 'status'], produces=['body']) + '\n'
    expected = edges(body)
    with relations.body_link_cache():
        changed = edges(body)[0]
        changed['consumed_fields'].append('caller mutation')
        changed['role_declaration']['role'] = 'caller mutation'
        assert edges(body) == expected


def page(identity: str, body: str, extra: str = '') -> str:
    return (f'---\npage_id: {identity}\npage_type: context_note\nupdated_at: 2026-12-20\n'
            f'stale_after_days: 30\n{extra}---\n{body}')


@pytest.fixture
def wiki(tmp_path):
    def git(*args):
        return subprocess.run(['git', '-C', str(tmp_path), *args], check=True, text=True,
                              capture_output=True).stdout.strip()

    git('init', '-q')
    git('config', 'user.name', 'Synthetic')
    git('config', 'user.email', 'synthetic@example.invalid')
    (tmp_path / 'wiki.config.yaml').write_text('paths:\n  memory_root: memories\n')
    memories = tmp_path / 'memories'
    memories.mkdir()
    (memories / 'index.md').write_text(page('root', '# Root\n\n## Related\n\n- [One](one.md)\n- [Two](two.md)\n'))
    (memories / 'one.md').write_text(page('one', '# One\n\n## Related\n\n- [Root](index.md)\n- [Two](two.md)\n',
                                          'moc_parent: memories/index.md\nrelated_pages: [two]\n'))
    (memories / 'two.md').write_text(page('two', '# Two\n\nSee [One](one.md).\n', 'moc_parent: root\n'))
    git('add', '.')
    git('commit', '-qm', 'synthetic base')
    return tmp_path, git('rev-parse', 'HEAD')


def test_a_graph_parses_each_page_once_and_types_links_by_its_own_relations(wiki, parses):
    root, _base = wiki
    graph = relations.authored_graph(root, load_config(root))
    assert len(parses) == 3
    typed = {(edge['source'], edge['target'], edge['body_line']): edge['type']
             for edge in graph['edges'] if edge.get('field') == 'body'}
    # "One" declares its parent and a related page. "Root" declares neither, so
    # its own list items stay citations although other pages name it as parent.
    assert typed == {
        ('memories/one.md', 'memories/index.md', 5): 'navigation_link',
        ('memories/one.md', 'memories/two.md', 6): 'navigation_link',
        ('memories/index.md', 'memories/one.md', 5): 'markdown_link',
        ('memories/index.md', 'memories/two.md', 6): 'markdown_link',
        ('memories/two.md', 'memories/one.md', 3): 'markdown_link',
    }


def test_a_report_parses_only_the_texts_that_differ_from_its_base(wiki, parses, monkeypatch):
    root, base = wiki
    headers = []
    original = frontmatter._safe_load
    monkeypatch.setattr(frontmatter, '_safe_load', lambda text: headers.append(text) or original(text))
    target = root / 'memories/two.md'
    target.write_text(target.read_text().replace('See [One]', 'Read [One]'))
    report = repository_report(root, WikiConfig(paths={'memory_root': 'memories'}), base)
    assert report['seeds'] == ['memories/two.md']
    # Three pages and two versions of one body, whose header did not change.
    assert len(parses) == 4
    assert len(headers) == 3
