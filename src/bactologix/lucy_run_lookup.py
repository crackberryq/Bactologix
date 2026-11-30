"""Read saved runs and retain the query across isolate disambiguation."""
import re
from .runs import dry_run_current, run_status

DRAFTS = re.compile(r'(?:do (?:i|we) have|are there|list|show(?: me)?|check)(?: any| my| the| all| saved| current| pending| waiting)* drafts?(?: waiting)?')
RUNS = re.compile(r'(?:check|list|show(?: me)?|find)(?: the| my| all)? (?:current )?runs for (.+)')


def answer(store, message, context):
    query = message.casefold().strip(' .!?')
    drafts = DRAFTS.fullmatch(query)
    request = RUNS.fullmatch(query)
    choices = context.get('run_lookup_choices', [])
    selected = None
    ctx = dict(context)
    if choices and (query.isascii() and query.isdigit() or query in [s.casefold() for s in choices]):
        if query.isdigit():
            position = int(query)
            if not 1 <= position <= len(choices):
                return {'text': 'Choose one of the displayed numbers or give the exact isolate name.', 'context': ctx}
            selected = choices[position-1]
        else:
            selected = next(s for s in choices if s.casefold() == query)
    elif not (drafts or request):
        return None
    ctx.pop('run_lookup_choices', None)
    ctx.pop('workspace_question', None)
    archived = {r['id'] for r in store.all('run_visibility') if r.get('archived')}
    runs = [r for r in store.all('runs') if r['id'] not in archived]
    if request:
        from .lucy_dialogue import _isolate_matches
        names = sorted({r['sample']['id'] for r in runs} | {s['id'] for s in store.all('samples')})
        matches = _isolate_matches(names, request[1], False)
        if len(matches) != 1:
            if not matches:
                return {'text': 'I found no matching isolate in the register or current runs.', 'context': ctx}
            ctx['run_lookup_choices'] = matches
            return {'text': 'Which isolate should I check for current runs?\n'+'\n'.join(f'{i}. {s}' for i,s in enumerate(matches,1)), 'context': ctx}
        selected = matches[0]
    jobs = store.jobs()
    lines = []
    for r in runs:
        if selected and selected != r['sample']['id']:
            continue
        status = run_status(r, jobs, dry_run_current(store, r))
        if not drafts or status in {'draft','checked'}:
            lines.append(f"{r['id']} · {r['sample']['id']} · {r['tool']} · {status}")
    if selected:
        ctx['sample'] = selected
    label = 'saved drafts' if drafts else 'current runs for '+selected
    return {'text': f'I found {len(lines)} {label}.' + ('\n'+'\n'.join(lines) if lines else ''), 'context': ctx}
