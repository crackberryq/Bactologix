"""Bind proposed Lucy actions to exact workspace records before a plan can be approved."""
from collections import defaultdict
from functools import partial
import hashlib
import json
import sqlite3

from . import hardware, lucy_downstream, lucy_plan_catalogue, lucy_plan_measurements, lucy_plan_native, lucy_report_values, lucy_resource_status, lucy_result_inventory, run_config, run_preflight_chain, sequences
from . import lucy_job_outputs, lucy_plan_builds, lucy_plan_jobs, lucy_plan_visibility
from .run_revisions import signature as run_signature
from .runs import dry_run_current, run_status


ID = {'type': 'string', 'minLength': 1, 'maxLength': 128}
BOOL = {'type': 'boolean'}
PIPELINE = {'type': 'string', 'enum': list(sequences.TOOLS)}
SETTINGS = {'type': 'object', 'description': 'HybAs option names and scalar values from the installed settings inventory.'}
SAMPLES = {'type': 'array', 'items': ID, 'minItems': 1, 'maxItems': 500, 'uniqueItems': True}
STAGES = {'type': 'array', 'items': PIPELINE, 'minItems': 1, 'maxItems': 3, 'uniqueItems': True}


def _tool(effect, description, properties, required=()):
    return {'description': description, 'effect': effect, 'parameters': {
        'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}}


REVIEWED_OPERATIONS = {name: module for module in (lucy_plan_builds, lucy_plan_jobs, lucy_plan_visibility) for name in module.TOOLS}

TOOLS = {
    **lucy_plan_builds.TOOLS,
    **lucy_plan_jobs.TOOLS,
    **lucy_plan_visibility.TOOLS,
    'read_step_jobs': _tool('read', 'Read current states for exact jobs from an earlier run_checked, hold_job or '
                            'release_job step. Set source_step to its one-based position. Use after a checked '
                            'launch when asked to show which jobs it queued.', {
                                'source_step': {'type': 'integer', 'minimum': 1, 'maximum': 11}}, ['source_step']),
    'search_catalogue': _tool('read', 'Look up workspace capabilities by topic or exact catalogue ID and show how each can be used.',
                              {'query': {'type':'string','maxLength':2000}, 'area': ID,
                               'limit': {'type':'integer','minimum':1,'maximum':25}}, ['query']),
    'use_native_control': _tool('workspace', 'Open or inspect a catalogued page, native control or field. Supply its exact catalogue ID and any exact record target. Manual controls remain with the researcher. Place this step last.',
                                {'catalog_id': ID, 'target_id': {'type':'string','maxLength':280},
                                 'value': {'type':['string','boolean'],'maxLength':2000}}, ['catalog_id']),
    'list_samples': _tool('read', 'List and count registered samples. Returns sample IDs and their recorded input '
                          'platforms (short reads, Nanopore, or hybrid). Omit sample_ids for the whole register.',
                          {'sample_ids': SAMPLES}),
    'list_drafts': _tool('read', 'List saved unarchived draft and checked runs.', {'sample_id': ID}),
    'list_runs': _tool('read', 'List unarchived runs and their statuses.', {'sample_id': ID}),
    'find_results': _tool('read', 'List actual saved outputs by kind. by_sample lists distinct isolates.', {
        'kind': {'type': 'string', 'enum': ['results', 'reports', 'assemblies']},
        'sample_id': ID, 'run_id': ID, 'tool': PIPELINE, 'show_paths': BOOL, 'by_sample': BOOL}, ['kind']),
    'check_resources': _tool('read', 'Read current workstation capacity or resource observations for a saved run.',
                             {'run_id': ID}),
    'inspect_assembly_settings': _tool('read', 'Read effective HybAs settings, or explain the polishing/AWARE strategy for the registered inputs and installed pipeline.',
                                      {'run_id': ID, 'sample_id': ID,
                                       'topic': {'type': 'string', 'enum': ['settings', 'polishing', 'aware', 'input_suitability']}}),
    'compare_measurements': _tool('read', 'Compare the same recorded metric from two earlier measurement steps. Compute left minus right.',
                                  {'metric': {'type':'string','enum':list(lucy_report_values.METRICS)},
                                   'left_step': {'type':'integer','minimum':1,'maximum':12},
                                   'right_step': {'type':'integer','minimum':1,'maximum':12}},
                                  ['metric','left_step','right_step']),
    'read_assembly_metrics': _tool('read', 'Read recorded final HybAs metrics for an exact sample_id or run_id, returning measured values and their source. Use registered_folder only to choose the registered sample folder.',
                                   {'run_id': ID, 'sample_id':ID, 'registered_folder':BOOL, 'metrics': {'type': 'array', 'uniqueItems': True, 'minItems': 1,
                                    'maxItems': len(lucy_report_values.METRICS),
                                    'items': {'type': 'string', 'enum': list(lucy_report_values.METRICS)}}},
                                   ['metrics']),
    'save_assembly_draft': _tool('write', 'Save one HybAs assembly draft for registered reads, optionally overriding supported settings. Does not start jobs.', {
        'sample_id': ID, 'settings': SETTINGS, 'cores': {'type': 'integer', 'minimum': 1, 'maximum': 512},
        'memory_mb': {'type': 'integer', 'minimum': 512, 'maximum': 2000000}}, ['sample_id']),
    'save_downstream_draft': _tool('write', 'Save one native BaSIS or GeneScope draft from a compatible registered annotation or completed HybAs output. Choose exactly one input. GeneScope requires a guided reference ID, or descriptors for a registered annotation.', {
        'tool': {'type': 'string', 'enum': list(lucy_downstream.DOWNSTREAM)}, 'sample_id': ID,
        'source_run_id': ID, 'reference_id': ID}, ['tool']),
    'edit_assembly_draft': _tool('write', 'Change supported settings on one existing editable HybAs draft.',
                                 {'run_id': ID, 'settings': SETTINGS}, ['run_id', 'settings']),
    'save_sequence': _tool('write', 'Save a draft sequence with the listed samples and installed pipeline stages in order. Does not start jobs.',
                           {'sample_ids': SAMPLES, 'stages': STAGES, 'pilot': BOOL}, ['sample_ids', 'stages']),
    'run_checked': _tool('queue', 'Queue validation, environment check and execution for a saved run. Later jobs require prior checks to pass. Use $draft for the draft saved earlier in this plan.',
                         {'run_id': ID}, ['run_id']),
    'start_sequence': _tool('queue', 'Start a saved draft sequence. Use $sequence for the sequence saved earlier in this plan.',
                            {'sequence_id': ID}, ['sequence_id']),
}


def catalogue():
    return TOOLS


def planning_options(store, run_id=None, *, sample=None):
    from .lucy_plan_settings import planning_options as options
    return options(store, run_id, sample=sample)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                                     separators=(',', ':')).encode()).hexdigest()


