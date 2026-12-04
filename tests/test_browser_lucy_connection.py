"""Exercise Lucy through the installed Streamlit component and a fresh backend process."""
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic, sleep
from urllib.request import urlopen

import pytest

from bactologix.store import Store
from bactologix.runs import register_sample

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance tests to start Streamlit and Chromium.')


def simulated_openai(request, timeout):
    """Check only the two synthetic credentials used by this browser test."""
    credential = request.get_header('Authorization', '')
    assert credential == 'Bearer sk-test-two-1234567890abcdef'
    body = json.loads(request.data)
    assert 'test-one-1234567890abcdef' not in str(body)
    assert 'test-two-1234567890abcdef' not in str(body)
    prompt = body['input']
    if os.getenv('LUCY_TEST_QUESTION_FILE'):
        trace = Path(os.environ['LUCY_TEST_QUESTION_FILE'])
        with trace.open('a', encoding='utf-8') as out:
            out.write(json.dumps(body) + '\n')
        deadline = monotonic() + 28
        while not trace.with_suffix('.reply').exists() and monotonic() < deadline:
            sleep(.05)
        answer = json.dumps({'answer': 'Reviewed help only.', 'lookup': 'List my samples'})
        if prompt == 'Invalid reply fixture':
            answer = '{}'
        message = {'type': 'message', 'content': [{'type': 'output_text', 'text': answer}]}
        return io.BytesIO(json.dumps({'status': 'completed', 'output': [message]}).encode())
    if 'APPROVAL PREVIEW' in prompt:
        reply = {'kind':'preview', 'text':'I’ll list the registered samples in this workspace.'}
    elif 'WORKSPACE REQUEST' in prompt:
        reply = {'kind':'plan', 'steps':[{'action':'list_samples','args':{}}]}
    elif 'Select a read tool' in prompt:
        reply = {'tool':'list_samples'}
    else:
        assert 'status' in prompt and 'ok' in prompt
        reply = {'status':'ok'}
    name = body['tools'][0]['name']
    response = {'status': 'completed', 'output': [{'type': 'function_call', 'name': name,
                'arguments': json.dumps({'reply':reply})}]}
    return io.BytesIO(json.dumps(response).encode())


