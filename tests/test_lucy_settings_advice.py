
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


def test_conversational_advice_uses_frozen_nanoroute_and_keeps_staged_edits(tmp_path):
    from bactologix.lucy_saved_draft import answer
    store, run = fixture(tmp_path, mode='ont_only', extra='racon_rounds: 3\nmedaka_model: model-in-draft\n')
    other = {'id': 'new-runner', 'version': {'ref': 'different version', 'commit': 'ab'*20}}
    store.put('installs', other['id'], other)
    store.put('settings', 'active-hybas', other['id'])
    pending = {'id': run['id'], 'operations': ['aware_off']}
    context = {'last_run': run['id'], 'draft_edit': pending}
    for question in ('Which polishing strategy fits my reads?', 'What better strategy for this input or sequencing type?'):
        reply = answer(store, question, context, {})
        assert 'Nanopore-only' in reply['text'] and 'Racon round count is 3' in reply['text']
        assert 'model-in-draft' in reply['text'] and 'basecaller metadata' in reply['text']
        assert 'different version' not in reply['text'] and 'unsaved changes' in reply['text']
        assert reply['context'] == context
    assert store.get('runs', run['id']) == run and not store.jobs()


def test_illumina_fit_explains_why_and_distinguishes_evidence_from_configuration(tmp_path):
    store, run = fixture(tmp_path)
    run['inputs'] = [{'path': '/archive/sequencer-X_R1.fq.gz'}, {'path': '/archive/sequencer-X_R2.fq.gz'},
                     {'path': '/archive/config.yaml'}]
    store.put('runs', run['id'], run)
    ctx = {'last_run': run['id']}
    explanation = advice.answer(store, 'Why would I choose Polypolish?', ctx)
    assert 'alignments of the paired short reads' in explanation and 'Racon and Medaka are skipped' in explanation
    evidence = advice.answer(store, 'Is the data sufficient?', ctx)
    assert '2 FASTQ files' in evidence and 'depth and alignment support' in evidence
    assert 'sequencer-X' not in evidence
    instrument = advice.answer(store, 'Which instrument produced these reads?', ctx)
    assert 'no instrument model field' in instrument and 'sequencer-X' not in instrument
    assert store.get('runs', run['id']) == run and not store.jobs()


def test_manifest_advice_checks_the_selected_layout_and_records_chemistry(tmp_path):
    store, run = fixture(tmp_path, extra='polish_mode: auto\n')
    sample = run['sample']
    sample.update(path=str(tmp_path), mode='pacbio_only', input_manifest={
        'sample_id': sample['id'], 'libraries': [
            {'library_id': 'lib1', 'platform': 'pacbio', 'chemistry': 'hifi', 'read_groups': [
                {'read_group_id': 'rg1', 'run_id': 'example', 'reads': 'long.fastq.gz'}]}]})
    store.put('runs', run['id'], run)
    question = 'Which polishing strategy fits these reads?'
    text = advice.answer(store, question, {'last_run': run['id']})
    assert '1 library (PacBio HiFi)' in text and 'selected mode pacbio_only' in text
    assert 'Flye polishing' in text and 'rejects explicit Racon or Medaka' in text
    assert 'auto selects the tripolish preset' in text
    run['commit'] = OLD
    store.put('runs', run['id'], run)
    text = advice.answer(store, question, {'last_run': run['id']})
    assert 'have not been verified' in text and 'Flye polishing' not in text
    sample['input_manifest']['libraries'][0]['instrument'] = 'unrecognized field'
    store.put('runs', run['id'], run)
    text = advice.answer(store, question, {'last_run': run['id']})
    assert 'manifest could not be verified' in text and 'PacBio HiFi' not in text


def test_visible_run_and_previous_reference_are_distinct_in_chat(tmp_path):
    from bactologix.ui_backend import dispatch
    store, old = fixture(tmp_path)
    active = dict(old, id='run-aaaa', sample={'id': 'another', 'mode': 'hybrid'})
    store.put('runs', active['id'], active)
    context = {'last_run': old['id'], 'sample': old['sample']['id']}
    def ask(message, snapshot, ctx=None):
        return dispatch(store, 'lucy_chat', {'message': message, 'request_id': 'r'+str(hash(message)),
                            'context': context if ctx is None else ctx, 'snapshot': snapshot})['lucy_reply']
    view = {'run_id': active['id'], 'location': 'Run overview', 'controls': [], 'dialog_kind': ''}
    reply = ask('What are the best options for this run?', view)
    assert active['id'] in reply['text'] and 'hybrid libraries' in reply['text']
    assert reply['context']['last_run'] == active['id']
    previous = ask('Which strategy fits the reads in my previous run?', view)
    assert old['id'] in previous['text'] and 'Illumina-only' in previous['text']
    context_empty = ask('Which polishing strategy fits my reads?', view, {})
    assert context_empty['context']['last_run'] == active['id']
    explicit = ask('What can I do as settings in '+old['id']+'?', view)
    assert old['id'] in explicit['text'] and explicit['context']['last_run'] == old['id']
    assert not store.jobs()


@pytest.mark.parametrize(('tool', 'configuration', 'detail'), [
    ('basis', 'resources:\n  policy: manual\n', 'manual'),
    ('micpscope', 'reference_database: installed-library\n', 'installed-library'),
])
def test_annotation_pipelines_get_their_own_settings(tmp_path, tool, configuration, detail):
    store, run = fixture(tmp_path)
    run.update(tool=tool, config=configuration)
    store.put('runs', run['id'], run)
    reply = advice.answer(store, 'What better strategy for this input?', {'last_run': run['id']})
    assert 'upstream HybAs' in reply and detail in reply and 'tripolish' not in reply
    assert store.get('runs', run['id']) == run and not store.jobs()


def test_advice_for_a_saved_run_during_a_plan_does_not_retarget_the_plan(tmp_path):
    from bactologix.lucy_saved_draft import answer
    store, run = fixture(tmp_path)
    ctx = {'sample': 'planning-another', 'planning': True, 'draft': 'hybas', 'last_run': 'run-eeee'}
    saved = answer(store, 'Which polishing strategy fits '+run['id']+'?', ctx, {'run_id': 'run-bbbb'})
    assert run['id'] in saved['text'] and saved['context'] == ctx
    current = answer(store, 'Is the data sufficient for the current run?', ctx, {'run_id': run['id']})
    assert 'unsaved' in current['text'] and 'planning-another' in current['text'] and current['context'] == ctx
