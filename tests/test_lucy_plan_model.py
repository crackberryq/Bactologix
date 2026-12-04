"""Test the real planner prompt and response handling with a local transport double."""
import json

import pytest

from bactologix import isolate_assistant, lucy_plan_model as planner
from bactologix.store import Store


ACTIONS = {'list_samples': {'description': 'List registered isolates'},
           'save_sequence': {'description': 'Save stages and selected registered samples'}}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', isolate_assistant.DEFAULT_MODEL)
    return Store(tmp_path)


def test_proposal_preserves_recent_chat_order_exact_choices_and_prior_goal(store, monkeypatch):
    for name in ('A13', 'B13', 'C17'):
        store.put('samples', name, {'id': name, 'mode': 'illumina_only', 'path': '/not-for-the-model/reads'})
    store.put('runs', 'run-example', {'id': 'run-example', 'sample': {'id': 'B13'}, 'tool': 'hybas',
                                     'config': 'SECRET: should never be included'})
    prior = {'steps': [{'action': 'list_samples', 'args': {}}], 'request': 'What do I have?'}
    expected = {'kind': 'plan', 'steps': [{'action': 'save_sequence',
                'args': {'sample_ids': ['C17', 'B13'], 'stages': ['hybas', 'basis']}}]}
    captured = []

    def model(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        assert data['dialogue'][0]['content'] == 'First assembly, then screening.'
        assert data['conversation']['displayed'] == ['A13', 'C17', 'B13']
        assert data['conversation']['sample'] == 'B13'
        assert data['previous'] == prior
        assert set(data['tools']) == set(ACTIONS)
        assert {r['id'] for r in data['records']['samples']['items']} == {'A13', 'B13', 'C17'}
        assert '/not-for-the-model' not in prompt and 'SECRET' not in prompt
        captured.append(data['request'])
        return expected

    message = 'Same recipe for the last two in that list, just park it.'
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    reply = planner.propose(store, message, {'sample': 'B13', 'choices': ['A13', 'C17', 'B13', 'other'],
                            'displayed_count': 3}, {'location': 'Home', 'text': 'SECRET'},
                            [{'role': 'user', 'content': 'First assembly, then screening.'}],
                            actions=ACTIONS, previous=prior)
    assert captured == [message] and reply == expected
    assert not store.all('sequences') and not store.jobs()


def test_large_directory_prefer_referenced_ids_and_stay_within_model_budget(store, monkeypatch):
    names = [f'sample-{n:03d}' for n in range(160)]
    for name in names:
        store.put('samples', name, {'id': name, 'mode': 'illumina_only'})
    settings = isolate_assistant.ModelSettings('gemma4:e2b', 2200)
    monkeypatch.setattr(isolate_assistant, 'model_settings', lambda: settings)

    def model(prompt):
        assert len(prompt.encode()) <= settings.prompt_bytes
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        assert 'sample-001' in [s['id'] for s in data['records']['samples']['items']]
        assert data['records']['samples']['more'] is True
        assert data['request'] == 'Does anything exist yet for sample-001?'
        return {'kind': 'clarify', 'text': 'Should I check for reports or final assemblies?'}

    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    result = planner.propose(store, 'Does anything exist yet for sample-001?', {}, {}, [
        {'role': 'user', 'content': 'Earlier message in the conversation ' * 18} for _ in range(6)],
        actions=ACTIONS)
    assert result['kind'] == 'clarify'


@pytest.mark.parametrize('bad', [None, {'kind': 'plan', 'steps': []},
    {'kind': 'plan', 'steps': [{'action': 'exec', 'args': {}}]},
    {'kind': 'plan', 'steps': [{'action': 'list_samples', 'args': {}, 'shell': 'whoami'}]},
    {'kind': 'preview', 'text': 'Done'}])
def test_unusable_model_response_is_distinct_from_transport_failure(store, monkeypatch, bad):
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: bad)
    assert planner.propose(store, 'What have we got?', {}, {}, [], actions=ACTIONS)['kind'] == 'invalid'

    def malformed(_):
        raise ValueError('Ollama failed') from json.JSONDecodeError('bad JSON', 'x', 0)

    monkeypatch.setattr(isolate_assistant, 'local_json', malformed)
    assert planner.propose(store, 'What have we got?', {}, {}, [], actions=ACTIONS)['kind'] == 'invalid'
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'off')
    assert planner.propose(store, 'What have we got?', {}, {}, [], actions=ACTIONS)['kind'] == 'unavailable'


