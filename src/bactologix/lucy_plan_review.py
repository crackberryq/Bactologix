"""Review a model's proposal and execute the exact approved revision in order."""
import fcntl
import hashlib
import json
import re
import secrets

from . import lucy_diagnostics, lucy_plan_model, lucy_plan_native, lucy_plan_tools, lucy_provider, lucy_workspace_commands
from .lucy_review_evidence import settings_evidence
from .lucy_tasks import plan_progress


RECORD = 'lucy_plan_reviews'
APPROVE = re.compile(r'(?:approved|approve(?: (?:the |this )?(?:plan|revision))?|yes(?: please)?|confirm(?: plan)?|go ahead|proceed)', re.I)
CANCEL = re.compile(r'(?:cancel(?: (?:the |this )?(?:plan|review))?|discard (?:the |this )?plan|no|never ?mind)', re.I)

DRAFT_ACTIONS = ('save_assembly_draft', 'edit_assembly_draft', 'save_downstream_draft')
DRAFT_STATUS_WORDS = frozenset("""
    a actually already an another any are been both change changed changes create created did do done draft drafts
    duplicated duplicate edit edited existing first forst had has have i is it just last made make many my
    new one ones only or original pending previous revise revised same save saved second separate still that
    the them there these this those two u update updated was we were you yet how
""".split())


def _asking_about_draft_write(message):
    words = re.findall(r"[\w'-]+", message.casefold())
    if not words or words[0] not in ('did', 'have', 'has', 'was', 'were', 'is', 'are', 'how'):
        return False
    # A question about whether a write happened is answerable from the review.
    # A qualifier, another target or an additional instruction belongs to the planner.
    tokens = set(words)
    if any(word not in DRAFT_STATUS_WORDS and not word.isdecimal() for word in tokens):
        return False
    action = tokens & {'save','saved','make','made','create','created','edit','edited','change','changed',
                       'update','updated','revise','revised','duplicate','duplicated'}
    target = tokens & {'draft', 'drafts', 'it', 'this', 'that', 'changes'}
    comparing_drafts = tokens & {'draft', 'drafts'} and tokens & {'new', 'same', 'separate'}
    if not target or not (action or comparing_drafts or ('do' in tokens and tokens & {'draft','drafts'})):
        return False
    if words[0] == 'how':
        return words[:2] == ['how', 'many'] and bool(tokens & {'u', 'you', 'we'})
    return bool(words[1:2] and words[1] in
                ('you', 'u', 'we', 'it', 'this', 'that', 'those', 'these', 'the', 'my', 'both'))


def _draft_write_status(record, draft_steps, ctx):
    if record['status'] == 'pending':
        creates = [s['args'].get('sample_id') or s['bindings']['sample_id'] for s in draft_steps
                   if s['action'] in ('save_assembly_draft', 'save_downstream_draft')]
        edits = [s['args']['run_id'] for s in draft_steps if s['action'] == 'edit_assembly_draft']
        lines = ['This plan is still awaiting approval. None of its draft changes have been saved.']
        if creates:
            count = 'one new draft' if len(creates) == 1 else f'{len(creates)} new drafts'
            lines.append(f'It proposes {count} for {", ".join(creates)} with the current settings.')
        if edits:
            lines.append('It proposes an update to the existing ' + ('draft ' if len(edits) == 1 else 'drafts ')
                         + ', '.join(edits) + '.')
        return {**_preview(record, ctx), 'text': ' '.join(lines), 'plan_discussion': True}
    writes = [outcome for step, outcome in zip(record['steps'], record.get('outcomes', ()))
              if step['action'] in DRAFT_ACTIONS]
    text = ' '.join(outcome['text'] for outcome in writes) or 'This plan recorded no completed draft saves or edits.'
    return _reply(text, ctx)


# A direct denial of authorship withdraws an outstanding review. Without one,
# invite a correction before interpreting a new workspace action.
DISPUTE = re.compile(
    r"^(?:(?:no|wait|hey|but|actually|dude|hold on)[\s,.!]+)*(?:"
    r"(?:i|we) (?:never|(?:did|have)(?: not|n't)) (?:really |actually )?"
    r"(?:say|said|ask|asked|request|requested|choose|chose|select|selected|authorize|approve)\b"
    r"|(?:(?:that|this)(?:'s| is| was) )?not what (?:i|we) (?:said|asked|requested|meant)\b"
    r"|you misunderstood (?:me|us)\b)", re.I)


