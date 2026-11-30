import pytest

from bactologix import lucy_draft_settings, lucy_saved_draft
from bactologix.ui_backend import dispatch
from test_native import workspace, installation, sample


def send(store, message, context=None):
    return dispatch(store, 'lucy_chat', {'message': message, 'context': context or {},
                                        'request_id': 'r'+str(hash(message)),
                                        'snapshot': {'location': 'Home', 'controls': []}})['lucy_reply']


def test_save_existing_draft_refers_to_id_and_does_not_clone(workspace, installation, sample):
    first = send(workspace, 'Create a HybAs draft for sample')
    second = send(workspace, 'Create a new HybAs draft for sample', first['context'])
    assert first['run_id'] != second['run_id']
    saved = send(workspace, 'save draft', second['context'])
    assert saved['run_id'] == second['run_id'] and 'already saved' in saved['text']
    assert len(workspace.all('runs')) == 2 and not workspace.jobs()


def test_scoped_edits_and_save_reuse_current_draft(workspace, installation, sample, monkeypatch):
    rid = send(workspace, 'Create a HybAs draft for sample')['run_id']
    operations = ['aware_off', 'polypolish_only']
    previews = []
    def preview(store, run_id, ops):
        assert run_id == rid and sorted(ops) == operations
        previews.append(run_id)
        return {'pending': {'id': rid, 'signature': '0'*64, 'operations': operations},
                'summary': 'AWARE off and Polypolish only', 'changed': True}
    applied = []
    def persist(store, pending):
        applied.append(pending['id'])
        return store.get('runs', pending['id'])
    monkeypatch.setattr(lucy_draft_settings, 'preview', preview)
    monkeypatch.setattr(lucy_draft_settings, 'save', persist)
    proposal = send(workspace, 'this is illumina only so we only need polipolish and i want aware off', {'last_run':rid})
    next_turn = send(workspace, 'turn off aware for this draft', proposal['context'])
    blocked = send(workspace, 'ok run the draft', next_turn['context'])
    assert rid in blocked['text'] and 'save draft' in blocked['text']
    assert not applied and not workspace.jobs()
    final = send(workspace, 'save draft', blocked['context'])
    assert applied == [rid] and len(previews) == 2
    assert final['run_id'] == rid and 'draft_edit' not in final['context']
    assert len(workspace.all('runs')) == 1
    rollback = send(workspace, 'discard changes', proposal['context'])
    assert 'draft_edit' not in rollback['context'] and applied == [rid]


@pytest.mark.parametrize('message', [
    "Don't turn off AWARE", 'Should I turn off AWARE?', 'What about polipolish?',
    'Turn off AWARE and delete all runs', 'Turn off AWARE and change CPU to 8',
    'Only turn off AWARE if the data passes validation',
])
def test_unmatched_clauses_cannot_stage_a_partial_edit(message):
    assert lucy_saved_draft.edits_requested(message) == []


def test_explicit_id_selects_that_draft_for_advice_and_later_checks(workspace, installation, sample):
    old = send(workspace, 'Create a HybAs draft for sample')
    new = send(workspace, 'Create a new HybAs draft for sample', old['context'])
    rid = old['run_id']
    advice = send(workspace, f'What settings can I change for {rid}?', new['context'])
    assert rid in advice['text'] and advice['context']['last_run'] == rid
    validation = send(workspace, f'validate run {rid}', new['context'])
    assert rid in validation['text'] and validation['context']['last_run'] == rid
    assert not workspace.jobs()
