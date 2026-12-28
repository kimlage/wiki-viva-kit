import traceback

import pytest

from tests.test_repository_reader import repository, commit as reader_commit  # noqa: F401
from wiki_core import repository_reader
from wiki_core.repository_reader import RepositoryReader, RepositoryReadError


BAD = '---\nupdated_at: 2026-01-01T00:00:00+99:00\nnote: synthetic-private-sentinel\n---\nOld\n'
BAD_BOOL = '---\nflag: !!bool synthetic-private-sentinel\n---\nOld\n'
BAD_TIMESTAMP = '---\nupdated_at: !!timestamp synthetic-private-sentinel\n---\nOld\n'
BAD_INT = '---\ncount: !!int ""\n---\nOld\n'
BAD_FLOAT = '---\namount: !!float ""\n---\nOld\n'
GOOD = '---\nupdated_at: 2026-01-01\n---\nOld\n'


def assert_opaque(error):
    rendered = ''.join(traceback.format_exception(error))
    assert 'synthetic-private-sentinel' not in rendered
    assert 'datetime.timedelta(days=4' not in rendered


@pytest.mark.parametrize('bad', [BAD, BAD_BOOL, BAD_TIMESTAMP, BAD_INT, BAD_FLOAT])
def test_reader_returns_opaque_error_for_invalid_frontmatter(repository, bad):
    (repository / 'memories/policy.md').write_text(bad)
    reader_commit(repository)
    with pytest.raises(RepositoryReadError, match='frontmatter unavailable') as error:
        RepositoryReader(repository).read('memories/policy.md')
    assert_opaque(error.value)


def test_reader_wraps_parser_overflow(repository, monkeypatch):
    def overflow(_text):
        raise OverflowError('synthetic-private-sentinel')
    monkeypatch.setattr(repository_reader, 'parse_frontmatter', overflow)
    with pytest.raises(RepositoryReadError, match='frontmatter unavailable') as error:
        RepositoryReader(repository).read('memories/policy.md')
    assert_opaque(error.value)