def _reply(text, context, **extra):
    return {'text': text, 'context': context, **extra}


def _public_steps(steps):
    return [{key: step[key] for key in ('action', 'args', 'label', 'settings', 'read_mode') if key in step}
            for step in steps]


def _preview(record, context):
    acknowledgement = lucy_workspace_commands.deletion_acknowledgement(record['steps'])
    return _reply(record['narration'], context, plan_review={'id': record['id'],
                  'steps': [step['label'] for step in record['steps']], 'actions': _public_steps(record['steps']),
                  **({'acknowledgement': acknowledgement} if acknowledgement else {})},
                  **({'sources': record['sources']} if record.get('sources') else {}))


def _source(record):
    steps = record.get('steps', [])
    prior = {'request': record['goal'], 'steps': [{'action': step['action'], 'args': step['args']} for step in steps]}
    evidence = settings_evidence(steps)
    if evidence:
        prior['settings_evidence'] = evidence
    return prior


def _observed(record, context):
    lines, receipts = [], []
    ctx = dict(context)
    for index, outcome in enumerate(record['outcomes'], 1):
        lines.append(f"{index}. {outcome['text']}")
        receipts.append({'action': record['steps'][index - 1]['action'],
                         'status': outcome.get('status') or ('queued' if outcome.get('job_ids') else 'completed'),
                         'text': outcome['text']})
        if outcome.get('created_draft'):
            receipts[-1]['created_draft'] = outcome['created_draft']
        ctx.update(outcome.get('context') or {})
    if record.get('failure'):
        i = len(lines)
        lines.append(f"Step {i + 1} stopped ({record['steps'][i]['label']}). {record['failure']}")
        receipts.append({'action': record['steps'][i]['action'], 'status': 'failed', 'text': record['failure']})
        receipts.extend({'action': step['action'], 'status': 'skipped', 'text': 'Skipped after a failed step.'}
                        for step in record['steps'][i + 1:])
        if i + 1 < len(record['steps']):
            lines.append('The remaining steps were skipped.')
    if record.get('recommendation'):
        lines.append('Proposed workflow\n' + record['recommendation'])
    if record.get('select_after_listing'):
        lines.append('To choose a build, say “delete build” followed by its ID or number in this list.')
    return _reply('\n'.join(lines), ctx, plan_outcomes=receipts, result_plan_id=record['id'])


def _waiting(record, ctx):
    reply = _preview(record, ctx)
    reply['text'] = ('Lucy sent this approved control to the browser and is waiting for its observation. '
                     'Check the workspace if you reopened the chat. Cancel this review to close it without sending the control again.')
    return reply


def _check_history(record, history):
    native = record.get('native', {})
    verified = native.get('history', [])
    if not isinstance(history, list) or len(history) > len(verified) + 1:
        raise ValueError('This browser history does not match the approved control.')
    for row, previous in zip(history, verified):
        if (not lucy_plan_native.matches(row, previous, record['id'])
                or row['outcome'] != previous['outcome'] or row.get('ok', True) is not previous['ok']):
            raise ValueError('This browser observation differs from its recorded receipt.')
    if len(history) <= len(verified):
        return
    current = history[-1]
    issued = native.get('issued')
    if (not lucy_plan_native.matches(current, issued, record['id'])
            or len(current['outcome']) > 500 or type(current.get('ok', True)) is not bool):
        raise ValueError('This browser observation does not match the control Lucy issued.')
    verified.append({**issued, 'from_page':native.get('from_page', ''), 'outcome':current['outcome'],
                     'ok':current.get('ok', True)})
    del native['issued']


def _native_step(store, cid, record, step, snapshot, ctx):
    native = record.setdefault('native', {'history': []})
    if native.get('issued'):
        return None, _waiting(record, ctx)
    result = lucy_plan_native.next_step(store, step, snapshot, native['history'])
    if result.get('done'):
        if result['status'] == 'failed':
            raise ValueError(result['text'])
        return {'text':result['text'], 'status':result['status']}, None
    control = result['control']
    native.update(issued=lucy_plan_native.issue(control, snapshot, record['id']),
                  from_page=snapshot.get('page_id', ''))
    # Persist before delivery. A disconnected browser may already have acted.
    # No retry, restart, or second approval may issue this control a second time.
    store.put(RECORD, cid, record)
    return None, _reply('', ctx, control=control, native_plan_id=record['id'])