def _check_value(key, value, spec):
    kind = spec['type']
    if kind == ['string', 'boolean']:
        valid = type(value) is bool or isinstance(value, str) and len(value) <= spec['maxLength']
    elif kind == 'boolean':
        valid = type(value) is bool
    elif kind == 'string':
        valid = isinstance(value, str) and (value in spec['enum'] if 'enum' in spec else
                                            0 < len(value) <= spec['maxLength'])
    elif kind == 'integer':
        valid = type(value) is int and spec['minimum'] <= value <= spec['maximum']
    elif kind == 'object':
        valid = (isinstance(value, dict) and len(value) <= 100 and all(
            isinstance(k, str) and 0 < len(k) <= 128 and (type(v) in (bool, int, float) or
            isinstance(v, str) and len(v) <= 200) for k, v in value.items()))
    else:
        valid = isinstance(value, list) and spec['minItems'] <= len(value) <= spec['maxItems']
        if valid:
            for item in value:
                _check_value(key, item, spec['items'])
            valid = len(set(value)) == len(value)
    if not valid:
        raise ValueError(f'Choose a valid {key} for this plan.')


def _arguments(step):
    if not isinstance(step, dict) or set(step) != {'action', 'args'}:
        raise ValueError('Each plan step must name a supported action and its arguments.')
    action, args = step['action'], step['args']
    if not isinstance(action, str) or action not in TOOLS:
        raise ValueError('This action has no planning adapter in this build.')
    spec = TOOLS[action]['parameters']
    if (not isinstance(args, dict) or set(args) - spec['properties'].keys()
            or set(spec['required']) - args.keys()):
        raise ValueError(f'The arguments for {action} did not match the workspace action.')
    for key, value in args.items():
        _check_value(key, value, spec['properties'][key])
    return action, args


