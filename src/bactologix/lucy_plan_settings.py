"""Present installed HybAs settings to Lucy and compile choices through the native editor."""
from pathlib import Path
import re
import sqlite3

from . import aware_modes, draft_edits, run_config, run_revisions, setup_advice_source
from .catalog import supported
from .lucy_settings_advice import _aware_plus, _read_declaration
from .runs import parse_config


# Only non-identifying workflow choices are exported. Files, model paths, raw
# identifiers, free text and managed fields never enter the planner's context.
FIELDS = (
    'aware_mode', 'kraken_decision_mode', 'run_kraken', 'aware_run_until',
    'kraken_review_before_filtering', 'aware_statistics', 'aware_preserve_groups',
    'polish_mode', 'racon_rounds', 'run_polypolish', 'medaka_model_selection_policy',
    'keep_percent', 'run_busco', 'run_prokka', 'run_multiqc', 'min_fasta_length',
)
BOOL = {'run_kraken', 'kraken_review_before_filtering', 'aware_statistics', 'aware_preserve_groups',
        'run_polypolish', 'run_busco', 'run_prokka', 'run_multiqc'}
NUMERIC = {'racon_rounds', 'keep_percent', 'min_fasta_length'}


def _source(store, run_id, sample):
    if run_id is not None:
        run = store.get('runs', run_id)
        if not run or run.get('tool') != 'hybas':
            raise ValueError('Choose a saved HybAs run to inspect its settings.')
        if (any(not isinstance(run.get(key), str) for key in ('folder', 'config', 'commit'))
                or not isinstance(run.get('sample'), dict)):
            raise ValueError('The saved run lacks the source or configuration metadata required to inspect these settings.')
        source = Path(run['folder']) / 'workflow'
        template = source / 'config.example.yaml'
        defaults = {}
        if (supported('hybas', run['commit'], store) and template.resolve().is_relative_to(source.resolve())
                and not template.is_symlink() and template.is_file()
                and template.stat().st_size <= setup_advice_source.MAX_CONFIG_BYTES):
            defaults = parse_config(template.read_text(encoding='utf-8'))
        return run['config'], defaults, source, run['commit'], run['sample'], run
    evidence = setup_advice_source.load(store, 'hybas')
    install = store.get('installs', evidence['installation']) if evidence['installation'] else None
    source = Path(install['source']) if evidence['verified'] else None
    if isinstance(sample, str):
        sample = store.get('samples', sample)
    text = run_config.defaults(store, 'hybas') if evidence['verified'] else '{}'
    return text, evidence['defaults'], source, evidence['commit'], sample or {}, None


def _public_value(name, value, options):
    if name in NUMERIC:
        return value if type(value) in (int, float) else None
    if name in BOOL and type(value) is bool:
        return value
    if isinstance(value, str) and value in options:
        return value
    return None


def _stage(name, values, platforms):
    polish = values.get('polish_mode')
    if name in {'racon_rounds', 'medaka_model_selection_policy', 'run_polypolish'}:
        if not platforms:
            return None, 'Select inputs to determine whether this polishing stage applies.'
        if name in {'racon_rounds', 'medaka_model_selection_policy'} and 'Nanopore' not in platforms:
            return False, 'This stage needs Nanopore reads.'
        if name == 'run_polypolish' and 'Illumina' not in platforms:
            return False, 'Polypolish needs Illumina reads.'
        modes = {'racon_rounds': {'racon', 'medaka', 'tripolish', 'auto'},
                 'medaka_model_selection_policy': {'medaka', 'tripolish', 'auto'},
                 'run_polypolish': {'tripolish', 'auto'}}
        if polish not in modes[name]:
            return False, 'This stage is disabled by the polishing mode.'
    if name in {'kraken_review_before_filtering', 'aware_run_until', 'aware_statistics', 'aware_preserve_groups'}:
        if values.get('aware_mode') == 'off' or values.get('run_kraken') is False or values.get('kraken_decision_mode') == 'off':
            return False, 'AWARE identification and filtering are off.'
    return True, ''


def _model(store, run_id, sample):
    text, defaults, source, commit, sample, run = _source(store, run_id, sample)
    cfg = parse_config(text)
    fields = {r['name']: r for r in run_config.editor('hybas', text)['fields']}
    aware = _aware_plus(source)
    platforms = _read_declaration(sample, None)[0]
    mode = {frozenset(('Illumina',)): 'illumina_only', frozenset(('Nanopore',)): 'ont_only',
            frozenset(('Illumina', 'Nanopore')): 'hybrid', frozenset(('PacBio',)): 'pacbio_only',
            frozenset(('Illumina', 'PacBio')): 'illumina_pacbio'}.get(frozenset(platforms))
    rows = []
    for name in FIELDS:
        row = fields.get(name)
        if not row:
            continue
        options = list(row['options'])
        available = name in defaults and not row['managed']
        if name == 'aware_mode' and not aware:
            available = {'run_kraken', 'kraken_decision_mode'} <= defaults.keys()
            options = ['off'] if available else []
        value = cfg.get(name, defaults.get(name))
        if name == 'aware_mode' and not aware and available:
            value = 'off' if cfg.get('run_kraken') is False or cfg.get('kraken_decision_mode') == 'off' else 'legacy'
        active, reason = _stage(name, {**defaults, **cfg}, platforms)
        rows.append(dict(name=name, label=row['label'], group=row['group'], kind=row['kind'],
                         value='legacy' if name == 'aware_mode' and value == 'legacy' else _public_value(name, value, options),
                         default=_public_value(name, defaults.get(name), options), options=options,
                         available=available, active=active if available else False,
                         reason=reason if available else 'This installed configuration does not expose this setting.'))
    return dict(pipeline='hybas', commit=commit, read_mode=mode, fields=rows,
                signature=run_revisions.signature(run) if run else None), (text, fields, defaults, platforms, aware)


