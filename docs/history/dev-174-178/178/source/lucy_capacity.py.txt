"""Admission and cancellation for local inference. Direct workspace reads stay available."""
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
import math
import os
from pathlib import Path
import sqlite3
import subprocess
from threading import Event, Thread
import time

from platformdirs import user_runtime_dir

from . import hardware, lucy_diagnostics


_STORE = ContextVar('lucy_capacity_store', default=None)
_COOLDOWN = 60
_POLL_SECONDS = 0.5
_RESERVE_MB = 2048
_MESSAGES = {
    'jobs': 'I’ve put local AI to sleep so Bactologix jobs have priority.',
    'memory': 'I’ve put local AI to sleep because available memory is low.',
    'pressure': 'I’ve put local AI to sleep while this computer is under heavy load.',
    'unknown': 'I’ve paused local AI until I can check workspace resources.',
    'recovering': 'I’m giving Bactologix a little more time. Local AI can wake on your next request once resources are free.',
    'busy': 'Another local AI request is in progress.',
    'ready': 'Local AI can run on demand.',
}


@contextmanager
def workspace(store):
    token = _STORE.set(store)
    try:
        yield
    finally:
        _STORE.reset(token)


def monitored():
    return _STORE.get() is not None


def _result(reason, retry=0):
    state = reason if reason in ('ready', 'busy') else 'sleeping'
    message = _MESSAGES[reason]
    if state != 'ready':
        message += ' You can still use the buttons and check progress. Please retry your request later.'
    return dict(state=state, reason=reason, message=message, retry_in_seconds=retry)


def _reservation(store):
    # Check a consistent queue snapshot without requesting the scheduler's write lock.
    from .queue import control
    with store.connect(timeout=0.05) as db:
        db.execute('BEGIN')
        paused = control(db)['paused']
        return db.execute(
            """SELECT 1 FROM jobs j LEFT JOIN job_queue q ON q.job_id=j.id
               WHERE j.status='running' OR
                     (j.status='queued' AND j.cancel=0 AND COALESCE(q.held,0)=0
                      AND (?=0 OR j.kind='workflow_unlock')) LIMIT 1""", (paused,)
        ).fetchone() is not None


def _pressure():
    # Linux pressure-stall percentages measure lost runnable time. WSL may omit PSI.
    for resource, category, threshold in (('memory', 'full', 10), ('io', 'full', 20), ('cpu', 'some', 80)):
        try:
            for line in Path('/proc/pressure', resource).read_text().splitlines():
                if line.startswith(category + ' avg10=') and float(line.split()[1].split('=')[1]) >= threshold:
                    return True
        except (OSError, ValueError, IndexError):
            continue
    return False


def _windows_low_memory():
    # Windows and guest RAM overlap. Never add them. The Windows probe runs only
    # on a model request, so opening a screen does not launch a subprocess.
    if not (os.environ.get('WSL_DISTRO_NAME') or os.environ.get('WSL_INTEROP')):
        return False
    from .isolate_assistant import _windows_program
    program = _windows_program('powershell.exe', 'WindowsPowerShell/v1.0/powershell.exe')
    if not program:
        return False
    command = (
        '$m=Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory -ErrorAction Stop;'
        '[Console]::WriteLine([int64]$m.AvailableMBytes);'
        '[Console]::WriteLine([int64]((([double]$m.CommitLimit)-$m.CommittedBytes)/1MB))'
    )
    try:
        result = subprocess.run([program, '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, timeout=2, check=True)
        physical, commit = map(int, result.stdout.split())
        return min(physical, commit) < _RESERVE_MB
    except (OSError, subprocess.SubprocessError, ValueError):
        # Low guest headroom and active jobs independently prevent inference.
        return False


def _mark(store, reason):
    stamp = store.home / 'logs' / '.lucy-last-pressure'
    try:
        age = max(0, time.time() - stamp.stat().st_mtime)
    except FileNotFoundError:
        age = math.inf
    if reason:
        if age >= 1:
            stamp.touch()
        return _result(reason)
    if age < _COOLDOWN:
        return _result('recovering', math.ceil(_COOLDOWN - age))
    return _result('ready')


def _availability(store, *, check_windows=False):
    try:
        if _reservation(store):
            return _mark(store, 'jobs')
        available = hardware.memory_capacity().get('available_mb')
        if available is None:
            return _result('unknown')
        if available < _RESERVE_MB or (check_windows and _windows_low_memory()):
            return _mark(store, 'memory')
        if _pressure():
            return _mark(store, 'pressure')
        return _mark(store, None)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        return _result('unknown')


@contextmanager
def _slot():
    # One model request per OS user, including other tabs, processes and workspaces.
    try:
        path = Path(user_runtime_dir('Bactologix', ensure_exists=True)) / 'lucy-model.lock'
        handle = path.open('a')
    except OSError:
        yield _result('unknown')
        return
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield _result('busy')
        except OSError:
            yield _result('unknown')
        else:
            yield _result('ready')


def status(store):
    state = _availability(store)
    if state['state'] != 'ready':
        return state
    with _slot() as slot:
        return slot


def _require(result):
    if result['state'] == 'ready':
        return
    from . import isolate_assistant, lucy_provider
    lucy_diagnostics.event('local_capacity', **result)
    lucy_provider.note_route(result['state'], result['message'])
    raise isolate_assistant.OllamaError(result['state'], 'local capacity', result['message'])


@contextmanager
def admission():
    store = _STORE.get()
    if store is None:
        yield
        return
    with _slot() as slot:
        _require(slot)
        _require(_availability(store, check_windows=True))
        from .isolate_assistant import OllamaError
        try:
            yield
        except OllamaError as exc:
            if exc.code == 'memory':
                try:
                    result = _mark(store, 'memory')
                except OSError:
                    result = _result('memory')
                _require(result)
            raise
        # Never deliver a model response after priority changed during inference.
        _require(_availability(store))


@contextmanager
def interruptible(cancel):
    """Disconnect only this request if the workspace needs capacity mid-generation."""
    store = _STORE.get()
    if store is None:
        yield
        return
    done = Event()
    blocked = []

    def watch():
        check_windows_at = time.monotonic() + 10
        while not done.wait(_POLL_SECONDS):
            check_windows = time.monotonic() >= check_windows_at
            if check_windows:
                check_windows_at = time.monotonic() + 10
            result = _availability(store, check_windows=check_windows)
            if result['state'] != 'ready' and not done.is_set():
                blocked.append(result)
                try:
                    cancel()
                except OSError:
                    pass  # The transport may already be closing.
                return

    _require(_availability(store))
    monitor = Thread(target=watch, name='lucy-capacity', daemon=True)
    monitor.start()
    try:
        yield
    finally:
        done.set()
        monitor.join()
        if blocked:
            _require(blocked[0])
