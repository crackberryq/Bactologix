"""Archive or restore one reviewed run using the native visibility transaction."""
from hashlib import sha256
import json

from . import runs
from .storage_guard import mutation


TARGET = {'type': 'object', 'properties': {'run_id': {'type': 'string', 'minLength': 1, 'maxLength': 128}},
          'required': ['run_id'], 'additionalProperties': False}
TOOLS = {
    'archive_run': {'effect': 'write', 'description': 'Move one exact idle saved run from Current to Archived. '
                    'The run files and reports are kept.', 'parameters': TARGET},
    'restore_run': {'effect': 'write', 'description': 'Move one exact archived run back to Current. '
                    'This changes list visibility only.', 'parameters': TARGET},
}
RECEIPTS = 'lucy_run_visibility_receipts'


def _state(db, rid):
    row = db.execute("SELECT body FROM items WHERE kind='runs' AND id=?", (rid,)).fetchone()
    if not row:
        raise ValueError('The selected run no longer exists.')
    run = json.loads(row[0])
    visibility = runs.run_visibility(db, rid)
    # Include the full saved record: a replacement, settings edit or renamed
    # target needs a fresh review. The digest keeps local paths out of the plan.
    signature = sha256(json.dumps([run, visibility], sort_keys=True).encode()).hexdigest()
    return run, bool(visibility.get('archived')), signature


def ground(store, action, args):
    rid, archive = args['run_id'], action == 'archive_run'
    with store.connect() as db:
        db.execute('BEGIN')
        runs.check_archive_targets(db, [rid], archive)
        run, archived, signature = _state(db, rid)
        if archived == archive:
            raise ValueError(f"{rid} is already in {'Archived' if archive else 'Current'}.")
    details = ' · '.join(str(v) for v in (run.get('tool'), (run.get('sample') or {}).get('id')) if v)
    subject = rid + (f' ({details})' if details else '')
    destination = 'Archived' if archive else 'Current'
    return f'Move {subject} to {destination} and keep its files and reports.', {'reviewed_state': signature}


@mutation
def execute(store, action, args, bindings, *, request_id, prior=()):
    if not isinstance(request_id, str) or not request_id:
        raise ValueError('A reviewed run-visibility request is required.')
    rid, archive = args['run_id'], action == 'archive_run'
    target = {'run_id': rid, 'archived': archive, 'reviewed_state': bindings['reviewed_state']}
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT body FROM items WHERE kind=? AND id=?', (RECEIPTS, request_id)).fetchone()
        _, archived, signature = _state(db, rid)
        if row:
            receipt = json.loads(row[0])
            if any(receipt[k] != v for k, v in target.items()):
                raise ValueError('This approval already belongs to a different run-visibility operation.')
            if receipt['result_state'] != signature:
                raise ValueError('This operation already completed and the run later changed. Request a fresh plan.')
        else:
            if archived == archive or signature != target['reviewed_state']:
                raise ValueError('The reviewed run or its visibility changed. Request a fresh plan.')
            runs.archive_in_transaction(db, [rid], archive)
            _, archived, result_state = _state(db, rid)
            if archived != archive:
                raise ValueError('The native run list could not verify this change.')
            db.execute('INSERT INTO items VALUES (?,?,?)',
                       (RECEIPTS, request_id, json.dumps({**target, 'result_state': result_state})))
    destination = 'Archived' if archive else 'Current'
    return {'text': f'{rid} is in {destination}. Its files and reports were kept.',
            'run_id': rid, 'archived': archive, 'context': {'last_run': rid}}
