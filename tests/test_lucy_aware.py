"""Exercise native opening context through Lucy's production worker and planners."""
from uuid import uuid4

import pytest

from bactologix import lucy_aware, lucy_plan_model, lucy_tasks
from bactologix.store import Store
from bactologix.ui_backend import dispatch


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'off')
    result = Store(tmp_path / 'workspace')
    for suffix in ('one', 'two'):
        sample = {'id': 'sample-' + suffix}
        result.put('samples', sample['id'], sample)
        rid = 'run-' + suffix
        result.put('runs', rid, {'id': rid, 'sample': sample, 'tool': 'basis', 'completed': False})
    return result


def chat(store, session, cid, message, origin, **fields):
    payload = {'request_id': uuid4().hex, 'message': message, 'context': {},
               'conversation_id': cid, 'aware_origin': origin, **fields}
    lucy_tasks.handle(store, session, 'lucy_chat', payload, dispatch)
    return session['lucy-turn']['future'].result(timeout=5)['lucy_reply']


def test_opening_selection_drives_native_reads_and_rebinds(store):
    session, cid = {}, uuid4().hex
    selected = {'page': 'run', 'run_id': 'run-one', 'tab': 'overview'}
    result = chat(store, session, cid, 'what screen am I on?', selected, plan_mode=True)
    assert 'Run details' in result['text'] and 'run-one' in result['text'] and 'sample-one' in result['text']
    result = chat(store, session, cid, 'list runs for this sample', selected)
    assert 'run-one' in result['text'] and 'run-two' not in result['text']
    changed = {'page': 'samples', 'sample_id': 'sample-two', 'dialog': 'isolate'}
    second = chat(store, session, cid, 'list runs for this sample', changed, context=result['context'])
    assert 'run-two' in second['text'] and 'run-one' not in second['text']
    assert 'last_run' not in second['context']
    assert 'no longer' in chat(store, session, cid, 'what screen am I on?', {'page':'run','run_id':'run-gone'})['text']
    assert 'different selections' in chat(store, session, cid, 'what screen am I on?',
                                             {**selected, 'sample_id': 'sample-two'})['text']


def test_report_read_cannot_approve_or_leak_to_another_view_or_session(store, monkeypatch):
    from bactologix import lucy_report_reader
    calls = []
    def read_or_ask(store, request, *, attachment=None):
        calls.append((request, attachment))
        return {'text': 'Excerpt from the selected report.', 'report_attachment': {'id': request['id'],
                'sha256': request['sha256'], 'last_evidence_ids': ['R1']}}
    monkeypatch.setattr(lucy_report_reader, 'respond', read_or_ask)
    monkeypatch.setattr(lucy_plan_model, 'propose', lambda *a, **kw: pytest.fail('unintended planner dispatch'))
    session, cid = {}, uuid4().hex
    raw = {'id': 'issued-report', 'sha256': '8' * 64}
    origin = {'page': 'reports', 'report': raw}
    lucy_aware.remember_viewer(store, session, {**raw, 'name':'Selected report', 'report_sha256':raw['sha256']})
    answer = chat(store, session, cid, 'Which report is this?', origin, report_op='ask')
    assert answer['aware_orientation'] and 'Selected report' in answer['text'] and calls == []
    assert not chat(store, session, cid, 'approve plan', origin, report_op='ask', plan_mode=True)['report_attached']
    assert calls == [] and not store.jobs()
    # Report-only transport does not need or receive the workspace review context.
    assert chat(store, session, cid, 'Read this report', origin, context=None, report_op='read',
                plan_mode=True, plan_id='0'*32)['report_attached']
    assert chat(store, session, cid, 'Explain that passage', origin, context=None, report_op='ask')['report_attached']
    assert [r['op'] for r, _ in calls] == ['read', 'ask'] and calls[-1][1]['last_evidence_ids'] == ['R1']
    assert not chat(store, {}, cid, 'Explain', origin, report_op='ask')['report_attached']
    assert not chat(store, session, uuid4().hex, 'Explain', origin, report_op='ask')['report_attached']
    assert not chat(store, session, cid, 'Explain', {**origin, 'report': {**raw,'sha256':'9'*64}},
                    report_op='ask')['report_attached']
    assert len(calls) == 2 and not store.jobs()


def test_plan_receives_safe_origin_while_control_snapshot_keeps_live_target(store, monkeypatch):
    session, cid = {}, uuid4().hex
    heard = []
    def review(_store, payload):
        heard.append(payload)
        return {'text':'ok', 'context':payload['context']}
    from bactologix import lucy_plan_review
    monkeypatch.setattr(lucy_plan_review, 'handle', review)
    origin = {'page':'samples','sample_id':'sample-two','dialog':'isolate','text':'untrusted report body'}
    live = {'page_id':'jobs', 'run_id':'run-one', 'controls':[]}
    chat(store, session, cid, 'look at it', origin, plan_mode=True, snapshot=live)
    assert heard[0]['context']['sample'] == 'sample-two'
    assert heard[0]['snapshot'] == {**live, 'aware_origin':{'page':'samples','dialog':'isolate','sample_id':'sample-two'}}


@pytest.mark.parametrize('plan_mode', [False, True])
def test_unattached_report_question_explains_how_to_select_report(store, monkeypatch, plan_mode):
    monkeypatch.setattr(lucy_plan_model, 'propose', lambda *a, **kw: pytest.fail('unintended planner dispatch'))
    answer = chat(store, {}, uuid4().hex,
                  'What does my open report say? I have not selected or attached a report.',
                  {'page': 'jobs'}, plan_mode=plan_mode)
    assert answer['text'] == lucy_aware.REPORT_INSTRUCTIONS
    assert 'plan_review' not in answer
    assert lucy_aware.report_instructions('What does my report say and then start the run?') is None
