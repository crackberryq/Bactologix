"""Answer local read-only questions from a fresh snapshot of the visible workspace."""
import re

from . import lucy_diagnostics
from .lucy_aware import PAGES


VIEW = re.compile(r'\b(?:(?:on|in|from) (?:my|this|the|the current) (?:screen|page|view|tab|window)'
                  r'|here|currently (?:displayed|visible)|in front of me)\b')
WORKSPACE = re.compile(r'\b(?:workspace|everywhere|across (?:all|both)|including archived|in total overall)\b')
OVERVIEW = re.compile(
    r'(?:what (?:is|can (?:you|i) see|do (?:you|i) see)|(?:read|describe|summari[sz]e|show me|tell me) '
    r'(?:what(?: is)?|the information|the values)?|(?:read|describe|summari[sz]e))\s*'
    r'(?:displayed|shown|visible)?\s*(?:on |in )?(?:my |this |the |current |the current )?'
    r'(?:screen|page|view|tab|window|dashboard|resource monitor|resource readings)'
    r'|(?:what (?:is (?:shown|displayed|visible)|can (?:you|i) see)|what (?:do you see|is)) here')
RUN_WINDOW = re.compile(
    r'(?:read|list|show)(?: me)? (?:the )?(?:visible )?(?:runs?|rows?)(?: (?:starting (?:at|from)|from))? '
    r'([0-9]{1,9})(?:\s*(?:to|through|[-–])\s*([0-9]{1,9}))?')
RUN_COUNT = re.compile(
    r'(?:how many (?:visible |displayed |saved )?runs(?: (?:are|can) (?:there|you see|i see|displayed|shown|'
    r'visible|listed))?(?: are)?|(?:count|show (?:me )?the number of) (?:the )?(?:visible |displayed )?runs)')
STAGES = r'(?:stages?|steps?|status(?:es)?|states?|phases?)'
EACH_RUN = r'(?:each(?: (?:one|of them|run))?|they|these(?: runs)?|(?:the |my )?runs|each of (?:the|these) runs)'
RUN_DETAILS = re.compile(
    rf'(?:what|which) (?:workflow |execution )?{STAGES} (?:is|are) {EACH_RUN}(?: (?:at|in|on))?'
    r'|(?:list|show|give me) (?:me )?(?:the |each |all )?(?:visible |displayed )?runs?'
    r'(?: with (?:their |the )?(?:progress|stages|statuses))?'
    r'|(?:list|show) (?:me )?(?:the |their )?(?:run )?(?:stages|statuses)|(?:their|the) (?:stages|statuses)')
STAGE_FIRST = re.compile(rf'(?:what|which) (?:is|are) (?:the |their )?{STAGES} (?:of |for )?{EACH_RUN}')
SUBJECT_FIRST = re.compile(rf'{EACH_RUN} (?:is |are )?(?:at |in )?(?:what|which) {STAGES}')
MONITOR = re.compile(r'(?:what (?:is|does) (?:this |the )?(?:resource|usage) monitor (?:show(?:ing)?|display(?:ing)?)'
                     r'|(?:show|read|list) (?:me )?(?:the |these )?(?:visible |displayed )?'
                     r'(?:resource|monitor) (?:readings|measurements))')
READING = re.compile(r'\b(?:cpu|ram|memory|swap|disk|storage|resources?|gpu|cores?|jobs?)\b')
CHART = re.compile(r'\b(?:chart|graph|plot)s?\b')
INTERVAL = re.compile(r'\b(?:interval|point|bucket|bar)s?\b')
ORDINALS = ('first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth')
DISABLED = r'(?:disabled|unavailable|gr[ae]yed(?: out)?|read[ -]only)'
CHART_METRICS = {
    'CPU use (%)': r'\bcpu\b',
    'Sampled RAM (MiB)': r'\b(?:ram|memory|rss)\b',
    'Download rate': r'\b(?:download|network)\b',
    'Upload rate': r'\b(?:upload|network)\b',
}
ACTION = re.compile(r'\b(?:open|start|install|save|delete|archive|clear|set|change|resume|pause|stop|run it|register|launch|compare|recommend|should|why|refresh|export|send)\b')


