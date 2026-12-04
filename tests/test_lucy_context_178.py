"""Workspace discovery and context packing, with no external model or jobs."""
import json
from types import SimpleNamespace

import pytest

from bactologix import (isolate_assistant, lucy_catalog, lucy_plan_catalogue,
                        lucy_plan_model as planner, lucy_plan_tools, lucy_sample_inventory)
from bactologix.store import Store


@pytest.mark.parametrize(('request_text', 'entry'), [
    ('check my results', 'workspace_results'),
    ('do i have any assembly rsults ready?', 'workspace_results'),
    ('isolate 13 results', 'workspace_results'),
    ('list the samples with hybas resuls', 'hybas_results'),
    ('do i have any drafts waiting?', 'list_saved_drafts'),
    ('check my drafts', 'list_saved_drafts'),
    ("how many isdolates do i have'", 'count_samples'),
    ('how many samples do i have', 'count_samples'),
    ('any re[ortd', 'workspace_results'),
    ('check recources', 'host_capacity'),
    ('open storag', 'page:storage'),
])
def test_natural_catalogue_lookups(request_text, entry):
    assert lucy_plan_catalogue.search(request_text, limit=1)[0]['id'] == entry


def test_offline_search_keeps_scope_selection_and_exact_identifiers():
    ctx = {'sample': 'Desk17', 'choices': ['Desk17', 'Desk71']}
    reply = lucy_catalog.chat('Search the catalogue for drfats', ctx)
    assert 'list_saved_drafts' in reply['text']
    assert reply['context'] == ctx and 'control' not in reply
    assert not lucy_catalog.search('drfats', group='ui_actions')
    assert not lucy_plan_catalogue.search('drfats', area='Storage')
    assert not lucy_plan_catalogue.search('page:storag')
    assert lucy_plan_catalogue.search('page:storage')[0]['id'] == 'page:storage'
    assert not lucy_catalog.lookup_suggestions('archvie run-78')
    assert lucy_plan_catalogue.suggested_reads(['list_saved_drafts'], {}) == []
    assert lucy_plan_catalogue.suggested_reads(['list_saved_drafts'], {'list_drafts': {'effect': 'write'}}) == []


def test_basic_count_spelling_never_discards_filters_or_opens_forms(tmp_path):
    store = Store(tmp_path)
    store.put('samples', 'Desk17', {'id': 'Desk17'})

    def ask(text):
        return lucy_sample_inventory.answer(store, text, {}, {}, [])

    assert '1 registered sample' in ask("how many isdolates do i have'")['text']
    assert ask('how many archived isdolates?') is None
    assert ask('how many isdolates for Desk17?') is None
    assert ask('add isdolates') is None


def test_suggested_navigation_can_only_rank_existing_pages():
    topics = lucy_catalog.lookup_suggestions('open storag')
    controls = [{'native_page': 'home', 'label': 'Home'}]
    view = {'controls': controls}
    assert planner._visible_controls(view, 'open storag', 60, topics)[0]['id'] == 'page:home'
    controls.append({'native_page': 'storage', 'label': 'Storage', 'disabled': True})
    assert planner._visible_controls(view, 'open storag', 80, topics) == [
        {'id': 'page:storage', 'label': 'Storage', 'status': ['disabled']}]


@pytest.mark.parametrize('size', [4096, 8192])
def test_live_prompt_keeps_current_view_and_numbered_choices(tmp_path, monkeypatch, size):
    store = Store(tmp_path)
    choices = ['Desk71', 'Desk17']
    for name in choices:
        store.put('samples', name, {'id': name})
    turns = [{'role': ('user', 'assistant')[i % 2], 'content': str(i) + 'x' * 399} for i in range(12)]
    turns[-1]['content'] = '1. Desk71\n2. Desk17'
    request_text = 'any re[ortd for the second one?'
    snapshot = {'location': 'Reports', 'controls': [
        {'native_action': 'all-reports', 'label': 'Reports', 'target': name, 'value': 'PRIVATE'}
        for name in choices]}
    settings = isolate_assistant.ModelSettings('local', size)
    monkeypatch.setattr(planner.lucy_provider, 'settings', lambda: settings)
    seen = []
    events = []
    monkeypatch.setattr(planner.lucy_diagnostics, 'event', lambda name, **fields: events.append((name, fields)))

    def ask(prompt, stage, schema):
        assert len(prompt.encode()) <= settings.prompt_bytes
        assert 'PRIVATE' not in prompt
        seen.append(json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1]))
        return {'kind': 'clarify', 'text': 'Which report?'}, None

    monkeypatch.setattr(planner, '_ask', ask)
    response = planner.propose(store, request_text, {'sample': 'Desk71'}, snapshot, turns,
                               actions=lucy_plan_tools.catalogue())
    assert response['kind'] == 'clarify' and not store.jobs()
    data, = seen
    assert data['request'] == request_text and list(data)[-1] == 'request'
    assert 'find_results' in data['suggested_read_tools']
    assert all(data['tools'][name]['effect'] == 'read' for name in data['suggested_read_tools'])
    assert 'catalogue_matches' not in data
    assert data['view']['location'] == 'Reports'
    assert [c['target_id'] for c in data['view']['controls']] == choices
    assert data['conversation']['sample'] == 'Desk71'
    assert data['conversation']['positions']['second'] == 'Desk17'
    assert data['dialogue'][-2:] == turns[-2:] and len(turns) == 12
    metadata = next(fields for name, fields in events if name == 'catalogue_context')
    assert metadata['controls_kept'] == 2 and metadata['dialogue_kept'] == len(data['dialogue'])
    assert metadata['suggested_read_tools'] == data['suggested_read_tools']
    assert 'Desk17' not in json.dumps(metadata)
    if size == 4096:
        assert data['earlier_dialogue_omitted'] and len(data['dialogue']) < len(turns)
    else:
        assert data['dialogue'] == turns
        assert all('description' in spec for spec in data['tools'].values())


def test_directory_narrowing_keeps_named_and_selected_rows_and_marks_partial():
    rows = [{'id': f'Desk{i}'} for i in range(35)]
    data = {'conversation': {'sample': 'Desk21'}, 'request': 'Show reports for Desk 19',
            'records': {'samples': {'items': rows, 'more': False}}}
    prompt = planner._fit('', data, SimpleNamespace(prompt_bytes=350))
    directory = json.loads(prompt)['records']['samples']
    assert directory['more'] is True
    assert {'Desk21', 'Desk19'} <= {row['id'] for row in directory['items']}


def test_oversize_live_choices_require_clarification_without_model():
    data = {'view': {'controls': [{'id': 'page:reports', 'target_id': 'Desk17'},
                                 {'id': 'page:reports', 'target_id': 'Desk71'}]},
            'request': 'Which one?'}
    assert planner._fit('', data, SimpleNamespace(prompt_bytes=90)) is None
    assert len(data['view']['controls']) == 2
    assert planner._infer(None)[1]['kind'] == 'clarify'
