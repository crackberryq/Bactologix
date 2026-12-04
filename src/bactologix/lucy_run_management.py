"""Resolve one run and review a native visibility, cleanup, or email action in chat."""
import json
import re

from .lucy_dialogue import _isolate_matches, _position
from .runs import dry_run_current, run_status


PREFIX = r"(?:(?:ok(?:ay)?|now|please|lucy|then)[, ]+|(?:can|could|would|will) you |(?:i want|i need|i'd like) to )*"
COMMAND = re.compile(PREFIX + r'(?:(permanently )?(archive|unarchive|restore|delete|remove|discard)\s+(.+)|'
                     r'(?:email|e-mail|compose (?:an? )?email (?:with|for))\s+(?:(?:me|my|the|these|its|this|saved) )*'
                     r'(?:results?|reports?)(?:\s+(?:for|of|from)\s+(.+))?)', re.I)
RUN_ID = re.compile(r'(?<![\w.-])run-[\w-]+(?![\w.-])', re.I)
ACTIONS = {'archive', 'restore', 'delete', 'email'}
NAMES = {'archive':'archive', 'restore':'restore', 'delete':'permanently delete', 'email':'email results for'}
COMMAND_WORDS = re.compile(r'\b(?:and then|then|except|excluding|all|both|every|instead of|unless|if|without|never|do not)\b'
                           r'|\band (?:delete|remove|archive|unarchive|restore|email|run|send)\b|[;\n]', re.I)
REFERENCE = re.compile(r'(?:(?:a|an|one|saved|the|this|that|my|our|last|current|selected|previous|earlier)\s+)*(?:run|draft)|it|this one|that one', re.I)
SELECTED = re.compile(r'(?:this|that|last|selected|previous|earlier|current|it)\b', re.I)
CANCEL = re.compile(r'(?:no(?: thanks)?|cancel(?: it| that| deletion)?|stop|never ?mind|forget it)', re.I)
CONTINUE = re.compile(r'(?:continue(?: deletion)?|confirm (?:the )?deletion|permanently delete selected)', re.I)
RECEIPT = re.compile(r'(?:show(?: me)? |check |open |what (?:is|was) )?(?:the |that |my )?(?:cleanup|deletion)(?: (?:job|receipt|status|outcome))+(?: (?:status|again))?', re.I)
EXPLANATION = re.compile(r'(?:(?:how (?:do|can|would) (?:i|we|you)|what (?:happens?|would happen)(?: if (?:i|we|you))?|'
                         r'(?:can|could) you explain how to|tell me how to|explain how to) )'
                         r'(?:permanently )?(archive|unarchive|restore|delete|remove|email)\b.*', re.I)


def _command(message):
    match = COMMAND.fullmatch(message)
    if not match:
        return None
    permanent, verb, target, email_target = match.groups()
    if not verb:
        return 'email', email_target or 'this run'
    list_only = re.search(r'\s+from (?:my |the )?(?:current |saved )?(?:run )?list$', target)
    if list_only and verb in ('remove','archive'):
        action, target = 'archive', target[:list_only.start()]
    else:
        action = {'unarchive':'restore', 'remove':'remove', 'discard':'delete'}.get(verb, verb)
    if permanent and action != 'delete':
        return None
    if (not RUN_ID.search(target) and not re.search(r'\b(?:runs?|drafts?)\b', target)
            and not REFERENCE.fullmatch(target)):
        return None
    if verb == 'discard' and re.search(r'\b(?:edits?|changes|unfinished|unsaved)\b', target):
        return None
    return action, target


