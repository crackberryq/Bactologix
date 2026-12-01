"""Drive guided assembly from the workspace register and the current native plan review."""
from dataclasses import dataclass
import hashlib
import json
import re
import secrets

from . import draft_edits, lucy_credentials, lucy_plan_review as review, lucy_plan_tools as tools
from .lucy_answers import MODES
from .lucy_sample_inventory import FOLLOW_LIST, registered_samples
from .store import Store


@dataclass
class Session:
    store: Store
    id: str
    context: dict
    dialogue: list


FIELDS = {'aware_mode': 'AWARE', 'polish_mode': 'Polishing'}
DRAFT_ACTIONS = ('save_assembly_draft', 'edit_assembly_draft')


def _choice(action, label, value=None):
    return {'id': action, 'label': label, **({} if value is None else {'value': value})}


def _record(session):
    return session.store.get(review.RECORD, session.id, {})


def _subject(session, record):
    """Use the actual reviewed step or the run ID returned by the native executor."""
    if record.get('status') == 'pending':
        steps = record.get('steps', [])
        if len(steps) != 1 or steps[0].get('action') not in DRAFT_ACTIONS:
            return None
        step = steps[0]
        args = step.get('args') or {}
        rid = args.get('run_id')
        sid = args.get('sample_id')
        if not sid and not rid:
            return None
    else:
        rid = session.context.get('last_run')
        sid = session.context.get('sample')
        step = None
        if not rid:
            return None
    if rid:
        run = session.store.get('runs', rid)
        if (not run or run.get('tool') != 'hybas' or not isinstance(run.get('sample'), dict) or
                not run['sample'].get('id') or (sid and run['sample']['id'] != sid) or
                session.store.get('run_visibility', rid, {}).get('archived') or
                not draft_edits.available(session.store, run, draft_edits.jobs_for(session.store, run))):
            return None
        sid = run['sample']['id']
    return sid, rid, step


def _fields(session, sid, rid, step):
    model = tools.planning_options(session.store, rid, sample=sid)
    rows = {row['name']: dict(row) for row in model['fields']}
    if step:
        for row in step.get('settings', []):
            if row['name'] in rows:
                rows[row['name']].update(value=row['after'], active=row['active'])
    return model, rows


def _values(name, row, read_mode):
    options = row['options']
    if name == 'polish_mode' and read_mode in ('illumina_only', 'pacbio_only', 'illumina_pacbio'):
        options = [v for v in options if v not in ('racon', 'medaka')]
    return options


def _view(session, record):
    status = record.get('status')
    subject = _subject(session, record)
    if status == 'executing' or (status == 'pending' and not subject):
        return 'Review plan', record.get('narration') or 'Review the current plan below.', []
    if not subject:
        install_id = session.store.get('settings', 'active-hybas')
        install = session.store.get('installs', install_id) if install_id else None
        if not install or not install.get('ready'):
            return 'Assembly', 'Select a ready HybAs installation under Pipelines to prepare an assembly.', []
        if session.context.get('guided_selecting'):
            ids = session.context.get('choices') or []
            if not isinstance(ids, list) or len(ids) > 50 or not all(isinstance(k, str) for k in ids):
                raise ValueError('Open Assembly again to refresh the sample list.')
            samples = [session.store.get('samples', key) for key in ids]
            actions = [_choice('sample', f"{i}. {s['id']} · {MODES.get(s.get('mode'), 'registered reads')}", s['id'])
                       for i, s in enumerate(samples, 1) if s]
            if not actions:
                return 'Choose an assembly sample', 'Register a sample in Samples, then refresh this list.', [_choice('assembly', 'Refresh samples')]
            return 'Choose an assembly sample', 'Select from the registered samples.', actions
        return 'Guided actions', 'Choose a workflow.', [_choice('assembly', 'Assembly')]
    sid, rid, step = subject
    try:
        model, rows = _fields(session, sid, rid, step)
    except (ValueError, OSError):
        return 'Assembly settings unavailable', 'The selected workflow settings could not be read.', []
    read_mode = model['read_mode']
    stage = session.context.get('guided_field')
    if stage in FIELDS and stage in rows and rows[stage]['available'] and rows[stage]['active']:
        row = rows[stage]
        options = _values(stage, row, read_mode)
        return (FIELDS[stage] + ' · ' + sid, 'Current setting: ' + str(row['value']),
                [_choice('setting', v.capitalize(), v) for v in options] + [_choice('back', 'Back to assembly')])
    actions = []
    for name, label in FIELDS.items():
        row = rows.get(name)
        if row and row['available'] and row['active'] and row['options']:
            actions.append(_choice('field', f"{label} · {row['value']}", name))
    actions.append(_choice('advice', 'Explain these settings'))
    if lucy_credentials.status()['saved']:
        actions.append(_choice('ask_gpt', 'Ask GPT · send settings and manual excerpts to OpenAI'))
    if rid and not step:
        actions.extend([_choice('launch', 'Review and run'), _choice('assembly', 'New assembly')])
    description = MODES.get(read_mode, 'Registered inputs') + ' · ' + (rid or 'Draft awaiting approval')
    return 'HybAs assembly · ' + sid, description, actions


