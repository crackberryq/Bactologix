"""Chromium exercises Lucy against the same native controls and host as the workspace."""
import os
import re
import time
from pathlib import Path

import pytest

from bactologix.runs import register_sample
from bactologix.store import Store
from bactologix.ui_backend import handle_request, snapshot
from test_browser import render_component
from test_maintenance import installed

pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance job to run Chromium')


def workspace_turns(page, workspace, chat, composer):
    from playwright.sync_api import expect

    session = {}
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
    return say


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
        say = workspace_turns(page, workspace, chat, composer)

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

def test_lucy_registered_sample_questions_and_assembly_from_home(tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    from bactologix import isolate_assistant

    def offline(_prompt):
        raise ValueError('Ollama unavailable')

    monkeypatch.setattr(isolate_assistant, 'local_json', offline)
    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    workspace = Store(tmp_path / 'workspace')
    registered = ('isolate001TB', 'isolate001QC', 'isolate010')
    for name in (*registered, 'isolate003-unregistered'):
        folder = tmp_path / 'inputs' / name
        folder.mkdir(parents=True)
        if name in registered:
            register_sample(workspace, name, str(folder), 'illumina_only')

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.route('https://workspace.test/**', lambda route: route.fulfill(body='<html></html>'))
        page.goto('https://workspace.test/')
        render_component(page, workspace)
        expect(page.get_by_role('link', name='Home', exact=True)).to_have_attribute('aria-current', 'page')
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))

        first, _ = say('how many isolates do i have as registered samples')
        registration, _ = say('add samples')
        form = page.locator('#modal-root [data-modal-kind="sample"]')
        opened_registration = form.count() == 1 and form.is_visible()
        second, _ = say('how many registered samples do i have?')
        expect(form).to_be_visible()
        assembly, _ = say('i need to run an assmble on isolate 1')

        assert re.search(r'\b3\b', first) and 'register' in first.lower(), first
        assert opened_registration, registration
        assert re.search(r'\b3\b', second) and 'register' in second.lower(), second
        assert 'isolate001TB' in assembly and 'isolate001QC' in assembly, assembly
        assert 'isolate010' not in assembly and 'unregistered' not in assembly
        plan, _ = say('the QC one')
        assert 'isolate001QC' in plan and 'draft' in plan.casefold(), plan
        assert len(workspace.all('samples')) == len(registered)
        assert not workspace.all('runs') and not workspace.jobs()
        expect(chat).to_be_visible()
        browser.close()


