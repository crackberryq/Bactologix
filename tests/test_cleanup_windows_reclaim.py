from pathlib import Path
from types import SimpleNamespace
import os
import subprocess

import pytest

from bactologix import storage_cleanup as cleanup, windows_reclaim as reclaim
from test_storage_cleanup import Store, no_worker_launch, plan, run_cleanup, sample, saved_run


def wsl(monkeypatch, root=None):
    if root:
        # The test runner may keep temporary files on a separate filesystem.
        monkeypatch.setattr(reclaim, 'os', SimpleNamespace(environ=os.environ, stat=lambda _: root.stat()))
    monkeypatch.setenv('WSL_DISTRO_NAME', 'Research Ubuntu')
    monkeypatch.setattr(reclaim.platform, 'release', lambda: '6.6.87-microsoft-standard-WSL2')


def volume(free, identity='windows:volume'):
    return {'id': identity, 'role': 'wsl_backing', 'kind': 'windows_host',
            'available_bytes': free, 'path': r'R:\My WSL'}


def test_cleanup_measures_windows_around_successful_deletion(tmp_path, monkeypatch):
    wsl(monkeypatch, tmp_path)
    store = Store(tmp_path / 'workspace')
    row = saved_run(store)
    root = Path(row['folder'])
    events = []

    def read(payload, mounts):
        assert payload == {'operation': 'discover', 'distribution': 'Research Ubuntu', 'backing_only': True}
        events.append(('read', root.exists()))
        return {'volumes': [volume(200 if root.exists() else 240)], 'errors': []}

    def trim(distribution, identity):
        events.append(('trim', root.exists()))
        assert distribution == 'Research Ubuntu' and identity
        receipts = store.all('storage_cleanup_receipts')
        assert receipts[0]['status'] == 'completed'
        return 'completed'

    monkeypatch.setattr(reclaim, '_windows_query', read)
    monkeypatch.setattr(reclaim, '_trim', trim)
    preview = plan(store, ('run', row['id']))
    assert events == []
    result = run_cleanup(store, preview)
    assert result['status'] == 'completed'
    assert events == [('read', True), ('trim', False), ('read', False)]
    observation = result['windows_reclaim']
    assert observation == {'distribution': 'Research Ubuntu', 'trim_status': 'completed',
                           'host_before_bytes': 200, 'host_after_bytes': 240, 'host_change_bytes': 40,
                           'host_label': r'R:\My WSL'}
    assert cleanup.receipt(store, result['id'])['windows_reclaim'] == observation


def test_partial_deletion_never_trims(tmp_path, monkeypatch):
    wsl(monkeypatch, tmp_path)
    store = Store(tmp_path / 'workspace')
    row = saved_run(store)
    monkeypatch.setattr(reclaim, '_backing_volume', lambda _: None)
    monkeypatch.setattr(reclaim, '_trim', lambda *_: pytest.fail('premature trim'))
    monkeypatch.setattr(cleanup, '_erase', lambda *_: (_ for _ in ()).throw(OSError('failed prune')))
    with pytest.raises(OSError, match='failed prune'):
        run_cleanup(store, plan(store, ('run', row['id'])))
    assert 'windows_reclaim' not in store.all('storage_cleanup_receipts')[0]


def test_skip_registration_only_and_other_filesystems(tmp_path, monkeypatch):
    wsl(monkeypatch)
    monkeypatch.setattr(reclaim, '_backing_volume', lambda *_: pytest.fail('irrelevant capacity query'))
    store = Store(tmp_path / 'workspace')
    row, raw = sample(store)
    result = run_cleanup(store, plan(store, ('sample_registration', row['id'])))
    assert 'windows_reclaim' not in result and raw.exists()
    assert reclaim.prepare([{'allocated_bytes': 8000, 'parent_stamp': [os.stat('/').st_dev + 1]}]) is None
    monkeypatch.delenv('WSL_DISTRO_NAME')
    monkeypatch.setattr(reclaim.platform, 'release', lambda: '6.12-generic')
    assert reclaim.prepare([{'allocated_bytes': 8000, 'parent_stamp': [os.stat('/').st_dev]}]) is None


@pytest.mark.parametrize('after, delta', [(volume(100), 0), (volume(80), -20),
                                         (volume(200, 'windows:different'), None), (None, None)])
def test_trim_is_distinct_from_host_capacity(monkeypatch, after, delta):
    monkeypatch.setattr(reclaim, '_trim', lambda *_: 'completed')
    monkeypatch.setattr(reclaim, '_backing_volume', lambda _: after)
    reading = reclaim.finish(('Research Ubuntu', '8:2', volume(100)))
    assert reading['trim_status'] == 'completed' and reading['host_change_bytes'] == delta
    if after and after['id'] != 'windows:volume':
        assert reading['host_before_bytes'] is None


@pytest.mark.parametrize('result, status', [(0, 'completed'), (1, 'unavailable'), (124, 'timeout'),
                                           (137, 'timeout'), (None, 'timeout')])
def test_trim_targets_registered_distro_and_is_bounded(monkeypatch, result, status):
    commands = []
    client = '/mnt/host/Windows/System32/wsl.exe'
    monkeypatch.setattr(reclaim.os, 'geteuid', lambda: 1000)
    monkeypatch.setattr(reclaim.shutil, 'which', lambda name: client)

    def run(args, **kwargs):
        assert kwargs['stdin'] == subprocess.DEVNULL and 0 < kwargs['timeout'] <= 135
        commands.append(args)
        if '/usr/bin/stat' in args:
            return SimpleNamespace(returncode=0, stdout=b'8:2\n')
        if result is None:
            raise subprocess.TimeoutExpired(args, 135)
        return SimpleNamespace(returncode=result)

    monkeypatch.setattr(reclaim.subprocess, 'run', run)
    assert reclaim._trim('Research Ubuntu', '8:2') == status
    base = [client, '--distribution', 'Research Ubuntu']
    assert commands == [[*base, '--exec', '/usr/bin/stat', '-c', '%d:%i', '/'],
                        [*base, '--user', 'root', '--exec', '/usr/bin/timeout', '--kill-after=5s',
                         '120s', '/usr/sbin/fstrim', '/']]


def test_wrong_distro_identity_and_unavailable_probe(monkeypatch):
    monkeypatch.setattr(reclaim.os, 'geteuid', lambda: 1000)
    monkeypatch.setattr(reclaim.shutil, 'which', lambda _: 'wsl.exe')

    def wrong_root(args, **_):
        assert '/usr/bin/fstrim' not in args
        return SimpleNamespace(returncode=0, stdout=b'17:1\n')

    monkeypatch.setattr(reclaim.subprocess, 'run', wrong_root)
    monkeypatch.setattr(reclaim, '_windows_query', lambda *_: (_ for _ in ()).throw(OSError('blocked')))
    assert reclaim.finish(('Research Ubuntu', '8:2', None)) == {
        'distribution': 'Research Ubuntu', 'trim_status': 'unavailable', 'host_label': None,
        'host_before_bytes': None, 'host_after_bytes': None, 'host_change_bytes': None}
