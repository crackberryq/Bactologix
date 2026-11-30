"""A single confirmed run revision and three ordinary, dependency-ordered native jobs."""
import json
import re

from . import readiness
from .run_revisions import signature
from .store import identifier


ACTIONS = ('dry-run', 'check-environments', 'run')
LABELS = ('Validation', 'Environment check', 'Execution')


def _eligible(run):
    if (run.get('completed') or run.get('identification', {}).get('decision_path')
            or run.get('aware', {}).get('continuation_path') or run.get('identification', {}).get('state') == 'awaiting_review'
            or run.get('aware', {}).get('state') in {'complete', 'continuation_ready'}):
        raise ValueError('This run is completed or at a review checkpoint. Review its recorded state before continuing.')


def start(store, rid, generation, token):
    from . import engine
    from .runs import validate_launch
    if type(generation) is not int or generation < 0 or not isinstance(token, str) or not re.fullmatch(r'[a-f0-9]{32}', token):
        raise ValueError('Reopen the current run to review the three steps.')
    def received():
        record = store.get('run_preflight_chains', token)
        if record and (record['run_id'], record['generation']) != (rid, generation):
            raise ValueError('This submission already belongs to another run revision.')
        return record
    record = received()
    if not record:
        engine._check_queue_platform(store)
        try:
            run = validate_launch(store, rid, 'dry-run', full_inputs=False)
            _eligible(run)
            record = dict(id=token, run_id=rid, generation=generation, signature=signature(run))
            store.submit('workflow', {'run_id':rid, 'action':'dry-run'}, expected_draft_generation=generation,
                         preflight_chain=record)
        except ValueError:
            if not received():
                raise
        record = received()
    if any((store.job(jid) or {}).get('status') == 'queued' for jid in record['jobs']):
        engine.launch_worker(store)
    return record


def jobs(db, record, run, first_id):
    """Called inside Store's ordinary admission transaction after the native queue guards."""
    if signature(run) != record['signature']:
        raise ValueError('The saved run revision changed while queueing. Review the chain again.')
    _eligible(run)
    ids = [first_id, identifier('job'), identifier('job')]
    rows = []
    for i, action in enumerate(ACTIONS):
        payload = {'action': action, 'run_id': run['id'], 'preflight_chain': record['id']}
        if i:
            payload['preflight_after'] = ids[i-1]
        rows.append((ids[i], payload))
    db.execute("INSERT INTO items VALUES ('run_preflight_chains',?,?)",
               (record['id'], json.dumps({**record, 'jobs': ids})))
    return rows


def require_available(store, run, job_id):
    receipt = store.get('run_environment_checks', run['id'], {})
    if (receipt.get('job') != job_id or receipt.get('status') != 'checked'
            or receipt.get('identity') != readiness.identity(store, run) or not isinstance(receipt.get('rows'), list)):
        raise ValueError('The environment check for this exact run and job is no longer current. Review the run before executing.')
    missing = [row['name'] for row in receipt['rows'] if readiness.environment_state(row) != 'Available']
    if missing:
        raise ValueError('Required environments are missing or incomplete: '+', '.join(missing)+'. Review Install environments before trying again.')


def check_stage(store, run, job):
    payload = job['payload']
    record = store.get('run_preflight_chains', payload['preflight_chain'])
    if not record or run['id'] != record['run_id'] or signature(run) != record['signature']:
        raise ValueError('The run revision has changed since the three steps were confirmed.')
    _eligible(run)
    i = ACTIONS.index(payload['action'])
    if record['jobs'][i] != job['id']:
        raise ValueError('This job does not belong to the confirmed run chain.')
    if i:
        previous = store.job(record['jobs'][i-1])
        if (not previous or previous['status'] != 'succeeded' or previous['cancel']
                or previous['payload'].get('preflight_chain') != record['id']
                or previous['id'] != payload.get('preflight_after')):
            raise ValueError('The preceding step in this run chain did not succeed.')
        if i == 2:
            require_available(store, run, previous['id'])


def status(store, record):
    lines = ['Checked run '+record['run_id']+'.']
    previous_status = None
    for label, jid in zip(LABELS, record['jobs']):
        job = store.job(jid)
        status = job['status'] if job else 'unavailable'
        reason = ' · '+str(job['error'])[:280] if job and job.get('error') else ''
        waiting = ' (waiting for the previous step)' if status == 'queued' and previous_status in {'queued', 'running'} else ''
        lines.append(f'{label} · {jid} · {status}{waiting}{reason}')
        previous_status = status
    return '\n'.join(lines)
