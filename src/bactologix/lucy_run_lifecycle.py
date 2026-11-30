"""Resolve an explicit run command to a single saved draft and its native button."""
import re

from . import disk_stop, readiness
from .runs import current_draft_jobs, dry_run_current


_PREFIX = r'(?:(?:okay|ok|please|lucy|now|then|and|sure)[, ]+|(?:can|could|would) you )*'
_REF = r'(?:(?:the|this|that|my|our|last|saved|current) +)*(?:(?:draft |run )?run-[\w.-]+|draft|run)'
_ACTIONS = {
    'dry-run': rf'(?:validate|dry[- ]run)(?: +{_REF}| +it)?',
    'check-environments': rf'check +(?:the +)?(?:tool +)?(?:environments?|enviroments?|envs?)(?:(?: +for| +on) +{_REF})?',
    'run': rf'(?:run|start|launch|resume) +(?:{_REF}|it)',
    'start-checked-run': rf'(?:do (?:all (?:three|3)(?: steps)?|the full preflight chain)|validate(?: +{_REF})?[, ]+(?:then )?check (?:the )?environments?[, ]+(?:and |then )*run(?: it| +{_REF})?)',
    'chain-status': r'(?:show |check |what is )?(?:the |my )?(?:preflight|run chain|three[- ]step) (?:chain )?status',
}
_COMMANDS = {key: re.compile(_PREFIX + pattern + r'(?: +please)?[.!? ]*$', re.I)
             for key, pattern in _ACTIONS.items()}
_JOB_LABELS = {'dry-run': 'Validation', 'check-environments': 'Environment check', 'run': 'Execution'}


FIRST_STEP = re.compile(r'(?:just |only )?(?:the )?first(?: (?:step|one))?(?: only)?[.! ]*', re.I)


def action_for(message, context=None):
    offer = (context or {}).get('preflight_offer')
    if isinstance(offer, dict) and FIRST_STEP.fullmatch(message.strip()):
        return 'check-environments' if offer.get('first') == 'check-environments' else 'dry-run'
    return next((key for key, pattern in _COMMANDS.items() if pattern.fullmatch(message.strip())), None)


def _job_status(job, rid):
    label = _JOB_LABELS.get(job['payload'].get('action'), 'Workflow')
    status = job['status']
    verb = 'is ' if status in ('queued', 'running') else ''
    detail = f"{label} job {job['id']} for {rid} {verb}{status}."
    if job['status'] in ('failed', 'interrupted') and job.get('error'):
        detail += ' ' + str(job['error'])[:360]
    return detail


