import datetime as dt
import subprocess
import sys
from pathlib import Path

import pytest

from wiki_core import action_queue
from wiki_core.action_queue import DERIVED_POINTER, read_queue
from wiki_core.action_transition import transition_action_page
from wiki_core.frontmatter import parse_frontmatter
from wiki_core.page_types import load_page_type_registry, validate_shape
from scripts import wiki_action_queue


def git(root, *args):
    return subprocess.run(['git', *args], cwd=root, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()


def setup_repo(root):
    git(root, 'init', '-q', '-b', 'main')
    git(root, 'config', 'user.email', 'test@example.org')
    git(root, 'config', 'user.name', 'Test')
    (root / '.gitignore').write_text('data/derived/\n', encoding='utf-8')
    action_dir = root / 'memories' / 'actions'
    action_dir.mkdir(parents=True)
    for key in ('a', 'b'):
        (action_dir / f'{key}.md').write_text(
            f'---\npage_type: action\npage_id: {key}\ntitle: {key}\n'
            'action_state: open\nnext_action: work\n---\n\n# Action\n', encoding='utf-8')
    (action_dir / 'pending.md').write_text('---\npage_type: index\n---\n\n' + DERIVED_POINTER + '\n', encoding='utf-8')
    git(root, 'add', '.')
    git(root, 'commit', '-qm', 'base')


def test_parallel_action_edits_merge_without_queue_conflict(tmp_path):
    setup_repo(tmp_path)
    base = git(tmp_path, 'rev-parse', 'HEAD')
    git(tmp_path, 'switch', '-qc', 'one')
    transition_action_page(tmp_path, 'memories/actions/a.md', 'in_progress', reason='First')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'one')
    git(tmp_path, 'switch', '-qc', 'two', base)
    transition_action_page(tmp_path, 'memories/actions/b.md', 'in_progress', reason='Second')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'two')
    git(tmp_path, 'merge', '--no-edit', 'one')
    rows, errors = read_queue(tmp_path, base=base)
    assert errors == []
    assert [(x['page_id'], x['state']) for x in rows] == [('a', 'in_progress'), ('b', 'in_progress')]
    assert git(tmp_path, 'diff', '--name-only', base, 'HEAD').splitlines() == [
        'memories/actions/a.md', 'memories/actions/b.md']


def test_the_fields_of_the_owner_need_no_receipt_and_survive_a_transition(tmp_path):
    """due_at with an hour, snoozed_until, waiting_on and resolve_ref, read by wiki_today.py."""
    setup_repo(tmp_path)
    base = git(tmp_path, 'rev-parse', 'HEAD')
    action = tmp_path / 'memories/actions/a.md'
    fields = ('due_at: 2026-03-20T17:40:00-05:00\nsnoozed_until: 2026-03-19\n'
              'waiting_on: person-example\nresolve_ref: tel:+15550100\n')
    transition_action_page(tmp_path, 'memories/actions/a.md', 'waiting_human', reason='Asked')
    action.write_text(action.read_text().replace('next_action: work\n', 'next_action: work\n' + fields))
    git(tmp_path, 'commit', '-qam', 'Ask the owner')
    rows, errors = read_queue(tmp_path, base=base)
    assert errors == [] and ('a', 'waiting_human') in [(row['page_id'], row['state']) for row in rows]

    base = git(tmp_path, 'rev-parse', 'HEAD')
    transition_action_page(tmp_path, 'memories/actions/a.md', 'in_progress', reason='Answered')
    git(tmp_path, 'commit', '-qam', 'Go on')
    assert read_queue(tmp_path, base=base)[1] == []
    values, _body = parse_frontmatter(action.read_text())
    assert values['due_at'] == dt.datetime.fromisoformat('2026-03-20T17:40:00-05:00')
    assert (str(values['snoozed_until']), values['waiting_on'], values['resolve_ref']) == (
        '2026-03-19', 'person-example', 'tel:+15550100')

    kit = Path(__file__).resolve().parents[1]
    shape = load_page_type_registry(kit).page_types['action']
    problems = validate_shape(kit, 'memories/actions/a.md', values, action.read_text(), shape)
    assert problems and not any(line.split(':')[0] in problem for problem in problems for line in fields.splitlines())