def test_narrative_generated_from_reviewed_settings_and_rejects_invented_id(store, monkeypatch):
    steps = [{'action': 'save_assembly_draft', 'args': {'sample_id': 'A13', 'settings': {'aware_mode': 'off'}},
              'label': 'Save a HybAs draft for A13', 'settings': [{'name': 'aware_mode', 'value': 'off'}]}]
    def model(prompt):
        data = json.loads(prompt.split('\nAPPROVAL PREVIEW\n')[1])
        assert data['steps'] == steps and data['request'] == 'Actually drop AWARE.'
        assert 'defaults where labeled' in prompt
        return {'kind': 'preview', 'text': 'I’ll save a HybAs draft for A13 with AWARE {{step1.aware_mode}}. Shall I proceed?'}

    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    result = planner.narrate(store, 'Actually drop AWARE.', {}, [], steps=steps)
    assert result['kind'] == 'preview' and 'AWARE off' in result['text']
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {
        'kind': 'preview', 'text': 'I’ll change the settings on run-ffffee.'})
    assert planner.narrate(store, 'Actually drop AWARE.', {}, [], steps=steps)['kind'] == 'invalid'
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {
        'kind': 'preview', 'text': 'I’ll use the installed default settings.'})
    assert planner.narrate(store, 'Actually drop AWARE.', {}, [], steps=steps)['kind'] == 'invalid'


def test_runtime_error_distinguishes_connection_from_invalid_model_output(store, monkeypatch):
    def disconnected(_):
        raise ValueError('The local Ollama model could not answer.') from TimeoutError()
    monkeypatch.setattr(isolate_assistant, 'local_json', disconnected)
    assert planner.propose(store, 'What have we got?', {}, {}, [], actions=ACTIONS)['kind'] == 'unavailable'


def test_assembly_proposal_uses_selected_workflow_fields_and_drops_unavailable_defaults(store, monkeypatch):
    from bactologix import lucy_plan_tools
    for sid, mode in [('S13', 'illumina_only'), ('S22', 'hybrid')]:
        store.put('samples', sid, {'id': sid, 'mode': mode})
    store.put('runs', 'run-aabb', {'id': 'run-aabb', 'sample': {'id': 'S13'}, 'tool': 'hybas'})
    calls = []

    def options(_, rid=None, *, sample=None):
        calls.append((rid, sample))
        return {'pipeline': 'hybas', 'commit': 'abc', 'read_mode': 'hybrid', 'fields': [
            {'name': 'racon_rounds', 'label': 'Racon rounds', 'active': True, 'available': True,
             'value': 3, 'default': 3},
            {'name': 'unsupported', 'available': False, 'default': 'do-not-offer'}]}

    def model(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        opts = data['assembly_options']
        assert opts['sample_id'] == 'S22' and opts['fields']['racon_rounds']['value'] == 3
        assert 'unsupported' not in opts['fields'] and 'do-not-offer' not in prompt
        return {'kind': 'plan', 'steps': [{'action': 'save_assembly_draft',
                'args': {'sample_id': 'S22', 'settings': {'racon_rounds': 1}}}]}

    monkeypatch.setattr(lucy_plan_tools, 'planning_options', options)
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    result = planner.propose(store, 'Just one Racon pass for S22 this time.',
                             {'last_run': 'run-aabb', 'sample': 'S13'}, {}, [],
                             actions=lucy_plan_tools.catalogue())
    assert calls == [(None, 'S22')]
    assert result['steps'][0]['args']['settings'] == {'racon_rounds': 1}


@pytest.mark.parametrize('story', [
    'I have already saved this draft.',
    'I’ll save a draft and then launch the run.',
    'I’ll save the draft with AWARE enabled.',
    'I’ll save a draft with two Racon passes.',
])
def test_narrator_rejects_wrong_claims_about_reviewed_effects(store, monkeypatch, story):
    step = {'action': 'save_assembly_draft', 'args': {'sample_id': 'A13'},
            'settings': [{'name': 'aware_mode', 'after': 'off'}, {'name': 'racon_rounds', 'after': 1}]}
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind':'preview','text':story})
    assert planner.narrate(store, 'save only', {}, [], steps=[step])['kind'] == 'invalid'
    assert not store.jobs()


def test_pending_new_assembly_takes_its_options_from_active_install_not_previous_saved_run(store, monkeypatch):
    from bactologix import lucy_plan_tools
    store.put('samples', 'S1', {'id': 'S1', 'mode': 'hybrid'})
    store.put('runs', 'run-old', {'id': 'run-old', 'sample': {'id': 'S1'}, 'tool': 'hybas'})
    calls = []
    def options(_, rid=None, *, sample=None):
        calls.append((rid, sample))
        return {'fields': []}
    monkeypatch.setattr(lucy_plan_tools, 'planning_options', options)
    prior = {'request': 'New draft for S1', 'steps': [
        {'action': 'save_assembly_draft', 'args': {'sample_id': 'S1'}}]}
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'clarify', 'text': 'Which mode?'})
    planner.propose(store, 'What about the polishing?', {'sample': 'S1', 'last_run': 'run-old'},
                    {'run_id': 'run-old'}, [], actions=lucy_plan_tools.catalogue(), previous=prior)
    assert calls == [(None, 'S1')]


