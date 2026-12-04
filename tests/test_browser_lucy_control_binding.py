"""Real DOM guards for conversational access to the native workspace."""
import os
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance job to run Chromium')


def test_native_surface_confirmation_and_inputs():
    from playwright.sync_api import sync_playwright
    script = (Path(__file__).parents[1] / 'src/bactologix/ui/lucy_controls.js').read_text()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page()
        page.set_content('''<div class="bacto-root"><div class="app-shell"><div id="crumb">Runs</div>
          <table><tr data-run-row="run-7"><td>Test isolate</td><td><button id="launch" data-action="run">Launch run</button><label>Budget<input id="run-budget" value="1"></label></td></tr></table>
          <details><summary>Tools</summary><button>Hidden tool</button></details>
          <label for="size">RAM</label><input type="number" id="size" value="1000" min="512">
          <input autocomplete="one-time-code" aria-label="Login code" value="SENSITIVE">
          <input type="file" aria-label="Choose file"><input id="confirmation" aria-label="Type DELETE to confirm" value="SENSITIVE">
          <input type="checkbox" aria-label="I have reviewed these changes"><input type="checkbox" aria-label="Extra"><input type="radio" name="day" aria-label="Morning">
          <select aria-label="Mode"><option value="off">Off</option><option value="auto">Automatic</option></select>
          <a href="#jobs" data-nav="jobs">Activity</a><button role="tab" data-action="isolate-tab">Files</button>
          <svg class="isolate-graph" height="40" width="120"><g class="history-node" data-action="isolate-node" role="button" aria-label="Select assembly"><rect x="4" y="4" width="32" height="22"></rect></g></svg>
          <pre><button>Embedded markup</button></pre>
          <iframe srcdoc="<button>External control</button>"></iframe>
          <div hidden><button>Hidden</button></div><button disabled>Cannot launch</button>
        </div><div id="modal-root"></div><div id="lucy-root"><button>Cancel Lucy</button></div></div>''')
        page.add_script_tag(content=script)
        page.evaluate('''() => {
            window.makeApi = () => createLucyControls(document.querySelector('.bacto-root'), () => 'runs');
            window.shot = () => window.snapshot = makeApi().capture();
            window.submit = (label, op, value, token) => makeApi().apply({
                id:snapshot.controls.find(c => c.label===label).id,op,value},snapshot,token);
            window.events=[];
            for (const type of ['click','input','change']) document.addEventListener(type,e=>events.push([type,e.target.id,e.target.value]));
        }''')
        shot = page.evaluate('shot()')
        rows = {row['label']: row for row in shot['controls']}
        assert not {'Hidden tool', 'Hidden', 'External control', 'Cancel Lucy'} & rows.keys()
        assert 'Embedded markup' not in rows and rows['Activity']['kind'] == 'nav' and rows['Files']['kind'] == 'tab'
        assert page.evaluate('submit("Select assembly","click")')['ok']
        assert rows['Cannot launch']['disabled'] and 'run-7' in rows['Launch run']['target']
        assert rows['Mode']['options'][1] == {'label': 'Automatic', 'value': 'auto', 'disabled': False}
        for name in ['Choose file', 'Login code', 'Type DELETE to confirm']:
            assert rows[name]['manual'] and 'value' not in rows[name]
            assert not page.evaluate('(name)=>submit(name,"set","secret")', name)['ok']
        assert 'SENSITIVE' not in str(shot)
        assert rows['Type DELETE to confirm']['acknowledgement'] is True
        assert page.evaluate('makeApi().humanInput("yes",snapshot)') is None
        assert page.evaluate("""makeApi().humanInput('type "DELETE" into "Type DELETE to confirm"',snapshot)""")['ok']
        assert page.locator('#confirmation').input_value() == 'DELETE'
        assert page.evaluate("""makeApi().humanInput('set "Type DELETE to confirm" to "Case Sensitive"',snapshot)""")['ok']
        assert page.locator('#confirmation').input_value() == 'Case Sensitive'
        assert page.evaluate("""makeApi().humanInput('check "I have reviewed these changes"',snapshot)""")['ok']
        assert page.get_by_role('checkbox', name='I have reviewed these changes').is_checked()
        assert page.evaluate("""makeApi().humanInput('set Login code to 123456',snapshot).sensitive""")
        assert page.locator('[aria-label="Login code"]').input_value() == 'SENSITIVE'
        assert not page.evaluate('submit("RAM","set","3")')['ok']
        assert page.evaluate('submit("RAM","set","2000")')['ok']
        assert page.evaluate('events.filter(e=>e[1]==="size").map(e=>e[0])') == ['input', 'change']
        assert page.evaluate('submit("Mode","set","Automatic")')['ok']
        assert page.evaluate('submit("Extra","set",true)')['ok']
        assert page.evaluate('submit("Morning","set",true)')['ok']
        assert page.evaluate('submit("Tools","click")')['ok']
        shot = page.evaluate('shot()')
        assert 'Hidden tool' in [r['label'] for r in shot['controls']]
        confirm = page.evaluate('submit("Launch run","click")')
        assert not confirm['ok'] and 'run-7' in confirm['message']
        page.locator('#run-budget').fill('2')
        assert not page.evaluate('(token)=>submit("Launch run","click",undefined,token)', confirm['confirmation'])['ok']
        assert page.evaluate("events.filter(e=>e[0]==='click' && e[1]==='launch').length") == 0
        page.evaluate('shot()')
        token = page.evaluate('submit("Launch run","click").confirmation')
        # Changing unrelated page inputs must not invalidate this run's approval.
        page.locator('#size').fill('1500')
        # Streamlit can replace equivalent nodes and reconstruct the control API between turns.
        page.evaluate("document.querySelector('button[data-action=run]').outerHTML=document.querySelector('button[data-action=run]').outerHTML")
        assert page.evaluate('(token)=>submit("Launch run","click",undefined,token)', token)['ok']
        assert not page.evaluate('(token)=>submit("Launch run","click",undefined,token)', token)['ok']
        page.evaluate("""document.querySelector('#modal-root').innerHTML='<section role="dialog" data-modal-kind="review"><h2 id="modal-title">Review selected isolate</h2><button data-action="close">Close</button></section>'""")
        assert not page.evaluate('submit("Launch run","click")')['ok']
        shot = page.evaluate('shot()')
        assert [c['label'] for c in shot['controls']] == ['Close']
        page.evaluate('''document.querySelector('[role=dialog]').outerHTML='<section role="dialog" data-modal-kind="log"><pre class="log-output">Preparing environment\\nRead pass completed</pre></section>' ''')
        assert 'Read pass completed' in page.evaluate('shot()')['text']
        browser.close()