def _sample(store, sid, *, registered):
    row = store.get('samples', sid)
    if row:
        return row
    if not registered:
        with store.connect() as db:
            if db.execute("SELECT 1 FROM items WHERE kind='runs' AND json_extract(body,'$.sample.id')=? LIMIT 1",
                          (sid,)).fetchone():
                return {'id': sid}
    raise ValueError(f'I couldn’t find the exact sample {sid} in the applicable workspace records.')


def _record(store, kind, key):
    item = store.get(kind, key)
    if not item:
        raise ValueError(f'I couldn’t find {key} in the workspace {kind}.')
    return item


def _pipeline(store, tool):
    installation = store.get('settings', 'active-' + tool)
    row = store.get('installs', installation) if installation else None
    if not row or not row.get('ready'):
        raise ValueError(f'Set up {sequences.TOOLS[tool]} before saving this draft.')
    return _digest([installation, row.get('version'), run_config.defaults(store, tool), hardware.run_defaults(store, tool)])


def _scope(args):
    return ' · '.join(str(v) for v in (args.get('sample_id'), args.get('run_id'), args.get('tool')) if v)


def _ground(store, step):
    action, args = _arguments(step)
    if action in REVIEWED_OPERATIONS:
        label, bindings = REVIEWED_OPERATIONS[action].ground(store, action, args)
        return {'action': action, 'args': args, 'label': label, 'bindings': bindings}
    bindings, rows = {}, []
    sid, rid = args.get('sample_id'), args.get('run_id')
    sids = args.get('sample_ids', [sid] if sid else [])
    require_registered = TOOLS[action]['effect'] == 'write' or action == 'list_samples'
    sample_rows = [_sample(store, sample, registered=require_registered) for sample in sids]
    if sample_rows:
        bindings['samples'] = _digest(sample_rows)
    run = None
    if rid and rid != '$draft':
        run = _record(store, 'runs', rid)
        bindings['run'] = run_signature(run)
        if sid and sid != (run.get('sample') or {}).get('id'):
            raise ValueError(f'{rid} does not belong to {sid}. Choose the intended result source.')
        if args.get('tool') and run.get('tool') != args['tool']:
            raise ValueError(f'{rid} belongs to a different pipeline.')
    if action in ('save_assembly_draft', 'edit_assembly_draft'):
        from .lucy_plan_settings import resolve_settings
        if action == 'edit_assembly_draft':
            from . import draft_edits
            if not run or run.get('tool') != 'hybas' or not args['settings']:
                raise ValueError('Choose a saved HybAs draft and the settings to change.')
            if store.get('run_visibility', rid, {}).get('archived') or not draft_edits.available(store, run, draft_edits.jobs_for(store, run)):
                raise ValueError(f'{rid} is no longer an editable draft.')
            sample = run['sample']
            label = f'Edit the saved HybAs draft {rid} for {sample["id"]}'
        else:
            sample = sample_rows[0]
            bindings['pipeline'] = _pipeline(store, 'hybas')
            budget = hardware.run_defaults(store, 'hybas')
            cores, memory = args.get('cores', budget['cores']), args.get('memory_mb', budget['memory_mb'])
            label = (f'Save a HybAs draft for {sid} ({sample.get("mode") or "registered inputs"}, '
                     f'{cores} CPU cores, {memory:,} MB RAM)')
        changes, rows = resolve_settings(store, args.get('settings', {}), run_id=rid, sample=sample)
        bindings['changes'] = changes
        overrides = args.get('settings') or {}
        if overrides:
            label += '. Set ' + ', '.join(f'{row["label"]} = {row["after"]}' for row in rows if row['name'] in overrides)
    elif action == 'save_downstream_draft':
        bindings['pipeline'] = _pipeline(store, args['tool'])
        chosen, label = lucy_downstream.ground(store, args)
        bindings.update(chosen)
    elif action == 'save_sequence':
        stages = args['stages']
        if 'hybas' in stages and stages[0] != 'hybas':
            raise ValueError('Place HybAs first when it supplies the assembly.')
        bindings['pipelines'] = [_pipeline(store, t) for t in stages]
        label = ('Save a sequence draft with ' + ' → '.join(sequences.TOOLS[t] for t in stages)
                 + ' for ' + ', '.join(sids) + ' using the installed defaults')
        if len(sids) > 1:
            label += (f'. The saved pilot setting puts {sids[0]} first and pauses for review after that sample'
                      if args.get('pilot', True) else '. Pilot review is off for this draft')
    elif action == 'run_checked':
        if run:
            if store.get('run_visibility', rid, {}).get('archived'):
                raise ValueError(f'{rid} is archived. Restore the draft before starting a job.')
            run_preflight_chain._eligible(run)
            bindings['generation'] = run.get('draft_generation', 0)
        target = 'the new draft from this plan' if rid == '$draft' else f'{rid} ({run["sample"]["id"]})'
        label = (f'Queue validation → check required environments → run {target}. Execution requires both '
                 'checks to pass and the environments to be available')
    elif action == 'start_sequence':
        seq = args['sequence_id']
        if seq == '$sequence':
            target = 'the new sequence draft from this plan'
        else:
            plan = _record(store, 'sequences', seq)
            if plan['state'] != 'draft':
                raise ValueError(f'{seq} is no longer a draft sequence.')
            bindings['sequence'] = _digest(plan)
            bindings['revision'] = plan['revision']
            target = (seq + ' (' + ' → '.join(sequences.TOOLS[t] for t in plan['steps']) + ' for '
                      + ', '.join(row['sample'] for row in plan['rows']) + ')')
        label = f'Start {target} using its saved stage order and pilot setting'
    elif action == 'search_catalogue':
        label = f'Look up “{args["query"]}” in the Bactologix command catalogue'
        if args.get('area'):
            label += ' in ' + args['area']
    elif action == 'inspect_assembly_settings':
        if run and run.get('tool') != 'hybas':
            raise ValueError('Choose a saved HybAs draft to inspect its assembly settings.')
        topic = args.get('topic', 'settings')
        label = (('Read HybAs settings and stage applicability' if topic == 'settings' else
                  'Explain HybAs ' + topic.replace('_', ' ') + ' for the recorded inputs')
                 + ' · ' + (_scope(args) or 'new drafts'))
    elif action == 'read_assembly_metrics':
        run = lucy_plan_measurements.source(store, args)
        ref = lucy_plan_measurements.identity(run)
        bindings['measurement_source'] = ref
        label = ('Read ' + ', '.join(lucy_report_values.METRICS[m][0] for m in args['metrics'])
                 + ' from ' + lucy_plan_measurements.location(ref))
    elif action == 'find_results':
        label = ('List isolates with saved ' if args.get('by_sample') else 'Find saved ') + args['kind']
        if args.get('show_paths'):
            label += ' with file paths'
        label += ' for ' + (_scope(args) or 'the workspace')
    elif action == 'check_resources':
        label = 'Read resource observations for ' + rid if rid else 'Check current workstation resources'
    elif action in ('list_runs', 'list_drafts'):
        label = ('List saved drafts' if action == 'list_drafts' else 'List current runs') + (' for ' + sid if sid else ' in the workspace')
    else:
        label = ('Read registered input types for ' + ', '.join(sids) if sids
                 else 'List and count registered samples in display order')
    grounded = {'action': action, 'args': args, 'label': label, 'bindings': bindings}
    if action in ('save_assembly_draft', 'edit_assembly_draft') and sample.get('mode'):
        grounded['read_mode'] = sample['mode']
    if rows:
        grounded['settings'] = rows
    return grounded


