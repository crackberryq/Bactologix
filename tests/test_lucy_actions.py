from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from bactologix import lucy_actions, output_inputs
from bactologix.store import Store
from bactologix.ui_backend import dispatch
from test_followup_adapter import screening
from test_native import installation, sample, workspace
from test_output_inputs import source


def ask(store, text, *, context=None, request_id='test-message'):
    result = dispatch(store, 'lucy_chat', dict(message=text, context=context or {}, request_id=request_id))
    assert set(result) == {'lucy_reply', 'keep_modal'}
    return result['lucy_reply']


def test_saved_draft_survives_restart_and_replay(workspace, installation, sample):
    msg = 'Create a HybAs draft for sample'
    answer = ask(workspace, msg)
    rid = answer['run_id']
    reopened = Store(workspace.home)
    run = reopened.get('runs', rid)
    assert run['tool'] == 'hybas' and run['sample'] == sample
    assert Path(run['folder'], 'config.yaml').is_file()
    replay = ask(reopened, msg)
    assert replay['run_id'] == rid and replay['context']['last_run'] == rid
    assert len(reopened.all('runs')) == 1 and not reopened.jobs()
    with pytest.raises(ValueError, match='different request'):
        ask(reopened, 'Create a new BaSIS draft')


def test_changed_output_and_draft_rollback(screening, tmp_path, monkeypatch):
    store, _ = screening
    src = source(store, tmp_path / 'sources', 'isolate008')
    monkeypatch.setattr(output_inputs, 'check_run_files', lambda *a, **k: None)
    assert [row['id'] for row in lucy_actions.saved_outputs(store)] == [src['id']]
    answer = ask(store, 'Create a BaSIS draft for isolate 8 with 3 cores')
    rid = answer['run_id']
    run = store.get('runs', rid)
    assert run['parent'] == src['id'] and run['sample']['output_source']['id'] == src['id']
    from bactologix.hardware import run_defaults
    assert (run['cores'], run['memory_mb']) == (3, run_defaults(store, 'basis')['memory_mb'])
    assert not store.jobs()
    store.put('run_visibility', src['id'], {'id': src['id'], 'archived': True})
    assert lucy_actions.saved_outputs(store) == []
    answer = ask(store, 'Create a BaSIS draft for isolate 8', request_id='another')
    assert 'run_id' not in answer
    assert {r['id'] for r in store.all('runs') if r.get('parent') == src['id']} == {rid}


