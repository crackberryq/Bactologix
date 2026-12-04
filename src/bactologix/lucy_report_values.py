"""Answer questions from saved measurements for one verified sample and run."""
import math
from pathlib import Path
import re

from . import metadata_stream
from .evidence_identity import validate_native
from .lucy_dialogue import _isolate_matches, _position

# Published HybAs run-summary fields with their original units.
METRICS = {
    'gc': ('GC content', 'quast_gc_percent', '%', r'\bg\s*[+/-]?\s*c\b'),
    'n50': ('N50', 'quast_n50', ' bp', r'\bn\s*50\b'),
    'l50': ('L50', 'quast_l50', '', r'\bl\s*50\b'),
    'length': ('Assembly length', 'quast_total_length', ' bp', r'\b(?:assembly|genome|total) (?:size|length)\b'),
    'largest': ('Largest contig', 'quast_largest_contig', ' bp', r'\b(?:largest|longest) contig\b'),
    'contigs': ('Contigs (QUAST)', 'quast_num_contigs', '', r'\b(?:contig count|number of contigs|how many contigs|# contigs)\b'),
    'busco': ('Complete BUSCOs', 'busco_complete_percent', '%', r'\b(?:busco(?: completeness)?|assembly completeness)\b'),
    'coverage': ('Estimated ONT coverage', 'estimated_ont_coverage_x', '×', r'\b(?:ont|nanopore) coverage\b'),
}
ASSEMBLY_SOURCES = ('metadata/run_summary.json', 'reports/hybas/results.json')

AMR = re.compile(r'\b(?:amr|amrfinder(?:plus)?|resistance genes?|antimicrobial resistance|card\s*/\s*rgi)\b', re.I)
PF2 = re.compile(r'\bpathogen[\s_-]*(?:finder|fibeder|fider|fineder)\s*2?\b|\bpf2\b', re.I)
RUN_ID = re.compile(r'\brun-[a-z0-9_]+(?:-[a-z0-9_]+)*\b', re.I)
OTHER_GOAL = re.compile(r'\b(?:email|send|archive|delete|install|launch|recompute|enable|disable|improve|increase|reduce|modify|choose|recommend|better|strategy|compare|rank|highest|lowest|set|open|click|settings|configure|threshold|database|option|options|should)\b', re.I)
COMMON_FIELDS = {('schema_version',), ('bactologix',), ('provenance','bactologix'),
                 *(('provenance', k) for k in ('config_sha256','source_commit','workflow_commit','workflow_sha256'))}


def _number(value, unit):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < 0 or unit == '%' and number > 100:
        return None
    return int(number) if number.is_integer() else number


def _formatted(value, unit):
    number = _number(value, unit)
    if number is None:
        return None
    return (f'{number:,}' if isinstance(number, int) else str(number)) + unit


def _assembly(run, keys):
    desired = {'isolate', 'workflow_version', *(METRICS[k][1] for k in keys)}
    fields = COMMON_FIELDS | {(k,) for k in desired} | {('summary', k) for k in desired}
    fields.add(('tables', 'workflow_provenance', '*', 'field'))
    fields.add(('tables', 'workflow_provenance', '*', 'value'))
    pending = list(keys)
    facts = []
    for rel in ASSEMBLY_SOURCES:
        result = metadata_stream.read(run['output'], rel, fields)
        if result is None:
            continue
        data, file = result
        summary = data.get('summary', data)
        if not isinstance(summary, dict) or summary.get('isolate') != run['sample']['id']:
            raise ValueError('The report isolate does not match the selected isolate.')
        validate_native(run, data)
        for k in list(pending):
            label, field, unit, _ = METRICS[k]
            number = _number(summary.get(field), unit)
            if number is not None:
                facts.append({'metric': k, 'value': number, 'unit': unit.strip() or 'count',
                              'scope': 'final_assembly', 'sample_id': run['sample']['id'],
                              'run_id': run.get('id') or None, 'source': rel, 'field': field,
                              'sha256': file['sha256']})
                pending.remove(k)
        if not pending:
            break
    lines = []
    for fact in facts:
        label, _, unit, _ = METRICS[fact['metric']]
        value = _formatted(fact['value'], unit)
        lines.append(f"{label}: {value} ({fact['source']}, {fact['field']}).")
    if pending:
        lines.append('No saved final-assembly value for ' + ', '.join(METRICS[k][0] for k in pending)
                     + ' in the HybAs run summary or results JSON.')
    return lines, facts


