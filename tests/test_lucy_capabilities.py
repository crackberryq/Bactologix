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


def test_packed_controls_share_hints_and_enforce_configured_budget(monkeypatch):
    import json
    from bactologix import lucy_control_planner as planner

    controls = [{'id': f'button-{i}', 'label': 'Résultat ' + str(i) + '💬' * 18, 'kind': 'button',
                 'native_action': 'open-methods', 'scope': 'run-' + str(i)} for i in range(150)]
    controls.append({'id': 'hidden', 'label': 'Target', 'kind': 'button', 'native_action': 'open-methods',
                     'disabled': True})
    monkeypatch.setattr(planner.lucy_catalog, 'native_hint', lambda _: 'Inspect the saved methods')
    goal = 'Could you inspect what we have recorded?'
    view = {'page': 'Workspace', 'text': '💬' * 20000, 'conversation': {'has_draft': True}}
    counts = []
    for budget in (2048, 8192, 32768):
        prompt, capabilities, candidates = planner._model_input(goal, view, controls, '', [], True, budget)
        payload = json.loads(prompt[prompt.index('{"goal":'):])
        packed = payload['view']
        assert payload['goal'] == goal and len(prompt.encode('utf-8')) <= budget
        assert packed['controls'] == [row for row, _ in candidates]
        assert len({row['id'] for row, _ in candidates}) == len(candidates)
        assert all(item['id'] != 'hidden' for _, item in candidates)
        assert len(packed['hints']) <= 1 and all(
            row['hint'] in packed['hints'] for row in packed['controls'] if 'hint' in row)
        assert capabilities == payload['capabilities']
        counts.append(len(candidates))
    assert counts[0] < counts[1] < counts[2]
    assert planner._model_input(goal, view, controls, '', [], True, 20) is None


def test_only_returned_subset_of_registered_capabilities_can_run(monkeypatch):
    from bactologix import lucy_control_planner as planner

    monkeypatch.setattr(planner.lucy_catalog, 'retrieve', lambda *args, **kwargs: {'count_samples': 'Count the register.'})
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'op': 'capability', 'name': 'list_drafts'})
    assert next_step('Is there anything still on the drawing board?', VIEW) == {'op': 'unhandled'}
