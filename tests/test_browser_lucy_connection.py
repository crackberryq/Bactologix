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


def test_guided_save_and_edit_from_live_workspace(dev_store, tmp_path):
    from playwright.sync_api import expect, sync_playwright
    from bactologix import release_contract
    from bactologix.catalog import DATA

    checkout = os.getenv('BACTOLOGIX_HYBAS_V2_SOURCE')
    if not checkout:
        pytest.skip('The pinned development HybAs checkout is required.')
    store = dev_store
    build = next(row for row in json.loads((DATA / 'development-v1.json').read_text())['builds']
                 if row['tool'] == 'hybas' and row.get('preferred'))
    source = store.home / 'sources/hybas'
    source.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', '--', checkout, str(source)], check=True)
    subprocess.run(['git', '-C', str(source), 'checkout', '--quiet', '--detach', build['commit']], check=True)
    store.put('release_approvals', 'hybas:' + build['commit'], build)
    release_contract.preflight(store, 'hybas', build['commit'], source)
    store.put('installs', 'pilot-test', {'id':'pilot-test','tool':'hybas','ready':True,'source':str(source),
              'controller':str(store.home / 'controllers/hybas'), 'version':{'commit':build['commit'],'ref':build['tag']}})
    store.put('settings', 'active-hybas', 'pilot-test')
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
        assert updated['id'] == run['id']
        assert 'aware_mode: off' in updated['config'] or "aware_mode: 'off'" in updated['config']
        assert not store.jobs()
        dialog.get_by_role('button', name='Back to commands').click()
        composer.fill('list samples')
        composer.press('Enter')
        expect(dialog.locator('.lucy-answer').last).to_contain_text('sample-A')
        browser.close()


if __name__ == '__main__':
    from bactologix import lucy_provider
    from streamlit.web import cli
    lucy_provider._open = simulated_openai
    cli.main()
