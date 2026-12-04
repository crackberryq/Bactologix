"""Read-only QA runner tests. No external model, installed workspace or running jobs."""
from pathlib import Path
import json
import os
import sqlite3
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
QA=ROOT/'scripts/lucy_checks/background'


def run(output,*args,expected=0):
    env=dict(os.environ, PYTHONPATH=str(ROOT/'src'), OPENAI_API_KEY='synthetic-secret-never-export')
    proc=subprocess.run([sys.executable,str(QA/'run.py'),'--output',str(output),'--seed','7123',*args],
                        env=env,capture_output=True,text=True,timeout=60)
    assert proc.returncode==expected,(proc.stdout,proc.stderr)
    raw=(output/'share.json').read_text()
    assert 'synthetic-secret-never-export' not in raw and str(output) not in raw
    return json.loads(raw)


def test_full_basic_batch_and_isolation(tmp_path):
    out=tmp_path/'résults with spaces'
    data=run(out)
    assert data['state']=='complete' and data['planned']==len(data['answers'])==24
    assert data['summary']['basic']['recorded_model_attempts']==0
    rows={r['case']:r for r in data['answers']}
    for key in ('register','follow','range','newest','still_unread','version','citation'):
        assert rows[key]['grade']=='pass',rows[key]
    assert 'Desk7123-B' in rows['follow']['text']
    assert 'input folder' not in rows['register']['text']
    assert (out/'report.html').exists()
    assert run(out,expected=2)==data


def test_stop_and_queued_work_prevent_start(tmp_path):
    stop=tmp_path/'stop'
    stop.mkdir()
    (stop/'STOP.txt').touch()
    assert run(stop,expected=3)['answers']==[]
    guard=tmp_path/'other'
    guard.mkdir()
    with sqlite3.connect(guard/'workspace.sqlite3') as db:
        db.execute('create table jobs(status text)')
        db.execute("insert into jobs values ('queued')")
    result=run(tmp_path/'guarded','--mode','local','--guard-workspace',str(guard),expected=3)
    assert result['state']=='stopped' and result['answers']==[]
    assert 'queued' in result['progress']


def test_grades_and_html(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(QA))
    from cases import grade,suite
    from report import save
    cases={c[0]:c for c in suite('0.1.0a178.dev1',7123)}
    assert grade(cases['register'],{'text':'I found no isolates. Give me an input folder to scan.'})[0]=='miss'
    assert grade(cases['unread'],{'text':'2 unread notifications or 3 unread alerts.'})[0]=='miss'
    assert grade(cases['unread'],{'text':'2 unread', 'proposal':True})[0]=='review'
    assert grade(cases['unread'],{'text':'2 unread','model_attempts':1,'model_returns':0})[0]=='error'
    assert grade(cases['unread'],{'text':'2 unread','route':'sleeping'})[0]=='blocked'
    assert grade(cases['remember'],{'text':cases['remember'][3]})[0]=='pass'
    row=dict(mode='local',grade='review',route='ollama',seconds=1,question='Test',expected='x',
             text='<script>alert(1)</script>',reason='Check',case='x',model_attempts=1,model_returns=1)
    row['round']=1
    data=dict(answers=[row],modes=['local'],started_utc='test',transport='test')
    save(tmp_path,data,'complete')
    html=(tmp_path/'report.html').read_text()
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert data['summary']['local']['model_answer_turns']=={'review':1}


def test_variants_are_paired_and_non_approving(monkeypatch):
    monkeypatch.syspath_prepend(str(QA))
    from cases import suite
    a,b=suite('x',7123,1),suite('x',7124,2)
    assert len(a)==len(b)==len({c[0] for c in a})==24
    assert [c[0] for c in a]==[c[0] for c in b]
    assert any(x[2]!=y[2] for x,y in zip(a,b))
    for row in a+b:
        assert row[2].lower() not in ('yes','confirm','approve','approve plan','run it')


def test_local_trace_with_simulated_model_return(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(QA))
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setenv('BACTOLOGIX_DEV_HOME',str(tmp_path/'workspace'))
    monkeypatch.setenv('BACTOLOGIX_CHANNEL','dev')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL','gemma4:e2b')
    import engine
    from bactologix import isolate_assistant as ai,lucy_capacity,lucy_connection,lucy_provider,lucy_plan_review,ui_backend,lucy_credentials
    from bactologix.store import Store
    store=Store()
    store.put('settings',lucy_connection.PREFERENCE,'ollama')
    for module,attr in [(lucy_provider,'_open'),(lucy_plan_review,'_execute'),(ui_backend,'_create_run_drafts'),(lucy_credentials,'retrieve')]:
        monkeypatch.setattr(module,attr,getattr(module,attr))
    monkeypatch.setattr(lucy_capacity,'_availability',lambda *a,**k:lucy_capacity._result('ready'))
    def fake(endpoint,data):
        assert endpoint=='generate'
        return {'response':json.dumps({'kind':'chat','text':'Cedar-144'})}
    monkeypatch.setattr(ai,'_ollama_request',fake)
    with engine.session('local',None,10) as ask:
        reply=ask('Which of those example labels was in the middle?')
    assert reply['route']=='ollama' and reply['model_attempts']>=1
    assert reply['model_returns']==reply['model_attempts']
    assert not store.jobs()
