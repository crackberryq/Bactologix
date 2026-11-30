"""Plan pipeline sequences from registered samples and launch the exact saved sequence through its native review."""
import hashlib
import json
import re

from . import sequences
from .lucy_dialogue import _isolate_matches, _position


REQUEST_PREFIX = re.compile(r"^(?:(?:please|lucy|now|anyway)[, ]+|(?:can|could|would|shall) (?:we|you|i) |"
                            r"let['’]?s |(?:help me|help us) |i (?:want to|need to|would like to|wanna) )*")
CREATE = re.compile(r'^(?:create|build|prepare|set up|make|start|run|new)\s+(?:(?:me|a|an|the|new)\s+)*'
                    r'(?:pipeline(?: sequence)?|sequence|workflow chain)\b', re.I)
TRANSITION = re.compile(r'(?:ok(?:ay)?[, ]+)?anyways?[.!?, ]*', re.I)
# Accept a missing letter or a transposition in the standalone topic. Sample IDs,
# pipeline stages and references to saved sequences keep their exact spelling.
SEQUENCE_WORD = 'sequence'
SEQUENCE_SPELLINGS = {SEQUENCE_WORD} | {
    SEQUENCE_WORD[:i] + SEQUENCE_WORD[i+1:] for i in range(len(SEQUENCE_WORD))
} | {
    SEQUENCE_WORD[:i] + SEQUENCE_WORD[i:i+2][::-1] + SEQUENCE_WORD[i+2:] for i in range(len(SEQUENCE_WORD)-1)
}
STAGE = re.compile(r'\b(hybas|basis|genescope|micpscope)\b', re.I)
START = re.compile(r'\b(?:start|launch|execute|run)\s+(?:(?:this|the|my|that|saved)\s+)*(?:it|sequence|pipeline)\b', re.I)
LAUNCH = re.compile(r'(?:run|start|launch|execute) (?:(?P<it>it)|(?P<id>sequence-[a-z0-9-]+)|'
                    r'(?P<ref>(?:(?:this|the|my|that|saved) )*)(?:pipeline sequence|sequence|pipeline))[.!? ]*')
YES = re.compile(r'^(?:yes|yes please|confirm|save(?: it| draft| the sequence)?|go ahead|save and (?:start|run) it)[.! ]*$', re.I)
CANCEL = re.compile(r'^(?:no|cancel(?: it| sequence)?|stop|never ?mind)[.! ]*$', re.I)
GENERAL = re.compile(r'^(?:what|why|how|show|list|open|archive|delete|validate|which|check environments|do all three)\b', re.I)
SPLIT = re.compile(r'\s*(?:[,;+]|\band\b)\s*', re.I)


def _stages(text):
    return [dict(genescope='micpscope').get(m[1].lower(), m[1].lower()) for m in STAGE.finditer(text)]


def _sample_input(text, awaiting_samples):
    clause = re.search(r'\b(?:for|on|add|include)\s+(?:(?:the|these|following|registered)\s+)*'
                       r'(?:(?:samples?|isolates?)\b\s*:?\s*)?(.+)', text, re.I)
    if not clause:
        clause = re.search(r'\b(?:with|using)\s+(?:(?:the|these|following|registered)\s+)*'
                           r'(?:samples?|isolates?)\b\s*:?\s*(.+)', text, re.I)
    data = clause[1] if clause else text if awaiting_samples else ''
    data = re.sub(r'^to (?:it|(?:the|this) (?:pipeline|sequence))\s*[:,-]?\s*', '', data, flags=re.I)
    data = re.split(r'\s*(?:,?\s*(?:and |then )+(?:run|start|launch|execute)\b|\bto (?:it|the sequence)\b|'
                    r'\b(?:and )?(?:run|start|launch) it\b)', data, maxsplit=1, flags=re.I)[0]
    data = re.split(r'\s+(?:using|with|through)\s+(?=(?:hybas|basis|genescope|micpscope)\b)', data, maxsplit=1, flags=re.I)[0]
    return data.strip(' .!?:,\n')


