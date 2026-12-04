"""The desktop level is a privacy boundary. All model traffic here is synthetic."""
from io import BytesIO
import json
from uuid import uuid4

import pytest

from bactologix import (isolate_assistant, lucy_capacity, lucy_connection, lucy_plan_review,
                       lucy_provider, lucy_tasks)
from bactologix.store import Store
from bactologix.ui_backend import dispatch, _lucy_preferences


def never(*args, **kwargs):
    pytest.fail('Unexpected model transport')


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', isolate_assistant.DEFAULT_MODEL)
    monkeypatch.setenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', '16384')
    monkeypatch.setattr(lucy_provider, '_open', never)
    monkeypatch.setattr(isolate_assistant, '_ollama_post', never)
    return Store(tmp_path / 'workspace')


def select(store, provider, *, key=True):
    args = {'id': uuid4().hex, 'op': 'save', 'provider': provider}
    if key:
        args['key'] = 'sk-test-standalone-lucy'
    assert lucy_connection.handle_settings(store, args, {})['ok']


def chat(store, message, **extra):
    payload = dict(message=message, request_id=uuid4().hex, conversation_id=uuid4().hex,
                   context={}, turns=[], history=[], snapshot={'location': 'Activity', 'controls': []},
                   workspace_guided=True, plan_mode=True)
    session = {}
    lucy_tasks.handle(store, session, 'lucy_chat', {**payload, **extra}, dispatch)
    result = session['lucy-turn']['future'].result(timeout=10)
    return result['lucy_reply']


def cloud(store, **extra):
    payload = dict(message='Where can I see saved drafts?', request_id=uuid4().hex, cloud_question=True)
    return dispatch(store, 'lucy_chat', {**payload, **extra})['lucy_reply']