def test_check_rejects_lifecycle_edit_without_receipt_and_invalid_state(tmp_path):
    setup_repo(tmp_path)
    base = git(tmp_path, 'rev-parse', 'HEAD')
    action = tmp_path / 'memories/actions/a.md'
    action.write_text(action.read_text().replace('next_action: work', 'next_action: altered'))
    _, errors = read_queue(tmp_path, base=base)
    assert errors == []
    action.write_text(action.read_text().replace('action_state: open', 'action_state: in_progress'))
    _, errors = read_queue(tmp_path, base=base)
    assert any('missing_action_transition_receipt' in error for error in errors)
    action.write_text(action.read_text().replace('action_state: in_progress', 'action_state: invalid'))
    _, errors = read_queue(tmp_path, base=base)
    assert any('invalid action_state' in error for error in errors)


def test_check_rejects_duplicate_deleted_actions_and_missing_base(tmp_path):
    setup_repo(tmp_path)
    base = git(tmp_path, 'rev-parse', 'HEAD')
    action = tmp_path / 'memories/actions/a.md'
    (action.parent / 'duplicate.md').write_text(action.read_text())
    assert any('duplicate page_id' in error for error in read_queue(tmp_path, base=base)[1])
    (action.parent / 'duplicate.md').unlink()
    action.unlink()
    assert any('action missing' in error for error in read_queue(tmp_path, base=base)[1])
    assert read_queue(tmp_path, base='nonexistent')[1][-1] == 'base action inventory unavailable'


def test_base_actions_are_read_together(tmp_path, monkeypatch):
    setup_repo(tmp_path)
    for number in range(40):
        (tmp_path / f'memories/actions/ação-{number}.md').write_text(
            f'---\npage_type: action\npage_id: extra-{number}\ntitle: Extra\naction_state: open\n'
            'next_action: work\n---\n\n# Action\n', encoding='utf-8')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'more')
    asked = []
    original = action_queue.local_git_tree
    monkeypatch.setattr(action_queue, 'local_git_tree',
                        lambda root, *args, **kw: asked.append(args) or original(root, *args, **kw))
    (tmp_path / 'memories/actions/ação-7.md').unlink()
    _, errors = read_queue(tmp_path, base='HEAD')
    assert errors == ['memories/actions/ação-7.md: action missing from current inventory']
    assert len(asked) == 3  # the tree, the sizes and the texts


def test_an_action_that_is_the_same_in_the_base_is_interpreted_once(tmp_path, monkeypatch):
    setup_repo(tmp_path)
    actions = tmp_path / 'memories' / 'actions'
    changed = (actions / 'b.md').read_text(encoding='utf-8').replace('title: b', 'title: other')
    (actions / 'b.md').write_text(changed, encoding='utf-8')
    (actions / 'c.md').write_text('no header\n', encoding='utf-8')
    read = []
    original = action_queue._parse_document
    monkeypatch.setattr(action_queue, '_parse_document', lambda text: read.append(text) or original(text))
    rows, errors = read_queue(tmp_path, base='HEAD')
    # a is the same in both, b has two texts, and c is wrong only now.
    assert sorted(text.split('page_id: ')[1][0] for text in read if 'page_id: ' in text) == ['a', 'b', 'b']
    assert [row['title'] for row in rows] == ['a', 'other']
    assert [error for error in errors if 'c.md' in error] == ['memories/actions/c.md: invalid frontmatter']


