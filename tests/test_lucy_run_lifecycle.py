import pytest

from bactologix import engine, lucy_run_lifecycle as lifecycle
from bactologix.ui_backend import dispatch
from test_native import installation, sample, workspace


@pytest.fixture
def draft(workspace, installation, sample):
    answer = dispatch(workspace, 'lucy_chat', {
        'message': 'Create a HybAs draft for sample', 'context': {}, 'request_id': 'example'
    })['lucy_reply']
    return workspace.get('runs', answer['run_id'])


@pytest.mark.parametrize(('message', 'action'), [
    ('ok run the draft', 'run'), ('now check enviroments', 'check-environments'),
    ('validate run', 'dry-run'), ('could you check the environments for my saved draft?', 'check-environments'),
    ('how do I run the draft?', None), ('what happens if I validate run?', None),
    ('confirm', None), ('do I need to check environments?', None),
    ('run it and delete the run', None), ('run the analysis on isolate XY', None),
])
def test_only_explicit_workflow_command(message, action):
    assert lifecycle.action_for(message) == action


def test_saved_run_target_and_validation_gates(workspace, draft):
    rid = draft['id']
    ctx = {'last_run': rid}
    decoy = {'id': 'c1', 'kind': 'button', 'run_id': 'run-elsewhere', 'run_action': 'dry-run',
             'requires_confirmation': True}
    nav = {'id': 'c2', 'kind': 'button', 'run_id': rid, 'run_action': 'open'}
    snapshot = {'controls': [decoy, nav]}
    for text in ('ok run the draft', 'now check enviroments'):
        result = lifecycle.answer(workspace, text, ctx, snapshot)
        assert 'needs successful native validation' in result['text'] and rid in result['text']
        assert 'control' not in result
    assert lifecycle.answer(workspace, 'validate run', ctx, snapshot)['control'] == {'op': 'click', 'id': 'c2'}
    only_decoy = lifecycle.answer(workspace, 'validate run', ctx, {'controls': [decoy]})
    assert 'control' not in only_decoy and only_decoy['run_id'] == rid
    button = dict(decoy, id='c7', run_id=rid)
    assert lifecycle.answer(workspace, 'validate run', ctx, {'controls': [decoy, button]})['control']['id'] == 'c7'
    unchecked = dict(button, requires_confirmation=False)
    assert 'control' not in lifecycle.answer(workspace, 'validate run', ctx, {'controls': [unchecked]})
    workspace.put('run_visibility', rid, {'id': rid, 'archived': True})
    assert 'archived' in lifecycle.answer(workspace, 'validate run', ctx, snapshot)['text']
    assert not workspace.jobs()


def test_action_receipt_is_bound_to_run_operation_and_job(workspace, draft, monkeypatch):
    rid, ctx = draft['id'], {'last_run': draft['id']}
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    native = dispatch(workspace, 'workflow', {'ids': [rid], 'action': 'dry-run', 'draft_generation': 0})
    jid = native['workflow_job_id']
    receipt = {'run_id': rid, 'run_action': 'dry-run', 'job_id': jid}
    def inspect(record):
        result = lifecycle.answer(workspace, 'validate run', ctx, {}, [record])
        assert 'control' not in result
        return result['text']
    result = inspect(receipt)
    assert jid in result and rid in result and 'queued' in result and 'passed' not in result
    for wrong in ({'run_id': 'run-decoy'}, {'run_action': 'run'}, {'job_id': 'job-unknown'}):
        assert 'couldn’t verify' in inspect({**receipt, **wrong})
    existing = lifecycle.answer(workspace, 'validate run', ctx, {})
    assert jid in existing['text'] and 'control' not in existing
    assert len(workspace.jobs()) == 1


def test_changed_generation_rejects_native_submission(workspace, draft, monkeypatch):
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    workspace.put('runs', draft['id'], {**draft, 'draft_generation': 1})
    with pytest.raises(ValueError, match='saved draft changed'):
        dispatch(workspace, 'workflow', {'ids': [draft['id']], 'action': 'dry-run', 'draft_generation': 0})
    assert not workspace.jobs()