def test_simultaneous_redelivery_only_saves_one_draft(workspace, installation, sample, monkeypatch):
    barrier = Barrier(2)
    register = workspace.register_runs
    def racing_register(*args, **kwargs):
        barrier.wait(timeout=5)
        register(*args, **kwargs)
    monkeypatch.setattr(workspace, 'register_runs', racing_register)
    def post():
        return ask(workspace, 'Create a HybAs draft for sample')['run_id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(post) for _ in range(2)]
        assert len({future.result(timeout=8) for future in futures}) == 1
    assert len(workspace.all('runs')) == len(list((workspace.home / 'runs').iterdir())) == 1


def test_new_folder_is_registered_only_after_draft_is_saved(workspace, tmp_path):
    root = tmp_path / 'inputs'
    (root / 'isolate008QC').mkdir(parents=True)
    scanned = ask(workspace, f'Scan {root}')
    with pytest.raises(ValueError, match='supported pipeline'):
        ask(workspace, 'Create an Illumina HybAs draft for isolate008QC', context=scanned['context'], request_id='draft')
    assert not workspace.all('samples') and not workspace.all('runs')


def test_same_id_in_another_folder_keeps_registered_input(workspace, installation, tmp_path):
    from bactologix.runs import register_sample
    first, second = (tmp_path / part / 'isolate008TB' for part in ('first', 'second'))
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    registered = register_sample(workspace, 'isolate008TB', str(first), 'illumina_only')
    scanned = ask(workspace, f'Scan {second.parent}')
    with pytest.raises(ValueError, match='different inputs'):
        ask(workspace, 'Create a HybAs draft for isolate008TB', context=scanned['context'], request_id='draft')
    assert workspace.all('samples') == [registered]
    assert not workspace.all('runs')


def test_unregistered_input_followup_saves_one_draft(workspace, installation, tmp_path):
    root = tmp_path / 'inputs'
    for sid in ('isolate008QC', 'isolate008TB'):
        reads = root / sid / 'raw/illumina'
        reads.mkdir(parents=True)
        for pair in ('R1', 'R2'):
            (reads / f'{sid}_{pair}.fastq').write_text('@fixture\nA\n+\nI\n')
    first = ask(workspace, f'Scan {root}')
    ambiguous = ask(workspace, 'Create a HybAs draft for isolate 8', context=first['context'], request_id='create')
    assert not workspace.all('runs') and not workspace.all('samples')
    clarification = ask(workspace, 'the QC one', context=ambiguous['context'], request_id='qc')
    assert 'run_id' not in clarification and not workspace.all('samples')
    final = ask(workspace, 'Illumina', context=clarification['context'], request_id='reads')
    saved = workspace.get('runs', final['run_id'])
    assert saved['sample'] == workspace.get('samples', 'isolate008QC')
    assert len(workspace.all('runs')) == len(workspace.all('samples')) == 1
    assert not workspace.jobs()


def test_chat_budgets_belong_only_to_the_requested_new_draft(workspace, installation, sample):
    from bactologix.hardware import run_defaults

    defaults = run_defaults(workspace, 'hybas')
    previous = ask(workspace, 'Create a HybAs draft for sample')['run_id']
    requested = ask(workspace, 'Create a HybAs draft for sample with 8 cores and 8192 MB RAM',
                    request_id='with-budgets')
    assert 'run_id' in requested
    saved = workspace.get('runs', requested['run_id'])
    assert (saved['cores'], saved['memory_mb']) == (8, 8192)
    old = workspace.get('runs', previous)
    assert (old['cores'], old['memory_mb']) == (defaults['cores'], defaults['memory_mb'])
    assert run_defaults(workspace, 'hybas') == defaults
    assert not workspace.jobs()


def test_pending_file_progress_and_read_only_receipt_after_reconnect(workspace, installation, sample, monkeypatch):
    from threading import Event
    from bactologix import lucy_tasks
    from bactologix.ui_backend import handle_request

    entered, release = Event(), Event()
    report = lucy_tasks._read_input

    def pause_after_read(path, consumed, size):
        report(path, consumed, size)
        if consumed and not entered.is_set():
            entered.set()
            assert release.wait(5)

    monkeypatch.setattr(lucy_tasks, '_read_input', pause_after_read)
    turn = 'a' * 32
    session = {}
    def request(owner, kind, sequence, **payload):
        return handle_request(workspace, {'id': sequence, 'kind': kind,
                              'payload': {'request_id': turn, **payload}}, owner)

    try:
        assert request(session, 'lucy_chat', 'submit', message='Create a HybAs draft for sample', context={})['ok']
        assert entered.wait(3)
        pending = request(session, 'lucy_poll', 'first')['lucy_progress']
        assert pending['sample'] == 'sample' and pending['tool'] == 'hybas'
        assert pending['filename'] and 0 < pending['consumed'] <= pending['size']
        key = pending['recovery']
        assert request({}, 'lucy_poll', 'resume-while-reading', recovery=key)['lucy_pending'] == turn
        assert not request({}, 'lucy_poll', 'other-session')['ok']
        assert not workspace.all('runs')
    finally:
        release.set()
    result = session['lucy-turn']['future'].result(timeout=5)['lucy_reply']['run_id']
    assert request({}, 'lucy_poll', 'after-restart', recovery=key)['lucy_reply']['run_id'] == result
    assert not request({}, 'lucy_poll', 'wrong-key', recovery='x' * 48)['ok']
    assert [row['id'] for row in workspace.all('runs')] == [result]
    assert not workspace.jobs()
