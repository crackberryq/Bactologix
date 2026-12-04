"""Preview and save narrowly scoped conversational edits on one existing HybAs draft."""
from pathlib import Path
import json
import re

from . import draft_edits, run_config, run_revisions
from .catalog import supported
from .runs import freeze_config, parse_config, prepare_config
from .setup_advice_source import HYBAS_PROFILES


LABELS = {'aware_off': 'AWARE off (Kraken identification and filtering disabled)',
          'polypolish_only': 'Illumina-only Polypolish (HybAs tripolish mode with Polypolish enabled)'}


def _operations(raw):
    if (not isinstance(raw, (tuple, list)) or not raw or
            any(not isinstance(item, str) or item not in LABELS for item in raw)):
        raise ValueError('Choose AWARE off, Illumina-only Polypolish, or both.')
    return [name for name in LABELS if name in raw]


def _editable(store, rid):
    if not isinstance(rid, str) or not rid:
        raise ValueError('Choose the saved draft to edit.')
    run = run_revisions.source(store, rid, full=False)
    if run['tool'] != 'hybas':
        raise ValueError('These settings apply to a HybAs draft.')
    if not draft_edits.available(store, run, draft_edits.jobs_for(store, run)):
        raise ValueError('This run is no longer an editable draft. Its settings cannot be changed in place.')
    if not supported('hybas', run['commit'], store):
        raise ValueError('This draft uses a HybAs commit without a supported Bactologix adapter.')
    return run


def _requested(run, ops, cfg):
    desired = {}
    if 'aware_off' in ops:
        contract = Path(run['folder']) / 'workflow/app/aware-outputs.json'
        if contract.exists():
            try:
                mode_interface = json.loads(contract.read_text()).get('modes_interface')
            except (ValueError, AttributeError, OSError) as exc:
                raise ValueError('The saved HybAs AWARE capability could not be verified.') from exc
            if mode_interface is not None and (type(mode_interface) is not int or mode_interface != 1):
                raise ValueError('The saved HybAs AWARE mode interface is unsupported.')
        else:
            mode_interface = None
        if mode_interface == 1:
            desired['aware_mode'] = 'off'
        elif cfg.get('aware_mode', 'legacy') != 'legacy':
            raise ValueError('The frozen workflow lacks the AWARE mode interface required by this draft.')
        desired.update(run_kraken=False, kraken_decision_mode='off')
        for field, value in (('kraken_review_before_filtering', False), ('aware_run_until', 'assembly'),
                             ('aware_statistics', False), ('aware_preserve_groups', False)):
            if field in cfg:
                desired[field] = value
    if 'polypolish_only' in ops:
        profile = HYBAS_PROFILES.get(run['commit'])
        if profile not in {'hybas9', 'hybas10'}:
            raise ValueError('The Polypolish-only route has not been verified for the HybAs commit saved in this draft.')
        sample = run['sample']
        if sample['mode'] != 'illumina_only' or (profile == 'hybas10' and cfg.get('run_mode') not in {None, 'auto', 'illumina_only'}):
            raise ValueError('Polypolish alone requires an Illumina-only HybAs draft. Check this draft’s recorded read mode.')
        if sample.get('input_manifest'):
            from .hybas_manifest_schema import validate_manifest
            reviewed = validate_manifest({'schema_version': 1, 'samples': [sample['input_manifest']]},
                                         base_dir=Path(sample['path']))
            if reviewed['selections'][0]['selected_mode'] != 'illumina_only':
                raise ValueError('The saved read libraries do not support an Illumina-only polishing route.')
        desired.update(polish_mode='tripolish', run_polypolish=True)
    return desired


def _config(store, run, ops):
    original = run['config']
    cfg = parse_config(original)
    wanted = _requested(run, ops, cfg)
    fields = {row['name']: row for row in run_config.editor('hybas', original)['fields']}
    changes = {}
    for name, value in wanted.items():
        if cfg.get(name) == value:
            continue
        row = fields.get(name)
        if not row or row['managed']:
            raise ValueError('The saved draft has no editable field for ' + name + '.')
        # The v2 auto/true/false controls are select boxes; v1 uses booleans.
        changes[row['key']] = str(value).lower() if type(value) is bool and row['kind'] == 'select' else value
    payload = {'tool': 'hybas', 'text': original, 'changes': changes}
    compiled = run_config.compile_config('hybas', original, changes)
    run_config.validate('hybas', compiled)
    folder = Path(run['folder'])
    installation = dict(store.get('installs', run['installation']), source=str(folder / 'workflow'))
    prepared = prepare_config(store, 'hybas', run['sample'], compiled, run['memory_mb'], installation)
    if any(prepared.get(name) != value for name, value in wanted.items()):
        raise ValueError('The native workflow could not apply every setting to this draft.')
    frozen = freeze_config(prepared, 'hybas', folder, run.get('frozen_manifest'), run['cores'], run['memory_mb'])
    return payload, frozen


def preview(store, run_id, operations):
    """Compute a source-checked preview without changing the draft or queuing work."""
    run = _editable(store, run_id)
    ops = _operations(operations)
    _, frozen = _config(store, run, ops)
    return {'pending': {'id': run_id, 'signature': run_revisions.signature(run), 'operations': ops},
            'summary': ' and '.join(LABELS[op] for op in ops),
            'changed': parse_config(frozen) != parse_config(run['config'])}


def save(store, pending):
    """Apply a confirmed edit to its exact revision through the native in-place writer."""
    if not isinstance(pending, dict) or not isinstance(pending.get('signature'), str) or not re.fullmatch('[0-9a-f]{64}', pending['signature']):
        raise ValueError('Review these draft changes before saving.')
    run = _editable(store, pending.get('id'))
    ops = _operations(pending.get('operations'))
    signature = pending['signature']
    if signature != run_revisions.signature(run):
        # A lost acknowledgement may replay immediately after the edit. Match
        # both its starting revision and its entire frozen result, never just a flag.
        history = run.get('draft_edit_history') or []
        if history:
            prior = {**run, **history[-1], 'draft_generation': history[-1]['generation']}
            if (signature == run_revisions.signature(prior) and
                    (prior['cores'], prior['memory_mb']) == (run['cores'], run['memory_mb'])):
                _, expected = _config(store, prior, ops)
                if parse_config(expected) == parse_config(run['config']):
                    return run
        raise ValueError('This draft changed since Lucy’s preview. Review its current settings before saving.')
    config, frozen = _config(store, run, ops)
    if parse_config(frozen) == parse_config(run['config']):
        return run
    return run_revisions.apply(store, {'id': run['id'], 'signature': signature,
                                       'config': config, 'in_place': True})
