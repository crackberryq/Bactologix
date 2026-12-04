"""A reviewed native control can be issued once and acknowledged only against that revision."""
from uuid import uuid4

import pytest

from bactologix import lucy_plan_review, lucy_plan_tools
from bactologix.store import Store
from bactologix.ui_backend import dispatch
from test_lucy_plan_native import button, page_link, surface
from test_native import workspace


def chat(store, cid, message, view, *, target=None, history=()):
    payload = dict(conversation_id=cid, request_id=uuid4().hex, message=message, plan_mode=True,
                   context={}, snapshot=view, turns=[], history=list(history))
    if target:
        payload['plan_id'] = target
    return dispatch(store, 'lucy_chat', payload)['lucy_reply']


def proposal(monkeypatch, *steps):
    monkeypatch.setattr(lucy_plan_review.lucy_plan_model, 'propose',
                        lambda *a, **kw: {'kind':'plan','steps':list(steps)})
    monkeypatch.setattr(lucy_plan_review.lucy_plan_model, 'narrate',
                        lambda *a, **kw: {'kind':'preview','text':'Review the steps below.'})


def action(key, **args):
    return {'action':key, 'args':args}


def test_approved_navigation_survives_duplicate_deliveries_and_checks_each_surface(workspace, monkeypatch):
    cid = uuid4().hex
    goal = action('use_native_control', catalog_id='ui:register-report')
    proposal(monkeypatch, action('search_catalogue', query='ui:register-report'), goal)
    home = surface(rows=[page_link('reports')])
    preview = chat(workspace, cid, 'Show the command then open the form.', home)
    assert 'control' not in preview and len(preview['plan_review']['actions']) == 2
    token = preview['plan_review']['id']
    approved = chat(workspace, cid, 'Approve plan', home, target=token)
    assert approved['native_plan_id'] == token and approved['control'] == dict(op='click',id='c2')
    # The host may restart between returning the click and observing navigation.
    workspace = Store(workspace.home)
    def journal():
        return workspace.get(lucy_plan_review.RECORD, cid)
    assert journal()['outcomes'][0]['catalogue_matches'][0]['id'] == 'ui:register-report'
    assert 'control' not in chat(workspace, cid, 'Approve plan', home, target=token)
    assert 'control' not in chat(workspace, cid, 'Review plan status', home, target=token)
    nav = {**journal()['native']['issued'], 'outcome':'Opened Reports.'}
    reports = surface('reports', [button('register-report', 'Add existing report')])
    with pytest.raises(ValueError, match='does not match'):
        chat(workspace, cid, 'Approve plan', reports, target=token, history=[{**nav, 'id':'c7'}])
    with pytest.raises(ValueError, match='original approved plan'):
        chat(workspace, uuid4().hex, 'Approve plan', reports, target=token, history=[nav])
    show = chat(workspace, cid, 'Approve plan', reports, target=token, history=[nav])
    assert show['control'] == dict(op='click', id='c3')
    assert 'control' not in chat(workspace, cid, 'Approve plan', reports, target=token, history=[nav])
    opened = {**journal()['native']['issued'], 'outcome':'Opened Add existing report.'}
    with pytest.raises(ValueError, match='differs'):
        chat(workspace, cid, 'Approve plan', reports, target=token, history=[{**nav,'outcome':'Changed.'}, opened])
    view = surface('reports', dialog='register-report')
    final = chat(workspace, cid, 'Approve plan', view, target=token, history=[nav, opened])
    assert 'control' not in final
    assert [r['status'] for r in final['plan_outcomes']] == ['completed', 'completed']
    assert final['plan_outcomes'][1]['text'] == opened['outcome']
    assert final == chat(workspace, cid, 'Approve plan', view, target=token, history=[nav, opened])
    assert final == chat(workspace, cid, 'Approve plan', view, target=token)


def test_failed_browser_observation_and_cancel_during_disconnect_never_reissue(workspace, monkeypatch):
    view = surface(rows=[page_link('reports')])
    proposal(monkeypatch, action('use_native_control', catalog_id='page:reports'))
    for scenario in ('failure', 'cancel'):
        cid = uuid4().hex
        target = chat(workspace, cid, 'Open Reports.', view)['plan_review']['id']
        assert 'control' in chat(workspace, cid, 'Approve plan', view, target=target)
        if scenario == 'failure':
            expected = workspace.get(lucy_plan_review.RECORD, cid)['native']['issued']
            receipt = {**expected, 'ok':False, 'outcome':'The Reports page did not open.'}
            reply = chat(workspace, cid, 'Approve plan', view, target=target, history=[receipt])
            assert receipt['outcome'] in reply['text']
        else:
            reply = chat(workspace, cid, 'Cancel plan', view, target=target)
            assert 'previously issued' in reply['text']
        assert reply['plan_outcomes'][-1]['status'] == 'failed'
        assert reply == chat(workspace, cid, 'Approve plan', view, target=target)


def test_manual_control_is_reported_as_handoff_and_never_sent(workspace, monkeypatch):
    cid = uuid4().hex
    proposal(monkeypatch, action('use_native_control', catalog_id='ui:archive-run', target_id='R02'))
    view = surface('runs', [button('archive-run', 'Archive run', 'c3', 'R02', requires_confirmation=True)])
    target = chat(workspace, cid, 'Review the archive control for R02.', view)['plan_review']['id']
    result = chat(workspace, cid, 'Approve plan', view, target=target)
    assert 'control' not in result and result['plan_outcomes'][0]['status'] == 'manual'
    assert 'R02' in result['text']


def test_native_action_is_terminal_and_requires_the_current_view(workspace):
    goal = action('use_native_control', catalog_id='page:reports')
    with pytest.raises(ValueError, match='last'):
        lucy_plan_tools.prepare(workspace, [goal, action('list_runs')], snapshot=surface())
    with pytest.raises(ValueError, match='current workspace view'):
        lucy_plan_tools.prepare(workspace, [goal])
