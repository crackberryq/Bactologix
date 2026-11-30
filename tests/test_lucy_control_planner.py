import json
from unittest.mock import Mock

import pytest
from bactologix import isolate_assistant
from bactologix.lucy_control_planner import next_step


def button(id, label, **extra):
    return dict(id=id, kind='button', label=label, **extra)


@pytest.fixture
def view():
    return {'surface':'page', 'location':'Home', 'controls':[
        {'id':'samples', 'kind':'nav', 'label':'Samples'},
        button('add', 'Add sample'), button('remove-a', 'Remove', target='isolate008TB'),
        button('remove-b', 'Remove', target='isolate008QC'),
        {'id':'name', 'kind':'field', 'label':'Sample ID'},
        {'id':'mode', 'kind':'select', 'label':'Read mode',
         'options':[{'label':'Illumina only','value':'illumina_only'},
                    {'label':'Nanopore','value':'ont_only','disabled': True}]},
        {'id':'advanced','kind':'checkbox','label':'Advanced settings'},
    ]}


@pytest.mark.parametrize(('message', 'expected'), [
    ('Lucy, could you go to the Samples page?', {'op':'click','id':'samples'}),
    ('click Add sample', {'op':'click','id':'add'}),
    ('set Sample ID to k1a', {'op':'set','id':'name','value':'k1a'}),
    ('set Read mode to Illumina only', {'op':'set','id':'mode','value':'illumina_only'}),
    ('Turn advanced settings on', {'op':'set','id':'advanced','value':True}),
    ('What is the Sample ID?', {'op':'read','id':'name'}),
    ('click Remove for isolate008TB', {'op':'click','id':'remove-a'}),
])
def test_offline_control_grounding(view, monkeypatch, message, expected):
    model = Mock(side_effect=AssertionError('model not needed'))
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    assert next_step(message, view) == expected


def test_duplicate_labels_disabled_select_and_manual_controls(view):
    assert next_step('click Remove', view)['op'] == 'ask'
    assert next_step('set Read mode to Nanopore', view)['op'] == 'ask'
    view['controls'][1]['manual'] = True
    assert next_step('click Add sample', view)['op'] == 'ask'
    view['controls'][1].update(manual=False, disabled=True)
    assert 'disabled' in next_step('click Add sample', view)['text']


def test_enumerated_model_steps_and_observed_result(view, monkeypatch):
    def propose(prompt):
        goal = json.loads(prompt[prompt.index('{"goal"'):])
        if goal['view']['observations']:
            return {'op':'done', 'text':'Invented completion'}
        controls = goal['view']['controls']
        return {'op':'click','id':next(c['id'] for c in controls if c['label'] == 'Samples')}
    monkeypatch.setattr(isolate_assistant, 'local_json', propose)
    assert next_step('Bring me to the isolate catalog', view) == {'op':'click','id':'samples'}
    history = [{'op':'click','id':'samples','label':'Samples','outcome':'Opened Samples.'}]
    assert next_step('Bring me to the isolate catalog', view, history) == {'op':'answer','text':'Opened Samples.'}
    assert next_step('Bring me to the isolate catalog', view, [{**history[0], 'outcome':''}])['op'] == 'ask'


def test_exact_compound_request_moves_one_observed_step_at_a_time(view, monkeypatch):
    monkeypatch.setattr(isolate_assistant, 'local_json', Mock(side_effect=AssertionError))
    message = 'open Samples then click Add sample then set Sample ID to test-01'
    observations = []
    for op, id, label, feedback in [('click','samples','Samples','Opened Samples.'),
                                    ('click','add','Add sample','Opened Add sample dialog.'),
                                    ('set','name','Sample ID','Set Sample ID to test-01.')]:
        step = next_step(message, view, observations)
        assert step['op'] == op and step['id'] == id
        observations.append(dict(step, label=label, outcome=feedback))
    assert next_step(message, view, observations)['text'] == 'Set Sample ID to test-01.'


