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