def test_lucy_follows_one_draft_from_advice_through_validation(installed, tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    import yaml
    from bactologix import engine, isolate_assistant
    from bactologix.catalog import PIPELINES
    from bactologix.runs import create_run, parse_config, template

    def offline(_prompt):
        raise ValueError('Ollama unavailable')

    monkeypatch.setattr(isolate_assistant, 'local_json', offline)
    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    # Let the native queue retain the submitted validation so its pending receipt
    # and draft binding can be examined without executing a scientific workflow.
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    workspace, installation = installed
    commit = '780ee7086c15c49f2825800ec463327f009f14a6'
    monkeypatch.setitem(PIPELINES['hybas'], 'commit', commit)
    installation.update(source=os.environ['BACTOLOGIX_HYBAS_SOURCE'],
                        version={'ref': 'HybAs 9', 'commit': commit})
    workspace.put('installs', installation['id'], installation)
    selected = 'isolate1_illumina_Only'
    ids = ['isolate001A', 'isolate001B', selected, 'isolate3'] + [f'isolate{i}' for i in range(21, 33)]
    for sid in ids:
        root = tmp_path / 'registered reads' / sid
        reads = root / 'raw' / 'illumina'
        reads.mkdir(parents=True)
        for mate in ('R1', 'R2'):
            (reads / f'{sid}_{mate}.fastq').write_text('@fixture\nA\n+\nI\n')
        register_sample(workspace, sid, str(root), 'illumina_only')
    original_config = parse_config(template('hybas'))
    original_config.update(polish_mode='none', run_polypolish=False)
    workspace.put('configs', 'hybas', yaml.safe_dump(original_config))
    old = create_run(workspace, 'hybas', workspace.get('samples', ids[-1]), template('hybas'))
    report = Path(old['output']) / 'reports' / 'hybas' / 'report.html'
    report.parent.mkdir(parents=True)
    report.write_text('<h1>Software fixture report</h1>')

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.route('https://workspace.test/**', lambda route: route.fulfill(body='<html></html>'))
        page.goto('https://workspace.test/')
        render_component(page, workspace)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))
        total, _ = say('how many samples do i have')
        assert '16' in total
        listing, _ = say('list them')
        assert all(sid in listing for sid in ids)
        choices, _ = say('i wanna assemble isolate 1 illumina only')
        assert re.search(r'\b3[.)]\s+' + re.escape(selected), choices), choices
        selection, _ = say('3')
        assert selected in selection and 'draft' in selection.lower(), selection
        saved, _ = say('yes')
        active, = (r for r in workspace.all('runs') if r['id'] != old['id'])
        rid = active['id']
        assert rid in saved and active['sample']['id'] == selected
        assert not parse_config(active['config'])['run_polypolish']
        assert parse_config(active['config'])['run_kraken']

        for question in ('what specs can i change and propose whats the best for me',
                         'what can i do as settings in this draft'):
            advice, _ = say(question)
            assert rid in advice and re.search(r'CPU|cores?|threads?|memory|RAM', advice, re.I), advice
        advice, _ = say('how about plishing and aware?')
        assert rid in advice and 'polish' in advice.lower() and 'aware' in advice.lower(), advice

        say('this is illumina only so we only need polipolish and i want aware off')
        say('turn off aware for this draft')
        launch, _ = say('ok run the draft')
        assert rid in launch and re.search('sav|validat|prepare|check|dry.run', launch, re.I), launch
        assert not workspace.jobs()
        updated, _ = say('save draft')
        assert rid in updated, updated
        assert len(workspace.all('runs')) == 2
        changed = workspace.get('runs', rid)
        config = parse_config(changed['config'])
        assert config['run_polypolish'] and config['polish_mode'] == 'tripolish'
        assert not config['run_kraken'] and config['kraken_decision_mode'] == 'off'
        assert parse_config((Path(changed['folder']) / 'config.yaml').read_text()) == config
        envs, _ = say('now check enviroments')
        assert rid in envs and re.search(r'validat|dry.run', envs, re.I), envs
        assert not workspace.jobs()

        check, _ = say('validate run')
        assert rid in check and 'confirm' in check.lower(), check
        assert not workspace.jobs()
        result, _ = say('confirm')
        jobs = workspace.jobs()
        assert len(jobs) == 1 and jobs[0]['payload']['run_id'] == rid
        assert jobs[0]['payload']['action'] == 'dry-run'
        assert re.search(r'queued|pending', result, re.I), result
        for question in ('list the isolates with hybas results', 'list the samples with hybas resuls'):
            matches, _ = say(question)
            assert set(ids).intersection(re.findall(r'[\w.-]+', matches)) == {ids[-1]}, matches
        advice, _ = say('what can i do as settings in this draft')
        assert rid in advice and old['id'] not in advice
        assert workspace.get('runs', old['id']) == old
        expect(chat).to_be_visible()
        browser.close()


