"""Chromium exercises Lucy against the same native controls and host as the workspace."""
import os
import time

import pytest

from bactologix.runs import register_sample
from bactologix.store import Store
from bactologix.ui_backend import handle_request, snapshot
from test_browser import render_component

pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance job to run Chromium')


def test_lucy_operates_workspace_controls_and_preserves_native_review(tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    from bactologix import isolate_assistant, notifications

    def offline(_prompt):
        raise ValueError('Local model unavailable')

    monkeypatch.setattr(isolate_assistant, 'local_json', offline)
    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    workspace = Store(tmp_path / 'workspace')
    folder = tmp_path / 'inputs'
    folder.mkdir()
    register_sample(workspace, 'existing', str(folder))
    session = {}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('https://workspace.test/**', lambda route: route.fulfill(body='<html></html>'))
        page.goto('https://workspace.test/')
        render_component(page, workspace)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        composer = chat.get_by_role('textbox', name='Message Lucy')
        cursor = 0

        def say(text):
            # Execute planner requests and the native commands emitted by clicks.
            nonlocal cursor
            composer.fill(text)
            composer.press('Enter')
            expect(chat.locator('.lucy-user').last).to_contain_text(text)
            turn = chat.locator('.lucy-bubble[data-status]').last
            native = []
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                events = page.evaluate('start => window.acceptanceEvents.slice(start)', cursor)
                if not events and turn.get_attribute('data-status') in ('done', 'error', 'failed'):
                    return turn.inner_text(), native
                for event in events:
                    cursor += 1
                    request = event['value']
                    if request['kind'] not in ('lucy_chat', 'lucy_poll'):
                        native.append(request['kind'])
                    response = handle_request(workspace, request, session)
                    page.evaluate('''({state,response}) => {
                        Object.assign(window.acceptanceWorkspace, state);
                        window.acceptanceRender(response);
                    }''', {'state': snapshot(workspace), 'response': response})
                if not events:
                    page.wait_for_timeout(50)
            pytest.fail(f'Lucy did not finish {text!r}: {turn.inner_text()}')

        say('Go to Samples')
        expect(page.get_by_role('heading', name='Your isolates.')).to_be_visible()
        discover, _ = say('Show available actions')
        assert 'Add sample' in discover
        say('Click Add sample then set Sample ID to lucy-fixture')
        form = page.locator('#modal-root [data-modal-kind="sample"]')
        expect(form).to_be_visible()
        expect(chat).to_be_visible()
        expect(form.locator('#sample-id')).to_have_value('lucy-fixture')
        value, _ = say('Read Sample ID')
        assert 'lucy-fixture' in value
        say('Set Read mode to Illumina only')
        expect(form.locator('#sample-mode')).to_have_value('illumina_only')
        missing = str(tmp_path / 'missing folder')
        say('Set Input folder to ' + missing)
        expect(form.locator('#sample-path')).to_have_value(missing)
        prompt, native = say('Click Register sample')
        assert all(value in prompt for value in ('Register sample', 'lucy-fixture', missing))
        assert 'add_sample' not in native
        failure, native = say('yes')
        assert native.count('add_sample') == 1
        assert 'does not exist' in failure, failure
        assert not workspace.get('samples', 'lucy-fixture')
        expect(form).to_be_visible()
        say('Set Input folder to ' + str(folder))
        expect(form.locator('#sample-path')).to_have_value(str(folder))
        say('Click Register sample')
        assert not workspace.get('samples', 'lucy-fixture')
        message, native = say('confirm')
        assert native.count('add_sample') == 1, message
        assert Store(workspace.home).get('samples', 'lucy-fixture')['mode'] == 'illumina_only'
        expect(form).to_have_count(0)
        expect(chat).to_be_visible()

        # The native removal preview stays open when the user dismisses Lucy.
        say('Set Search registered samples to lucy-fixture')
        row = page.locator('[data-sample-row="lucy-fixture"]')
        expect(row).to_be_visible()
        expect(page.locator('[data-sample-row="existing"]')).to_have_count(0)
        say('Click Remove from sample list')
        review = page.locator('#modal-root [data-modal-kind="remove-sample"]')
        expect(review).to_contain_text('lucy-fixture')
        prompt, native = say('Click Remove from list')
        assert 'Remove from list' in prompt and 'remove_sample' not in native
        say('no')
        assert workspace.get('samples', 'lucy-fixture')
        assert workspace.get('samples', 'existing')
        composer.press('Escape')
        expect(chat).to_have_count(0)
        expect(review).to_be_visible()
        review.get_by_role('button', name='Close dialog').click()
        expect(row).to_be_visible()

        # Edit a workspace preference through the nested native disclosure.
        page.get_by_role('button', name='Open Lucy assistant').click()
        say('Click Notifications')
        panel = page.locator('#modal-root [data-modal-kind="notifications"]')
        expect(panel).to_be_visible()
        say('Click Notification and update preferences')
        jobs_toggle = panel.locator('#notifications-jobs')
        expect(jobs_toggle).to_be_checked()
        say('Uncheck Job outcomes')
        expect(jobs_toggle).not_to_be_checked()
        assert notifications.settings(workspace)['jobs']
        say('Click Save preferences')
        assert notifications.settings(workspace)['jobs']
        message, native = say('yes')
        assert 'save_notification_settings' in native, message
        assert not notifications.settings(Store(workspace.home))['jobs']
        expect(chat).to_be_visible()
        assert not workspace.jobs()
        assert not errors, errors
        browser.close()
