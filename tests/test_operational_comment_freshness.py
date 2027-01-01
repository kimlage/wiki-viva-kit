"""Communication capture is not documentary incorporation or factual renewal."""
import copy
import datetime as dt
import hashlib

import pytest

from wiki_core.action_transition import (
    ActionTransitionError, _parse_document, _render_document, _receipt_id, action_transition_diagnostics,
    operational_comment_receipt, transition_action_page,
)
from wiki_core.config import load_config
from tests.test_action_transition import _write_action
from tests.test_freshness_impact import repo, page, commit, paths

TODAY = dt.date(2026, 10, 27)
AT = '2026-10-27T01:00:00Z'


def comment(root, path, *, at=AT, eid='received-run-0001', **kwargs):
    return transition_action_page(root, path, 'open', recorded_at=at,
        dialogue_event=dict(event_id=eid, kind='comment', coordinator='research',
            text='Retained result received. Documentary integration remains pending.'), **kwargs)


def setup(root):
    (root / '.gitignore').write_text('data/derived/\n')
    page(root, 'index')
    page(root, 'policy', stale=True)
    action = _write_action(root, extra={'source_refs': ['policy']})
    page(root, 'consumer', stale=True, source_refs=['action-synthetic-review'])
    return action


def test_native_comment_records_real_time_without_renewing_facts(repo):
    action = setup(repo)
    base = commit(repo)
    before = action.read_text()
    comment(repo, action)
    after = action.read_text()
    old, body = _parse_document(before)
    new, new_body = _parse_document(after)
    assert new_body == body
    assert new['updated_at'] == old['updated_at'] == '2026-07-10'
    assert new['action_dialogue'][-1]['at'] == AT
    assert new['action_state_history'][-1]['at'] == AT
    assert action_transition_diagnostics(before, after) == ()


def test_comment_qualifies_whether_or_not_the_writer_kept_the_numbers_as_written(repo):
    action = setup(repo)
    fm, body = _parse_document(action.read_text())
    before = _render_document(fm, body).replace('\n---\n', '\nresolve_ref: 02071234567\n---\n', 1)
    action.write_text(before)
    comment(repo, action)
    after = action.read_text()
    assert '\nresolve_ref: 02071234567\n' in after
    earlier = after.replace('02071234567', '283457911')  # as earlier versions wrote it
    for text in (after, earlier):
        assert operational_comment_receipt(before, text)
    assert operational_comment_receipt(before, after.replace('02071234567', '0o2071234567')) is None


@pytest.mark.parametrize('empty_fields', [
    {}, {'blocked_by': []}, {'blocked_by': None}, {'blocker_reason': ''},
    {'completed_at': None}, {'completion_receipt': ''}, {'cancellation_receipt': ''},
    {'blocked_by': [], 'blocker_reason': '', 'completed_at': None,
     'completion_receipt': '', 'cancellation_receipt': ''},
])
def test_cas_comment_preserves_explicit_empty_lifecycle_fields(repo, empty_fields):
    action = setup(repo)
    fm, body = _parse_document(action.read_text())
    fm.update(empty_fields)
    fm['action_state_history'] = []
    action.write_text(_render_document(fm, body))
    before = action.read_text()
    before_sha = hashlib.sha256(before.encode()).hexdigest()
    result = comment(repo, action, expected_sha256=before_sha)
    after = action.read_text()
    actual, _ = _parse_document(after)
    assert result.changed
    assert actual['updated_at'] == fm['updated_at']
    assert all(actual.get(k, object()) == v for k, v in empty_fields.items())
    if 'blocked_by' not in empty_fields:
        assert 'blocked_by' not in actual
    receipt = actual['action_state_history'][-1]
    assert receipt['kind'] == 'comment'
    assert receipt['support_fields'] == ['action_dialogue']
    assert receipt['before_sha256'] == before_sha
    assert action_transition_diagnostics(before, after) == ()
    assert operational_comment_receipt(before, after)['receipt_id'] == receipt['receipt_id']
    with pytest.raises(ActionTransitionError, match='stale_action_revision'):
        comment(repo, action, expected_sha256=before_sha, eid='received-run-0002',
                at='2026-10-27T01:01:00Z')
    assert action.read_text() == after


