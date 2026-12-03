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
    return ' '.join(lucy_diagnostics._text(value, limit).replace('∕', '/').split())


def _question(value):
    text = ' '.join(value.casefold().replace('’', "'").replace("what's", 'what is').strip(' ?!.').split())
    return re.sub(r'^(?:(?:lucy|please|(?:could|can|would) you)[, ]+)+', '', text).strip()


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


def _chart_peaks(observed, origin, text):
    if observed.get('dialog') != 'usage' or not origin.get('job_id'):
        return 'Open the job’s resource monitor to read its charts.'
    named_jobs = set(re.findall(r'\bjob-[a-z0-9._-]+', text))
    if named_jobs and named_jobs != {origin['job_id'].casefold()}:
        return 'That chart belongs to a different job. Open the requested job’s resource monitor.'
    if not re.search(r'\b(?:peak|maximum|max|highest)\b', text) or re.search(
            r'\b(?:bucket|interval|first|last|second|third|bar|point|when|yesterday|ago)\b', text):
        return 'I can read the peak value and caption printed on each resource chart.'
    labels = {label for label, pattern in CHART_METRICS.items() if re.search(pattern, text)}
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
    if WORKSPACE.search(text) or ACTION.search(text):
        return None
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
    chart = CHART.search(text) and re.match(r'(?:what|which|how|show|read|list)\b', text) and any(
        re.search(pattern, text) for pattern in CHART_METRICS.values())
    reading_query = readings and explicit and re.match(r'(?:what|which|how much|how many|show|list|read)\b', text)
    if not (run_query or overview or reading_query or chart):
        return None
    if observed.get('page') != page or (observed.get('dialog') or '') != (origin.get('dialog') or ''):
        return 'The screen changed before I could read it. Ask again from the current view.'
    if chart:
        return _chart_peaks(observed, origin, text)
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
