"""Regressions from the Lucy Lab transcript, using the real catalogue and store."""
import json

import pytest

from bactologix import isolate_assistant, lucy_plan_model as planner, lucy_plan_tools
from bactologix.store import Store


LIST = {'kind': 'plan', 'steps': [{'action': 'list_samples', 'args': {}}]}
WRITE = {'kind': 'plan', 'steps': [{'action': 'save_assembly_draft', 'args': {'sample_id': 'isolate1'}}]}
FICTITIOUS = {'kind': 'answer', 'sources': ['control:close-desktop'], 'text': 'You have 93 samples.'}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', isolate_assistant.DEFAULT_MODEL)
    store = Store(tmp_path)
    for sid, mode in [('isolate1', 'ont_only'), ('isolate3', 'illumina_only')]:
        store.put('samples', sid, {'id': sid, 'mode': mode, 'path': '/private/raw/reads'})
    return store


def simulate(monkeypatch, *outputs):
    captured = []
    responses = iter(outputs)

    def ask(prompt, stage, schema):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n')[1])
        captured.append((data, stage, schema))
        reply = next(responses)
        return (reply(data) if callable(reply) else reply), None

    monkeypatch.setattr(planner, '_ask', ask)
    return captured


@pytest.mark.parametrize('first', [FICTITIOUS, {'kind': 'discover', 'query': 'Bactologix request'},
                                    {'kind': 'clarify', 'text': 'Is there a run filter?'}, {'tool': 'list_runs'}])
def test_full_register_requires_model_to_select_the_actual_read(workspace, monkeypatch, first):
    captured = simulate(monkeypatch, first, {'tool':'list_samples'})
    reply = planner.propose(workspace, "How many isdolates do I have?", {}, {},
                            [{'role': 'user', 'content': 'Please save my draft'}],
                            actions=lucy_plan_tools.catalogue(), previous=WRITE)
    assert reply == LIST
    assert [stage for _, stage, _ in captured] == ['intent', 'repair']
    data, _, schema = captured[0]
    assert {'list_samples', 'list_runs', 'list_drafts'} <= set(data['tools'])
    assert not ({'save_assembly_draft', 'run_checked'} & set(data['tools']))
    assert 'previous' not in data and 'isolate3' not in json.dumps(data)
    assert 'list_runs' in json.dumps(schema)


def test_model_failures_never_authorize_a_default_or_supply_invented_count(workspace, monkeypatch):
    simulate(monkeypatch, FICTITIOUS, FICTITIOUS)
    reply = planner.propose(workspace, 'How many samples do we have?', {}, {}, [], actions=lucy_plan_tools.catalogue())
    assert reply['kind'] == 'clarify' and not {'steps', 'sources'} & reply.keys()
    assert '93' not in reply['text']


@pytest.mark.parametrize('message', ['How many samples have reports?', 'How many samples can a run accept?',
                                     'How do I register samples?', 'List the samples with HybAs results',
                                     'Show samples, then save a sequence'])
def test_filtered_scoped_and_how_to_questions_keep_the_general_interpreter(message):
    assert not planner._inventory_request(message)
    assert not planner.discussion_intent(message, WRITE)


@pytest.mark.parametrize('first', [{'kind': 'discover', 'query': 'Bactologix request'},
                                    {'kind': 'chat', 'text': 'You currently have two registered specimens.'}])
def test_unfamiliar_live_question_cannot_be_answered_by_irrelevant_catalogue(workspace, monkeypatch, first):
    captures = simulate(monkeypatch, first, LIST)
    reply = planner.propose(workspace, 'Give me a headcount of registered specimens.', {}, {}, [],
                            actions=lucy_plan_tools.catalogue())
    assert reply == LIST
    assert 'Close desktop' not in json.dumps(captures[-1][0].get('catalogue_matches', []))
    assert '"answer"' not in json.dumps(captures[-1][2])