def answer(store, message, ctx, snapshot=None, history=None, *, run_id=None):
    """Inspect real gates and return a grounded UI proposal. Never submits jobs."""
    from . import run_preflight_chain
    from .run_revisions import signature
    action = action_for(message, ctx)
    offer = ctx.get('preflight_offer') if (action == 'start-checked-run' or FIRST_STEP.fullmatch(message.strip())) else None
    if not action:
        return None
    explicit = re.findall(r'\brun-[\w-]+\b', message, re.I)
    rid = run_id or (explicit[0] if len(explicit) == 1 else ctx.get('last_run'))
    context = {k: v for k, v in ctx.items() if k not in ('workspace_question', 'registration_goal')}
    def say(text, **extra):
        return {'text': text, 'context': context, **extra}
    if isinstance(offer, dict) and offer.get('id') != rid:
        return say('The selected run changed. Ask to run the current draft to review its checks again.')
    if not isinstance(rid, str) or not rid:
        return say('Which saved draft should I use? Give me its run ID.')
    run = store.get('runs', rid)
    if not run:
        return say(f'I couldn’t find saved draft {rid} in this workspace.')
    if action == 'chain-status':
        with store.connect() as db:
            row = db.execute("SELECT id FROM items WHERE kind='run_preflight_chains' AND json_extract(body,'$.run_id')=? ORDER BY rowid DESC LIMIT 1", (rid,)).fetchone()
        record = store.get('run_preflight_chains', row[0]) if row else None
        return say(run_preflight_chain.status(store, record) if record else f'There is no three-step chain recorded for {rid}.', run_id=rid)
    if isinstance(offer, dict) and offer.get('id') == rid and offer.get('signature') != signature(run):
        context.pop('preflight_offer', None)
        return say('The saved draft changed. Ask to run it again to review the current settings.', run_id=rid)
    if history is None:
        history = []
    if not isinstance(history, list) or not all(isinstance(step, dict) for step in history):
        return say('The workspace action history is unavailable. Check Jobs for this draft.')
    # Only the exact job returned by this single native workflow submission
    # can be evidence of its outcome. Never repeat the click after a receipt.
    submitted = next((step for step in history if step.get('run_action') in (*_JOB_LABELS,'start-checked-run')), None)
    if submitted:
        if submitted.get('run_action') == action and submitted.get('run_id') == rid:
            jid = submitted.get('job_id')
            job = store.job(jid) if isinstance(jid, str) else None
            if action == 'start-checked-run' and job and job['kind'] == 'workflow' and job['payload'].get('preflight_chain'):
                record = store.get('run_preflight_chains', job['payload']['preflight_chain'])
                if record and record['jobs'][0] == jid and record['run_id'] == rid:
                    context.pop('preflight_offer', None)
                    return say(run_preflight_chain.status(store, record), run_id=rid)
            if job and job['kind'] == 'workflow' and job['payload'].get('run_id') == rid and job['payload'].get('action') == action:
                return say(_job_status(job, rid), run_id=rid)
        return say(f'I couldn’t verify a matching job for {rid}. Check its Activity before trying again.', run_id=rid)
    if store.get('run_visibility', rid, {}).get('archived'):
        return say(f'{rid} is archived. Restore this draft in Runs before starting a job.', run_id=rid)
    related = current_draft_jobs(run, store.jobs())
    active = next((j for j in related if j['status'] in ('running', 'queued')), None)
    if active:
        record = store.get('run_preflight_chains', active['payload'].get('preflight_chain')) if active['payload'].get('preflight_chain') else None
        if record and record['run_id'] == rid:
            return say(run_preflight_chain.status(store, record), run_id=rid)
        return say(_job_status(active, rid), run_id=rid)
    if action in {'run','start-checked-run'} and run.get('completed'):
        return say(f'{rid} has already completed. Open its saved results to review the outcome.', run_id=rid)
    if action in {'run','start-checked-run'} and (run.get('identification', {}).get('state') == 'awaiting_review'
                            or run.get('aware', {}).get('state') in ('complete', 'continuation_ready')):
        return say(f'{rid} is at a review step. Open the saved draft to review its results and continuation options.', run_id=rid)
    stop = disk_stop.stop_reason(store)
    if stop:
        return say(f'Bactologix has blocked jobs for {rid}. {stop}', run_id=rid)
    if action in {'run', 'check-environments'} and not dry_run_current(store, run):
        extra = ''
        if action == 'run':
            context['preflight_offer'] = {'id':rid, 'signature':signature(run)}
            extra = ' Or say “do all three” to validate, check environments, then run if both checks pass.'
        return say(f'{rid} needs successful native validation before '
                   + ('checking environments.' if action == 'check-environments' else 'starting execution.')
                   + ' Say “validate run” for the first check.' + extra, run_id=rid)
    if action == 'run':
        receipt = store.get('run_environment_checks', rid, {})
        if receipt.get('status') != 'checked' or receipt.get('identity') != readiness.identity(store, run):
            context['preflight_offer'] = {'id':rid, 'signature':signature(run), 'first':'check-environments'}
            return say(f'{rid} passed native validation. Say “check environments” to check the cache, or “do all three” to validate, check environments and run in order.', run_id=rid)
        if any(readiness.environment_state(row) != 'Available' for row in receipt.get('rows', [])):
            return say(f'{rid} needs tool environments. Use Install environments, then check the cache again before running.', run_id=rid)
    # Navigate using a real workspace link, even when another run is open.
    # Each later step recaptures the surface, and each native job button is
    # independently bound to its own data-id by the browser.
    controls = snapshot.get('controls', []) if isinstance(snapshot, dict) else []
    rows = [row for row in controls if isinstance(row, dict) and isinstance(row.get('id'), str)
            and row.get('run_id') == rid]
    for operation in (action, 'more', 'open'):
        targets = [row for row in rows if row.get('run_action') == operation]
        if not targets:
            continue
        target = targets[0]
        if len(targets) > 1 and operation != 'open':
            return say(f'There are several matching controls for {rid}. Open its overview to review this action.', run_id=rid)
        if target.get('disabled'):
            panel = readiness.panel(store, run)
            reasons = [row['text'] for row in panel['rows'] if row.get('level') == 'error']
            if action == 'run' and panel['missing_environments']:
                reasons.append(f"{panel['missing_environments']} required environments need installation.")
            reason = ' '.join(reasons) or 'Open Run checks to review the current requirements.'
            return say(f'The {_JOB_LABELS.get(action, "checked run").lower()} action for {rid} is unavailable. {reason}', run_id=rid)
        if operation == action and target.get('requires_confirmation') is not True:
            return say(f'Open the saved draft {rid} to review and confirm this action.', run_id=rid)
        if operation == 'more' and target.get('expanded'):
            break
        if any(step.get('run_action') == operation and step.get('run_id') == rid for step in history):
            break
        return say('', control={'op': 'click', 'id': target['id']})
    if action == 'start-checked-run' and not history and not (snapshot or {}).get('dialog_kind'):
        context.update(last_run=rid, sample=run['sample']['id'])
        return say('', run_review={'id':rid, 'action':action})
    return say(f'Open the saved draft {rid} to see its current run checks.', run_id=rid)