def _text(value, limit=160):
    if not isinstance(value, str):
        return ''
    # A spaced slash separates measured and total usage in the native monitor.
    value = re.sub(r'(?<=\s)/(?=\s)', '∕', value)
    # Preserve displayed transfer units without exempting file paths from redaction.
    value = re.sub(r'(?<=\d) ((?:[KMGT]i)?B)/s(?=[ .)]|$)', r' \1∕s', value)
    return ' '.join(lucy_diagnostics._text(value, limit).replace('∕', '/').split())


def _question(value):
    text = ' '.join(value.casefold().replace('’', "'").replace("what's", 'what is').strip(' ?!.').split())
    return re.sub(r'^(?:(?:lucy|please|(?:could|can|would) you)[, ]+)+', '', text).strip()


TABLE_TARGET = r'(?:(?:the|this|the visible|the current) )?table(?: [0-9]{1,9})?'
TABLE_VERB = r'(?:read|show|list|describe|give)(?: me)? '
TABLE_SCOPE = r' (?:on|in|from) (?:(?:the |this |my |the current )?(?:screen|page|view|dialog))$| here$'


def _table_request(text):
    """Data requests stay bound to an explicit visible table. Avoid intercepting catalogue or write actions."""
    if 'table' not in text:
        return None
    text = re.sub(TABLE_SCOPE, '', text)
    if re.fullmatch(r'(?:' + TABLE_VERB + r'|what |which )(?:the |all |visible )*tables(?: are (?:visible|shown|displayed))?', text):
        return ('list', None, 1, 10, ())
    named = re.search(r'\btable ([0-9]{1,9})\b', text)
    index = int(named[1]) if named else None
    rows = re.fullmatch(TABLE_VERB + r'(?:the )?(?:visible )?(row|rows) (?:starting (?:at |from )?|from )?'
                        r'([0-9]{1,9})(?:\s*(?:to|through|[-–])\s*([0-9]{1,9}))? (?:in|of|from) ' + TABLE_TARGET, text)
    if rows:
        first = int(rows[2])
        last = int(rows[3]) if rows[3] else first + (9 if rows[1] == 'rows' else 0)
        return ('rows', index, first, last, ())
    headers = re.fullmatch(r'(?:' + TABLE_VERB + r'|what are |which )(?:the )?(?:readable )?(?:columns|headers) (?:in|of|for|from) ' + TABLE_TARGET, text)
    if headers:
        return ('headers', index, 1, 10, ())
    focus = re.fullmatch(TABLE_VERB + r'(?:the )?([a-z][a-z0-9 %/,&-]{0,100}) columns? (?:in|of|from) ' + TABLE_TARGET, text)
    if focus:
        columns = tuple(c.strip() for c in re.split(r',| and | & ', focus[1]))
        return ('rows', index, 1, 10, columns)
    table = re.fullmatch(r'(?:' + TABLE_VERB + r'|what is (?:shown )?in |what does )' + TABLE_TARGET + r'(?: show)?', text)
    return ('rows', index, 1, 10, ()) if table else None