@contextmanager
def serve_workspace(tmp_path):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    log = tmp_path / 'streamlit-output.log'
    args = [sys.executable, str(Path(__file__).resolve()), 'run', str(ROOT / 'src/bactologix/app.py'),
            '--server.address=127.0.0.1', f'--server.port={port}', '--server.headless=true',
            '--server.fileWatcherType=none', '--browser.gatherUsageStats=false']
    with log.open('ab') as output:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = monotonic() + 35
            while monotonic() < deadline and proc.poll() is None:
                try:
                    with urlopen(url + '/_stcore/health', timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    sleep(.15)
            else:
                pytest.fail('Streamlit did not start in the disposable workspace.')
            yield url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@pytest.fixture
def dev_store(tmp_path, monkeypatch):
    home = tmp_path / 'account'
    home.mkdir()
    store_home = tmp_path / 'workspace'
    for name, value in {'HOME': home, 'BACTOLOGIX_CHANNEL': 'dev', 'BACTOLOGIX_DEV_HOME': store_home,
                        'BACTOLOGIX_UPDATE_CHECKS': '0', 'PYTHONPATH': ROOT / 'src'}.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    return Store(store_home)


def open_lucy(browser, url, forbidden_output=()):
    page = browser.new_page()
    leaked = []
    def check_received(frame):
        data = frame if isinstance(frame, bytes) else frame.encode()
        if any(secret.encode() in data for secret in forbidden_output):
            leaked.append(True)
    page.on('websocket', lambda ws: ws.on('framereceived', check_received))
    page.set_default_timeout(20000)
    page.goto(url)
    page.get_by_role('button', name='Open Lucy assistant').click()
    return page, leaked


def download_log(page, dialog, tmp_path):
    rail = dialog.get_by_role('region', name='Actions', exact=True)
    with page.expect_download(timeout=15000) as event:
        rail.get_by_role('button', name='Export log', exact=True).click()
    file = event.value
    assert file.suggested_filename.lower().endswith('.jsonl')
    destination = tmp_path / 'downloaded-lucy-log.jsonl'
    file.save_as(destination)
    text = destination.read_text(encoding='utf-8')
    events = [json.loads(line) for line in text.splitlines()]
    from bactologix import __version__
    assert events[0]['event'] == 'session'
    assert events[0]['schema_version'] >= 1 and events[0]['app_version'] == __version__
    return text, events


def test_key_survives_restart_and_is_absent_from_workspace_and_replies(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    first, replacement = ('sk-test-one-1234567890abcdef', 'sk-test-two-1234567890abcdef')
    secrets = (first, replacement)
    log = tmp_path / 'streamlit-output.log'
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        # Each pass opens a new Chromium context and starts a new Streamlit process.
        for cycle in range(3):
            with serve_workspace(tmp_path) as url:
                page, leaked = open_lucy(browser, url, secrets)
                page.get_by_role('button', name='Lucy settings').click()
                provider = page.get_by_label('Chat provider')
                field = page.get_by_label('OpenAI API key')
                status = page.locator('#lucy-key-status')
                expect(field).to_have_attribute('type', 'password')
                expect(field).to_have_value('')
                if cycle == 0:
                    expect(status).to_contain_text('No saved key')
                    provider.select_option('openai')
                    field.fill(first)
                    page.get_by_role('button', name='Save settings').click()
                    expect(status).to_contain_text('A key is saved')
                    expect(field).to_have_value('')
                elif cycle == 1:
                    expect(status).to_contain_text('A key is saved')
                    expect(provider).to_have_value('openai')
                    field.fill(replacement)
                    page.get_by_role('button', name='Save settings').click()
                    expect(page.locator('#lucy-settings-result')).to_contain_text('saved', ignore_case=True)
                    page.get_by_role('button', name='Test OpenAI connection').click()
                    expect(page.locator('#lucy-settings-result')).to_have_text('OpenAI returned the expected reply.')
                    page.get_by_role('button', name='Lucy settings').click()
                    dialog = page.get_by_role('dialog', name='Lucy', exact=True)
                    composer = dialog.get_by_role('textbox', name='Message Lucy')
                    composer.fill('Walk me through the collection of specimens I have registered.')
                    composer.press('Enter')
                    dialog.get_by_role('button', name='Approve plan', exact=True).click()
                    expect(dialog.get_by_role('log')).to_contain_text('0 registered samples')
                    exported, events = download_log(page, dialog, tmp_path)
                    assert all(key not in exported for key in secrets)
                    assert {'model_response', 'plan_preview', 'approval', 'tool_result'} <= {e['event'] for e in events}
                    assert any(e['event'] == 'tool_result' and e['action'] == 'list_samples' for e in events)
                    page.get_by_role('button', name='Lucy settings').click()
                    page.get_by_role('button', name='Remove saved key').click()
                    expect(status).to_contain_text('No saved key')
                else:
                    expect(status).to_contain_text('No saved key')
                storage = page.evaluate('JSON.stringify([localStorage,sessionStorage])')
                assert not any(value in storage for value in secrets)
                assert not leaked, 'A Streamlit response returned the submitted credential.'
                page.close()
        browser.close()
    for target in [log, *(dev_store.home.rglob('*'))]:
        if target.is_file():
            raw = target.read_bytes()
            assert not any(value.encode() in raw for value in secrets), target.name


def test_assisted_keyboard_review_scroll_and_local_followup(dev_store, tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    trace = tmp_path / 'cloud.jsonl'
    monkeypatch.setenv('LUCY_TEST_QUESTION_FILE', str(trace))
    dev_store.put('settings', 'lucy-chat-provider', 'offline')
    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        button = lambda name: dialog.get_by_role('button', name=name, exact=True)
        composer = dialog.get_by_label('Message Lucy')
        log = dialog.get_by_role('log')
        live = dialog.locator('#lucy-announcements')
        expect(composer).to_be_focused()
        for key in ['Tab'] * 16 + ['Shift+Tab'] * 16:
            page.keyboard.press(key)
            assert dialog.evaluate('el => el.contains(el.getRootNode().activeElement)')
        expect(button('Ask cloud')).to_be_hidden()
        button('Lucy settings').click()
        dialog.get_by_label('Chat provider').select_option('assisted')
        dialog.get_by_label('OpenAI API key').fill('sk-test-two-1234567890abcdef')
        button('Save settings').click()
        expect(dialog.locator('#lucy-settings-result')).to_contain_text('saved', ignore_case=True)
        button('Lucy settings').click()
        page.set_viewport_size({'width': 320, 'height': 520})
        for index in range(1, 4):
            composer.fill('How many samples do I have?')
            composer.press('Enter')
            expect(log.locator('.lucy-answer').nth(index - 1)).to_contain_text('0 registered samples')
        expect(live).to_contain_text('0 registered samples')
        expect(log).to_have_attribute('aria-live', 'off')
        assert not trace.exists()
        composer.fill('Keep this private')
        button('Ask cloud').click()
        question = dialog.get_by_label('Question for OpenAI')
        expect(question).to_be_focused()
        question.press('Escape')
        expect(button('Ask cloud')).to_be_focused()
        expect(composer).to_have_value('Keep this private')
        assert not trace.exists()
        button('Ask cloud').click()
        question.fill('Explain the interface')
        button('Send question to OpenAI').click()
        expect(log.locator('.lucy-answer')).to_have_count(4)
        log.evaluate('el => {el.scrollTop = 0}')
        jump = button('Jump to latest')
        expect(jump).to_be_visible()
        expect(dialog.locator('#lucy-waiting')).to_contain_text('taking a little longer', timeout=18000)
        trace.with_suffix('.reply').touch()
        expect(live).to_contain_text('Reviewed help only.', timeout=15000)
        expect(dialog.locator('#lucy-waiting')).to_be_empty()
        assert log.evaluate('el => el.scrollTop') == 0
        jump.click()
        expect(log).to_be_focused()
        expect(jump).to_be_hidden()
        assert log.evaluate('el => el.scrollHeight - el.clientHeight - el.scrollTop') < 3
        expect(log.locator('.lucy-answer')).to_have_count(4)
        button('Actions').click()
        button('Ask Lucy locally · List my samples').click()
        expect(log.locator('.lucy-answer').nth(4)).to_contain_text('0 registered samples')
        request, = [json.loads(line) for line in trace.read_text(encoding='utf-8').splitlines()]
        assert request['input'] == 'Explain the interface' and 'tools' not in request
        assert 'Keep this private' not in str(request) and '0 registered samples' not in str(request)
        # The narrow rail collapses after the lookup. Reopen it to exercise
        # retry buttons with both the sleep banner and actions visible.
        expect(button('Actions')).to_have_attribute('aria-expanded', 'false')
        button('Actions').click()
        button('Ask cloud').click()
        question.fill('Invalid reply fixture')
        button('Send question to OpenAI').click()
        button('Edit and retry').click()
        expect(question).to_have_value('Invalid reply fixture')
        question.press('Escape')
        local_question = 'Could you explain the difference between color themes in simple terms?'
        composer.fill(local_question)
        composer.press('Enter')
        expect(live).to_contain_text('sleep', timeout=15000)
        button('Edit and retry').click()
        expect(composer).to_have_value(local_question)
        expect(composer).to_be_focused()
        expect(log.locator('.lucy-answer')).to_have_count(7)
        assert len(trace.read_text(encoding='utf-8').splitlines()) == 2
        button('Close Lucy').click()
        expect(page.get_by_role('button', name='Open Lucy assistant')).to_be_focused()
        browser.close()


def activate_pinned_tool(store, tool, checkout_var):
    from bactologix import release_contract
    from bactologix.catalog import DATA

    checkout = os.getenv(checkout_var)
    if not checkout:
        pytest.skip(f'The pinned development {tool} checkout is required.')
    build = next(row for row in json.loads((DATA / 'development-v1.json').read_text())['builds']
                 if row['tool'] == tool and row.get('preferred'))
    source = store.home / 'sources' / tool
    source.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', '--', checkout, str(source)], check=True)
    subprocess.run(['git', '-C', str(source), 'checkout', '--quiet', '--detach', build['commit']], check=True)
    store.put('release_approvals', tool + ':' + build['commit'], build)
    release_contract.preflight(store, tool, build['commit'], source)
    ident = 'test-' + tool
    store.put('installs', ident, {'id':ident, 'tool':tool, 'ready':True, 'source':str(source),
              'controller':str(store.home / 'controllers' / tool), 'version':{'commit':build['commit'], 'ref':build['tag']}})
    store.put('settings', 'active-' + tool, ident)


def test_guided_save_and_edit_from_live_workspace(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    store = dev_store
    activate_pinned_tool(store, 'hybas', 'BACTOLOGIX_HYBAS_V2_SOURCE')
    sample = store.home / 'inputs/sample-A'
    reads = sample / 'raw/illumina'
    reads.mkdir(parents=True)
    for mate in (1, 2):
        (reads / f'sample_R{mate}.fastq').write_text('@sample\nACGT\n+\nIIII\n')
    register_sample(store, 'sample-A', str(sample), 'illumina_only')
    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        page.get_by_role('button', name='Lucy settings').click()
        page.get_by_label('Chat provider').select_option('offline')
        page.get_by_role('button', name='Save settings').click()
        expect(page.locator('#lucy-settings-result')).to_contain_text('saved', ignore_case=True)
        page.get_by_role('button', name='Lucy settings').click()
        composer = dialog.get_by_role('textbox', name='Message Lucy')
        composer.fill('list samples')
        composer.press('Enter')
        expect(dialog.get_by_role('log')).to_contain_text('sample-A')
        dialog.get_by_role('button', name='Assembly', exact=True).click()
        dialog.get_by_role('button', name='sample-A', exact=False).click()
        approve = dialog.get_by_role('button', name='Approve plan', exact=True)
        expect(approve).to_be_visible()
        assert not store.all('runs')
        approve.click()
        expect(dialog.get_by_role('log')).to_contain_text('Saved HybAs draft')
        run, = store.all('runs')
        composer.fill('turn aware off')
        composer.press('Enter')
        expect(approve).to_be_visible()
        approve.click()
        expect(dialog.get_by_role('log')).to_contain_text('Saved settings for')
        updated, = store.all('runs')
        exported, events = download_log(page, dialog, tmp_path)
        assert 'turn aware off' in exported and run['id'] in exported
        assert str(store.home) not in exported
        assert any(e['event'] == 'route' for e in events)
        assert any(e['event'] == 'plan_preview' for e in events)
        assert any(e['event'] == 'approval' for e in events)
        assert updated['id'] == run['id']
        assert 'aware_mode: off' in updated['config'] or "aware_mode: 'off'" in updated['config']
        assert not store.jobs()
        dialog.get_by_role('button', name='Back to commands').click()
        composer.fill('list samples')
        composer.press('Enter')
        expect(dialog.locator('.lucy-answer').last).to_contain_text('sample-A')
        browser.close()


def test_actions_rail_workflows_log_and_small_screen(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    dev_store.put('settings', 'lucy-chat-provider', 'offline')
    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        transcript = dialog.get_by_role('log')
        rail = dialog.get_by_role('region', name='Actions', exact=True)
        for name in ('Assembly', 'BaSIS', 'GeneScope', 'Command catalogue', 'Export log'):
            expect(rail.get_by_role('button', name=name, exact=True)).to_be_visible()
        expect(transcript.get_by_role('button')).to_have_count(0)
        rb, lb = rail.bounding_box(), transcript.bounding_box()
        assert rb['x'] >= lb['x'] + lb['width'] - 1

        for name in ('BaSIS', 'GeneScope'):
            rail.get_by_role('button', name=name, exact=True).click()
            expect(transcript.locator('.lucy-answer').last).to_contain_text(name)
            expect(transcript.locator('.lucy-answer').last).to_contain_text('Pipelines')
            rail.get_by_role('button', name='Workflows', exact=True).click()
            expect(rail.get_by_role('button', name='Assembly', exact=True)).to_be_visible()

        # Keep the composer in view on a narrow screen while its action sheet is open.
        page.set_viewport_size({'width': 390, 'height': 740})
        toggle = dialog.get_by_role('button', name='Actions', exact=True)
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        expect(rail).to_be_hidden()
        composer = dialog.get_by_role('textbox', name='Message Lucy')
        expect(composer).to_be_in_viewport()
        transcript.evaluate('(node) => { node.scrollTop=node.scrollHeight; }')
        toggle.focus()
        toggle.press('Enter')
        expect(toggle).to_have_attribute('aria-expanded', 'true')
        expect(rail).to_be_visible()
        assert transcript.evaluate('(node) => node.scrollHeight - node.scrollTop - node.clientHeight < 3')
        expect(composer).to_be_in_viewport()
        rb, cb = rail.bounding_box(), composer.bounding_box()
        assert rb['x'] >= 0 and rb['x'] + rb['width'] <= 391
        assert rb['y'] + rb['height'] <= cb['y'] + 1
        assert rb['height'] <= 740 * .35 + 1
        page.keyboard.press('Escape')
        expect(rail).to_be_hidden()
        expect(toggle).to_be_focused()

        secret = 'sk-test-browser-export-9123456789abcdef'
        composer.fill('Please check api_key=' + secret + ' at /home/private-account/inputs/sample.fastq')
        composer.press('Enter')
        expect(transcript.locator('.lucy-answer').last).to_contain_text('Enter your API key in Lucy settings')
        toggle.click()
        exported, events = download_log(page, dialog, tmp_path)
        assert secret not in exported and 'private-account' not in exported
        assert 'BaSIS' in exported and 'GeneScope' in exported
        assert any(e['event'] == 'chat_turn' and e['message'] == '[Sensitive input omitted]' for e in events)
        assert not dev_store.jobs() and not dev_store.all('runs')
        browser.close()


def test_downstream_sidebar_saves_both_reviewed_drafts(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    store = dev_store
    activate_pinned_tool(store, 'basis', 'BACTOLOGIX_BASIS_SOURCE')
    activate_pinned_tool(store, 'micpscope', 'BACTOLOGIX_MICPSCOPE_SOURCE')
    store.put('settings', 'lucy-chat-provider', 'offline')
    folder = store.home / 'inputs' / 'sample-B'
    annotation = folder / 'annotation'
    annotation.mkdir(parents=True)
    for suffix in ('.faa', '.fna', '.gff'):
        (annotation / ('sample-B' + suffix)).write_text('Software test fixture.\n')
    register_sample(store, 'sample-B', str(folder), 'illumina_only')
    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        rail = dialog.get_by_role('region', name='Actions', exact=True)
        transcript = dialog.get_by_role('log')
        for position, (label, tool) in enumerate([('BaSIS', 'basis'), ('GeneScope', 'micpscope')]):
            rail.get_by_role('button', name=label, exact=True).click()
            rail.get_by_role('button', name='sample-B · registered annotation').click()
            if tool == 'micpscope':
                rail.get_by_role('button', name='Descriptors only').click()
            approve = rail.get_by_role('button', name='Approve plan', exact=True)
            expect(approve).to_be_visible()
            expect(transcript.locator('.lucy-answer').last).to_contain_text(label)
            assert len(store.all('runs')) == position
            approve.click()
            expect(rail.get_by_role('button', name='New ' + label + ' draft')).to_be_visible()
            run, = [r for r in store.all('runs') if r['tool'] == tool]
            assert run['sample']['id'] == 'sample-B'
            expect(transcript.locator('.lucy-answer').last).to_contain_text(run['id'])
            assert not store.jobs()
            rail.get_by_role('button', name='Workflows', exact=True).click()
        _, events = download_log(page, dialog, tmp_path)
        previews = [e for e in events if e['event'] == 'plan_preview']
        assert {s['args']['tool'] for e in previews for s in e['steps']} == {'basis', 'micpscope'}
        assert sum(e['event'] == 'tool_result' for e in events) == 2
        browser.close()


def test_large_lucy_window_follows_new_turns_and_reopen(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    store = dev_store
    store.put('settings', 'lucy-chat-provider', 'offline')
    for index in range(36):
        name = f'fixture-{index:02d}'
        folder = tmp_path / 'inputs' / name
        folder.mkdir(parents=True)
        register_sample(store, name, str(folder), 'illumina_only')

    def bottom_gap(log):
        return log.evaluate('node => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => '
                            'resolve(node.scrollHeight - node.clientHeight - node.scrollTop))))')

    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        page.set_viewport_size({'width': 1440, 'height': 900})
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        rail = dialog.get_by_role('region', name='Actions', exact=True)
        transcript = dialog.get_by_role('log')
        composer = dialog.get_by_role('textbox', name='Message Lucy')
        box = dialog.bounding_box()
        assert box['width'] > 1050 and box['height'] > 745 and rail.bounding_box()['width'] > 275

        for turns in (1, 2):
            composer.fill('list samples')
            composer.press('Enter')
            expect(transcript.locator('.lucy-answer')).to_have_count(turns)
            expect(transcript.locator('.lucy-answer').last).to_contain_text('fixture-24')
        assert transcript.evaluate('node => node.scrollHeight > node.clientHeight + 180')
        assert bottom_gap(transcript) < 3

        # Reproduce submitting a new request after reading an earlier part of a long answer.
        transcript.evaluate('node => {node.scrollTop = 0}')
        assert bottom_gap(transcript) > 180
        composer.fill('how many samples do I have?')
        composer.press('Enter')
        expect(transcript.locator('.lucy-answer').last).to_contain_text('36 registered samples')
        assert bottom_gap(transcript) < 3

        transcript.evaluate('node => {node.scrollTop = 0}')
        dialog.get_by_role('button', name='Close Lucy', exact=True).click()
        page.get_by_role('button', name='Open Lucy assistant').click()
        expect(transcript.locator('.lucy-answer').last).to_contain_text('36 registered samples')
        assert bottom_gap(transcript) < 3
        browser.close()


@pytest.mark.parametrize(('label', 'tool', 'checkout'), [
    ('BaSIS', 'basis', 'BACTOLOGIX_BASIS_SOURCE'),
    ('Assembly', 'hybas', 'BACTOLOGIX_HYBAS_V2_SOURCE'),
])
def test_save_and_edit_opens_correct_native_draft(dev_store, tmp_path, label, tool, checkout):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import customize_compute

    store = dev_store
    activate_pinned_tool(store, tool, checkout)
    store.put('settings', 'lucy-chat-provider', 'offline')
    name = 'sample-to-edit'
    folder = tmp_path / name
    if tool == 'hybas':
        reads = folder / 'raw' / 'illumina'
        reads.mkdir(parents=True)
        for mate in (1, 2):
            (reads / f'sample_R{mate}.fastq').write_text('@sample\nACGT\n+\nIIII\n')
    else:
        annotation = folder / 'annotation'
        annotation.mkdir(parents=True)
        for suffix in ('.faa', '.fna', '.gff'):
            (annotation / (name + suffix)).write_text('Software test fixture.')
    register_sample(store, name, str(folder), 'illumina_only')
    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        rail = dialog.get_by_role('region', name='Actions', exact=True)
        rail.get_by_role('button', name=label, exact=True).click()
        rail.get_by_role('button', name=name, exact=False).click()
        save_and_edit = rail.get_by_role('button', name='Save and edit options', exact=True)
        expect(save_and_edit).to_be_visible()
        assert not store.all('runs')
        save_and_edit.click()
        editor = page.locator('.run-wizard')
        expect(editor).to_be_visible()
        expect(dialog).to_be_hidden()
        run, = store.all('runs')
        assert run['tool'] == tool and run['sample']['id'] == name
        assert page.url.endswith('#drafts/revise/' + run['id'])
        customize_compute(page)
        cores = str(1 if run['cores'] != 1 else 2)
        editor.get_by_label('CPU cores per run', exact=True).fill(cores)
        editor.get_by_role('button', name='Review changes', exact=True).click()
        editor.get_by_role('button', name='Save changes', exact=True).click()
        expect(editor).to_be_hidden()
        updated, = store.all('runs')
        assert updated['id'] == run['id'] and updated['cores'] == int(cores)
        assert not store.jobs()
        browser.close()


def test_report_lucy_binds_only_the_report_selected_by_the_reader(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright
    from bactologix.ui_backend import dispatch

    store = dev_store
    store.put('settings', 'lucy-chat-provider', 'offline')
    reports = [('Calibration A', 'zircon-7354'), ('Calibration B', 'cobalt-2681')]
    for title, marker in reports:
        path = tmp_path / (title + '.html')
        path.write_text(f'<html><body><h1>{title}</h1><h2>Measurements</h2>'
                        f'<p>Calibration marker: {marker}.</p><h2>Audit appendix</h2>'
                        f'<p>Archive ledger entry: unquoted-internal-{marker}.</p></body></html>')
        dispatch(store, 'register_report', {'name': title, 'path': str(path)})
    before = store.all('reports')
    with serve_workspace(tmp_path) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page, _ = open_lucy(browser, url)
        dialog = page.get_by_role('dialog', name='Lucy', exact=True)
        expect(dialog.get_by_role('heading', name='Lucy AWARE', exact=True)).to_be_visible()
        expect(dialog.locator('#lucy-origin-label')).to_contain_text('Home')
        dialog.get_by_role('button', name='Close Lucy', exact=True).click()
        page.get_by_role('link', name='Samples', exact=True).click()
        page.get_by_role('button', name='Open Lucy assistant').click()
        dialog.get_by_role('textbox', name='Message Lucy').fill('What screen am I on?')
        dialog.get_by_role('textbox', name='Message Lucy').press('Enter')
        expect(dialog.locator('.lucy-answer').last).to_contain_text('Samples')
        dialog.get_by_role('button', name='Close Lucy', exact=True).click()
        page.get_by_role('link', name='Results & reports', exact=True).click()
        for index, (title, marker) in enumerate(reports):
            viewer = page.locator('[data-modal-kind="report"]')
            if index == 0:
                row = page.get_by_role('row').filter(has_text=title)
                row.locator('[data-action="open-report"]').click()
                expect(viewer.locator('iframe')).to_be_visible()
                viewer.get_by_role('button', name='Open Lucy assistant').click()
            else:
                page.get_by_role('button', name='Open Lucy assistant').click()
                picker = dialog.get_by_label('Choose a report')
                option = picker.get_by_role('option').filter(has_text=title)
                picker.select_option(value=option.get_attribute('value'))
                dialog.get_by_role('button', name='Open selected report').click()
                expect(viewer.locator('iframe')).to_be_attached()
            expect(dialog.locator('#lucy-origin-label')).to_contain_text(title)
            read = dialog.get_by_role('button', name='Read this report', exact=True)
            expect(read).to_be_enabled()
            composer = dialog.get_by_role('textbox', name='Message Lucy')
            latest = dialog.locator('.lucy-answer').last
            composer.fill('What is the calibration marker?')
            composer.press('Enter')
            expect(latest).to_contain_text('Read this report')
            expect(latest).not_to_contain_text(marker)
            read.click()
            expect(dialog.get_by_role('button', name='Summarize this report')).to_be_enabled()
            composer.fill('What is the calibration marker?')
            composer.press('Enter')
            expect(latest).to_contain_text(marker)
            expect(latest).not_to_contain_text(reports[1 - index][1])
            expect(latest.get_by_role('region', name='Sources')).to_contain_text(title)
            if index == 1:
                exported, _ = download_log(page, dialog, tmp_path)
                assert all(f'Calibration marker: {value}' in exported for _, value in reports)
                assert 'unquoted-internal-' not in exported
            dialog.get_by_role('button', name='Close Lucy', exact=True).click()
            viewer.get_by_role('button', name='Close dialog', exact=True).click()
        assert store.all('reports') == before and not store.jobs()
        browser.close()


if __name__ == '__main__':
    from bactologix import lucy_provider
    from streamlit.web import cli
    if os.getenv('LUCY_TEST_QUESTION_FILE'):
        from bactologix import lucy_capacity
        lucy_capacity._pressure = lambda: True
    lucy_provider._open = simulated_openai
    cli.main()
