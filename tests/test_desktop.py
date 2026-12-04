"""Desktop ownership and shutdown tests; never invoke WSL or analysis tools."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import pytest
from bactologix import desktop
from bactologix.store import Store


def session(tmp_path, store):
    key = uuid.uuid4().hex
    directory = tmp_path / key
    directory.mkdir()
    result = desktop.Session(store, directory, key)
    desktop.atomic(directory / 'heartbeat.json', {'session': key, 'time': time.time()})
    result.tick('http://127.0.0.1:8501', True)
    return result


def request(item, action, key=None):
    desktop.atomic(item.root / 'request.json', {'session': key or item.key, 'action': action, 'nonce': uuid.uuid4().hex})


def test_close_menu_signals_owned_session_while_database_is_locked(tmp_path, monkeypatch):
    from bactologix.ui_backend import dispatch
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, item.key)
    monkeypatch.setenv(desktop.STORAGE_SESSION_DIR, str(item.root))
    jid = store.submit('smoke', {})
    with store.connect() as writer:
        writer.execute('BEGIN EXCLUSIVE')
        assert dispatch(store, 'close_desktop', {})['desktop_closing']
        signal = desktop.read(item.root / 'request.json')
        assert signal['session'] == item.key and signal['action'] == 'confirm_close' and signal['nonce']
        assert not item.record_contended_lease()
    assert item.tick('', True)
    assert store.job(jid)['status'] == 'cancelled'


def test_close_menu_only_accepts_its_own_session(tmp_path, monkeypatch):
    from bactologix.ui_backend import dispatch
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.delenv(desktop.ENV, raising=False)
    monkeypatch.setenv(desktop.STORAGE_SESSION_DIR, str(item.root))
    assert desktop.close_directory() is None
    with pytest.raises(ValueError, match='desktop shortcut'):
        dispatch(store, 'close_desktop', {})
    monkeypatch.setenv(desktop.ENV, item.key)
    with pytest.raises(ValueError, match='no parameters'):
        dispatch(store, 'close_desktop', {'id': 'other'})
    desktop.atomic(item.root / 'status.json', {'session': 'other', 'phase': 'ready'})
    with pytest.raises(ValueError, match='could not be verified'):
        dispatch(store, 'close_desktop', {})
    assert not (item.root / 'request.json').exists()


def test_close_owns_only_its_jobs_and_blocks_racing_submissions(tmp_path, monkeypatch):
    store = Store(tmp_path / 'workspace')
    a, b = session(tmp_path, store), session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, a.key)
    ja = store.submit('smoke', {})
    monkeypatch.setenv(desktop.ENV, b.key)
    jb = store.submit('smoke', {})
    monkeypatch.delenv(desktop.ENV)
    independent = store.submit('smoke', {})
    request(a, 'close', key=b.key)
    assert not a.tick('http://127.0.0.1:8501', True)
    assert a.phase == 'ready'
    request(a, 'close')
    assert a.tick('http://127.0.0.1:8501', True)
    assert a.phase == 'stopping'
    monkeypatch.setenv(desktop.ENV, a.key)
    with pytest.raises(ValueError, match='closing'):
        store.submit('smoke', {})
    request(a, 'reopen')
    assert a.tick('', True)
    assert a.phase == 'stopping'
    assert store.job(ja)['status'] == 'cancelled'
    assert store.job(jb)['status'] == store.job(independent)['status'] == 'queued'


def test_lost_supervisor_preserves_job_and_reconnects(tmp_path, monkeypatch):
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, item.key)
    jid = store.submit('smoke', {})
    item.heartbeat_observed -= 100
    desktop.atomic(item.root / 'heartbeat.json', {'session': item.key, 'time': time.time() - 100})
    assert not item.tick('', True)
    assert not desktop.read(item.root / 'status.json')['desktop_connected']
    assert not desktop.owner_cancelled(store, jid)
    desktop.atomic(item.root / 'heartbeat.json', {'session': item.key, 'time': time.time()})
    assert not item.tick('', True)
    assert desktop.read(item.root / 'status.json')['desktop_connected']
    assert store.job(jid)['status'] == 'queued'


def test_running_application_update_finishes_before_shutdown(tmp_path, monkeypatch):
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, item.key)
    jid = store.submit('app_update', {})
    store.update_job(jid, status='running')
    request(item, 'confirm_close')
    assert not item.tick('', True)
    assert store.job(jid)['cancel'] == 0
    assert desktop.read(item.root / 'status.json')['installing_update']
    store.update_job(jid, status='succeeded')
    assert item.tick('', True)


def test_stale_job_lease_does_not_cancel_worker(tmp_path, monkeypatch):
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, item.key)
    jid = store.submit('smoke', {})
    assert not desktop.owner_cancelled(store, jid)
    store.put('desktop_sessions', item.key, {'phase':'ready', 'last_seen':time.time()-100})
    assert not desktop.owner_cancelled(store, jid)
    store.update_job(jid, status='running')
    request(item, 'close')
    assert not item.tick('', True)
    assert store.job(jid)['cancel'] == 1


@pytest.mark.parametrize('needs_recovery', [False, True])
def test_real_desktop_server_stops_cleanly_and_preserves_unrelated_process(tmp_path, monkeypatch, needs_recovery):
    from bactologix import queue, supervision
    home, control = tmp_path / 'workspace', tmp_path / 'control'
    control.mkdir()
    key = uuid.uuid4().hex
    desktop.atomic(control / 'heartbeat.json', {'session':key, 'time':time.time()})
    external = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
    log = (tmp_path / 'server.log').open('w')
    process = subprocess.Popen([sys.executable, '-m', 'bactologix.cli', '--home', str(home), '--host','127.0.0.1',
        '--desktop-control',str(control),'--desktop-session',key], stdout=log, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            desktop.atomic(control / 'heartbeat.json', {'session':key,'time':time.time()})
            if desktop.read(control / 'status.json').get('phase') == 'ready': break
            assert process.poll() is None, (tmp_path / 'server.log').read_text()
            time.sleep(.1)
        else: pytest.fail((tmp_path / 'server.log').read_text())
        if needs_recovery:
            store = Store(home)
            monkeypatch.setenv(desktop.ENV, key)
            jid = store.submit('smoke', {})
            store.update_job(jid, status='running')
            journal = {'job_id': jid, 'native_boot': supervision.current_boot(), 'cleanup_confirmed': False,
                       'ownership_complete': False, 'identities': [{'pid': 1, 'created': 1.0}]}
            supervision.save(store, jid, journal, 'process')
            assert 'boot is recorded' in queue.recheck_job(store, jid)
        desktop.atomic(control / 'request.json', {'session':key,'action':'close','nonce':'close'})
        assert process.wait(timeout=15) == 0, (tmp_path / 'server.log').read_text()
        status = desktop.read(control / 'status.json')
        if needs_recovery:
            assert status['phase'] == 'recovery_required' and status['shutdown_confirmed'] is False
            assert status['recovery_jobs'] == [jid] and status['jobs'] == 1
            assert store.job(jid)['status'] == 'running' and store.job(jid)['cancel'] == 1
            assert store.queue_snapshot()['paused'] and supervision.snapshot(store, jid, 'process') == journal
            with pytest.raises(ValueError, match='closing'):
                store.submit('smoke', {})
            next_boot = dict(journal['native_boot'], boot_id=str(uuid.uuid4()))
            monkeypatch.setattr(supervision, 'current_boot', lambda: next_boot)
            assert 'interrupted' in queue.recheck_job(store, jid)
            assert store.job(jid)['status'] == 'interrupted' and store.queue_snapshot()['paused']
        else:
            assert status['phase'] == 'stopped'
        assert external.poll() is None
    finally:
        if process.poll() is None: process.terminate(); process.wait(timeout=15)
        external.terminate(); external.wait(timeout=5); log.close()


@pytest.mark.parametrize('condition', ['reviewed', 'legacy', 'null_boot', 'no_review', 'journal_changed',
                                      'wrong_boot', 'new_live_pid', 'worker_locked', 'unrelated_queued',
                                      'unrelated_running', 'unreviewed_sibling', 'update', 'no_close_request'])
def test_restart_handoff_requires_exact_review_and_exclusive_ownership(tmp_path, monkeypatch, condition):
    import fcntl
    from contextlib import ExitStack
    from bactologix import queue, supervision
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, item.key)
    jid = store.submit('app_update' if condition == 'update' else 'smoke', {})
    store.update_job(jid, status='running')
    boot = {'installation': 'a' * 64, 'boot_id': str(uuid.uuid4())}
    monkeypatch.setattr(supervision, 'current_boot', lambda: boot.copy())
    record = {'job_id': jid, 'ownership_complete': False, 'cleanup_confirmed': False,
              'identities': [{'pid': 1, 'created': 1.0}]}
    if condition != 'legacy':
        record['native_boot'] = None if condition == 'null_boot' else boot.copy()
    supervision.save(store, jid, record, 'process')
    assert not queue.reconcile_interrupted(store)
    assert supervision.snapshot(store, jid, 'ownership-recheck') is None
    if condition != 'no_review':
        assert 'boot is recorded' in queue.recheck_job(store, jid)
    if condition == 'journal_changed':
        supervision.save(store, jid, dict(record, command_sha256='changed'), 'process')
    elif condition == 'wrong_boot':
        boot['boot_id'] = str(uuid.uuid4())
    elif condition == 'new_live_pid':
        monkeypatch.setattr(supervision, 'remaining', lambda identities: identities)
    elif condition.startswith('unrelated'):
        monkeypatch.delenv(desktop.ENV)
        sibling = store.submit('smoke', {})
        if condition == 'unrelated_running':
            store.update_job(sibling, status='running')
    elif condition == 'unreviewed_sibling':
        store.update_job(store.submit('smoke', {}), status='running')
    with ExitStack() as stack:
        if condition == 'worker_locked':
            lease = stack.enter_context((store.home / 'worker.lock').open('a+'))
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if condition == 'no_close_request':
            item.stop('Server stopping')
        else:
            request(item, 'close')
        allowed = condition in {'reviewed', 'legacy', 'null_boot'}
        assert item.tick('', True) is allowed
        assert store.queue_snapshot()['paused'] is allowed
        if allowed:
            item.finish('')
            assert desktop.read(item.root / 'status.json')['recovery_jobs'] == [jid]
        else:
            with pytest.raises(RuntimeError, match='owned jobs remain'):
                item.finish('')
            assert desktop.read(item.root / 'status.json')['phase'] == 'stopping'
        assert store.job(jid)['status'] == 'running'


def test_cancellation_reaps_owned_process_group_not_independent_work(tmp_path):
    store = Store(tmp_path / 'workspace')
    jid = store.submit('smoke', {})
    job = store.claim()
    marker = tmp_path / 'descendant.txt'
    child = "import time,signal; from pathlib import Path; signal.signal(signal.SIGINT,signal.SIG_IGN); p=Path(" + repr(str(marker)) + ");\nwhile True:\n p.write_text(str(time.time())); time.sleep(.05)"
    leader = 'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c",'+repr(child)+']); time.sleep(90)'
    program = '''import sys
from bactologix.store import Store
from bactologix.engine import Context, Cancelled
store = Store(sys.argv[1]); context = Context(store, store.job(sys.argv[2]))
try: context.command([sys.executable, '-c', sys.argv[3]])
except Cancelled: pass
finally: context.log.close()
'''
    external = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)'])
    worker = subprocess.Popen([sys.executable,'-c',program,str(store.home),jid,leader])
    try:
        deadline = time.monotonic()+15
        while not marker.exists() and time.monotonic()<deadline: time.sleep(.05)
        assert marker.exists()
        store.cancel(jid)
        assert worker.wait(timeout=15) == 0
        before = marker.read_text(); time.sleep(.3)
        assert marker.read_text() == before
        assert external.poll() is None
    finally:
        if worker.poll() is None: worker.kill(); worker.wait()
        external.terminate(); external.wait()


def test_owned_waiting_worker_exits_without_touching_other_worker_lock(tmp_path):
    import fcntl
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    with (store.home / 'worker.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        worker = subprocess.Popen([sys.executable, '-m', 'bactologix.worker', '--home', str(store.home), '--desktop-owner', item.key])
        try:
            time.sleep(.3)
            assert worker.poll() is None
            item.stop()
            assert worker.wait(timeout=5) == 0
            # The external worker lock is still held, unaffected by shutdown.
            with (store.home / 'worker.lock').open('a+') as probe:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            if worker.poll() is None: worker.kill(); worker.wait()


def maintenance_session(tmp_path, monkeypatch):
    store = Store(tmp_path / 'workspace')
    item = session(tmp_path, store)
    monkeypatch.setenv(desktop.ENV, item.key)
    monkeypatch.setenv(desktop.STORAGE_SESSION_DIR, str(item.root))
    monkeypatch.setenv('WSL_DISTRO_NAME', 'Custom Ubuntu')
    desktop.atomic(item.root / 'capabilities.json', {'session': item.key, 'compact_workspace_disk': 1})
    return store, item


def test_disk_maintenance_explicitly_arms_only_finished_idle_session(tmp_path, monkeypatch):
    from bactologix.ui_backend import dispatch
    store, item = maintenance_session(tmp_path, monkeypatch)
    assert dispatch(store, 'inspect_disk_maintenance', {})['disk_maintenance'] == {
        'available': True, 'distribution': 'Custom Ubuntu', 'busy': False}
    assert not (item.root / 'reclaim-request.json').exists()
    with pytest.raises(ValueError, match='no parameters'):
        dispatch(store, 'request_disk_maintenance', {'disk': 'other'})
    assert dispatch(store, 'request_disk_maintenance', {})['disk_maintenance']['requested']
    signal = desktop.read(item.root / 'reclaim-request.json')
    assert signal == {'action': 'compact_workspace_disk', 'session': item.key, 'nonce': signal['nonce']}
    assert uuid.UUID(hex=signal['nonce']).hex == signal['nonce']
    with pytest.raises(ValueError, match='closing'):
        store.submit('smoke', {})
    assert item.tick('', True)
    assert 'reclaim_nonce' not in desktop.read(item.root / 'status.json')
    item.finish('')
    status = desktop.read(item.root / 'status.json')
    assert status['phase'] == 'stopped' and status['jobs'] == 0 and status['installing_update'] is False
    assert status['reclaim_nonce'] == signal['nonce']


@pytest.mark.parametrize('kind,job_status', [('workflow', 'queued'), ('workflow', 'running'), ('app_update', 'running')])
def test_disk_maintenance_refuses_all_workspace_work(tmp_path, monkeypatch, kind, job_status):
    store, item = maintenance_session(tmp_path, monkeypatch)
    monkeypatch.delenv(desktop.ENV)
    jid = store.submit(kind, {'run_id': 'fixture'} if kind == 'workflow' else {})
    if job_status == 'running':
        with store.connect() as db:
            db.execute("UPDATE jobs SET status='running' WHERE id=?", (jid,))
    monkeypatch.setenv(desktop.ENV, item.key)
    assert desktop.disk_maintenance(store)['busy']
    with pytest.raises(ValueError, match='Finish or cancel'):
        desktop.disk_maintenance(store, request=True)
    assert not (item.root / 'reclaim-request.json').exists()
    assert not item.tick('', True)
    assert not store.job(jid)['cancel'] and store.job(jid)['status'] == job_status


def test_disk_maintenance_suppressed_if_external_work_appears_before_exit(tmp_path, monkeypatch):
    store, item = maintenance_session(tmp_path, monkeypatch)
    desktop.disk_maintenance(store, request=True)
    monkeypatch.delenv(desktop.ENV)
    external = store.submit('smoke', {})
    assert item.tick('', True)
    item.finish('')
    assert 'reclaim_nonce' not in desktop.read(item.root / 'status.json')
    assert store.job(external)['status'] == 'queued' and not store.job(external)['cancel']


def test_disk_maintenance_older_launchers_and_regular_close(tmp_path, monkeypatch):
    store, item = maintenance_session(tmp_path, monkeypatch)
    for marker in ({'session': item.key, 'compact_workspace_disk': True},
                   {'session': uuid.uuid4().hex, 'compact_workspace_disk': 1}, {}):
        desktop.atomic(item.root / 'capabilities.json', marker)
        assert not desktop.disk_maintenance(store)['available']
        with pytest.raises(ValueError, match='does not provide'):
            desktop.disk_maintenance(store, request=True)
    # An old, stray sidecar never grants the host permission on normal closure.
    desktop.atomic(item.root / 'reclaim-request.json',
                   {'session': item.key, 'nonce': uuid.uuid4().hex, 'action': 'compact_workspace_disk'})
    desktop.request_close()
    assert item.tick('', True)
    item.finish('')
    assert 'reclaim_nonce' not in desktop.read(item.root / 'status.json')
    monkeypatch.delenv('WSL_DISTRO_NAME')
    with pytest.raises(ValueError, match='WSL'):
        desktop.disk_maintenance(store)


def test_cleanup_outcome_returns_only_recorded_windows_measurements(tmp_path):
    from bactologix.ui_backend import dispatch
    store = Store(tmp_path / 'workspace')
    receipt = {'id': 'test-receipt', 'deleted_paths': ['/retained-locally'],
               'windows_reclaim': {'trim_status': 'completed', 'host_change_bytes': 12345}}
    store.put('storage_cleanup_receipts', receipt['id'], receipt)
    result = dispatch(store, 'inspect_cleanup_outcome', {'id': receipt['id']})
    assert result['cleanup_outcome'] == {'id': receipt['id'], 'windows_reclaim': receipt['windows_reclaim']}
    assert dispatch(store, 'inspect_cleanup_outcome', {'id': 'legacy'})['cleanup_outcome']['windows_reclaim'] is None