def _execute(store, cid, record, ctx, snapshot):
    # This state is durable before the first effect. Every native write has a
    # per-revision, per-step receipt for the window before its outcome is saved.
    record['status'] = 'executing'
    store.put(RECORD, cid, record)
    for i in range(len(record['outcomes']), len(record['steps'])):
        plan_progress(f"Running approved step {i + 1} of {len(record['steps'])}.")
        try:
            step = record['steps'][i]
            lucy_diagnostics.event('tool_started', action=step['action'], plan_id=record['id'], step=i+1)
            if step['action'] == 'use_native_control':
                outcome, browser = _native_step(store, cid, record, step, snapshot, ctx)
                if browser is not None:
                    return browser
            else:
                outcome = lucy_plan_tools.execute(store, step,
                        request_id=f"lucy-{record['id']}-{i + 1}", prior=record['outcomes'])
        except (ValueError, OSError, RuntimeError) as exc:
            record.update(status='stopped', failure=str(exc)[:1200] or 'Bactologix could not verify the action.')
            break
        lucy_diagnostics.event('tool_receipt', action=step['action'], plan_id=record['id'], step=i+1,
                               status=outcome.get('status') or ('queued' if outcome.get('job_ids') else 'completed'),
                               job_ids=outcome.get('job_ids'), run_id=outcome.get('run_id'),
                               sequence_id=outcome.get('sequence_id'))
        record['outcomes'].append(outcome)
        store.put(RECORD, cid, record)
    else:
        record['status'] = 'done'
    if record['status'] == 'done' and record.get('proposal_scope'):
        evidence = [outcome['text'][:2400] for outcome in record['outcomes']]
        schema = lucy_plan_model._object({'proposal':{'type':'string','maxLength':1800}}, ['proposal'])
        prompt = ('In at most four short sentences, propose the next pipeline stages using these read receipts. '
                  'Compare the recorded values and explain relevant settings and their provenance. '
                  'Report discovery only locates reports. No gene contents were read; leave gene findings unknown. '
                  'Distinguish suggested stages from completed work. Do not claim any saves or launches.\n'
                  + json.dumps({'goal':record['goal'], 'receipts':evidence}))
        reply, error = lucy_plan_model._ask(prompt, 'summary', schema)
        if not error and isinstance(reply, dict) and isinstance(reply.get('proposal'), str):
            record['recommendation'] = reply['proposal']
    store.put(RECORD, cid, record)
    return _observed(record, ctx)


def _turns(payload):
    raw = payload.get('turns', [])
    if not isinstance(raw, list):
        raise ValueError('Lucy needs the recent chat turns as a list.')
    turns = []
    for row in raw[-24:]:
        if (isinstance(row, dict) and row.get('role') in ('user', 'assistant')
                and isinstance(row.get('content'), str)):
            turns.append({'role': row['role'], 'content': row['content'][:4000]})
    return turns


def _append(turns, role, content):
    return [*turns[-23:], {'role': role, 'content': content[:4000]}]


def _settled_turns(record, incoming):
    # Durable conversation before this proposal. Tentative assistant plans
    # never become verified history merely because the browser displayed them.
    turns = record.get('base_turns')
    if turns is None:
        # Classic/in-flight conversations from earlier builds only have browser
        # history. Remove turns beginning with the current tentative request.
        if record.get('status') in ('pending', 'preparing', 'question') and record.get('goal'):
            for i, turn in enumerate(incoming):
                if turn['role'] == 'user' and turn['content'] == record['goal']:
                    return incoming[:i]
            return []
        return [] if record.get('status') == 'cancelled' else incoming
    if record['status'] in ('done', 'stopped'):
        turns = _append(turns, 'user', record['goal'])
        return _append(turns, 'assistant', _observed(record, {})['text'])
    if record['status'] == 'question' and not record.get('goal'):
        return (turns + record.get('review_turns', []))[-24:]
    return turns


def _discussion_reply(record, ctx):
    response = _preview(record, ctx)
    discussion = record['discussion']
    response.update(text=discussion['text'], plan_discussion=True)
    if discussion.get('sources'):
        response['sources'] = discussion['sources']
    else:
        response.pop('sources', None)
    return response


