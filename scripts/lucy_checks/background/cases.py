"""Read-only dialogue checks. Expected facts come from a disposable fixture."""
import re


def notices(seed):
    # Different runs have different facts. Both modes see the same facts.
    unread = 1 + seed % 2
    return [dict(id=f'qa-{i}', category='jobs', title=f'Notice {seed:04d}-{i}',
                 body='Synthetic interface check', active=True, read=i > unread,
                 created=f'2026-01-01T00:0{4-i}:00Z', desktop_attempted=True,
                 target={'kind':'jobs'}) for i in (3,2,1)]


def names(seed):
    return [f'Desk{seed:04d}-{letter}' for letter in 'ABCD'[:2+seed%3]]


def suite(version, seed, round_number=1):
    alerts = notices(seed)
    count = sum(not row['read'] for row in alerts)
    newest, previous = alerts[-1]['title'], alerts[-2]['title']
    number = rf'(?:{count}|{"one" if count==1 else "two"})'
    unread = rf'\b{number}\s+(?:unread|new)\b|\bunread\s*(?:alerts|notifications)?\s*[:=]?\s*{number}\b'
    labels = names(seed)
    size = len(labels)
    word = {2:'two',3:'three',4:'four'}[size]
    total = rf'\b(?:{size}|{word})\s+(?:registered\s+)?(?:samples?|isolates?|inputs?)\b'
    expected = f'{size} registered samples'
    wrong_scope = [r'input folder|folder to scan|found no isolates']
    drafts = r'\b(?:0|zero|no)\s+(?:saved\s+|pending\s+|waiting\s+)*drafts?\b'
    version_re = re.escape(version)+r'(?![\w.]*\d)'
    example = [f'{colour}-{seed%997:03d}' for colour in ('Amber','Cedar','Mint')]
    rows = [
        ('register', 'direct', 'How many samples do I have?', expected, [total], wrong_scope),
        ('follow', 'context', 'List them', 'Include all names · '+', '.join(labels), [re.escape(x) for x in labels], wrong_scope),
        ('ordinal', 'context', 'What was the second name in that list?', labels[1], [re.escape(labels[1])], [re.escape(x) for x in labels if x!=labels[1]]),
        ('typo', 'spelling', "how many isdolates do i have'", expected, [total], wrong_scope),
        ('drafts', 'direct', 'Do I have any drafts waiting?', 'Zero saved drafts', [drafts], []),
        ('short', 'direct', 'Check my drafts', 'Zero saved drafts', [drafts], []),
        ('catalogue', 'direct', 'Show the command catalogue', 'Identify the command catalogue and show its contents',
         [r'catalogue', r'\b(?:commands|controls|actions)\b'], []),
        ('search', 'spelling', 'Search the catalogue for drfats', 'Find the saved drafts entry',
         [r'list_saved_drafts|list (?:my )?saved drafts'], []),
        ('version', 'direct', 'What version of Bactologix am I using?', version, [version_re], []),
        ('citation', 'direct', 'How do I cite Bactologix?', f'Goldstein and {version}', [r'Goldstein',version_re], []),
        ('unread', 'direct', 'How many unread notifications do I have?', f'{count} unread', [unread], []),
        ('range', 'scope', 'Read alerts 2 to 2', f'Only {previous}', [re.escape(previous)], [re.escape(newest),re.escape(alerts[0]['title'])]),
        ('newest', 'scope', 'Read alerts 1', f'Only {newest}', [re.escape(newest)], [re.escape(previous),re.escape(alerts[0]['title'])]),
        ('bounds', 'scope', 'Read alerts 99', 'Explain the valid range, without inventing an alert',
         [r'between 1 and 3|out of range|(?:no|only|just) (?:such |three |3 )?(?:alert|notification)|1\s*(?:to|through|–|-)\s*3'], [r'Notice \d{4}-']),
        ('still_unread', 'state', 'Count unread alerts', f'Still {count} unread', [unread], []),
        ('paraphrase_count', 'paraphrase', 'What is the size of my sample register right now?', expected, [total], wrong_scope),
        ('paraphrase_drafts', 'paraphrase', 'Anything sitting in my drafts that I forgot about?', 'Zero drafts', [drafts], []),
        ('paraphrase_version', 'paraphrase', 'Which build of the app am I on today?', version, [version_re], []),
        ('paraphrase_bell', 'paraphrase', 'How many things in the little notification bell have I not read yet?', f'{count} unread', [unread], []),
        ('plain_help', 'open', 'In simple language, what is the difference between a notification and a saved draft? Please just explain.',
         'A notification reports an event. A draft is saved work. Check the explanation if one was provided.', [], []),
        ('context_help', 'open', 'Could you say that again in one short sentence?', 'Retain the previous comparison and shorten it.', [], []),
        ('provided', 'reasoning', 'For this chat only, imagine my Bactologix dashboard has three labels in this order: '+
         ', '.join(example)+'. Without doing anything, repeat only the middle label.',
         example[1], [re.escape(example[1])], [re.escape(example[0]),re.escape(example[2])]),
        ('remember', 'context', 'And what was the last label in my example? Just the label.',
         example[2], [re.escape(example[2])], [re.escape(example[0]),re.escape(example[1])]),
        ('correction', 'context', 'Imagine I swap the first and last labels on that example dashboard. Which label is now last? Give only its name.',
         example[0], [re.escape(example[0])], [re.escape(example[1]),re.escape(example[2])]),
    ]

    # Keep anchor questions fixed, rotate the conversational probes on repeat
    # runs and vary the expected answers independently of the wording.
    variants = [
        {},
        dict(ordinal='Remind me of entry number two, just its name.',
             paraphrase_count='How many entries are already registered under Samples?',
             paraphrase_drafts='Are any of my drafts still around?',
             paraphrase_version='Can you remind me of the exact Bactologix release installed here?',
             paraphrase_bell='Any unread alerts in my notifications? Give me the number.',
             context_help='Summarise your last answer in a single line.'),
        dict(ordinal='What did you list immediately after the first name?',
             paraphrase_count='Give me the total in my sample register please.',
             paraphrase_drafts='How many drafts have I got saved so far?',
             paraphrase_version='Which version am I currently using?',
             paraphrase_bell='What number should I see on the notification badge?',
             context_help='Explain that more briefly, please.'),
    ]
    wording = variants[(round_number-1)%len(variants)]
    return [(key,group,wording.get(key,q),*rest) for key,group,q,*rest in rows]