def prepare(store, steps, *, snapshot=None):
    """Resolve the *whole* proposal without saving drafts, changing settings or queueing jobs."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise ValueError('A reviewable plan needs one to twelve ordered steps.')
    grounded, saved, edited = [], set(), set()
    for index, step in enumerate(steps):
        action, args = _arguments(step)
        if action == 'use_native_control':
            if index != len(steps) - 1:
                raise ValueError('Place the native workspace control last so its result can be observed in the open view.')
            grounded.append(lucy_plan_native.prepare(store, args, snapshot))
            continue
        if args.get('run_id') == '$draft' and not (action == 'run_checked' and saved.intersection({'save_assembly_draft', 'save_downstream_draft'})):
            raise ValueError('The new-draft reference requires an earlier saved draft in this plan.')
        if args.get('sequence_id') == '$sequence' and 'save_sequence' not in saved:
            raise ValueError('The new-sequence reference requires an earlier sequence draft in this plan.')
        if TOOLS[action]['effect'] == 'queue' and index != len(steps) - 1:
            receipt_read = {'action': 'read_step_jobs', 'args': {'source_step': index + 1}}
            if action not in lucy_job_outputs.PRODUCERS or steps[index + 1:] != [receipt_read]:
                raise ValueError('Place launch last, optionally followed by a read of its own returned jobs.')
        if action == 'read_step_jobs':
            grounded.append(lucy_job_outputs.prepare(step, grounded))
            continue
        if step in steps[:index] and TOOLS[action]['effect'] == 'write':
            raise ValueError('The plan repeats the same write. Review one copy of that action.')
        if action == 'compare_measurements':
            grounded.append(lucy_plan_measurements.compare_step(step, grounded))
            continue
        result = _ground(store, step)
        if action == 'run_checked' and args['run_id'] in edited:
            result['bindings']['after_edit'] = True
        grounded.append(result)
        saved.add(action)
        if action == 'edit_assembly_draft':
            if args['run_id'] in edited:
                raise ValueError('Combine the setting changes to one draft into one edit step.')
            edited.add(args['run_id'])
    return grounded


def _saved_run(run):
    context = {'last_run': run['id'], 'sample': run['sample']['id']}
    if run['tool'] in lucy_downstream.DOWNSTREAM:
        context['guided_workflow'] = run['tool']
    return {'text': f'Saved {sequences.TOOLS[run["tool"]]} draft {run["id"]} for {run["sample"]["id"]}.', 'run_id': run['id'],
            'context': context, 'created_draft': run['id'],
            'run_signature': run_signature(run)}


def _run_rows(store, draft, sample):
    archived = {r['id'] for r in store.all('run_visibility') if r.get('archived')}
    jobs = defaultdict(list)
    for j in store.jobs():
        if j['kind'] == 'workflow':
            jobs[j['payload'].get('run_id')].append(j)
    found = []
    for run in store.all('runs'):
        if run['id'] in archived or sample and run['sample']['id'] != sample:
            continue
        status = run_status(run, jobs[run['id']], dry_run_current(store, run))
        if not draft or status in {'draft', 'checked'}:
            found.append((run['id'], run['sample']['id'], run['tool'], status))
    label = 'saved draft' if draft else 'current run'
    text = f'I found {len(found)} {label}' + ('' if len(found) == 1 else 's') + (f' for {sample}.' if sample else '.')
    shown = found[:100]
    if len(found) > len(shown):
        text += f' Showing the first {len(shown)}.'
    if shown:
        text += '\n' + '\n'.join(f'{i}. ' + ' · '.join(row) for i, row in enumerate(shown, 1))
    return {'text': text, 'context': {'last_lookup': 'saved_runs', 'run_lookup_last': {'drafts': draft, 'sample': sample},
                                     'choices': [r[0] for r in shown], 'displayed_count': len(shown), 'kind': 'run',
                                     **({'sample': sample} if sample else {})}}


def _output(prior, key):
    return next((out for out in reversed(prior) if isinstance(out, dict) and out.get(key)), {})


def _run_target(step, prior):
    rid = step['args']['run_id']
    if rid == '$draft':
        dependency = _output(prior, 'created_draft')
        if not dependency:
            raise ValueError('The preceding draft has no verified run ID.')
        return dependency['created_draft'], dependency.get('run_signature')
    if step['bindings'].get('after_edit'):
        dependency = next((out for out in reversed(prior) if out.get('edited_draft') == rid), {})
        return rid, dependency.get('run_signature')
    return rid, step['bindings']['run']


def execute(store, step, *, request_id, prior=()):
    """Execute one server-stored approved step with stable native receipts on writes."""
    action, args = _arguments({k:step[k] for k in ('action', 'args')})
    if not isinstance(request_id, str) or not request_id:
        raise ValueError('A stable plan-step receipt is required.')
    if action == 'use_native_control':
        raise ValueError('A native workspace control requires the reviewed browser action and its receipt.')
    if action in REVIEWED_OPERATIONS:
        # Domain adapters atomically verify the reviewed state and recover earlier receipts.
        return REVIEWED_OPERATIONS[action].execute(store, action, args, step['bindings'],
                                                   request_id=request_id, prior=prior)
    if action == 'read_step_jobs':
        return lucy_job_outputs.read(store, step, prior)
    if action == 'compare_measurements':
        return lucy_plan_measurements.compare(step, prior)
    token = _digest(['lucy-plan-step', request_id])[:32]
    if action != 'run_checked':
        token = 'lucy-plan-' + token
    sig = _digest(step)
    receipts = {'save_assembly_draft': 'lucy_draft_receipts', 'save_downstream_draft': 'lucy_draft_receipts', 'edit_assembly_draft': 'lucy_plan_edit_receipts',
                'save_sequence': 'lucy_sequence_receipts', 'start_sequence':'lucy_sequence_starts'}
    receipt = store.get(receipts[action], token) if action in receipts else None
    if receipt and receipt['signature'] != sig:
        raise ValueError('This request already belongs to another reviewed action.')
    if receipt and action in ('save_assembly_draft', 'save_downstream_draft'):
        saved = _record(store, 'runs', receipt['run_id'])
        if run_signature(saved) != receipt.get('run_signature'):
            raise ValueError('The draft was saved and later edited. Review its current settings before continuing.')
        return _saved_run(saved)
    if action == 'run_checked' and (chain := store.get('run_preflight_chains', token)):
        actual, expected = _run_target(step, prior)
        if (chain['run_id'], chain['signature']) != (actual, expected):
            raise ValueError('This request already belongs to a different run revision.')
        chain = run_preflight_chain.start(store, actual, chain['generation'], token)
        return {'text': run_preflight_chain.status(store, chain), 'job_ids': chain['jobs'],
                'context': {'last_run': chain['run_id']}}
    after_edit = step['bindings'].get('after_edit')
    if not receipt and not after_edit and _ground(store, {'action': action, 'args': args}) != step:
        raise ValueError('The reviewed records or settings changed. Ask Lucy for a fresh plan before continuing.')
    rid, sid = args.get('run_id'), args.get('sample_id')
    ctx = {'sample': sid} if sid else {}
    if rid and rid != '$draft':
        run = _record(store, 'runs', rid)
        ctx.update(last_run=rid, sample=run['sample']['id'])
    if action == 'list_samples':
        from .lucy_sample_inventory import registered_samples
        return registered_samples(store, {}, list_names=True, include_read_modes=True,
                                  sample_ids=args.get('sample_ids'))
    if action == 'search_catalogue':
        matches = lucy_plan_catalogue.search(**args)
        if not matches:
            return {'text':f'No catalogue entries matched “{args["query"]}”.'}
        lines = []
        for row in matches:
            lines.append(f'{row["title"]} ({row["id"]}) · {row["execution"].replace("_", " ")}. {row["description"]}')
            if row.get('native_access'):
                lines.append('  ' + row['native_access']['reason'])
            if row.get('reviewed_view_effect'):
                lines.append('  Native effect · ' + row['reviewed_view_effect'])
            lines.extend(f'  Reviewed goal · {route["tool"]} · {route["scope"]}' for route in row.get('dedicated_routes', ()))
            if row.get('conversation_route'):
                lines.append('  ' + row['conversation_route'])
        return {'text':'\n'.join(lines), 'catalogue_matches':matches}
    if action in ('list_runs', 'list_drafts'):
        return _run_rows(store, action == 'list_drafts', sid)
    if action == 'find_results':
        text = lucy_result_inventory.lookup(store, kind=args['kind'], sample=sid, tool=args.get('tool'), run_id=rid,
                                           show_paths=args.get('show_paths', False), by_sample=args.get('by_sample', False))
        ctx.update(last_lookup='result_inventory', result_inventory={'kind':args['kind'], 'sample':sid,
                   'run_id':rid,'tool':args.get('tool'),'by_sample':args.get('by_sample',False)})
        return {'text':text, 'context':ctx}
    if action == 'inspect_assembly_settings':
        topic = args.get('topic', 'settings')
        if topic != 'settings':
            from .lucy_settings_advice import answer
            questions = {'polishing':'Which polishing strategy fits these inputs?',
                         'aware':'Which AWARE options are available?',
                         'input_suitability':'Which settings fit these sequencing inputs?'}
            context = ctx if rid else {**ctx, 'planning':True, 'draft':'hybas'}
            advice = answer(store, questions[topic], context, run_id=rid)
            return {'text': advice or 'I couldn’t verify advice for those inputs.', 'context': ctx}
        document = planning_options(store, rid, sample=sid)
        available = [r for r in document['fields'] if r.get('available')]
        target = _scope(args) or 'new HybAs drafts'
        lines = [f'HybAs settings for {target}.']
        if not available:
            lines.append('The installed workflow has no verified option definitions for this lookup.')
        for row in available:
            state = '' if row.get('active') is True else f' ({row.get("reason") or "stage activity unverified"})'
            options = ', '.join(map(str, row.get('options') or ()))
            lines.append(f'{row["label"]}: {row.get("value")}{state}' + (f'. Options: {options}.' if options else ''))
        return {'text': '\n'.join(lines), 'context': ctx}
    if action == 'read_assembly_metrics':
        ref = step['bindings']['measurement_source']
        run = (_record(store, 'runs', ref['run_id']) if ref['run_id'] else
               lucy_report_values._registered_output(_record(store, 'samples', ref['sample_id'])))
        if lucy_plan_measurements.identity(run) != ref:
            raise ValueError('The saved measurement source changed. Review the intended isolate and run again.')
        return lucy_report_values._show(run, args['metrics'], ctx, with_measurements=True)
    if action == 'check_resources':
        return lucy_resource_status.answer(store, 'check resources' + (' for ' + rid if rid else ''), ctx)
    if action in ('save_assembly_draft', 'save_downstream_draft'):
        from .ui_backend import _create_run_drafts
        verification = {}
        if action == 'save_downstream_draft':
            params = lucy_downstream.draft_parameters(step)
            verification['review_check'] = partial(lucy_downstream.verify_draft, step)
        else:
            params = {'tool': 'hybas', 'ids': [sid]}
            for key in ('cores', 'memory_mb'):
                if key in args:
                    params[key] = args[key]
            params['config'] = {'tool': 'hybas', 'text': run_config.defaults(store, 'hybas'),
                                'changes': step['bindings']['changes']}
        try:
            run, = _create_run_drafts(store, params, receipt=(token, sig), **verification)
        except (ValueError, sqlite3.IntegrityError):
            replay = store.get('lucy_draft_receipts', token)
            if not replay or replay['signature'] != sig:
                raise
            run = _record(store, 'runs', replay['run_id'])
            if run_signature(run) != replay.get('run_signature'):
                raise ValueError('The saved draft changed before its receipt could be recovered.')
        return _saved_run(run)
    if action == 'edit_assembly_draft':
        from .lucy_plan_settings import save_settings
        run = save_settings(store, rid, args['settings'], step['bindings']['run'], receipt=(token, sig))
        return {'text':f'Saved settings for {rid} (revision {run.get("draft_generation", 0)}).',
                'run_id': rid, 'context': ctx, 'edited_draft': rid, 'run_signature': run_signature(run)}
    if action == 'save_sequence':
        plan = sequences.save_inputs(store, [{'sample': sample} for sample in args['sample_ids']], args['stages'],
                                     args.get('pilot', True), receipt=(token, sig))
        seq = plan['id']
        saved_receipt = _record(store, 'lucy_sequence_receipts', token)
        if sequences.revision_signature(plan) != saved_receipt.get('sequence_signature'):
            raise ValueError(f'The saved sequence {seq} has since changed. Review its current state.')
        return {'text':f'Saved sequence draft {seq}.', 'sequence_id':seq,'created_sequence':seq,
                'sequence_signature':sequences.revision_signature(plan),'context':{'last_sequence':seq,'last_subject':'sequence'}}
    if action == 'start_sequence':
        new = _output(prior, 'created_sequence') if args['sequence_id'] == '$sequence' else {}
        seq = args['sequence_id'] if args['sequence_id'] != '$sequence' else new.get('created_sequence')
        if seq is None:
            raise ValueError('The preceding sequence draft has no verified ID.')
        plan = _record(store, 'sequences', seq)
        if new and not receipt and sequences.revision_signature(plan) != new.get('sequence_signature'):
            raise ValueError('The newly saved sequence changed before it could start.')
        revision = plan['revision'] if new else step['bindings'].get('revision')
        sequences.control(store, seq, 'start', revision=revision, receipt=(token, sig))
        current = _record(store, 'sequences', seq)
        return {'text':f'Started {seq}. Its recorded state is {current["state"]}.', 'sequence_id':seq,
                'context':{'last_sequence':seq,'last_subject':'sequence'}}
    rid, expected = _run_target(step, prior)
    run = _record(store, 'runs', rid)
    if run_signature(run) != expected:
        raise ValueError('The draft changed before its checks could start.')
    record = run_preflight_chain.start(store, rid, run.get('draft_generation', 0), token)
    return {'text':run_preflight_chain.status(store, record),'job_ids':record['jobs'],
            'context':{'last_run':rid,'sample':run['sample']['id']}}