def planning_options(store, run_id=None, *, sample=None):
    return _model(store, run_id, sample)[0]


def resolve_settings(store, overrides, run_id=None, *, sample=None):
    """Return native form changes and public review rows for the proposed settings."""
    if not isinstance(overrides, dict) or any(name not in FIELDS for name in overrides):
        raise ValueError('Choose named settings from the installed HybAs options.')
    model, (text, fields, defaults, platforms, aware) = _model(store, run_id, sample)
    if not defaults and not overrides:
        return {}, []
    public = {r['name']: r for r in model['fields']}
    requested = dict(overrides)
    cfg = parse_config(text)
    for name, value in requested.items():
        row = public.get(name)
        if not row or not row['available']:
            raise ValueError(f'The selected HybAs source does not expose {name}.')
        if (_public_value(name, value, row['options']) is None
                or name == 'racon_rounds' and type(value) is not int):
            raise ValueError(f'Choose a supported value for {name}.')
        if name == 'polish_mode' and value in {'racon', 'medaka'} and platforms and 'Nanopore' not in platforms:
            raise ValueError('This polishing mode requires Nanopore reads in the selected input.')
    # Preserve the same AWARE compatibility switches as the native editor.
    mode = requested.get('aware_mode')
    desired = dict(requested)
    if mode and mode != 'legacy':
        resolved = aware_modes.resolve({**cfg, 'aware_mode': mode})
        related = ('run_kraken', 'kraken_decision_mode', 'aware_run_until', 'aware_preserve_groups',
                   'aware_statistics', 'kraken_review_before_filtering')
        for name in related:
            if name in resolved and (name in cfg or name in defaults or name in ('run_kraken','kraken_decision_mode')):
                if name in requested and requested[name] != resolved[name]:
                    raise ValueError(f'{name} conflicts with the requested AWARE mode.')
                desired[name] = resolved[name]
        if not aware:
            desired.pop('aware_mode')
    final = {**defaults, **cfg, **desired}
    for name in requested.keys() - {'aware_mode'}:
        active, reason = _stage(name, final, platforms)
        if active is not True:
            raise ValueError(f'{name}: {reason}')
    changes = {fields[name]['key']: str(value).lower() if type(value) is bool and fields[name]['kind'] == 'select'
               else value for name, value in desired.items()}
    if changes:
        compiled = parse_config(run_config.validate('hybas', run_config.compile_config('hybas', text, changes)))
        effective = aware_modes.resolve(compiled)
        for name in requested:
            if name in desired and compiled.get(name) != effective.get(name):
                raise ValueError(f'The active AWARE mode overrides {name}. Review the mode before saving.')
    rows = []
    for name,row in public.items():
        before = row['value']
        after = requested.get(name, desired.get(name, before))
        if name in requested:
            source = 'user override'
        elif name in desired and after != before:
            source = 'compatibility'
        elif run_id is not None:
            source = 'saved setting'
        elif name in cfg and cfg[name] != defaults.get(name):
            source = 'workspace setting'
        else:
            source = 'installed default'
        active, reason = _stage(name, final, platforms)
        rows.append(dict(name=name, label=row['label'], before=before, after=after, source=source,
                         available=row['available'], active=active if row['available'] else False,
                         reason=reason if row['available'] else row['reason']))
    return changes, rows


def _receipt_run(store, run_id, receipt):
    if receipt:
        prior = store.get('lucy_plan_edit_receipts', receipt[0])
        if prior:
            if prior.get('run_id') != run_id or prior.get('signature') != receipt[1]:
                raise ValueError('The request ID was already used for a different edit.')
            run = store.get('runs', run_id)
            if not run:
                raise ValueError('The saved run has since been removed.')
            if prior.get('run_signature') != run_revisions.signature(run):
                raise ValueError('This approved edit was saved, but the run has since changed. Review its current settings.')
            return run
    return None


def save_settings(store, run_id, overrides, expected_signature, *, receipt=None):
    """Save to the reviewed run revision using its frozen workflow and native provenance writer."""
    if not isinstance(expected_signature, str) or not re.fullmatch(r'[a-f0-9]{64}', expected_signature):
        raise ValueError('Review the saved run before changing its settings.')
    if receipt is not None:
        if (not isinstance(receipt, (tuple, list)) or len(receipt) != 2 or
                any(not isinstance(x, str) or not x or len(x) > 256 for x in receipt)):
            raise ValueError('Invalid settings request receipt.')
        previous = _receipt_run(store, run_id, receipt)
        if previous is not None:
            return previous
    try:
        run = run_revisions.source(store, run_id, full=False)
        if run_revisions.signature(run) != expected_signature:
            raise ValueError('The saved draft changed since preview. Review its current settings.')
        if not draft_edits.available(store, run, draft_edits.jobs_for(store, run)):
            raise ValueError('The run is no longer an editable draft.')
        changes, _ = resolve_settings(store, overrides, run_id)
        return run_revisions.apply(store, dict(id=run_id, signature=expected_signature, in_place=True,
                                   config=dict(tool='hybas', text=run['config'], changes=changes)), plan_receipt=receipt)
    except (ValueError, sqlite3.IntegrityError):
        # A concurrent copy can win the atomic write after the first check.
        previous = _receipt_run(store, run_id, receipt)
        if previous is not None:
            return previous
        raise
