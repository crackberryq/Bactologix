"""Small, local, read-only answers that can interrupt a conversation."""
import json
import re

from . import __version__, notifications
from .catalog import DATA
from .lucy_diagnostics import _text


def _saved_alerts(store):
    # Read a consistent snapshot of the notification centre, without collecting
    # new events, acknowledging them, or contacting the update service.
    with store.connect() as db:
        db.execute('BEGIN')
        prefs = notifications._get(db, 'notification_state', 'preferences', {})
        records = db.execute("SELECT body FROM items WHERE kind='notifications' ORDER BY rowid DESC LIMIT ?",
                             (notifications.MAX_ITEMS,)).fetchall()
    rows = [json.loads(record[0]) for record in records]
    return rows, [row for row in rows if notifications.is_unread(row, prefs)]


def answer(store, message):
    q = re.sub(r'\s+', ' ', message.casefold()).strip(' .?!')
    q = re.sub(r'^(?:lucy[, ]+|please )+', '', q)
    if re.fullmatch(r'(?:what|which) (?:bactologix )?version (?:of bactologix )?(?:am i (?:using|running|on)|is (?:this|installed))'
                    r'|(?:show |read )?(?:the )?(?:app|bactologix) version', q):
        return f'You are using Bactologix {__version__}.'
    if re.fullmatch(r'how (?:do|should|can) i cite bactologix|(?:show |read )?(?:the )?bactologix citation', q):
        return (DATA / 'CITATION.txt').read_text(encoding='utf-8').strip()
    match = re.fullmatch(
        r'(?P<verb>how many|count|do i have any|are there any|read|list|show)(?: me)? '
        r'(?:(?:my|the) )?(?P<unread>unread |new )?(?:notifications|alerts)(?: do i have| are there)?'
        r'(?: (?P<first>\d{1,3})(?:\s*(?:-|to|through)\s*(?P<last>\d{1,3}))?)?', q)
    if not match:
        return None
    all_rows, unread = _saved_alerts(store)
    rows = unread if match['unread'] else all_rows
    summary = f'Notifications has {len(all_rows)} saved, including {len(unread)} unread.'
    if not rows or match['verb'] not in ('read', 'list', 'show'):
        return summary
    start = int(match['first'] or 1)
    end = int(match['last'] or match['first'] or min(5, len(rows)))
    which = 'unread alerts' if match['unread'] else 'alerts'
    if not (1 <= start <= end <= len(rows)) or end - start >= 10:
        return f'{summary} Choose up to 10 {which} between 1 and {len(rows)}.'
    lines = [summary, f'Showing {which} {start}–{end}, newest first.']
    for number, row in enumerate(rows[start-1:end], start):
        details = ' · '.join(_text(row[k], 240) for k in ('created', 'title', 'body') if row.get(k))
        lines.append(f'{number}. {details}')
    if end < len(rows):
        lines.append(f'Say “Read {which} {end+1} to {min(end+5, len(rows))}” for more.')
    return '\n'.join(lines)