def test_real_transition_still_cleans_blockers(repo):
    action = setup(repo)
    transition_action_page(repo, action, 'blocked', blocker_reason='Synthetic dependency',
        blocked_by=['source-synthetic-dependency'], recorded_at='2026-10-26T01:00:00Z')
    before = action.read_text()
    transition_action_page(repo, action, 'open',
        expected_sha256=hashlib.sha256(before.encode()).hexdigest(), recorded_at=AT)
    after = action.read_text()
    actual, _ = _parse_document(after)
    assert 'blocked_by' not in actual and 'blocker_reason' not in actual
    assert actual['updated_at'] != '2026-07-10'
    assert action_transition_diagnostics(before, after) == ()


def test_comment_does_not_preserve_contradictory_blocker(repo):
    action = setup(repo)
    fm, body = _parse_document(action.read_text())
    fm['blocked_by'] = ['source-synthetic-dependency']
    action.write_text(_render_document(fm, body))
    before = action.read_text()
    comment(repo, action, expected_sha256=hashlib.sha256(before.encode()).hexdigest())
    after = action.read_text()
    actual, _ = _parse_document(after)
    assert 'blocked_by' not in actual
    assert actual['action_state_history'][-1]['kind'] == 'contract_update'
    assert actual['updated_at'] != fm['updated_at']
    assert operational_comment_receipt(before, after) is None


def test_comment_with_factual_edit_keeps_normal_cleanup(repo):
    action = setup(repo)
    fm, body = _parse_document(action.read_text())
    fm['blocked_by'] = []
    action.write_text(_render_document(fm, body))
    before = action.read_text()
    comment(repo, action, expected_sha256=hashlib.sha256(before.encode()).hexdigest(),
            next_action='Review the updated synthetic evidence.')
    after = action.read_text()
    actual, _ = _parse_document(after)
    assert 'blocked_by' not in actual
    assert actual['next_action'] == 'Review the updated synthetic evidence.'
    assert actual['updated_at'] != fm['updated_at']
    assert actual['action_state_history'][-1]['kind'] == 'contract_update'
    assert operational_comment_receipt(before, after) is None


def test_real_state_transition_cleans_even_empty_blockers(repo):
    action = setup(repo)
    fm, body = _parse_document(action.read_text())
    fm['blocked_by'] = []
    action.write_text(_render_document(fm, body))
    before = action.read_text()
    transition_action_page(repo, action, 'in_progress',
        expected_sha256=hashlib.sha256(before.encode()).hexdigest(), recorded_at=AT,
        dialogue_event=dict(event_id='synthetic-transition-1', kind='comment',
                            coordinator='research', text='Starting work.'))
    after = action.read_text()
    actual, _ = _parse_document(after)
    assert 'blocked_by' not in actual
    assert actual['action_state'] == 'in_progress'
    assert actual['updated_at'] != fm['updated_at']
    assert action_transition_diagnostics(before, after) == ()
    assert operational_comment_receipt(before, after) is None


@pytest.mark.parametrize('field,value', [
    ('body', 'Changed asserted conclusion.'), ('owner_ref', 'person-other'),
    ('priority', 'urgent'), ('next_action', 'Execute instead of review'),
    ('source_refs', []), ('blocker_reason', 'New blocker'),
    ('updated_at', '2026-10-27'), ('action_state', 'in_progress'),
])
def test_mixed_delta_is_not_communication_only(repo, field, value):
    action = setup(repo)
    before = action.read_text()
    comment(repo, action)
    fm, body = _parse_document(action.read_text())
    if field == 'body':
        body += value
    else:
        fm[field] = value
    assert operational_comment_receipt(before, _render_document(fm, body)) is None


