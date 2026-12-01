"""Exercise the actual on-disk credential lifecycle without any real API keys."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from bactologix import lucy_credentials as credentials


@pytest.fixture
def profile(tmp_path, monkeypatch):
    home = tmp_path / 'researcher home'
    home.mkdir(mode=0o700)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'workspace/config'))
    return home / '.config' / 'bactologix-dev' / 'lucy-openai.key'


def test_restart_replace_and_remove_in_linux_user_profile(profile, monkeypatch):
    assert credentials.status()['available'] and not credentials.status()['saved']
    assert credentials.retrieve() is None and not profile.parent.exists()
    credentials.save('  sk-synthetic-first  ')
    assert stat.S_IMODE(profile.stat().st_mode) == 0o600
    assert stat.S_IMODE(profile.parent.stat().st_mode) == 0o700
    assert not Path(os.environ['XDG_CONFIG_HOME']).exists()
    status = credentials.status()
    assert status['saved'] and 'sk-synthetic' not in json.dumps(status)
    monkeypatch.setenv('PYTHONPATH', str(Path(credentials.__file__).resolve().parents[1]))
    # Read in another Python process with no process-scoped secret.
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    subprocess.run([sys.executable, '-c', 'from bactologix import lucy_credentials as c; '
                    'assert c.retrieve() == "sk-synthetic-first"'], check=True)
    credentials.save('sk-synthetic-second')
    assert credentials.retrieve() == 'sk-synthetic-second'
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'stable')
    assert credentials.retrieve() is None
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    credentials.remove()
    credentials.remove()
    assert not credentials.status()['saved'] and not profile.exists()


def test_refuses_insecure_file_and_redacts_errors(profile):
    credentials.save('sk-synthetic-private')
    profile.chmod(0o644)
    state = credentials.status()
    assert not state['available'] and '0600' in state['detail']
    with pytest.raises(credentials.CredentialError, match='0600'):
        credentials.retrieve()
    credentials.remove()
    target = profile.parent / 'unrelated'
    target.write_text('unrelated')
    profile.symlink_to(target)
    with pytest.raises(credentials.CredentialError):
        credentials.save('sk-synthetic-value')
    with pytest.raises(credentials.CredentialError):
        credentials.retrieve()
    credentials.remove()
    assert target.read_text() == 'unrelated'


def test_refuses_directory_symlink_and_insecure_directory(profile):
    credentials.save('sk-synthetic-private')
    profile.parent.chmod(0o755)
    assert '0700' in credentials.status()['detail']
    with pytest.raises(credentials.CredentialError):
        credentials.retrieve()
    elsewhere = profile.parent.with_name('elsewhere')
    profile.parent.rename(elsewhere)
    profile.parent.symlink_to(elsewhere, target_is_directory=True)
    assert not credentials.status()['available']
    with pytest.raises(credentials.CredentialError):
        credentials.save('sk-synthetic-change')
    with pytest.raises(credentials.CredentialError):
        credentials.remove()
    assert (elsewhere / profile.name).read_text() == 'sk-synthetic-private'


def test_interrupted_replace_preserves_previous_key(profile, monkeypatch):
    credentials.save('synthetic-original')

    def interrupted(*args, **kwargs):
        raise OSError('synthetic-private: do not include this diagnosis')

    monkeypatch.setattr(os, 'replace', interrupted)
    with pytest.raises(credentials.CredentialError) as error:
        credentials.save('synthetic-private')
    assert 'synthetic-private' not in str(error.value)
    assert credentials.retrieve() == 'synthetic-original'
    assert list(profile.parent.iterdir()) == [profile]


def test_concurrent_replace_never_yields_partial_values(profile):
    keys = ['sk-' + str(i) * 200 for i in range(1, 9)]
    credentials.save(keys[0])

    def replace(value):
        credentials.save(value)
        return credentials.retrieve()

    with ThreadPoolExecutor(max_workers=4) as pool:
        observed = list(pool.map(replace, keys))
    assert all(value in keys for value in observed)
    assert list(profile.parent.iterdir()) == [profile]


@pytest.mark.parametrize('value', ['', 'bad key', 'one\ntwo', 'x' * 4097])
def test_invalid_entry_preserves_existing_key(profile, value):
    credentials.save('sk-synthetic-working')
    with pytest.raises(credentials.CredentialError):
        credentials.save(value)
    assert credentials.retrieve() == 'sk-synthetic-working'
