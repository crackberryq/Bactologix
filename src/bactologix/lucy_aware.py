"""Bind Lucy to the native page and selection that opened the conversation."""
import re

from . import lucy_diagnostics

PAGES = {
    'overview': 'Home', 'samples': 'Samples', 'runs': 'Runs', 'run': 'Run details',
    'draft': 'Run editor', 'sequences': 'Pipeline sequences', 'reports': 'Results & reports',
    'comparisons': 'Comparisons', 'install': 'Pipelines & databases', 'resources': 'Resources',
    'storage': 'Storage', 'configure': 'Settings', 'jobs': 'Activity',
}
TOOLS = {'hybas': 'HybAs', 'basis': 'BaSIS', 'micpscope': 'GeneScope'}
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}')
SLUG = re.compile(r'[a-z][a-z0-9_-]{0,63}')
CID = re.compile(r'[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}')
SCREEN = re.compile(r'where am i|(?:what|which) (?:screen|page|view|tab)(?: am i (?:on|in)| is (?:this|open)| did i open lucy from)')
SUBJECT = re.compile(r'(?:what|which) (report|run|draft|sample|isolate|sequence|job)(?: is (?:this|open|selected)| am i (?:on|viewing|looking at))')
SELECTION = re.compile(r'\b(?:this|the current|the selected|the open) (?:one|sample|isolate|run|draft|report|sequence|job)\b', re.I)
REPORT_QUESTION = re.compile(
    r'what does (?:my|the|this)(?: open| selected| attached)? report say(?:\?'
    r' i (?:have not|haven[’\']t) (?:selected|attached|selected or attached) a report)?'
)
REPORT_INSTRUCTIONS = 'Open a report, then type or choose “Read this report” to ask about it.'


def report_instructions(question):
    """Guide a report question that arrived outside the attached report flow."""
    query = ' '.join(question.casefold().strip(' .!?').split())
    return REPORT_INSTRUCTIONS if REPORT_QUESTION.fullmatch(query) else None


def session_state(store, session):
    """Keep one small binding per Streamlit session, independent of the transcript."""
    key = (str(store.home), store.channel)
    state = session.get('lucy-aware')
    if not state or state['workspace'] != key:
        state = {'workspace': key}
        session['lucy-aware'] = state
    return state


def remember_viewer(store, session, row):
    if store.channel != 'dev':
        return
    state = session_state(store, session)
    # Only the server's report-open response supplies this name, owner and digest.
    state['viewer'] = {'id': row['id'], 'sha256': row.get('report_sha256'), 'name': row.get('name'),
                       'run': row.get('run_id') or row.get('run')}
    state.pop('attachment', None)


def _origin(store, raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('page'), str) or raw['page'] not in PAGES:
        raise ValueError('Open Lucy again from the current workspace screen.')
    origin = {'page': raw['page']}
    for key in ('tab', 'dialog'):
        value = raw.get(key)
        if isinstance(value, str) and SLUG.fullmatch(value):
            origin[key] = value
    for key, kind in (('run_id', 'runs'), ('sample_id', 'samples'), ('job_id', 'jobs'),
                      ('sequence_id', 'sequences')):
        value = raw.get(key)
        if value is None or value == '':
            continue
        if not isinstance(value, str) or not ID.fullmatch(value):
            raise ValueError('Reopen Lucy from a valid workspace selection.')
        if key == 'sample_id' and key in origin:
            if value != origin[key]:
                raise ValueError('That run and sample are different selections. Reopen Lucy from the intended run.')
            continue
        row = store.job(value) if kind == 'jobs' else store.get(kind, value)
        if not row:
            raise ValueError(f'The selected {key[:-3]} is no longer available. Open Lucy from the current screen.')
        if key == 'run_id':
            sample = (row.get('sample') or {}).get('id')
            if sample:
                origin['sample_id'] = sample
            if row.get('tool') in TOOLS:
                origin['tool'] = row['tool']
        origin[key] = value
    if raw.get('tool') in tuple(TOOLS):
        origin.setdefault('tool', raw['tool'])
    return origin


