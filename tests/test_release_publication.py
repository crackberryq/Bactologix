"""Software-only checks for the release gate consumed by the in-app updater."""
import copy
import hashlib
import importlib.util
import json
import io
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from test_updates import wheel_bytes

spec = importlib.util.spec_from_file_location('publisher', Path(__file__).parents[1] / 'scripts/publish_release.py')
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)
VERSION = '99.0.0a1'
COMMIT = 'a' * 40


@pytest.fixture
def publication(tmp_path, monkeypatch):
    (tmp_path / 'pyproject.toml').write_text(f'[project]\nname="bactologix"\nversion="{VERSION}"\n')
    (tmp_path / 'CHANGELOG.md').write_text(f'# Releases\n\n## {VERSION} — Test\n\n- Software release.\n')
    dist = tmp_path / 'dist'
    dist.mkdir()
    (dist / f'bactologix-{VERSION}-py3-none-any.whl').write_bytes(wheel_bytes())
    (dist / f'bactologix-{VERSION}.tar.gz').write_bytes(b'software fixture')
    state = {'release': None, 'calls': [], 'bad_digest': False, 'ref': None}

    def api(path, method='GET', payload=None, content=None):
        state['calls'].append((path, method, copy.deepcopy(payload)))
        if method == 'GET':
            if '/git/ref/' in path:
                return state['ref']
            return copy.deepcopy(state['release'])
        if method == 'POST' and content is None:
            state['release'] = {**payload, 'id': 77, 'assets': []}
        elif method == 'POST':
            name = parse_qs(urlsplit(path).query)['name'][0]
            state['release']['assets'].append({
                'id': len(state['release']['assets']) + 1, 'name': name, 'state': 'uploaded',
                'size': len(content), 'digest': 'sha256:' + ('0' * 64 if state['bad_digest'] else hashlib.sha256(content).hexdigest()),
                'browser_download_url': f'https://github.com/{publisher.REPO}/releases/download/untagged-123abc/{name}'})
        elif method == 'PATCH':
            state['release'].update(payload)
            if payload.get('draft') is False:
                for asset in state['release']['assets']:
                    asset['browser_download_url'] = f'https://github.com/{publisher.REPO}/releases/download/{state["release"]["tag_name"]}/{asset["name"]}'
        else:
            pytest.fail('Unexpected publication action')
        return copy.deepcopy(state['release'])

    monkeypatch.setattr(publisher, 'github', api)
    return tmp_path, dist, state


def test_publish_stays_draft_until_all_assets_are_verified(publication):
    root, dist, state = publication
    record = publisher.publish(root, dist, COMMIT)
    assert record['available'] and record['version'] == VERSION
    assert state['release']['target_commitish'] == COMMIT
    assert state['release']['prerelease'] and not state['release']['draft']
    assert len(state['release']['assets']) == 3
    assert [method for _, method, _ in state['calls']][-2:] == ['GET', 'PATCH']
    assert state['calls'][2][2]['draft'] is True
    assert 'Refresh releases' in state['release']['body']
    # An existing published release is never overwritten, even by a rebuilt artifact.
    before = copy.deepcopy(state['release'])
    state['calls'].clear()
    publisher.publish(root, dist, COMMIT)
    assert state['release'] == before
    assert all(method == 'GET' for _, method, _ in state['calls'])


def test_checksum_mismatch_cannot_publish(publication):
    root, dist, state = publication
    state['bad_digest'] = True
    with pytest.raises(ValueError, match='checksum/size'):
        publisher.publish(root, dist, COMMIT)
    assert state['release']['draft']
    assert not any(method == 'PATCH' for _, method, _ in state['calls'])


def test_wrong_tag_commit_cannot_publish(publication):
    root, dist, state = publication
    state['ref'] = {'object': {'type': 'commit', 'sha': 'b' * 40}}
    with pytest.raises(ValueError, match='tag targets a different commit'):
        publisher.publish(root, dist, COMMIT)
    assert all(method == 'GET' for _, method, _ in state['calls'])


def test_existing_draft_cannot_be_retargeted(publication):
    root, dist, state = publication
    state['release'] = {'draft': True, 'target_commitish': 'b' * 40}
    with pytest.raises(ValueError, match='draft targets a different commit'):
        publisher.publish(root, dist, COMMIT)
    assert all(method == 'GET' for _, method, _ in state['calls'])


def test_wrong_wheel_version_cannot_upload(publication):
    root, dist, state = publication
    (dist / f'bactologix-{VERSION}-py3-none-any.whl').write_bytes(wheel_bytes('98.0.0a1'))
    with pytest.raises(ValueError, match='identity'):
        publisher.publish(root, dist, COMMIT)
    assert not state['calls']


