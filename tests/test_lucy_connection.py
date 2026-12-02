"""Exercise the desktop settings channel and its use by the real Lucy worker."""
from io import BytesIO
import json
from uuid import uuid4

import pytest

from bactologix import lucy_connection, lucy_provider, lucy_tasks
from bactologix.store import Store
from bactologix.ui_backend import dispatch


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('OPENAI_API_KEY', 'unused-process-key')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'off')
    return Store(tmp_path / 'workspace')


def setting(store, session, operation, **fields):
    event = {'id': uuid4().hex, 'op': operation, **fields}
    return lucy_connection.handle_settings(store, event, session)


def response(reply):
    item = {'type': 'function_call', 'name': 'submit_lucy_reply',
            'arguments': json.dumps({'reply': reply})}
    return BytesIO(json.dumps({'status': 'completed', 'output': [item]}).encode())


def chat(store, cid, message, **fields):
    request = {'request_id': uuid4().hex, 'conversation_id': cid,
               'message': message, 'plan_mode': True, 'context': {}, 'turns': [],
               'history': [], 'snapshot': {'location': 'Activity', 'controls': []}, **fields}
    session = {}
    lucy_tasks.handle(store, session, 'lucy_chat', request, dispatch)
    return session['lucy-turn']['future'].result(timeout=10)['lucy_reply']


def test_private_key_survives_restart_rotation_and_removal(store, monkeypatch):
    requests = []
    def transport(request, *, timeout):
        requests.append(request)
        return response({'status': 'ok'})

    monkeypatch.setattr(lucy_provider, '_open', transport)
    session = {}
    public = lucy_connection.public_settings(store)
    assert public == {'provider': 'offline', 'configured': False, 'available': True, 'saved': False, 'detail': ''}
    assert not setting(store, session, 'save', provider='openai')['ok']
    assert 'Save an OpenAI API key' in setting(store, session, 'test')['message']
    assert not requests
    first = 'sk-fixture-key-for-restart'
    second = 'sk-fixture-key-for-rotation'
    assert setting(store, session, 'save', provider='openai', key=first)['ok']
    reopened = Store(store.home)
    public = lucy_connection.public_settings(reopened)
    assert public['saved'] and public['configured'] and public['provider'] == 'openai'
    assert not requests

    retryable = {'id': uuid4().hex, 'op': 'test'}
    assert lucy_connection.handle_settings(reopened, retryable, session)['ok']
    assert lucy_connection.handle_settings(reopened, retryable, session)['ok']
    assert len(requests) == 1
    assert requests[0].get_header('Authorization') == 'Bearer ' + first
    assert setting(reopened, session, 'save', provider='openai', key=second)['ok']
    assert setting(reopened, {}, 'test')['ok']
    assert len(requests) == 2 and requests[-1].get_header('Authorization') == 'Bearer ' + second
    assert not any(secret in json.dumps(session) for secret in (first, second))
    assert not any(secret.encode() in file.read_bytes() for secret in (first, second)
                   for file in reopened.home.glob('workspace.sqlite3*'))
    assert setting(reopened, session, 'remove')['ok']
    public = lucy_connection.public_settings(reopened)
    assert not public['saved'] and public['provider'] == 'offline'
    assert not setting(reopened, {}, 'test')['ok']
    assert len(requests) == 2


def test_real_worker_plans_and_approves_with_the_saved_provider(store, monkeypatch):
    secret = 'sk-fixture-provider-binding'
    assert setting(store, {}, 'save', provider='openai', key=secret)['ok']
    requests = []

    def transport(request, *, timeout):
        requests.append(request)
        payload = json.loads(request.data)
        assert request.get_header('Authorization') == 'Bearer ' + secret
        assert request.full_url == 'https://api.openai.com/v1/responses' and payload['store'] is False
        assert secret not in request.data.decode()
        if 'APPROVAL PREVIEW' in payload['input']:
            return response({'kind': 'preview', 'text': 'I’ll check for saved drafts in this workspace.'})
        return response({'kind': 'plan', 'steps': [{'action': 'list_drafts', 'args': {}}]})

    monkeypatch.setattr(lucy_provider, '_open', transport)
    cid = uuid4().hex
    proposed = chat(store, cid, 'Find the drafts waiting for me.')
    review = proposed['plan_review']
    assert 'List saved drafts' in review['steps'][0]
    request_count = len(requests)
    assert request_count >= 1 and lucy_provider.current() is None
    result = chat(store, cid, 'Approve plan', plan_id=review['id'], context=proposed['context'])
    assert 'draft' in result['text'].lower() and 'plan_review' not in result
    assert len(requests) == request_count and lucy_provider.current() is None


def test_offline_workspace_can_keep_a_key_and_answer_directly(store, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('An offline or direct lookup contacted OpenAI')
    monkeypatch.setattr(lucy_provider, '_open', unexpected)
    assert setting(store, {}, 'save', provider='offline', key='saved-for-explicit-advice')['ok']
    store.put('samples', 'example', {'id': 'example', 'path': str(store.home), 'mode': 'ont_only'})
    reply = chat(store, uuid4().hex, 'how many samples do i have', workspace_guided=True)
    assert '1 registered sample' in reply['text'].lower()
    assert setting(store, {}, 'save', provider='openai')['ok']
    reply = chat(store, uuid4().hex, 'list my samples', workspace_guided=True)
    assert 'example' in reply['text']
    other = Store(store.home.parent / 'other-workspace')
    assert lucy_connection.public_settings(other)['provider'] == 'offline'


def test_unexpected_backend_errors_never_echo_settings_input(store, monkeypatch):
    secret = 'secret-in-test-argument'
    def bad_save(key):
        raise ValueError(key)
    monkeypatch.setattr(lucy_connection.lucy_credentials, 'save', bad_save)
    session = {}
    result = setting(store, session, 'save', provider='openai', key=secret)
    assert not result['ok'] and secret not in json.dumps(session)