def _candidates(store, action, target, ctx, snapshot):
    """An explicit run ID, a conversation reference, or matching native run records."""
    runs = store.all('runs')
    archived = {r['id'] for r in store.all('run_visibility') if r.get('archived')}
    explicit = set(RUN_ID.findall(target))
    if explicit:
        return [r for r in runs if r['id'].casefold() in explicit]
    if REFERENCE.fullmatch(target) and SELECTED.search(target):
        current = ((ctx.get('last_run') or snapshot.get('run_id')) if re.search(r'\b(?:last|previous|earlier|that|it)\b', target)
                   else snapshot.get('run_id') or ctx.get('last_run'))
        if isinstance(current, str) and current:
            return [r for r in runs if r['id'] == current]
    if action in {'archive', 'restore'}:
        runs = [r for r in runs if (r['id'] in archived) == (action == 'restore')]
    if re.search(r'\bdraft\b', target):
        jobs = store.jobs()
        runs = [r for r in runs if run_status(r, jobs, dry_run_current(store, r)) in {'draft', 'checked'}]
    if REFERENCE.fullmatch(target):
        return runs
    qualifier = re.sub(r'^(?:(?:a|the|my|saved|archived|current) )*(?:run|draft)(?: (?:for|of|from|named|called))?\s+', '', target)
    names = sorted({r['sample']['id'] for r in runs})
    if qualifier in ('this isolate', 'this sample', 'that isolate', 'that sample'):
        matches = [ctx.get('sample')]
    else:
        matches = _isolate_matches(names, qualifier, False)
    return [r for r in runs if r['sample']['id'] in matches or r.get('label', '').casefold() == qualifier]


def _cleanup_context(store, plan_id):
    """Read target, gates and the root paths shown by Storage without loading every file entry."""
    if not isinstance(plan_id, str):
        return None
    with store.connect() as db:
        row = db.execute("""
            SELECT json_extract(body,'$.targets'), json_extract(body,'$.blocked'),
                   json_extract(body,'$.inventory_complete'), json_extract(body,'$.logical_bytes')
            FROM items WHERE kind='storage_cleanup_plans' AND id=?
        """, (plan_id,)).fetchone()
        if not row:
            return None
        paths = db.execute("""
            SELECT json_extract(inventory.value,'$.path') FROM items, json_each(items.body,'$.inventories') inventory
            WHERE items.kind='storage_cleanup_plans' AND items.id=?
        """, (plan_id,)).fetchall()
    return {'targets': json.loads(row[0]), 'blocked': json.loads(row[1]), 'complete': bool(row[2]),
            'bytes': row[3], 'paths': [item[0] for item in paths]}


def _cleanup_status(store, run_id, plan_id, job_id, context):
    job = store.job(job_id) if isinstance(job_id, str) else None
    target = [{'kind':'run', 'id':run_id}]
    receipt = store.get('storage_cleanup_receipts', job_id) if job else None
    plan = _cleanup_context(store, plan_id) if job and not receipt else None
    if (not job or job['kind'] != 'storage_cleanup' or job['payload'].get('plan_id') != plan_id
            or (receipt or plan or {}).get('targets') != target):
        return {'text': f'I couldn’t verify a cleanup job for {run_id}. Check Storage for its recorded outcome.', 'context':context}
    context['last_cleanup'] = {'id':run_id, 'plan_id':plan_id, 'job_id':job_id}
    if receipt:
        status = receipt['status']
        text = f'Cleanup receipt {job_id} for {run_id} reports {status}.'
        if status == 'completed' and not store.get('runs', run_id):
            text = f'{run_id} was permanently deleted. Cleanup receipt {job_id} confirms completion.'
        return {'text':text, 'context':context, 'receipt_id':job_id}
    return {'text': f'Cleanup job {job_id} for {run_id} is {job["status"]}. Ask “check cleanup status” for its recorded outcome.',
            'context':context}