def response(value):
    message = {'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(value)}]}
    return BytesIO(json.dumps({'status': 'completed', 'output': [message]}).encode())


@pytest.mark.parametrize('level', ['offline', 'ollama', 'openai'])
def test_cloud_gesture_requires_assisted_even_with_key(store, level):
    select(store, level)
    with pytest.raises(ValueError, match='Assisted'):
        cloud(store)
    if level == 'openai':
        with pytest.raises(ValueError, match='changed'):
            chat(store, 'Help me navigate', expected_provider='assisted')


def test_assisted_can_work_without_key_and_never_falls_through(store):
    select(store, 'assisted', key=False)
    assert 'key' in cloud(store)['text'].lower()
    for extra in [dict(history=[]), dict(snapshot={}), dict(turns=[]), dict(plan_id=uuid4().hex),
                  dict(context={'target': 'anything'}), dict(cloud_question=1), dict(guided={}),
                  dict(report_op='ask'), dict(message='  ')]:
        with pytest.raises(ValueError):
            cloud(store, **extra)


def test_cloud_question_isolated_from_live_review_and_transport_retries(store, monkeypatch):
    select(store, 'assisted')
    cid = uuid4().hex
    review = chat(store, 'List jobs', conversation_id=cid)['plan_review']
    original = store.get(lucy_plan_review.RECORD, cid)
    requests = []

    def send(request, *, timeout):
        requests.append(json.loads(request.data))
        return response({'answer': 'You can ask Lucy to list drafts.', 'lookup': 'List saved drafts'})

    monkeypatch.setattr(lucy_provider, '_open', send)
    session = {}
    payload = {'message': 'Where are drafts? secret=example123 me@example.org /home/jimi/data',
               'request_id': uuid4().hex, 'cloud_question': True, 'conversation_id': cid}
    for _ in range(2):
        lucy_tasks.handle(store, session, 'lucy_chat', payload, dispatch)
        answer = session['lucy-turn']['future'].result(timeout=10)['lucy_reply']
        assert answer == {'route': 'openai', 'text': 'You can ask Lucy to list drafts.',
                          'cloud_suggestion': 'List saved drafts'}
    assert len(requests) == 1
    request = requests[0]
    assert request['store'] is False and set(request) == {'model', 'store', 'max_output_tokens', 'input', 'instructions', 'text'}
    assert request['input'] == 'Where are drafts? secret=[redacted] [email] [local path]'
    for private in (cid, review['id'], 'example123', '/home/jimi', 'me@example.org', str(store.home), 'sk-test-standalone-lucy'):
        assert private not in json.dumps(request)
    assert store.get(lucy_plan_review.RECORD, cid) == original
    observed = chat(store, 'Approve plan', conversation_id=cid, plan_id=review['id'])
    assert observed['route'] == 'basic' and 'plan_review' not in observed
    assert len(requests) == 1


@pytest.mark.parametrize('value', [
    {'answer': 'ok', 'lookup': 'Delete a run'},
    {'answer': 'ok', 'lookup': '', 'control': {'op': 'click'}},
    {'answer': '', 'lookup': 'List jobs'},
    {'answer': 'ok', 'lookup': ['List jobs']},
])
def test_untrusted_cloud_output_has_no_control_authority(store, monkeypatch, value):
    select(store, 'assisted')
    monkeypatch.setattr(lucy_provider, '_open', lambda *a, **k: response(value))
    answer = cloud(store)
    assert set(answer) == {'route', 'text', 'retryable'} and answer['retryable']
    assert 'valid help answer' in answer['text']


@pytest.mark.parametrize('level', ['ollama', 'assisted'])
@pytest.mark.parametrize('reason', ['jobs', 'busy'])
def test_worker_reports_actual_capacity_and_keeps_direct_reads(store, monkeypatch, level, reason):
    select(store, level)
    state = lucy_capacity._result(reason)
    observed = []

    def availability(bound, **kwargs):
        observed.append(bound)
        return state

    monkeypatch.setattr(lucy_capacity, '_availability', availability)
    public = _lucy_preferences(store, {'lucy_model_enabled': True})
    assert public['lucy_connection']['capacity'] == state and public['lucy_model']['plan_mode']
    observed.clear()
    for question, word in [('List saved drafts', 'draft'), ('List my samples', 'sample'),
                           ('Check resources', 'capacity'), ('List reports', 'report'),
                           ('Show the command catalogue', 'catalogue')]:
        reply = chat(store, question)
        assert reply['route'] == 'basic' and not reply.get('offer_cloud')
        assert word in reply['text'].lower()
    screen = {'location': 'Activity', 'controls': [
        {'id': 'label', 'kind': 'read', 'label': 'Page title', 'value': 'Test dashboard'},
        {'id': 'hidden', 'kind': 'field', 'label': 'Access key', 'value': 'hidden-value', 'manual': True},
    ]}
    title = chat(store, 'Read page title', snapshot=screen)
    assert title['route'] == 'basic' and title['text'] == 'Page title: Test dashboard'
    controls = chat(store, 'List available controls', snapshot=screen)
    assert 'Page title' in controls['text'] and 'hidden-value' not in json.dumps(controls)
    assert not observed
    reply = chat(store, 'Could you help me make sense of these tabs?')
    assert observed and all(bound is store for bound in observed)
    assert reply['route'] == state['state'] and state['message'] in reply['text']
    assert reply['retryable']
    assert bool(reply.get('offer_cloud')) == (level == 'assisted')
    assert not lucy_capacity.monitored() and lucy_provider.current() is None
    classic = chat(store, 'Could you help me make sense of these tabs?', plan_mode=False, workspace_guided=False,
                   snapshot={'location': 'Activity', 'controls': [{'id': 'home', 'kind': 'nav', 'label': 'Home'}]})
    assert state['message'] in classic['text'] and 'Check that Ollama' not in classic['text']


def test_local_invalid_response_offers_review_without_cloud_call(store, monkeypatch):
    select(store, 'assisted')
    monkeypatch.setattr(lucy_capacity, '_availability', lambda *a, **k: lucy_capacity._result('ready'))
    monkeypatch.setattr(isolate_assistant, '_ollama_post', lambda *a, **k: {'response': 'invalid'})
    reply = chat(store, 'Could you help me make sense of these tabs?')
    assert reply['route'] == 'ollama' and reply['offer_cloud']
    assert 'plan_review' not in reply and 'control' not in reply


def test_basic_never_uses_a_model_even_with_saved_key(store):
    select(store, 'offline')
    result = chat(store, 'Could you help me make sense of these tabs?', plan_mode=False, workspace_guided=False)
    assert result['route'] == 'basic' and not result.get('offer_cloud')
    with pytest.raises(ValueError):
        dispatch(store, 'assistant_saved_matches', {
            'rows': [{'id': 'one', 'sample': 'item', 'label': 'First', 'description': ''}],
            'question': 'Something that needs the local model'})
    assert not lucy_capacity.monitored() and lucy_provider.current() is None
