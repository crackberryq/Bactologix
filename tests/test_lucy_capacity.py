from io import BytesIO
import json
import os
from threading import Event
from types import SimpleNamespace

import pytest

from bactologix import isolate_assistant as local, lucy_capacity as capacity, lucy_provider
from bactologix.store import Store


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv('BACTOLOGIX_LUCY_MODEL', raising=False)
    monkeypatch.delenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', raising=False)
    monkeypatch.delenv('WSL_DISTRO_NAME', raising=False)
    monkeypatch.delenv('WSL_INTEROP', raising=False)
    monkeypatch.setattr(capacity, 'user_runtime_dir', lambda *a, **kw: str(tmp_path))
    monkeypatch.setattr(capacity.hardware, 'memory_capacity', lambda: {'available_mb': 8192})
    monkeypatch.setattr(capacity, '_pressure', lambda: False)
    return Store(tmp_path / 'workspace')


def job(store, state='queued', held=False, paused=False):
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO jobs(id,kind,status,payload,created) VALUES ('job-demo','demo',?,'{}','now')", (state,))
        db.execute("INSERT OR REPLACE INTO job_queue VALUES ('job-demo',1,?)", (held,))
    store.put('queue', 'control', {'paused': paused})


def test_queue_reserves_capacity_without_waking_or_replaying(store, monkeypatch):
    calls = []
    routes = []
    monkeypatch.setattr(local, '_ollama_post', lambda endpoint, data: calls.append(data) or {'response': '{}'})
    monkeypatch.setattr(lucy_provider, 'note_route', lambda *args: routes.append(args))
    job(store, held=True)
    assert capacity.status(store)['state'] == 'ready'
    job(store, paused=True)
    assert capacity.status(store)['state'] == 'ready'
    job(store)
    assert capacity.status(store)['reason'] == 'jobs'
    with capacity.workspace(store):
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('hello')
        assert exc.value.code == 'sleeping' and routes[-1][0] == 'sleeping'
        job(store, 'running', paused=True)
        assert capacity.status(store)['reason'] == 'jobs'
        job(store, 'succeeded')
        cooldown = capacity.status(store)
        assert cooldown['reason'] == 'recovering' and 0 < cooldown['retry_in_seconds'] <= 60
        stamp = store.home / 'logs' / '.lucy-last-pressure'
        os.utime(stamp, (1, 1))
        assert capacity.status(store)['state'] == 'ready'
        assert not calls
        assert local.local_json('fresh request') == {}
        assert len(calls) == 1 and calls[0]['keep_alive'] == 0
        assert routes[-1] == ('ollama',)


def test_nonblocking_lease_and_stale_generation_rejection(store, monkeypatch):
    def race(endpoint, data):
        assert capacity.status(store)['state'] == 'busy'
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('another window')
        assert exc.value.code == 'busy'
        job(store, 'running')
        return {'response': '{"kind":"late"}'}

    monkeypatch.setattr(local, '_ollama_post', race)
    with capacity.workspace(store):
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('interrupted')
        assert exc.value.code == 'sleeping'
    assert not capacity.monitored()


def test_unknown_and_low_memory_block_local_only(store, monkeypatch):
    monkeypatch.setattr(capacity.hardware, 'memory_capacity', lambda: {})
    assert capacity.status(store)['reason'] == 'unknown'
    monkeypatch.setattr(capacity.hardware, 'memory_capacity', lambda: {'available_mb': 300})
    assert capacity.status(store)['reason'] == 'memory'
    assert store.get('settings', 'lucy-chat-provider') is None


def test_windows_commit_pressure_prevents_sending_prompt(store, monkeypatch):
    monkeypatch.setenv('WSL_DISTRO_NAME', 'Ubuntu-22.04')
    monkeypatch.setattr(local, '_windows_program', lambda *a: 'powershell.exe')
    monkeypatch.setattr(capacity.subprocess, 'run', lambda *a, **kw: SimpleNamespace(stdout=b'8000\r\n256\r\n'))
    monkeypatch.setattr(local, '_ollama_post', lambda *a: pytest.fail('No prompt may be sent under pressure'))
    with capacity.workspace(store):
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('private request')
        assert exc.value.code == 'sleeping'


