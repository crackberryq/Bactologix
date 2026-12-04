from bactologix import __version__, lucy_actions, lucy_screen_map
from bactologix.store import Store


def ask(store, message):
    context = {'selection': 'original'}
    payload = dict(request_id='side-read', message=message, context=context, plan_id='pending')
    result = lucy_actions.handle(store, payload, None)['lucy_reply']
    assert result['screen_observation'] and result['context'] == context
    return result['text']


def test_unread_notifications_are_local_bounded_and_preserve_review(tmp_path, monkeypatch):
    monkeypatch.setenv("BACTOLOGIX_CHANNEL", "dev")
    store = Store(tmp_path / 'workspace')
    row = dict(active=True, read=False, category='jobs', body='Account alice@example.org')
    for n in range(7):
        store.put('notifications', str(n), dict(row, title=f'Notice {n}'))
    store.put('notifications', 'read', dict(row, read=True, title='Read notice'))
    store.put('notifications', 'old', dict(row, active=False, title='Old notice'))
    store.put('notifications', 'muted', dict(row, category='updates', title='Muted notice'))
    store.put('notification_state', 'preferences', {'updates': False})
    before = store.all('notifications')
    assert '10 saved, including 7 unread' in ask(store, 'How many unread notifications do I have?')
    page = ask(store, 'Read my unread alerts')
    assert 'Notice 6' in page and 'Notice 1' not in page and 'alice' not in page
    assert 'Read unread alerts 6 to 7' in page
    last = ask(store, 'Read unread alerts 6 to 7')
    assert 'Notice 1' in last and 'Notice 0' in last
    assert 'Choose up to 10' in ask(store, 'Read alerts 0')
    assert store.all('notifications') == before


def test_installed_version_and_citation_are_local(tmp_path, monkeypatch):
    monkeypatch.setenv("BACTOLOGIX_CHANNEL", "dev")
    store = Store(tmp_path / 'workspace')
    assert __version__ in ask(store, 'What version of Bactologix am I using?')
    citation = ask(store, 'How do I cite Bactologix?')
    assert __version__ in citation and 'github.com/crackberryq/Bactologix' in citation


def test_map_labels_the_recorded_build():
    version = lucy_screen_map.data()['app_version']
    assert version in lucy_screen_map.summary()
    page, _ = lucy_screen_map.page('', '', '', 0, 1)
    assert version in page
    assert version in lucy_screen_map.describe(lucy_screen_map.find()[0])
