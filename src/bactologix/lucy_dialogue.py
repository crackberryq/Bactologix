"""Workspace dialogue for Lucy. Draft actions use IDs resolved against live workspace data."""
from __future__ import annotations

from difflib import get_close_matches
import json
import re

from . import isolate_assistant as assistant
from .local import local_path
from .hardware import run_defaults
from .runs import dry_run_current, run_status


HELP = ('I can find isolates, remember your selection, and save a HybAs draft from reads or a '
        'BaSIS draft from a completed HybAs assembly. Try “List my isolates” or '
        '“Create a HybAs draft for isolate 8”.')
MODES = {'hybrid': r'\bhybrid\b|\bboth\b', 'illumina_only': r'\billumina\b|\bshort[ -]reads?\b',
         'ont_only': r'\bnanopore\b|\bont\b|\blong[ -]reads?\b'}
PATH = re.compile(r'''(?:["']((?:[A-Za-z]:[\\/]|/|~/|\\\\)[^"'\n]+)["']|(?<!\S)((?:[A-Za-z]:[\\/]|/|~/|\\\\)[^\n]+))''')
NUMBER = re.compile(r'\b(?:isolate|sample|number|no\.)\s*#?\s*0*(\d+)\b|#\s*0*(\d+)\b', re.I)
ORDINALS = {s: i for i, s in enumerate(('first', 'second', 'third', 'fourth', 'fifth'), 1)}
DRAFT_WORDS = r'\b(?:draft|run|assembly|hybas|basis)\b'
ACTIONS = {'select', 'list', 'outputs', 'scan', 'recall', 'status', 'help'}


def _read_mode(q):
    modes = [mode for mode, pattern in MODES.items() if re.search(pattern, q, re.I)]
    if 'hybrid' in modes or len(modes) > 1:
        return 'hybrid'
    return modes[0] if modes else ''


def _budgets(message):
    """Remove unambiguous resource phrases from the isolate/source selector."""
    values = {}
    for key, pattern in (
        ('cores', r'(?<![\w.,+-])([0-9]+)\s*(?:CPU\s+)?(?:cores?|threads?|CPUs?)\b'),
        ('memory_mb', r'(?<![\w.,+-])([0-9]+)\s*(GiB|MiB|MB|GB)\b(?:\s+(?:of )?(?:RAM|memory))?'),
    ):
        hits = list(re.finditer(pattern, message, re.I))
        if len(hits) > 1:
            raise ValueError('Please give one CPU limit and one memory limit for the draft.')
        if hits:
            hit = hits[0]
            amount = int(hit[1])
            if key == 'memory_mb':
                amount *= {'gib':1024, 'gb':1000, 'mib':1, 'mb':1}[hit[2].casefold()]
            if amount < (512 if key == 'memory_mb' else 1):
                raise ValueError('A draft needs at least one CPU core and 512 MB of memory.')
            values[key] = amount
            message = message[:hit.start()] + ' ' + message[hit.end():]
    if re.search(r'\b(?:cores?|threads?|CPUs?|RAM|memory|gib|mib|gb|mb)\b', message, re.I):
        raise ValueError('Use whole numbers and units, for example “8 cores and 16 GiB”.')
    return values, message


def _assembly_request(request):
    """Recognize the task word in an action request without changing isolate IDs."""
    if re.search(r'\b(?:draft|run-[\w.-]+|already saved|existing run|saved run)\b', request):
        return False
    task = re.match(r'(?:(run|do|start|perform|prepare|set up|carry out)\s+)?'
                    r'(?:(?:a|an|the|new|fresh|genome|genomic|de novo)\s+)*([a-z]+)\b', request)
    if not task:
        return False
    word = task[2]
    if word == 'hybas':
        return bool(task[1])
    if word in {'assembled', 'assembler', 'assemblies'}:
        return False
    if not task[1] and re.search(r'\b(?:saved|output|the one|the first|the second)\b', request):
        return False
    return bool(get_close_matches(word, ('assembly', 'assemble'), n=1, cutoff=0.84))


def _plan_settings_question(message):
    q = message.casefold().strip(' .!?')
    if re.search(r'\b(?:aware|kraken2?|polish(?:ing)?|medaka|racon|basecaller|swap|database|saved|previous|last)\b', q):
        return False
    return bool(re.fullmatch(r'(?:(?:please|the|my|your|current|default|proposed|planned|assembly|run|draft)\s+)*'
                             r'(?:settings|options|configuration|defaults)', q) or re.search(
        r'^(?:(?:please|can you|could you) )?(?:what|which|show|list|review|discuss|explain|recommend|tell me|'
        r'walk me through)\b.*\b(?:settings|options|configuration|defaults)\b', q))


