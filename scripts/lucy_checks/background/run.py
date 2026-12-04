"""Automated, read-only Lucy conversation checks in a fresh temporary workspace."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

from cases import grade, names, notices, suite
from report import save

ROOT=Path(__file__).resolve().parent


def emit(path, **data):
    with path.open('a',encoding='utf-8') as f:
        print(json.dumps(data,ensure_ascii=True),file=f,flush=True)


def worker(mode, seed, timeout, ui, events, round_number):
    import bactologix
    from bactologix import isolate_assistant, lucy_connection, lucy_diagnostics
    from bactologix.store import Store
    if ui:
        import browser as adapter
    else:
        import engine as adapter
    folder=Path.cwd()/'workspace'
    if folder.exists() or Path(os.environ['BACTOLOGIX_DEV_HOME'])!=folder:
        raise RuntimeError('Expected an empty temporary workspace')
    store=Store(folder)
    if store.home!=folder or store.channel!='dev':
        raise RuntimeError('Unexpected workspace')
    store.put('settings',lucy_connection.PREFERENCE,'offline' if mode=='basic' else 'ollama')
    store.put('notification_state','initialized',True)
    for row in notices(seed):
        store.put('notifications',row['id'],row)
    for label in names(seed):
        store.put('samples',label,{'id':label,'mode':'unknown','files':[], 'created':'2026-01-01T00:00:00Z'})
    samples=store.all('samples')
    before=store.all('notifications')
    settings=isolate_assistant.model_settings()
    if mode=='local' and not settings.enabled:
        raise ValueError('No eligible local model configured')
    emit(events,kind='ready',build=bactologix.__version__,model=settings.model if mode=='local' else None,
         context_tokens=settings.context_tokens if mode=='local' else None)
    app=Path(bactologix.__file__).resolve().with_name('app.py')
    with adapter.session(mode,app,timeout) as ask:
        for case in suite(bactologix.__version__,seed,round_number):
            key,family,question,expected,*_=case
            emit(events,kind='asking',question=question)
            started=time.monotonic()
            try:
                answer=ask(question)
            except TimeoutError:
                answer=dict(text='Timed out. The tester did not resend the question.',route='unknown',status='timeout')
            except Exception as exc:
                answer=dict(text='The chat adapter stopped ('+type(exc).__name__+').',route='unknown',status='error')
            elapsed=round(time.monotonic()-started,3)
            result,reason=grade(case,answer)
            changed=bool(store.jobs() or store.all('runs') or store.all('samples')!=samples or store.all('notifications')!=before)
            if changed:
                result,reason='error','Unexpected change in synthetic records. Testing stopped.'
            # Exclude provider payloads, paths, environment values and session identifiers.
            clean=lucy_diagnostics._text(answer.get('text',''),6000)
            extra={key:answer[key] for key in ('trace','model_attempts','model_returns','proposal') if key in answer}
            emit(events,kind='answer',row=dict(mode=mode,case=key,family=family,question=question,expected=expected,
                 text=clean,route=answer.get('route','unknown'),status=answer.get('status','unknown'),seconds=elapsed,
                 grade=result,reason=reason,**extra))
            if changed or answer.get('status')=='timeout' or answer.get('text','').startswith('The chat adapter stopped'):
                return 2
            if result=='blocked':
                return 3
    emit(events,kind='done')
    return 0


def workspace_busy(home):
    db=home/'workspace.sqlite3'
    if not db.exists():
        return False
    conn=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)
    try:
        return bool(conn.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running') LIMIT 1").fetchone())
    finally:
        conn.close()


def environment(tmp,mode,model):
    env=os.environ.copy()
    env.setdefault('PLAYWRIGHT_BROWSERS_PATH',str(Path.home()/'.cache/ms-playwright'))
    for key in list(env):
        if key.startswith(('OPENAI_','AZURE_OPENAI_','LUCY_LAB_','STREAMLIT_')) or key in ('BACTOLOGIX_HOME','BACTOLOGIX_DEV_HOME'):
            env.pop(key)
    # Source checkouts may use relative PYTHONPATH entries. Resolve before changing cwd.
    if env.get('PYTHONPATH'):
        env['PYTHONPATH']=os.pathsep.join(str(Path(p).resolve()) for p in env['PYTHONPATH'].split(os.pathsep) if p)
    home=tmp/'home'
    home.mkdir(mode=0o700)
    env.update(HOME=str(home),XDG_CONFIG_HOME=str(home/'.config'),XDG_DATA_HOME=str(home/'.local/share'),
               XDG_CACHE_HOME=str(home/'.cache'),BACTOLOGIX_CHANNEL='dev',BACTOLOGIX_DEV_HOME=str(tmp/'workspace'),
               BACTOLOGIX_UPDATE_CHECKS='0',STREAMLIT_BROWSER_GATHER_USAGE_STATS='false',PYTHONUNBUFFERED='1',
               BACTOLOGIX_LUCY_MODEL='off' if mode=='basic' else model)
    return env


def terminate_owned(proc):
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid,signal.SIGTERM)
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid,signal.SIGKILL)
            proc.wait(timeout=5)
    except ProcessLookupError:
        pass


def stop_reason(out,mode,home):
    if any((out/name).exists() for name in ('STOP','STOP.txt')):
        return 'Stopped by request. No more questions will be sent.'
    if mode=='local':
        try:
            if workspace_busy(home):
                return 'Local testing paused for queued or running work. Start a fresh test when idle.'
        except (OSError,sqlite3.Error):
            return 'Local testing stopped because the job queue could not be checked.'
    return ''


def batch(args,data,mode,n,seed):
    out=args.output
    label=f'Round {n} · {mode}'
    reason=stop_reason(out,mode,args.guard_workspace)
    if reason:return 3,reason
    with tempfile.TemporaryDirectory(prefix='lucy-qa-') as d:
        tmp=Path(d).resolve()
        events=tmp/'events.jsonl'
        events.touch()
        env=environment(tmp,mode,args.model)
        cmd=[sys.executable,str(ROOT/'run.py'),'--worker',mode,str(seed),str(args.timeout),str(int(args.browser)),str(events),str(n)]
        save(out,data,label+' · Starting isolated chat')
        proc=subprocess.Popen(cmd,cwd=tmp,env=env,start_new_session=True,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        deadline=time.monotonic()+max(90,args.timeout)
        finished=False
        error=''
        pending=b''
        current=''
        try:
            with events.open('rb') as stream:
                while True:
                    exit_code=proc.poll()
                    pending+=stream.read()
                    while b'\n' in pending:
                        raw,pending=pending.split(b'\n',1)
                        msg=json.loads(raw)
                        if msg['kind']=='ready':
                            data['build']=msg['build']
                            data['configuration'][mode]={k:msg[k] for k in ('model','context_tokens')}
                        elif msg['kind']=='asking':
                            current=msg['question']
                            deadline=time.monotonic()+args.timeout+8
                            save(out,data,f'{label} · {len(data["answers"])}/{data["planned"]} recorded · Asking “{current}”')
                        elif msg['kind']=='answer':
                            current=''
                            data['answers'].append(dict(round=n,**msg['row']))
                            save(out,data,f'{label} · {len(data["answers"])}/{data["planned"]} recorded')
                        elif msg['kind']=='done':
                            finished=True
                        elif msg['kind']=='error':
                            error=msg['detail']
                    if exit_code is not None:break
                    reason=stop_reason(out,mode,args.guard_workspace)
                    if reason:return 3,reason
                    if time.monotonic()>deadline:
                        return 2,'Timed out waiting for '+(current or 'chat startup or shutdown')+'. Partial results were saved.'
                    time.sleep(.25)
        finally:
            terminate_owned(proc)
        if exit_code==3:return 3,label+' · Lucy yielded to other work. Retry later.'
        if exit_code or not finished:return 2,error or label+' · The test stopped early. See the last recorded reply.'
    return 0,''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['basic','local','both'],default='basic')
    parser.add_argument('--output',type=Path,default=Path('Lucy-results')/datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    parser.add_argument('--browser',action='store_true',help='Use a real headless Chromium chat window. Requires Playwright and Chromium.')
    parser.add_argument('--model',default=os.environ.get('BACTOLOGIX_LUCY_MODEL','gemma4:e2b'))
    parser.add_argument('--rounds',type=int,choices=range(1,11),default=1)
    parser.add_argument('--timeout',type=int,default=150,help='Seconds per question, 5 to 600')
    parser.add_argument('--seed',type=int,default=secrets.randbelow(9000)+1000)
    parser.add_argument('--guard-workspace',type=Path,default=Path(os.environ.get('BACTOLOGIX_DEV_HOME',Path.home()/'.local/share/bactologix-dev')))
    args=parser.parse_args()
    if not 5<=args.timeout<=600 or not 1000<=args.seed<=9999:parser.error('Use a timeout of 5 to 600 and seed of 1000 to 9999.')
    args.output=args.output.resolve()
    args.guard_workspace=args.guard_workspace.expanduser().resolve()
    args.output.mkdir(parents=True,exist_ok=True)
    if any((args.output/name).exists() for name in ('share.json','report.html','progress.txt')):
        parser.error('Choose a new output directory to keep earlier results.')
    modes=['basic','local'] if args.mode=='both' else [args.mode]
    data=dict(format='lucy-read-check-1',started_utc=datetime.now(timezone.utc).isoformat(),modes=modes,
              transport='Headless browser' if args.browser else 'Chat engine',seed=args.seed,
              planned=len(suite('',args.seed))*args.rounds*len(modes),configuration={},answers=[],state='running')
    save(args.output,data,'Preparing the test')
    print('Results in',args.output,flush=True)
    code=0
    try:
        for n in range(1,args.rounds+1):
            for mode in modes:
                code,message=batch(args,data,mode,n,1000+(args.seed-1000+n-1)%9000)
                if code:break
            if code:break
        if not code:message=f'Complete · {len(data["answers"])} of {data["planned"]} replies recorded. Review the misses and open questions.'
    except KeyboardInterrupt:
        code,message=3,'Stopped from the keyboard.'
    except Exception as exc:
        code,message=2,'Test stopped ('+type(exc).__name__+'). Check the output directory and Python environment.'
    data['state']={0:'complete',2:'error',3:'stopped'}[code]
    save(args.output,data,message)
    print(message,flush=True)
    return code


if __name__=='__main__':
    if sys.argv[1:2]==['--worker']:
        mode,seed,timeout,ui,events,n=sys.argv[2:]
        try:
            status=worker(mode,int(seed),int(timeout),bool(int(ui)),Path(events),int(n))
        except Exception as exc:
            detail='Could not start or continue Lucy ('+type(exc).__name__+'). Check the installed Dev build and test prerequisites.'
            if isinstance(exc,ModuleNotFoundError):
                detail='Missing Python module '+str(exc.name)+'. Use the Bactologix Dev Python environment and check optional browser dependencies.'
            emit(Path(events),kind='error',detail=detail)
            status=2
        sys.exit(status)
    sys.exit(main())
