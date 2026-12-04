"""Evidence and optional end-to-end checks for the disposable Lucy test browser."""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path

import pytest


spec = spec_from_file_location('lucy_check_browser', Path(__file__).resolve().parents[1] /
                               'scripts/lucy_checks/background/browser.py')
browser = module_from_spec(spec)
spec.loader.exec_module(browser)


def test_browser_routes_distinguish_mode_from_actual_use():
    assert browser._evidence('', [])['route'] == 'unknown'
    plain = [dict(trace=[dict(event='turn_finished')], proposal=False)]
    assert browser._evidence('', plain)['route'] == 'basic'
    assert browser._evidence('Local sleeping', plain)['route'] == 'sleeping'
    observed = browser._evidence('', [dict(proposal=True, trace=[
        dict(event='model_call', provider='ollama'),
        dict(event='model_call_finished', status='failed'),
        dict(event='model_call', provider='ollama'),
        dict(event='model_call_finished', status='returned'),
    ])])
    assert observed['proposal'] and observed['route'] == 'ollama'
    assert (observed['model_attempts'], observed['model_returns']) == (2, 1)


@pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                    reason='Optional real Chromium check')
def test_background_browser_uses_chat_and_keeps_alert_unread(tmp_path, monkeypatch):
    import bactologix
    from bactologix.store import Store

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('BACTOLOGIX_DEV_HOME', str(tmp_path/'workspace'))
    monkeypatch.setenv('PLAYWRIGHT_BROWSERS_PATH',
                       os.getenv('PLAYWRIGHT_BROWSERS_PATH', str(Path.home()/'.cache/ms-playwright')))
    monkeypatch.setenv('HOME', str(tmp_path))
    store = Store()
    store.put('settings', 'lucy-chat-provider', 'offline')
    store.put('notifications', 'example', dict(id='example', category='jobs', title='Test notice',
              body='Synthetic check', active=True, read=False, desktop_attempted=True))
    with browser.session('basic', Path(bactologix.__file__).with_name('app.py'), 30) as ask:
        answer = ask('How many unread notifications do I have?')
        assert answer['status'] == 'done' and '1 unread' in answer['text']
        assert answer['route'] == 'basic' and answer['trace']
        assert answer['model_attempts'] == answer['model_returns'] == 0
        with pytest.raises(ValueError, match='Approval'):
            ask('approve')
        assert 'Test notice' in ask('Read alerts 1')['text']
    assert not store.get('notifications', 'example')['read'] and not store.jobs()
