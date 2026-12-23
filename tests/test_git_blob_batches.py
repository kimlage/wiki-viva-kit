"""One Git process may read many base pages, never different or fewer bytes.

The historical audit and the exact-base page graph used to start one Git
process per page. These synthetic repositories compare the batched reads with
``git show`` for each file and keep every refusal that the single reads had.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import scripts.wiki_audit as audit
import scripts.wiki_page_graph as page_graph
import wiki_core.git_env as git_env
from wiki_core.config import WikiConfig
from wiki_core.git_safety import GitSafetyError

BODIES = {
    'memories/index.md': b'---\npage_id: root\npage_type: root_entity\n---\n# Root\n',
    'memories/empty.md': b'',
    'memories/newline.md': b'\n',
    'memories/no-newline.md': b'last line without a newline',
    'memories/windows.md': b'---\r\npage_id: windows\r\n---\r\nBody\r\n',
    'memories/binary.md': b'\x00\xff\xfe binary \x00\n',
    'memories/UPPER.MD': b'# Upper case suffix\n',
    'memories/looks-like-a-batch.md': b'0' * 40 + b' blob 3\nabc\n' + b'0' * 40 + b' missing\n',
    'memories/name with spaces [x].md': b'# Spaces\n',
    'memories/quote"tab\tname.md': b'# Quoted by Git without -z\n',
    'memories/a\u00e7\u00e3o.md': '# A\u00e7\u00e3o\n'.encode('utf-8'),
    'memories/line\nbreak.md': b'# Line break in the name\n',
    'memories/same-a.md': b'# Same content\n',
    'memories/same-b.md': b'# Same content\n',
}


def git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(['git', '-C', str(root), *args], check=True, input=data,
                          capture_output=True).stdout


def commit(root: Path) -> str:
    git(root, 'add', '-A')
    git(root, 'commit', '-qm', 'synthetic base')
    return git(root, 'rev-parse', 'HEAD').decode().strip()


def new_repository(root: Path) -> Path:
    root.mkdir()
    git(root, 'init', '-q')
    git(root, 'config', 'user.name', 'Synthetic fixture')
    git(root, 'config', 'user.email', 'synthetic@example.invalid')
    git(root, 'config', 'core.autocrlf', 'false')
    return root


@pytest.fixture
def base(tmp_path):
    root = new_repository(tmp_path / 'wiki')
    (root / 'wiki.config.yaml').write_text('paths:\n  memory_root: memories\n')
    for rel, body in BODIES.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    (root / 'outside.md').write_bytes(b'outside the memory root\n')
    (root / 'memories/link.md').symlink_to('../outside.md')
    return SimpleNamespace(root=root, sha=commit(root))


def local_read(root: Path):
    return lambda args, data: git_env.local_git_tree(root, *args, input_bytes=data)


def blobs_at(base) -> dict[str, str]:
    return git_env.git_tree_blobs(git_env.local_git_tree(base.root, 'ls-tree', '-r', '-z', base.sha))


def shown(base, rel: str) -> bytes:
    return git(base.root, 'show', f'{base.sha}:{rel}')


# --- the shared reader ----------------------------------------------------


def test_batched_content_equals_git_show_for_every_kind_of_file(base):
    blobs = blobs_at(base)
    assert set(BODIES) <= set(blobs)
    names = sorted(blobs)
    contents = list(git_env.read_git_blobs(local_read(base.root), [blobs[name] for name in names]))
    assert contents == [shown(base, name) for name in names]
    # A symlink is the text of its target. It is never followed.
    assert contents[names.index('memories/link.md')] == b'../outside.md'


def test_replacement_objects_answer_like_git_show(base):
    replaced = git(base.root, 'rev-parse', f'{base.sha}:memories/index.md').decode().strip()
    other = git(base.root, 'hash-object', '-w', '--stdin', data=b'# A longer replacement body\n').decode().strip()
    git(base.root, 'replace', replaced, other)
    read = lambda args, data: git(base.root, *args, data=data)  # noqa: E731
    assert list(git_env.read_git_blobs(read, [replaced])) == [shown(base, 'memories/index.md')]
    # The local authority ignores replacement refs in both forms.
    assert list(git_env.read_git_blobs(local_read(base.root), [replaced])) == [BODIES['memories/index.md']]


@pytest.mark.parametrize('limit', [60, 120, 400, 16_000_000])
def test_batches_never_expect_more_than_the_output_limit(base, monkeypatch, limit):
    monkeypatch.setattr(git_env, 'GIT_TREE_OUTPUT_LIMIT', limit)
    blobs = blobs_at_without_limit(base)
    calls = []

    def read(args, data):
        output = git(base.root, *args, data=data)
        calls.append((tuple(args), len(output)))
        return output

    names = sorted(blobs)
    assert list(git_env.read_git_blobs(read, [blobs[name] for name in names])) == [shown(base, name) for name in names]
    assert all(size <= limit for args, size in calls if args == ('cat-file', '--batch'))
    alone = [args for args, _size in calls if args[:2] == ('cat-file', 'blob')]
    assert bool(alone) is (limit < 400)
    if limit == 16_000_000:
        assert [args for args, _size in calls] == [('cat-file', '--batch-check'), ('cat-file', '--batch')]


def blobs_at_without_limit(base) -> dict[str, str]:
    return git_env.git_tree_blobs(git(base.root, 'ls-tree', '-r', '-z', base.sha))


def test_no_selection_starts_no_process():
    def read(_args, _data):
        pytest.fail('Git started without a selection')

    assert list(git_env.read_git_blobs(read, [])) == []


def test_missing_objects_and_objects_that_are_not_files_are_refused(base):
    blobs = blobs_at(base)
    for oid in ('0' * 40, base.sha, git(base.root, 'rev-parse', base.sha + '^{tree}').decode().strip()):
        with pytest.raises(GitSafetyError):
            list(git_env.read_git_blobs(local_read(base.root), [blobs['memories/index.md'], oid]))


@pytest.mark.parametrize('damage', [
    lambda output: output[:-1],
    lambda output: output + b'x',
    lambda output: output.replace(b' blob ', b' tree ', 1),
    lambda output: output.replace(b'# Root', b'# Rot', 1),
    lambda output: b'',
])
def test_a_batch_that_is_not_exactly_the_selection_is_refused(base, damage):
    oid = blobs_at(base)['memories/index.md']

    def read(args, data):
        output = git(base.root, *args, data=data)
        return damage(output) if tuple(args) == ('cat-file', '--batch') else output

    with pytest.raises(GitSafetyError):
        list(git_env.read_git_blobs(read, [oid]))


@pytest.mark.parametrize('listing', [
    b'100644 blob ' + b'a' * 40 + b'\tpage.md',             # no final NUL
    b'100644 blob ' + b'a' * 39 + b'\tpage.md\0',           # short object name
    b'100644 blob ' + b'a' * 40 + b' page.md\0',            # no tab
    b'\0',
    (b'100644 blob ' + b'a' * 40 + b'\tpage.md\0') * 2,     # repeated path
])
def test_unrecognized_tree_listings_are_refused(listing):
    with pytest.raises(GitSafetyError):
        git_env.git_tree_blobs(listing)


def test_submodules_are_not_files_of_the_tree():
    listing = (b'160000 commit ' + b'b' * 40 + b'\tvendor.md\0'
               b'120000 blob ' + b'c' * 40 + b'\tlink.md\0'
               b'100755 blob ' + b'd' * 64 + b'\ttool.sh\0')
    assert git_env.git_tree_blobs(listing) == {'link.md': 'c' * 40, 'tool.sh': 'd' * 64}


# --- the historical audit -------------------------------------------------


def page(kind: str, identity: str) -> str:
    return f'---\npage_id: {identity}\npage_type: {kind}\n---\n# {identity}\n'


@pytest.fixture
def history(tmp_path, monkeypatch):
    """Build an audited base with this many action and source pages."""
    def build(count: int):
        root = new_repository(tmp_path / f'history-{count}')
        for index in range(count):
            for kind in ('action', 'source'):
                target = root / f'memories/{kind}s/{kind}-{index}.md'
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(page(kind, f'{kind}-{index}'))
        sha = commit(root)
        git(root, 'update-ref', 'refs/remotes/origin/main', sha)
        monkeypatch.setattr(audit, 'ROOT', root)
        clear()
        return SimpleNamespace(root=root, sha=sha)

    def clear():
        for fn in (audit._audit_base_ref, audit._base_source_texts_by_page_id):
            fn.cache_clear()

    yield build
    clear()


def count_local_git(monkeypatch) -> list[tuple[str, ...]]:
    original = git_env.local_git_tree
    calls: list[tuple[str, ...]] = []

    def observed(root, *args, **kwargs):
        calls.append(args)
        return original(root, *args, **kwargs)

    monkeypatch.setattr(git_env, 'local_git_tree', observed)
    return calls


def test_historical_audit_reads_do_not_grow_with_the_number_of_pages(history, monkeypatch):
    calls = count_local_git(monkeypatch)
    totals = []
    for count in (2, 40):
        case = history(count)
        calls.clear()
        actions = audit._action_candidate_texts_by_path_at_ref(case.sha)
        sources = audit._base_source_texts_by_page_id()
        assert actions == {f'memories/actions/action-{index}.md': page('action', f'action-{index}')
                           for index in range(count)}
        assert sources == {f'source-{index}': ((f'memories/sources/source-{index}.md',
                                                page('source', f'source-{index}')),)
                           for index in range(count)}
        assert not any('show' in call for call in calls)
        totals.append(len(calls))
    assert totals[0] == totals[1]


def test_historical_bodies_are_not_kept_after_the_selection(history, monkeypatch):
    case = history(1)
    rel = 'memories/actions/action-0.md'
    calls = count_local_git(monkeypatch)
    with audit._history_batch(case.sha, [rel]):
        calls.clear()
        assert audit._history_text(case.sha, rel) == page('action', 'action-0')
        assert calls == []
    assert audit._history_text(case.sha, rel) == page('action', 'action-0')
    assert [call[-2:] for call in calls] == [('show', f'{case.sha}:{rel}')]


def test_an_unavailable_historical_body_is_still_a_coverage_failure(history):
    case = history(2)
    oid = git(case.root, 'rev-parse', f'{case.sha}:memories/actions/action-1.md').decode().strip()
    (case.root / '.git/objects' / oid[:2] / oid[2:]).unlink()
    with audit._history_batch(case.sha, ['memories/actions/action-0.md', 'memories/actions/action-1.md']):
        assert audit._history_text(case.sha, 'memories/actions/action-0.md') == page('action', 'action-0')
        with pytest.raises(audit.AuditPathBoundaryError, match='action-1.md: this page could not be read'):
            audit._history_text(case.sha, 'memories/actions/action-1.md')


def test_a_historical_body_that_is_not_utf8_is_still_a_coverage_failure(history):
    case = history(1)
    (case.root / 'memories/actions/action-0.md').write_bytes(b'---\npage_type: action\n---\n\xff\n')
    sha = commit(case.root)
    with pytest.raises(audit.AuditPathBoundaryError, match='action-0.md: this page could not be read'):
        audit._action_candidate_texts_by_path_at_ref(sha)


def test_a_historical_body_above_the_limit_is_still_a_coverage_failure(history, monkeypatch):
    case = history(1)
    (case.root / 'memories/actions/action-0.md').write_text(page('action', 'action-0') + 'x' * 9000)
    sha = commit(case.root)
    assert 'memories/actions/action-0.md' in audit._action_candidate_texts_by_path_at_ref(sha)
    monkeypatch.setattr(git_env, 'GIT_TREE_OUTPUT_LIMIT', 8000)
    with pytest.raises(audit.AuditPathBoundaryError, match='action-0.md: this page could not be read'):
        audit._action_candidate_texts_by_path_at_ref(sha)


# --- the pages that a proposal changes ------------------------------------


def linked(identity: str, body: str) -> str:
    return page('knowledge', identity) + body


@pytest.fixture
def proposal(tmp_path, monkeypatch):
    """Build a proposal that edits this many pages, each cited by another one."""
    def build(count: int):
        root = new_repository(tmp_path / f'proposal-{count}')
        ledger = root / 'memories/system/ingestion/impact-acks.md'
        ledger.parent.mkdir(parents=True)
        ledger.write_text('# Impact ACKs\n')
        for index in range(count):
            (root / f'memories/fact-{index}.md').write_text(linked(f'fact-{index}', 'A base fact.\n'))
            (root / f'memories/label-{index}.md').write_text(linked(f'label-{index}', 'Text.\n'))
            (root / f'memories/reader-{index}.md').write_text(
                linked(f'reader-{index}', f'[Fact](fact-{index}.md) and [label](label-{index}.md).\n'))
        git(root, 'update-ref', 'refs/remotes/origin/main', commit(root))
        for index in range(count):
            (root / f'memories/fact-{index}.md').write_text(linked(f'fact-{index}', 'Another fact.\n'))
            (root / f'memories/label-{index}.md').write_text(
                page('knowledge', f'label-{index}').replace('\n---\n', '\nupdated_at: 2026-12-20\n---\n') + 'Text.\n')
            (root / f'memories/new-{index}.md').write_text(linked(f'new-{index}', 'New.\n'))
        ledger.write_text('# Impact ACKs\n- 2026-12-20 | changed: memories/fact-0.md | '
                          'affected: memories/reader-0.md | reason: Synthetic review\n')
        commit(root)
        return at(root)

    def at(root: Path):
        monkeypatch.setattr(audit, 'ROOT', root)
        clear()
        return SimpleNamespace(root=root)

    def clear():
        for fn in (audit._audit_base_ref, audit._text_at_audit_base):
            fn.cache_clear()

    yield SimpleNamespace(build=build, at=at, clear=clear)
    clear()


def count_processes(monkeypatch) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    class Observed(subprocess.Popen):
        def __init__(self, args, *rest, **kwargs):
            calls.append(tuple(args))
            super().__init__(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, 'Popen', Observed)
    return calls


def test_a_proposal_does_not_start_one_process_per_page(proposal, monkeypatch):
    config = WikiConfig()
    config.audit.update(impact_check=True, information_impact='legacy')
    calls = count_processes(monkeypatch)
    totals = []
    for count in (2, 30):
        proposal.build(count)
        calls.clear()
        errors: list[str] = []
        audit.audit_impact(errors, config)
        # The first reader has its acknowledgement; a changed label is metadata.
        assert errors == [f'memories/reader-{index}.md: impacted by changed page(s) memories/fact-{index}.md; '
                          'update it in this diff or add a new reasoned line to the impact ack ledger'
                          for index in sorted(range(1, count), key=str)]
        totals.append(len(calls))
    assert totals[0] == totals[1]


def base_answers(names) -> dict[str, str]:
    """Ask for every name, as the audit does, and keep a refusal as an answer."""
    answers = {}
    for name in sorted(names):
        try:
            answers[name] = repr(audit._text_at_audit_base(name))
        except UnicodeDecodeError as exc:
            answers[name] = str(exc)
    return answers


def together_and_alone(proposal, names):
    proposal.clear()
    alone = base_answers(names)
    proposal.clear()
    with audit._audit_base_batch(names):
        together = base_answers(names)
    return together, alone


def test_changed_pages_have_the_same_base_text_together_or_alone(base, proposal):
    git(base.root, 'update-index', '--add', '--cacheinfo', f'160000,{"1" * 40},memories/module.md')
    git(base.root, 'commit', '-qm', 'synthetic submodule')
    git(base.root, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
    proposal.at(base.root)
    names = {*BODIES, 'memories/link.md', 'memories/module.md', 'memories/new.md', 'memories',
             ':(top)outside.md', ':outside.md', ' outside.md', 'outside.md ', './outside.md', 'memories/*.md'}
    together, alone = together_and_alone(proposal, names)
    assert together == alone
    assert together['memories/index.md'] == repr(BODIES['memories/index.md'].decode())
    assert together['memories/link.md'] == repr('../outside.md')
    assert together['memories/new.md'] == together['memories/module.md'] == 'None'
    assert not audit._base_page_bodies.get()


def test_a_batch_of_changed_pages_that_is_not_complete_is_not_used(base, proposal):
    git(base.root, 'update-ref', 'refs/remotes/origin/main', base.sha)
    proposal.at(base.root)
    oid = git(base.root, 'rev-parse', f'{base.sha}:memories/windows.md').decode().strip()
    (base.root / '.git/objects' / oid[:2] / oid[2:]).unlink()
    together, alone = together_and_alone(proposal, ['memories/index.md', 'memories/windows.md'])
    assert together == alone == {'memories/index.md': repr(BODIES['memories/index.md'].decode()),
                                 'memories/windows.md': 'None'}


# --- the exact-base page graph --------------------------------------------


def materialized(root: Path, _config) -> dict[str, bytes]:
    files = {}
    for path in root.rglob('*'):
        assert not path.is_symlink()
        if path.is_file():
            files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def count_plain_git(monkeypatch) -> list[tuple[str, ...]]:
    original = page_graph._git_output
    calls: list[tuple[str, ...]] = []

    def observed(args, **kwargs):
        calls.append(tuple(args))
        return original(args, **kwargs)

    monkeypatch.setattr(page_graph, '_git_output', observed)
    return calls


def test_materialized_base_equals_one_git_show_per_page(base, monkeypatch):
    calls = count_plain_git(monkeypatch)
    files = page_graph.project_memory_at_commit(base.sha, materialized, root=base.root)
    names = {rel for rel in blobs_at(base) if rel.startswith('memories/')}
    assert set(files) == names | {'wiki.config.yaml'}
    assert files == {rel: shown(base, rel) for rel in files}
    assert [call for call in calls if call[0] == 'show'] == [('show', f'{base.sha}:wiki.config.yaml')]


def test_materialized_base_reports_an_unavailable_page_by_its_own_command(base):
    oid = git(base.root, 'rev-parse', f'{base.sha}:memories/windows.md').decode().strip()
    (base.root / '.git/objects' / oid[:2] / oid[2:]).unlink()
    with pytest.raises(page_graph.GitCommandError, match=f'git show {base.sha}:memories/windows.md'):
        page_graph.project_memory_at_commit(base.sha, materialized, root=base.root)


def test_materialized_base_refuses_a_submodule_named_like_a_page(base):
    git(base.root, 'update-index', '--add', '--cacheinfo', f'160000,{"1" * 40},memories/module.md')
    git(base.root, 'commit', '-qm', 'synthetic submodule')
    sha = git(base.root, 'rev-parse', 'HEAD').decode().strip()
    with pytest.raises(page_graph.GitCommandError, match=f'git show {sha}:memories/module.md'):
        page_graph.project_memory_at_commit(sha, materialized, root=base.root)


@pytest.mark.skipif(os.name == 'nt', reason='literal backslash is a separator on Windows')
def test_materialized_base_checks_every_path_before_reading_a_page(base, monkeypatch):
    (base.root / 'memories/back\\slash.md').write_text('# Synthetic\n')
    sha = commit(base.root)
    calls = count_plain_git(monkeypatch)
    with pytest.raises(ValueError, match='unsafe repository path at impact base'):
        page_graph.project_memory_at_commit(sha, materialized, root=base.root)
    assert not any(call[0] == 'cat-file' for call in calls)


def test_a_wiki_below_the_top_of_its_repository_keeps_its_answers(tmp_path, proposal):
    """Git resolves ``<commit>:<path>`` from the top, whatever the folder is, and ``<commit>:./<path>`` does not."""
    root = new_repository(tmp_path / 'outer')
    wiki = root / 'inner'
    for folder, body in ((root, '# Outer\n'), (wiki, '# Inner\n')):
        (folder / 'memories/actions').mkdir(parents=True)
        (folder / 'wiki.config.yaml').write_text('paths:\n  memory_root: memories\n')
        (folder / 'memories/actions/both.md').write_text(page('action', 'both') + body)
    sha = commit(root)
    git(root, 'update-ref', 'refs/remotes/origin/main', sha)
    proposal.at(wiki)
    rel = 'memories/actions/both.md'
    outer = page('action', 'both') + '# Outer\n'
    assert audit._action_candidate_texts_by_path_at_ref(sha) == {rel: outer}
    files = page_graph.project_memory_at_commit(sha, materialized, root=wiki)
    assert files[rel] == outer.encode()
    together, alone = together_and_alone(proposal, [rel, 'inner/' + rel])
    # What a change is compared with is the page of the wiki, not the one with that path at the top.
    assert together == alone == {rel: repr(page('action', 'both') + '# Inner\n'), 'inner/' + rel: 'None'}
    (root / rel).unlink()
    sha = commit(root)
    with pytest.raises(audit.AuditPathBoundaryError, match=f'{rel}: this page could not be read'):
        audit._action_candidate_texts_by_path_at_ref(sha)
    with pytest.raises(page_graph.GitCommandError, match=f'git show {sha}:{rel}'):
        page_graph.project_memory_at_commit(sha, materialized, root=wiki)
