"""Route workspace requests to a grounded proposal. The browser owns every UI action."""
import re

from . import lucy_answers, lucy_dialogue


# Native control metadata is read from the same surface that will verify the proposal.
CHOICES = re.compile(r'\b(?:isolate|sample|assembl(?:y|ies)|output|number|option|entry|first|second|third|fourth|fifth|one|those|them|previous|selected)\b', re.I)
NAVIGATE = re.compile(r"^(?:(?:lucy|please|hey)[, ]+|(?:can|could|would|will) you )*(?:open|click|press|navigate|go to|take me to|turn on|turn off|enable|disable|toggle|change|edit|fill|switch to|visit|search for)\b", re.I)
FRESH = re.compile(r"^(?:please |actually[, ]+|instead[, ]+|now |could you |can you )*(?:open|go|click|press|navigate|create|launch|delete|archive|run|show|list|start|pause|resume|refresh|check|set|enable|disable|toggle|change|switch|what|how|why|where|who)\b", re.I)
EXPLANATION = re.compile(r"^(?:please |can you |could you )*(?:tell me how|explain|describe|how (?:do i|can i|would|does)|what if|what happens|why|suppose|imagine|is it possible to)\b", re.I)
CANCEL = re.compile(r"^(?:(?:please|lucy)[, ]+)*(?:cancel(?: that| it)?|stop|never ?mind|forget it|no thanks)[.! ]*$", re.I)


def dedicated(message, ctx, *, intent=None):
    """Keep known draft flows and their live records ahead of generic control planning."""
    if intent is None:
        intent = lucy_dialogue._intent(message, ctx, lucy_dialogue.PATH.search(message), classify=False)
    if ctx.get('planning') and (intent == 'plan_settings' or (
            intent == 'select' and not re.search(r'\b(?:page|tab|button|field|menu)\b', message, re.I)
            and (lucy_dialogue._read_mode(message) or re.search(r'\b(?:cores?|threads?|ram|memory|[gm]i?b)\b', message, re.I)))):
        return True
    if NAVIGATE.match(message):
        return False
    if intent in {'recall', 'confirm', 'plan', 'plan_settings'}:
        return True
    if intent == 'draft':
        return bool(re.search(r'\b(?:draft|assembly|hybas|basis)\b|\b(?:creat[e]?|make|prepare|save|new|set up)\s+(?:(?:me |a |an |the |another |fresh |new )+)?run\b', message, re.I))
    if intent == 'status':
        if re.search(r'\b(?:headroom|footprint|horsepower|guanine|cytosine|antibiotic resistance|pathogenicity predictor)\b', message, re.I):
            return False
        return bool(ctx.get('last_run') or re.search(r'\b(?:last|my|you|we|saved)\b', message, re.I)) and not re.search(r'\brun-[\w.-]+', message, re.I)
    if intent == 'outputs':
        return bool(re.search(r'\b(?:hybas|basis|saved|eligible|assembl(?:y|ies))\b', message, re.I))
    if intent == 'list':
        return bool(re.search(r'\b(?:isolates?|samples?)\b', message, re.I))
    if intent == 'scan':
        return bool(lucy_dialogue.PATH.search(message) or re.search(r'\b(?:isolates?|samples?|input folder|folder)\b', message, re.I) or ctx.get('await') == 'root')
    if intent == 'question':
        if any(re.search(pattern, message, re.I) for _, pattern in lucy_answers.GUIDE_TERMS):
            return True
        if lucy_answers.FOLLOWUP.fullmatch(message) and ctx.get('last_question'):
            return True
        if EXPLANATION.match(message) and re.search(r'\b(?:draft|platform|read mode|aware|kraken|medaka|polish|swap|assembly)\b', message, re.I):
            return True
        return bool(re.search(r'\b(?:read (?:type|mode)s?|my (?:last |saved |selected )?(?:draft|isolate)|selected (?:sample|isolate)|planned draft)\b', message, re.I))
    if intent == 'cancel':
        return bool(ctx.get('await') or ctx.get('draft'))
    if intent != 'select':
        return False
    if re.search(r'\b(?:tab|button|menu|sidebar|page|screen|field|setting)\b', message, re.I):
        return False
    if ctx.get('await') == 'mode' or ctx.get('planning'):
        if lucy_dialogue._read_mode(message) or re.search(r'\b(?:cores?|ram|threads?|gib|mib|gb|mb)\b', message, re.I):
            return True
    if CHOICES.search(message) or lucy_dialogue.NUMBER.search(message) or re.fullmatch(r'\d+|(?:isolate|sample)[\w.-]+', message, re.I):
        return True
    q = re.sub(r'^(?:select|choose|pick|use|the)\s+', '', message.strip(' .?!').casefold())
    return bool(q and any(isinstance(v, str) and q in v.casefold() for v in ctx.get('choices', [])))