def _start(store, sid, ctx, snapshot, history):
    saved = store.get('sequences', sid)
    if not saved:
        ctx.pop('sequence_start_goal', None)
        return {'text': 'I could not find that saved pipeline sequence.', 'context': ctx}
    ctx.update(last_sequence=sid, last_subject='sequence')
    steps = ' → '.join(sequences.TOOLS[t] for t in saved['steps'])
    observed = any(isinstance(item, dict) and item.get('native_action') == 'sequence-start'
                   and item.get('sequence_id') == sid for item in history)
    if saved['state'] != 'draft' or observed:
        status = sequences.summary(saved, store.jobs())
        jobs = status['active_job_ids']
        return {'text': f'{sid} · {steps} · {status["state"]}.' +
                (' Active jobs: ' + ', '.join(jobs) + '.' if jobs else ''), 'context': ctx}
    controls = snapshot.get('controls', []) if isinstance(snapshot, dict) else []
    targets = [c for c in controls if isinstance(c, dict) and c.get('native_action') == 'sequence-start'
               and c.get('sequence_id') == sid]
    if len(targets) == 1 and targets[0].get('requires_confirmation') and not targets[0].get('disabled'):
        return {'text':'', 'context':ctx, 'control':{'op':'click', 'id':targets[0]['id']}}
    nav = next((c for c in controls if isinstance(c, dict) and c.get('native_page') == 'sequences'
                and c.get('nav') and not c.get('disabled')), None)
    if nav and not any(step.get('label') == nav.get('label') for step in history):
        return {'text':'', 'context':ctx, 'control':{'op':'click', 'id':nav['id']}}
    return {'text': f'Saved draft {sid} · {steps}. Open Pipeline sequences to review Start sequence for this draft.',
            'context':ctx}


