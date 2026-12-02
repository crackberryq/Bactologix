"""Lucy's actual backend trace can be compared to what was shown in the browser."""
import json
from time import monotonic
from uuid import uuid4

import pytest

from bactologix import lucy_diagnostics as diagnostics, lucy_tasks
from bactologix.store import Store
from bactologix.ui_backend import dispatch


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'off')
    return Store(tmp_path / 'workspace')


def dump(session, store, turns=(), **options):
    result = diagnostics.export(session, store, {'id': uuid4().hex, 'turns': list(turns), **options})
    assert result['type'] == 'application/x-ndjson' and result['name'].endswith('.jsonl')
    return [json.loads(line) for line in result['text'].splitlines()]


def test_native_worker_trace_covers_local_route_with_no_model_and_deduplicates_poll(store):
    store.put('samples', 'example', {'id':'example', 'path':'/srv/private/sample', 'mode':'ont_only'})
    session = {}
    origin, request = uuid4().hex, uuid4().hex
    payload = {'request_id':request, 'origin_turn_id':origin, 'message':'how many samples do i have', 'context':{},
               'snapshot':{'page_id':'home', 'text':'private page body', 'controls':[]}}
    lucy_tasks.handle(store, session, 'lucy_chat', payload, dispatch)
    result = session['lucy-turn']['future'].result(timeout=10)
    assert lucy_tasks.handle(store, session, 'lucy_poll', {'request_id':request}, dispatch) == result
    rendered = [{'id':origin, 'transport_id':request, 'status':'done', 'message':payload['message'],
                 'reply':result['lucy_reply']['text']}]
    rows = dump(session, store, rendered, total_turns=101)
    assert rows[0]['schema_version'] == 1 and len(rows[0]['catalogue_sha256']) == 64
    assert rows[0]['dropped_chat_turns'] == 100
    assert [r['event'] for r in rows] == ['session','turn_started','route','turn_finished','chat_turn']
    assert rows[2]['handler'] == 'sample_inventory'
    assert rows[1]['page'] == 'home' and rows[1]['mode'] == 'classic'
    assert rows[3]['duration_ms'] >= 0 and '1 registered sample' in rows[-1]['reply']
    assert all(r['turn_id']==origin and r['request_id']==request for r in rows[1:])
    assert 'private' not in json.dumps(rows)
    assert dump({}, store)[1:] == []
    assert dump(session, Store(store.home.parent / 'other'))[1:] == []


def test_redacted_observations_and_model_proposals(store):
    rid, pid = uuid4().hex, uuid4().hex
    log = diagnostics.SessionLog((str(store.home), store.channel))
    session = {'lucy-diagnostics':log}
    secret = 'sk-proj-NOT-A-REAL-TEST-SECRET'
    msg = f'question\nAuthorization: Bearer {secret}\nCookie: session=alpha; refresh=bravo\nMore text'
    sample = {'action':'save_downstream_draft', 'args':{'sample_id':'sample1', 'reference_id':'descriptors',
              'password':'should-not-export', 'source_paths':['/private/foo.fasta']}, 'thinking':'ignore-raw-thinking'}
    with diagnostics.turn(log, {'message':msg, 'request_id':rid, 'context':{}, 'plan_id':pid,
                               'history':[{'op':'set','id':'native-control','value':'hidden form value',
                                           'outcome':'selected /a/private file.fasta'}]}):
        with diagnostics.model_call('openai','public-model'):
            diagnostics.model_result('intent', {'kind':'plan', 'steps':[sample],
                                                'reasoning':'private model internals'}, .02)
        diagnostics.event('approval', plan_id=pid, decision='approved')
        diagnostics.finished({'lucy_reply':{'text':'1 job queued', 'plan_review':{'id':pid, 'actions':[sample]},
                              'plan_outcomes':[{'action':'save_downstream_draft','status':'queued','text':'1 job queued'}]}}, monotonic())
    displayed = [{'id':rid,'message':msg,'status':'done', 'reply':r"opened C:\Users\Jimi\private data\x.txt"}]
    rows = dump(session, store, displayed)
    encoded = json.dumps(rows)
    for forbidden in (secret,'alpha','bravo','Jimi','private file','should-not-export','private model internals',
                      'source_paths','private/foo','raw-thinking','hidden form value'):
        assert forbidden not in encoded
    assert '[redacted]' in encoded and '[path]' in encoded
    by_kind = {r['event']:r for r in rows}
    assert by_kind['model_response']['steps'][0]['args'] == {'sample_id':'sample1','reference_id':'descriptors'}
    assert by_kind['model_response']['duration_ms'] == 20
    assert by_kind['model_call']['provider'] == 'openai'
    assert by_kind['approval']['decision'] == 'approved'
    assert by_kind['tool_result']['status'] == 'queued'
    assert by_kind['plan_preview']['plan_id'] == pid


def test_failed_turn_keeps_error_and_inflight_export_is_a_snapshot(store):
    rid = uuid4().hex
    session = {}
    log = diagnostics.session_log(session, store)
    with pytest.raises(RuntimeError):
        with diagnostics.turn(log, {'request_id':rid,'message':'WHY now?', 'context':{}}):
            assert dump(session, store)[-1]['event'] == 'turn_started'
            with diagnostics.model_call('openai','test-model'):
                raise RuntimeError('OpenAI returned HTTP 401. API key: sample-secret')
    rows = dump(session, store)
    assert rows[-1]['event'] == 'turn_failed' and rows[-1]['error_type'] == 'RuntimeError'
    assert '401' in rows[-1]['error'] and 'sample-secret' not in json.dumps(rows)
    assert rows[-2]['event'] == 'model_call_finished' and rows[-2]['status'] == 'failed'


@pytest.mark.parametrize('message', [
    '>example\nMTSKTDDALAGTPRGL\n', 'FASTQ: @read\nAACGTATGC\n+\n123456789',
    '-----BEGIN OPENSSH PRIVATE KEY-----\nnot-a-key', 'data:application/octet-stream;base64,dGVzdA==',
])
def test_raw_data_is_omitted(message):
    assert diagnostics._text(message) == '[file contents omitted]'


def test_retention_limit_and_unicode(store, monkeypatch):
    monkeypatch.setattr(diagnostics,'MAX_EVENTS',2)
    session = {}
    log = diagnostics.session_log(session, store)
    for i in range(3):
        with diagnostics.turn(log, {'request_id':str(i), 'message':'some \ud800 invalid unicode'}):
            pass
    rows = dump(session, store)
    assert rows[0]['dropped_events'] == 1 and [r['seq'] for r in rows[1:]] == [2,3]
    assert diagnostics.export(session, store, {'id':'bad','turns':[]}) is None
    assert 'error' in diagnostics.export(session, store, {'id':uuid4().hex,'turns':[{}]*101})