def _review(store, action, rid, ctx, snapshot, history, continued):
    ctx.pop('run_management', None)
    def say(text, **extra):
        return {'text':text, 'context':ctx, **extra}
    # An observed commit always terminates this flow, even if the run no longer exists.
    observed = next((s for s in history if s.get('run_action') in ACTIONS), None)
    if observed:
        if observed.get('run_id') != rid or observed['run_action'] != action or observed.get('ok') is False:
            return say(f'I couldn’t verify that action for {rid}. Check its current state before trying again.')
        if action == 'delete':
            return _cleanup_status(store, rid, observed.get('plan_id'), observed.get('job_id'), ctx)
        if observed.get('receipt_id') == rid:
            if action == 'email':
                mode = observed.get('email_mode')
                if mode in ('outlook','eml'):
                    outcome = 'opened an Outlook draft' if mode == 'outlook' else 'prepared a downloadable .eml draft'
                    return say(f'Bactologix {outcome} for {rid} with Methods and the report ZIP. Choose recipients and send it in Outlook.',
                               run_id=rid)
            else:
                visibility = store.get('run_visibility', rid)
                if visibility and visibility.get('archived') is (action == 'archive') and store.get('runs', rid):
                    state = 'was archived' if action == 'archive' else 'was restored to Current runs'
                    return say(f'{rid} {state}. Its saved files and reports are retained.', run_id=rid)
        return say(f'I couldn’t verify the native response for {rid}. Check its current state before trying again.')
    run = store.get('runs', rid)
    if not run:
        return say(f'I couldn’t find saved run {rid} in this workspace.')
    if action in ('archive', 'restore'):
        archived = bool(store.get('run_visibility', rid, {}).get('archived'))
        if archived == (action == 'archive'):
            return say(f'{rid} is already in ' + ('Archived runs.' if archived else 'Current runs.'), run_id=rid)
    controls = snapshot.get('controls', [])
    rows = [r for r in controls if isinstance(r, dict) and r.get('run_id') == rid and r.get('run_action') == action]
    context = {'id':rid, 'action':action}
    ctx.update(sample=run['sample']['id'], last_run=rid)
    if action == 'delete' and (rows or snapshot.get('cleanup_plan_id')):
        plan_id = snapshot.get('cleanup_plan_id') or rows[0].get('plan_id')
        plan = _cleanup_context(store, plan_id)
        if not plan or plan['targets'] != [{'kind':'run', 'id':rid}]:
            return say('That cleanup preview belongs to a different selection or has expired. Ask to delete the run again.')
        blocked = plan['blocked']
        if blocked or not plan['complete']:
            return say(f'Bactologix blocked cleanup for {rid}. ' + (' '.join(blocked) or 'The file inventory is incomplete.'), run_id=rid)
        if rows and any(r.get('plan_id') != plan_id for r in rows):
            return say('The cleanup target changed. Ask to delete the run again.')
        context['plan_id'] = plan_id
        if not continued or not rows or rows[0].get('disabled'):
            ctx['run_management'] = context
            paths = '\n'.join(plan['paths']) or 'Only the listed run records would be removed.'
            labels = [r.get('label') for r in controls if r.get('acknowledgement') and r.get('kind') == 'checkbox']
            fields = [r.get('label') for r in controls if r.get('acknowledgement') and r.get('kind') == 'text']
            instructions = 'Review the paths, acknowledge the deletion, and type DELETE in the native preview.'
            if len(labels) == len(fields) == 1:
                instructions = (f'To enter your own acknowledgments here, send each line separately:\n'
                                f'check "{labels[0]}"\ntype "DELETE" into "{fields[0]}"')
            return say(f'Permanent deletion review for {rid} ({run["sample"]["id"]}), {plan["bytes"]:,} logical bytes. '
                       f'The selected run files and report editions will be deleted. Original sample inputs are retained.\n'
                       + paths + '\n' + instructions + '\nThen say “continue deletion” for final confirmation, or “cancel”.')
    if rows:
        if len(rows) != 1 or not isinstance(rows[0].get('id'), str) or rows[0].get('requires_confirmation') is not True:
            return say(f'I couldn’t verify a single review control for {rid}. Reopen its native review.')
        if rows[0].get('disabled') or rows[0].get('manual'):
            return say(f'The native {NAMES[action]} action is unavailable for {rid}. Check the run’s current state.', run_id=rid)
        ctx['run_management'] = context
        return say('', control={'op':'click', 'id':rows[0]['id']})
    if history or continued:
        return say(f'The native review for {rid} is no longer available. Ask again to open a fresh review.')
    ctx['run_management'] = context
    return say('', run_review={'id':rid, 'action':action})