def _intent(message, ctx, path, *, classify=True):
    q = message.casefold().strip(' .!?')
    if ctx.get('await') == 'confirm' and re.fullmatch(r'(?:please )?(?:create|make|save|prepare) (?:it|draft|the draft|that draft|the draft we discussed)', q):
        return 'confirm'
    if ctx.get('await') == 'confirm' and re.fullmatch(r'(?:yes[, ]*|please )?(?:save (?:it|the draft)|do it|go ahead|okay|ok|yes|sure|please|absolutely)', q):
        return 'confirm'
    if re.search(r"\b(?:forget it|never\s?mind|cancel|stop asking)\b|^(?:stop|no|no thanks)$", q):
        return 'cancel'
    if re.search(r"\b(?:don['’]t|do not|not to|never)\s+(?:\w+\s+){0,2}(?:creat[e]?|make|save|draft|prepare|start|set up)\b", q):
        return 'cancel'
    if ctx.get('planning') and _plan_settings_question(q):
        return 'plan_settings'
    if re.match(r"(?:what if|if |imagine|suppose|for example|let.s say|how (?:do|can|would|to)|what happens|explain|(?:please |can you |could you )?(?:tell me (?:how|why)|explain)|why|would it be possible)", q):
        return 'question'
    request = re.sub(r"^(?:(?:okay|ok|lucy|hey|please|then|now|and|just)[, ]+|(?:can|could|would|will) (?:you|we) |let['’]?s |i wanna |i(?: want| need| would like|['’]d like)(?: you)? (?:to )?)*", '', q)
    if re.match(r'(?:what|which|how|where|can|could|does|is|are|tell)\b', request) and re.search(
            r'\b(?:read (?:types?|modes?)|platform|cores?|ram|memory|input path|located|difference|'
            r'what can i do|what should i do|tell me more)\b|\bwhere (?:is|are|can)\b', q):
        return 'question'
    if re.search(r"\b(?:which|what|did|remember|remind|tell|recall)\b.*\b(?:select(?:ed)?|chose|choose|working on|picked|current isolate|last isolate)\b", q) or q in {'my selection', 'current isolate'}:
        return 'recall'
    if re.match(r'(?:which|what|where|did|is|do i|was|status|show|find|check|still have)\b', q) and re.search(r'\b(?:last|my|the|this|that|still have|create[d]?|save[d]?)\s+(?:(?:saved|hybas|basis|run|a|my)\s+)*(?:draft|run)\b|\b(?:draft|run) (?:id|status)\b', q):
        return 'status'
    if re.search(r'\b(?:list|show|find|what|which|available|browse)\b.*\b(?:outputs?|assembl(?:y|ies))\b', q):
        return 'outputs'
    if path and (ctx.get('await') == 'root' or re.search(r'\b(?:scan|look|list|search|open|folder)\b', q) or path.group(0).strip() == message.strip()):
        return 'scan'
    if re.search(r'\bscan\b', q) and not re.match(r'(?:should|why|does|did|when|is)\b', q):
        return 'scan'
    if re.search(r'\b(?:list|show|find|what|which|available|browse)\b.*\b(?:isolates?|samples?|folders?)\b', q):
        return 'list'
    # Only a direct request can introduce a pending write. Questions, model output
    # and illustrative mentions of creating a draft stay on the read-only path.
    if _assembly_request(request):
        return 'plan'
    if re.match(r'(?:launch|execute|queue|delete|discard|pause|resume|run)(?:\s|$)', request):
        return 'unsupported'
    if re.match(r'(?:creat[e]?|make|prepare|set\s*up|save|build|draft|get|start|(?:a |another )?(?:fresh |new )?(?:hybas |basis )?(?:run )?draft)\b', request) and re.search(DRAFT_WORDS, q):
        if re.search(r'\b(?:genescope|micpscope)\b', q) or (request.startswith('start ') and 'draft' not in q):
            return 'unsupported'
        return 'draft'
    if re.match(r'(?:select|use|choose|pick|work on|go with|switch to)\b', request):
        return 'select'
    if q in {'hi', 'hello', 'hey', 'help', 'thanks', 'thank you'} or 'what can you do' in q:
        return 'help'
    if re.match(r'(?:how|would|should|who|can|what|why|is|are|when|do|tell me more|tell me about)\b', q) or '?' in message:
        return 'question'
    if ctx.get('choices') and _position(message, len(ctx['choices'])) is not None:
        return 'select'
    if ctx.get('await') or ctx.get('choices') or NUMBER.search(q) or re.fullmatch(r'(?:isolate|sample)[a-z0-9_.-]+', q):
        return 'select'
    if not classify:
        return 'unknown'
    # Free phrasing may request a selection or a lookup. Writes are available
    # only from the explicit draft request above.
    prompt = ('Interpret the user message as one dialogue intent. Return JSON {"intent":"..."} using '
              'select (choose a sample or source), list (registered isolates), outputs (saved HybAs assemblies), '
              'scan (input folder), recall (earlier selection), status (last saved draft), or question (anything else). '
              'Message: ' + json.dumps(message))
    try:
        response = assistant.local_json(prompt)
    except ValueError:
        return 'question'
    intent = response.get('intent') if isinstance(response, dict) else None
    return intent if isinstance(intent, str) and intent in ACTIONS else 'question'


