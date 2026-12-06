from bactologix import __version__, lucy_actions, lucy_screen_map, lucy_workspace_reads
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
    assert '7 unread' in ask(store, 'Any unread alerts in my notifications? Give me the number.')
    assert '7 unread' in ask(store, 'How many things in the little notification bell have I not read yet?')
    assert 'The notification badge shows 7.' in ask(store, 'What number should I see on the notification badge?')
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
    for query in (
        'What version of Bactologix am I using?',
        'Can you remind me of the exact Bactologix release installed here?',
        'Which build of the app am I on today?',
        'Which version am I currently using?',
        'Tell me the exact installed Bactologix version number.',
    ):
        assert __version__ in ask(store, query)
    citation = ask(store, 'How do I cite Bactologix?')
    assert __version__ in citation and 'github.com/crackberryq/Bactologix' in citation
    assert ask(store, 'Give me the citation for this Bactologix release.') == citation
    assert lucy_workspace_reads.answer(store, 'Tell me the exact installed HybAs version number.') is None
    assert lucy_workspace_reads.answer(store, 'Give me the citation for my assembly report.') is None


def test_notification_badge_matches_bounded_ui_label(tmp_path, monkeypatch):
    monkeypatch.setenv("BACTOLOGIX_CHANNEL", "dev")
    store = Store(tmp_path / 'workspace')
    question = 'What number should I see on the notification badge?'
    assert 'The notification bell shows no badge.' in ask(store, question)
    for i in range(100):
        store.put('notifications', str(i), dict(active=True, read=False, category='jobs'))
    answer = ask(store, question)
    assert '100 unread' in answer and 'The notification badge shows 99+.' in answer


def test_map_labels_the_recorded_build():
    version = lucy_screen_map.data()['app_version']
    assert version in lucy_screen_map.summary()
    page, _ = lucy_screen_map.page('', '', '', 0, 1)
    assert version in page
    assert version in lucy_screen_map.describe(lucy_screen_map.find()[0])
