"""Offline full Streamlit/Chromium exploratory UI verification on a clean, empty workspace."""
from pathlib import Path
from contextlib import contextmanager
import io
import json
import os
import socket
import subprocess
import sys
from tempfile import mkdtemp
from time import monotonic, sleep
from urllib.request import urlopen

HERE=Path(__file__).resolve().parent
ROOT=Path.cwd()
WORK=Path(os.environ['UI_VERIFY_TMP']) if os.getenv('UI_VERIFY_TMP') else Path(mkdtemp(prefix='lucy-check-'))

def serve():
    from bactologix import isolate_assistant, lucy_capacity, lucy_credentials, lucy_provider
    from streamlit.web import cli
    def local(*args,**kwargs):
        (WORK/'local-invocation').write_text('local inference called')
        raise RuntimeError('unexpected local invocation')
    def cloud(request,timeout=0):
        body=json.loads(request.data.decode())
        with (WORK/'cloud.jsonl').open('a') as f:
            f.write(json.dumps(body)+'\n')
        msg='Cloud reply for reviewed text only.'
        if body.get('tools'):
            output={'type':'function_call','name':body['tools'][0]['name'],'arguments':json.dumps({'reply':{'kind':'chat','text':msg}})}
        else:
            sleep(1.8)
            output={'type':'message','content':[{'type':'output_text','text':json.dumps({'answer':msg,'lookup':'List saved drafts'})}]}
        return io.BytesIO(json.dumps({'status':'completed','output':[output]}).encode())
    lucy_capacity._pressure=lambda:not (WORK/'pressure-cleared').exists()
    lucy_capacity._COOLDOWN=1
    lucy_credentials.status=lambda:{'available':True,'saved':True,'storage':'synthetic','detail':''}
    lucy_credentials.retrieve=lambda:'synthetic-local-only'
    lucy_provider._open=cloud
    isolate_assistant._ollama_post=local
    cli.main()

@contextmanager
def server():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    argv=[sys.executable,__file__,'run',str(ROOT/'src/bactologix/app.py'),'--server.address=127.0.0.1',f'--server.port={port}','--server.headless=true','--server.fileWatcherType=none','--browser.gatherUsageStats=false']
    with (WORK/'streamlit.log').open('w') as f:
        proc=subprocess.Popen(argv,stdout=f,stderr=subprocess.STDOUT)
        try:
            deadline=monotonic()+28
            while monotonic()<deadline and proc.poll() is None:
                try:
                    with urlopen(url+'/_stcore/health',timeout=1) as r:
                        if r.status==200:break
                except OSError:
                    sleep(.15)
            else:raise RuntimeError('server failed')
            yield url
        finally:
            proc.terminate()
            try:proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait()

def report(name):
    print('PASS',name,flush=True)
def cloud_count():
    return len((WORK/'cloud.jsonl').read_text().splitlines()) if (WORK/'cloud.jsonl').exists() else 0

def read_smoke(page,url,store):
    from playwright.sync_api import expect
    page.goto(url)
    button=lambda name:page.get_by_role('button',name=name,exact=True)
    launch=button('Open Lucy assistant')
    launch.focus()
    launch.press('Enter')
    chat=page.get_by_role('dialog',name='Lucy',exact=True)
    composer=chat.get_by_role('textbox',name='Message Lucy')
    log=chat.get_by_role('log')
    expect(composer).to_be_focused()
    report('keyboard opens Lucy and focuses the composer')
    composer.press('Escape')
    expect(chat).to_have_count(0)
    expect(launch).to_be_focused()
    report('Esc closes and restores launcher focus')
    launch.press('Enter')
    expect(composer).to_be_focused()
    def ask(q):
        before=log.locator('.lucy-bubble[data-status]').count()
        composer.fill(q)
        composer.press('Enter')
        bubble=log.locator('.lucy-bubble[data-status]').nth(before)
        expect(bubble).to_have_attribute('data-status',__import__('re').compile('done|failed|error'),timeout=15000)
        return bubble.inner_text()
    cases={
       'check my results':'no saved results',
       'do i have any assembly rsults ready?':'no saved final assemblies',
       'isolate 13 results':'no matching isolate',
       'list the samples with hybas resuls':'no matching HybAs results',
       'do i have any drafts waiting?':'0 saved drafts',
       'check my drafts':'0 saved drafts',
       "how many isdolates do i have'":'0 registered samples',
       'how many samples do i have':'0 registered samples',
    }
    for q, expected in cases.items():
        result=ask(q)
        assert expected in result and 'Basic' in result,(q,result)
        print('PASS',q,'=>',result[:480],flush=True)
    assert not store.jobs() and not cloud_count() and not (WORK/'local-invocation').exists()