def test_recover_verified_original_draft_without_replacing_assets(publication):
    root, dist, state = publication
    publisher.publish(root, dist, COMMIT)
    state['release']['draft'] = True
    original = copy.deepcopy(state['release']['assets'])
    (root / 'scripts').mkdir()
    (root / 'scripts/release-recovery.json').write_text(json.dumps({
        'release_id': 77, 'version': VERSION, 'commit': COMMIT,
        'assets': publisher.receipts([p for p in dist.iterdir() if p.name != 'packages.zip'])}))
    state['calls'].clear()
    record = publisher.publish(root, dist, 'b' * 40)
    assert record['available'] and state['release']['target_commitish'] == COMMIT
    assert state['release']['assets'] == original
    assert not any(method == 'POST' for _, method, _ in state['calls'])


def test_temporary_draft_url_cannot_point_to_another_repository(publication):
    root, dist, state = publication
    publisher.publish(root, dist, COMMIT)
    state['release']['draft'] = True
    state['release']['assets'][0]['browser_download_url'] = 'https://github.com/other/repo/releases/download/untagged-123abc/wheel.whl'
    with pytest.raises(ValueError, match='updater would reject'):
        publisher.verify_assets(state['release'], list(dist.iterdir()), VERSION)


def test_canonical_alpha_release_name_and_notes(publication):
    root, dist, state = publication
    (root/'CHANGELOG.md').write_text(f'# Changelog\n\n## Bactologix {VERSION} — Alpha\n\n- Canonical release notes.\n')
    publisher.publish(root, dist, COMMIT)
    assert state['release']['name'] == f'Bactologix {VERSION} — Alpha'
    assert state['release']['tag_name'] == 'v' + VERSION
    assert 'Canonical release notes.' in state['release']['body']


@pytest.mark.parametrize('version,ref,accepted', [
    ('99.0.0a1', 'refs/heads/main', True),
    ('99.0.0a1.dev1', 'refs/heads/development', True),
    ('99.0.0a1.dev1', 'refs/heads/main', False),
    ('99.0.0a1', 'refs/heads/development', False),
    ('99.0.0a1.dev1', 'refs/heads/feature/dev', False),
    ('99.0.0a1', 'refs/tags/v99.0.0a1', False),
    ('99.0.0a1', None, False),
])
def test_publication_requires_matching_branch_and_version(publication, version, ref, accepted):
    root, _, state = publication
    (root / 'pyproject.toml').write_text(f'[project]\nname="bactologix"\nversion="{version}"\n')
    if accepted:
        assert str(publisher.validate_publication_context(root, publisher.REPO, ref)) == version
    else:
        with pytest.raises(ValueError, match='must be published'):
            publisher.validate_publication_context(root, publisher.REPO, ref)
    with pytest.raises(ValueError, match='repository'):
        publisher.validate_publication_context(root, 'another/repository', ref)
    assert not state['calls']


def test_dev_publication_cannot_be_selected_by_legacy_regular_installers(publication, tmp_path, monkeypatch):
    from packaging.version import InvalidVersion, Version
    from bactologix import updates
    root, dist, state = publication
    version = '99.0.0a1.dev1'
    content = wheel_bytes(version)
    (root / 'pyproject.toml').write_text(f'[project]\nname="bactologix"\nversion="{version}"\n')
    (root / 'CHANGELOG.md').write_text(f'## {version} — Dev\n\nIndependent Dev release.\n')
    (dist / f'bactologix-{version}-py3-none-any.whl').write_bytes(content)
    (dist / f'bactologix-{version}.tar.gz').write_bytes(b'development source fixture')
    (root / 'scripts/windows').mkdir(parents=True)
    (root / 'src/bactologix').mkdir(parents=True)
    source_root = Path(__file__).resolve().parents[1]
    for name in ['scripts/dev_job_check.py', 'src/bactologix/queue.py', 'src/bactologix/supervision.py']:
        (root / name).write_bytes((source_root / name).read_bytes())
    (dist / 'Bactologix-Windows.zip').write_bytes(b'regular installer must not be published')
    (dist / 'Bactologix-Dev-Windows.zip').write_bytes(b'dev installer fixture')
    # This test isolates asset naming; native payload/source verification has
    # its own tests, including the exact Dev wheel and wrong-channel rejection.
    (root / 'scripts/build_windows_executable.py').write_text(
        "def verify_build(root, dist, commit, version, channel, wheel):\n"
        "    assert channel == 'dev' and wheel.name == f'bactologix-{version}-py3-none-any.whl'\n"
        "    return [dist / 'Bactologix-Dev-Setup.exe', dist / 'Bactologix-Dev-Setup.build.json']\n")
    (dist / 'Bactologix-Dev-Setup.exe').write_bytes(b'inert native fixture')
    (dist / 'Bactologix-Dev-Setup.build.json').write_text('{}')
    record = publisher.publish(root, dist, COMMIT)
    release = state['release']
    assert release['tag_name'] == 'dev-v' + version
    assert release['name'] == f'Bactologix Dev {version} — Development'
    names = {asset['name'] for asset in release['assets']}
    assert names == {f'Bactologix-Dev-{version}.whl', f'bactologix-{version}.tar.gz', 'Bactologix-Dev-Windows.zip', 'Bactologix-Dev-Setup.exe', 'Bactologix-Dev-Setup.build.json', 'Bactologix-Dev-Job-Check.pyz', 'SHA256SUMS'}
    assert 'Bactologix-Windows.zip' not in names
    # Frozen a85 updater tag parsing and installer wheel-asset eligibility.
    with pytest.raises(InvalidVersion):
        Version(release['tag_name'].removeprefix('v'))
    assert not any(a['name'].startswith('bactologix-') and a['name'].endswith('-py3-none-any.whl') for a in release['assets'])
    assert record['available'] and record['wheel_name'] == f'bactologix-{version}-py3-none-any.whl'
    assert record['wheel_url'].endswith(f'/Bactologix-Dev-{version}.whl')
    response = io.BytesIO(content); response.url = record['wheel_url']
    monkeypatch.setattr(updates, 'urlopen', lambda *a, **k: response)
    download = updates.download_wheel(record, tmp_path)
    assert download.name == record['wheel_name'] and download.read_bytes() == content
    assert updates.release_record({**release, 'tag_name': 'dev-v99.0.0a1'}) is None


