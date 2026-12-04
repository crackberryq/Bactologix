"""Read reported AMR counts and one saved PathogenFinder2 prediction for a BaSIS run."""
from collections import Counter
import math

from . import basis_methods, metadata_stream
from .evidence_identity import validate_native


MODULES = {'amr': ('amrfinder', 'rgi'), 'pf2': ('pathogenfinder2',)}
LABELS = {'amrfinder':'AMRFinderPlus', 'rgi':'RGI', 'pathogenfinder2':'PathogenFinder2'}
AGGREGATE = 'safety/evidence.json'
IDENTITY = {('schema_version',), ('bactologix',), ('input_hashes',),
            *(('provenance', key) for key in basis_methods._IDENTITY_FIELDS)}
RECORD = {('sample_id',), ('module',), ('execution_status',), ('complete',), ('scope_incomplete',),
          ('module_decision','scope_incomplete'), ('upstream_incomplete',)}
FINDINGS = {('findings','*','gene'), ('findings','*','category'), ('findings','*','evidence_level'), ('findings','*','interpretation'),
            ('findings','*','attributes','passes_threshold'), ('findings','*','attributes','cutoff')}
PREDICTION = {('metrics', key) for key in ('prediction_mean','prediction_std','native_phenotype','uncertainty_type')}


def _single(run, module):
    path = f'safety/evidence/{module}.json'
    result = metadata_stream.read(run['output'], path,
                                  IDENTITY | RECORD | (PREDICTION if module == 'pathogenfinder2' else FINDINGS))
    if result is None:
        return None
    row, _ = result
    if ('schema_version' in row and (type(row['schema_version']) is not int or row['schema_version'] != 1)
            or row.get('module') != module or row.get('sample_id') != run['sample']['id']):
        raise ValueError(f'{path} has a different schema, module or sample identity.')
    if row.get('execution_status') not in basis_methods._STATUSES:
        raise ValueError(f'{path} has no recognized execution status.')
    identity = {key:row[key] for key in ('provenance','bactologix') if key in row}
    identity['samples'] = [{'sample_id':row['sample_id'], 'input_validation':{'input_hashes':row.get('input_hashes', {})}}]
    validate_native(run, identity)
    return row, path


def _aggregate(run, missing):
    extra = set()
    if 'pathogenfinder2' in missing:
        extra.update(PREDICTION)
    if missing & {'amrfinder','rgi'}:
        extra.update(FINDINGS)
    fields = basis_methods._FIELDS | {('records','*',*path) for path in RECORD | extra}
    loaded = metadata_stream.read(run['output'], AGGREGATE, fields)
    if loaded is None:
        return {}
    _, rows, _ = basis_methods._validate(run, loaded[0])
    return {r['module']:(r, AGGREGATE) for r in rows if r['module'] in missing}


def _counts(row):
    findings = row.get('findings')
    if not isinstance(findings, list):
        return 'AMR finding counts unavailable (no findings list recorded).'
    grades = {name:Counter() for name in ('non-exploratory', 'exploratory', 'ungraded')}
    for item in findings:
        if not isinstance(item, dict) or not isinstance(item.get('category'), str):
            raise ValueError('Unclassified finding in the saved AMR evidence.')
        if item['category'] != 'amr':
            continue
        attrs = item.get('attributes') or {}
        if not isinstance(attrs, dict):
            raise ValueError('Malformed saved AMR finding attributes.')
        if (item.get('evidence_level') == 'exploratory' or str(attrs.get('cutoff', '')).lower() == 'loose'
                or attrs.get('passes_threshold') is False
                or item.get('interpretation') in ('below_reporting_threshold', 'exploratory_homologue')):
            grade = 'exploratory'
        elif item.get('evidence_level') in ('curated_model', 'homology'):
            grade = 'non-exploratory'
        else:
            grade = 'ungraded'
        gene = item.get('gene')
        if gene is None or gene == '':
            gene = '(label not recorded)'
        elif not isinstance(gene, str) or len(gene) > 160 or not gene.isprintable():
            raise ValueError('Invalid gene label in the saved AMR findings.')
        grades[grade][gene] += 1
    totals = [f'{labels.total()} {grade}' for grade, labels in grades.items() if labels or grade != 'ungraded']
    total = sum(labels.total() for labels in grades.values())
    text = f'{total} reported AMR findings (' + ', '.join(totals) + ').'
    for grade, labels in grades.items():
        if labels:
            shown = sorted(labels, key=str.casefold)[:40]
            fields = [label + (f' ×{labels[label]}' if labels[label] > 1 else '') for label in shown]
            if len(labels) > len(shown):
                fields.append(f'{len(labels) - len(shown)} more distinct labels in the source file')
            text += f' {grade.capitalize()} gene labels: ' + ', '.join(fields) + '.'
    return text


