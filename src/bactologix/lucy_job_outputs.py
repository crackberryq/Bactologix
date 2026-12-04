"""Bind a read to the job identities returned by a reviewed plan step."""
import json

from .lucy_plan_jobs import _status


# A sequence start returns a sequence coordinator ID. Its later jobs are separate records.
PRODUCERS = {'run_checked': 'job_ids', 'hold_job': 'job_id', 'release_job': 'job_id'}
LIMIT = 100


def prepare(step, earlier):
    index = step['args']['source_step']
    if not 1 <= index <= len(earlier) or earlier[index - 1]['action'] not in PRODUCERS:
        raise ValueError('Choose an earlier checked-run, hold-job or release-job step for its returned jobs.')
    source = earlier[index - 1]
    action = source['action']
    return {**step, 'label': f'Read the current states of the jobs returned by step {index} ({action})',
            'bindings': {'producer': action, 'target': source['args'].get('job_id') or source['args']['run_id']}}


def read(store, step, prior):
    index = step['args']['source_step']
    producer, target = step['bindings']['producer'], step['bindings']['target']
    outcome = prior[index - 1] if 1 <= index <= len(prior) else None
    key = PRODUCERS[producer]
    if not isinstance(outcome, dict) or key not in outcome or outcome.get('status') in ('failed', 'skipped', 'manual'):
        raise ValueError(f'Step {index} has no verified job receipt.')
    run = None
    if producer == 'run_checked':
        context = outcome.get('context')
        run = context.get('last_run') if isinstance(context, dict) else None
        if not isinstance(run, str) or not run or target not in ('$draft', run):
            raise ValueError(f'The job receipt does not match the checked run from step {index}.')
        ids = outcome[key]
    else:
        if outcome.get('operation') != producer.split('_')[0] or outcome[key] != target:
            raise ValueError(f'The job receipt does not match the reviewed queue control in step {index}.')
        ids = [outcome[key]]
    if not isinstance(ids, list) or any(not isinstance(j, str) or not j or len(j) > 128 for j in ids):
        raise ValueError(f'Step {index} did not return valid job IDs.')
    if len(ids) != len(set(ids)):
        raise ValueError(f'Step {index} returned duplicate job IDs.')
    if not ids:
        return {'jobs': [], 'source_step': index, 'text': f'Step {index} recorded no job IDs.'}
    with store.connect() as db:
        rows = db.execute("""
            SELECT ref.value AS id, j.kind, j.status, j.cancel, COALESCE(q.held,0) AS held,
                   json_extract(j.payload,'$.run_id') AS run_id, json_extract(j.payload,'$.action') AS action
            FROM json_each(?) ref LEFT JOIN jobs j ON j.id=ref.value LEFT JOIN job_queue q ON q.job_id=j.id
            ORDER BY ref.key
        """, (json.dumps(ids[:LIMIT]),)).fetchall()
    jobs, lines = [], [f'Current states for jobs from step {index} ({producer})']
    for row in rows:
        if row['status'] and run and row['run_id'] != run:
            raise ValueError(f'A job in the receipt for step {index} belongs to a different run.')
        job = {'job_id': row['id'], 'state': _status(row) if row['status'] else 'unavailable'}
        if row['status']:
            job['kind'] = row['kind']
            if isinstance(row['action'], str) and row['action']:
                job['action'] = row['action'][:80]
        jobs.append(job)
        lines.append(' · '.join([job['job_id'], *(job[k] for k in ('kind','action') if k in job), job['state']]))
    if len(ids) > LIMIT:
        lines.append(f'Showing the first {LIMIT} of {len(ids)} job IDs in the receipt.')
    return {'jobs': jobs, 'source_step': index, 'text': '\n'.join(lines)}