def test_strategy_for_both_receives_real_separate_read_modes(workspace, monkeypatch):
    wording = 'I WANNA RUN ASSMBKLY FOR BOTH WHATS THE BEST POLISH STRATEGY FOR EACH'
    sentence = 'The polishing guide describes different defaults for isolate1 and isolate3.'
    def grounded(data):
        assert data['topics'] == ['polish']
        assert {r['id']: r['read_mode'] for r in data['selected_inputs']} == {
            'isolate1': 'ont_only', 'isolate3': 'illumina_only'}
        assert '/private/' not in json.dumps(data)
        return {'kind': 'answer', 'text': sentence, 'sources': [data['manuals'][0]['id']]}

    simulate(monkeypatch, grounded)
    reply = planner.propose(workspace, wording, {'choices': ['isolate3','isolate1'], 'displayed_count': 2},
                            {}, [], actions=lucy_plan_tools.catalogue())
    assert reply['kind'] == 'answer' and reply['text'] == sentence and reply['discussion']
    assert reply['sources'] and not workspace.jobs() and not workspace.all('runs')


def test_multitopic_discussion_repairs_a_repeated_write_without_granting_it(workspace, monkeypatch):
    wording = 'HOW ABOUT NEDAka olipoolish and aware and what do we do with the swap?'
    previous = {**WRITE, 'settings_evidence': [{'sample_id':'isolate1', 'settings':{
        'aware_mode':{'value':'aware', 'source':'installed default','applicable':True}}}]}
    def explain(data):
        assert set(data['topics']) == {'medaka', 'polypolish', 'aware', 'swap'}
        assert data['reviewed_options'] == previous['settings_evidence']
        assert set(t for p in data['manuals'] for t in p['topics']) == set(data['topics'])
        return {'topics': {'medaka':'Medaka depends on the input type.', 'polypolish':'The Polypolish guide describes its applicable read types.',
                           'aware':'AWARE controls the stopping point.', 'swap':'Current swap capacity needs a resource check.'}}

    captured = simulate(monkeypatch, WRITE, explain)
    reply = planner.propose(workspace, wording, {}, {}, [], actions=lucy_plan_tools.catalogue(), previous=previous)
    assert reply['kind'] == 'answer' and reply['discussion'] and len(reply['sources']) >= 3
    assert 'steps' not in reply and all('"plan"' not in json.dumps(schema) for _,_,schema in captured)
    assert not workspace.all('runs') and not workspace.jobs()


def test_repeated_write_returns_attributed_passages(workspace, monkeypatch):
    simulate(monkeypatch, WRITE, WRITE)
    reply = planner.propose(workspace, 'How about Medaka, Polypolish, AWARE and swap?', {}, {}, [],
                            actions=lucy_plan_tools.catalogue(), previous=WRITE)
    assert reply['kind'] == 'answer' and reply['discussion']
    assert 'could not verify' in reply['text'] and 'steps' not in reply
    for term in ('Medaka','Polypolish','AWARE','swap'):
        assert term.casefold() in reply['text'].casefold()
    assert all(p['excerpt'] and p['path'] for p in reply['sources'])


def test_repair_rejects_a_claim_to_know_the_hosts_swap(workspace, monkeypatch):
    def made_up(data):
        return {'topics':{'aware':'AWARE is a draft setting.', 'swap':'Your machine has 72 GB of swap.'}}
    def corrected(data):
        return {'topics':{'aware':'The AWARE guide explains the stopping point.', 'swap':'A resource check is needed to measure host swap.'}}
    traces = simulate(monkeypatch, made_up, corrected)
    reply = planner.propose(workspace, 'What about AWARE and swap?', {}, {}, [],
                            actions=lucy_plan_tools.catalogue(), previous=WRITE)
    assert len(traces) == 2 and reply['kind'] == 'answer'
    assert '72 GB' not in reply['text'] and 'resource check' in reply['text']


def test_pending_draft_scopes_manuals_and_explicit_pipeline_overrides_it(workspace, monkeypatch):
    from bactologix import lucy_manuals
    observed = []
    def passages(_store, message, *, context, byte_budget):
        observed.append(context)
        return ['aware'], []
    monkeypatch.setattr(lucy_manuals, 'advice_sources', passages)
    for wording in ('What about AWARE?', 'What about AWARE in BaSIS?'):
        planner.propose(workspace, wording, {'last_run':'run-unrelated'}, {}, [],
                        actions=lucy_plan_tools.catalogue(), previous=WRITE)
    assert [context['tool'] for context in observed] == ['hybas', 'basis']
    assert all('last_run' not in context for context in observed)
