from unittest.mock import Mock

import pytest

from bactologix import isolate_assistant
from bactologix.lucy_control_planner import next_step


VIEW = {'location': 'Home', 'controls': [{'kind': 'nav', 'id': 'activity', 'label': 'Activity'}]}


@pytest.mark.parametrize(('message', 'intent'), [
    ('What is the headcount in our strain collection?', 'count_samples'),
    ('Another specimen just came in. I need a place to enter its details.', 'add_samples'),
    ('I have paired reads and want to put a genome together. Where do we begin?', 'plan_assembly'),
])
def test_single_model_call_routes_paraphrases_without_arguments(monkeypatch, message, intent):
    def propose(prompt):
        assert 'workspace capability' in prompt and message in prompt
        return {'op': 'capability', 'name': intent}
    model = Mock(side_effect=propose)
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    assert next_step(message, VIEW) == {'op': 'capability', 'name': intent}
    model.assert_called_once()


@pytest.mark.parametrize('message', [
    'Press the missing button', 'Resume the assembly job', 'Save this sample now',
    'Open the settings', "Don't add the sample", 'Launch run-77', 'Set CPU limit to 8',
    'What would happen if I register another isolate?',
])
def test_model_cannot_reinterpret_explicit_controls_or_jobs(monkeypatch, message):
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'op':'capability', 'name':'add_samples'})
    assert next_step(message, VIEW) == {'op':'unhandled'}


def test_model_cannot_supply_data_to_capability_or_switch_mid_flow(monkeypatch):
    for suggestion in [
        {'op':'capability', 'name':'add_samples', 'path':'/tmp/invented'},
        {'op':'capability', 'name':'run_job'}, {'op':'capability', 'name':['plan_assembly']},
    ]:
        monkeypatch.setattr(isolate_assistant, 'local_json', lambda _, value=suggestion:value)
        assert next_step('Another specimen just arrived', VIEW) == {'op':'unhandled'}
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'op':'capability', 'name':'add_samples'})
    history = [dict(op='click', id='activity', label='Activity', outcome='Opened Activity')]
    assert next_step('Another specimen just arrived', VIEW, history) == {'op':'unhandled'}
    assert next_step('Click Activity', VIEW) == {'op':'click', 'id':'activity'}


def test_draft_advice_route_is_offered_only_with_draft_context(monkeypatch):
    def model(prompt):
        if '"draft_settings":' in prompt:
            return {'op':'capability', 'name':'draft_settings'}
        return {'op':'unhandled'}
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    message = 'Any suggestions for the configuration I have here?'
    assert next_step(message, VIEW) == {'op':'unhandled'}
    view = {**VIEW, 'conversation': {'has_draft': True, 'draft_is_saved': True}}
    assert next_step(message, view) == {'op':'capability', 'name':'draft_settings'}