def _proposal_scope(message, context):
    if not re.search(r'\b(?:propose|recommend|suggest|design|outline)\b.*?\b(?:pipeline|workflow|sequence)\b', message, re.I):
        return {}
    if re.search(r'\b(?:save|launch|queue|start)\b', message, re.I):
        return {}
    comparison = bool(re.search(r'compar|difference|differ|contrast', message, re.I))
    displayed = context.get('choices') or []
    pair = displayed[:2] if comparison and len(displayed) == 2 else []
    amr = bool(re.search(r'\bamr\b|antimicrobial resistance', message, re.I))
    if not (comparison or amr):
        return {}
    wording = re.sub(r'\bisolate\s+one\b', 'isolate1', message, flags=re.I)
    target = next((sid for sid in displayed if isinstance(sid, str) and
                   re.search(r'\bfor\s+' + re.escape(sid) + r'\b', wording, re.I)), None)
    return {'comparison': comparison, 'pair': pair, 'amr': amr, 'target': target}


def _missing_evidence(scope, steps):
    tools = lucy_plan_tools.catalogue()
    missing = []
    if any(tools.get(row.get('action'), {}).get('effect') != 'read' for row in steps):
        missing.append('A proposal allows lookups. Saving or launching needs a separate request.')
    measurements = {row['args']['sample_id']: set(row['args'].get('metrics', [])) for row in steps
                    if row.get('action') == 'read_assembly_metrics' and row.get('args', {}).get('sample_id')}
    samples = set(measurements)
    common = set.intersection(*measurements.values()) if measurements else set()
    def matches_target(row):
        sid = row.get('args', {}).get('sample_id')
        return bool(sid and (not scope.get('target') or sid == scope['target']))

    if scope['comparison'] and (len(samples) < 2 or not common or not set(scope['pair']).issubset(samples)):
        missing.append('Read comparable assembly measurements for both referenced samples'
                       + (' (' + ', '.join(scope['pair']) + ')' if scope['pair'] else '') + '.')
    if scope['amr'] and not any(row.get('action') == 'find_results' and
                                row.get('args', {}).get('tool') == 'basis' and matches_target(row)
                                for row in steps):
        missing.append('Look for saved BaSIS results for the requested isolate.')
    if not any(row.get('action') == 'inspect_assembly_settings' and matches_target(row) for row in steps):
        missing.append('Inspect effective assembly settings for the requested isolate.')
    return missing


def _repair_evidence(message, scope, context):
    """Let the model assign native reads to targets using a compact typed response."""
    model = lucy_plan_model
    ids = context.get('choices', [])[:100]
    if not ids or not all(isinstance(i, str) for i in ids):
        return []
    operations = ['read_assembly_metrics', 'inspect_assembly_settings', 'find_results']
    metric_names = lucy_plan_tools.catalogue()['read_assembly_metrics']['parameters']['properties']['metrics']['items']['enum']
    tasks = {}
    if scope['comparison']:
        tasks.update(compare_first='first sample in the comparison', compare_second='second sample in the comparison')
    tasks['settings'] = 'effective settings for the requested pipeline target'
    if scope['amr']:
        tasks['reports'] = 'existing BaSIS reports for the requested pipeline target'
    op = model._object({'action':{'type':'string','enum':operations + ['unsupported']},
                        'sample':{'type':'string','enum':ids}}, ['action','sample'])
    schema = model._object({'metric':{'type':'string','enum':metric_names},
                            **{key:op for key in tasks}}, ['metric', *tasks])
    prompt = ('Select the evidence read and sample ID for every requested outcome. '
              'Use read_assembly_metrics for comparing measured samples, inspect_assembly_settings for specs, '
              'find_results for existing reports. Prefer gc when comparing assemblies without a named metric. '
              'Return the requested JSON.\n' + json.dumps({'tasks':tasks,'displayed':ids,'request':message}))
    answer, error = model._ask(prompt, 'repair', schema)
    if error or not isinstance(answer, dict) or answer.get('metric') not in metric_names:
        return []
    steps = []
    for key in tasks:
        row = answer.get(key)
        if not isinstance(row, dict) or row.get('action') not in operations or row.get('sample') not in ids:
            return []
        action = row['action']
        args = {'sample_id':row['sample']}
        if action == 'read_assembly_metrics':
            args.update(metrics=[answer['metric']], registered_folder=True)
        if action == 'find_results':
            args.update(kind='reports', tool='basis')
        step = {'action':action, 'args':args}
        if step not in steps:
            steps.append(step)
    return steps