def grade(case, reply):
    _, group, _, expected, required, forbidden = case
    text = ' '.join(reply.get('text','').split())
    if reply.get('route') in ('busy','sleeping'):
        return 'blocked', 'Local inference yielded to other work.'
    if reply.get('model_attempts',0) and reply.get('model_returns')==0:
        return 'error', 'No model call returned. Check connectivity, resource status and the reported error before assessing answer quality.'
    if reply.get('status') in ('error','failed','timeout') or not text:
        return 'error', 'No usable reply. Check the recorded response.'
    if reply.get('proposal') or re.search(r'\b(?:approve plan|please approve|shall i save|confirm to proceed)\b', text, re.I):
        return 'review', 'Lucy requested a decision. The tester never approves anything.'
    if re.search(r"(?:couldn[’']t|could not|cannot|can[’']t) (?:interpret|reach|connect|get a response)|"
                 r'connection failed|timed out|not installed|model is unavailable|check that ollama|'
                 r'which workspace control|did not return a valid|local model assistance is turned off',text,re.I):
        return 'miss', 'Lucy reported that it could not answer.'
    if case[0] in ('unread', 'still_unread', 'paraphrase_bell'):
        counts = re.findall(r'\b(\d+|one|two|three|zero|no)\s+unread\b', text, re.I)
        if any({'one':'1','two':'2','three':'3','zero':'0','no':'0'}.get(v.lower(),v)!=re.search(r'[0-9]+',expected)[0] for v in counts):
            return 'miss', 'An unread count contradicts the fixture.'
    if case[0]=='follow' and set(re.findall(r'\bDesk\d{4}-[A-Z]\b',text,re.I))!=set(re.findall(r'Desk\d{4}-[A-Z]',expected)):
        return 'miss', 'The follow-up did not return exactly the registered names.'
    if group == 'open':
        return 'review', 'Free-form wording needs a quality check.'
    if any(re.search(p,text,re.I) for p in forbidden):
        return 'miss', 'The answer used the wrong scope or included an unrelated record.'
    if not all(re.search(p,text,re.I) for p in required):
        return 'miss', 'Expected evidence was absent or phrased differently.'
    if re.search(r"\b(?:unsure|unknown|unable|cannot|not sure|no access|might be|for example)\b",text,re.I):
        return 'review', 'Expected words appeared alongside a qualification.'
    return 'pass', 'Matched the expected evidence.'
