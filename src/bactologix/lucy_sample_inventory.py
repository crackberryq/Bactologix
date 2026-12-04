"""Read the Samples register and locate its native registration form."""
import re


NOUN = r'(?:isolates?|samples?)'
COUNT = re.compile(r'\b(?:how many|number of|count|total)\b')
# Recognise common spellings only inside the total-count grammar. Keep the
# original text for every other route, including form actions and record IDs.
COUNT_SPELLINGS = {'isdolate': 'isolate', 'isdolates': 'isolates', 'regisatered': 'registered'}
# An unknown qualifier (e.g. "missing reads", "in this folder") changes the
# population and must not receive the total of the workspace register.
COUNT_WORDS = frozenset("""
    a all already am an are as at available bactologix can count could current currently
    do does for give have here hey how i in is isolates isolate list lucy many me my
    now number of ok okay on our please registered right sample samples show
    tell the there this to total under we what which with workspace workstation you
""".split())
ADD = re.compile(
    r'(?:(?:hey|lucy|please|okay|ok|can you|could you|i want to|i need to|i would like to|let s) )*'
    r'(?:add|register|open (?:the )?(?:add|new|register)) (?:a |an |new |another |some |more |my )*'
    + NOUN + r'(?: (?:form|page|dialog))?'
)
# An inferred total must not silently discard filters requested by the user.
FILTER = re.compile(r'\b(?:archived|completed|unregistered|missing|illumina|hybrid|nanopore|'
                    r'folder|directory|project|filtered|visible|page|today|yesterday|since|except|excluding|'
                    r'where|whose|with reads|starting with|begin with|start with|containing|matching)\b')
FOLLOW_LIST = re.compile(r'(?:(?:can you |please )?(?:list|show|name) (?:them|their names)|which ones|what are (?:they|their names))')


def _normalize(message):
    return ' '.join(re.findall(r"[\w]+", message.casefold())).strip()


def registered_samples(store, context, *, list_names, include_read_modes=False, sample_ids=None):
    """Read counts and displayed rows from the same snapshot of the Samples register."""
    select = "SELECT id, json_extract(body, '$.mode') FROM items WHERE kind='samples'"
    with store.connect() as db:
        db.execute('BEGIN')
        if sample_ids is not None:
            placeholders = ','.join('?' for _ in sample_ids)
            modes = dict(db.execute(select + f' AND id IN ({placeholders})', sample_ids))
            if any(sid not in modes for sid in sample_ids):
                raise ValueError('A requested sample is no longer registered. Review the sample list again.')
            rows = [(sid, modes[sid]) for sid in sample_ids]
            total = len(rows)
        else:
            total, = db.execute("SELECT COUNT(*) FROM items WHERE kind='samples'").fetchone()
            rows = db.execute(select + ' ORDER BY id COLLATE NOCASE, id LIMIT 50').fetchall() if list_names else []
    ctx = {k: v for k, v in context.items() if k not in ('workspace_question', 'registration_goal')}
    ctx['last_lookup'] = 'registered_samples'
    noun = 'sample' if total == 1 else 'samples'
    text = (f'Registered inputs for {total} requested {noun}.' if sample_ids is not None
            else f'You have {total} registered {noun} in this workspace.')
    if list_names:
        ctx.pop('root', None)
        ctx.update(kind='isolate', choices=[sid for sid, _ in rows], displayed_count=len(rows))
        if include_read_modes:
            from .lucy_answers import MODES
        for index, (sid, mode) in enumerate(rows, 1):
            text += f'\n{index}. {sid}'
            if include_read_modes:
                text += ' · ' + MODES.get(mode, 'read type unavailable')
        if total > len(rows):
            text += f'\nShowing the first {len(rows)} of {total}. The remaining samples are listed under Samples.'
    result = {'text': text, 'context': ctx}
    if include_read_modes:
        result['samples'] = [{'sample_id': sid, 'read_mode': mode} for sid, mode in rows]
    return result


def read_inventory(store, message, context, *, intent_hint=None):
    query = _normalize(message)
    words = {COUNT_SPELLINGS.get(word, word) for word in query.split()}
    count = (bool(COUNT.search(query)) and bool(words & {'samples', 'sample', 'isolates', 'isolate'})
             and words <= COUNT_WORDS)
    if intent_hint == 'count_samples':
        if FILTER.search(query):
            return {'text': 'I can give the total for all registered samples. Which subset do you need?',
                    'context': context}
        count = True
    list_names = bool(context.get('last_lookup') == 'registered_samples' and FOLLOW_LIST.fullmatch(query))
    if count or list_names:
        # The Samples page uses this same register. Scanned folders and run
        # records can have different membership and never contribute to this count.
        return registered_samples(store, context, list_names=list_names)


def answer(store, message, context, snapshot, history, *, intent_hint=None):
    if not history:
        result = read_inventory(store, message, context, intent_hint=intent_hint)
        if result is not None:
            return result
    query = _normalize(message)
    continuing = bool(history and context.get('registration_goal') == message)
    if history and not continuing:
        return None
    if intent_hint != 'add_samples' and not ADD.fullmatch(query) and not continuing:
        return None
    # Opening a registration form gives that form the next answer (such as a
    # bare sample ID). Keep earlier saved run and isolate identities for recall.
    cleared = {'workspace_question', 'registration_goal', 'draft', 'planning', 'await', 'resume',
               'mode', 'resources', 'choices', 'last_lookup'}
    ctx = {k: v for k, v in context.items() if k not in cleared}
    result = {'context': ctx}
    if not isinstance(snapshot, dict):
        return {**result, 'text': 'Open Samples, then choose Add sample to register an input folder.'}
    controls = snapshot.get('controls')
    if not isinstance(controls, list):
        return {**result, 'text': 'The workspace controls are unavailable. Reopen Lucy and try again.'}
    available = [row for row in controls if isinstance(row, dict)
                 and row.get('kind') in {'nav', 'button', 'tab', 'link'}
                 and isinstance(row.get('id'), str) and not (row.get('disabled') or row.get('manual'))]
    labels = {row.get('label', '').casefold() for row in controls if isinstance(row, dict) and isinstance(row.get('label'), str)}
    if str(snapshot.get('location', '')).casefold() == 'add a sample' and {'sample id', 'input folder'} <= labels:
        if not continuing and 'register sample' in labels and re.fullmatch(
                r'(?:(?:please|can you|could you) )*register (?:the |this )?sample', query):
            # Here the words name the form's actual submit button. Leave the
            # click, confirmation and observed receipt to the native control loop.
            return None
        return {**result, 'text': 'The Add a sample form is open. What’s the sample ID? You can also send the ID, full input folder path, and read mode in one message. The modes are Illumina only, Nanopore only, and hybrid.'}
    if (not isinstance(history, list) or len(history) >= 4 or
            any(not isinstance(row, dict) or row.get('ok') is False or not row.get('outcome') for row in history)):
        return {**result, 'text': 'The workspace did not confirm that the registration form opened. Check the current view.'}
    used = {str(row.get('label', '')).casefold() for row in history}
    for label in ('add sample', 'connect input folder', 'samples', 'open navigation'):
        matches = [row for row in available if str(row.get('label', '')).casefold() == label
                   and (label != 'samples' or row.get('kind') == 'nav' or row.get('nav'))]
        if len(matches) == 1 and label not in used:
            ctx['registration_goal'] = message
            return {**result, 'text': '', 'control': {'op': 'click', 'id': matches[0]['id']}}
    return {**result, 'text': 'I couldn’t open Add a sample from this view. Close the current dialog and choose Samples, then Add sample.'}