def _orientation(question, origin, viewer):
    text = question.casefold().strip().rstrip(' ?!.')
    if SCREEN.fullmatch(text):
        parts = [f"You opened Lucy AWARE from {PAGES[origin['page']]}."]
        if origin.get('tab'):
            parts.append('The ' + origin['tab'].replace('-', ' ') + ' tab is selected.')
        if origin.get('dialog'):
            parts.append('The ' + origin['dialog'].replace('-', ' ') + ' window is open.')
        if viewer:
            parts.append('The open report is ' + (viewer.get('name') or viewer['id']) + '.')
        for key, label in (('run_id', 'Run'), ('sample_id', 'Sample'), ('sequence_id', 'Sequence'), ('job_id', 'Job')):
            if key in origin:
                parts.append(label + ' ' + origin[key] + '.')
        return ' '.join(parts)
    match = SUBJECT.fullmatch(text)
    if match:
        subject = match[1]
        key = {'draft': 'run', 'isolate': 'sample'}.get(subject, subject) + '_id'
        value = (viewer.get('name') or viewer['id'] if viewer else None) if subject == 'report' else origin.get(key)
        return f'The selected {subject} is {value}.' if value else f'There is no {subject} selected on this screen.'


def prepare(store, payload, state):
    """Return the grounded request or an answer that never enters the workspace planner."""
    op = payload.get('report_op')
    raw = payload.get('aware_origin')
    if raw is None and op is None:
        return payload, None
    ctx = dict(payload['context'])
    def reply(text, **extra):
        return payload, {'text': text, 'context': ctx, **extra}
    if store.channel != 'dev':
        if op is None:
            return payload, None
        return reply('Lucy AWARE is available in the Dev workspace.', report_attached=False)
    state = state if state is not None else {}
    cid = payload.get('conversation_id')
    if not isinstance(cid, str) or not CID.fullmatch(cid):
        return reply('Reopen Lucy from the current workspace screen.', report_attached=False)
    try:
        origin = _origin(store, raw)
    except ValueError as exc:
        state.pop('attachment', None)
        return reply(str(exc), report_attached=False)
    viewer = None
    if raw.get('report') is not None:
        ref = raw['report']
        opened = state.get('viewer')
        if (not isinstance(ref, dict) or not opened or not opened.get('sha256')
                or any(ref.get(k) != opened[k] for k in ('id', 'sha256'))
                or (origin.get('run_id') and opened.get('run') and opened['run'] != origin['run_id'])):
            state.pop('attachment', None)
            return reply('The report view changed. Reopen the report and choose Read this report.', report_attached=False)
        viewer = opened
    identity = (cid, origin, (viewer['id'], viewer['sha256']) if viewer else None)
    previous = state.get('origin')
    changed = previous != identity
    if changed:
        state['origin'] = identity
        state.pop('attachment', None)
        if previous is not None and not payload.get('history'):
            ctx.clear()
    if changed or not ctx or SELECTION.search(payload['message']):
        for key, target in (('sample_id', 'sample'), ('run_id', 'last_run'), ('sequence_id', 'last_sequence')):
            if origin.get(key):
                ctx[target] = origin[key]
    lucy_diagnostics.event('aware_origin', **origin, report_id=viewer['id'] if viewer else None)
    orientation = _orientation(payload['message'], origin, viewer)
    if orientation and op in (None, 'ask') and not payload.get('history'):
        lucy_diagnostics.event('route', handler='aware_orientation')
        return reply(orientation, aware_orientation=True, report_attached=bool(state.get('attachment')))
    if op is not None:
        lucy_diagnostics.event('route', handler='aware_report')
        if op == 'detach':
            state.pop('attachment', None)
            return reply('Left report questions.', report_attached=False)
        if op not in ('read', 'ask') or not viewer:
            return reply(REPORT_INSTRUCTIONS, report_attached=False)
        binding = state.get('attachment')
        if op == 'ask' and not binding:
            return reply('Type or choose “Read this report” so I can answer from the open report.', report_attached=False)
        from . import lucy_report_reader
        request = {'op': op, 'id': viewer['id'], 'sha256': viewer['sha256']}
        if viewer.get('run'):
            request['run_id'] = viewer['run']
        if op == 'ask':
            request['question'] = payload['message']
        try:
            result = lucy_report_reader.respond(store, request, attachment=binding)
        except (ValueError, OSError) as exc:
            state.pop('attachment', None)
            return reply(str(exc), report_attached=False)
        if state.get('viewer') is not viewer:
            return reply('The report changed while Lucy was reading it. Choose Read this report on the open report.',
                         report_attached=False)
        if result.get('report_attachment'):
            state['attachment'] = result['report_attachment']
        return reply(result['text'], sources=result.get('sources', []), report_attached=True)
    # The live native snapshot still owns control revision checks. Only its planner
    # metadata describes the selection that launched this conversation.
    snapshot = dict(payload.get('snapshot') or {})
    snapshot['aware_origin'] = origin
    return {**payload, 'context': ctx, 'snapshot': snapshot}, None