def test_subject_resolution_and_no_invented_resource_args_with_punctuation(store, monkeypatch):
    from bactologix import lucy_plan_tools
    store.put('samples', 'River-17', {'id': 'River-17', 'mode': 'hybrid'})
    def model(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        assert data['assembly_options']['sample_id'] == 'River-17'
        return {'kind': 'save_assembly_draft', 'args': {
            'sample_id': 'River-17', 'settings': {}, 'cores': 1, 'memory_mb': 4096}}
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    result = planner.propose(store, 'Use defaults for River-17.', {}, {}, [], actions=lucy_plan_tools.catalogue())
    assert result == {'kind': 'plan', 'steps': [
        {'action': 'save_assembly_draft', 'args': {'sample_id': 'River-17'}}]}


def test_pending_new_draft_can_take_a_reviewed_symbolic_edit(store, monkeypatch):
    from bactologix import lucy_plan_tools
    store.put('samples', 'S1', {'id': 'S1', 'mode': 'hybrid'})
    prior = {'request': 'Save an assembly for S1', 'steps': [{'action': 'save_assembly_draft', 'args': {
        'sample_id': 'S1', 'cores': 4, 'settings': {'run_busco': True}}}]}
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind':'plan', 'steps': [
        {'action':'edit_assembly_draft', 'args': {'run_id':'$draft','settings':{'racon_rounds':1}}}]})
    result = planner.propose(store, 'Just do one Racon pass with that one.', {}, {}, [],
                             actions=lucy_plan_tools.catalogue(), previous=prior)
    assert result['steps'] == [{'action':'save_assembly_draft', 'args': {
        'sample_id': 'S1', 'cores': 4, 'settings': {'racon_rounds': 1, 'run_busco': True}}}]
    assert not store.all('runs')


def test_manual_retrieval_can_be_requested_without_matching_a_prefix(store, monkeypatch):
    from bactologix import lucy_manuals
    docs = [{'id': 'doc123', 'title': 'Verified document', 'excerpt': 'A statement in this build.',
             'version': 'abc123', 'pipeline': 'hybas', 'path': 'README.md', 'url': 'https://github.com/test',
             'references': [{'title':'Primary publication','url':'https://doi.org/10.1234/test'}]}]
    monkeypatch.setattr(lucy_manuals, 'retrieve', lambda *a, **kw: docs)
    turns = []
    def model(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        if not data.get('manuals'):
            return {'kind': 'read_manual', 'query': 'what this option means'}
        return {'kind': 'answer', 'text':'The document explains this option.', 'sources':['doc123']}
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    with planner.trace(lambda stage, response, elapsed: turns.append((stage, response['kind'], elapsed))):
        answer = planner.propose(store, 'Can you unpack that for me?', {}, {}, [], actions=ACTIONS)
    assert [(stage, kind) for stage, kind, _ in turns] == [('intent', 'read_manual'), ('research','answer')]
    assert all(elapsed >= 0 for _, _, elapsed in turns)
    assert answer['sources'][0]['references'] == docs[0]['references']
    assert answer['sources'][0]['excerpt'] == docs[0]['excerpt']
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'answer', 'text': 'Unsupported claim',
                                                                    'sources': ['other']})
    assert planner.propose(store, 'Why is that?', {}, {}, [], actions=ACTIONS)['kind'] == 'invalid'