def test_large_lists_use_all_visible_targets_before_bounding_prompt(view, monkeypatch):
    view['controls'] = [button(f'r{i}', 'Review', target=f'run-{i:03}') for i in range(700)]
    assert next_step('click Review for run-689', view)['id'] == 'r689'
    def propose(prompt):
        packed = json.loads(prompt[prompt.index('{"goal"'):])['view']['controls']
        return {'op':'click','id':next(c['id'] for c in packed if c['scope']=='run-689')}
    monkeypatch.setattr(isolate_assistant, 'local_json', propose)
    assert next_step('bring up details for run-689', view)['id'] == 'r689'


def test_hallucinated_ids_values_actions_and_writes_on_questions(view, monkeypatch):
    for proposal in ({'op':'click','id':'absent'}, {'op':'dispatch','id':'samples'},
                     {'op':'done','text':'I saved a run'}, {'op':[],'id':'samples'}):
        monkeypatch.setattr(isolate_assistant, 'local_json', lambda _, p=proposal: p)
        assert next_step('Do something', view) == {'op':'unhandled'}
    def invalid_value(prompt):
        rows = json.loads(prompt[prompt.index('{"goal"'):])['view']['controls']
        return {'op':'set','id':next(c['id'] for c in rows if c['label']=='Sample ID'), 'value':'fabricated value'}
    monkeypatch.setattr(isolate_assistant, 'local_json', invalid_value)
    assert next_step('Rename the current sample', view)['op'] == 'ask'
    assert next_step('What would happen if I rename a sample?', view)['op'] == 'unhandled'


def test_duplicate_scope_clarification_and_offline_select_correction(view, monkeypatch):
    monkeypatch.setattr(isolate_assistant, 'local_json', Mock(side_effect=AssertionError))
    view['clarification'] = {'question':'Which control?', 'answer':'the isolate008QC one'}
    assert next_step('click Remove', view) == {'op':'click','id':'remove-b'}
    view['clarification'] = {'question':'Which value?', 'answer':'Illumina only'}
    assert next_step('set Read mode to invalid mode', view) == {'op':'set','id':'mode','value':'illumina_only'}


def test_model_cannot_resolve_duplicate_target_without_grounded_identity(view, monkeypatch):
    def pick_one(prompt):
        rows = json.loads(prompt[prompt.index('{"goal"'):])['view']['controls']
        return {'op':'click','id':next(r['id'] for r in rows if r['label']=='Remove')}
    monkeypatch.setattr(isolate_assistant, 'local_json', pick_one)
    assert next_step('clean up an isolate', view)['op'] == 'ask'


def test_screen_reads_after_navigation_and_available_actions(view, monkeypatch):
    monkeypatch.setattr(isolate_assistant, 'local_json', Mock(side_effect=AssertionError))
    view['location'] = 'Runs'
    view['text'] = 'Runs\nrun-abc\nDraft'
    history = [{'op':'click','id':'runs','label':'Runs','outcome':'Opened Runs'}]
    result = next_step('show me the run status', view, history)
    assert result['op'] == 'answer' and 'run-abc' in result['text'] and 'Draft' in result['text']
    assert 'Add sample' in next_step('show available actions', view)['text']


def test_implicit_menu_navigation_does_not_complete_an_explicit_segment(view):
    history = [{'op':'click','id':'menu','label':'Workspace tools','outcome':'Menu expanded.'}]
    goal = 'open Samples then click Add sample'
    assert next_step(goal, view, history) == {'op':'click','id':'samples'}


def test_show_status_on_current_page_without_model(view, monkeypatch):
    monkeypatch.setattr(isolate_assistant, 'local_json', Mock(side_effect=AssertionError))
    view['page'] = 'Runs'
    view.pop('location')
    view['text'] = 'run-ab12\nDraft'
    assert 'run-ab12' in next_step('show me the run status', view)['text']
