import pytest

from bactologix import lucy_control_planner as planner
from bactologix import lucy_workspace
from bactologix.ui_backend import dispatch
from test_native import workspace, installation, sample


def control(ident, label, kind='button', **extra):
    return dict(id=ident, label=label, kind=kind, **extra)


def turn(store, message, controls, *, context=None, history=None):
    payload = dict(request_id='test-ui-control', message=message, context=context or {},
                   snapshot={'location': 'Home', 'surface': 'workspace', 'controls': controls},
                   history=history or [])
    return dispatch(store, 'lucy_chat', payload)['lucy_reply']


def test_navigation_overrides_previous_selection_and_never_executes(workspace):
    controls = [control('opaque-1', 'Notifications'), control('opaque-2', 'Runs', 'link', nav=True)]
    for message, expected in [('Open Notifications', 'opaque-1'), ('Switch to Runs', 'opaque-2')]:
        result = turn(workspace, message, controls, context={'choices':['isolate008'], 'sample':'isolate008'})
        assert result['control'] == {'op': 'click', 'id': expected}
        assert result['context']['sample'] == 'isolate008'
        assert not workspace.jobs()


def test_multistep_routes_and_returns_only_observed_result(workspace):
    hist = [{'id':'r', 'label':'Runs', 'op':'click', 'outcome':'Opened the Runs page'}]
    goal = 'Open Runs then set Search to isolate008TB'
    result = turn(workspace, goal, [control('s', 'Search', 'search')], history=hist)
    assert result['control'] == {'op':'set', 'value':'isolate008TB', 'id':'s'}
    hist.append(dict(result['control'], label='Search', outcome='Search is isolate008TB'))
    result = turn(workspace, goal, [], history=hist)
    assert result['text'] == 'Search is isolate008TB' and 'control' not in result


def test_hidden_disabled_and_wrong_option_cannot_be_proposed(workspace, monkeypatch):
    controls = [control('secret','Password','text', manual=True, value='secret'),
                control('action','Run',disabled=True),
                control('type','Mode','select',options=[{'value':'x','label':'X','disabled':True}])]
    for step in [dict(op='set',id='secret',value='123'), dict(op='click',id='other'),
                 dict(op='set',id='type',value='x'), dict(op='click',id='action')]:
        def propose(message, snapshot, history):
            assert snapshot['controls'][0].get('value') != 'secret'
            return step
        monkeypatch.setattr(planner, 'next_step', propose)
        assert 'control' not in turn(workspace, 'Open the configuration', controls)


def test_descriptions_and_clarifications_do_not_issue_premature_actions(workspace, monkeypatch):
    controls = [control('s1','Archive',target='Run one'), control('s2','Archive',target='Run two')]
    result = turn(workspace, 'Click Archive', controls)
    assert 'Which control' in result['text'] and 'control' not in result
    def propose(message, snapshot, history):
        assert message == 'Click Archive'
        assert snapshot['clarification']['answer'] == 'Run two'
        return {'op':'click','id':'s2'}
    monkeypatch.setattr(planner, 'next_step', propose)
    continued = turn(workspace, 'Run two', controls, context=result['context'])
    assert continued['control']['id'] == 's2'
    assert 'workspace_question' not in turn(workspace, 'Cancel', controls, context=result['context'])['context']


def test_bounds_unknown_request_and_dedicated_draft(workspace, installation, sample, monkeypatch):
    monkeypatch.setattr(planner,'next_step',lambda *a, **k: {'op':'unhandled'})
    result = turn(workspace, 'Archive the earlier run', [], context={'choices':['sample']})
    assert 'control' not in result and not workspace.all('runs')
    observed = [dict(op='click', id='r', label='Runs',outcome='Opened Runs')] * 12
    assert 'Opened Runs' in turn(workspace, 'Open Runs', [], history=observed)['text']
    failed = [dict(op='click', id='r', label='Runs', outcome='The file no longer exists.', ok=False)]
    assert 'file no longer exists' in turn(workspace, 'Open the file', [], history=failed)['text']
    direct = turn(workspace, 'Create a HybAs draft for sample', [])
    assert workspace.get('runs', direct['run_id']) and 'control' not in direct and not workspace.jobs()


