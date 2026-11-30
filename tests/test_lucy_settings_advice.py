
import pytest

from bactologix import lucy_settings_advice as advice
from bactologix.store import Store


REVIEWED = '92bf128b99f89913a7ccb33d9d9c90df9ec80af3'
OLD = '780ee7086c15c49f2825800ec463327f009f14a6'


def fixture(tmp_path, commit=REVIEWED, mode='illumina_only', extra='', interface=True):
    store = Store(tmp_path/'home')
    rid = 'run-ab88'
    folder = store.home/'runs'/rid
    workflow = folder/'workflow'
    (workflow/'app').mkdir(parents=True)
    if interface:
        (workflow/'app'/'aware-outputs.json').write_text('{"modes_interface":1}')
    run = dict(id=rid, tool='hybas', sample={'id':'isolate008QC','mode':mode}, folder=str(folder),
               output=str(folder/'outputs'), commit=commit, cores=8, memory_mb=16384,
               config='polish_mode: tripolish\nrun_polypolish: true\nrun_busco: true\nrun_mode: auto\n'
                      'run_kraken: true\nkraken_decision_mode: aware\naware_mode: legacy\n' + extra)
    store.put('runs',rid,run)
    return store, run


@pytest.mark.parametrize('message', ['what specs can i change and propose whats the best for me',
                                    'what can i do as settings in this draft'])
def test_saved_draft_advice_reads_frozen_record_and_platform(tmp_path, message):
    store, run = fixture(tmp_path)
    store.put('configs','hybas','polish_mode: none\nrun_kraken: false')
    result = advice.answer(store,message,{'last_run':run['id']})
    assert run['id'] in result and REVIEWED[:12] in result
    assert 'isolate008QC' in result and 'Illumina' in result
    assert '8 cores and 16,384 MB' in result
    assert 'tripolish' in result and 'Racon and Medaka are skipped' in result
    assert 'taxonomy' in result and 'run_busco=true' in result
    assert store.get('runs',run['id']) == run and not store.jobs()


def test_polishing_and_aware_for_legacy_and_future_source(tmp_path):
    store,run = fixture(tmp_path,commit=OLD,mode='ont_only',interface=False)
    text = advice.answer(store,'how about plishing and aware?',{'last_run':run['id']})
    assert 'Polishing is set to tripolish' in text and 'basecaller metadata' in text
    assert 'manual, auto, aware' in text and 'choose taxonomy' not in text
    run['commit'] = 'ac'*20
    store.put('runs',run['id'],run)
    text = advice.answer(store,'How about polishing?',{'last_run':run['id']})
    assert 'have not been verified' in text and 'Medaka is included' not in text


def test_current_plan_and_explicit_saved_run_are_distinct(tmp_path):
    store,run = fixture(tmp_path)
    store.put('configs','hybas','polish_mode: none\nrun_kraken: false')
    store.put('samples','other',dict(id='other',mode='ont_only'))
    ctx={'sample':'other','planning':True,'draft':'hybas','last_run':run['id'],
         'resources':{'cores':2,'memory_mb':10000}}
    text=advice.answer(store,'Which settings can I change?',ctx)
    assert 'unsaved' in text and 'other' in text and 'Nanopore' in text and '2 cores and 10,000' in text
    assert 'set to none' in text and run['id'] not in text
    frozen=advice.answer(store,'How about polishing?',ctx,run_id=run['id'])
    assert run['id'] in frozen and 'tripolish' in frozen and 'unsaved' not in frozen


def test_old_inconsistent_or_missing_declarations_get_no_routing_claim(tmp_path):
    store, run = fixture(tmp_path,extra='run_mode: ont_only\n')
    assert 'differs from the declared' in advice.answer(store,'How about polishing?',{'last_run':run['id']})
    assert advice.answer(store,'Set polishing to none',{'last_run':run['id']}) is None
    assert advice.answer(store,'How about polishing?',{}) is None
    assert 'couldn’t find' in advice.answer(store,'What settings can I change?',{},run_id='run-gone')
