"""Resolve conversational inventory requests before generic isolate selection."""
import re

from .lucy_dialogue import _isolate_matches, _position


# Normalize discovery words only. Identifiers are always resolved against live records.
def _discovery_words():
    kinds = {}
    for kind, terms in {'results': ('result', 'results', 'output', 'outputs'),
                        'reports': ('report', 'reports'),
                        'assemblies': ('assembly', 'assemblies')}.items():
        for term in terms:
            kinds[term] = kind
            for i in range(len(term)):
                kinds[term[:i] + term[i + 1:]] = kind
            for i in range(len(term) - 1):
                kinds[term[:i] + term[i:i + 2][::-1] + term[i + 2:]] = kind
    # Two adjacent-key slips in the same word occur in the reported transcript.
    return {**kinds, 're[ortd': 'reports', 're[orts': 'reports'}


KINDS = _discovery_words()
TOOLS = {'hybas': 'hybas', 'basis': 'basis', 'genescope': 'micpscope', 'micpscope': 'micpscope'}
WORDS = set('''a about all already an and any anything are as at available back bactologix been by can
    check could currently did display do does done existing file files final find finished folder folders for
    from get give got has have here how i in is isolate isolates it its list located look many me
    my of on or our out paths path please produced ready right now run runs sample samples saved
    see selected show so some stored tell that the their them there these this those to up us we what
    where whether which with workspace would yet you yours'''.split())
OTHER = re.compile(r"\b(?:open|edit|email|send|download|export|register|delete|remove|copy|move|"
                   r"create|assemble|build|validate|launch|start|execute|prepare|scan|refresh|"
                   r"explain|calculate|compare|interpret|analyze|analyse|mean|save|choose|select|use|switch|go|"
                   r"navigate|visit|click|press|take|enable|disable|set|recommend|settings?|options?|"
                   r"specs?|parameters?|strateg(?:y|ies)|polish(?:ing)?|configure|help)\b")
REPEAT = re.compile(r"(?:yes|okay|ok|yeah|yep|list them|show (?:me )?(?:them|those)|which ones|"
                    r"where are they(?: (?:saved|stored))?|where can i find them|"
                    r"(?:show|list) (?:me )?(?:(?:the|their) )?(?:paths|folders))")
NUMBER = re.compile(r"\b(?:sample|isolate)\s*#?\s*(\d+)\b")
RUN_REF = re.compile(r"\b(?:this|that|current|selected|last) (?:run|draft)\b")
SAMPLE_REF = re.compile(r"\b(?:(?:this|that|selected|current) (?:sample|isolate)|its|for it)\b")
TOKEN = re.compile(r"[\w\[]+(?:[.-][\w\[]+)*")
FILTER = re.compile(r"\b(?:archived|completed|failed|running|queued|missing|without|except|"
                    r"yesterday|today|since|before|after|not|no|only|best)\b")
STATE = 'result_inventory'


def _records(store):
    runs = {r['id']: r for r in store.all('runs')}
    names = {s['id'] for s in store.all('samples')}
    names.update(r['sample']['id'] for r in runs.values() if (r.get('sample') or {}).get('id'))
    return runs, sorted(names, key=str.casefold)


def _clean(context):
    # Once attention moves to saved results, 'yes' and numbered answers belong
    # to that read. Never leave a previous plan waiting for the same reply.
    drop = {'workspace_question', 'registration_goal', 'await', 'planning', 'draft', 'resources',
            'resume', 'draft_edit', 'sequence_builder', 'sequence_start_goal', 'last_subject',
            'run_lookup_choices', 'report_choices', 'run_management', 'choices', 'displayed_count',
            'kind', 'source', 'mode', 'root', 'catalogue_page', 'last_lookup', STATE}
    return {k: v for k, v in context.items() if k not in drop}


def end_lookup(context):
    return {k: v for k, v in context.items()
            if k != STATE and not (k == 'last_lookup' and v == STATE)}


def _state(context):
    spec = context.get(STATE)
    if context.get('last_lookup') != STATE or not isinstance(spec, dict):
        return {}
    if spec.get('kind') not in ('results', 'reports', 'assemblies') or type(spec.get('by_sample', False)) is not bool:
        return {}
    if spec.get('tool') not in (None, *TOOLS.values()):
        return {}
    if not all(spec.get(k) is None or isinstance(spec[k], str) for k in ('sample', 'run_id')):
        return {}
    choices = spec.get('choices', [])
    if not isinstance(choices, list) or len(choices) > 100 or not all(isinstance(s, str) for s in choices):
        return {}
    return spec


