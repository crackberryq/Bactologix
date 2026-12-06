"""Read saved runs and retain the query across isolate disambiguation."""
import re
from collections import defaultdict

from .lucy_dialogue import _isolate_matches, _position
from .runs import dry_run_current, run_status


DRAFTS = re.compile(r'(?:do (?:i|we) have|are there|list|show(?: me)?|check)(?: any| my| the| all| saved| current| pending| waiting)* drafts?(?: waiting)?(?: for (.+))?')
DRAFT_COUNT = re.compile(
    r'(?:how many (?:saved )?(?:run )?drafts (?:do (?:i|we) have|have (?:i|we) (?:got )?saved)(?: so far)?'
    r'|are any of (?:my|our) drafts still around'
    r'|anything (?:still )?sitting in (?:my|our) drafts(?: that (?:i|we) forgot about)?'
    r'|tell me (?:whether|if) there are any (?:saved )?(?:run )?drafts(?: in (?:this|my|our) workspace)?)'
)
RUNS = re.compile(r'(?:check|list|show(?: me)?|find)(?: the| my| all)? (?:current )?runs for (.+)')
SELECTED = re.compile(r'(?:(?:this|that|the selected|the current|my selected) (?:one|isolate|sample)|it)')
FILTER = re.compile(r'\b(?:archived|completed|failed|cancelled|running|queued|validated|checked|today|yesterday|'
                    r'since|before|after|last week|except|excluding|without|only|hybas|basis|genescope|micpscope|'
                    r'illumina|nanopore|hybrid|with|whose|where|matching)\b')
REPEAT = re.compile(r'(?:(?:please )?(?:list|show)(?: me)? (?:them|those|these)(?: again)?|which ones)')


def answer(store, message, context, *, inferred_drafts=False):
    query = message.casefold().strip(' .!?')
    draft_request = DRAFTS.fullmatch(query)
    run_request = RUNS.fullmatch(query)
    drafts = bool(draft_request or DRAFT_COUNT.fullmatch(query) or inferred_drafts)
    target = draft_request[1] if draft_request else run_request[1] if run_request else None
    ctx = dict(context)
    pending = ctx.pop('run_lookup_choices', [])
    # Conversations opened before the catalogue update used a plain list for current runs.
    choices = pending.get('choices') if isinstance(pending, dict) else pending
    choices = choices if isinstance(choices, list) and all(isinstance(s, str) for s in choices) else []
    selected = None
    position = _position(query, len(choices)) if choices else None
    chosen = next((s for s in choices if s.casefold() == query), None)
    if choices and (position is not None or chosen):
        if position is not None and not 1 <= position <= len(choices):
            return {'text': 'Choose one of the displayed numbers or give the exact isolate name.', 'context': context}
        selected = choices[position - 1] if position is not None else chosen
        drafts = isinstance(pending, dict) and pending.get('drafts') is True
    elif ctx.get('last_lookup') == 'saved_runs' and REPEAT.fullmatch(query):
        last = ctx.get('run_lookup_last')
        if not isinstance(last, dict) or not isinstance(last.get('drafts'), bool):
            return None
        drafts, selected = last['drafts'], last.get('sample')
        if not isinstance(selected, str) and (selected is not None or not drafts):
            return None
    elif not (drafts or run_request):
        return None
    ctx.pop('workspace_question', None)
    unscoped = query
    if target:
        unscoped = query.removesuffix(target)
    elif inferred_drafts:
        scoped = re.search(r'\b(?:for|belonging to|associated with)\s+(.+)$', query)
        if scoped and scoped[1] not in {'me', 'us'}:
            target, unscoped = scoped[1], query[:scoped.start()]
    archived = {r['id'] for r in store.all('run_visibility') if r.get('archived')}
    runs = [r for r in store.all('runs') if r['id'] not in archived]
    if target or inferred_drafts or selected:
        names = sorted({r['sample']['id'] for r in runs} | {s['id'] for s in store.all('samples')})
        if selected and selected not in names:
            return {'text': 'That isolate is no longer in the register or current runs.', 'context': ctx}
        if not selected:
            # Keep an exact isolate ID intact, even when it contains a platform or pipeline name.
            target_is_name = target and any(name.casefold() == target for name in names)
            if drafts and (FILTER.search(unscoped) or (target and not target_is_name and FILTER.search(target))):
                return {'text': 'I can look up unarchived drafts. Try “list drafts” or “list drafts for” '
                                'followed by one isolate ID.', 'context': ctx}
            if target and SELECTED.fullmatch(target):
                target = ctx.get('sample')
                matches = [target] if target in names else names
            else:
                matches = _isolate_matches(names, target or query, False)
            if target or matches or re.search(r'\b(?:isolates?|samples?)\b|\d', query):
                if not matches:
                    return {'text': 'I found no matching isolate in the register or current runs.', 'context': ctx}
                if len(matches) > 1:
                    ctx['run_lookup_choices'] = {'drafts': drafts, 'choices': matches}
                    subject = 'saved drafts' if drafts else 'current runs'
                    lines = [f'{i}. {name}' for i, name in enumerate(matches, 1)]
                    return {'text': f'Which isolate should I check for {subject}?\n' + '\n'.join(lines), 'context': ctx}
                selected = matches[0]
    jobs = defaultdict(list)
    for job in store.jobs():
        if job['kind'] == 'workflow':
            jobs[job['payload'].get('run_id')].append(job)
    lines = []
    for run in runs:
        if selected and selected != run['sample']['id']:
            continue
        status = run_status(run, jobs[run['id']], dry_run_current(store, run))
        if not drafts or status in {'draft', 'checked'}:
            lines.append(f"{run['id']} · {run['sample']['id']} · {run['tool']} · {status}")
    if selected:
        ctx['sample'] = selected
    ctx.update(last_lookup='saved_runs', run_lookup_last={'drafts': drafts, 'sample': selected})
    label = 'saved draft' if drafts else 'current run'
    if len(lines) != 1:
        label += 's'
    if selected:
        label += ' for ' + selected
    return {'text': f'I found {len(lines)} {label}.' + ('\n' + '\n'.join(lines) if lines else ''), 'context': ctx}