def _table_answer(record, request, title):
    action, index, first, last, focus = request
    if not isinstance(record, dict) or not _number(record.get('count')) or not isinstance(record.get('items'), list):
        return f'I couldn’t read a native table from {title}.'
    count = record['count']
    if record.get('sensitive'):
        return 'Table reading is unavailable while a credential field is displayed.'
    if not count:
        return f'There are no visible native tables with column headers in {title}.'
    if first < 1 or last < first or last-first >= 20:
        return 'Choose between 1 and 20 visible rows, for example “read rows 1 to 10 of table 1”.'
    if index == 0:
        return 'Table numbers start at 1.'
    if index is not None and index > count:
        return f'{title} shows {count} tables. There is no table {index} in this view.'
    # The capture contains at most 20 summaries plus the exact requested index.
    items = [item for item in record['items'][:21] if isinstance(item, dict) and _number(item.get('index'))]
    def headers(item):
        cols = item.get('columns')
        return [_text(col, 80) for col in cols[:16]] if isinstance(cols, list) else []
    if action == 'list' or not index and count > 1:
        lines = [f'{title} shows {count} visible table' + ('s.' if count != 1 else '.')]
        for item in items:
            name = _text(item.get('title'), 80)
            lines.append(f'Table {item["index"]} · ' + (name + ' · ' if name else '')
                         + (', '.join(headers(item)) or 'No readable columns'))
        if count > len(items):
            lines.append(f'The first {len(items)} tables are listed.')
        lines.append('Ask “read table 1” or choose another table number.')
        return '\n'.join(lines)
    index = index or 1
    item = next((item for item in items if item['index'] == index), None)
    if item is None:
        return 'The requested table was not captured. Ask again from the current view.'
    cols = headers(item)
    if not cols:
        return f'Table {index} in {title} has no readable data columns.'
    name = _text(item.get('title'), 80)
    lines = [f'{title} · Table {index}' + (' · ' + name if name else ''), 'Readable columns · ' + ', '.join(cols)]
    if action == 'headers':
        return '\n'.join(lines)
    if item.get('unreadable'):
        return '\n'.join(lines + ['The table has merged cells. I couldn’t match its values to column headers.'])
    total = item.get('count')
    rows = item.get('rows')
    if item.get('start') != first or not _number(total) or not isinstance(rows, list):
        return 'The requested rows were not captured. Ask again from the current view.'
    positions = [i for i, col in enumerate(cols) if not focus or col.casefold() in focus]
    if focus and {cols[i].casefold() for i in positions} != set(focus):
        return '\n'.join(lines + ['Choose a column name from the list above.'])
    if not total:
        return '\n'.join(lines + ['No rows are visible.'])
    if first > total:
        return '\n'.join(lines + [f'Only {total} rows are visible. There is no row {first}.'])
    expected = min(last, total) - first + 1
    for number, row in enumerate(rows[:expected], start=first):
        parts = []
        if isinstance(row, list) and len(row) == len(cols):
            for i in positions:
                value = _text(row[i], 200)
                if value:
                    parts.append(f'{cols[i]} — {value}')
        lines.append(f'Row {number} · ' + (' · '.join(parts) or 'No readable cell values'))
    if len(rows) < expected:
        lines.append('Some requested rows were unavailable.')
    end = min(last,total)
    lines.append(f'Rows {first}–{end} of {total} visible.')
    if end < total:
        lines.append(f'To continue, ask “read rows starting at {end+1} of table {index}”.')
    return '\n'.join(lines)


def _run_intent(text):
    parts = re.split(r'[,;?.]\s+|\s*,?\s+and\s+', VIEW.sub('', text))
    parts = [' '.join(p.strip(' ?,').split()) for p in parts]
    if parts and all(any(pattern.fullmatch(p) for pattern in (RUN_COUNT, RUN_DETAILS, STAGE_FIRST, SUBJECT_FIRST)) for p in parts):
        return 'count' if all(RUN_COUNT.fullmatch(p) for p in parts) else 'rows'
    return None