def _show(run, keys, context, *, with_measurements=False):
    ctx = {key: value for key, value in context.items()
           if key not in ('report_choices', 'sequence_builder', 'sequence_start_goal', 'last_subject')}
    ctx['sample'] = run['sample']['id']
    if run.get('registered_folder'):
        ctx.pop('last_run', None)
        title = f"{run['sample']['id']} · registered isolate folder"
    else:
        ctx['last_run'] = run['id']
        title = f"{run['sample']['id']} · {run['id']} · {'HybAs' if run['tool']=='hybas' else 'BaSIS'}"
    facts = []
    try:
        if not isinstance(run.get('output'), str) or not Path(run['output']).is_absolute():
            raise ValueError('No verified output location is recorded for this run.')
        if run['tool'] == 'hybas':
            lines, facts = _assembly(run, keys)
        else:
            from .lucy_basis_results import read
            lines = read(run, keys)
    except (KeyError, OSError, ValueError, TypeError, AttributeError) as exc:
        lines = [f'I could not verify the saved report for this run. {str(exc)[:300]}']
    response = {'text': '\n'.join([title, *lines]), 'context': ctx}
    if with_measurements:
        response['measurements'] = facts
    return response


def _requested(message):
    if OTHER_GOAL.search(message):
        return []
    keys = [k for k, spec in METRICS.items() if re.search(spec[3], message, re.I)]
    if re.search(r'\b(?:assembly (?:stats|statistics|metrics)|quast (?:results|metrics))\b', message, re.I):
        keys = list(dict.fromkeys([*keys, 'gc', 'length', 'contigs', 'largest', 'n50', 'l50']))
    if AMR.search(message):
        keys.append('amr')
    if PF2.search(message):
        keys.append('pf2')
    return keys


def _registered_output(record):
    # Standalone legacy HybAs summaries also live in registered isolate folders.
    return {'id': '', 'tool': 'hybas', 'sample': record, 'output': record.get('path'), 'registered_folder': True}


def _label(run, archived):
    if run.get('registered_folder'):
        return f"{run['sample']['id']} · registered isolate folder"
    return ' · '.join(str(v) for v in (run['sample']['id'], run['id'], run.get('label'),
                                        run.get('created'), 'archived' if run['id'] in archived else '') if v)


def _candidates(store, tool, message, context, snapshot):
    runs = [r for r in store.all('runs') if isinstance(r.get('sample', {}).get('id'), str)]
    applicable = [r for r in runs if r.get('tool') == tool]
    explicit = set(RUN_ID.findall(message.casefold()))
    records = {r['id']: r for r in store.all('samples')}
    names = sorted(records.keys() | {r['sample']['id'] for r in runs})
    without_ids = RUN_ID.sub('', message)
    matched = _isolate_matches(names, without_ids, False)
    has_target = re.search(r'\b(?:for|from|of|in|on|named|called) (?!it\b|this\b|that\b|(?:the )?(?:run|contigs|assembly|results?|bp|base pairs|percent|bp units|'
                           r'quast|hybas|basis)\b)\S+|\b(?:sample|isolate)\s*#?\s*\d', without_ids, re.I)
    # A named but unknown subject is never an implicit reference to the last run.
    named_subject = re.search(r'\b(?:sample|isolate) (?!has\b|have\b|is\b|was\b|show\b|shows\b|'
                              r'data\b|result[s]?\b|report\b|assembly\b|did\b|does\b|in\b|on\b)[\w.-]+', without_ids, re.I)
    has_target = has_target or named_subject
    if explicit:
        return [r for r in applicable if r['id'].casefold() in explicit
                and (not matched and not has_target or r['sample']['id'] in matched)]
    if not matched and not has_target:
        current = (snapshot or {}).get('run_id') or context.get('last_run')
        run = next((r for r in runs if r['id'] == current), None)
        if run and run['tool'] == tool:
            return [run]
        sid = run['sample']['id'] if run else context.get('sample')
        matched = [sid] if sid in names else names
    scoped = [r for r in applicable if r['sample']['id'] in matched]
    if tool == 'hybas':
        owned = {r['sample']['id'] for r in scoped}
        for sid in matched:
            row = records.get(sid)
            if not row or sid in owned or not isinstance(row.get('path'), str) or not Path(row['path']).is_absolute():
                continue
            scoped.append(_registered_output(row))
    return sorted(scoped, key=lambda r: (r['sample']['id'], r.get('created') or '', r['id']))


