"""Resolve job IDs and apply approved changes through the native waiting queue."""
import json

from . import disk_stop, engine, queue


ID = {'type': 'string', 'minLength': 1, 'maxLength': 128}
RECEIPTS = 'lucy_job_control_receipts'
ACTIONS = {'hold_job': 'hold', 'release_job': 'release'}
LIMIT = 100


def _spec(effect, description, properties, required=()):
    return {'description': description, 'effect': effect, 'parameters': {
        'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}}


TOOLS = {
    'list_jobs': _spec('read', 'Read waiting and running jobs with exact IDs and hold status. Choose job_id for '
                       'one attempt in any state, or run_id for the visible job history of one run.',
                       {'job_id': ID, 'run_id': ID}),
    'hold_job': _spec('write', 'Put one exact waiting job on hold. Other jobs keep their current eligibility.',
                      {'job_id': ID}, ['job_id']),
    'release_job': _spec('write', 'Release the hold on one exact waiting job. An unpaused queue can start it.',
                         {'job_id': ID}, ['job_id']),
}


def ground(store, action, args):
    if action == 'list_jobs':
        if 'run_id' in args and 'job_id' in args:
            raise ValueError('Choose an exact job ID or a run for its job history.')
        if 'job_id' in args:
            if not store.job(args['job_id']):
                raise ValueError(f"No job matches the exact ID {args['job_id']}.")
            return 'Read the current status of job ' + args['job_id'], {}
        if 'run_id' in args:
            return 'Read job history for run ' + args['run_id'], {}
        return 'List the waiting and running jobs with their exact IDs and hold status', {}
    op = ACTIONS[action]
    jid = args['job_id']
    current = store.queue_snapshot()
    job = next((row for row in current['waiting'] if row['id'] == jid), None)
    if not job:
        raise ValueError(f'Only a waiting job can be held or released. Check the exact job ID {jid}.')
    if current['update_active']:
        raise ValueError('Queue controls are unavailable during an application update.')
    if op == 'release' and current.get('storage_stop'):
        raise ValueError(current['storage_stop']['reason'])
    if bool(job['held']) == (op == 'hold'):
        raise ValueError(f"Job {jid} is already {'held' if job['held'] else 'released'}.")
    label = f"Hold waiting job {jid} ({job['kind']})"
    if op == 'release':
        effect = 'the queue remains paused' if current['paused'] else 'the worker can start eligible jobs'
        label = f"Release waiting job {jid} ({job['kind']}) from hold. {effect.capitalize()}."
    return label, {'queue_revision': current['revision']}


def _status(row):
    if row['status'] == 'queued':
        return 'waiting (held)' if row['held'] else 'waiting'
    return row['status'] + (' (stop requested)' if row['status'] == 'running' and row['cancel'] else '')


def _list(store, args):
    if 'job_id' in args:
        where, parameters = 'j.id=?', (args['job_id'],)
    elif 'run_id' in args:
        where = """json_extract(j.payload,'$.run_id')=? AND NOT EXISTS
                   (SELECT 1 FROM items WHERE kind='job_history_hidden' AND id=j.id)"""
        parameters = (args['run_id'],)
    else:
        where, parameters = "j.status IN ('queued','running')", ()
    with store.connect() as db:
        rows = db.execute(f"""
            SELECT j.id,j.kind,j.status,j.cancel,COALESCE(q.held,0) AS held,
                   json_extract(j.payload,'$.run_id') AS run_id, COUNT(*) OVER () AS total,
                   SUM(j.status='queued') OVER () AS waiting, SUM(j.status='running') OVER () AS running,
                   SUM(j.status='queued' AND COALESCE(q.held,0)<>0) OVER () AS held_count
            FROM jobs j LEFT JOIN job_queue q ON q.job_id=j.id WHERE {where}
            ORDER BY CASE j.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,
                     CASE WHEN j.status='queued' THEN COALESCE(q.position,j.rowid) END, j.rowid DESC
            LIMIT ?
            """, (*parameters, LIMIT + 1)).fetchall()
    if not rows and 'job_id' in args:
        raise ValueError(f"No job matches the exact ID {args['job_id']}.")
    jobs = [{'job_id': r['id'], 'kind': r['kind'], 'state': _status(r), 'run_id': r['run_id']} for r in rows[:LIMIT]]
    lines = [' · '.join(str(value) for value in row.values() if value is not None) for row in jobs]
    if rows and 'job_id' not in args:
        totals = rows[0]
        lines.insert(0, f"{totals['total']} total · {totals['running']} running · {totals['waiting']} waiting "
                        f"({totals['held_count']} held)")
    if len(rows) > LIMIT:
        lines.append(f'First {LIMIT} jobs shown. Use a run or exact job ID to narrow the list.')
    empty = 'No jobs in the visible history for this run.' if 'run_id' in args else 'There are no waiting or running jobs.'
    return {'jobs': jobs, 'text': '\n'.join(lines) or empty}


def _read_receipt(db, request_id):
    row = db.execute('SELECT body FROM items WHERE kind=? AND id=?', (RECEIPTS, request_id)).fetchone()
    return json.loads(row[0]) if row else None


def _wake_after_release(store, request_id):
    # Launch only after the change commits. A retry can recover a process exit
    # between commit and launch. A worker still acquires the native OS lease.
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        receipt = _read_receipt(db, request_id)
        if receipt['worker'] != 'pending':
            return receipt
        current = queue.snapshot(db)
        target = next((j for j in current['waiting'] if j['id'] == receipt['job_id']), None)
        if current['paused'] or current['update_active'] or not target or target['held'] or disk_stop.stop_reason(store):
            receipt['worker'] = 'not_needed'
        else:
            try:
                engine.launch_worker(store)
            except (OSError, RuntimeError):
                receipt['worker'] = 'failed'
            else:
                receipt['worker'] = 'requested'
        db.execute('UPDATE items SET body=? WHERE kind=? AND id=?', (json.dumps(receipt), RECEIPTS, request_id))
    return receipt


def execute(store, action, args, bindings, *, request_id, prior=()):
    if action == 'list_jobs':
        return _list(store, args)
    if not isinstance(request_id, str) or not request_id:
        raise ValueError('A reviewed job-control request is required.')
    jid, op, revision = args['job_id'], ACTIONS[action], bindings['queue_revision']
    reviewed_revision = revision
    for outcome in prior:
        if outcome.get('queue_before_revision') == revision:
            revision = outcome['queue_after_revision']
    target = {'job_id': jid, 'operation': op, 'queue_before_revision': revision, 'reviewed_revision': reviewed_revision}
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        receipt = _read_receipt(db, request_id)
        if receipt:
            if any(receipt[key] != value for key, value in target.items()):
                raise ValueError('This request already belongs to another reviewed queue change.')
        else:
            current = queue.change_in_transaction(store, db, op, revision, jid)
            observed = next((job for job in current['waiting'] if job['id'] == jid), None)
            if not observed or bool(observed['held']) != (op == 'hold'):
                raise ValueError('The native queue could not verify the reviewed change.')
            receipt = {**target, 'queue_after_revision': current['revision'],
                       'worker': 'pending' if op == 'release' and not current['paused'] else 'not_needed'}
            db.execute('INSERT INTO items VALUES (?,?,?)', (RECEIPTS, request_id, json.dumps(receipt)))
    if receipt['worker'] == 'pending':
        receipt = _wake_after_release(store, request_id)
    job = store.job(jid)
    state = _status(job) if job else 'no longer present'
    text = f"Recorded {'hold' if op == 'hold' else 'release'} for {jid}. The job is now {state}."
    if receipt['worker'] == 'failed':
        text += ' The worker could not start. Use Start / recover queue in Activity.'
    return {'text': text, 'job_id': jid, 'state': state, 'operation': op,
            'queue_before_revision': receipt['queue_before_revision'], 'queue_after_revision': receipt['queue_after_revision']}
