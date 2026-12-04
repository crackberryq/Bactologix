import os

import pytest

from bactologix.store import Store
from test_browser import render_component
from test_browser_lucy_controls import workspace_turns
from test_native import installation, sample, workspace


browser_checks = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                     reason='Enable Chromium acceptance checks')


@browser_checks
def test_offpage_navigation_to_registered_report_form_and_queue(tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL','off')
    store = Store(tmp_path/'workspace')
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width':1440,'height':900})
        render_component(page,store)
        page.get_by_role('button',name='Open Lucy assistant').click()
        panel = page.get_by_role('dialog',name='Lucy',exact=True)
        say = workspace_turns(page,store,panel,panel.get_by_role('textbox',name='Message Lucy'))
        reply, commands = say('Set the report label to Pilot report')
        form = page.locator('[data-modal-kind="register-report"]')
        assert form.count() == 1, reply
        expect(form.locator('#report-name')).to_have_value('Pilot report')
        assert 'register_report' not in commands and not store.all('reports')
        blocked, _ = say('Pause the queue')
        assert 'outside the current dialog' in blocked and form.is_visible()
        say('Click Close dialog')
        reply, commands = say('Pause the queue')
        assert 'confirm' in reply.lower() and 'queue_control' not in commands, reply
        assert not store.queue_snapshot()['paused']
        say('cancel')
        assert not store.queue_snapshot()['paused']
        browser.close()


@browser_checks
def test_sequence_chat_native_launch_waits_for_exact_confirmation(workspace, installation, sample, monkeypatch):
    from playwright.sync_api import sync_playwright
    from bactologix import engine
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL','off')
    monkeypatch.setattr(engine, 'launch_worker', lambda _: None)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width':1440,'height':900})
        render_component(page,workspace)
        page.get_by_role('button',name='Open Lucy assistant').click()
        panel = page.get_by_role('dialog',name='Lucy',exact=True)
        say = workspace_turns(page,workspace,panel,panel.get_by_role('textbox',name='Message Lucy'))
        assert 'Which pipelines' in say('Create a pipeline')[0]
        assert 'Which registered samples' in say('HybAs')[0]
        reviewed, _ = say(sample['id'])
        assert 'Save this sequence draft?' in reviewed
        saved, _ = say('yes')
        plan, = workspace.all('sequences')
        assert plan['id'] in saved
        preview, native = say('run it')
        assert plan['id'] in preview and 'confirm' in preview.lower() and 'control_sequence' not in native
        assert workspace.get('sequences',plan['id'])['state'] == 'draft'
        launched, native = say('yes')
        assert native.count('control_sequence') == 1 and plan['id'] in launched and 'active' in launched
        assert workspace.get('sequences',plan['id'])['state'] == 'active' and not workspace.jobs()
        browser.close()
