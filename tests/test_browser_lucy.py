"""Lucy can save a draft and finish a conversation without changing the active page."""
import os
import re

import pytest

from bactologix.runs import register_sample
from bactologix.store import Store
from bactologix.ui_backend import handle_request, snapshot
from test_browser import render_component
from test_native import installation, sample, workspace

pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance job to run Chromium')


def test_lucy_saves_in_chat_and_remembers_late_reply(workspace, installation, sample, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    isolate = 'isolate008QC'
    register_sample(workspace, isolate, sample['path'], 'illumina_only')
    session = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        render_component(page, workspace)
        launcher = page.get_by_role('button', name='Open Lucy assistant')
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        composer = dialog.get_by_role('textbox', name='Message Lucy')
        transcript = dialog.get_by_role('log')

        def submit(text):
            composer.fill(text)
            composer.press('Enter')
            expect(transcript).to_contain_text(text)

        # Pass the component's actual events through the same host endpoint used by
        # Streamlit. Deliver each refreshed workspace and response back to the UI.
        cursor = 0

        def deliver(kind):
            nonlocal cursor
            found = page.wait_for_function('''({start,kind}) => {
                const index = window.acceptanceEvents.findIndex((entry, i) =>
                    i >= start && entry.value?.kind === kind);
                return index < 0 ? false : {index, request: window.acceptanceEvents[index].value};
            }''', arg={'start': cursor, 'kind': kind}).json_value()
            cursor = found['index'] + 1
            result = handle_request(workspace, found['request'], session)
            assert result['ok'], result
            page.evaluate('''({state, result}) => {
                Object.assign(window.acceptanceWorkspace, state);
                window.acceptanceRender(result);
            }''', {'state': snapshot(workspace), 'result': result})
            return result

        def finish_turn():
            for _ in range(12):
                result = deliver('lucy_poll')
                if 'lucy_reply' in result:
                    return result['lucy_reply']
            pytest.fail('Lucy did not finish the turn')

        launcher.click()
        expect(composer).to_be_focused()
        location_before = page.url
        submit('Create a HybAs draft for isolate008QC using Illumina only')
        assert 'lucy_pending' in deliver('lucy_chat')
        # The composer remains usable while the previous command is executing.
        # The next question must receive the completed command's selection.
        query = 'Which isolate did I select earlier?'
        submit(query)
        reply = finish_turn()
        expect(transcript).to_contain_text(reply['text'])
        assert page.url == location_before
        run = Store(workspace.home).get('runs', reply['run_id'])
        assert run['tool'] == 'hybas' and run['sample']['id'] == isolate
        assert not workspace.jobs()

        # A follow-up sent from the chat finishes after the user leaves.
        assert 'lucy_pending' in deliver('lucy_chat')
        dialog.get_by_role('button', name='Close Lucy').click()
        page.get_by_role('link', name='Runs', exact=True).click()
        row = page.locator('[data-run-row="' + run['id'] + '"]')
        expect(row).to_be_visible()
        followup = finish_turn()
        assert isolate in followup['text']
        expect(dialog).to_have_count(0)
        expect(row).to_be_visible()
        launcher.click()
        expect(transcript).to_contain_text(reply['text'])
        expect(transcript).to_contain_text(query)
        expect(transcript).to_contain_text(followup['text'])
        assert len(workspace.all('runs')) == 1
        assert not workspace.jobs()
        assert not errors, errors
        browser.close()


def test_an_earlier_draft_link_selects_its_run_for_the_next_turn(workspace, installation, sample, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    from test_browser_lucy_controls import workspace_turns

    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    register_sample(workspace, 'other-isolate', sample['path'], 'illumina_only')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        render_component(page, workspace)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))
        say('Create a HybAs draft for sample using Illumina only')
        first, = workspace.all('runs')
        say('Create a HybAs draft for other-isolate using Illumina only')
        assert len(workspace.all('runs')) == 2
        chat.get_by_role('button', name='Open saved draft '+first['id'], exact=True).click()
        expect(page).to_have_url(re.compile(re.escape(first['id'])))
        answer, _ = say('Which isolate did I select earlier?')
        assert 'sample' in answer.casefold() and 'other-isolate' not in answer, answer
        assert not workspace.jobs()
        browser.close()