def answer(store, message, context, snapshot, history, request_id):
    ctx = dict(context)
    pending = ctx.get('sequence_builder')
    building = isinstance(pending, dict) and isinstance(pending.get('request'), str) and (
        pending.get('await') in ('steps', 'samples', 'save', 'setup') and
        isinstance(pending.get('steps'), list) and all(isinstance(t, str) and t in sequences.TOOLS for t in pending['steps']) and
        all(isinstance(pending.get(key, []), list) and len(pending.get(key, [])) <= 500 and
            all(isinstance(v, str) for v in pending[key]) for key in ('samples','pending','options') if key in pending) and
        isinstance(pending.get('samples'), list))
    last = ctx.get('last_sequence')
    if history:
        if last and ctx.get('sequence_start_goal') == message:
            return _start(store, last, ctx, snapshot, history)
        return None
    words = ' '.join(message.strip().casefold().split())
    # A topic break discards the unanswered question while retaining the actual
    # records that Lucy can refer back to. A later "yes" cannot approve an old goal.
    if TRANSITION.fullmatch(words):
        remembered = {k: v for k, v in ctx.items() if k in
                      ('sample', 'last_selection', 'last_run', 'last_sequence', 'last_cleanup', 'source', 'root')}
        return {'text': 'What would you like to work on next?', 'context': remembered,
                **({'cancel_run_review': True} if ctx.get('run_management') else {})}
    topic = words.strip(' .!?').split()
    named_topic = len(topic) == 2 and topic[0] == 'pipeline' and topic[1] in SEQUENCE_SPELLINGS
    instruction = REQUEST_PREFIX.sub('', words, count=1)
    launch = LAUNCH.fullmatch(instruction)
    if launch and (launch['id'] or not building):
        if launch['it'] and (ctx.get('last_subject') != 'sequence' or not isinstance(last, str)):
            return None
        if launch['id'] or isinstance(last, str):
            ctx.pop('sequence_builder', None)
            ctx['sequence_start_goal'] = message
            return _start(store, launch['id'] or last, ctx, snapshot, [])
        if launch['ref']:
            return {'text': 'Which saved sequence should I start? Give its sequence ID.', 'context': ctx}
    create = (CREATE.match(instruction) and not (building and launch)) or (named_topic and not building)
    if not create and not building:
        return None
    if create and re.search(r'\b(?:plugin|software|from scratch|snakefile|dockerfile|new tool|source code)\b', message, re.I):
        return {'text':'Pipeline sequences use installed Bactologix pipelines. A new software pipeline requires an adapter and installation. Which installed steps would you like to combine?', 'context':ctx}
    if building and CANCEL.fullmatch(message.strip()):
        ctx.pop('sequence_builder', None)
        return {'text':'Cancelled the unfinished sequence request.', 'context':ctx}
    if not create and GENERAL.match(message.strip()):
        return None
    state = {} if create else dict(pending)
    if create:
        state.update(request=request_id, steps=[], samples=[], pilot=True)
        ctx.pop('sequence_start_goal', None)
    ctx['sequence_builder'] = state
    def say(text):
        return {'text': text, 'context': ctx}
    if named_topic or (building and launch):
        if launch:
            state['start'] = True
        if state.get('options'):
            choices = '\n'.join(f'{i}. {name}' for i, name in enumerate(state['options'], 1))
            return say('Which sample did you mean?\n' + choices)
        # Redisplay the current step without interpreting the topic as a sample
        # name, a new set of stages, or an answer to the save prompt.
        message = ''
    if not create and state.get('await') == 'save' and YES.fullmatch(message.strip()):
        sample_ids, steps = state.get('samples'), state.get('steps')
        if not isinstance(sample_ids, list) or not isinstance(steps, list) or not isinstance(state.get('request'), str):
            ctx.pop('sequence_builder')
            return say('Start a new sequence request so I can review the current inputs.')
        signature = hashlib.sha256(json.dumps([sample_ids, steps, state.get('pilot')], sort_keys=True).encode()).hexdigest()
        try:
            plan = sequences.save_inputs(store, [{'sample': entry} for entry in sample_ids], steps,
                                        state.get('pilot') is True, receipt=(state['request'], signature))
        except ValueError as exc:
            return say(str(exc))
        ctx.pop('sequence_builder', None)
        sid = plan['id']
        ctx.update(last_sequence=sid, last_subject='sequence')
        if state.get('start') or START.search(message):
            ctx['sequence_start_goal'] = message
            return _start(store, sid, ctx, snapshot, [])
        return say(f'Saved sequence draft {sid} for {", ".join(sample_ids)}. You can open it in Pipeline sequences or say “run this sequence”.')
    if re.search(r"\b(?:don['’]?t|do not|without|never|no) (?:run(?:ning)?|start(?:ing)?|launch(?:ing)?)\b", message, re.I):
        state['start'] = False
    elif START.search(message) or (create and re.match(r'^(?:run|start)\b', instruction)):
        state['start'] = True
    if re.search(r'\b(?:no pilot|without (?:a )?pilot|all (?:at once|without review))\b', message, re.I):
        state['pilot'] = False
    sample_boundary = r'\b(?:for|on|add|include|(?:with|using) (?:the )?(?:samples|isolates))\b'
    stage_words = re.split(sample_boundary, message, maxsplit=1, flags=re.I)[0]
    trailing_steps = re.search(r'\b(?:using|with|through)\s+((?:hybas|basis|genescope|micpscope)\b.*)', message, re.I)
    if not STAGE.search(stage_words) and trailing_steps:
        stage_words = re.split(sample_boundary, trailing_steps[1], maxsplit=1, flags=re.I)[0]
    stages = _stages(stage_words)
    if stages:
        # Additional named stages must not disappear when only some are installed.
        trail = re.sub(r'\b(?:and |then )*(?:run|start|launch) it.*$', '', stage_words, flags=re.I)
        instructions = trail[STAGE.search(trail).start():] if STAGE.search(trail) else ''
        residue = STAGE.sub('', instructions)
        residue = re.sub(r'\b(?:and|then|followed by|first|next|finally)\b|[\s.,;:>→+-]', '', residue, flags=re.I)
        if residue:
            return say('I could not map every requested stage. List the pipeline names in order: HybAs, BaSIS or GeneScope.')
        if len(stages) != len(set(stages)) or ('hybas' in stages and stages[0] != 'hybas'):
            return say('Choose distinct pipeline steps in order. Put HybAs first when it supplies the assembly.')
        state['steps'] = stages
    names = sorted(s['id'] for s in store.all('samples'))
    proposed = state.get('pending', [])
    options = state.get('options', [])
    if options and not create and not stages:
        index = _position(message, len(options))
        matching = _isolate_matches(options, message, False) if index is None else []
        if index and 1 <= index <= len(options):
            selected = options[index - 1]
        elif len(matching) == 1:
            selected = matching[0]
        else:
            return say('Choose one of the displayed sample numbers or its exact ID.')
        if selected not in names:
            state.pop('options', None)
            return say(f'{selected} is no longer registered. Which sample should replace it?')
        state['samples'] = list(dict.fromkeys([*state['samples'], selected]))
        state.pop('options', None)
    else:
        selection = _sample_input(message, state.get('await') == 'samples' and not stages)
        if selection:
            if re.fullmatch(r'all(?: (?:registered )?(?:samples|isolates))?', selection, re.I):
                if len(names) > 500:
                    return say('The native sequence builder accepts up to 500 samples. Which registered IDs should I include?')
                proposed = names
            elif selection.casefold() in {'this isolate', 'this sample', 'it', 'the selected sample', 'the selected isolate'}:
                proposed = [ctx['sample']] if ctx.get('sample') in names else []
                if not proposed:
                    return say('Which registered sample ID should I use?')
            else:
                proposed = [token.strip(' "\'\t') for token in SPLIT.split(selection) if token.strip()]
    for i, token in enumerate(proposed):
        matches = _isolate_matches(names, token, False)
        if len(matches) != 1:
            state['await'] = 'samples'
            state['pending'] = proposed[i + 1:]
            state['options'] = matches
            if matches:
                return say(f'Which sample did you mean by “{token}”?\n' + '\n'.join(f'{n}. {v}' for n,v in enumerate(matches,1)))
            state['pending'] = []
            return say(f'I could not match “{token}” in the sample register. Which registered sample IDs should I add?')
        if matches[0] not in state['samples']:
            state['samples'].append(matches[0])
    state.pop('pending', None)
    if not state['steps']:
        state['await'] = 'steps'
        return say('Which pipelines should run, and in what order? The sequence builder supports HybAs, BaSIS and GeneScope.')
    if not state['samples']:
        state['await'] = 'samples'
        return say('Which registered samples should I add to this sequence? Give their IDs separated by commas, or say “all registered samples”.')
    missing = []
    for tool in state['steps']:
        active = store.get('settings','active-'+tool)
        installation = store.get('installs',active,{}) if active else {}
        if not installation.get('ready'):
            missing.append(sequences.TOOLS[tool])
    if missing:
        state['await'] = 'setup'
        return say(f'Set up {", ".join(missing)} in Pipelines & databases before saving this sequence. '
                   'Your steps and samples are selected. Say “review sequence” after setup.')
    state['await'] = 'save'
    steps = ' → '.join(sequences.TOOLS[t] for t in state['steps'])
    sample_ids = ', '.join(state['samples'])
    pilot = f' {state["samples"][0]} runs first, then the sequence pauses for review.' if len(state['samples']) > 1 and state['pilot'] else ''
    return say(f'{steps} for {sample_ids}, using the installed pipeline defaults.{pilot} Save this sequence draft?' +
               (' You can confirm Start sequence after it is saved.' if state.get('start') else ''))
