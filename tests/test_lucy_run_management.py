from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from bactologix import storage_cleanup
from bactologix.store import Store
from bactologix.ui_backend import dispatch
from test_storage_cleanup import saved_run, sample


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda _: None)
    monkeypatch.setattr('psutil.process_iter', lambda: [])
    monkeypatch.setattr(storage_cleanup, '_other_workspaces', lambda _: ([], [], []))
    return Store(tmp_path / 'workspace')


def chat(store, message, context=None, snapshot=None, history=None):
    payload = {'request_id': uuid4().hex, 'message': message, 'context': context or {},
               'snapshot': snapshot or {'location':'Activity', 'controls':[]}, 'history':history or []}
    return dispatch(store, 'lucy_chat', payload)['lucy_reply']


def control(action, rid, **extra):
    return {'id':'c23','kind':'button','run_action':action,'run_id':rid,'requires_confirmation':True, **extra}


def step(action, rid, **extra):
    return {'op':'click','label':'native action','outcome':'Native response','run_action':action,'run_id':rid, **extra}


def test_archive_and_restore_review_rechecks_exact_target_and_receipt(store):
    a = saved_run(store, 'run-a')
    b = saved_run(store, 'run-b')
    selection = chat(store, 'archive a run')
    assert '1. run-b' in selection['text'] and '2. run-a' in selection['text']
    assert 'run_review' not in selection and not store.all('run_visibility')
    ask = chat(store, 'the second one', selection['context'])
    assert ask['run_review'] == {'id':'run-a','action':'archive'}
    context = ask['context']
    review = chat(store, 'the second one', context,
                  {'location':'Review this run','controls':[control('archive', 'run-b', id='c30'), control('archive', 'run-a')]},
                  [step('review-archive', 'run-a')])
    assert review['control'] == {'op':'click','id':'c23'} and not store.all('run_visibility')
    failed = chat(store, 'the second one', context, history=[step('archive','run-a', receipt_id='run-a')])
    assert 'couldn’t verify' in failed['text'] and 'control' not in failed
    native = dispatch(store, 'archive_runs', {'ids':['run-a']})
    assert native['archived_runs'] == ['run-a']
    result = chat(store, 'the second one', context, history=[step('archive','run-a', receipt_id='run-a')])
    assert result['run_id'] == 'run-a' and 'was archived' in result['text']
    assert store.get('runs', a['id']) == a and store.get('runs', b['id']) == b
    assert 'already in Archived' in chat(store, 'archive run-a')['text']
    ask = chat(store, 'unarchive this run', {'last_run':'run-b'}, {'run_id':'run-a','controls':[]})
    assert ask['run_review'] == {'id':'run-a','action':'restore'}
    assert dispatch(store, 'restore_runs', {'ids':['run-a']})['restored_runs'] == ['run-a']
    restored = chat(store,'unarchive this run', ask['context'], history=[step('restore','run-a', receipt_id='run-a')])
    assert 'restored to Current runs' in restored['text']
    assert not store.jobs()


def test_explanation_cancellation_and_disappeared_target(store):
    saved_run(store, 'run-a')
    saved_run(store, 'run-b')
    for question in ('How do I delete a run?', 'How can I archive run-a?', 'How would you email results?'):
        result = chat(store, question)
        assert result['text'] and not {'control', 'run_review'} & result.keys()
    assert chat(store, 'remove run-a from the list')['run_review']['action'] == 'archive'
    assert 'Should I archive' in chat(store, 'remove run-a')['text']
    assert 'unsaved plan' in chat(store, 'discard my draft', {'planning':True})['text']
    known = chat(store, 'archive that run', {'last_run':'run-b'}, {'run_id':'run-a','controls':[]})
    assert known['run_review']['id'] == 'run-b'
    result = chat(store, 'delete run-a and then archive run-b')
    assert 'one action' in result['text'] and 'run_review' not in result
    a = chat(store, 'delete a run')
    cancelled = chat(store, 'cancel', a['context'])
    assert cancelled['cancel_run_review'] and 'run_management' not in cancelled['context']
    with store.connect() as db:
        db.execute("DELETE FROM items WHERE kind='runs' AND id='run-b'")
    missing = chat(store, '1', a['context'])
    assert 'couldn’t find' in missing['text'] and 'run_review' not in missing