def test_lucy_catalogue_in_chat(installed, tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    from bactologix import isolate_assistant

    def offline(_prompt):
        raise ValueError('Ollama is unavailable')

    monkeypatch.setattr(isolate_assistant, 'local_json', offline)
    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    workspace, _ = installed
    sample_id = 'isolate007QC'
    folder = tmp_path / sample_id
    reads = folder / 'raw' / 'illumina'
    reads.mkdir(parents=True)
    for mate in ('R1', 'R2'):
        (reads / f'{sample_id}_{mate}.fastq').write_text('@fixture\nA\n+\nI\n')
    register_sample(workspace, sample_id, str(folder), 'illumina_only')

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.route('https://workspace.test/**', lambda route: route.fulfill(body='<html></html>'))
        page.goto('https://workspace.test/')
        render_component(page, workspace)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))
        saved, _ = say(f'Create a HybAs draft for {sample_id}')
        drafts = workspace.all('runs')
        assert len(drafts) == 1, saved
        draft, = drafts
        assert draft['id'] in saved

        overview, _ = say('Show the command catalogue')
        assert 'catalogue' in overview.lower() and 'draft' in overview.lower(), overview
        help_text, _ = say('What can you do?')
        assert 'catalogue' in help_text.lower(), help_text
        say('Go to Activity')
        expect(page.locator('#crumb')).to_contain_text('Activity')
        drafts, _ = say('Search the catalogue for drafts')
        assert 'draft' in drafts.lower() and 'command' in drafts.lower(), drafts
        detail, _ = say('Explain command catalogue_help')
        assert 'catalogue_help' in detail and 'Search the catalogue for drafts' in detail, detail
        guarded, _ = say('Explain command acknowledge_control')
        assert 'acknowledge_control' in guarded and re.search(r'manual|human|user', guarded, re.I), guarded
        native, _ = say('Explain command ui:new-sample')
        assert 'ui:new-sample' in native and 'native ui action' in native.lower(), native
        storage, _ = say('List native controls in Storage')
        assert 'native controls in Storage' in storage and 'ui:' in storage, storage
        field, _ = say('What does the Sample ID field do?')
        assert 'field:sample-id' in field and 'Available when' in field, field
        hold, _ = say('What does Hold job do?')
        assert 'ui:hold-job' in hold and 'Confirmation' in hold, hold
        unknown, _ = say('Search the catalogue for zzzzz')
        assert 'no catalogue entries match' in unknown.lower(), unknown
        status, _ = say('What is the status of my last draft?')
        assert draft['id'] in status, status
        expect(page.locator('#crumb')).to_contain_text('Activity')
        assert workspace.get('runs', draft['id']) == draft
        assert len(workspace.all('runs')) == len(workspace.all('samples')) == 1
        assert not workspace.jobs()
        browser.close()


@pytest.mark.parametrize('start_page', ['Home', 'Activity'])
def test_lucy_finds_saved_results_and_keeps_report_scope(installed, tmp_path, monkeypatch, start_page):
    from playwright.sync_api import expect, sync_playwright
    from bactologix import isolate_assistant
    from bactologix.runs import create_run, template

    model_calls = []

    def offline(prompt):
        model_calls.append(prompt)
        raise ValueError('Local model offline')

    monkeypatch.setattr(isolate_assistant, 'local_json', offline)
    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    workspace, _ = installed
    draft_only, report_only, selected = 'isolate1_illumina_Only', 'isolate012TB', 'isolate013TB'
    for sid in (draft_only, report_only, selected):
        folder = tmp_path / sid
        reads = folder / 'raw' / 'illumina'
        reads.mkdir(parents=True)
        for mate in ('R1', 'R2'):
            (reads / f'{sid}_{mate}.fastq').write_text('@fixture\nA\n+\nI\n')
        register_sample(workspace, sid, str(folder), 'illumina_only')

    def run_for(sid, **changes):
        run = create_run(workspace, 'hybas', workspace.get('samples', sid), template('hybas'))
        run.update(changes)
        workspace.put('runs', run['id'], run)
        return run

    drafts = [run_for(draft_only), run_for(draft_only, dry_run_ok=True)]
    report_root = Path(run_for(report_only, completed=True)['output'])
    selected_root = Path(run_for(selected, completed=True)['output'])
    products = {report_root / 'reports/hybas/report.html': '<h1>Report fixture 12</h1>',
                selected_root / 'reports/hybas/report.html': '<h1>Report fixture 13</h1>',
                selected_root / 'work/final/assembly.final.fasta': '>fixture\nA\n'}
    for path, content in products.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    records = {kind: workspace.all(kind) for kind in ('runs', 'samples', 'reports', 'run_visibility', 'sequences')}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.route('https://workspace.test/**', lambda route: route.fulfill(body='<html></html>'))
        page.goto('https://workspace.test/')
        render_component(page, workspace)
        if start_page != 'Home':
            page.get_by_role('link', name=start_page, exact=True).click()
        expect(page.locator('#crumb')).to_have_text(start_page)
        page.get_by_role('button', name='Open Lucy assistant').click()
        chat = page.get_by_role('dialog', name='Lucy', exact=True)
        say = workspace_turns(page, workspace, chat, chat.get_by_role('textbox', name='Message Lucy'))

        def ask(text):
            reply, actions = say(text)
            assert not actions, (text, actions)
            return reply

        assert 'catalogue' in ask('Show the command catalogue').lower()
        saved = ask('check my drafts')
        assert '2 saved drafts' in saved and all(d['id'] in saved for d in drafts), saved
        for text in ('check my results', 'do i have any assembly rsults ready?', 'results'):
            result = ask(text)
            assert selected in result and draft_only not in result, result
            if 'assembly' in text:
                assert report_only not in result and 'assembl' in result.lower(), result
            else:
                assert report_only in result, result
        scoped = ask('isolate 13 results')
        assert selected in scoped and report_only not in scoped and re.search('assembl|report', scoped, re.I), scoped
        acknowledged = ask('yes')
        assert acknowledged and 'interpret' not in acknowledged.lower(), acknowledged
        for text in ('any re[ortd', 'reports'):
            scoped = ask(text)
            assert selected in scoped and report_only not in scoped and 'report' in scoped.lower(), scoped
            assert 'final assembly' not in scoped.lower(), scoped
        pivot = ask('anyway')
        assert re.search('what.*next|what.*work on', pivot, re.I), pivot
        for text in ('can we build  pipeline', 'pipeline sequnce'):
            builder = ask(text)
            assert 'order' in builder.lower() and 'HybAs' in builder and 'BaSIS' in builder, builder
        samples = ask('HybAs then BaSIS')
        assert re.search('which (?:registered )?(?:isolates?|samples?)', samples, re.I), samples
        expect(page.locator('#crumb')).to_have_text(start_page)
        assert not model_calls and not workspace.jobs()
        assert {kind: workspace.all(kind) for kind in records} == records
        assert {path: path.read_text() for path in products} == products
        browser.close()


