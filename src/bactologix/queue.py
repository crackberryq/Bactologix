"""Transactional waiting-order controls; held jobs remain queued for all safety guards."""
from __future__ import annotations

import fcntl
import hashlib
import json

from .store import now


def control(db):
    row = db.execute("SELECT body FROM items WHERE kind='queue' AND id='control'").fetchone()
    return json.loads(row[0]) if row else {'paused': False, 'generation': 0}


def save_control(db, value):
    value = {**value, 'generation': value.get('generation', 0) + 1, 'updated_at': now()}
    db.execute("INSERT INTO items VALUES ('queue','control',?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body",
               (json.dumps(value),))


def snapshot(db):
    state = control(db)
    waiting = [dict(row) for row in db.execute(
        "SELECT j.id,j.kind,COALESCE(q.position,j.rowid) AS position,COALESCE(q.held,0) AS held "
        "FROM jobs j LEFT JOIN job_queue q ON q.job_id=j.id "
        "WHERE j.status='queued' AND j.cancel=0 ORDER BY position,j.rowid")]
    running = [dict(row) for row in db.execute("SELECT id,kind,cancel FROM jobs WHERE status='running' ORDER BY rowid")]
    data = {'control': state, 'waiting': waiting, 'running': running}
    revision = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {'paused': bool(state['paused']), 'revision': revision, 'waiting': waiting, 'running': running,
            'pause_reason': state.get('pause_reason'), 'recovered': state.get('recovered', []),
            'recovered_at': state.get('recovered_at'),
            'held_count': sum(bool(j['held']) for j in waiting),
            'update_active': any(j['kind'] == 'app_update' for j in waiting + running)}


def change(store, action, expected, jid=None):
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        return change_in_transaction(store, db, action, expected, jid)


def change_in_transaction(store, db, action, expected, jid=None):
    """Apply a native queue operation inside the caller’s immediate transaction."""
    if not isinstance(action, str) or action not in {'pause', 'resume', 'resume_empty', 'hold', 'release', 'up', 'down'}:
        raise ValueError('Choose a queue control action.')
    if not isinstance(expected, str):
        raise ValueError('Refresh the queue before changing it.')
    if action in {'resume', 'resume_empty', 'release'}:
        from .disk_stop import stop_reason
        blocked = stop_reason(store)
        if blocked:
            raise ValueError(blocked)
    current = snapshot(db)
    if current['revision'] != expected:
        raise ValueError('The queue changed. Review the refreshed order and try again.')
    if current['update_active']:
        raise ValueError('Queue controls are unavailable during an application update.')
    state = control(db)
    if action == 'resume_empty':
        if not state['paused'] or state.get('pause_reason') != 'interruption':
            raise ValueError('An empty queue can be recovered here only after an interruption.')
        if db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
            raise ValueError('Review the waiting or running jobs in Activity before resuming.')
        if db.execute("SELECT 1 FROM items WHERE kind='sequences' AND json_extract(body,'$.state')='active' LIMIT 1").fetchone():
            raise ValueError('An active sequence can schedule more work. Hold or stop it before resuming the empty queue.')
    if action in {'pause', 'resume', 'resume_empty'}:
        state.update(paused=action == 'pause', pause_reason='user' if action == 'pause' else None)
    else:
        if not isinstance(jid, str):
            raise ValueError('Choose a waiting job.')
        waiting = current['waiting']
        index = next((i for i, row in enumerate(waiting) if row['id'] == jid), None)
        if index is None:
            raise ValueError('Only waiting jobs can be held, released or reordered.')
        if action in {'up', 'down'}:
            other = index + (-1 if action == 'up' else 1)
            if not 0 <= other < len(waiting):
                raise ValueError('This job is already at the end of the waiting order.')
            waiting[index], waiting[other] = waiting[other], waiting[index]
        else:
            waiting[index]['held'] = int(action == 'hold')
        for position, row in enumerate(waiting, 1):
            db.execute('INSERT INTO job_queue VALUES (?,?,?) ON CONFLICT(job_id) DO UPDATE '
                       'SET position=excluded.position,held=excluded.held', (row['id'], position, row['held']))
    save_control(db, state)
    return snapshot(db)