def guided_view(session):
    record = _record(session)
    title, description, actions = _view(session, record)
    revision = hashlib.sha256(json.dumps(
        [session.id, record.get('id'), record.get('status'), title, description, actions],
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return dict(title=title, description=description, actions=actions, revision=revision)


def _proposal(session, raw, context):
    steps = tools.prepare(session.store, [raw])
    label = steps[0]['label']
    record = _record(session)
    history = review._settled_turns(record, review._turns({'turns': session.dialogue}))
    pending = dict(id=secrets.token_hex(16), status='pending', goal=label,
                   base_turns=history, review_turns=[], narration=label + '.', steps=steps, outcomes=[])
    session.store.put(review.RECORD, session.id, pending)
    return review._preview(pending, context)


def _reply(record, text, context):
    if record.get('status') == 'pending':
        reply = review._preview(record, context)
        return {**reply, 'text': text, 'plan_discussion': True}
    return {'text': text, 'context': context}


def guided_turn(session, action, value=None):
    """The conversation review lock guards the choice and its approval revision."""
    record = _record(session)
    _, _, actions = _view(session, record)
    if not any(a['id'] == action and a.get('value') == (value or None) for a in actions):
        raise ValueError('That choice has changed. Select an option shown now.')
    context = dict(session.context)
    if action == 'assembly':
        if record.get('status') in ('question', 'preparing'):
            record = {'status': 'cancelled', 'base_turns': record.get('base_turns', [])}
            session.store.put(review.RECORD, session.id, record)
        context.pop('guided_field', None)
        context.pop('sample', None)
        context.pop('last_run', None)
        listed = registered_samples(session.store, context, list_names=True, include_read_modes=True)
        context = dict(listed['context'], guided_selecting=True)
        return _reply(record, 'Which sample should I assemble?\n' + listed['text'], context)
    if action == 'sample':
        context.pop('guided_selecting', None)
        context.update(sample=value)
        return _proposal(session, {'action':'save_assembly_draft', 'args':{'sample_id':value}}, context)
    sid, rid, step = _subject(session, record)
    if action == 'field':
        context['guided_field'] = value
        return _reply(record, 'Choose the ' + FIELDS[value] + ' setting for ' + sid + '.', context)
    field = context.pop('guided_field', None)
    if action == 'back':
        return _reply(record, 'Assembly settings for ' + sid + '.', context)
    if action == 'setting':
        return _change(session, context, sid, rid, step, field, value)
    if action == 'launch':
        return _proposal(session, {'action':'run_checked', 'args':{'run_id':rid}}, context)
    from .lucy_assembly_advice import assembly_advice
    model, rows = _fields(session, sid, rid, step)
    advice = assembly_advice(read_mode=model['read_mode'], pipeline_version=model['commit'],
                             settings={k: r['value'] for k, r in rows.items()
                                       if r.get('available') and r.get('active')},
                             ask_gpt=action == 'ask_gpt')
    return _reply(record, advice['message'] + '\n' + str(advice['source']), context)


def _change(session, context, sid, rid, step, field, value):
    args = dict(step['args']) if step else {'run_id':rid}
    args['settings'] = {**args.get('settings', {}), field:value}
    return _proposal(session, {'action':'edit_assembly_draft' if rid else 'save_assembly_draft', 'args':args}, context)


def _inventory(session, text, record):
    if session.context.get('guided_selecting') or session.context.get('guided_field'):
        return None
    noun = r'(?:registered )?(?:samples|isolates)'
    count = re.fullmatch(
        rf'(?:please )?(?:how many {noun} (?:do (?:i|we) have|are (?:registered|there|in (?:this|the) workspace))'
        rf'|(?:count|number of) (?:my |our |the |all )?{noun}|(?:sample|isolate) count)', text)
    listed = re.fullmatch(rf'(?:please )?(?:list|show) (?:all )?(?:my |our |the )?{noun}', text)
    # An intervening conversation can point "them" at a different entity even when
    # the preceding tool left its sample lookup in the general context.
    previous = session.dialogue[-1] if session.dialogue else {}
    follow = (FOLLOW_LIST.fullmatch(text) and previous.get('role') == 'assistant' and
              hashlib.sha256(previous['content'].encode()).hexdigest() == session.context.get('inventory_reply'))
    if not (count or listed or follow):
        return None
    reply = registered_samples(session.store, session.context, list_names=bool(listed or follow),
                               include_read_modes=bool(listed or follow))
    if record.get('status') in ('pending', 'preparing', 'question'):
        # A side lookup must keep the pending operation and its numbered choices.
        reply = _reply(record, reply['text'], dict(session.context))
    reply['context']['inventory_reply'] = hashlib.sha256(reply['text'].encode()).hexdigest()
    reply['direct_action'] = 'list_samples'
    return reply


def guided_text(session, message, plan_id=None):
    """Recognize whole, unambiguous assembly commands. Other requests reach the normal planner."""
    text = ' '.join(message.lower().strip(' .!?').split())
    record = _record(session)
    if record.get('status') == 'executing' or (
            record.get('status') == 'pending' and plan_id != record.get('id')):
        return None
    if plan_id and plan_id != record.get('id'):
        return None
    inventory = _inventory(session, text, record)
    if inventory is not None:
        return inventory
    subject = _subject(session, record)
    if text in ('assembly', 'new assembly') and record.get('status') != 'pending':
        if any(a['id'] == 'assembly' for a in guided_view(session)['actions']):
            return guided_turn(session, 'assembly')
    if (not subject and session.context.get('guided_selecting') and record.get('status') != 'pending'
            and not (record.get('status') == 'question' and record.get('goal'))):
        choices = session.context.get('choices', [])
        ordinal = re.fullmatch(r'(?:number |#)?([1-9][0-9]{0,3})(?: in the list)?', text)
        if ordinal:
            index = int(ordinal[1]) - 1
            if index >= len(choices):
                return _reply(record, 'Choose a number from the displayed sample list.', dict(session.context))
            return guided_turn(session, 'sample', choices[index])
        matches = [key for key in choices if key.casefold() == text]
        if len(matches) == 1:
            return guided_turn(session, 'sample', matches[0])
    if not subject:
        return None
    sid, rid, step = subject
    match = re.fullmatch(r'(?:okay,? |ok,? )?(?:turn |set )?(?:aware(?: mode)? (?:to )?(off|auto|taxonomy|split|legacy)|'
                         r'(off) aware)(?: for this draft)?(?: and (?:keep the rest|leave everything else alone))?', text)
    if match:
        ctx = dict(session.context)
        ctx.pop('guided_field', None)
        return _change(session, ctx, sid, rid, step, 'aware_mode', match[1] or match[2])
    if text in ('save draft', 'save the draft', 'save this draft'):
        if step:
            return _reply(record, 'Approve the displayed plan to save this draft.', dict(session.context))
        return _reply(record, f'{rid} is already saved for {sid}.', dict(session.context))
    if text in ('run it', 'run the draft', 'review and run'):
        if step:
            return _reply(record, 'Approve the draft settings first, then choose Review and run.', dict(session.context))
        return guided_turn(session, 'launch')
    if text in ('explain these settings', 'why these settings') and any(
            a['id'] == 'advice' for a in guided_view(session)['actions']):
        return guided_turn(session, 'advice')
    return None


def handle(store, payload, cid):
    """Run under the same per-conversation lock as ordinary plan approval."""
    session = Session(store, cid, payload['context'], review._turns(payload))
    record = _record(session)
    choice = payload.get('guided')
    plan_id = payload.get('plan_id')
    if choice is not None:
        if not isinstance(choice, dict) or set(choice) - {'id', 'value', 'revision'}:
            raise ValueError('Choose an available Lucy action.')
        if payload.get('history'):
            raise ValueError('A browser observation cannot select a guided action.')
        view = guided_view(session)
        action, value = choice.get('id'), choice.get('value')
        if not isinstance(action, str) or (value is not None and not isinstance(value, str)):
            raise ValueError('Choose an available Lucy action.')
        first = (action == 'assembly' and choice.get('revision') is None and not plan_id
                 and record.get('status') not in ('executing', 'pending'))
        active = record.get('status') == 'pending'
        matches_review = plan_id == record.get('id') if active else plan_id is None
        if first and value is None and not view['actions']:
            reply = _reply(record, view['description'], session.context)
        elif not matches_review or (not first and choice.get('revision') != view['revision']):
            reply = _reply(record, 'The available choices changed. Use the current review.', session.context)
        else:
            reply = guided_turn(session, action, value)
    else:
        reply = None if payload.get('history') else guided_text(session, payload['message'], plan_id)
        if reply is None:
            reply = review._handle(store, payload, cid)
    session.context = reply['context']
    current = _record(session)
    if current.get('status') == 'pending' and 'plan_review' not in reply:
        reply['plan_review'] = review._preview(current, session.context)['plan_review']
        reply['plan_discussion'] = True
    reply['guided'] = guided_view(session)
    return reply