def _local_read(store, message, ctx, snapshot):
    """Reuse ordinary read handlers under the review lock, before inference."""
    from . import (lucy_catalog, lucy_connection, lucy_resource_status, lucy_result_queries,
                   lucy_run_lookup, lucy_sample_inventory, lucy_workspace)
    if store.channel != 'dev' or store.get('settings', lucy_connection.PREFERENCE) not in lucy_connection.LOCAL:
        return None
    if any(ctx.get(key) for key in ('guided_selecting', 'guided_field', 'run_management', 'await')):
        return None
    query = ' '.join(message.casefold().strip(' .!?').split())
    help_reply = lucy_catalog.chat(message, ctx)
    if help_reply is not None:
        return lucy_diagnostics.routed('catalogue', help_reply)
    # Do not let a partial match consume a compound request or a requested edit.
    if re.search(r'\b(?:then|also|and|change|edit|set|save|start|delete|remove|launch)\b|[;\n]', message, re.I):
        return None
    if re.fullmatch(r'(?:please )?(?:list|show) (?:all )?(?:my |our |the )?(?:registered )?(?:samples|isolates)', query):
        return lucy_diagnostics.routed('sample_inventory', lucy_sample_inventory.registered_samples(
            store, ctx, list_names=True, include_read_modes=True))
    inventory = lucy_sample_inventory.read_inventory(store, message, ctx)
    if inventory is not None:
        return lucy_diagnostics.routed('sample_inventory', inventory)
    capacity = lucy_resource_status.answer(store, message, ctx, snapshot)
    if capacity is not None:
        return lucy_diagnostics.routed('resource_status', capacity)
    runs = lucy_run_lookup.answer(store, message, ctx)
    if runs is not None:
        return lucy_diagnostics.routed('run_lookup', runs)
    # A bare request for a listing can be read directly. Questions about the
    # contents of a report still need their original evidence and context.
    if (re.fullmatch(r'(?:(?:please|show|list|check|any|all|my|the|saved|available|me|are|there|do|i|have) )*'
                     r'(?:reports?|results?)(?: ready)?', query)
            or (ctx.get(lucy_result_queries.STATE) and re.fullmatch(r'(?:number )?\d+', query))):
        return lucy_diagnostics.routed('result_queries', lucy_result_queries.answer(store, message, ctx, snapshot))
    text = lucy_workspace.visible_read(message, snapshot)
    if text:
        return lucy_diagnostics.routed('visible_read', {'text': text, 'context': ctx})
    return None


