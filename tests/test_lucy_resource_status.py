from types import SimpleNamespace
from uuid import uuid4

from bactologix import lucy_resource_status
from bactologix.store import Store, now
from bactologix.ui_backend import dispatch


def say(store, message, **extra):
    return dispatch(store,'lucy_chat',{'message':message, 'request_id':uuid4().hex,'context':{},
                                       'snapshot':{'location':'Home','controls':[]}, **extra})['lucy_reply']


def test_live_capacity_only_counts_running_jobs_and_preserves_zero_and_unknown(tmp_path, monkeypatch):
    store = Store(tmp_path / 'workspace')
    ts = now()
    monkeypatch.setattr(lucy_resource_status.hardware,'compute_capacity',
                        lambda:{'checked_at':ts,'cpu':{'available':4,'logical':12},
                                'memory':{'available_mb':0,'swap_available_mb':None}})
    monkeypatch.setattr(lucy_resource_status.shutil, 'disk_usage',lambda _:SimpleNamespace(free=7 * 2**30))
    no_jobs = say(store, 'check resources')['text']
    assert ts in no_jobs and '4 usable logical cores' in no_jobs and 'Available RAM: 0 MiB' in no_jobs
    assert 'Available swap: unavailable' in no_jobs and '7 GiB' in no_jobs
    assert 'no running jobs' in no_jobs
    jid = store.submit('workflow', {'action':'run','run_id':'run-a'})
    store.put('runs','run-a',{'id':'run-a'})
    store.update_job(jid,status='running')
    store.put('job_telemetry', jid, {'schema':1,'id':jid,'state':'recording','updated_at':ts,'samples':1,
                                    'latest':{'cpu_percent':210.5,'rss_mb':345.0}})
    host = say(store, 'How much RAM is available?')['text']
    assert jid in host and ts in host and '210.5 %' in host and '345 MiB' in host
    assert 'live job measurement' in say(store, 'check resources for '+jid)['text'].lower()
    scoped = say(store, 'check resource usage for this run', snapshot={'run_id':'run-a','location':'Run overview','controls':[]})
    assert jid in scoped['text'] and 'host capacity' not in scoped['text'].lower()


def test_stale_missing_and_historical_values_are_never_reported_as_current(tmp_path):
    store = Store(tmp_path / 'workspace')
    jid = store.submit('workflow',{'run_id':'run-old','action':'run'})
    assert 'No resource measurement' in say(store, 'Show resource usage for '+jid)['text']
    past = '2001-01-01T00:00:00+00:00'
    store.update_job(jid,status='running')
    store.put('job_telemetry',jid,{'schema':1,'id':jid,'state':'recording','updated_at':past,
                                  'samples':2,'latest':{'cpu_percent':987.6,'rss_mb':876.5},
                                  'peak_rss_mb':23,'observed_cpu_s':14})
    text = say(store,'How much CPU is '+jid+' using?')['text']
    assert past in text and 'stale' in text and '23 MiB' in text and '14 seconds' in text
    assert '987.6' not in text and '876.5' not in text
    store.update_job(jid,status='succeeded')
    text = say(store,'check resources for '+jid)['text']
    assert 'no live reading' in text and 'stale' not in text
    assert 'couldn’t find' in say(store,'check resources for job-unknown')['text']
    assert 'Which one' in say(store,'check resources for job-one and run-two')['text']
    assert lucy_resource_status.answer(store, 'What CPU settings should I use for my draft?', {}) is None
    assert lucy_resource_status.answer(store, 'Open Resources', {}) is None