def check(page,url,store):
    from playwright.sync_api import expect
    page.goto(url)
    button=lambda name:page.get_by_role('button',name=name,exact=True)
    launch=button('Open Lucy assistant')
    launch.focus()
    launch.press('Enter')
    chat=page.get_by_role('dialog',name='Lucy',exact=True)
    composer=chat.get_by_role('textbox',name='Message Lucy')
    log=chat.get_by_role('log')
    expect(composer).to_be_focused()
    report('keyboard opens Lucy and focuses the composer')
    composer.press('Escape')
    expect(chat).to_have_count(0)
    expect(launch).to_be_focused()
    report('Esc closes and restores launcher focus')
    launch.press('Enter')
    expect(composer).to_be_focused()
    for key in ['Tab']*18 + ['Shift+Tab']*18:
        page.keyboard.press(key)
        assert chat.evaluate('(node) => node.contains(node.getRootNode().activeElement)'), key+' escaped Lucy'
    report('Tab and reverse Tab remain inside Lucy')
    def ask(q):
        before=log.locator('.lucy-bubble[data-status]').count()
        composer.fill(q)
        composer.press('Enter')
        bubble=log.locator('.lucy-bubble[data-status]').nth(before)
        expect(bubble).to_have_attribute('data-status','done',timeout=15000)
        return bubble.inner_text()
    ans=ask('How many samples do I have?')
    print('basic',ans,flush=True)
    assert '0 registered samples' in ans
    report('Basic reads from the empty workspace')
    expect(log).to_have_attribute('tabindex','0')
    expect(page.locator('#lucy-announcements')).to_contain_text('0 registered samples')
    report('keyboard-scrollable transcript and completed-reply live announcement')
    open_settings=button('Lucy settings')
    provider=page.locator('#lucy-provider')
    def select(key):
        open_settings.click()
        print('choices:',provider.inner_text(),flush=True)
        provider.select_option(key)
        button('Save settings').click()
        expect(page.locator('#lucy-settings-result')).to_contain_text('saved',timeout=15000)
        assert store.get('settings','lucy-chat-provider')==key
        open_settings.click()
    select('ollama')
    cap=page.locator('#lucy-capacity')
    expect(cap).to_be_visible()
    print('status',cap.inner_text(),flush=True)
    expect(cap).to_contain_text('sleep')
    report('Local settings persist and sleep status is announced')
    ans=ask('How many samples do I have?')
    assert '0 registered samples' in ans, ans
    assert not (WORK/'local-invocation').exists()
    report('basic read remains available while Local is asleep')
    select('assisted')
    assert cloud_count()==0
    ask('Show the command catalogue')
    assert cloud_count()==0
    report('Assisted keeps ordinary reads local')
    for _ in range(3):
        ask('Show the command catalogue')
    gap=lambda:log.evaluate('e=>e.scrollHeight-e.clientHeight-e.scrollTop')
    assert log.evaluate('e=>e.scrollHeight>e.clientHeight+100')
    assert gap()<4, gap()
    log.focus()
    log.press('Home')
    page.wait_for_timeout(420)
    assert gap()>100, gap()
    jump=page.locator('#lucy-jump')
    expect(jump).to_be_visible()
    old=log.evaluate('e=>e.scrollTop')
    page.wait_for_timeout(2000)
    assert abs(log.evaluate('e=>e.scrollTop')-old)<4
    jump.click()
    page.wait_for_timeout(200)
    assert gap()<4,gap()
    report('history stays stable and Jump to latest restores following')
    prior='Could you explain the difference between color themes in simple terms?'
    answer=ask(prior)
    print('asleep question',answer,flush=True)
    assert 'sleep' in answer and not cloud_count() and not (WORK/'local-invocation').exists()
    retry=button('Review this question for OpenAI')
    retry.click()
    review=page.get_by_role('textbox',name='Question for OpenAI')
    expect(review).to_have_value(prior)
    review.fill('   ')
    expect(button('Send question to OpenAI')).to_be_disabled()
    review.press('Escape')
    expect(retry).to_be_focused()
    assert not cloud_count()
    report('blocked local question stays private, retry is editable, blank send disabled, Escape restores focus')
    composer.fill('Private context sentinel ZEBRA_174')
    button('Ask cloud').click()
    review=page.get_by_role('textbox',name='Question for OpenAI')
    expect(review).to_be_visible()
    assert cloud_count()==0
    button('Cancel').click()
    assert cloud_count()==0
    report('opening and cancelling review sends nothing')
    button('Ask cloud').click()
    review.fill('Explain dashboard filters briefly.')
    button('Send question to OpenAI').click()
    page.wait_for_timeout(500)
    log.evaluate('e=>e.scrollTop=0')
    expect(log).to_contain_text('Cloud reply for reviewed text only.',timeout=15000)
    assert log.evaluate('e=>e.scrollTop')<4, 'incoming response stole history scroll position'
    report('reading position survives delayed reply')
    assert cloud_count()==1
    sent=(WORK/'cloud.jsonl').read_text()
    assert 'ZEBRA_174' not in sent and 'Explain dashboard filters briefly.' in sent
    report('only edited question relayed once to a locally simulated provider')
    suggestion=button('Ask Lucy locally · List saved drafts')
    expect(suggestion).to_be_visible()
    expect(log).not_to_contain_text('0 saved drafts')
    suggestion.click()
    expect(log).to_contain_text('0 saved drafts',timeout=15000)
    assert cloud_count()==1
    report('suggested lookup waits for an explicit click and runs locally')
    composer.fill('Keep this unsent while capacity changes.')
    composer.focus()
    (WORK/'pressure-cleared').touch()
    expect(cap).to_contain_text('next request',timeout=30000)
    expect(composer).to_be_focused()
    expect(composer).to_have_value('Keep this unsent while capacity changes.')
    assert not (WORK/'local-invocation').exists() and cloud_count()==1
    report('capacity recovers automatically without retrying, losing editor focus or clearing text')
    composer.fill('')
    log.evaluate('e=>e.scrollTop=0')
    for width,height in [(390,740),(320,640)]:
        page.set_viewport_size({'width':width,'height':height})
        page.wait_for_timeout(300)
        expect(composer).to_be_in_viewport()
        bounds=chat.bounding_box()
        print('size',width,height,bounds)
        assert bounds['x']>=-1 and bounds['x']+bounds['width']<=width+1
        assert chat.evaluate('e=>e.scrollWidth<=e.clientWidth+2')
        page.screenshot(path=str(WORK/f'narrow-{width}.png'))
    report('390px and 320px layouts fit and composer remains reachable')
    assert not store.jobs()