def test_recent_display_order_can_be_grounded_from_a_real_assistant_list(store,monkeypatch):
    for name in ('B', 'A', 'C'):
        store.put('samples', name, {'id':name,'mode':'hybrid'})
    def model(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        assert data['conversation']['displayed'] == ['C','A']
        assert data['conversation']['positions'] == {'first':'C', 'second':'A', 'last':'A','former':'C','latter':'A'}
        return {'kind':'clarify','text':'Which metric?'}

    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    planner.propose(store, 'And the latter one?', {}, {},
                    [{'role':'assistant','content':'The relevant samples are\n1. C\n2. A'}], actions=ACTIONS)


def test_real_transport_receives_a_per_tool_object_schema_only_inside_the_planner(store, monkeypatch):
    seen = []
    def ollama(endpoint, data):
        assert endpoint == 'generate'
        seen.append(data['format'])
        return {'response': json.dumps({'kind':'plan','steps':[{'action':'list_samples','args':{}}]})}
    monkeypatch.setattr(isolate_assistant, '_ollama_post', ollama)
    planner.propose(store, 'Could you pull up the register?', {}, {}, [], actions=ACTIONS)
    root = seen[0]
    forms = root['anyOf']
    plan = next(f for f in forms if f['properties']['kind']['enum'] == ['plan'])
    allowed = plan['properties']['steps']['items']['anyOf']
    assert {step['properties']['action']['enum'][0] for step in allowed} == set(ACTIONS)
    assert all(step['properties']['args']['additionalProperties'] is False for step in allowed)
    isolate_assistant.local_json('another caller')
    assert seen[1] == 'json'


def test_full_catalogue_search_can_answer_with_a_verified_versioned_source(store, monkeypatch):
    from bactologix import lucy_plan_catalogue
    entry = lucy_plan_catalogue.search('ui:archive-run')[0]
    calls = []
    def model(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        calls.append(data)
        if 'catalogue_matches' not in data:
            return {'kind': 'discover', 'query': 'ui:archive-run'}
        return {'kind': 'answer', 'text': 'The Runs area includes an archive control.',
                'sources': [entry['source_id']]}
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    result = planner.propose(store, 'What can I do with old runs?', {}, {}, [], actions=ACTIONS)
    assert len(calls) == 2
    assert calls[1]['catalogue_matches'][0]['id'] == 'ui:archive-run'
    assert result['sources'][0]['id'] == 'catalogue:ui:archive-run'
    assert result['sources'][0]['path'] == entry['path']
    assert result['sources'][0]['version'] == entry['version']
    assert result['sources'][0]['excerpt'] == entry['description']
    assert not store.all('runs')


def test_workspace_observations_are_planned_even_when_model_initially_offers_a_manual(store, monkeypatch):
    from bactologix import lucy_plan_tools
    for sid in ('isolate1', 'isolate3'):
        store.put('samples', sid, {'id': sid})
    sent = []
    steps = [{'action': 'read_assembly_metrics', 'args': {'sample_id': sid, 'metrics': ['gc']}}
             for sid in ('isolate1', 'isolate3')]
    steps.append({'action': 'compare_measurements', 'args': {'metric': 'gc', 'left_step': 1, 'right_step': 2}})
    def transport(endpoint, request):
        sent.append(request)
        forms = [f['properties']['kind']['enum'][0] for f in request['format']['anyOf']]
        assert 'plan' in forms and 'read_manual' not in forms and 'answer' not in forms
        return {'response': json.dumps({'kind': 'plan', 'steps': steps})}
    monkeypatch.setattr(isolate_assistant, '_ollama_post', transport)
    result = planner.propose(store, 'How far apart are isolate 1 and isolate 3 on GC content?',
                             {}, {}, [], actions=lucy_plan_tools.catalogue())
    assert result['steps'] == steps and len(sent) == 1
    assert not store.jobs()


def test_model_can_supply_missing_comparison_inputs_by_exact_id(store, monkeypatch):
    from bactologix import lucy_plan_tools
    for sid in ('A', 'B'):
        store.put('samples', sid, {'id': sid})
    compare = {'action':'compare_measurements','args':{'metric':'gc','left_step':1,'right_step':2}}
    replies = iter([{'kind':'plan','steps':[compare]},
                    {'kind':'inputs','left':{'sample_id':'B'},'right':{'sample_id':'A'}}])
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: next(replies))
    result = planner.propose(store, 'How far apart are B and A on GC?', {}, {}, [], actions=lucy_plan_tools.catalogue())
    assert result['steps'] == [{'action':'read_assembly_metrics','args':{'sample_id':sid,'metrics':['gc']}}
                               for sid in ('B','A')] + [compare]
    assert not store.jobs()


def test_unchanged_proposal_surfaces_native_reason_for_an_incompatible_revision(store, monkeypatch):
    from bactologix import lucy_plan_tools
    store.put('samples','A',{'id':'A','mode':'illumina_only'})
    steps = [{'action':'save_assembly_draft','args':{'sample_id':'A'}}]
    monkeypatch.setattr(lucy_plan_tools, 'planning_options', lambda *a, **kw: {
        'fields':[{'name':'racon_rounds','label':'Racon rounds','available':True,'active':False,
                   'reason':'This stage needs Nanopore reads.'}]})
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind':'plan','steps':steps})
    result = planner.propose(store,'Change that to one Racon round.',{}, {}, [],
                             actions=lucy_plan_tools.catalogue(), previous={'steps':steps})
    assert result['kind'] == 'clarify' and 'Racon' in result['text'] and 'Nanopore' in result['text']
    assert not store.all('runs')