def answer(store, message, context, snapshot=None, history=None):
    """Propose only the reviewed native action. The browser owns the mutation."""
    q = message.strip().casefold().strip(' .!?')
    ctx = dict(context)
    pending = ctx.pop('run_management', None)
    pending = pending if isinstance(pending, dict) and isinstance(pending.get('action'), str) and pending['action'] in ACTIONS else {}
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    history = history or []
    if not isinstance(history, list) or any(not isinstance(step, dict) for step in history):
        return None
    if pending and CANCEL.fullmatch(q):
        return {'text':'I cancelled the run review.', 'context':ctx, 'cancel_run_review':True}
    if RECEIPT.fullmatch(q):
        last = ctx.get('last_cleanup')
        if isinstance(last, dict) and isinstance(last.get('id'), str):
            return _cleanup_status(store, last['id'], last.get('plan_id'), last.get('job_id'), ctx)
        return {'text':'There is no cleanup job from this conversation to check.', 'context':ctx}
    explanation = EXPLANATION.fullmatch(q)
    if explanation:
        details = {'archive':'Archiving moves a run to Archived and keeps its files and reports.',
                   'restore':'Restoring moves an archived run back to Current runs.',
                   'delete':'Permanent deletion uses Storage to review the exact paths, dependencies and required acknowledgments.',
                   'email':'Bactologix can compose an Outlook draft with the Methods and native report ZIP. You choose recipients and send it.'}
        verb = {'unarchive':'restore', 'remove':'delete'}.get(explanation[1], explanation[1])
        return {'text':details[verb], 'context':ctx}
    command = _command(q)
    selected = None
    continued = False
    if history and pending:
        selected, action = pending.get('id'), pending['action']
        if any(s.get('run_id') != selected or s.get('run_action') not in ('review-' + action, action) for s in history):
            return {'text':'That native action belongs to a different run review. Ask again for the intended run.', 'context':ctx}
    elif history:
        return None
    elif pending.get('plan_id') and CONTINUE.fullmatch(q):
        continued = True
        if snapshot.get('cleanup_plan_id') != pending['plan_id']:
            return {'text':'That cleanup review changed or closed. Ask to delete the run again.', 'context':ctx}
        selected, action = pending['id'], pending['action']
    elif command:
        action, target = command
        if action == 'remove':
            return {'text':'Should I archive the run to remove it from Current runs, or permanently delete its saved files? '
                           'Say “archive” or “delete” followed by the run ID.', 'context':ctx}
        if action == 'delete' and 'draft' in target and ctx.get('planning') and not RUN_ID.search(target):
            return {'text':'Are you discarding the unsaved plan or permanently deleting a saved run? '
                           'Say “cancel” for this plan, or “delete” followed by its saved run ID.', 'context':ctx}
        if COMMAND_WORDS.search(target) or len(set(RUN_ID.findall(target))) > 1:
            return {'text':'Which single saved run should I review? Give one run ID and one action.', 'context':ctx}
        items = _candidates(store, action, target, ctx, snapshot)
        if len(items) == 1:
            selected = items[0]['id']
        elif not items:
            explicit = RUN_ID.search(target)
            text = (f'I couldn’t find {explicit[0]} in this workspace.' if explicit else
                    'I found no matching saved run. Give me its exact run ID.')
            return {'text':text, 'context':ctx}
        else:
            shown = items[:25]
            ctx['run_management'] = {'action':action, 'choices':[r['id'] for r in shown]}
            lines = [f'{i}. {r["id"]} · {r["sample"]["id"]} · {r["tool"]} · {r.get("label") or r["id"]}'
                     for i,r in enumerate(shown, 1)]
            if len(items) > len(shown):
                lines.append(f'Showing {len(shown)} of {len(items)}. Give the exact run ID to select another.')
            return {'text':f'Which run should I {NAMES[action]}?\n'+'\n'.join(lines), 'context':ctx}
    elif pending.get('choices'):
        choices = pending['choices']
        if not isinstance(choices, list) or not all(isinstance(item, str) for item in choices):
            return None
        pos = _position(q, len(choices))
        if pos is not None and 1 <= pos <= len(choices):
            selected = choices[pos-1]
        elif RUN_ID.fullmatch(q):
            selected = q
        elif pos is not None:
            return {'text':'Choose a number from the displayed list or give the exact run ID.', 'context':context}
        else:
            return None
        action = pending['action']
    else:
        return None
    if not isinstance(selected, str):
        return None
    return _review(store, action, selected, ctx, snapshot, history, continued)