def test_mid_generation_yield_disconnects_only_owned_request(store, monkeypatch):
    cancelled = Event()

    class Connection:
        def __init__(self, *args, **kwargs):
            self.sock = SimpleNamespace(shutdown=lambda how: cancelled.set())

        def connect(self):
            pass

        def request(self, method, path, payload, headers):
            assert method == 'POST' and path == '/api/generate'
            assert json.loads(payload)['keep_alive'] == 0
            job(store)

        def getresponse(self):
            assert cancelled.wait(3)
            raise ConnectionError('client disconnected')

        def close(self):
            pass

    monkeypatch.setattr(capacity, '_POLL_SECONDS', 0.01)
    monkeypatch.setattr(local, '_windows_program', lambda *a: None)
    monkeypatch.setattr(local, 'HTTPConnection', Connection)
    events = []
    monkeypatch.setattr(capacity.lucy_diagnostics, 'event', lambda kind, **kw: events.append((kind, kw)))
    monkeypatch.setattr(local, 'urlopen', lambda req, timeout: BytesIO(b'{"models":[]}'))
    with capacity.workspace(store):
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('hello')
        assert exc.value.code == 'sleeping'
    assert cancelled.is_set() and capacity.status(store)['reason'] == 'jobs'
    assert ('local_release', {'observation': 'empty', 'resident_count': 0}) in events


def test_explicit_4k_override_remains_supported(monkeypatch):
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'gemma4:e2b')
    monkeypatch.setenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', '4096')
    settings = local.model_settings()
    assert settings.enabled and settings.context_tokens == 4096


def test_interrupted_windows_client_cannot_return_or_unload_shared_model(store, monkeypatch):
    killed = Event()
    events = []

    class Client:
        returncode = 0

        def __init__(self, args, **kwargs):
            assert args[0] == 'curl.exe' and args[-1].endswith('/api/generate')

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def kill(self):
            killed.set()

        def communicate(self, payload, timeout):
            assert json.loads(payload)['keep_alive'] == 0
            job(store, 'running')
            assert killed.wait(3)
            return b'{"response":"{}"}\n200', b''

    def inspect(args, timeout, **kwargs):
        assert args[-1].endswith('/api/ps') and '--data-binary' not in args and timeout <= 2
        return SimpleNamespace(stdout=b'{"models":[{"name":"other-private-model"}]}')

    monkeypatch.setattr(capacity, '_POLL_SECONDS', 0.01)
    monkeypatch.setattr(local, '_windows_program', lambda *a: 'curl.exe')
    monkeypatch.setattr(local.subprocess, 'Popen', Client)
    monkeypatch.setattr(local.subprocess, 'run', inspect)
    monkeypatch.setattr(capacity.lucy_diagnostics, 'event', lambda kind, **kw: events.append((kind, kw)))
    with capacity.workspace(store):
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('hello')
        assert exc.value.code == 'sleeping'
    assert ('local_release', {'observation': 'models_resident', 'resident_count': 1}) in events
    assert 'other-private-model' not in str(events)


def test_ollama_memory_rejection_starts_cooldown(store, monkeypatch):
    def rejected(*args):
        raise local.OllamaError('memory', 'test', 'insufficient memory')

    monkeypatch.setattr(local, '_ollama_post', rejected)
    with capacity.workspace(store):
        with pytest.raises(local.OllamaError) as exc:
            local.local_json('hello')
        assert exc.value.code == 'sleeping'
    assert capacity.status(store)['reason'] == 'recovering'


def test_worker_process_observes_lease_and_shared_cooldown(store, monkeypatch):
    from pathlib import Path
    import subprocess
    import sys

    monkeypatch.setenv('PYTHONPATH', str(Path(capacity.__file__).resolve().parents[1]))

    check = """
import sys
from pathlib import Path
from bactologix import lucy_capacity as capacity
from bactologix.store import Store
capacity.user_runtime_dir = lambda *a, **kw: str(Path(sys.argv[1]).parent)
capacity.hardware.memory_capacity = lambda: {'available_mb': 8192}
capacity._pressure = lambda: False
print(capacity.status(Store(Path(sys.argv[1])))['reason'])
"""

    def other_worker():
        return subprocess.check_output(
            [sys.executable, '-c', check, str(store.home)], text=True, timeout=10
        ).strip()

    with capacity.workspace(store), capacity.admission():
        assert other_worker() == 'busy'
    assert other_worker() == 'ready'
    job(store)
    assert capacity.status(store)['reason'] == 'jobs'
    job(store, 'succeeded')
    assert other_worker() == 'recovering'


def test_sustained_pressure_and_unreadable_queue(store, monkeypatch):
    import sqlite3

    monkeypatch.setattr(capacity, '_pressure', lambda: True)
    assert capacity.status(store)['reason'] == 'pressure'

    def locked(timeout):
        assert timeout <= 0.05
        raise sqlite3.OperationalError('locked')

    monkeypatch.setattr(store, 'connect', locked)
    assert capacity.status(store)['reason'] == 'unknown'