def _numbered(labels):
    lines = [f'{i}. {label}' for i, label in enumerate(labels[:25], 1)]
    if len(labels) > 25:
        lines.append(f'{len(labels) - 25} more. Give me a name or isolate number to narrow the list.')
    return '\n'.join(lines)


def _position(text, count):
    q = text.casefold().strip(' .!?')
    for word, index in ORDINALS.items():
        if re.fullmatch(r'(?:use |choose |select |pick )?(?:the )?' + word + r'(?: one| option| assembly| isolate)?', q):
            return index
    match = re.fullmatch(r'(?:use |choose |select |pick )?(?:the )?'
                         r'(?:option|item|entry|choice|row|position)\s*#?\s*(\d+)', q)
    if match:
        return int(match[1])
    match = re.fullmatch(r'(?:use |choose |select |pick )?(?:the )?(?:number\s+|#\s*)?'
                         r'(-?\d+)\s+(?:in|on|from) (?:the |that |this )?list', q)
    if match:
        return int(match[1])
    if count and re.fullmatch(r'-?\d+', q):
        return int(q)
    if count == 1 and q in {'that one', 'yes', 'this one'}:
        return 1
    return None


def _isolate_matches(names, text, allow_model):
    exact = [name for name in names if re.search(r'(?<![\w.-])'+re.escape(name)+r'(?![\w.-])', text, re.I)]
    if exact:
        return exact
    number = NUMBER.search(text) or re.fullmatch(r'\s*0*(\d+)\s*[.!]?', text)
    if number:
        target = int(next(v for v in number.groups() if v is not None))
        return [name for name in names if target in map(int, re.findall(r'\d+', name))]
    # A suffix like "the QC one" can disambiguate numbered isolates offline.
    pieces = re.findall(r'[a-z0-9_.-]+', text.casefold())
    pieces = [v for v in pieces if v not in {
        'the','one','please','pick','use','select','choose','for','me','with','draft','run','a','an',
        'create','make','hybas','and','from','isolate','sample','number','prepare','of','that','this'}]
    matches = [name for name in names if pieces and all(piece in name.casefold() for piece in pieces)]
    if matches or not allow_model or not names or sum(map(len, names)) > 9500 or len(text) > 400:
        return matches
    try:
        return assistant.ask_model(names, text)
    except ValueError:
        return []