def _snapshot(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('controls'), list):
        raise ValueError('The workspace view is unavailable. Reopen Lucy and try again.')
    controls = []
    native_kinds = {'button':'button', 'disclosure':'button', 'tab':'nav', 'link':'button', 'select':'select',
                    'checkbox':'checkbox', 'radio':'checkbox', 'read':'read', 'nav':'nav'}
    for item in raw['controls']:
        if not isinstance(item, dict):
            continue
        native = item.get('kind')
        if not isinstance(native, str):
            continue
        scope = item.get('target') or item.get('scope') or ''
        controls.append({**item, 'native_kind': native,
                         'kind': 'nav' if item.get('nav') else native_kinds.get(native, 'field'),
                         'scope': scope if isinstance(scope, str) else '',
                         **({'value': ''} if item.get('manual') else {})})
    location = raw.get('location') or raw.get('page') or ''
    return {'page': location, 'location': location, 'text': raw.get('text', ''),
            'page_id': raw.get('page_id', ''), 'dialog_kind': raw.get('dialog_kind', ''),
            'surface': raw.get('surface', ''), 'controls': controls}


def _checked_control(step, controls):
    op = step.get('op')
    matches = [c for c in controls if c.get('id') == step.get('id') and isinstance(c.get('id'), str)]
    if len(matches) != 1:
        return None
    target = matches[0]
    if target.get('manual'):
        return None
    if op == 'read':
        return target
    if target.get('disabled') or target.get('busy'):
        return None
    if op == 'click' and target['kind'] in {'nav', 'button'}:
        return target
    if op != 'set' or target.get('readonly'):
        return None
    value = step.get('value')
    if target['kind'] == 'checkbox':
        return target if type(value) is bool and (target['native_kind'] != 'radio' or value) else None
    if not isinstance(value, str):
        return None
    if target['kind'] == 'field':
        return target if len(value) <= 2000 else None
    if target['kind'] == 'select':
        allowed = [o['value'] if isinstance(o, dict) else o for o in target.get('options', [])
                   if isinstance(o, str) or isinstance(o, dict) and not o.get('disabled') and 'value' in o]
        return target if value in allowed else None
    return None


def _reading(target):
    value = target.get('value')
    return f"{target['label']}: {value}" if value is not None else str(target.get('description') or target['label'])


def visible_read(message, raw):
    """Reuse the same visible labels and manual field exclusions as Basic."""
    from .lucy_control_planner import next_step
    if not isinstance(raw, dict) or not isinstance(raw.get('controls'), list):
        return None
    snapshot = _snapshot(raw)
    step = next_step(message, snapshot, local_only=True) or {}
    if step.get('op') == 'answer':
        return step.get('text')
    if step.get('op') == 'read':
        target = _checked_control(step, snapshot['controls'])
        if target:
            return _reading(target)
    return None