def answer(store, message, context, snapshot=None, *, inferred=None):
    """Resolve a read query or a reply to the displayed run choices; never start analysis."""
    keys = _requested(message)
    ctx = dict(context)
    if any(key in METRICS for key in keys) or inferred == 'assembly_metrics':
        scope = re.search(r'\b(?:raw[ -]reads?|reads|unassembled|unpolished|pre[ -]?polish(?:ed|ing)?|'
                          r'before|after polish(?:ed|ing)?|prior to|intermediate|per[ -]contig|chromosom(?:e|al)|plasmids?|first pass|each stage)\b', message, re.I)
        if scope:
            return {'text': 'This lookup reads the saved final-assembly summary. Which final-assembly measurement or separate stage report do you mean?', 'context': ctx}
        if 'busco' in keys and re.search(r'\b(?:duplicated?|duplication|fragmented|missing|single[ -]copy|multicopy)\b', message, re.I):
            return {'text': 'This lookup can return the saved complete BUSCO percentage. The requested BUSCO category needs its own recorded value.', 'context': ctx}
    if inferred:
        from .lucy_read_hints import REPORT_ROUTES, report_target
        if inferred not in REPORT_ROUTES or OTHER_GOAL.search(message):
            return {'text': 'Which saved measurement and isolate or run should I look up?', 'context': ctx}
        if inferred == 'assembly_metrics' and not keys and re.search(r'\bguanine\b', message, re.I) and re.search(r'\bcytosine\b', message, re.I):
            keys = ['gc']
        elif inferred == 'basis_amr_report' and re.search(r'\b(?:antibiotic|drug|antimicrobial)\b', message, re.I) and re.search(r'\bresistan\w*|\bmarkers?\b', message, re.I):
            keys = ['amr']
        elif inferred == 'basis_pf2_report' and re.search(r'\bpathogenicity\b', message, re.I) and re.search(r'\b(?:model|predictor|scores?|prediction)\b', message, re.I):
            keys = ['pf2']
        allowed = set(METRICS) if inferred == 'assembly_metrics' else {'amr' if inferred == 'basis_amr_report' else 'pf2'}
        if not keys or not set(keys) <= allowed:
            return {'text': 'Which recorded measurement do you want, and for which isolate or run?', 'context': ctx}
        target = report_target(store, message, ctx, snapshot if isinstance(snapshot, dict) else {}, inferred)
        if not target:
            return {'text': 'Which saved run or registered isolate should I check? Give its exact name and the measurement you want.', 'context': ctx}
        message = target
    pending = ctx.pop('report_choices', None)
    if not keys and isinstance(pending, dict):
        old_keys, options = pending.get('keys'), pending.get('choices')
        if not (isinstance(old_keys, list) and old_keys and all(isinstance(k, str) and k in {*METRICS, 'amr', 'pf2'} for k in old_keys)
                and isinstance(options, list) and all(isinstance(o, list) and len(o) == 2 and all(isinstance(v, str) for v in o) for o in options)):
            return None
        index = _position(message, len(options))
        if index is None:
            matches = [i for i, (rid, sid) in enumerate(options, 1) if message.casefold().strip() in (rid.casefold(), sid.casefold())]
            if len(matches) != 1:
                return None
            index = matches[0]
        if not 1 <= index <= len(options):
            return {'text': 'Choose a displayed number or give the exact run ID.', 'context': context}
        rid, sid = options[index-1]
        run = store.get('runs', rid) if rid else None
        if not rid and (record := store.get('samples', sid)):
            run = _registered_output(record)
        kind = 'hybas' if all(k in METRICS for k in old_keys) else 'basis'
        if not run or run.get('tool') != kind or run.get('sample', {}).get('id') != sid:
            return {'text': 'That saved result changed. Ask for the metric again to refresh the choices.', 'context': ctx}
        return _show(run, old_keys, ctx)
    if not keys:
        return None
    if any(k in METRICS for k in keys) and any(k not in METRICS for k in keys):
        return {'text': 'Those measurements come from two pipelines. Which should I read first, the HybAs assembly or the BaSIS screening report?', 'context': ctx}
    if ('pf2' in keys and len(keys) == 1 and
            re.search(r'\b(?:what does|explain|meaning of)\b.+\b(?:score mean|score represent|score measure|the score means)\b', message, re.I)):
        return {'text': 'PathogenFinder2 records an ensemble mean on its native 0–1 scale. The reported SD is variation between model predictions. Ask for the score for a particular isolate to read its saved label and value.', 'context': ctx}
    kind = 'hybas' if keys[0] in METRICS else 'basis'
    candidates = _candidates(store, kind, message, ctx, snapshot if isinstance(snapshot, dict) else {})
    if not candidates:
        return {'text': f'I found no matching {"HybAs" if kind == "hybas" else "BaSIS"} result source for that request. Give me its saved run ID or the registered isolate name.', 'context': ctx}
    if len(candidates) == 1:
        return _show(candidates[0], keys, ctx)
    if len(candidates) > 100:
        return {'text': f'I found {len(candidates)} possible result sources. Which isolate or run should I check?', 'context': ctx}
    ctx['report_choices'] = {'keys': keys, 'choices': [[r['id'], r['sample']['id']] for r in candidates]}
    archived = {r['id'] for r in store.all('run_visibility') if r.get('archived')}
    lines = [f'{i}. {_label(run, archived)}' for i, run in enumerate(candidates, 1)]
    return {'text': 'Which saved result should I read?\n' + '\n'.join(lines), 'context': ctx}
