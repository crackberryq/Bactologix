"""Resolve saved measurement sources and compare typed observations from approved reads."""
from decimal import Decimal

from . import lucy_report_values as reports
from . import lucy_results
from .run_revisions import signature


def _source_files(root, inspect):
    if root is None:
        return False
    # Presence checks only. Scientific data are read after the plan is approved.
    return any(inspect(root / name) in ('available', 'too_large', 'unavailable') for name in reports.ASSEMBLY_SOURCES)


def source(store, args):
    sid, rid = args.get('sample_id'), args.get('run_id')
    if rid:
        run = store.get('runs', rid)
        if not run or run.get('tool') != 'hybas' or sid and run['sample']['id'] != sid:
            raise ValueError(f'Choose a saved HybAs run belonging to the intended isolate. Check {rid}.')
        if args.get('registered_folder'):
            raise ValueError('Choose the saved run or the registered sample folder as the measurement source.')
        return run
    if not sid:
        raise ValueError('Which isolate or saved HybAs run should I check for the measurement?')
    row = store.get('samples', sid)
    registered = reports._registered_output(row) if row else None
    if args.get('registered_folder'):
        if not registered:
            raise ValueError(f'{sid} has no registered sample folder in this workspace.')
        return registered
    with store.connect() as db:
        candidates = db.execute("""SELECT id, json_extract(body,'$.output') AS output
            FROM items WHERE kind='runs' AND json_extract(body,'$.tool')='hybas'
            AND json_extract(body,'$.sample.id')=? ORDER BY id""", (sid,)).fetchall()
    _, inspect = lucy_results._inspect()
    ids = [r['id'] for r in candidates if _source_files(lucy_results._path(r['output']), inspect)]
    saved_folders = {r['output'] for r in candidates}
    folder_evidence = (registered and registered['output'] not in saved_folders and
                       _source_files(lucy_results._path(registered['output']), inspect))
    sources = ids + (['registered sample folder'] if folder_evidence else [])
    if len(sources) > 1:
        listed = ', '.join(sources[:30]) + (' and others' if len(sources) > 30 else '')
        raise ValueError(f'Which saved measurement source should I use for {sid}? Available sources include {listed}.')
    if ids:
        return store.get('runs', ids[0])
    if folder_evidence:
        return registered
    if len(candidates) == 1:
        return store.get('runs', candidates[0]['id'])
    raise ValueError(f'I couldn’t identify a saved final-assembly measurement source for {sid}. '
                     'Give me a saved HybAs run ID if you want to check a specific run.')


def identity(run):
    return {'sample_id':run['sample']['id'], 'run_id':run.get('id') or None,
            'run_signature':signature(run)}


def location(ref):
    return ref['sample_id'] + ' · ' + (ref['run_id'] or 'registered sample folder')


def compare_step(step, earlier):
    args = step['args']
    metric, left, right = args['metric'], args['left_step'], args['right_step']
    if left == right or max(left, right) > len(earlier):
        raise ValueError('Choose two distinct earlier measurement steps for the comparison.')
    subjects = []
    for index in (left, right):
        read = earlier[index - 1]
        if read['action'] != 'read_assembly_metrics' or metric not in read['args']['metrics']:
            raise ValueError(f'Step {index} must read the same requested metric before the comparison.')
        subjects.append(read['bindings']['measurement_source'])
    if subjects[0] == subjects[1]:
        raise ValueError('Both measurement reads point to the same source. Which other isolate or run should I compare?')
    label = reports.METRICS[metric][0]
    return {**step, 'bindings':{'subjects':subjects}, 'label':
            f'Compare {label} from step {left} ({location(subjects[0])}) and step {right} ({location(subjects[1])}). '
            'Calculate the first value minus the second.'}


def compare(step, outcomes):
    args = step['args']
    metric = args['metric']
    name, field, native_unit, _ = reports.METRICS[metric]
    unit = native_unit.strip() or 'count'
    facts = []
    for i, subject in zip((args['left_step'], args['right_step']), step['bindings']['subjects']):
        observed = outcomes[i - 1] if 0 < i <= len(outcomes) else {}
        matches = [fact for fact in observed.get('measurements', []) if fact['metric'] == metric]
        who = location(subject)
        if len(matches) != 1:
            raise ValueError(f'Step {i} returned no single verified {name} value for {who}. I couldn’t calculate the difference.')
        fact = matches[0]
        if (fact['unit'] != unit or fact['scope'] != 'final_assembly' or fact['field'] != field
                or (fact['run_id'], fact['sample_id']) != (subject['run_id'], subject['sample_id'])
                or fact['source'] not in reports.ASSEMBLY_SOURCES or reports._number(fact['value'], native_unit) is None):
            raise ValueError(f'The units, metric scope or source from step {i} do not match the reviewed {name} comparison.')
        facts.append(fact)
    difference = Decimal(str(facts[0]['value'])) - Decimal(str(facts[1]['value']))
    signed = format(difference, '+f') if difference else '0'
    if '.' in signed:
        signed = signed.rstrip('0').rstrip('.')
    difference_unit = 'percentage points' if unit == '%' else unit
    lines = [name + ' comparison.']
    for fact in facts:
        lines.append(f'{location(fact)}: {reports._formatted(fact["value"],native_unit)} '
                     f'({fact["source"]}, {fact["field"]}).')
    lines.append(f'Difference (first minus second): {signed} {difference_unit}.')
    if difference:
        higher = facts[0] if difference > 0 else facts[1]
        subject = higher['sample_id'] if facts[0]['sample_id'] != facts[1]['sample_id'] else location(higher)
        lines.append(f'{subject} has the higher {name} by {signed.lstrip("+-")} {difference_unit}.')
    else:
        lines.append('The two values are equal.')
    return {'text':'\n'.join(lines), 'comparison':{'metric':metric, 'left':facts[0], 'right':facts[1],
            'difference':str(difference), 'unit':difference_unit}}