def route(message, context, raw, history):
    from . import isolate_assistant, lucy_catalog
    from .lucy_control_planner import _may_route_capability, next_step
    if not isinstance(history, list) or not all(isinstance(item, dict) and isinstance(item.get('outcome'), str) for item in history):
        raise ValueError('The last workspace step has no observed outcome. Send a fresh request.')
    ctx = dict(context)
    pending = ctx.pop('workspace_question', None)
    def answer(text, **extra):
        return {'text': text, 'context': ctx, **extra}
    if pending and CANCEL.fullmatch(message):
        return answer('I’ve cleared that workspace request.')
    if len(history) >= 12:
        return answer('I stopped after 12 workspace steps. The last observed result was ' + history[-1]['outcome'][:500])
    if any(item.get('ok') is False for item in history):
        return answer('The workspace stopped the request. ' + history[-1]['outcome'][:500])
    snapshot = _snapshot(raw)
    visible_run = raw.get('run_id') if not raw.get('dialog_kind') and not raw.get('cleanup_plan_id') else None
    has_saved_run = ctx.get('last_run') or isinstance(visible_run, str) and re.fullmatch(r'run-[a-f0-9]{4,12}', visible_run)
    snapshot['conversation'] = {'has_draft': bool(has_saved_run or ctx.get('planning')),
                                'draft_is_saved': bool(has_saved_run and not ctx.get('planning')),
                                'previous_lookup': ctx.get('last_lookup') if ctx.get('last_lookup') in ('registered_samples', 'hybas_results', 'saved_runs') else None}
    if not history and not pending and re.fullmatch(
            r'(?:hi|hello|hey)(?: lucy)?|help|what can you do|thanks|thank you', message.strip(' .!?'), re.I):
        page = snapshot['location'] or 'this workspace'
        return answer(f'I can help you use {page}, read the controls on screen, or save a run draft. What would you like to do?')
    names = {token.strip().casefold() for row in snapshot['controls']
             for token in (row.get('label'), row.get('scope')) if isinstance(token, str) and token.strip()}
    from .lucy_sample_form import sample_form_step
    goal = message
    clarification = None
    intent = lucy_dialogue._intent(message, ctx, lucy_dialogue.PATH.search(message), classify=False)
    # A still-visible registration dialog may belong to an earlier turn.
    # An answer to Lucy's open draft/selection question belongs to that conversation.
    pending_selection = ctx.get('await') in {'isolate', 'source', 'mode', 'root'} or ctx.get('planning')
    active_answer = pending_selection and dedicated(message, ctx, intent=intent)
    step = None if not history and active_answer else sample_form_step(message, snapshot, history)
    if step is None:
        # An independent, recognized goal supersedes an earlier "Which row?".
        # A literal row label or field value remains an answer to the question.
        fresh = (FRESH.match(message) or intent in {'plan', 'plan_settings', 'draft'}) and message.strip().casefold() not in names
        edit = re.match(r'^(?:please |can you |could you )?(?:set|change|fill(?: in)?) (.+?) (?:to|with|as) .+', message, re.I | re.S)
        field_edit = edit and edit[1].removeprefix('the ').casefold() in names
        if not history and not field_edit and (not pending or fresh) and dedicated(message, ctx, intent=intent):
            return None
        if isinstance(pending, dict) and (history or not fresh):
            goal = str(pending.get('goal') or message)[:2000]
            clarification = {'goal': goal, 'question': str(pending.get('question', ''))[:350],
                             'answer': str(pending.get('answer') or message)[:2000]}
            snapshot['clarification'] = clarification
        step = next_step(goal, snapshot, history=history)
    op = step.get('op') if isinstance(step, dict) else None
    if (op == 'capability' and not history and not clarification and _may_route_capability(message)
            and not EXPLANATION.match(message) and set(step) == {'op', 'name'}
            and isinstance(step.get('name'), str) and lucy_catalog.dispatchable(step['name'], snapshot['conversation'])):
        return {'capability': step['name']}
    if op == 'ask' and isinstance(step.get('text'), str) and step['text'].strip():
        ctx['workspace_question'] = {'goal': goal, 'question': step['text'][:350]}
        return answer(step['text'])
    if op == 'answer' and isinstance(step.get('text'), str) and step['text'].strip():
        return answer(step['text'])
    if op in ('click', 'set', 'read'):
        target = _checked_control(step, snapshot['controls'])
        if target is None:
            return answer('That control is unavailable or has changed. Choose the current control before continuing.')
        if op == 'read':
            return answer(_reading(target))
        if EXPLANATION.match(goal):
            return answer('The relevant control is ' + str(target['label']) + '.')
        if clarification:
            ctx['workspace_question'] = clarification
        return answer('', control={k: step[k] for k in (('op', 'id', 'value') if op == 'set' else ('op', 'id'))})
    if history:
        return answer('The last observed result was ' + history[-1]['outcome'][:500] +
                      '. I couldn’t identify another control for this request.')
    if step and step.get('reason') == 'model_unavailable':
        from . import lucy_provider
        lucy_provider.unresolved()
        if reason := lucy_provider.pause_reason():
            return answer(reason)
        settings = isolate_assistant.model_settings()
        detail = settings.unavailable_reason or f'Check that Ollama is running with {settings.model} installed.'
        return answer(f'I couldn’t interpret that wording with the local model. {detail} '
                      'You can also ask for a workspace action such as “list my isolates” or “open Runs”.')
    if pending and clarification:
        return answer('I couldn’t match that answer to the earlier request. Tell me the sample, run, or setting you mean.')
    page = snapshot['location']
    where = f' from {page}' if page else ''
    return answer(f'I couldn’t match that request to an available action{where}. '
                  'What would you like to find out or change?')