def _score(value, maximum):
    if value is None:
        return 'not recorded'
    if type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError('A saved PathogenFinder2 metric is outside its native range.')
    return str(value)


def _prediction(record):
    metrics = record.get('metrics', {})
    if not isinstance(metrics, dict):
        raise ValueError('Invalid PathogenFinder2 metrics record.')
    mean = _score(metrics.get('prediction_mean'), 1.0)
    sd = _score(metrics.get('prediction_std'), .5)
    label = metrics.get('native_phenotype')
    if label is not None and (not isinstance(label, str) or len(label) > 120 or not label.isprintable()):
        raise ValueError('Invalid saved PathogenFinder2 phenotype label.')
    if 'uncertainty_type' in metrics and metrics['uncertainty_type'] != 'between_model_standard_deviation':
        raise ValueError('Unrecognized PathogenFinder2 uncertainty definition.')
    return (f'Ensemble mean {mean}, between-model standard deviation {sd}, native phenotype label {label or "not recorded"}. '
            'This is the saved model output.')


def _describe(module, record, path):
    label, status = LABELS[module], record['execution_status']
    if status != 'completed':
        return f'{label}: {status.replace("_", " ")}. No completed result available. Source: {path}.'
    decision = record.get('module_decision') or {}
    if not isinstance(decision, dict):
        raise ValueError('Invalid saved module decision.')
    partial = (record.get('complete') is False or record.get('scope_incomplete') or
               record.get('upstream_incomplete') or decision.get('scope_incomplete'))
    description = _prediction(record) if module == 'pathogenfinder2' else _counts(record)
    return f'{label} ({"partial scope" if partial else "completed"}): {description} Source: {path}.'


def read(run, keys):
    """Return summaries from this run only. Per-module records precede the aggregate fallback."""
    if run.get('tool') != 'basis':
        raise ValueError('Select a saved BaSIS screening run.')
    if run.get('run_type') == 'followup':
        parent = run.get('parent')
        return ['This is a BaSIS follow-up. Read the parent screening run' + (f' {parent}.' if parent else '.')]
    if not isinstance(run.get('output'), str) or not run['output'].startswith('/'):
        raise ValueError('The saved BaSIS output directory is unavailable.')
    requested = [module for key in dict.fromkeys(keys) for module in MODULES[key]]
    records = {}
    errors = {}
    for module in requested:
        try:
            result = _single(run, module)
            if result:
                records[module] = result
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors[module] = str(exc)
    missing = set(requested) - records.keys() - errors.keys()
    if missing:
        try:
            records.update(_aggregate(run, missing))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.update(dict.fromkeys(missing, str(exc)))
    lines = []
    for module in requested:
        if module in records:
            try:
                lines.append(_describe(module, *records[module]))
                continue
            except (ValueError, TypeError, KeyError) as exc:
                errors[module] = str(exc)
        if module in errors:
            lines.append(f'{LABELS[module]}: could not verify saved evidence. {errors[module]}')
        else:
            lines.append(f'{LABELS[module]}: no saved module result found for this run.')
    return lines