def test_dev_publication_requires_dev_bundle_even_if_regular_bundle_exists(publication):
    root, dist, state = publication
    version = '99.0.0a1.dev1'
    (root / 'pyproject.toml').write_text(f'[project]\nname="bactologix"\nversion="{version}"\n')
    (dist / f'bactologix-{version}-py3-none-any.whl').write_bytes(wheel_bytes(version))
    (dist / f'bactologix-{version}.tar.gz').write_bytes(b'source')
    (root / 'scripts/windows').mkdir(parents=True)
    (dist / 'Bactologix-Windows.zip').write_bytes(b'regular installer')
    with pytest.raises(ValueError, match='bundle is required'):
        publisher.publish(root, dist, COMMIT)
    assert all(method == 'GET' for _, method, _ in state['calls'])


def test_windows_release_requires_native_executable_receipt(publication):
    root, dist, state = publication
    (root / 'scripts/windows').mkdir(parents=True)
    source = Path(__file__).parents[1] / 'scripts/build_windows_executable.py'
    (root / 'scripts/build_windows_executable.py').write_bytes(source.read_bytes())
    (dist / 'Bactologix-Windows.zip').write_bytes(b'inert ZIP fixture')
    with pytest.raises(ValueError, match='executable, build receipt and ZIP'):
        publisher.publish(root, dist, COMMIT)
    assert not any(method in {'POST', 'PATCH'} for _, method, _ in state['calls'])


def test_portable_job_check_keeps_unknown_processes_blocked_until_verified_restart(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    from bactologix import supervision
    from bactologix.store import Store

    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('BACTOLOGIX_DEV_HOME', str(tmp_path / 'dev'))
    store = Store()
    jid = store.submit('smoke', {})
    store.claim()
    supervision.save(store, jid, {'job_id': jid, 'identities': [{'pid': 399999999, 'created': 1}],
                                  'ownership_complete': False, 'cleanup_confirmed': False}, 'process')
    root = Path(__file__).resolve().parents[1]
    archive = publisher.build_dev_job_check(root, tmp_path)
    original = archive.read_bytes()
    assert publisher.build_dev_job_check(root, tmp_path).read_bytes() == original

    # Simulate a kernel restart only in the test subprocess, preserving the receipt.
    (tmp_path / 'sitecustomize.py').write_text(
        'import os, pathlib\n'
        'original = pathlib.Path.read_text\n'
        'def read(path, *args, **kwargs):\n'
        '    if str(path) == "/proc/sys/kernel/random/boot_id": return os.environ["TEST_BOOT_ID"]\n'
        '    if str(path) == "/etc/machine-id": return "a" * 32\n'
        '    return original(path, *args, **kwargs)\n'
        'pathlib.Path.read_text = read\n')
    env = {**os.environ, 'PYTHONPATH': os.pathsep.join([str(tmp_path), str(root / 'src')])}
    def check(boot):
        return subprocess.check_output([sys.executable, str(archive), jid], text=True,
                                       env={**env, 'TEST_BOOT_ID': boot * 32})
    assert 'This boot is recorded' in check('1')
    assert 'This boot is recorded' in check('1')
    assert store.job(jid)['status'] == 'running'
    assert 'interrupted' in check('2')
    assert store.job(jid)['status'] == 'interrupted' and store.queue_snapshot()['paused']
