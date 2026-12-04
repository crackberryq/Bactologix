"""Read the resource monitor and control availability without a model or worker."""
import os

import pytest

from bactologix.lucy_screen_read import answer


JOB = dict(page='jobs', dialog='usage', job_id='job-monitor')
POINTS = dict(page='jobs', dialog='usage', chart_job_id='job-monitor', chart_points={
    'CPU use (%)': [['0–1.25', '0 %'], ['1.25–2', 'Unavailable'], ['2–5', '170 % (partial)']],
    'Download rate': [['0–1.25', '<1 B/s'], ['1.25–2', '1 KiB/s'], ['2–5', '0 B/s']],
})


@pytest.mark.parametrize(('question', 'expected'), [
    ('What was CPU at the third interval?', 'Interval 3 · 2–5 seconds · 170 % (partial)'),
    ('Read CPU chart point 2', 'Interval 2 · 1.25–2 seconds · Unavailable'),
    ('Read CPU intervals 1 through 3', 'Interval 1 · 0–1.25 seconds · 0 %'),
    ('Read the last network point', '0 B/s'),
    ('Show the first download interval', '<1 B/s'),
    ('Read download point 2', '1 KiB/s'),
    ('Read CPU interval 4', 'no interval 4'),
    ('Read CPU intervals 1 to 12', 'up to 10'),
    ('Read CPU interval 0', 'interval 1 or later'),
    ('Read the second CPU bar', 'Gaps have no bar'),
    ('Read the CPU interval for job-elsewhere', 'different job'),
])
def test_chart_intervals(question, expected):
    assert expected in answer(question, POINTS, JOB)


def test_chart_scope_and_pagination():
    question = 'Read RAM chart intervals'
    data = dict(POINTS, chart_points={'Sampled RAM (MiB)': [['0–1', '100 MiB']] * 98 + [None]})
    reply = answer(question, data, JOB)
    assert reply.count('100 MiB') == 10 and '11 to 20' in reply
    assert 'No readable measurement' in answer('read the 99th RAM interval', data, JOB)
    assert 'changed' in answer(question, data, dict(JOB, job_id='job-changed'))
    assert 'changed' in answer(question, data, dict(JOB, dialog='log'))
    assert 'No chart intervals' in answer(question, dict(page='jobs', dialog='usage'), JOB)
    assert answer('Open the CPU chart and read point 3', data, JOB) is None
    peak = dict(POINTS, facts=[dict(section='Job resource charts', label='Download rate', value='Peak 2 KiB/s.')])
    assert 'Peak 2 KiB/s.' in answer('What is the peak download chart value?', peak, JOB)


def test_disabled_questions_use_only_displayed_notes():
    observed = dict(page='overview', disabled=[
        dict(label='Save', note='Choose a destination.'),
        dict(label='Save copy', note='Select a copy.'),
        dict(label='Refresh', note=''),
    ])
    origin = dict(page='overview')
    assert 'Choose a destination.' in answer('Why is the Save button greyed out?', observed, origin)
    assert 'No explanation is shown.' in answer('Why is Refresh disabled?', observed, origin)
    assert 'Save copy' not in answer('Why is Save disabled?', observed, origin)
    assert answer('What is the point of a CPU?', observed, origin) is None
    assert 'Refresh' in answer('Which controls are disabled here?', observed, origin)
    assert 'changed' in answer('Show disabled buttons', observed, dict(page='jobs'))
    assert answer('Enable the disabled Save button', observed, origin) is None
    assert answer('Show disabled controls and save', observed, origin) is None


@pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1', reason='Enable Chromium acceptance')
def test_monitor_and_disabled_controls_in_lucy(tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    from bactologix.store import Store
    from bactologix.ui_backend import handle_request
    from test_browser import render_component

    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL', 'dev')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'off')
    monkeypatch.setenv('BACTOLOGIX_UPDATE_CHECKS', '0')
    store = Store(tmp_path / 'workspace')
    # A completed software-only fixture supplies the job identity checked by Lucy.
    with store.connect() as db:
        db.execute("INSERT INTO jobs(id,kind,payload,status,created) VALUES(?,?,?,?,?)",
                   (JOB['job_id'], 'monitor', '{}', 'succeeded', '2026-01-01T00:00:00+00:00'))
    session = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1280, 'height': 720}, locale='en-US')
        page.set_default_timeout(6000)
        render_component(page, store)
        page.evaluate("""id => {
          const root=document.querySelector('#component-host').shadowRoot.querySelector('.bacto-root');
          root._workspaceState.modal={kind:'usage',id};
          window.usageFixture={id,summary:{kind:'monitor',job_status:'succeeded',elapsed_s:5,samples:2},points:[
            {start_s:0,end_s:1.25,observed:1,cpu_s:0,rss_peak_mb:4,observed_network_s:1.25,rx_bytes:1280,tx_bytes:0},
            {start_s:1.25,end_s:2,observed:0,cpu_s:0,unavailable:1},
            {start_s:2,end_s:5,observed:1,cpu_s:5.1,rss_peak_mb:8,unavailable:1}]};
          acceptanceRender({id:'first',ok:true,keep_modal:true,usage:usageFixture});
        }""", JOB['job_id'])
        summary = page.locator('#usage-cpu-intervals')
        summary.focus()
        summary.press('Enter')
        table = page.get_by_role('table', name='CPU use (%) by elapsed job time')
        expect(table).to_be_visible()
        expect(table.get_by_role('columnheader')).to_have_text(['Interval', 'Elapsed (s)', 'Reading'])
        expect(table.get_by_role('rowheader')).to_have_text(['1', '2', '3'])
        expect(table).to_contain_text('Unavailable')
        # The accessible version must use the very same grouped intervals as
        # the SVG, including the shorter final group. It stays open on refresh.
        page.evaluate("""() => {
          const points=Array.from({length:101},(_,i)=>({
            start_s:i,end_s:i+1,observed:1,cpu_s:i%2?2:0,rss_peak_mb:null
          }));
          acceptanceRender({id:'grouped',ok:true,keep_modal:true,usage:{...usageFixture,points}});
        }""")
        expect(table.get_by_role('rowheader')).to_have_count(51)
        expect(table.get_by_role('row').nth(1)).to_contain_text('100 %')
        expect(table.get_by_role('row').last).to_contain_text('100–101')
        expect(page.locator('.usage-chart svg rect')).to_have_count(51)
        for width, height in ((1280, 720), (320, 568)):
            page.set_viewport_size({'width': width, 'height': height})
            assert page.locator('.modal-body').evaluate('n => n.scrollWidth <= n.clientWidth + 1')
        page.set_viewport_size({'width': 1280, 'height': 720})
        page.evaluate("() => {acceptanceRender({id:'again',ok:true,keep_modal:true,usage:usageFixture});}")
        expect(table).to_be_visible()
        expect(page.locator('.usage-intervals[open]')).to_have_count(1)
        page.locator('#modal-root [data-action=assistant-open]').click()
        composer = page.get_by_role('textbox', name='Message Lucy')

        def add_disabled_controls():
            page.locator('.usage-toolbar').evaluate("""node=>node.insertAdjacentHTML('beforeend',
              '<button disabled aria-describedby="hint">Save</button><p id="hint">Choose a destination.</p>'+
              '<button disabled hidden>Hidden action</button><button disabled title="/private/file">Other</button>'+
              '<input readonly aria-label="Reference" value="private value"><input disabled type="password">')""")

        def ask(question):
            composer.fill(question)
            composer.press('Enter')
            request = page.wait_for_function("""text=>acceptanceEvents.map(e=>e.value).find(
                v=>v.kind==='lucy_chat'&&v.payload.message===text)""", arg=question).json_value()
            snapshot = request['payload']['snapshot']
            assert '170 % (partial)' not in snapshot['text']
            response = handle_request(store, request, session)
            assert response['ok'] and response.get('lucy_pending'), response
            session['lucy-turn']['future'].result(timeout=5)
            page.evaluate('result=>{acceptanceRender(result)}', response)
            poll = page.wait_for_function("""id=>acceptanceEvents.map(e=>e.value).find(
                v=>v.kind==='lucy_poll'&&v.payload.request_id===id)""", arg=response['lucy_pending']).json_value()
            response = handle_request(store, poll, session)
            assert response.get('lucy_reply', {}).get('screen_observation'), response
            page.evaluate('result=>{acceptanceRender(result)}', response)
            return response['lucy_reply']['text'], snapshot['observations']

        # Unrelated hidden text must never travel as an interval reading.
        page.locator('#usage-ram-intervals').evaluate("""summary => {
          summary.parentElement.querySelector('tbody td:last-child').textContent='private note';
        }""")
        reply, observations = ask('Read the third CPU interval')
        assert observations['chart_points']['Sampled RAM (MiB)'][0] is None
        assert 'private note' not in str(observations)
        assert '2–5 seconds · 170 % (partial)' in reply
        assert 'disabled' not in observations
        assert '1 KiB/s' in ask('Read download point 1')[0]  # Closed disclosure.
        assert 'Elapsed (s) — 1.25–2' in ask('Read row 2 of table 1')[0]
        add_disabled_controls()
        reply, observations = ask('Why is the Save button disabled?')
        assert 'Choose a destination.' in reply
        assert 'chart_points' not in observations
        assert all(text not in str(observations['disabled']) for text in
                   ('Hidden action', '/private/file', 'private value', 'password'))
        add_disabled_controls()
        assert 'Read-only field' in ask('Which controls are disabled?')[0]
        browser.close()