def test_delete_reviews_one_native_plan_with_typed_acknowledgments_and_verified_receipt(store):
    source, original = sample(store)
    run = saved_run(store, 'run-target', sample=source)
    other = saved_run(store, 'run-other')
    rid = run['id']
    request = chat(store, 'permanently delete run-target')
    assert request['run_review'] == {'action':'delete','id':rid}
    plan = dispatch(store,'preview_storage_cleanup', {'targets':[{'kind':'run','id':rid}]})['cleanup_plan']
    assert not plan['blocked']
    acknowledge = {'id':'c1','kind':'checkbox','label':'I intentionally discard these files.','acknowledgement':True}
    literal = {'id':'c2','kind':'text','label':'Type DELETE to confirm permanent deletion','acknowledgement':True}
    button = control('delete', rid, plan_id=plan['id'], disabled=True)
    view = {'location':'Review permanent cleanup','cleanup_plan_id':plan['id'],'controls':[acknowledge, literal, button]}
    review = chat(store, 'permanently delete run-target', request['context'], view, [step('review-delete', rid)])
    assert run['folder'] in review['text'] and 'type "DELETE" into' in review['text']
    assert 'control' not in review and not store.jobs()
    again = chat(store,'continue deletion', review['context'], view)
    assert 'type "DELETE" into' in again['text'] and 'control' not in again
    changed = chat(store,'continue deletion', review['context'], {**view,'cleanup_plan_id':'some-other-plan'})
    assert 'changed or closed' in changed['text'] and 'control' not in changed
    button['disabled'] = False
    proposal = chat(store,'continue deletion', review['context'], view)
    assert proposal['control'] == {'op':'click','id':'c23'} and not store.jobs()
    for text, ack in [('delete', True), ('DELETE', False)]:
        with pytest.raises(ValueError, match='type DELETE'):
            dispatch(store,'execute_storage_cleanup', {'plan_id':plan['id'],'signature':plan['signature'],
                                                       'confirmation':text,'acknowledged':ack})
    native = dispatch(store,'execute_storage_cleanup', {'plan_id':plan['id'],'signature':plan['signature'],
                                                        'confirmation':'DELETE','acknowledged':True})
    jid = native['job_id']
    history = [step('delete', rid, plan_id=plan['id'], job_id=jid)]
    queued = chat(store,'continue deletion', proposal['context'], history=history)
    assert jid in queued['text'] and 'queued' in queued['text'] and 'receipt_id' not in queued
    assert Path(run['folder']).is_dir() and len(store.jobs()) == 1
    stale = chat(store,'continue deletion', proposal['context'], history=[step('delete', rid, plan_id='wrong', job_id=jid)])
    assert 'couldn’t verify' in stale['text'] and 'control' not in stale
    store.update_job(jid,status='running')
    ctx = SimpleNamespace(store=store, job=store.job(jid), check_cancel=lambda:None, write=lambda _:None, lock_fd=None)
    assert storage_cleanup.execute(ctx)['status'] == 'completed'
    store.update_job(jid,status='succeeded')
    done = chat(store,'check cleanup status', queued['context'])
    assert done['receipt_id'] == jid and rid + ' was permanently deleted' in done['text']
    assert not Path(run['folder']).exists() and Path(other['folder']).exists() and original.is_file()


def test_delete_never_uses_mixed_or_blocked_cleanup_plan(store):
    parent = saved_run(store, 'run-parent')
    child = saved_run(store, 'run-child', parent=parent['id'])
    request = chat(store, 'delete run-parent')
    for targets, text in [([parent], 'blocked cleanup'), ([parent, child], 'different selection')]:
        plan = dispatch(store,'preview_storage_cleanup', {'targets':[{'kind':'run','id':r['id']} for r in targets]})['cleanup_plan']
        preview = chat(store,'delete run-parent',request['context'], {'cleanup_plan_id':plan['id'],'controls':[]},
                       [step('review-delete','run-parent')])
        assert text in preview['text'] and 'control' not in preview
    assert not store.jobs() and Path(child['folder']).is_dir()


def test_email_composes_only_after_single_run_native_receipt(store, monkeypatch):
    from bactologix import email_results

    saved_run(store, 'run-a')
    saved_run(store, 'run-b')
    pending = chat(store,'email results')
    assert 'Which run' in pending['text']
    chosen = chat(store,'2',pending['context'])
    assert chosen['run_review'] == {'id':'run-a','action':'email'}
    reviewed = chat(store,'2',chosen['context'], {'controls':[control('email','run-a')]}, [step('review-email','run-a')])
    assert reviewed['control'] == {'op':'click','id':'c23'}
    calls = []
    def mock_compose(db, run):
        calls.append(run['id'])
        return {'message':'Opened your Outlook draft with Methods and the report ZIP.','keep_modal':True}
    monkeypatch.setattr(email_results, 'compose', mock_compose)
    assert 'Outlook draft' in dispatch(store,'email_results', {'id':'run-a'})['message']
    for receipt_rid, mode, expected in [('run-a','outlook','opened an Outlook draft'),
                                        ('run-a','eml','downloadable .eml draft'),
                                        ('run-b','outlook','couldn’t verify'),('run-a','bogus','couldn’t verify')]:
        result = chat(store, '2', reviewed['context'], history=[step('email','run-a',receipt_id=receipt_rid,email_mode=mode)])
        assert expected in result['text'] and 'control' not in result
    assert calls == ['run-a'] and not store.jobs()
