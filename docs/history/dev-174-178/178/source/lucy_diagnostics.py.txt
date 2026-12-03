"""Bounded local observations for Lucy. No provider prompts, files, or settings payloads."""
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
from importlib.resources import files
import hashlib
import json
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from . import __version__

MAX_EVENTS = 800
MAX_BYTES = 2 * 1024 * 1024
MAX_CHAT = 100
_CURRENT = ContextVar('lucy_diagnostic_turn', default=None)
_LABELLED_SECRET = re.compile(
    r'''(?ix)\b(?:authorization|proxy-authorization|x-api-key|(?:openai[ _-]?)?api[ _-]?key|access[ _-]?token|'''
    r'''refresh[ _-]?token|password|passwd|passphrase|credentials?|secret|token|otp|cookie|private[ _-]?key)'''
    r'''["']?\s*(?:[=:]\s*|(?:is|was)\s+)(?:"[^"\n]*(?:"|$)|'[^'\n]*(?:'|$)|[^\n,;}]+)''')
_RAW_INPUT = re.compile(r'(?im)(?:^\s*>[^\n]*\n[ACDEFGHIKLMNPQRSTVWYXBZU*. -]{8,}\s*(?:\n|$)'
                        r'|@[^\n]+\n[ACGTNURYKMSWBDHV.-]{4,}\r?\n\+[^\n]*\r?\n[^\n]+'
                        r'|-----BEGIN [^\n]*PRIVATE KEY-----|data:[^\s,]*;base64,)')