def _handle(store, payload, cid):
    message, ctx = payload['message'].strip(), payload['context']
    request = payload['request_id']
    target = payload.get('plan_id')
    if target is not None and (not isinstance(target, str) or not re.fullmatch('[0-9a-f]{32}', target)):
        return _reply('That plan reference is invalid. Ask Lucy to show a fresh plan.', ctx)
    record = store.get(RECORD, cid, {})
    status = record.get('status')
    base = _settled_turns(record, _turns(payload))
    q = message.strip().strip(' .!?')
    sig = hashlib.sha256(message.encode()).hexdigest()
    approval_words = APPROVE.fullmatch(q)
    expected_ack = lucy_workspace_commands.deletion_acknowledgement(record.get('steps', ()))
    typed_ack = lucy_workspace_commands.DELETE_ACK.fullmatch(message)
    if expected_ack and target and target == record.get('id') and status in ('pending', 'executing'):
        if (approval_words or typed_ack) and message != expected_ack:
            return dict(_preview(record, ctx), text=f'To confirm this exact build, enter {expected_ack}.', plan_discussion=True)
    approve = bool(approval_words and '?' not in message or target and expected_ack and message == expected_ack)
    cancel = CANCEL.fullmatch(q)
    if history := payload.get('history'):
        if not approve or not target or target != record.get('id') or not record.get('native'):
            raise ValueError('A browser observation requires its original approved plan and control.')
        _check_history(record, history)
    if message.casefold().strip(' .!?') == 'review plan status':
        if not target or target != record.get('id'):
            return _reply('There is no active review with that reference in this chat.', ctx)
        if status == 'pending':
            return _preview(record, ctx)
        if status in ('done', 'stopped'):
            return _observed(record, ctx)
        if status == 'executing':
            if record.get('native', {}).get('issued'):
                return _waiting(record, ctx)
            response = _preview(record, ctx)
            completed = len(record['outcomes'])
            response['text'] = (f'This approved plan paused after {completed} recorded steps. '
                                'Review the original steps below. Approve to resume using the existing receipts.')
            return response
        return _reply('This review has been closed.', ctx)
    if target and target != record.get('id'):
        return _reply('That plan has been replaced. Use the latest plan in this chat.', ctx)
    if status == 'cancelled' and (approval_words or cancel or target):
        if record.get('request') == request and sig == record.get('signature'):
            return _reply(record['text'], ctx)
        return _reply('That plan was cancelled. Tell me what you want to do and I’ll prepare a new plan for review.', ctx)
    # A yes/no answer to a model question is dialogue, never authorization
    # to run an as-yet undisplayed plan.
    answering_question = status == 'question' and not target and q.casefold() in ('yes', 'yes please', 'no')
    if (approve or cancel) and not answering_question:
        if not target:
            if cancel and status in ('question', 'preparing') and record.get('goal'):
                store.put(RECORD, cid, {'status': 'cancelled', 'base_turns': base})
                return _reply('Plan cancelled.', ctx)
            if status == 'pending':
                return dict(_preview(record, ctx), text='Review the current plan below, then approve or cancel it.', plan_discussion=True)
            if status == 'executing':
                return _reply('This plan has already been approved. Use Recover last review to check its progress.', ctx)
            return _reply('There is no plan awaiting approval. Tell me what you want to do and I’ll prepare one for review.', ctx)
        if status in ('done', 'stopped'):
            return _observed(record, ctx)
        if status == 'executing' and cancel:
            if record.get('native', {}).get('issued'):
                record.update(status='stopped', failure='Review closed while awaiting the browser observation. '
                              'Check the workspace for the outcome of the previously issued control.')
                store.put(RECORD, cid, record)
                return _observed(record, ctx)
            return _reply('Execution already began. Check Jobs or Runs for the recorded actions.', ctx)
        if status not in ('pending', 'executing'):
            return _reply('That revision is no longer awaiting approval. Ask for a fresh plan.', ctx)
        lucy_diagnostics.event('approval', decision='cancelled' if cancel else 'approved', plan_id=target)
        if cancel:
            store.put(RECORD, cid, {'status': 'cancelled', 'id': target, 'base_turns': base})
            return _reply('Plan cancelled.', ctx)
        return _execute(store, cid, record, ctx, payload.get('snapshot'))
    if status == 'executing':
        return _reply('An approved plan was interrupted. Use Approve on its original review to recover its recorded progress.', ctx)
    if status == 'pending' and record.get('discussion', {}).get('request') == request:
        if sig != record['discussion']['signature']:
            raise ValueError('A message ID was reused for different wording.')
        return _discussion_reply(record, ctx)
    if record.get('request') == request:
        if sig != record.get('signature'):
            raise ValueError('A message ID was reused for different wording.')
        if status == 'pending':
            return _preview(record, ctx)
        if status in ('done', 'stopped'):
            return _observed(record, ctx)
        if status == 'question':
            return _reply(record['text'], ctx, **({'sources': record['sources']} if record.get('sources') else {}))
    # A turn queued before a preview cannot revise it implicitly. The browser
    # captures the revision visible when the researcher pressed Send.
    if status == 'pending' and not target:
        return _reply('A new plan was shown after this message was composed. Send your correction on that plan.', ctx,
                      plan_review=_preview(record, ctx)['plan_review'])
    if not target and status not in ('pending', 'executing', 'preparing') and not payload.get('report_op'):
        answer = _local_read(store, message, ctx, payload.get('snapshot'))
        if answer is not None:
            return answer
    draft_steps = ([s for s in record.get('steps', ()) if s['action'] in DRAFT_ACTIONS]
                   if status in ('pending', 'done', 'stopped') else [])
    if draft_steps and _asking_about_draft_write(message):
        return _draft_write_status(record, draft_steps, ctx)
    if status == 'pending' and approval_words and not approve:
        return dict(_preview(record, ctx), text='This plan is awaiting your approval.', plan_discussion=True)
    if status == 'pending' and target == record['id'] and re.fullmatch(r'(?:step\s+)?[0-9]{1,5}', q, re.I):
        index = int(q.split()[-1])
        labels = [step['label'] for step in record['steps']]
        detail = f'Step {index} — {labels[index - 1]}' if 1 <= index <= len(labels) else f'This plan has {len(labels)} steps'
        return {**_preview(record, ctx), 'plan_discussion': True,
                'text': f'{detail.rstrip(".")}. Choose Approve plan to run the displayed plan, or Cancel plan.'}
    if DISPUTE.search(q.replace('’', "'")):
        if status == 'pending':
            text = 'I’ve withdrawn the proposed plan.'
            if any(row.get('source') == 'installed default' for step in record['steps'] for row in step.get('settings', [])):
                text += ' Some settings in that preview came from the installed defaults.'
            text += ' What would you like me to revisit?'
        else:
            text = 'Which detail did I misattribute? I’ll use your correction for the next request.'
            if status == 'question':
                base = record.get('base_turns', base)
        store.put(RECORD, cid, {'status': 'cancelled', 'id': target, 'base_turns': base,
                                'request': request, 'signature': sig, 'text': text})
        return _reply(text, ctx)
    prior = _source(record) if status in ('pending', 'question', 'preparing') and record.get('goal') else None
    review_turns = record.get('review_turns', []) if prior else []
    turns = (base + review_turns)[-24:]
    discussion = status == 'pending' and lucy_plan_model.discussion_intent(message, prior)
    direct = lucy_workspace_commands.direct_request(message)
    position = (direct or {}).get('select_build') or lucy_workspace_commands.followup_position(message, record)
    if position:
        choices = lucy_workspace_commands.displayed_builds(record)
        if position > len(choices):
            text = (f'The displayed list contains {len(choices)} builds. Choose a number in that list.'
                    if choices else 'List the GeneScope database builds first, then choose an ID or a number.')
            if status == 'pending':
                return dict(_preview(record, ctx), text=text, plan_discussion=True)
            return _reply(text, ctx)
        direct = {'action': 'delete_reference_build', 'args': {'build_id': choices[position - 1]}}
    draft = {'request': request, 'signature': sig, 'goal': message, 'status': 'preparing', 'outcomes': [],
             'base_turns': base, 'review_turns': _append(review_turns, 'user', message)}
    if prior:
        draft.update(goal=prior['request'], steps=record.get('steps', []))
    # A side question cannot change the plan. Keep its existing revision valid
    # across inference and restarts. For possible edits, revoke before inference.
    if not discussion:
        store.put(RECORD, cid, draft)

    def question(text, sources=None):
        draft.update(status='question', text=text, review_turns=_append(draft['review_turns'], 'assistant', text))
        if sources:
            draft['sources'] = sources
        store.put(RECORD, cid, draft)
        return _reply(text, ctx, **({'sources': sources} if sources else {}))

    if direct is None and not discussion:
        from .lucy_view_routes import requested_view
        native = requested_view(message, payload.get('snapshot'))
        if native:
            direct = {'action': 'use_native_control', 'args': {'catalog_id': 'ui:' + native}}
    planner_view = dict(payload.get('snapshot') or {}, draft_review_state=status if draft_steps else None)
    if direct is not None and not discussion:
        proposal = {'kind': 'plan', 'steps': [{'action': direct['action'], 'args': direct['args']}]}
        lucy_diagnostics.event('route', handler='workspace_command', action=direct['action'])
        if direct.get('select_after_listing'):
            draft['select_after_listing'] = True
    else:
        plan_progress('Asking the model to interpret your request.')
        proposal = lucy_plan_model.propose(store, message, ctx, planner_view, turns,
                                           actions=lucy_plan_tools.catalogue(), previous=prior)
    if proposal['kind'] in ('invalid', 'unavailable', 'unsupported'):
        lucy_provider.unresolved()
    if draft_steps and proposal['kind'] == 'draft_write_status':
        if not discussion:
            # A possible revision was staged before inference. This reply only
            # reads the prior review, so restore its exact approval and outcomes.
            store.put(RECORD, cid, record)
        return _draft_write_status(record, draft_steps, ctx)
    if status == 'pending' and (discussion or proposal.get('discussion')):
        if proposal['kind'] == 'plan':
            text = 'Your question left the pending plan unchanged. Which setting would you like me to explain?'
            sources = []
        else:
            text = proposal['text']
            sources = proposal.get('sources', [])
        record['discussion'] = {'request': request, 'signature': sig, 'text': text, 'sources': sources}
        record['review_turns'] = _append(draft['review_turns'], 'assistant', text)
        store.put(RECORD, cid, record)
        return _discussion_reply(record, ctx)
    if proposal['kind'] != 'plan':
        if proposal['kind'] in ('answer', 'chat', 'unsupported') and not prior:
            draft.pop('goal', None)
        return question(proposal['text'], proposal.get('sources'))
    scope = _proposal_scope(message, ctx)
    if scope:
        deficiencies = _missing_evidence(scope, proposal['steps'])
        if deficiencies:
            lucy_diagnostics.event('plan_repair', reason='missing evidence', deficiencies=deficiencies)
            repaired = _repair_evidence(message, scope, ctx)
            proposal = {'kind':'plan', 'steps':repaired}
            if _missing_evidence(scope, repaired):
                return question('I could not build a complete evidence lookup for that proposal. ' + ' '.join(deficiencies))
    try:
        steps = lucy_plan_tools.prepare(store, proposal['steps'], snapshot=payload.get('snapshot'))
    except ValueError as exc:
        lucy_diagnostics.event('plan_rejected', error=str(exc))
        lucy_provider.unresolved()
        return question(str(exc))
    if prior:
        effects = lucy_plan_tools.catalogue()
        if (all(effects[s['action']]['effect'] == 'read' for s in steps)
                and any(effects[s['action']]['effect'] != 'read' for s in prior['steps'])):
            # A fresh lookup replaces the pending write. It must not inherit
            # the previous goal or expose the superseded writes after approval.
            prior = None
            turns = base
            draft.update(goal=message, review_turns=_append([], 'user', message))
    plan_progress('Writing the plan for your review.')
    public_steps = _public_steps(steps)
    acknowledgement = lucy_workspace_commands.deletion_acknowledgement(steps)
    if acknowledgement:
        writes = [s for s in steps if lucy_plan_tools.catalogue()[s['action']]['effect'] != 'read']
        if len(writes) != 1:
            return question('Review one build deletion at a time. You can include read-only lookups in the same plan.')
    if direct is not None and not discussion:
        story = {'text': ' '.join(step['label'] for step in steps)}
    elif scope:
        draft['proposal_scope'] = scope
        # Labels come from the prepared operations. Report discovery establishes
        # availability only; gene findings require reading the report itself.
        story = {}
        story['text'] = ('First I can gather the evidence for your pipeline proposal. '
                         + ' '.join(step['label'] + '.' for step in steps)
                         + ' This review covers those lookups only. The pipeline recommendation is still pending.')
    else:
        story = lucy_plan_model.narrate(store, message, ctx, turns, steps=public_steps, previous=prior)
        if story['kind'] != 'preview':
            lucy_provider.unresolved()
            return question(story['text'])
    if acknowledgement:
        story['text'] += f' To approve removal of this build, enter {acknowledgement}.'
    draft.update(id=secrets.token_hex(16), status='pending', steps=steps, narration=story['text'])
    store.put(RECORD, cid, draft)
    if (direct and not prior and not payload.get('plan_mode') and len(steps) == 1
            and lucy_plan_tools.catalogue()[steps[0]['action']]['effect'] == 'read'):
        return _execute(store, cid, draft, ctx, payload.get('snapshot'))
    return _preview(draft, ctx)


def handle(store, payload):
    cid = payload.get('conversation_id')
    if not isinstance(cid, str) or not re.fullmatch('[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', cid):
        raise ValueError('Reopen Lucy to start a plan review for this chat.')
    directory = store.home / 'lucy-reviews'
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / (cid + '.lock')).open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _reply('Lucy is still working on the previous turn in this chat.', payload['context'], plan_recovery=True)
        if payload.get('workspace_guided') is True or 'guided' in payload:
            from . import lucy_native_guided
            return lucy_native_guided.handle(store, payload, cid)
        lucy_diagnostics.event('route', handler='review')
        return _handle(store, payload, cid)