def test_setting_visible_folder_field_does_not_scan(workspace):
    controls = [control('path', 'Input folder', 'text')]
    reply = turn(workspace, 'Set Input folder to /tmp/example', controls)
    assert reply['control'] == {'op': 'set', 'id': 'path', 'value': '/tmp/example'}


def test_assembly_request_replaces_unrelated_question_and_updates_plan(workspace, monkeypatch, tmp_path):
    from bactologix.runs import register_sample
    register_sample(workspace, 'isolate001TB', str(tmp_path), 'illumina_only')
    monkeypatch.setattr(planner, 'next_step', lambda *a, **k: pytest.fail('Known assembly intent went to UI planner'))
    controls = [control('r', 'Runs', 'nav')]
    ctx = {'workspace_question': {'goal': 'Archive the earlier run', 'question': 'Which one?'}}
    plan = turn(workspace, 'i need to run an assmble on isolate 1', controls, context=ctx)
    assert plan['context']['planning'] and plan['context']['sample'] == 'isolate001TB'
    assert 'workspace_question' not in plan['context'] and 'run_id' not in plan
    changed = turn(workspace, 'change it to 8 cores', controls, context=plan['context'])
    reviewed = turn(workspace, 'what settings would you use?', controls, context=changed['context'])
    assert reviewed['context']['resources']['cores'] == 8
    assert '8' in reviewed['text'] and not workspace.jobs() and not workspace.all('runs')


def test_unmatched_intent_and_offline_model_give_distinct_replies(workspace, monkeypatch):
    from bactologix import isolate_assistant
    controls = [control('r', 'Runs', 'nav')]
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda *a: {'op': 'unhandled'})
    unmatched = turn(workspace, 'Could you mind the lantern?', controls)
    assert 'Home' in unmatched['text'] and 'control' not in unmatched
    def disconnected(_):
        raise ValueError('Unable to reach Ollama')
    monkeypatch.setattr(isolate_assistant, 'local_json', disconnected)
    offline = turn(workspace, 'Could you mind the lantern?', controls)
    assert 'Ollama' in offline['text'] and 'control' not in offline



def test_open_sample_dialog_does_not_take_the_current_assembly_answers(workspace, tmp_path):
    from bactologix.runs import register_sample
    from test_lucy_sample_form import form
    controls = form()
    for name in ('isolate001TB', 'isolate001QC'):
        register_sample(workspace, name, str(tmp_path), 'illumina_only')

    def ask(text, ctx):
        return dispatch(workspace, 'lucy_chat', {'request_id':'test-overlap', 'message':text,
                        'context':ctx, 'snapshot':controls})['lucy_reply']

    start = ask('i need to run an assmble on isolate 1', {})
    assert start['context']['await'] == 'isolate'
    chosen = ask('isolate001QC', start['context'])
    assert chosen['context']['sample'] == 'isolate001QC' and 'control' not in chosen
    mode = ask('Illumina', dict(chosen['context'], **{'await': 'mode'}))
    assert mode['context']['mode'] == 'illumina_only' and 'control' not in mode
    explicit = ask('Set Sample ID to AFB02', chosen['context'])
    assert explicit['control'] == {'op':'set', 'id':'c1', 'value':'AFB02'}
    assert not workspace.jobs() and not workspace.all('runs')


def test_classic_chat_reports_an_ollama_failure_for_unmatched_wording(workspace, monkeypatch):
    from bactologix import isolate_assistant

    cause = isolate_assistant.OllamaError(
        'timeout', 'Windows localhost via curl.exe', 'Ollama timed out on Windows localhost.')
    def timed_out(_prompt):
        raise cause

    monkeypatch.setattr(isolate_assistant, 'local_json', timed_out)
    reply = turn(workspace, 'Could you help me make sense of these tabs?', [control('r', 'Runs', 'nav')])
    assert reply['text'] == str(cause)
    assert 'control' not in reply