_ARGUMENTS = frozenset('sample_id sample_ids run_id source_run_id source_run_ids reference_id tool sequence_id kind query area limit topic metric metrics left_step right_step source_step job_id build_id read_mode registered_folder by_sample show_paths pilot cores memory_mb stages catalog_id target_id settings'.split())


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def _text(value, limit=3200):
    if not isinstance(value, str):
        return ''
    value = value[:65536].encode('utf-8', errors='replace').decode('utf-8')
    if _RAW_INPUT.search(value):
        return '[file contents omitted]'
    # Redact before truncation, including a credential or path crossing the limit.
    value = re.sub(r'(?im)\b(?:set-cookie|cookie|proxy-authorization|authorization)\s*:\s*[^\r\n]+', '[redacted]', value)
    value = re.sub(r'(?i)\b(?:my |the )?(?:key|secret|password|passphrase|token)\s+(?:is |was )[^\n,;]+', '[redacted]', value)
    value = _LABELLED_SECRET.sub('[redacted]', value)
    value = re.sub(r'(?i)\b(?:bearer|basic)\s+[\w.+/=_-]+|\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]+', '[redacted]', value)
    value = re.sub(r'\b[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\b', '[redacted]', value)
    value = re.sub(r'\b[A-Za-z0-9+/]{96,}={0,2}', '[data omitted]', value)
    value = re.sub(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b', '[email]', value)
    value = re.sub(r'''(?i)(?:[a-z][a-z0-9+.-]*://)[^\s<>"']+''', '[url]', value)
    value = re.sub(r'''(?ix)(?:[A-Z]:[\\/]|\\\\[^\\\s]+\\|(?<![\w/])(?:~/|\.{1,2}/|/(?!/)))[^\r\n"'|<>;]*''', '[path]', value)
    value = re.sub(r'''(?i)(?<![\w.])(?:[\w.-]+[/\\])+[\w.-]+''', '[path]', value)
    value = re.sub(r'(?i)\b[\w.-]+\.(?:fa|fasta|fastq|fq|fna|faa|gbk|gbff|vcf|bam|sam|gff3?|bed)(?:\.gz)?\b', '[file]', value)
    return value[:limit] + ('…' if len(value) > limit else '')


def _ref(value):
    if not isinstance(value, str) or not value:
        return None
    # UI references are random 128-bit IDs. Never echo arbitrary client IDs.
    if re.fullmatch(r'[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}', value):
        return value
    return 'ref-' + hashlib.sha256(value.encode('utf-8', errors='replace')).hexdigest()[:16]


def _value(value, depth=0):
    if isinstance(value, str):
        return _text(value, 640)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth == 0 and isinstance(value, list):
        return [_value(item, 1) for item in value[:32]]
    return None


def _setting_values(settings):
    if not isinstance(settings, dict):
        return {}
    return {k: _value(v, 1) for k, v in list(settings.items())[:48]
            if isinstance(k, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,70}', k)
            and not re.search(r'(?i)key|token|secret|auth|passw|recover|cookie|credential|path|file|prompt|reasoning|thinking', k)}


def _rows(value, limit=12):
    return [row for row in value[:limit] if isinstance(row, dict)] if isinstance(value, list) else []


def steps(value):
    result = []
    for row in _rows(value):
        args = row.get('args')
        projected = {'action': _text(row.get('action'), 130)}
        if isinstance(args, dict):
            projected['args'] = {k: _setting_values(v) if k == 'settings' else _value(v)
                                 for k, v in args.items() if k in _ARGUMENTS}
        if row.get('read_mode'):
            projected['read_mode'] = _text(row['read_mode'], 80)
        if row.get('settings'):
            projected['settings'] = [{k: _value(setting[k]) for k in ('name','before','after','source','active') if k in setting}
                                     for setting in _rows(row['settings'], 40)]
        result.append(projected)
    return result


class SessionLog:
    def __init__(self, workspace):
        self.workspace = workspace
        self.id = uuid4().hex
        self.started = _now()
        self.lock = Lock()
        self.lines = deque()
        self.size = self.total = 0

    def append(self, kind, fields):
        with self.lock:
            number = self.total + 1
            row = {'event': kind, 'timestamp': _now(), 'seq': number, **fields}
            raw = json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            if len(raw) > 65536:
                row = {k: row[k] for k in ('event', 'timestamp', 'seq', 'turn_id', 'request_id') if k in row}
                raw = json.dumps(dict(row, detail_omitted='event exceeded size limit')).encode()
            self.total = number
            self.lines.append(raw)
            self.size += len(raw)
            while self.size > MAX_BYTES or len(self.lines) > MAX_EVENTS:
                self.size -= len(self.lines.popleft())

    def snapshot(self):
        with self.lock:
            return [line.decode('utf-8') for line in self.lines], self.total - len(self.lines)


def session_log(session, store):
    workspace = (str(store.home), store.channel)
    log = session.get('lucy-diagnostics')
    if log is None or log.workspace != workspace:
        log = SessionLog(workspace)
        session['lucy-diagnostics'] = log
    return log


def _event_value(value, depth=0):
    if isinstance(value, str):
        return _text(value)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    if depth < 6 and isinstance(value, list):
        return [_event_value(item, depth + 1) for item in value[:80]]
    if depth < 6 and isinstance(value, dict):
        return {key: _event_value(item, depth + 1) for key, item in value.items() if isinstance(key, str)}
    return None


def event(event_name, **fields):
    current = _CURRENT.get()
    if current:
        log, ids = current
        try:
            log.append(event_name, {**ids, **{k: _event_value(v)
                                        for k, v in fields.items() if v is not None}})
        except (ValueError, TypeError, RecursionError):
            # Malformed metadata cannot change whether a workspace action runs.
            log.append('detail_omitted', {**ids, 'source_event': event_name})


def routed(handler, answer):
    if answer is not None:
        event('route', handler=handler)
    return answer


def _control(value):
    if not isinstance(value, dict):
        return {}
    return {k: _text(value[k], 160) for k in ('op','id','run_action','run_id','job_id') if isinstance(value.get(k), str)}


def _reply(reply):
    if not isinstance(reply, dict):
        return
    preview = reply.get('plan_review')
    if isinstance(preview, dict):
        event('plan_preview', plan_id=_ref(preview.get('id')), steps=steps(preview.get('actions')),
              discussion=bool(reply.get('plan_discussion')))
    if reply.get('control'):
        event('control_proposed', **_control(reply['control']))
    for row in _rows(reply.get('plan_outcomes')):
        event('tool_result', source='displayed_receipt', action=row.get('action'), status=row.get('status'), result=row.get('text'))
    if reply.get('direct_action'):
        event('direct_command', action=reply['direct_action'])
    guided = reply.get('guided')
    if isinstance(guided, dict):
        event('guided_options', title=guided.get('title'),
              actions=[_text(a.get('id'), 130) for a in _rows(guided.get('actions'), 80)])
    if reply.get('sources'):
        event('sources', sources=[_text(r.get('id'), 160) for r in _rows(reply['sources'])])


@contextmanager
def turn(log, payload):
    ids = {'request_id': _ref(payload.get('request_id')), 'turn_id': _ref(payload.get('origin_turn_id') or payload.get('request_id'))}
    if cid := _ref(payload.get('conversation_id')):
        ids['conversation_id'] = cid
    token = _CURRENT.set((log, ids))
    start = monotonic()
    try:
        snapshot = payload.get('snapshot')
        context = payload.get('context')
        event('turn_started', message=payload.get('message') if isinstance(payload.get('message'), str) else None,
              mode=('cloud_question' if payload.get('cloud_question') is True else
                    'review' if payload.get('plan_mode') is True else 'classic'), plan_id=_ref(payload.get('plan_id')),
              page=_text(snapshot.get('page_id'), 130) if isinstance(snapshot, dict) else None,
              context=({k: _text(context[k], 130) for k in ('sample','last_run','mode','tool') if k in context}
                       if isinstance(context, dict) else {}))
        history = payload.get('history')
        if isinstance(history, list) and history and isinstance(history[-1], dict):
            observation = history[-1]
            event('browser_observation', **_control(observation),
                  status='reported_failure' if observation.get('ok') is False else 'reported',
                  outcome=_text(observation.get('outcome')))
        try:
            yield
        except Exception as exc:
            event('turn_failed', error_type=type(exc).__name__, error=str(exc), duration_ms=round(1000*(monotonic()-start)))
            raise
    finally:
        _CURRENT.reset(token)


def finished(result, started):
    reply = result.get('lucy_reply') if isinstance(result, dict) else None
    if isinstance(reply, dict):
        _reply(reply)
    event('turn_finished', reply=reply.get('text') if isinstance(reply, dict) else None,
          route=reply.get('route') if isinstance(reply, dict) else None,
          offer_cloud=reply.get('offer_cloud') if isinstance(reply, dict) else None,
          cloud_suggestion=reply.get('cloud_suggestion') if isinstance(reply, dict) else None,
          run_id=reply.get('run_id') if isinstance(reply, dict) else None,
          duration_ms=round(1000*(monotonic()-started)))


def model_result(stage, result, elapsed):
    if not _CURRENT.get() or not isinstance(result, dict):
        return
    fields = {k: _text(result[k], 640) for k in ('kind','tool','query') if isinstance(result.get(k), str)}
    if result.get('steps'):
        fields['steps'] = steps(result['steps'])
    if stage == 'selected_report_evidence' and isinstance(result.get('evidence_ids'), list):
        fields['evidence_ids'] = [
            ref for ref in result['evidence_ids'][:4] if isinstance(ref, str) and re.fullmatch(r'R[1-9][0-9]{0,5}', ref)
        ]
    if result.get('kind') in ('invalid','unavailable','unsupported','clarify'):
        fields['detail'] = _text(result.get('text'), 640)
    event('model_response', stage=stage, duration_ms=round(1000*elapsed), **fields)


@contextmanager
def model_call(provider, model):
    started = monotonic()
    event('model_call', provider=provider, model=model)
    try:
        yield
    except Exception as exc:
        event('model_call_finished', provider=provider, model=model, status='failed',
              error_type=type(exc).__name__, duration_ms=round(1000*(monotonic()-started)))
        raise
    else:
        event('model_call_finished', provider=provider, model=model, status='returned',
              duration_ms=round(1000*(monotonic()-started)))


@lru_cache(maxsize=1)
def _catalogue_digest():
    digest = hashlib.sha256()
    root = files('bactologix').joinpath('data')
    from .lucy_knowledge import SOURCES
    for name in SOURCES:
        digest.update(root.joinpath(name).read_bytes())
    return digest.hexdigest()


def export(session, store, request):
    """Produce the download only for the settings-independent local export gesture."""
    if not isinstance(request, dict) or not isinstance(request.get('id'), str) or not re.fullmatch('[a-f0-9]{32}', request['id']):
        return None
    export_id = request['id']
    if store.channel != 'dev':
        return {'id':export_id, 'error':'Lucy log export is available in the Dev workspace.'}
    turns = request.get('turns')
    if not isinstance(turns, list) or len(turns) > MAX_CHAT:
        return {'id':export_id, 'error':'Lucy could not export the displayed chat. Close and reopen Lucy to retry.'}
    log = session_log(session, store)
    events, dropped = log.snapshot()
    now = datetime.now(timezone.utc)
    total_turns = request.get('total_turns')
    dropped_turns = max(0, total_turns - len(turns)) if type(total_turns) is int else 0
    header = {'event':'session', 'schema_version':1, 'app_version':__version__, 'channel':store.channel,
              'session_id':log.id, 'started':log.started, 'exported_at':now.isoformat(timespec='milliseconds'),
              'catalogue_sha256':_catalogue_digest(), 'dropped_events':dropped, 'dropped_chat_turns':dropped_turns,
              'max_chat_turns':MAX_CHAT}
    lines = [json.dumps(header), *events]
    for row in _rows(turns, MAX_CHAT):
        lines.append(json.dumps({'event':'chat_turn', 'turn_id':_ref(row.get('id')), 'request_id':_ref(row.get('transport_id')),
                                 'message':_text(row.get('message'),2000), 'reply':_text(row.get('reply')),
                                 'status':_text(row.get('status'),24)}, ensure_ascii=False))
    return {'id':export_id, 'name':f"Lucy-log-{now.strftime('%Y%m%d-%H%M%SZ')}.jsonl",
            'text':'\n'.join(lines)+'\n', 'type':'application/x-ndjson'}
