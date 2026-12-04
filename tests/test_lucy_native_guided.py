"""Exercise assembly buttons and chat against a persistent native workspace."""
from uuid import uuid4

import pytest

from bactologix import engine, isolate_assistant, lucy_assembly_advice, lucy_connection, lucy_credentials, lucy_plan_review
from bactologix.runs import parse_config
from bactologix.store import Store
from bactologix.ui_backend import dispatch
from test_lucy_plan_settings import runner
from test_native import installation, sample, workspace


class Conversation:
    def __init__(self, store):
        self.store = store
        self.cid = uuid4().hex
        self.context = {}
        self.turns = []
        self.view = None
        self.plan_id = None

    def send(self, message, **extra):
        payload = dict(plan_mode=True, workspace_guided=True, conversation_id=self.cid,
                       request_id=uuid4().hex, message=message, context=self.context,
                       history=[], turns=self.turns, plan_id=self.plan_id,
                       snapshot={'location': 'Home', 'controls': []})
        reply = dispatch(self.store, 'lucy_chat', {**payload, **extra})['lucy_reply']
        self.context = reply['context']
        self.plan_id = (reply.get('plan_review') or {}).get('id')
        self.view = reply['guided']
        self.turns += [{'role': 'user', 'content': message}, {'role': 'assistant', 'content': reply['text']}]
        return reply

    def choose(self, action, value=None):
        choice = dict(id=action)
        if self.view:
            choice['revision'] = self.view['revision']
        if value is not None:
            choice['value'] = value
        return self.send(action, guided=choice)


def test_workflow_through_workspace_buttons_and_review(workspace, runner, sample, monkeypatch):
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda *_: pytest.fail('Unexpected inference'))
    monkeypatch.setattr(engine, 'launch_worker', lambda *_: None)
    chat = Conversation(workspace)
    assert chat.choose('assembly')['guided']['actions'][0]['value'] == sample['id']
    chat.send('1')
    first = chat.plan_id
    assert first and workspace.all('runs') == []
    chat.choose('field', 'polish_mode')
    assert 'racon' not in {a.get('value') for a in chat.view['actions']}
    chat.choose('setting', 'none')
    second = chat.plan_id
    assert first != second and workspace.all('runs') == []

    chat.send('Approve plan', plan_id=second)
    saved, = workspace.all('runs')
    assert saved['sample']['id'] == sample['id'] and parse_config(saved['config'])['polish_mode'] == 'none'
    assert not workspace.jobs()
    assert 'Review and run' in {a['label'] for a in chat.view['actions']}
    chat.store = Store(workspace.home)
    edit = chat.send('turn off aware')['plan_review']
    assert edit['actions'][0]['args']['run_id'] == saved['id']
    chat.send('Approve plan', plan_id=edit['id'])
    revised, = workspace.all('runs')
    assert revised['id'] == saved['id'] and parse_config(revised['config'])['run_kraken'] is False

    launch = chat.choose('launch')['plan_review']
    assert launch['actions'][0]['action'] == 'run_checked'
    assert launch['actions'][0]['args']['run_id'] == saved['id']
    assert not workspace.jobs()
    chat.send('Approve plan', plan_id=launch['id'])
    chain, = workspace.all('run_preflight_chains')
    assert chain['run_id'] == saved['id']
    jobs = [workspace.job(jid) for jid in chain['jobs']]
    assert [j['payload']['action'] for j in jobs] == ['dry-run', 'check-environments', 'run']
    assert jobs[1]['payload']['preflight_after'] == jobs[0]['id']
    assert jobs[2]['payload']['preflight_after'] == jobs[1]['id']
    chat.send('Approve plan', plan_id=launch['id'])
    assert len(workspace.jobs()) == 3 and len(workspace.all('runs')) == 1


def test_unavailable_init_stale_button_and_explicit_approval(workspace, sample, installation):
    chat = Conversation(workspace)
    chat.choose('assembly')
    stale_revision = chat.view['revision']
    assert chat.choose('sample', sample['id'])['plan_review']['actions'][0]['action'] == 'save_assembly_draft'
    record = workspace.get(lucy_plan_review.RECORD, chat.cid)
    wrong = chat.send('sample', guided=dict(id='sample', value=sample['id'], revision=stale_revision))
    assert wrong['plan_review']['id'] == record['id']
    wrong = chat.send('Approve plan', plan_id=uuid4().hex)
    assert wrong['plan_review']['id'] == record['id'] and wrong['plan_discussion']
    assert workspace.get(lucy_plan_review.RECORD, chat.cid) == record
    with pytest.raises(ValueError):
        chat.choose('arbitrary action')
    assert not workspace.all('runs') and not workspace.jobs()
    chat.send('Cancel plan')
    workspace.put('settings', 'active-hybas', 'missing')
    reply = chat.choose('assembly')
    assert [a['id'] for a in reply['guided']['actions']] == ['workflows']
    assert 'ready HybAs' in reply['guided']['description']
    assert 'ready HybAs' in Conversation(workspace).choose('assembly')['text']


def test_offline_guidance_requires_explicit_cloud_button(workspace, runner, sample, monkeypatch):
    monkeypatch.setattr(workspace, 'channel', 'dev')
    workspace.put('settings', lucy_connection.PREFERENCE, 'offline')
    status = {'available': True, 'saved': False, 'detail': ''}
    monkeypatch.setattr(lucy_credentials, 'status', lambda: status)
    requested = []

    def advice(**arguments):
        requested.append(arguments['ask_gpt'])
        return {'message': 'Explanation', 'source': 'manual'}

    monkeypatch.setattr(lucy_assembly_advice, 'assembly_advice', advice)
    chat = Conversation(workspace)
    chat.choose('assembly')
    chat.choose('sample', sample['id'])
    assert 'ask_gpt' not in {row['id'] for row in chat.view['actions']}
    chat.choose('advice')
    assert requested == [False]
    status['saved'] = True
    for provider in ('offline', 'ollama', 'assisted'):
        workspace.put('settings', lucy_connection.PREFERENCE, provider)
        chat.send('Review plan status')
        assert 'ask_gpt' not in {row['id'] for row in chat.view['actions']}
    workspace.put('settings', lucy_connection.PREFERENCE, 'openai')
    chat.send('Review plan status')
    assert 'OpenAI' in next(row['label'] for row in chat.view['actions'] if row['id'] == 'ask_gpt')
    chat.choose('ask_gpt')
    assert requested == [False, True] and not workspace.all('runs')
