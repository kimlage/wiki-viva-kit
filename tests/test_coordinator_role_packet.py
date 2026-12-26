"""Synthetic opening/return handoffs, not evidence of a running T3 host."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from wiki_core.coordination_context import CoordinationBinding, ProtectedCoordinationError, prepare_packet
from wiki_core.context_packet import validate_result
from wiki_core.context_policy import PolicyError


def git(root: Path, *args: str) -> str:
    return subprocess.run(['git', '-C', str(root), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def case(tmp_path):
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'config', 'user.name', 'Synthetic')
    git(tmp_path, 'config', 'user.email', 'synthetic@example.invalid')
    (tmp_path / 'AGENTS.md').write_text('# Synthetic root rules\n')
    (tmp_path / 'index.md').write_text('# Synthetic root index\n')
    source = Path(__file__).resolve().parents[1] / '.skills/wiki-viva/reference/coordinator.md'
    target = tmp_path / '.skills/wiki-viva/reference/coordinator.md'
    target.parent.mkdir(parents=True)
    target.write_text(source.read_text(encoding='utf-8'), encoding='utf-8')
    config = {'context_access': {'.': {'owner': 'Synthetic', 'policy': {
        'read': ['self'], 'write': ['self'], 'capabilities': [], 'deny': {}, 'publication': []}}}}
    (tmp_path / 'wiki.config.yaml').write_text(yaml.safe_dump(config))
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'synthetic approved authority')
    base = git(tmp_path, 'rev-parse', 'HEAD')
    git(tmp_path, 'update-ref', 'refs/remotes/origin/main', base)
    return tmp_path, base, target


def payload(base: str, goal: str):
    return {'context_id': '.', 'approved_revision': base, 'content_revision': base,
            'entry_folder': '.', 'entry_index': 'index.md',
            'task': {'task_id': 'synthetic-action', 'goal': goal, 'output': 'result',
                     'integrator': 'synthetic-integrator', 'max_bytes': 100_000,
                     'role': 'coordinator', 'evidence': []}}


def test_open_and_resume_packet_include_approved_coordinator_contract(case):
    root, base, target = case
    binding = CoordinationBinding(('.',), 'refs/remotes/origin/main')
    for goal in ('Open coordination: documentary sender to product executor says it will not edit code',
                 'Resume coordination: documentary sender to product executor says it will not edit code',
                 'Old queued request: resume paused work'):
        packet = prepare_packet(root, binding, payload(base, goal))['packet']
        role = [entry for entry in packet['inputs'] if entry['ref'] == '.skills/wiki-viva/reference/coordinator.md']
        assert len(role) == 1 and role[0]['revision'] == base
        assert role[0]['text'] == target.read_text(encoding='utf-8')
        assert 'old queued message is not a resume authorization' in role[0]['text']
        assert 'Do not turn the coordinator into a product implementation' in role[0]['text']
        assert "A sender describing" in role[0]['text']
        assert 'Only an explicit direction from the coordinator responsible for that scope or' in role[0]['text']
        assert 'an unverified capability' in role[0]['text']
        assert 'restriction the agent imposed on itself' in role[0]['text']
        assert 'Reuse still-valid authorization' in role[0]['text']
        normalized = ' '.join(role[0]['text'].split())
        assert 'independently authorized preparation' in normalized
        assert 'An offline execution limit alone does not forbid an authorized read' in normalized
        assert 'verify reviewed input bytes and HEAD before authorized writes' in normalized
        assert 'independent review of the final SHA' in normalized
        assert "circularly block an accepted lot's closeout" in normalized
        assert 'A completed turn is not a completed delivery' in normalized
        assert "Before an external effect, recheck the owner's current acceptance conditions for the exact version and operation" in normalized
        assert 'A merge that triggers production publication is an external effect' in normalized
        assert 'authorized development, tests, review and PR preparation may continue' in normalized
        assert 'A sub-delivery or merged PR does not close a front with remaining scope or acceptance' in normalized
        assert 'After the turn ends, an authorized observer, coordinator or host checks the effective settled state' in normalized
        assert 'if no observer is available, report verification pending' in normalized
        assert 'resume the same thread' in normalized
        assert 'do not repeat the same refusal without new evidence' in normalized
        assert 'respect the runtime\'s wait, delegation and PR-watch instructions' in normalized
        assert packet['enforcement_claim'].startswith('none')
        result = {'schema_version': 'wiki.task-result/v1', 'status': 'completed',
                  'task_id': 'synthetic-action', 'context_id': '.',
                  'packet_digest': packet['packet_digest'], 'changes': [],
                  'read_coverage': {'observed_refs': packet['declared_read_set'],
                                    'missing': packet['coverage']['missing']}, 'blockers': []}
        assert validate_result(result, packet)
        result['read_coverage']['observed_refs'] = [row for row in packet['declared_read_set']
                                                   if row['ref'] != role[0]['ref']]
        with pytest.raises(PolicyError, match='every delivered input'):
            validate_result(result, packet)


def test_role_body_obeys_denies_and_cannot_use_an_old_revision(case, monkeypatch):
    from wiki_core.repository_reader import RepositoryReader
    root, base, _ = case
    binding = CoordinationBinding(('.',), 'refs/remotes/origin/main')
    config = yaml.safe_load((root / 'wiki.config.yaml').read_text())
    config['context_access']['.']['policy']['deny'] = {'read': ['self/.skills']}
    (root / 'wiki.config.yaml').write_text(yaml.safe_dump(config))
    git(root, 'add', 'wiki.config.yaml')
    git(root, 'commit', '-qm', 'synthetic deny')
    current = git(root, 'rev-parse', 'HEAD')
    git(root, 'update-ref', 'refs/remotes/origin/main', current)
    original = RepositoryReader.read
    def guarded(reader, ref, *args, **kwargs):
        if ref == '.skills/wiki-viva/reference/coordinator.md':
            pytest.fail('denied role body was opened')
        return original(reader, ref, *args, **kwargs)
    monkeypatch.setattr(RepositoryReader, 'read', guarded)
    with pytest.raises(ProtectedCoordinationError) as error:
        prepare_packet(root, binding, payload(current, 'Open coordination'))
    assert '.skills' not in str(error.value)
    old = payload(current, 'Resume coordination')
    old['content_revision'] = base
    with pytest.raises(ProtectedCoordinationError) as error:
        prepare_packet(root, binding, old)
    assert error.value.code == 'coordination_content_not_approved'


def test_integrator_receives_approved_agents_and_override_has_precedence(case):
    root, _, _ = case
    binding = CoordinationBinding(('.',), 'refs/remotes/origin/main')
    approved_text = (Path(__file__).resolve().parents[1] / 'AGENTS.md').read_text(encoding='utf-8')
    (root / 'AGENTS.md').write_text(approved_text, encoding='utf-8')
    git(root, 'add', 'AGENTS.md')
    git(root, 'commit', '-qm', 'synthetic approved integrator instructions')
    approved = git(root, 'rev-parse', 'HEAD')
    git(root, 'update-ref', 'refs/remotes/origin/main', approved)
    (root / 'AGENTS.md').write_text('synthetic unapproved worktree text\n', encoding='utf-8')

    for goal in ('Open synthetic integration', 'Resume synthetic integration'):
        request = payload(approved, goal)
        request['task']['role'] = 'executor'
        packet = prepare_packet(root, binding, request)['packet']
        mandatory = [item for item in packet['inputs'] if item['kind'] == 'mandatory']
        agents = next(item for item in mandatory if item['ref'] == 'AGENTS.md')
        assert agents['revision'] == approved and agents['text'] == approved_text
        normalized = ' '.join(agents['text'].split()).lower()
        assert 'a completed turn is not a completed delivery' in normalized
        assert "before an external effect, recheck the owner's current acceptance conditions for the exact version and operation" in normalized
        assert 'a merge that triggers production publication is an external effect' in normalized
        assert 'authorized development, tests, review and pr preparation may continue' in normalized
        assert 'a sub-delivery or merged pr does not close a front with remaining scope or acceptance' in normalized
        assert 'after the turn ends, an authorized observer, coordinator or host checks the effective settled state' in normalized
        assert 'if no observer is available, report verification pending' in normalized
        assert 'do not stop at an acknowledgement' in normalized
        assert 'wiki reconciliation' in normalized

    # An approved, nonempty override wins in that folder; neither the kit's
    # normal file nor a candidate worktree edit may be treated as selected.
    (root / 'AGENTS.md').write_text(approved_text, encoding='utf-8')
    (root / 'AGENTS.override.md').write_text('# Synthetic approved override\n', encoding='utf-8')
    git(root, 'add', 'AGENTS.override.md')
    git(root, 'commit', '-qm', 'synthetic approved instruction override')
    overridden = git(root, 'rev-parse', 'HEAD')
    git(root, 'update-ref', 'refs/remotes/origin/main', overridden)
    request = payload(overridden, 'Resume synthetic integration')
    request['task']['role'] = 'executor'
    packet = prepare_packet(root, binding, request)['packet']
    mandatory = [item for item in packet['inputs'] if item['kind'] == 'mandatory']
    assert [item['ref'] for item in mandatory] == ['AGENTS.override.md']


# A wiki without the role reads the one of the kit that runs --------------------------------------

KIT, ROLE = Path(__file__).resolve().parents[1], '.skills/wiki-viva/reference/coordinator.md'


def approve(root: Path, message: str) -> str:
    git(root, 'commit', '-qm', message)
    head = git(root, 'rev-parse', 'HEAD')
    git(root, 'update-ref', 'refs/remotes/origin/main', head)
    return head


def role_in(root: Path, approved: str):
    packet = prepare_packet(root, CoordinationBinding(('.',), 'refs/remotes/origin/main'),
                            payload(approved, 'Open coordination'))['packet']
    return packet, next(item for item in packet['inputs'] if item['ref'] == ROLE)


def test_a_wiki_without_the_role_gets_the_one_of_the_kit_and_its_own_comes_first(case):
    import wiki_core
    from wiki_core.context_policy import load_policy
    from wiki_core.context_packet import guarded_context_read
    from wiki_core.repository_reader import RepositoryReader
    root, base, target = case
    git(root, 'rm', '-rq', '.skills')
    alone = approve(root, 'synthetic removal of the copy')
    # A file that nobody approved is not the role, also when the wiki has none.
    target.parent.mkdir(parents=True)
    target.write_text('synthetic unapproved worktree text\n', encoding='utf-8')
    packet, role = role_in(root, alone)
    assert role['text'] == (KIT / ROLE).read_text(encoding='utf-8')
    assert role['origin'] == {'kind': 'kit', 'version': wiki_core.__version__, 'path': ROLE}
    assert role['revision'] == alone and {'ref': ROLE, 'section': None, 'field': None, 'revision': alone} in packet['declared_read_set']

    # Who checks the packet afterwards reads the same text, and only for this file and as a whole.
    policy = load_policy(root, alone, CoordinationBinding(('.',), 'refs/remotes/origin/main').manifest)
    reader = RepositoryReader(root, alone)
    assert guarded_context_read(reader, policy, ROLE)['content_digest'] == role['sha256']
    for ref, selectors in ((ROLE, {'section': 'coordinator'}), ('.skills/wiki-viva/SKILL.md', {})):
        with pytest.raises(ValueError):
            guarded_context_read(reader, policy, ref, **selectors)

    target.write_text('# Synthetic role of this wiki\n', encoding='utf-8')
    git(root, 'add', ROLE)
    _packet, role = role_in(root, approve(root, 'synthetic role of its own'))
    assert (role['text'], role['origin']['kind']) == ('# Synthetic role of this wiki\n', 'git')


@pytest.mark.parametrize('place', [ROLE, '.skills/wiki-viva', '.skills'])
def test_what_the_wiki_has_in_the_place_of_the_role_is_never_passed_over(case, place):
    root, _base, _target = case
    git(root, 'rm', '-rq', '.skills')
    (root / place).parent.mkdir(parents=True, exist_ok=True)
    (root / place).symlink_to('synthetic-nowhere')
    git(root, 'add', place)
    with pytest.raises(ProtectedCoordinationError):
        role_in(root, approve(root, 'synthetic link in the place of the role'))


def test_the_copy_of_the_kit_does_not_take_the_role_from_anywhere_else(case, monkeypatch):
    """The program is in the wiki: a file that its approved revision does not have is not approved."""
    from wiki_core import kit_files
    root, _base, target = case
    text = target.read_text(encoding='utf-8')
    git(root, 'rm', '-rq', '.skills')
    alone = approve(root, 'synthetic removal of the role')
    target.parent.mkdir(parents=True)
    target.write_text(text, encoding='utf-8')
    monkeypatch.setattr(kit_files, 'KIT_ROOT', root)
    with pytest.raises(ProtectedCoordinationError):
        role_in(root, alone)


@pytest.mark.parametrize('kit', ['copy in another wiki', 'version without the role'])
def test_another_wiki_with_a_copy_or_without_the_role_gives_no_role_of_the_kit(case, monkeypatch, tmp_path, kit):
    """The copy of another wiki, called with `--root` for this one, is not the kit; a missing file is no crash."""
    from wiki_core import kit_files
    root, _base, target = case
    text = target.read_text(encoding='utf-8')
    git(root, 'rm', '-rq', '.skills')
    alone = approve(root, 'synthetic removal of the role')
    program = tmp_path / 'program'
    (program / 'wiki_core').mkdir(parents=True)
    if kit == 'copy in another wiki':
        (program / 'kit.lock').write_text('managed_files: {}\n', encoding='utf-8')
        (program / ROLE).parent.mkdir(parents=True)
        (program / ROLE).write_text(text + '\nSynthetic local edit nobody approved.\n', encoding='utf-8')
    monkeypatch.setattr(kit_files, 'KIT_ROOT', program)
    with pytest.raises(ProtectedCoordinationError):
        role_in(root, alone)