def recover_interrupted(store, job_id=None):
    """Called only after the worker owns the OS lock, including surviving children."""
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        query = "SELECT id FROM jobs WHERE status='running'"
        if job_id is None:
            rows = db.execute(query + " ORDER BY rowid")
        else:
            rows = db.execute(query + " AND id=?", (job_id,))
        ids = [row[0] for row in rows]
        from .supervision import assert_recoverable
        assert_recoverable(store, ids, enroll_legacy=job_id is not None)
        if ids:
            stamp = now()
            db.executemany("UPDATE jobs SET status='interrupted',finished=?,error=? WHERE id=? AND status='running'",
                           [(stamp, 'Worker ended unexpectedly. Inspect outputs and logs before resuming.', jid) for jid in ids])
            state = control(db)
            state.update(paused=True, pause_reason='interruption', recovered=ids, recovered_at=stamp)
            save_control(db, state)
        return ids


def monitoring_interrupted(store, jid, error, cleanup_confirmed):
    """A control failure is not evidence that the scientific workflow failed."""
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if cleanup_confirmed:
            db.execute("UPDATE jobs SET status='interrupted',finished=?,error=? WHERE id=? AND status='running'", (now(), error, jid))
        state = control(db)
        state.update(paused=True, pause_reason='interruption', recovered=[jid], recovered_at=now())
        save_control(db, state)


def reconcile_interrupted(store):
    """Recover abandoned records without starting work or disturbing live children.

    The OS releases this lock after a reboot, but native subprocesses inherit it
    while still alive. Never use PID existence or telemetry age as proof of exit.
    Keep the lock through the database transaction to exclude a new worker claim.
    """
    with (store.home / 'worker.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return []
        from .supervision import MonitoringInterrupted
        try:
            return recover_interrupted(store)
        except MonitoringInterrupted:
            # Passive refresh must keep the UI (and Stop) available. A worker's
            # explicit recovery still raises and cannot claim another job.
            return []


def fence_reviewed_restart(store, owner, jobs):
    """Pause admission for explicitly reviewed attempts that need a kernel restart.

    Only the owning desktop may hand off its pending stop. This never completes
    a job or alters its native ownership record.
    """
    from .store import CONTROL_TIMEOUT
    from .supervision import reviewed_restart_required
    if not jobs or any(j['status'] != 'running' or j['kind'] == 'app_update' or j['cancel'] != 1 for j in jobs):
        return []
    ids = sorted(j['id'] for j in jobs)
    with (store.home / 'worker.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return []
        if not all(reviewed_restart_required(store, jid) for jid in ids):
            return []
        # File reads and PID inspection happen outside the write transaction.
        # Recheck the session and all pending work before changing queue state.
        with store.connect(timeout=CONTROL_TIMEOUT) as db:
            db.execute('BEGIN IMMEDIATE')
            session = db.execute("SELECT body FROM items WHERE kind='desktop_sessions' AND id=?", (owner,)).fetchone()
            if not session:
                return []
            session = json.loads(session[0])
            if session.get('cancelled') is not True or session.get('phase') != 'stopping':
                return []
            pending = db.execute("SELECT j.id,j.status,j.cancel,j.kind,o.body FROM jobs j "
                                 "LEFT JOIN items o ON o.kind='job_owners' AND o.id=j.id "
                                 "WHERE j.status IN ('queued','running') ORDER BY j.id").fetchall()
            if [row['id'] for row in pending] != ids or any(
                    row['status'] != 'running' or row['cancel'] != 1 or row['kind'] == 'app_update'
                    or row['body'] != json.dumps(owner) for row in pending):
                return []
            state = control(db)
            if not state['paused']:
                save_control(db, dict(state, paused=True, pause_reason='ownership_recovery'))
    return ids


def recheck_job(store, jid):
    """Inspect one attempt under the worker lease. Never launch or signal native work."""
    from .supervision import MonitoringInterrupted
    job = store.job(jid)
    if not job:
        raise ValueError('This job no longer exists in the workspace.')
    if job['status'] != 'running':
        return f"The recorded job status is {job['status']}."
    with (store.home / 'worker.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 'A worker or native process still holds the workspace worker lock. Recovery will wait until it is released.'
        try:
            recovered = recover_interrupted(store, jid)
        except MonitoringInterrupted as exc:
            return str(exc)
    if recovered:
        return 'Marked the abandoned attempt interrupted. Outputs and logs are retained. Review the paused queue in Activity.'
    return 'The attempt changed during the check. Review its current status in Activity.'
