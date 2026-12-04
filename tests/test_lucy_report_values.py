import json

from bactologix import lucy_actions
from bactologix.store import Store


def save_json(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf-8')
    return path


def saved(store, root, rid, sid, tool):
    store.put('runs', rid, {'id': rid, 'tool': tool, 'output': str(root), 'sample': {'id': sid}})
    store.put('samples', sid, {'id': sid, 'path': str(root / 'raw-inputs')})


def say(store, text, context=None, **snapshot):
    return lucy_actions.handle(store, {'message': text, 'context': context or {},
                                       'request_id': 'test-read', 'snapshot': {'controls': [], **snapshot}}, None)['lucy_reply']


def test_read_saved_values_and_follow_up(tmp_path):
    store = Store(tmp_path / 'app')
    for number, sid, gc in [(1,'isolate001TB', 46.7), (2,'isolate1', 50), (3,'isolate1', 0)]:
        rid = 'run-00000000000' + str(number)
        root = tmp_path / rid
        saved(store, root, rid, sid, 'hybas')
        save_json(root, 'metadata/run_summary.json', dict(isolate=sid, quast_gc_percent=gc, quast_n50='20000'))
    first = say(store, 'check results for example GC content of isolate 1')
    assert 'Which saved result' in first['text'] and len(first['context']['report_choices']['choices']) == 3
    selected = say(store, 'number 3 in the list', first['context'])
    assert 'run-000000000003' in selected['text'] and 'GC content: 0%' in selected['text']
    assert 'quast_gc_percent' in selected['text']
    n50 = say(store, 'what about its N50?', selected['context'])
    assert 'N50: 20,000 bp' in n50['text'] and 'run-000000000003' in n50['text']
    unknown = say(store, 'GC content of isolate 999', selected['context'])
    assert 'no matching' in unknown['text'] and '0%' not in unknown['text']
    assert not store.jobs()


def test_selected_run_precedence_and_mismatched_report(tmp_path):
    store = Store(tmp_path / 'app')
    root = tmp_path / 'out'
    saved(store, root, 'run-abcdef', 'A01', 'hybas')
    save_json(root, 'reports/hybas/results.json', {'schema_version': 'hybas-report-1',
              'summary': {'isolate': 'OTHER', 'quast_gc_percent': 21.1}})
    result = say(store, 'what is its GC content?', run_id='run-abcdef')
    assert 'does not match' in result['text'] and '21.1%' not in result['text']
    save_json(root, 'reports/hybas/results.json', {'schema_version': 'hybas-report-1',
              'summary': {'isolate': 'A01', 'quast_gc_percent': 'NA'}})
    missing = say(store, 'GC of A01?')
    assert 'No saved final-assembly value' in missing['text']


def test_registered_folder_and_disappearing_shortlist(tmp_path):
    store = Store(tmp_path / 'app')
    root = tmp_path / 'legacy'
    store.put('samples','A01',{'id':'A01','path':str(root)})
    save_json(root, 'metadata/run_summary.json', {'isolate':'A01','quast_gc_percent':39.01})
    assert '39.01%' in say(store,'GC of A01?')['text']
    other = tmp_path / 'unrelated'
    saved(store, other, 'run-222', 'A01-other', 'hybas')
    first = say(store,'GC of isolate 1?')
    assert 'Which saved result' in first['text']
    with store.connect() as db:
        db.execute("DELETE FROM items WHERE kind='runs' AND id='run-222'")
    assert 'changed' in say(store,'2',first['context'])['text']


def test_basis_follow_up_reads_the_same_run_and_preserves_score_scale(tmp_path):
    store = Store(tmp_path / 'app')
    root = tmp_path / 'basis'
    saved(store, root, 'run-111', 'isolate1', 'basis')
    common = dict(sample_id='isolate1', execution_status='completed', schema_version=1)
    save_json(root, 'safety/evidence/amrfinder.json',
              dict(common,module='amrfinder',findings=[dict(category='amr', gene='TEST-GENE',
                                                           evidence_level='curated_model')]))
    save_json(root, 'safety/evidence/pathogenfinder2.json',
              dict(common,module='pathogenfinder2',metrics=dict(prediction_mean=0.125, prediction_std=0.017,
                   native_phenotype='Recorded test label', uncertainty_type='between_model_standard_deviation')))
    hits = say(store, 'what amr gene=s are present in basis run for isolate 1')
    assert 'TEST-GENE' in hits['text'] and 'safety/evidence/amrfinder.json' in hits['text']
    result = say(store, 'what does pathogen fibeder score tit?', hits['context'])
    assert all(x in result['text'] for x in ('run-111', '0.125', '0.017', 'Recorded test label'))
    assert not store.jobs()



def test_run_it_after_reading_a_report_uses_only_its_selected_run(tmp_path):
    store = Store(tmp_path / 'app')
    root, rid, sid = tmp_path / 'hybas-output', 'run-abc', 'S02'
    saved(store, root, rid, sid, 'hybas')
    save_json(root, 'metadata/run_summary.json', {'isolate':sid, 'quast_gc_percent':48.12})
    sequence = 'sequence-earlier'
    store.put('sequences', sequence, {'id':sequence, 'state':'draft', 'steps':['hybas']})
    previous = {'last_sequence':sequence, 'last_subject':'sequence', 'sequence_start_goal':'run it'}
    nav = {'id':'sequence-nav', 'kind':'nav', 'nav':True, 'native_page':'sequences', 'label':'Pipeline sequences'}
    first = say(store, 'GC of S02?', previous)
    launch = say(store, 'run it', first['context'], controls=[nav])
    assert launch.get('run_id') == rid and 'validation' in launch['text'].lower()
    assert 'control' not in launch and first['context']['last_sequence'] == sequence

    folder = tmp_path / 'standalone'
    store.put('samples', 'S03', {'id':'S03', 'path':str(folder)})
    save_json(folder, 'metadata/run_summary.json', {'isolate':'S03', 'quast_gc_percent':30.45})
    legacy = say(store, 'GC of S03?', {**previous, 'last_run':rid})
    assert '30.45%' in legacy['text'] and 'last_run' not in legacy['context']
    unresolved = say(store, 'run it', legacy['context'], controls=[nav])
    assert 'Which saved draft' in unresolved['text'] and 'control' not in unresolved
    assert not store.jobs() and store.get('sequences', sequence)['state'] == 'draft'
