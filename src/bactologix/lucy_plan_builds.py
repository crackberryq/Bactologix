"""Connect GeneScope build identity and signed storage cleanup to Lucy's plan review."""
from . import databases, storage_cleanup


TOOLS = {
    'list_reference_builds': {
        'effect': 'read',
        'description': ('List GeneScope Database Builder records with their exact build IDs, dates, versions '
                        'and current default. Two builds from the same specification have different IDs.'),
        'parameters': {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False},
    },
    'delete_reference_build': {
        'effect': 'queue',
        'description': ('Review permanent deletion of one completed GeneScope database build with the native '
                        'storage checks. Requires the exact build ID chosen by the user. For an ambiguous '
                        'name or duplicate, list builds first. Explicit deletion approval queues the job.'),
        'parameters': {'type': 'object',
                       'properties': {'build_id': {'type': 'string', 'minLength': 1, 'maxLength': 128}},
                       'required': ['build_id'], 'additionalProperties': False},
    },
}


def summary(record):
    """Small identity record for model retrieval. Exclude specification contents and local paths."""
    return {key: record.get(key) or '' for key in ('id', 'name', 'version', 'created', 'status')}


def _list(store):
    rows = store.all('database_builds')
    default = next((r.get('path') for r in databases.panel(store, 'micpscope')['rows'] if r['id'] == 'reference'), '')
    builds = [{**summary(row), 'selected_default': bool(default and default == row.get('result_path'))}
              for row in rows if row.get('tool') == 'micpscope' and row.get('id')]
    builds.sort(key=lambda r: (r['created'], r['id']), reverse=True)
    lines = [f'{len(builds)} GeneScope database builds in this workspace.']
    for number, row in enumerate(builds, 1):
        parts = [row['id'], row['name'], row['version'], row['created'], row['status']]
        if row['selected_default']:
            parts.append('selected for future drafts')
        lines.append(f"{number}. " + ' · '.join(filter(None, parts)))
    return {'text': '\n'.join(lines), 'builds': builds,
            'context': {'last_lookup': 'reference_builds', 'kind': 'reference_build',
                        'choices': [row['id'] for row in builds], 'displayed_count': len(builds)}}


def ground(store, action, args):
    if action == 'list_reference_builds':
        return 'List GeneScope database builds with their exact IDs and default selection', {}
    if action != 'delete_reference_build':
        raise ValueError('Unknown GeneScope build action.')
    key = args['build_id']
    plan = storage_cleanup.preview(store, [{'kind': 'reference_build', 'id': key}])
    if plan['blocked']:
        raise ValueError(f"GeneScope build {key} cannot be deleted. " + ' '.join(plan['blocked']))
    candidate, = plan['candidates']
    label = (f"Permanently discard GeneScope build {candidate['label']}. "
             f"Its generated reference package and frozen build files occupy {plan['logical_bytes']:,} logical bytes. "
             "Original inputs and job history are retained.")
    return label, {'build_id': key, 'plan_id': plan['id'], 'signature': plan['signature']}


def execute(store, action, args, bindings, *, request_id, prior=()):
    if action == 'list_reference_builds':
        return _list(store)
    if action != 'delete_reference_build' or args['build_id'] != bindings.get('build_id'):
        raise ValueError('Choose the exact build from the reviewed deletion.')
    key = args['build_id']
    job_id = storage_cleanup.request(store, bindings['plan_id'], bindings['signature'],
                                     storage_cleanup.CONFIRMATION, True,
                                     reviewed_build={'request_id': request_id, 'build_id': key})
    job = store.job(job_id)
    receipt = store.get('storage_cleanup_receipts', job_id, {})
    if (receipt.get('status') == 'completed'
            and receipt.get('targets') == [{'kind': 'reference_build', 'id': key}]
            and store.get('database_builds', key) is None):
        status, text = 'completed', f'Verified deletion of GeneScope build {key} in cleanup receipt {job_id}.'
    elif job and job['status'] in ('queued', 'running'):
        status = job['status']
        text = f'Cleanup job {job_id} is {status} for GeneScope build {key}.'
    elif job and job['status'] in ('failed', 'cancelled', 'interrupted'):
        status = 'failed'
        text = f"Cleanup job {job_id} for {key} is {job['status']}. Check its cleanup receipt in Storage."
    else:
        raise ValueError(f'Could not verify a completed native cleanup receipt for {key}. Check job {job_id}.')
    return {'status': status, 'text': text, 'job_ids': [job_id], 'build_id': key}
