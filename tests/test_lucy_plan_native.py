"""A catalogue hit can become an action only against the exact live surface."""
import pytest

from bactologix import lucy_plan_native as native


def surface(page='overview', rows=(), dialog=''):
    return {'page_id': page, 'location': page, 'dialog_kind': dialog, 'controls': list(rows)}


def page_link(page, cid='c2'):
    return {'id': cid, 'kind': 'nav', 'label': page.title(), 'target': 'Workspace', 'nav': True, 'native_page': page}


def button(action, label, cid='c3', target='', **kwargs):
    return {'id': cid, 'kind': 'button', 'label': label, 'target': target or 'Workspace',
            'native_action': action, 'native_target_id': target, **kwargs}


def field(name, value, **overrides):
    return {'id': 'c5', 'kind': 'text', 'label': 'Search runs', 'target': 'Runs', 'native_field': name, 'value': value, **overrides}


def step(key, selector, **args):
    return native.prepare(None, {'catalog_id': key, **args}, selector)


def observed(control, view, text):
    issued = native.issue(control, view, 'test-token')
    return dict(issued, outcome=text)


def test_opens_exact_reviewed_offpage_form_then_returns_observed_outcome():
    home = surface(rows=[page_link('reports')])
    plan = step('ui:register-report', home)
    assert 'Reports' in plan['label'] and 'available' in plan['label']
    nav = native.next_step(None, plan, home, [])['control']
    past = [observed(nav, home, 'Bactologix now shows Results.')]
    reports = surface('reports', [button('register-report', 'Add existing report'),
                                  button('register-report', 'Add report', 'c4')])
    open_form = native.next_step(None, plan, reports, past)['control']
    past.append(observed(open_form, reports, 'Bactologix now shows Add an existing report.'))
    assert native.next_step(None, plan, reports, past)['status'] == 'failed'
    result = native.next_step(None, plan, surface('reports', dialog='register-report'), past)
    assert result == dict(text='Bactologix now shows Add an existing report.', status='completed', done=True)


def test_target_changes_and_wrong_or_missing_receipts_are_rejected():
    view = surface('reports', [button('open-report', 'Open', 'c1', 'R01'), button('open-report', 'Open', 'c2', 'R02')])
    with pytest.raises(ValueError, match='several'):
        step('ui:open-report', view)
    with pytest.raises(ValueError, match='exact target'):
        step('ui:open-report', surface('reports', [button('open-report', 'Open', 'c1', 'R01')]))
    plan = step('ui:open-report', view, target_id='R02')
    op = native.next_step(None, plan, view, [])['control']
    assert op['id'] == 'c2'
    issued = native.issue(op, view, 'abc')
    ack = {**issued, 'outcome': 'Opened the report viewer.'}
    assert native.matches(ack, issued, 'abc')
    for patch in ({'native_target_id': 'R01'}, {'native_plan_id': 'other'}, {'target': 'other'}, {'id': 'c1'}, {'outcome': ''}):
        assert not native.matches({**ack, **patch}, issued, 'abc')
    changed = surface('reports', [button('open-report', 'Open', 'c2', 'other')])
    assert native.next_step(None, plan, changed, [])['status'] == 'failed'


def test_fields_and_finalizing_controls_respect_native_review():
    home=surface(rows=[page_link('runs')])
    plan=step('field:run-search', home, value='R02')
    view=surface('runs', [field('run-search', '')])
    past=[observed(native.next_step(None, plan, home, [])['control'], home, 'Opened Runs.')]
    control=native.next_step(None, plan, view, past)['control']
    assert control == dict(op='set', id='c5', value='R02')
    receipt = past + [observed(control, view, 'Search applied.')]
    assert native.next_step(None, plan, view, receipt)['status'] == 'failed'
    updated = surface('runs', [field('run-search', 'R02')])
    assert native.next_step(None, plan, updated, receipt)['status'] == 'completed'
    assert native.next_step(None, step('field:run-search', view), view, [])['done']
    archive=surface('runs', [button('archive-run', 'Archive', 'c3', 'R02', requires_confirmation=True)])
    plan=step('ui:archive-run', archive, target_id='R02')
    handoff=native.next_step(None, plan, archive, [])
    assert handoff['status'] == 'manual' and 'control' not in handoff and 'R02' in handoff['text']
    sensitive=surface('configure', [field('yaml-upload', '', manual=True)])
    with pytest.raises(ValueError, match='directly'):
        step('field:yaml-upload', sensitive, value='private')
    with pytest.raises(ValueError):
        step('backend:workflow', view)
    with pytest.raises(ValueError):
        step('ui:lucy-plan-approve', view)
    inactive=surface('runs', [field('run-search', '', disabled=True)])
    assert native.next_step(None, step('field:run-search', view), inactive, [])['status'] == 'failed'