@pytest.mark.parametrize('tamper', ['event', 'receipt', 'before', 'payload', 'padding', 'two'])
def test_wrong_history_preimage_or_bytes_cannot_qualify(repo, tamper):
    action = setup(repo)
    before = action.read_text()
    comment(repo, action)
    fm, body = _parse_document(action.read_text())
    if tamper == 'two':
        comment(repo, action, at='2026-10-28T01:00:00Z', eid='received-run-0002')
        # A multi-comment batch is still valid history but conservatively
        # unqualified until each individual revision has been reviewed.
        assert action_transition_diagnostics(before, action.read_text()) == ()
    elif tamper == 'padding':
        action.write_text(action.read_text() + '\n')
    else:
        entry = fm['action_state_history'][-1]
        if tamper == 'event':
            fm['action_dialogue'][-1]['text'] = 'Different unbound result'
        elif tamper == 'receipt':
            entry['receipt_id'] = 'sha256:' + 'a' * 64
        elif tamper == 'before':
            entry['before_sha256'] = fm['action_dialogue'][-1]['before_sha256'] = 'a' * 64
            entry['receipt_id'] = _receipt_id(entry)
        else:
            entry['payload_sha256'] = 'a' * 64
            entry['receipt_id'] = _receipt_id(entry)
        action.write_text(_render_document(fm, body))
    assert operational_comment_receipt(before, action.read_text()) is None


def test_comment_and_lifecycle_receipts_keep_their_distinct_dates(repo):
    action = setup(repo)
    original = action.read_text()
    transition_action_page(repo, action, 'in_progress', recorded_at='2026-10-26T01:00:00Z')
    factual_date = _parse_document(action.read_text())[0]['updated_at']
    transition_action_page(repo, action, 'in_progress', recorded_at=AT,
        dialogue_event=dict(event_id='received-run-0001', kind='comment', coordinator='research', text='Received.'))
    fm, _ = _parse_document(action.read_text())
    assert fm['updated_at'] == factual_date
    assert action_transition_diagnostics(original, action.read_text()) == ()
    assert operational_comment_receipt(original, action.read_text()) is None


def test_legacy_date_renewing_comment_is_auditable_but_not_qualified(repo):
    action = setup(repo)
    before = action.read_text()
    comment(repo, action)
    fm, body = _parse_document(action.read_text())
    fm['updated_at'] = '2026-10-27'
    entry = fm['action_state_history'][-1]
    entry['kind'] = 'contract_update'
    entry['receipt_id'] = _receipt_id(entry)
    legacy = _render_document(fm, body)
    assert action_transition_diagnostics(before, legacy) == ()
    assert operational_comment_receipt(before, legacy) is None


def test_native_comment_passes_page_shape_and_keeps_temporal_receipt(repo):
    from pathlib import Path
    from wiki_core.page_types import validate_shape, load_page_type_registry
    from wiki_core.web.snapshot import build_snapshot
    action = setup(repo)
    comment(repo, action)
    fm, body = _parse_document(action.read_text())
    fm['stale_after_days'] = str(fm['stale_after_days'])
    shape = copy.deepcopy(load_page_type_registry(Path(__file__).resolve().parents[1]).page_types['action'])
    # The fixture owns its layout; a consumer may localize canonical paths.
    shape['allowed_dirs'] = ['memories/actions']
    assert validate_shape(repo, action.relative_to(repo).as_posix(), fm, body, shape) == []
    snapshot = build_snapshot(repo, load_config(repo), generated_at='2026-10-27T02:00:00Z')
    temporal = snapshot['temporal_graph.json']
    events, diagnostics = temporal['events'], temporal['diagnostics']
    matching = [e for e in events if 'page:action-synthetic-review' in e.get('subject_refs', [])]
    assert {'activity_recorded', 'receipt_recorded'} <= {e['kind'] for e in matching}
    assert not any('transition_receipt_state_preserving_kind_invalid' in d['error_codes'] for d in diagnostics)


def test_crlf_comment_separates_logical_revision_from_physical_proof(tmp_path):
    from tests.test_action_transition import _write_action
    path = _write_action(tmp_path)
    raw = path.read_bytes().replace(b'\n', b'\r\n')
    path.write_bytes(raw)
    expected = hashlib.sha256(raw).hexdigest()
    transition_action_page(tmp_path, path, 'open', expected_sha256=expected,
        recorded_at='2026-07-11T15:00:00Z', dialogue_actor='operator',
        dialogue_event={'event_id': 'synthetic-crlf-comment', 'kind': 'comment',
                        'coordinator': 'research', 'text': 'Synthetic comment received.'})
    after = path.read_bytes().decode('utf-8')
    physical = raw.decode('utf-8')
    logical = physical.replace('\r\n', '\n')
    assert action_transition_diagnostics(logical, after) == ()
    assert operational_comment_receipt(physical, after)['before_sha256'] == expected
    assert operational_comment_receipt(logical, after) is None
