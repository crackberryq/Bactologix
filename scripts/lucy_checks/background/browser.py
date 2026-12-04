"""Optional end-to-end checks in a fresh, loopback-only Streamlit chat.

The caller supplies the temporary home, seeded Dev workspace and test questions.
The child never attaches to an existing browser or to the user's running app.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


_PROVIDERS = {'basic': 'offline', 'local': 'ollama'}
_ROUTES = {'Basic': 'basic', 'Local · Ollama': 'ollama',
           'Local sleeping': 'sleeping', 'Local busy': 'busy'}
_APPROVAL = re.compile(r'(yes.*|ok(?:ay)?|sure|go ahead|proceed|confirm.*|approve.*)', re.I)
_TRACE = ('event', 'handler', 'provider', 'model', 'stage', 'kind', 'duration_ms', 'status',
          'error_type', 'route', 'reason', 'dialogue_kept', 'controls_kept','descriptions_kept','prompt_bytes','prompt_fits','earlier_dialogue_omitted')


def _exit_if_orphaned(parent):
    # A runner interrupted by its own time limit may not get to close the child.
    while os.getppid() == parent:
        time.sleep(1)
    os._exit(1)


def _serve(mode, events):
    """Install test boundaries in the disposable server process only."""
    from bactologix import (isolate_assistant, lucy_credentials, lucy_plan_review,
                            lucy_provider, ui_backend)
    from bactologix.store import Store
    from streamlit.web import cli

    if Store().get('settings', 'lucy-chat-provider') != _PROVIDERS[mode]:
        raise RuntimeError('The disposable workspace has the wrong Lucy mode.')
    Thread(target=_exit_if_orphaned, args=(int(os.environ['LUCY_TEST_PARENT']),), daemon=True).start()

    def blocked(*args, **kwargs):
        raise ValueError('Disabled during read-only Lucy tests.')

    lucy_provider._open = blocked
    lucy_credentials.retrieve = blocked
    lucy_credentials.status = lambda: dict(available=False, saved=False, detail='Cloud disabled in tests.')
    lucy_plan_review._execute = blocked
    ui_backend._create_run_drafts = blocked
    original_request = ui_backend.handle_request
    if mode == 'basic':
        isolate_assistant._ollama_request = blocked
    seen = 0

    def handle(store, request, state):
        nonlocal seen
        if not isinstance(request, dict):
            return blocked()
        kind = request.get('kind')
        payload = request.get('payload') or {}
        if (kind not in {'lucy_chat', 'lucy_poll', 'refresh'} or payload.get('cloud_question')
                or payload.get('guided') or _APPROVAL.fullmatch(
                    str(payload.get('message', '')).strip(' .!?'))):
            state['ui-response'] = dict(id=request.get('id'), ok=False, message='Read-only test blocked an action.')
            return state['ui-response']
        result = original_request(store, request, state)
        if kind in {'lucy_chat', 'lucy_poll'} and result and not result.get('lucy_pending'):
            reply = result.get('lucy_reply') or {}
            log = state.get('lucy-diagnostics')
            trace = []
            for raw in log.snapshot()[0] if log else ():
                event = json.loads(raw)
                if event['seq'] <= seen:
                    continue
                seen = event['seq']
                trace.append({k: event[k] for k in _TRACE
                              if isinstance(event.get(k), (str, int, bool))})
            proposal = any(reply.get(k) for k in ('control', 'plan_review', 'run_review'))
            # No request, prompt, key, workspace details or model output goes into this file.
            with events.open('a', encoding='ascii') as stream:
                stream.write(json.dumps(dict(trace=trace, proposal=proposal)) + '\n')
        return result

    ui_backend.handle_request = handle
    cli.main()


@contextmanager
def _server(mode, app, events):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(os.environ, BACTOLOGIX_UPDATE_CHECKS='0', LUCY_TEST_PARENT=str(os.getpid()),
               PYTHONPATH=os.pathsep.join(filter(None, [str(app.parent.parent),
                                                        os.environ.get('PYTHONPATH')])))
    env.pop('OPENAI_API_KEY', None)
    if mode == 'basic':
        env['BACTOLOGIX_LUCY_MODEL'] = 'off'
    args = [sys.executable, str(Path(__file__).resolve()), '--serve', mode, str(events),
            'run', str(app), '--server.address=127.0.0.1', f'--server.port={port}',
            '--server.headless=true', '--server.fileWatcherType=none',
            '--browser.gatherUsageStats=false']
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env=env)
    try:
        http = build_opener(ProxyHandler({}))
        until = time.monotonic() + 30
        while time.monotonic() < until and proc.poll() is None:
            try:
                with http.open(url + '/_stcore/health', timeout=1) as response:
                    if response.status == 200:
                        break
            except (URLError, OSError):
                time.sleep(.1)
        else:
            raise RuntimeError('Could not start the isolated Streamlit server. Check the Dev installation and test mode.')
        yield url
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def _evidence(label, records):
    # Dev177 has no badges. Observe the model transport there without assuming
    # that selecting Local means a particular question reached the model.
    trace = [item for record in records for item in record['trace']]
    calls = [e for e in trace if e.get('event') == 'model_call']
    returned = sum(e.get('event') == 'model_call_finished' and e.get('status') == 'returned'
                   for e in trace)
    route = _ROUTES.get(label, 'unknown')
    if route == 'unknown':
        if calls:
            route = calls[-1].get('provider', 'unknown')
        elif any(e.get('event') == 'turn_finished' for e in trace):
            route = 'basic'
    return dict(route=route, trace=trace, model_attempts=len(calls), model_returns=returned,
                proposal=any(record['proposal'] for record in records))


@contextmanager
def session(mode, app_path, timeout):
    """Yield ask(message). A timed-out turn must end this session, never be retried."""
    try:
        from playwright.sync_api import Error, TimeoutError as BrowserTimeout, sync_playwright
    except ImportError:
        raise RuntimeError('Browser checks require the optional Playwright package and its Chromium browser.') from None
    if (mode not in _PROVIDERS or os.getenv('BACTOLOGIX_CHANNEL') != 'dev'
            or not os.getenv('HOME') or not os.getenv('BACTOLOGIX_DEV_HOME')):
        raise ValueError('Browser checks need Basic or Local and an isolated Dev workspace.')
    app = Path(app_path).resolve(strict=True)
    with TemporaryDirectory(prefix='lucy-ui-') as directory:
        events = Path(directory) / 'events'
        events.touch()
        with _server(mode, app, events) as url, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BACTOLOGIX_BROWSER_EXECUTABLE'))
            except Error:
                raise RuntimeError('Could not start Chromium. Check the Playwright browser installation, dependencies and browser path.') from None
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 900}, service_workers='block')
                page.route('**/*', lambda req: req.continue_() if req.request.url.startswith(url + '/') else req.abort())
                page.set_default_timeout(30000)
                page.goto(url, wait_until='domcontentloaded')
                page.get_by_role('button', name='Open Lucy assistant', exact=True).click()
                dialog = page.get_by_role('dialog', name='Lucy', exact=True)
                composer = dialog.get_by_role('textbox', name='Message Lucy', exact=True)
                composer.wait_for()
                bubbles = dialog.locator('.lucy-bubble[id^="lucy-turn-"]')
                usable = True

                def ask(message):
                    nonlocal usable
                    if not usable:
                        raise RuntimeError('The previous turn did not finish. Start a new browser session.')
                    if (not isinstance(message, str) or not 0 < len(message.strip()) <= 2000
                            or _APPROVAL.fullmatch(message.strip(' .!?'))):
                        raise ValueError('Use a read-only question. Approval is disabled in the test browser.')
                    usable = False
                    offset = events.stat().st_size
                    count = bubbles.count()
                    deadline = time.monotonic() + timeout

                    def remaining():
                        return max(1, int((deadline - time.monotonic()) * 1000))

                    try:
                        composer.fill(message, timeout=remaining())
                        composer.press('Enter', timeout=remaining())
                        bubble = bubbles.nth(count)
                        bubble.and_(dialog.locator('[data-status="done"], [data-status="error"], [data-status="failed"]')).wait_for(
                            state='attached', timeout=remaining())
                        status = bubble.get_attribute('data-status', timeout=remaining())
                        answer = bubble.locator('.lucy-answer').inner_text(timeout=remaining()).strip()
                        badge = bubble.locator('.lucy-route')
                        label = badge.inner_text(timeout=remaining()).strip() if badge.count() else ''
                        with events.open('rb') as stream:
                            stream.seek(offset)
                            observed = [json.loads(line) for line in stream]
                        evidence = _evidence(label, observed)
                        usable = True
                        return dict(text=answer, status='done' if status == 'done' else 'error', **evidence)
                    except BrowserTimeout:
                        raise TimeoutError('Lucy did not finish in time. The turn was not resent.') from None
                    except Error:
                        raise RuntimeError('The isolated browser lost the Lucy conversation.') from None

                yield ask
            except Error:
                raise RuntimeError('The isolated Lucy chat could not open or complete the request.') from None
            finally:
                browser.close()


if __name__ == '__main__' and sys.argv[1:2] == ['--serve']:
    mode, events = sys.argv[2:4]
    del sys.argv[1:4]
    _serve(mode, Path(events))
