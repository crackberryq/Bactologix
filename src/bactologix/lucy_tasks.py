"""Run an ordered Lucy turn outside the Streamlit callback that receives it."""
from concurrent.futures import Future
from contextvars import ContextVar
import hashlib
import hmac
import secrets
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic

from . import lucy_aware, lucy_diagnostics
from .runs import input_read_progress

_slots = BoundedSemaphore(8)
_worker = ContextVar('lucy_worker', default=None)
_saves = {}
_lock = Lock()


def begin_draft(tool, sample):
    """The draft writer has started. A reconnect may now observe this specific save."""
    task = _worker.get()
    if not task:
        return None
    task['draft'] = {'tool': tool, 'sample': sample}
    with _lock:
        _saves[task['workspace'], task['id'], task['recovery']] = task
    return hashlib.sha256(task['recovery'].encode()).hexdigest()


def awareness():
    task = _worker.get()
    return task.get('awareness') if task else None


def plan_progress(stage):
    task = _worker.get()
    if task is not None:
        task['stage'] = stage


def _read_input(path, consumed, size):
    task = _worker.get()
    if task is not None:
        task['file'] = (path.name, consumed, size)


def _pending(task):
    progress = {'elapsed_seconds': int(monotonic() - task['started'])}
    if task.get('stage'):
        progress['stage'] = task['stage']
    if task.get('draft'):
        progress.update(**task['draft'], recovery=task['recovery'])
    if task.get('file'):
        name, consumed, size = task['file']
        progress.update(filename=name, consumed=consumed, size=size)
    return {'lucy_pending': task['id'], 'lucy_progress': progress, 'keep_modal': True}


def _recover(store, workspace, turn_id, key):
    """Read the live task or its atomic receipt without submitting any work."""
    if isinstance(key, str) and len(key) == 48 and key.isascii():
        with _lock:
            live = _saves.get((workspace, turn_id, key))
        if live:
            return live['future'].result() if live['future'].done() else _pending(live)
        record = store.get('lucy_draft_receipts', turn_id)
        proof = hashlib.sha256(key.encode()).hexdigest()
        if record and hmac.compare_digest(record.get('recovery_digest', ''), proof):
            rid, sample = record['run_id'], record['sample']
            run = store.get('runs', rid)
            context = {'last_run': rid, 'sample': sample}
            reply = {'context': context}
            if run:
                if record['tool'] == 'basis':
                    context.update(kind='output', source=run['parent'], choices=[run['parent']])
                else:
                    context.update(kind='isolate', choices=[sample])
                reply.update(text=f'Bactologix saved draft {rid} for {sample}. You can find it in Runs.', run_id=rid)
            else:
                reply['text'] = f'Bactologix saved draft {rid} for {sample}. That run has since been removed.'
            return {'lucy_reply': reply, 'keep_modal': True}
    raise ValueError('This Lucy session has ended. I could not verify the result. Check Runs before creating another draft.')


def handle(store, session, kind, payload, dispatch):
    turn_id = payload.get('request_id')
    if not isinstance(turn_id, str) or not turn_id or len(turn_id) > 160:
        raise ValueError('Lucy needs a valid message ID.')
    workspace = (str(store.home), store.channel)
    current = session.get('lucy-turn')
    if current and current['workspace'] != workspace:
        current = None
    if current and current['id'] == turn_id:
        future = current['future']
        if future.done():
            return future.result()
        return _pending(current)
    if kind == 'lucy_poll':
        return _recover(store, workspace, turn_id, payload.get('recovery'))
    if current and not current['future'].done():
        raise ValueError('Lucy is still working on the previous message.')
    if not _slots.acquire(blocking=False):
        raise ValueError('Lucy is busy. Please send your message again in a moment.')
    future = Future()
    task = {'workspace': workspace, 'id': turn_id, 'future': future, 'started': monotonic(),
            'recovery': secrets.token_hex(24)}

    log = lucy_diagnostics.session_log(session, store) if store.channel == 'dev' else None
    if log is not None:
        task['awareness'] = lucy_aware.session_state(store, session)

    def work():
        token = _worker.set(task)
        file_token = input_read_progress.set(_read_input)
        try:
            if log is None:
                result = dispatch(store, 'lucy_chat', payload)
            else:
                with lucy_diagnostics.turn(log, payload):
                    result = dispatch(store, 'lucy_chat', payload)
                    lucy_diagnostics.finished(result, task['started'])
            future.set_result(result)
        except Exception as exc:
            future.set_exception(exc)
        finally:
            with _lock:
                _saves.pop((workspace, turn_id, task['recovery']), None)
            input_read_progress.reset(file_token)
            _worker.reset(token)
            _slots.release()

    try:
        Thread(target=work, name='lucy-chat', daemon=True).start()
    except RuntimeError:
        _slots.release()
        raise
    session['lucy-turn'] = task
    return _pending(task)