def _number(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def _runs(record, details, window=None):
    if not isinstance(record, dict) or record.get('tab') not in ('current', 'archived') or not _number(record.get('shown')):
        return 'I couldn’t read the visible Runs table. Open the Runs list and ask again.'
    shown = record['shown']
    tab = record['tab'].capitalize()
    filters = record.get('filters')
    applied = [f'{k} = {_text(filters[k], 80)}' for k in ('search', 'pipeline', 'status', 'sample')
               if isinstance(filters, dict) and _text(filters.get(k))]
    scope = f" with filters ({', '.join(applied)})" if applied else ''
    lines = [f"The {tab} tab shows {shown} {'run' if shown == 1 else 'runs'}{scope}."]
    if applied and _number(record.get(record['tab'])):
        lines[0] += f" This tab has {record[record['tab']]} before filtering."
    start = record.get('start', 1)
    if window:
        first, last = window
        if not 1 <= first <= last < first + 30:
            return 'Choose up to 30 rows at a time, for example “read runs 31 to 60”.'
        if first > shown:
            return lines[0] + f' There is no row {first} in this view.'
        if start != first:
            return 'The requested rows were not captured. Ask again from the Runs list.'
    elif start != 1:
        return 'The Runs list changed. Ask again to read it from the first row.'
    statuses = record.get('statuses')
    if shown and isinstance(statuses, dict) and len(statuses) <= 40 and all(_number(n) for n in statuses.values()) and sum(statuses.values()) == shown:
        lines.append('Execution status: ' + ', '.join(f'{_text(k, 70)} ({v})' for k, v in statuses.items()) + '.')
    if not details or not shown:
        return '\n'.join(lines)
    rows = record.get('rows')
    if not isinstance(rows, list):
        rows = []
    displayed = 0
    missing_progress = False
    end = min(shown, window[1] if window else 30)
    for row in rows[:max(0, end-start+1)]:
        if not isinstance(row, dict) or not (rid := _text(row.get('id'))):
            continue
        name = _text(row.get('label'))
        parts = list(dict.fromkeys(x for x in (name, rid, _text(row.get('sample')), _text(row.get('pipeline'))) if x))
        status = _text(row.get('status')) or 'no execution status shown'
        progress = _text(row.get('progress'), 280)
        lines.append(' · '.join(parts) + ' — ' + status + (f' · {progress}' if progress else ''))
        missing_progress |= not progress
        displayed += 1
    if displayed and (window or displayed < shown):
        lines.append(f'Rows {start}–{start + displayed - 1} of {shown}.')
    if displayed < end-start+1:
        lines.append('Some requested row details were unavailable.')
    if end < shown:
        lines.append(f'To continue, ask “read runs starting at {end + 1}”.')
    if missing_progress:
        lines.append('Rows without a progress label show the execution status only. The table gives no workflow step for those rows.')
    return '\n'.join(lines)


def _overview_excerpt(observed, visible_text):
    headings = observed.get('headings')
    sections = list(dict.fromkeys(_text(v) for v in headings[:8] if _text(v))) if isinstance(headings, list) else []
    excerpts = observed.get('excerpts')
    details = [_text(v, 200) for v in excerpts[:5] if _text(v)] if isinstance(excerpts, list) else []
    if not details and not sections:
        # Older captures provide visible text. Keep the existing local page read
        # for ordinary pages and for the explicitly opened job log only.
        if observed.get('dialog') not in (None, '', 'log') or not isinstance(visible_text, str):
            return []
        raw = visible_text[:4000]
        if lucy_diagnostics._RAW_INPUT.search(raw):
            return []
        for line in raw.splitlines():
            if re.search(r'password|passphrase|credential|api[ _-]?key|access[ _-]?token|secret|bearer|authorization|private key', line, re.I):
                return []
            cleaned = _text(line, 180)
            if cleaned and cleaned not in details:
                details.append(cleaned)
        details = details[:8]
    return list(dict.fromkeys(sections + details))


def _disabled_request(text):
    # Allow action names such as “Save” only inside a question about their state.
    text = re.sub(TABLE_SCOPE, '', text)
    if re.fullmatch(rf'(?:which|what) (?:buttons|controls|fields) are {DISABLED}'
                    rf'|(?:list|show|read)(?: me)? (?:the )?{DISABLED} (?:buttons|controls|fields)', text):
        return ''
    named = re.fullmatch(rf'why is (?:the )?(.{{1,160}}?) (?:button |control |field )?{DISABLED}', text)
    if not named:
        return None
    label = named[1].strip('“”"')
    return '' if label in ('this', 'it', 'these') else label


def _disabled_answer(observed, target):
    items = observed.get('disabled')
    if not isinstance(items, list):
        return 'I couldn’t read disabled controls here. Ask again from the current screen.'
    exact, partial = [], []
    for item in items[:100]:
        if not isinstance(item, dict):
            continue
        label = _text(item.get('label'), 220)
        if label and (not target or target in label.casefold()):
            note = _text(item.get('note'), 400) or 'No explanation is shown.'
            matches = exact if label.casefold() == target else partial
            matches.append(f'{label} — {note}')
    lines = exact or partial
    if not lines:
        answer = 'I couldn’t find a matching disabled control.' if target else 'I found no readable disabled controls.'
    else:
        answer = 'Disabled or read-only controls on this screen\n' + '\n'.join(lines[:20])
        if len(lines) > 20:
            answer += '\nShowing the first 20 matches. Ask about a specific label.'
    if len(items) >= 100:
        answer += '\nI checked the first 100 readable disabled controls.'
    return answer


def _interval_window(text):
    """Use the table’s one-based numbering. A missing reading still has an interval."""
    number = re.search(r'\b(?:interval|point|bucket)s? (?:number |#)?([0-9]{1,9})\b'
                       r'(?:\s*(?:to|through|[-–])\s*([0-9]{1,9})\b)?', text)
    if number:
        return int(number[1]), int(number[2] or number[1])
    ordinal = re.search(r'\b(' + '|'.join(ORDINALS) + r'|last|latest|[0-9]{1,9}(?:st|nd|rd|th)) '
                        r'(?:\w+ ){0,3}(?:interval|point|bucket)\b', text)
    if ordinal:
        word = ordinal[1]
        if word in ('last', 'latest'):
            return -1, -1
        index = ORDINALS.index(word) + 1 if word in ORDINALS else int(word[:-2])
        return index, index
    if re.search(r'\b(?:intervals|points|buckets)\b', text) and not re.search(r'\b\d+\b', text):
        return 1, 10
    return None


def _chart_intervals(observed, origin, text, labels):
    if re.search(r'\bbars?\b', text):
        return 'Gaps have no bar. Use the numbered interval table, for example “read CPU interval 3”.'
    window = _interval_window(text)
    if not window:
        return 'Ask for an interval number, for example “read CPU interval 3” or “show RAM intervals 1 to 5”.'
    first, last = window
    if first != -1 and (first < 1 or last < first or last-first >= 10):
        return 'Choose up to 10 consecutive intervals, starting at interval 1 or later.'
    series = observed.get('chart_points')
    if not isinstance(series, dict):
        return 'No chart intervals are available in the visible resource monitor.'
    if observed.get('chart_job_id') != origin['job_id']:
        return 'The chart changed. Ask again from the requested job’s resource monitor.'
    lines = []
    for label in CHART_METRICS:
        if labels and label not in labels:
            continue
        points = series.get(label)
        if not isinstance(points, list) or not 1 <= len(points) <= 100:
            if label in labels:
                lines.append(f'{label} — No intervals available.')
            continue
        start, end = (len(points), len(points)) if first == -1 else (first, min(last, len(points)))
        count = len(points)
        lines.append(f'{label} · {count} interval' + ('s' if count != 1 else ''))
        if start > len(points):
            lines.append(f'There is no interval {start}.')
            continue
        for index in range(start, end+1):
            pair = points[index-1]
            elapsed, value = map(_text, pair) if isinstance(pair, list) and len(pair) == 2 else ('', '')
            if elapsed and value:
                lines.append(f'Interval {index} · {elapsed} seconds · {value}')
            else:
                lines.append(f'Interval {index} · No readable measurement.')
        if end < len(points) and last > first:
            lines.append(f'To continue, ask for intervals {end+1} to {min(end+10, len(points))}.')
    if not lines:
        return 'No chart intervals are available in the visible resource monitor.'
    return f"Elapsed job time for {_text(origin['job_id'])}\n" + '\n'.join(lines)


def _chart_answer(observed, origin, text):
    if observed.get('dialog') != 'usage' or not isinstance(origin.get('job_id'), str) or not origin['job_id']:
        return 'Open the job’s resource monitor to read its charts.'
    if observed.get('chart_job_id', origin['job_id']) != origin['job_id']:
        return 'The chart changed. Ask again from the requested job’s resource monitor.'
    named_jobs = set(re.findall(r'\bjob-[a-z0-9._-]+', text))
    if named_jobs and named_jobs != {origin['job_id'].casefold()}:
        return 'That chart belongs to a different job. Open the requested job’s resource monitor.'
    labels = {label for label, pattern in CHART_METRICS.items() if re.search(pattern, text)}
    if INTERVAL.search(text):
        return _chart_intervals(observed, origin, text, labels)
    if not re.search(r'\b(?:peak|maximum|max|highest)\b', text) or re.search(
            r'\b(?:bucket|interval|first|last|second|third|bar|point|when|yesterday|ago)\b', text):
        return 'Ask for the peak or a numbered interval, for example “read CPU chart interval 3”.'
    facts = observed.get('facts')
    lines = [f'{_text(item.get("label"))} — {_text(item.get("value"), 280)}'
             for item in facts[:40] if isinstance(item, dict) and item.get('section') == 'Job resource charts'
             and item.get('label') in labels and _text(item.get('value'))] if isinstance(facts, list) else []
    if not lines:
        return 'I couldn’t find that chart measurement in the visible resource monitor.'
    return f"From the visible charts for {origin['job_id']}\n" + '\n'.join(lines)


def _facts(observed, title, words=(), *, job_usage=False, visible_text=''):
    facts = observed.get('facts')
    lines = []
    for item in facts[:40] if isinstance(facts, list) else ():
        if not isinstance(item, dict):
            continue
        section, label, value = (_text(item.get(key)) for key in ('section', 'label', 'value'))
        if not label or not value:
            continue
        if job_usage and not re.search(r'\b(?:job|process|rss|observed cpu)\b', (section + ' ' + label).casefold()):
            continue
        if words and not any(word in (section + ' ' + label).casefold() for word in words):
            continue
        line = (section + ' · ' if section and section != label else '') + label + ' — ' + value
        if line not in lines:
            lines.append(line)
    if not lines and not words:
        sections = _overview_excerpt(observed, visible_text)
        if sections:
            return f'Visible text from {title}\n' + '\n'.join(sections)
    if not lines:
        return f'I couldn’t find {"that reading" if words else "any readable measurements"} on the visible {title} screen.'
    if observed.get('truncated'):
        lines.append('This answer covers a limited set of the visible readings.')
    return f'From {title}\n' + '\n'.join(lines)


def answer(question, observed, origin, *, visible_text=''):
    """These observations are for the on-screen answer only; they never enter a planner."""
    if not isinstance(observed, dict) or not isinstance(origin, dict):
        return None
    text = _question(question)
    disabled = _disabled_request(text)
    if WORKSPACE.search(text) or (disabled is None and ACTION.search(text)):
        return None
    table = _table_request(text)
    page = origin.get('page')
    explicit = VIEW.search(text)
    requested = RUN_WINDOW.fullmatch(text)
    window = None
    if requested:
        first = int(requested[1])
        window = first, int(requested[2]) if requested[2] else first+29
    intent = 'rows' if window else _run_intent(text)
    run_query = intent and (page == 'runs' and not origin.get('dialog') or (window or explicit) and 'run' in text)
    overview = OVERVIEW.fullmatch(text) or MONITOR.fullmatch(text)
    readings = READING.findall(text)
    metric = any(re.search(pattern, text) for pattern in CHART_METRICS.values())
    chart = re.match(r'(?:what|which|how|show|read|list)\b', text) and (
        CHART.search(text) and metric or INTERVAL.search(text) and origin.get('dialog') == 'usage')
    reading_query = readings and explicit and re.match(r'(?:what|which|how much|how many|show|list|read)\b', text)
    if disabled is None and not (run_query or overview or reading_query or chart or table):
        return None
    if observed.get('page') != page or (observed.get('dialog') or '') != (origin.get('dialog') or ''):
        return 'The screen changed before I could read it. Ask again from the current view.'
    if disabled is not None:
        return _disabled_answer(observed, disabled)
    if table:
        title = _text(origin.get('dialog') or PAGES.get(page), 80) or 'the current view'
        return _table_answer(observed.get('tables'), table, title)
    if chart:
        return _chart_answer(observed, origin, text)
    if run_query and (page != 'runs' or origin.get('dialog')):
        return f'You’re viewing {PAGES.get(page, "the workspace")}. Open the Runs list to ask about its visible rows.'
    runs = observed.get('runs')
    if run_query or overview and page == 'runs' and not origin.get('dialog'):
        return _runs(runs, intent != 'count', window)
    words = set(readings) if reading_query and not overview else set()
    job_usage = bool(reading_query and re.search(r'\bjob(?:s|-[a-z0-9._-]+)?\b', text) and words - {'job', 'jobs'})
    if job_usage:
        named = re.findall(r'\bjob-[a-z0-9._-]+', text)
        if (named and (len(set(named)) != 1 or named[0] != str(origin.get('job_id', '')).casefold())
                or not origin.get('job_id')):
            return 'I couldn’t identify measurements for that job on this screen. Open its resource monitor to read the displayed values.'
        words -= {'job', 'jobs'}
    if words & {'memory', 'ram'}:
        words.update(('memory', 'ram'))
    if words & {'resources', 'resource'}:
        words.update(('ram', 'memory', 'cpu', 'disk', 'swap', 'gpu', 'capacity', 'usage'))
    title = _text(origin.get('dialog') or PAGES.get(page), 80) or 'workspace'
    return _facts(observed, title, words, job_usage=job_usage, visible_text=visible_text)