def run():
    print('evidence directory',WORK,flush=True)
    (WORK/'user').mkdir()
    os.environ.update(HOME=str(WORK/'user'),BACTOLOGIX_CHANNEL='dev',BACTOLOGIX_DEV_HOME=str(WORK/'workspace'),BACTOLOGIX_UPDATE_CHECKS='0',PYTHONPATH=str(ROOT/'src'),UI_VERIFY_TMP=str(WORK))
    os.environ.pop('OPENAI_API_KEY',None)
    from bactologix.store import Store
    from playwright.sync_api import sync_playwright
    store=Store(WORK/'workspace')
    store.put('settings','lucy-chat-provider','offline')
    with server() as url,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page=browser.new_page(viewport={'width':1440,'height':900})
        page.set_default_timeout(12000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        try:
            (read_smoke if '--reads' in sys.argv else check)(page,url,store)
            assert not errors,errors
            report('no uncaught browser script errors')
        finally:
            page.screenshot(path=str(WORK/'last.png'))
            print('browser errors',errors,flush=True)
            for q in ['#lucy-provider','.lucy-chat']:
                loc=page.locator(q)
                if loc.count():print(q,loc.last.inner_text()[-650:],flush=True)
            browser.close()

if __name__=='__main__':
    if sys.argv[1:2]==['run']:serve()
    else:run()
