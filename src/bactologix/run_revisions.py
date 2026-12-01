"""Revise a saved run through the guided editor without changing its history."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import compute_memory, draft_edits, run_config
from .runs import check_run_files, create_run, current_controller, tree_digest


from .storage_guard import mutation

def source(store, rid, *, full=True, recheck_input_content=True):
    draft_edits.recover(store)
    run = store.get('runs', rid)
    if not run:
        raise ValueError('Choose an existing run.')
    if run.get('run_type') == 'followup':
        raise ValueError('Create a new reviewed follow-up from the screening run to change these settings')
    if store.get('run_visibility', rid, {}).get('archived'):
        raise ValueError('Restore this run from Archived before editing its settings.')
    if any(j['kind'] == 'workflow' and j['payload'].get('run_id') == rid
           and j['status'] in {'queued', 'running'} for j in store.jobs()):
        raise ValueError('Wait for the queued or running job to finish before editing this run.')
    current_controller(store, run)
    if full:
        check_run_files(run, full=recheck_input_content)
        if tree_digest(Path(run['folder']) / 'workflow') != run['workflow_sha256']:
            raise ValueError('The saved workflow source changed. Create a new run.')
    return run


def signature(run):
    fields = ('id', 'tool', 'sample', 'config', 'config_sha256', 'workflow_sha256', 'commit',
              'installation', 'inputs', 'rule_cache', 'cores', 'memory_mb', 'run_type')
    if run.get('draft_generation'):
        fields += ('draft_generation',)
    return hashlib.sha256(json.dumps({k: run.get(k) for k in fields}, sort_keys=True).encode()).hexdigest()


def editor(store, rid):
    # Display saved settings without rereading every raw read or database. This
    # is not permission to revise: apply calls source(full=True) afresh and
    # verifies the original editor signature before creating a new run.
    run = source(store, rid, full=False)
    from .medaka_review import editor_text
    text = editor_text(store, run['tool'], run['config'], run=run)
    return {'edit_run': {k: run[k] for k in ('id', 'tool', 'sample', 'label', 'cores', 'memory_mb')}
            | {'can_edit_draft': draft_edits.available(store, run, draft_edits.jobs_for(store, run)),
               'signature': signature(run), 'swap_mb': compute_memory.policy(run)['swap_mb']}, 'run_config': run_config.editor(run['tool'], text),
            'run_config_view': 'settings', 'keep_modal': True}


@mutation
def apply(store, payload, *, plan_receipt=None):
    if payload.get("variant") and payload.get("in_place"):
        raise ValueError("Choose a separate result variant or save an editable draft.")
    if payload.get("variant"):
        from . import variants
        with variants.freeze(store, payload.get("id")):
            parent = source(store, payload.get("id"), recheck_input_content=False)
            variants.eligible(store, parent)
            child = _apply(store, parent, payload)
            try:
                return variants.branch(store, parent, child)
            except BaseException:
                import shutil
                shutil.rmtree(child["folder"], ignore_errors=True)
                with store.connect() as db:
                    db.execute("DELETE FROM items WHERE kind='runs' AND id=?", (child["id"],))
                raise
    parent = source(store, payload.get('id'), recheck_input_content=False)
    return _apply(store, parent, payload, plan_receipt=plan_receipt)


def _apply(store, parent, payload, *, plan_receipt=None):
    # A separate draft verifies every parent fingerprint as create_run stages
    # its inputs. In-place edits retain the original hashes for native launch.
    config = payload.get('config')
    if config is not None:
        if payload.get('signature') != signature(parent):
            raise ValueError('This run changed while the editor was open. Reopen Edit settings.')
        if not isinstance(config, dict) or config.get('tool') != parent['tool'] or not isinstance(config.get('text'), str):
            raise ValueError('The configuration belongs to another pipeline.')
        text = run_config.compile_config(parent['tool'], config['text'], config.get('changes'))
    else:
        text = payload['text']  # Compatibility with older application clients.
    if 'swap_mb' in payload:
        text = compute_memory.with_swap(text, payload['swap_mb'])
    if payload.get('variant') and parent['tool'] == 'basis':
        # Results belong to the new run, even when the parent used a shared
        # external payload store. Database/resource paths remain unchanged.
        import yaml
        cfg = yaml.safe_load(text)
        if isinstance(cfg.get('storage'), dict):
            cfg['storage'].pop('native_results_directory', None)
        text = yaml.safe_dump(cfg, sort_keys=False)
    run_config.validate(parent['tool'], text)
    cores, memory = int(payload.get('cores', parent['cores'])), int(payload.get('memory_mb', parent['memory_mb']))
    if not 1 <= cores <= 512 or not 512 <= memory <= 2000000:
        raise ValueError('CPU or memory budget is outside the supported range')
    if payload.get('in_place') is True:
        kwargs = {'plan_receipt': plan_receipt} if plan_receipt else {}
        return draft_edits.save(store, parent, text, cores, memory, payload.get('signature'), **kwargs)
    child = create_run(store, parent['tool'], parent['sample'], text, cores, memory,
                       parent['id'], parent['label'] + ' · revised', parent['installation'],
                       expected_inputs=parent['inputs'], register=not payload.get('variant'))
    try:
        child['parent_draft_generation'] = parent.get('draft_generation', 0)
        child['rule_cache'] = parent.get('rule_cache', child['rule_cache'])
        Path(child['folder'], 'bactologix-run.json').write_text(json.dumps(child, indent=2) + '\n')
        if not payload.get('variant'):
            store.put('runs', child['id'], child)
        return child
    except BaseException:
        if payload.get('variant'):
            import shutil
            shutil.rmtree(child['folder'], ignore_errors=True)
        raise