def _references(query, names):
    named = {s.casefold(): s for s in names}
    samples, runs, pipelines = set(), set(), set()
    def ground(match):
        token = match[0]
        # A registered isolate can literally be called "basis". An explicit
        # sample noun disambiguates it from the tool name in "BaSIS reports".
        explicit_sample = re.search(r'\b(?:isolate|sample|named|called)\s+$', query[:match.start()])
        if token in named and (explicit_sample or
                token not in TOOLS and token not in KINDS and token not in WORDS and not token.startswith('run-') or
                token in {'sample', 'isolate'} and query.endswith('for ' + token) and match.end() == len(query)):
            samples.add(named[token])
            return ' '
        if token.startswith('run-'):
            runs.add(token)
            return ' '
        if token in TOOLS:
            pipelines.add(TOOLS[token])
            return ' '
        return token
    residual = TOKEN.sub(ground, query)
    return samples, runs, pipelines, residual


def answer(store, message, context, snapshot=None):
    q = ' '.join(message.casefold().strip(' .!?').split())
    previous = _state(context)
    options = previous.get('choices', [])
    position = _position(q, len(options)) if options else None
    chosen = next((s for s in options if s.casefold() == q), None)
    repeat = previous and REPEAT.fullmatch(q)
    tokens = TOKEN.findall(q)
    kinds = {KINDS[t] for t in tokens if t in KINDS}
    scope_followup = previous and not kinds and re.fullmatch(
        r'(?:and |what about |how about |what about results for |(?:and )?for )?(?:isolate|sample)\s*#?\s*\d+', q)
    if scope_followup:
        kinds = {previous['kind']}
    if not (kinds or repeat or position is not None or chosen):
        return None
    if not chosen and position is None:
        if OTHER.search(q) or re.search(r'\b(?:run|running) (?:an? |the |my )?(?:hybas )?assembly\b', q):
            return None
        if kinds == {'assemblies'} and not (scope_followup or set(tokens) & {
                'results', 'ready', 'available', 'any', 'have', 'saved', 'where', 'find', 'list', 'show',
                'check', 'final', 'for', 'assemblies'} or q == 'assembly'):
            return None
    # The established selector lists eligible source assemblies for a new run.
    if kinds == {'assemblies'} and re.search(r'\b(?:list|show) (?:the )?(?:available |eligible |saved )+assemblies$', q):
        return None
    if context.get('last_lookup') == 'hybas_results':
        from .lucy_results import LOCATION
        if LOCATION.fullmatch(message.strip()):
            return None
    # Preserve the dedicated aggregate HybAs lookup and its status/visibility filters.
    if re.search(r'\b(?:samples|isolates)\b', q) and 'hybas' in tokens:
        from .lucy_results import is_request
        if is_request(q) and not NUMBER.search(q) and not re.search(r'\bfor\s+(?!me\b|us\b)', q):
            return None

    runs, names = _records(store)
    ctx = _clean(context)

    def say(text, spec=None):
        if spec:
            ctx.update(last_lookup=STATE, result_inventory=spec)
        return {'text': text, 'context': ctx, **({'cancel_run_review': True} if context.get('run_management') else {})}

    paths = bool(re.search(r'\b(?:where|paths?|folders?)\b', q))
    spec = {k: v for k, v in previous.items() if k in ('kind', 'tool', 'run_id', 'sample', 'by_sample')}
    if options and (position is not None or chosen or repeat):
        if not chosen and (position is None or not 1 <= position <= len(options)):
            return say('Choose one of the displayed numbers or give the exact isolate name.\n' +
                       '\n'.join(f'{i}. {s}' for i, s in enumerate(options, 1)), previous)
        spec['sample'] = chosen or options[position - 1]
        paths = previous.get('show_paths') is True
    elif not repeat:
        # Exact IDs can contain pipeline names, numbers, periods, or hyphens.
        # Remove them before interpreting qualifiers in the rest of the sentence.
        selected, ids, tools, residual = _references(q, names)
        numbered = NUMBER.findall(residual)
        if len(selected) + len(numbered) > 1 or len(ids) > 1 or len(tools) > 1:
            return say('Which single isolate, run or pipeline should I check?')
        # A report about an assembly is still a report, not a FASTA file.
        kind = 'reports' if 'reports' in kinds else 'assemblies' if 'assemblies' in kinds else 'results'
        new_scope = bool(selected or numbered or ids or RUN_REF.search(q) or SAMPLE_REF.search(q) or
                         re.search(r'\b(?:workspace|my|our|all)\b', q))
        if new_scope:
            spec = {'tool': previous['tool']} if scope_followup and previous.get('tool') else {}
        spec['kind'] = kind
        spec['by_sample'] = bool(re.search(
            r'\b(?:isolates|samples)\s+(?:with|have|having|that|which|produced)\b', residual)
            and not re.search(r'\bhow many\s+(?:saved |available |final )*(?:reports?|results?|outputs?|assemblies)\b', residual))
        if tools:
            spec['tool'] = next(iter(tools))
        residual = NUMBER.sub(' ', RUN_REF.sub(' ', residual))
        unknown = {t for t in TOKEN.findall(residual)
                   if t not in WORDS and t not in KINDS}
        if unknown:
            if FILTER.search(residual) or re.search(r'\b(?:for|from|isolate|sample|run)\b', q):
                return say('I couldn’t match that scope. Give me an isolate name or saved run ID to check, '
                           'or ask for all workspace results.')
            return None
        if options and not new_scope:
            spec.update(choices=options, show_paths=paths or previous.get('show_paths') is True)
            return say(f'Which isolate should I check for {kind}?\n' +
                       '\n'.join(f'{i}. {s}' for i, s in enumerate(options, 1)), spec)
        rid = next(iter(ids), None)
        if RUN_REF.search(q) and not rid:
            page_run = snapshot.get('run_id') if isinstance(snapshot, dict) else None
            rid = previous.get('run_id') or page_run or context.get('last_run')
            if not rid or not isinstance(rid, str):
                return say('Which saved run should I check? Give me its run ID.')
        if not rid and re.search(r'\b(?:its|for it)\b', q):
            rid = previous.get('run_id')
        if rid:
            run = runs.get(rid)
            if not run:
                return say(f'I couldn’t find saved run {rid} in this workspace.')
            spec['run_id'] = rid
        if selected or numbered:
            matches = sorted(selected) if selected else _isolate_matches(names, 'isolate ' + numbered[0], False)
            if not matches:
                return say('I found no matching isolate in the register or saved runs.')
            if len(matches) > 100:
                return say(f'{len(matches)} isolate names match. Give me the exact name to narrow the lookup.')
            if len(matches) > 1:
                spec.update(choices=matches, show_paths=paths)
                return say(f'Which isolate should I check for {kind}?\n' +
                           '\n'.join(f'{i}. {s}' for i, s in enumerate(matches, 1)), spec)
            spec['sample'] = matches[0]
        elif SAMPLE_REF.search(q) and not rid:
            prior_run = runs.get(previous.get('run_id'), {})
            sample = previous.get('sample') or (prior_run.get('sample') or {}).get('id') or context.get('sample')
            if sample not in names:
                return say('Which isolate should I check? Give me the registered name or isolate number.')
            spec['sample'] = sample
    sid, rid = spec.get('sample'), spec.get('run_id')
    if (sid and sid not in names) or (rid and rid not in runs):
        return say('That isolate or run is no longer in the workspace. Give me its current name or run ID.')
    if rid and sid and (runs[rid].get('sample') or {}).get('id') != sid:
        return say(f'{rid} does not belong to {sid}. Which run or isolate should I check?')
    if rid:
        ctx.update(sample=(runs[rid].get('sample') or {}).get('id'), last_run=rid)
    elif sid:
        ctx['sample'] = sid
        last_run = runs.get(ctx.get('last_run')) if isinstance(ctx.get('last_run'), str) else None
        if not last_run or (last_run.get('sample') or {}).get('id') != sid:
            ctx.pop('last_run', None)
    if repeat and q in {'yes', 'okay', 'ok', 'yeah', 'yep'}:
        target = rid or sid or 'this workspace'
        return say(f'You’re viewing saved {spec["kind"]} for {target}. Say “show their paths” to see the files.', spec)
    from .lucy_result_inventory import lookup
    return say(lookup(store, kind=spec['kind'], sample=sid, tool=spec.get('tool'), run_id=rid,
                      show_paths=paths, by_sample=spec.get('by_sample', False)), spec)
