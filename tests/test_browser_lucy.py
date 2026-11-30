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


def test_lucy_reaches_and_reviews_single_run_actions(workspace, installation, sample, monkeypatch):
    from email import policy
    from email.parser import BytesParser
    from pathlib import Path
    from playwright.sync_api import expect, sync_playwright
    from bactologix import email_results, worker
    from bactologix.runs import create_run
    from test_browser_lucy_controls import workspace_turns

    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda store: None)
    monkeypatch.setattr('psutil.process_iter', lambda: [])
    # Force the portable draft in every environment, so Outlook is never opened by this test.
    which = email_results.shutil.which
    monkeypatch.setattr(email_results.shutil, 'which', lambda name, *args, **kw:
                        None if name == 'powershell.exe' else which(name, *args, **kw))
    rid = create_run(workspace, 'hybas', sample, 'threads: 1')['id']
    other = create_run(workspace, 'hybas', sample, 'threads: 2')['id']
    report = Path(workspace.get('runs', rid)['output']) / 'reports/hybas/report.html'
    report.parent.mkdir(parents=True)
    report.write_text('<h1>Workspace report fixture</h1>')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.route('https://workspace.test/**', lambda route: route.fulfill(body='<html></html>'))
        page.goto('https://workspace.test/')
        render_component(page, workspace)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))
        prompt, actions = say('archive '+rid)
        assert rid in prompt and 'Confirm' in prompt and 'archive_runs' not in actions, prompt
        assert not workspace.get('run_visibility', rid, {}).get('archived')
        result, actions = say('yes')
        assert rid in result and 'was archived' in result and actions.count('archive_runs') == 1, result
        assert workspace.get('run_visibility', rid)['archived']
        assert not workspace.get('run_visibility', other, {}).get('archived')
        prompt, actions = say('restore that run')
        assert rid in prompt and 'Confirm' in prompt and 'restore_runs' not in actions, prompt
        result, actions = say('confirm')
        assert rid in result and 'was restored' in result and actions.count('restore_runs') == 1, result
        assert not workspace.get('run_visibility', rid)['archived']

        prompt, actions = say('email results for '+rid)
        assert rid in prompt and 'Confirm' in prompt and 'email_results' not in actions, prompt
        with page.expect_download() as download:
            result, actions = say('yes')
            assert actions.count('email_results') == 1 and '.eml draft' in result and rid in result, result
        assert download.value.suggested_filename == rid+'.eml'
        draft = BytesParser(policy=policy.default).parsebytes(download.value.path().read_bytes())
        assert draft['X-Unsent'] == '1' and not draft['To']
        assert [part.get_filename() for part in draft.iter_attachments()] == [rid+'-reports.zip']

        review, actions = say('permanently delete this run')
        assert rid in review and other not in review and 'continue deletion' in review, review
        assert actions.count('preview_storage_cleanup') == 1 and 'execute_storage_cleanup' not in actions
        assert not workspace.jobs()
        say('cancel')
        expect(page.locator('[data-modal-kind=cleanup-preview]')).to_have_count(0)
        review, _ = say('delete '+rid)
        checkbox, literal = [line for line in review.splitlines() if line.startswith(('check "', 'type "DELETE"'))]
        early, actions = say('continue deletion')
        assert 'continue deletion' in early and 'execute_storage_cleanup' not in actions
        say(checkbox)
        say(literal)
        pending, actions = say('continue deletion')
        assert 'Confirm' in pending and 'execute_storage_cleanup' not in actions, pending
        result, actions = say('yes')
        job, = workspace.jobs()
        assert actions.count('execute_storage_cleanup') == 1 and job['id'] in result and rid in result, result
        assert job['kind'] == 'storage_cleanup' and job['status'] == 'queued'
        assert workspace.get('storage_cleanup_plans', job['payload']['plan_id'])['targets'] == [{'kind':'run','id':rid}]
        assert workspace.get('runs', other) and Path(workspace.get('runs', rid)['folder']).is_dir()
        followup, _ = say('check cleanup status')
        assert job['id'] in followup and 'queued' in followup, followup
        worker.work(workspace)
        completed, _ = say('show deletion receipt')
        assert job['id'] in completed and rid in completed and 'permanently deleted' in completed, completed
        assert not workspace.get('runs', rid) and workspace.get('runs', other)
        chat.get_by_role('button', name='Open cleanup receipt').click()
        expect(page.locator('#modal-root [data-modal-kind="cleanup-receipt"]')).to_be_visible()
        assert Path(sample['path']).is_dir()
        browser.close()


def test_lucy_confirms_the_three_run_steps_once_from_home(workspace, installation, sample, monkeypatch):
    from playwright.sync_api import sync_playwright
    from bactologix.runs import create_run
    from test_browser_lucy_controls import workspace_turns

    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda store: None)
    rid = create_run(workspace, 'hybas', sample, 'threads: 1')['id']
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width':1440, 'height':900})
        render_component(page, workspace)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))
        explanation, native = say('Run '+rid)
        assert 'do all three' in explanation and not workspace.jobs(), explanation
        question, native = say('do all three')
        assert rid in question and 'Confirm' in question and 'check environments' in question, question
        assert 'start_checked_run' not in native and not workspace.jobs()
        text, native = say('yes')
        jobs = workspace.jobs()
        assert native.count('start_checked_run') == 1 and len(jobs) == 3, (text, native)
        assert all(job['id'] in text and job['payload']['run_id'] == rid for job in jobs), text
        assert [job['payload']['action'] for job in reversed(jobs)] == ['dry-run','check-environments','run']
        browser.close()