@pytest.mark.parametrize(('width', 'height'), [(1440, 900), (1024, 700), (390, 844), (740, 380)])
def test_lucy_centers_without_reflow_and_shares_workspace_trim(tmp_path, monkeypatch, width, height):
    from playwright.sync_api import expect, sync_playwright

    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    store = Store(tmp_path / 'workspace')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True,
            executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': width, 'height': height})
        render_component(page, store)
        panel = page.get_by_role('dialog', name='Lucy', exact=True)
        launcher = page.get_by_role('button', name='Open Lucy assistant')
        shell = page.locator('.workspace-shell')
        original = shell.bounding_box()
        launcher.click()
        bounds = panel.bounding_box()
        assert bounds['x'] == pytest.approx((width - bounds['width']) / 2, abs=1)
        assert bounds['y'] == pytest.approx((height - bounds['height']) / 2, abs=1)
        assert min(bounds['x'], bounds['y']) >= 8
        assert shell.bounding_box() == original
        composer = panel.get_by_role('textbox', name='Message Lucy')
        expect(composer).to_be_focused()
        say = workspace_turns(page, store, panel, composer)
        say('Show the command catalogue')
        say('List catalogue commands')
        say('More commands')
        reply, _ = say('Explain command catalogue_help')
        transcript = panel.get_by_role('log')
        assert transcript.evaluate('e => e.scrollHeight > e.clientHeight && e.scrollHeight - e.scrollTop - e.clientHeight < 2')
        expect(composer).to_be_in_viewport(ratio=1)
        expect(panel.get_by_role('button', name='Close Lucy')).to_be_in_viewport(ratio=1)
        assert panel.bounding_box() == bounds
        composer.fill('An unfinished question')
        panel.get_by_role('button', name='Close Lucy').click()
        expect(panel).to_have_count(0)
        expect(launcher).to_be_focused()
        assert shell.bounding_box() == original

        page.locator('.top-actions [data-action="notifications"]').click()
        native = page.get_by_role('dialog', name='Notifications', exact=True)
        original_dialog = native.bounding_box()
        launcher.click()
        expect(composer).to_have_value('An unfinished question')
        assert transcript.locator('.lucy-bubble[data-status]').last.inner_text() == reply
        assert panel.bounding_box() == bounds
        assert native.bounding_box() == original_dialog
        trim = 'e => [getComputedStyle(e).borderRadius, getComputedStyle(e).boxShadow]'
        assert panel.evaluate(trim) == native.evaluate(trim)
        assert panel.evaluate('e => getComputedStyle(e).borderTopColor') == page.locator(
            '.card').first.evaluate('e => getComputedStyle(e).borderTopColor')
        composer.press('Escape')
        expect(panel).to_have_count(0)
        expect(native).to_be_visible()
        expect(launcher).to_be_focused()
        browser.close()
