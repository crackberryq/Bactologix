from unittest.mock import Mock

import pytest

from bactologix.ui_backend import dispatch
from test_native import workspace, installation, sample


def test_inventory_resumes_after_numbered_selection(workspace, installation, sample):
    names = ['isolate001TB','isolate1','isolate1_illumina_Only']
    for name in names:
        workspace.put('samples', name, dict(sample, id=name))
    ctx = {}
    def say(message):
        nonlocal ctx
        reply = dispatch(workspace,'lucy_chat',dict(request_id='m'+str(hash(message)),message=message,
                         context=ctx,snapshot=dict(location='Activity',controls=[])))['lucy_reply']
        ctx = reply['context']
        return reply['text']
    assert '0 saved drafts' in say('do i have any drafts waiting?')
    say('Create a HybAs draft for isolate1')
    assert '1 saved draft' in say('do i have any drafts?')
    assert '2. isolate1\n' in say('check current runs for isolate 1')
    result = say('2')
    assert 'run-' in result and 'isolate1 · hybas' in result


def test_semantic_lookup_retains_sample_filter_and_reads_current_draft_state(tmp_path, monkeypatch):
    from bactologix import isolate_assistant, lucy_actions
    from bactologix.store import Store

    store = Store(tmp_path / 'workspace')
    for rid, name, complete in [('run-a', 'B07-QC', False), ('run-b', 'B07-TB', False),
                                ('run-c', 'B07-QC', True), ('run-d', 'C17', False)]:
        store.put('runs', rid, {'id': rid, 'tool': 'hybas', 'sample': {'id': name}, 'completed': complete})
        store.put('samples', name, {'id': name})
    model = Mock(return_value={'op': 'capability', 'name': 'list_drafts'})
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    def ask(message, context):
        return lucy_actions.handle(store, dict(request_id='turn', message=message, context=context,
                                               snapshot={'location': 'Home', 'controls': []}), None)['lucy_reply']

    all_records = ask('Is there anything still on the drawing board?', {})
    assert '3 saved drafts' in all_records['text']
    scoped = ask('Is anything still on the drawing board for B07-QC?', {'sample': 'C17'})
    assert model.call_count == 2
    assert '1 saved draft for B07-QC' in scoped['text']
    assert 'run-a' in scoped['text'] and all(rid not in scoped['text'] for rid in ('run-b', 'run-c', 'run-d'))
    prompt = ask('Do I have any drafts for isolate 7?', {})
    assert '1. B07-QC' in prompt['text'] and '2. B07-TB' in prompt['text']
    chosen = ask('number 2 in the list', prompt['context'])
    assert 'run-b' in chosen['text'] and 'run-a' not in chosen['text'] and 'saved draft for B07-TB' in chosen['text']
    repeated = ask('list them', dict(chosen['context'], sample='C17'))
    assert 'run-b' in repeated['text'] and 'run-d' not in repeated['text']
    store.put('run_visibility', 'run-b', {'id':'run-b','archived': True})
    assert '0 saved drafts for B07-TB' in ask('list them', chosen['context'])['text']
    unsupported = ask('What was on the drawing board yesterday?', {})
    assert 'I can look up unarchived drafts' in unsupported['text'] and 'run-' not in unsupported['text']


@pytest.mark.parametrize('provider', ['offline', 'ollama'])
def test_saved_draft_count_paraphrases_use_workspace_without_a_model(tmp_path, monkeypatch, provider):
    from bactologix import isolate_assistant, lucy_connection, lucy_run_lookup
    from bactologix.store import Store

    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    store = Store(tmp_path / 'workspace')
    store.put('settings', lucy_connection.PREFERENCE, provider)
    for run_id in ('run-saved', 'run-archived'):
        store.put('runs', run_id, {'id': run_id, 'tool': 'hybas', 'sample': {'id': 'Desk-A'}})
    store.put('run_visibility', 'run-archived', {'id': 'run-archived', 'archived': True})
    original = store.all('runs')
    model = Mock(side_effect=AssertionError('Draft counts must not use a model'))
    monkeypatch.setattr(isolate_assistant, 'local_json', model)

    questions = (
        'Anything sitting in my drafts that I forgot about?',
        'Tell me whether there are any saved run drafts in this workspace.',
        'Are any of my drafts still around?',
        'How many drafts have I got saved so far?',
    )
    for index, question in enumerate(questions):
        reply = lucy_connection.chat(store, {
            'request_id': f'count-{index}', 'conversation_id': '1' * 32, 'message': question, 'context': {},
            'snapshot': {'location': 'Activity', 'controls': []},
            'plan_mode': provider == 'ollama',
        }, None)['lucy_reply']
        assert '1 saved draft.' in reply['text']
        assert 'run-saved' in reply['text'] and 'run-archived' not in reply['text']
        assert reply['route'] == 'basic'
    model.assert_not_called()
    assert store.all('runs') == original and not store.jobs()
    assert lucy_run_lookup.answer(store, 'How many drafts have I got saved so far, then start one?', {}) is None