def test_check_uses_common_base_when_main_advances(tmp_path, monkeypatch):
    setup_repo(tmp_path)
    git(tmp_path, 'switch', '-qc', 'candidate')
    transition_action_page(tmp_path, 'memories/actions/a.md', 'in_progress', reason='First')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'candidate')
    git(tmp_path, 'switch', '-q', 'main')
    path = tmp_path / 'memories/actions/new.md'
    path.write_text('---\npage_type: action\npage_id: new\naction_state: open\nnext_action: work\n---\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'independent action')
    git(tmp_path, 'switch', '-q', 'candidate')
    monkeypatch.setattr(wiki_action_queue, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['wiki_action_queue.py', '--check', '--base', 'main'])
    assert wiki_action_queue.main() == 0


@pytest.mark.parametrize('stale', [
    '| Ação | Estado |\n| --- | --- |\n| a | open |\n\n'
    '| Ação | Estado |\n| --- | --- |\n| a | done |',
    '- a: done',
    '| Identificador | Situação |\n| --- | --- |\n| a | done |',
    'A ação a está concluída.',
    '## Fila reconciliada\n\n| a | open |\n\n## Outra fila\n\n| a | done |',
])
def test_check_rejects_any_stale_content_beyond_pointer(tmp_path, monkeypatch, capsys, stale):
    setup_repo(tmp_path)
    queue = tmp_path / 'memories/actions/pending.md'
    queue.write_text('---\npage_type: index\n---\n\n' + DERIVED_POINTER + '\n\n' + stale + '\n')
    monkeypatch.setattr(wiki_action_queue, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['wiki_action_queue.py', '--check', '--base', 'main'])
    assert wiki_action_queue.main() == 1
    assert 'only the exact derived pointer' in capsys.readouterr().err


@pytest.mark.parametrize('metadata', ['collection:\n  members: [a]', 'actions: [a]', 'extra: stale'])
def test_pointer_rejects_materialized_or_unknown_metadata(tmp_path, metadata):
    setup_repo(tmp_path)
    queue = tmp_path / 'memories/actions/pending.md'
    queue.write_text('---\npage_type: index\n' + metadata + '\n---\n\n' + DERIVED_POINTER + '\n')
    assert any('unsupported or materialized metadata' in x for x in read_queue(tmp_path, base='main')[1])


def test_legacy_materialization_must_be_migrated_even_when_current(tmp_path):
    setup_repo(tmp_path)
    queue = tmp_path / 'memories/actions/pending.md'
    queue.write_text('---\npage_type: index\n---\n\n# Queue\n\n'
                     '## Fila reconciliada\n\n| a | open |\n| b | open |\n')
    assert any('only the exact derived pointer' in x for x in read_queue(tmp_path, base='main')[1])


def test_pointer_refuses_symlink_even_if_target_has_pointer(tmp_path):
    setup_repo(tmp_path)
    queue = tmp_path / 'memories/actions/pending.md'
    target = tmp_path / 'target.md'
    target.write_text(queue.read_text())
    queue.unlink()
    queue.symlink_to(target)
    assert 'pending queue path contains a symlink' in read_queue(tmp_path, base='main')[1]


def test_pointer_module_command_runs_from_consumer_checkout(tmp_path):
    import shutil
    from pathlib import Path

    kit_root = Path(__file__).resolve().parents[1]
    setup_repo(tmp_path)
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    (tmp_path / 'wiki.config.yaml').write_text('repo_id: synthetic\n', encoding='utf-8')
    for name in ('_common.py', 'wiki_action_queue.py'):
        shutil.copy2(kit_root / 'scripts' / name, scripts / name)
    shutil.copytree(kit_root / 'wiki_core', tmp_path / 'wiki_core',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    assert not (scripts / '__init__.py').exists()
    result = subprocess.run([sys.executable, '-m', 'scripts.wiki_action_queue', '--check',
                             '--base', 'main'], cwd=tmp_path, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    assert result.returncode == 0, result.stderr
    assert 'action queue valid: 2 active action(s)' in result.stdout


def test_the_base_has_the_actions_of_every_collection_and_of_no_other_folder(tmp_path):
    """Review of #561: a nested folder of a context counts; a folder that only holds the word in its name does not."""
    setup_repo(tmp_path)
    deep = tmp_path / 'memories/ctx/actions/sub/deep.md'
    other = tmp_path / 'memories/transactions/paid.md'
    for path, page_id in ((deep, 'deep'), (other, 'paid')):
        path.parent.mkdir(parents=True)
        path.write_text(f'---\npage_type: action\npage_id: {page_id}\ntitle: {page_id}\naction_state: open\n'
                        'next_action: work\n---\n\n# Action\n', encoding='utf-8')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'nested and other')
    rows, errors = read_queue(tmp_path, base='HEAD')
    assert errors == [] and [row['page_id'] for row in rows] == ['a', 'b', 'deep']
    deep.unlink()
    other.unlink()
    _, errors = read_queue(tmp_path, base='HEAD')
    assert errors == ['memories/ctx/actions/sub/deep.md: action missing from current inventory']