def reply(store, message, context, *, save_draft, saved_outputs, intent_hint=None):
    if not isinstance(message, str) or not 0 < len(message.strip()) <= 2000:
        raise ValueError('Enter a message of 1 to 2,000 characters.')
    message = message.strip()
    ctx = dict(context or {})
    def answer(text, **extra):
        return dict(text=text, context=ctx, **extra)

    path_match = PATH.search(message)
    intent = _intent(message, ctx, path_match, classify=intent_hint is None)
    polite_request = re.match(r'^(?:please )?(?:can|could|would|will) (?:you|we) (?!explain|tell me|describe)', message, re.I)
    if (intent_hint == 'plan' and (intent in {'unknown', 'select', 'unsupported', 'draft', 'confirm'} or
                                  (intent == 'question' and polite_request)) and not re.search(
            r"\b(?:launch|queue|resume|execute|delete|discard|don't|never|existing|already saved|run-[\w.-]+)\b", message, re.I)):
        intent = 'plan'
    elif intent_hint == 'plan' and intent in {'draft','confirm','select','unsupported'}:
        return answer('Are you preparing a new HybAs assembly, or referring to an existing run?')
    if intent in {'scan', 'list', 'outputs', 'select', 'draft', 'plan'}:
        # A new selection/list supersedes a previous “list them” lookup.
        ctx.pop('last_lookup', None)
    if intent == 'plan_settings':
        budget = {**run_defaults(store, 'hybas'), **ctx.get('resources', {})}
        sample = ctx.get('sample') if ctx.get('await') != 'isolate' else None
        mode = {'illumina_only':'Illumina only', 'ont_only':'Nanopore only', 'hybrid':'hybrid'}.get(ctx.get('mode'))
        reads = f'{sample} uses {mode} reads.' if mode and sample else (
            f'We still need the read type for {sample}.' if sample else 'We still need to choose the isolate.')
        return answer(f'{reads} The planned HybAs settings are {budget["cores"]} CPU cores and '
                      f'{budget["memory_mb"]:,} MB of memory. You can change these here, '
                      'or ask about a pipeline option before saving the draft.')
    if intent == 'cancel':
        for key in ('await', 'draft', 'planning', 'choices', 'mode', 'resume', 'resources'):
            ctx.pop(key, None)
        return answer('Okay. I’ve cleared the pending request.')
    if intent == 'question':
        from . import lucy_answers
        text = lucy_answers.answer(store, message, ctx)
        if not lucy_answers.FOLLOWUP.fullmatch(message):
            ctx['last_question'] = message
            ctx['last_answer'] = text[:800]
        return answer(text)
    if intent == 'help':
        return answer(HELP)
    if intent == 'unsupported':
        return answer('I can save a draft here for review. ' + HELP)
    if intent == 'recall':
        name = (ctx.get('source') if re.search(r'\b(?:assembl(?:y|ies)|output)\b', message, re.I)
                else ctx.get('sample') or ctx.get('last_selection'))
        return answer(f'You selected {name}.' if name else 'You haven’t selected an isolate in this chat yet.')
    if intent == 'status':
        rid = ctx.get('last_run')
        if not rid:
            return answer('I haven’t saved a draft in this chat yet.')
        row = store.get('runs', rid)
        if not row:
            return answer(f'The last run I saved was {rid}. It is no longer in this workspace.')
        archived = store.get('run_visibility', rid, {}).get('archived')
        status = 'archived' if archived else run_status(row, store.jobs(), dry_run_current(store, row))
        return answer(f'{rid} is {status}. It’s a {row["tool"]} run for {row["sample"]["id"]}.')

    if intent == 'scan':
        if not path_match and not ctx.get('root'):
            ctx['await'] = 'root'
            return answer('What folder should I scan? Paste the full Windows or Linux path.')
        resume = ctx.pop('resume', '') if ctx.get('await') == 'root' else ''
        raw_path = next((s for s in path_match.groups() if s), '') if path_match else ctx['root']
        root = str(local_path(raw_path))
        names = assistant.folders(store, root)
        ctx.update(root=root, choices=names, displayed_count=min(25, len(names)), kind='isolate')
        for key in ('await', 'sample', 'source', 'mode'):
            ctx.pop(key, None)
        if resume and names:
            return reply(store, resume, ctx, save_draft=save_draft, saved_outputs=saved_outputs)
        return answer(f'I found {len(names)} isolate folders in {root}.' + ('\n'+_numbered(names) if names else ''))

    raw_message = message
    overrides = {}
    if intent in {'draft', 'plan'} or (intent == 'select' and ctx.get('draft')):
        if re.search(r'\b(?:custom config|gpu|swap|k-mers?|coverage threshold)\b', message, re.I) or (
                not re.search(r'\bbasis|saved (?:hybas )?(?:assembly|output)', message, re.I) and ctx.get('draft') != 'basis' and
                re.search(r'\b(?:polish(?:ing)?|medaka|racon|aware|pilon|kraken2?|busco|assembler|unicycler|flye|spades)\b', message, re.I)):
            return answer('I can set the read mode, CPU cores, and memory for a draft here. That pipeline option can be edited in Runs.')
        try:
            overrides, message = _budgets(message)
        except ValueError as problem:
            return answer(str(problem))
    if intent == 'confirm':
        ctx.pop('planning', None)
        intent = 'select'
        message = 'that one'
    if intent in {'draft', 'plan'}:
        if re.search(r'\b(?:and|then|also)\s+(?:please\s+)?(?:launch|start|execute|queue|run|delete|discard)\b', message, re.I):
            return answer('I can save the draft here. Ask me to create just the draft, and you can launch it from Runs when ready.')
        tool = 'basis' if intent != 'plan' and (re.search(r'\bbasis\b|saved (?:hybas )?(?:output|assembly)', message, re.I) or
                           (ctx.get('kind') == 'output' and ctx.get('source') and not re.search(r'\bhybas\b', message, re.I))) else 'hybas'
        for key in ('resources', 'draft_edit'):
            ctx.pop(key, None)
        ctx['draft'] = tool
        ctx['planning'] = intent == 'plan'
        ctx.pop('await', None)
        ctx.pop('mode', None)
    elif intent == 'outputs':
        if ctx.get('draft') != 'basis':
            ctx.pop('draft', None)
    elif intent == 'list' and not ctx.get('draft'):
        ctx.pop('await', None)

    if overrides:
        ctx['resources'] = {**ctx.get('resources', {}), **overrides}
    is_output = (intent == 'outputs' or ctx.get('draft') == 'basis' or
                 (intent == 'select' and ctx.get('kind') == 'output' and not re.match(
                     r'(?:select|use|choose|pick) (?:the )?(?:isolate|sample)\b', message, re.I)) or
                 (intent == 'select' and re.search(r'\b(?:assembl(?:y|ies)|outputs?)\b', message, re.I)))
    kind = 'output' if is_output else 'isolate'
    if intent == 'list' and not re.search(r'\b(?:folder|scan|here|there|directory)\b', message, re.I):
        # A workspace listing returns registered samples; old scans no longer scope it.
        ctx.pop('root', None)
    root = ctx.get('root', '')
    samples = {row['id']:row for row in store.all('samples')}
    outputs = {row['id']:row for row in saved_outputs()} if is_output else {}
    candidates = list(outputs) if is_output else (assistant.folders(store, root) if root else sorted(samples))
    displayed = ctx.get('choices', []) if ctx.get('kind') == kind else []
    choices = [c for c in displayed if c in candidates]
    ctx['kind'] = kind
    if is_output:
        labels = {k:' · '.join(part for part in (row['sample'], row['label'], k if k not in row['label'] else '') if part)
                  for k, row in outputs.items()}
    else:
        labels = {k:k for k in candidates}

    if intent in {'list', 'outputs'}:
        selector = re.search(r'\b(?:for|from|with|matching)\s+(.+)$', message, re.I)
        if is_output and (selector or re.search(r'\baware\b', message, re.I)):
            candidates = assistant.saved_matches(list(outputs.values()), message)
        elif not is_output and selector:
            candidates = _isolate_matches(candidates, selector[1], allow_model=False)
        ctx['choices'] = candidates
        ctx['displayed_count'] = min(25, len(candidates))
        return answer(('Available HybAs assemblies' if is_output else 'Available isolates') + '\n' + _numbered([labels[c] for c in candidates])
                      if candidates else ('I found no eligible saved assemblies.' if is_output else 'I found no isolates. Give me an input folder to scan.'))
    if not candidates:
        ctx['await'] = 'source' if is_output else 'root'
        ctx['choices'] = []
        if ctx.get('draft') and not is_output:
            ctx['resume'] = raw_message
        return answer('I found no completed HybAs assemblies with the required annotations.' if is_output else
                      'I need an input folder to find your isolate. Paste its full Windows or Linux path.')

    mode = _read_mode(message)
    if mode:
        ctx['mode'] = mode
    previous = ctx.get('source' if is_output else 'sample')
    position = _position(message, len(displayed))
    if position is not None:
        if not displayed:
            return answer('I haven’t shown a numbered list for that selection yet. Ask me to list the isolates or saved assemblies.')
        count = min(len(displayed), ctx.get('displayed_count', 25))
        if not 1 <= position <= count:
            return answer(f'That list has {count} displayed options. Choose one of those positions, or give the exact isolate or assembly name.')
        selected = displayed[position-1]
        if selected not in candidates:
            ctx['choices'] = candidates
            ctx['displayed_count'] = min(25, len(candidates))
            return answer('That option is no longer available. Here are the current choices.\n' +
                          _numbered([labels[c] for c in candidates]))
        matches = [selected]
    elif (ctx.get('await') == 'mode' and mode and previous in candidates):
        matches = [previous]
    else:
        message = message.rstrip('.!?').strip()
        exact_ids = [c for c in candidates if re.search(r'(?<![\w.-])'+re.escape(c)+r'(?![\w.-])', message, re.I)]
        # Pronouns carry the selection only without an explicit replacement.
        generic = re.sub(r"\b(it|change|set|switch|the|same|that|this|selected|current|last|my|our|one|for|from|with|using|me|a|an|please|can|could|would|you|i|want|wanna|to|like|assemble|let|s|now|go|ahead|and|new|fresh|hybas|basis|run|assembly|saved|output|isolate|sample|use|draft|creat[e]?|prepare|set\s*up|save|make|build|short|long|reads?|illumina|nanopore|ont|only|hybrid)\b|[^\w]", ' ', message.casefold())
        if exact_ids:
            matches = exact_ids
        elif previous in candidates and not generic.strip():
            matches = [previous]
        elif is_output:
            if not generic.strip():
                matches = [key for key in candidates if not ctx.get('sample') or outputs[key]['sample'] == ctx['sample']]
            else:
                pool = choices if choices and intent == 'select' and not NUMBER.search(message) else candidates
                try:
                    matches = assistant.saved_matches([outputs[c] for c in pool], message)
                except ValueError:
                    matches = []
        elif not generic.strip() and intent in {'draft', 'plan'}:
            matches = []
        else:
            pool = choices if choices and intent == 'select' and not NUMBER.search(message) else candidates
            matches = _isolate_matches(pool, message, allow_model=intent == 'select' and not ctx.get('draft'))
    if len(matches) != 1:
        ctx['await'] = kind
        visible = matches or candidates
        ctx['choices'] = visible
        ctx['displayed_count'] = min(25, len(visible))
        question = 'Which saved assembly should I use?' if is_output else 'Which isolate should I use?'
        if not matches and not is_output:
            number = NUMBER.search(message)
            if number:
                requested = int(next(v for v in number.groups() if v is not None))
                question = f'I found no isolate numbered {requested} in these inputs. ' + question
        return answer(question + '\n' + _numbered([labels[c] for c in visible]))
    chosen = matches[0]
    ctx.pop('await', None)
    if is_output:
        ctx.update(source=chosen, sample=outputs[chosen]['sample'])
    else:
        if ctx.get('sample') != chosen:
            ctx.pop('source', None)
        ctx['sample'] = chosen
    ctx['choices'] = [chosen]
    ctx['last_selection'] = ctx['sample']
    if not ctx.get('draft'):
        return answer('You selected '+labels[chosen]+'.')
    sample = ctx['sample']
    if not is_output:
        mode = ctx.get('mode') or samples.get(sample, {}).get('mode')
        if not mode:
            ctx['await'] = 'mode'
            return answer(f'I found {sample}. Which reads should the HybAs draft use: Illumina, Nanopore, or hybrid?')
    if ctx.get('planning'):
        registered_mode = samples.get(sample, {}).get('mode')
        if registered_mode and registered_mode != mode:
            ctx['await'] = 'mode'
            ctx.pop('mode', None)
            return answer(f'{sample} is registered with read mode {registered_mode}. A draft for this registration uses that mode. Shall I prepare it with the registered inputs?')
        ctx.update(mode=mode, **{'await': 'confirm'})
        platform = {'illumina_only':'Illumina', 'ont_only':'Nanopore', 'hybrid':'hybrid'}[mode]
        budget = {**run_defaults(store, 'hybas'), **ctx.get('resources', {})}
        return answer(f'I can prepare a HybAs assembly for {sample} using {platform} reads, '
                      f'{budget["cores"]} CPU cores and {budget["memory_mb"]:,} MB of memory. '
                      'You can adjust these settings here. Shall I save the draft?')
    rid = save_draft(sample, root if not is_output else '', mode or '', chosen if is_output else '', **ctx.get('resources', {}))
    tool = 'BaSIS' if is_output else 'HybAs'
    ctx['last_run'] = rid
    ctx.pop('draft', None)
    ctx.pop('mode', None)
    ctx.pop('planning', None)
    ctx.pop('resources', None)
    return answer(f'I saved {tool} draft {rid} for {sample}. You can find it in Runs.', run_id=rid)
