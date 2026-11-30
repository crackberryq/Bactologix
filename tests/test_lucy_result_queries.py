"""Follow result-inventory conversations through the public chat dispatcher."""
import json
from uuid import uuid4

import pytest

from bactologix import isolate_assistant
from bactologix.ui_backend import dispatch
from test_native import installation, sample, workspace


ASSEMBLY = 'work/final/assembly.final.fasta'
REPORT = 'reports/hybas/report.html'


@pytest.fixture
def store(workspace, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('This workspace lookup must not ask the model or scan an input folder.')

    monkeypatch.setattr(isolate_assistant, 'local_json', unexpected)
    monkeypatch.setattr(isolate_assistant, 'folders', unexpected)
    return workspace


def add_run(store, root, sample, rid, products):
    inputs = root / 'inputs' / sample
    output = root / 'outputs' / rid
    inputs.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True)
    store.put('samples', sample, {'id': sample, 'path': str(inputs)})
    store.put('runs', rid, {'id': rid, 'tool': 'hybas', 'sample': {'id': sample}, 'output': str(output),
                            'completed': True})
    for item in products:
        path = output / item
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('test product', encoding='utf-8')
    return output


def ask(store, text, context=None, **snapshot):
    return dispatch(store, 'lucy_chat', {
        'message': text, 'context': context or {}, 'request_id': uuid4().hex,
        'snapshot': {'location': 'Activity', 'controls': [], **snapshot}, 'history': [],
    })['lucy_reply']


def test_result_choice_keeps_kind_range_and_scope_on_followups(store, tmp_path):
    first, second, other = 'isolate001QC', 'isolate001TB', 'isolate013TB'
    add_run(store, tmp_path, first, 'run-0001', [REPORT])
    output = add_run(store, tmp_path, second, 'run-0002', [ASSEMBLY, REPORT])
    add_run(store, tmp_path, other, 'run-0013', [ASSEMBLY, REPORT])

    prompt = ask(store, 'assembly rsults for isolate 1')
    assert f'1. {first}' in prompt['text'] and f'2. {second}' in prompt['text'] and other not in prompt['text']
    retry = ask(store, '13', prompt['context'])
    assert 'run-0013' not in retry['text'] and 'control' not in retry
    result = ask(store, 'number 2 in the list', retry['context'])
    assert second in result['text'] and 'assembl' in result['text'].lower() and first not in result['text']
    paths = ask(store, 'show their paths', result['context'])
    assert str(output / ASSEMBLY) in paths['text'] and other not in paths['text']
    reports = ask(store, 'any re[ortd', paths['context'])
    assert second in reports['text'] and 'report' in reports['text'].lower() and other not in reports['text']
    (output / REPORT).unlink()
    refreshed = ask(store, 'list them', reports['context'])
    assert 'no saved reports' in refreshed['text'].lower() and second in refreshed['text'] and other not in refreshed['text']
    everyone = ask(store, 'show all workspace results', refreshed['context'])
    assert all(sample in everyone['text'] for sample in (first, second, other))
    assert not store.jobs()


def test_exact_name_with_pipeline_token_and_unknown_selection(store, tmp_path):
    selected, unrelated = 'S12-basis-Control', 'S13'
    add_run(store, tmp_path, selected, 'run-0012', [REPORT])
    add_run(store, tmp_path, unrelated, 'run-0013', [REPORT])
    found = ask(store, 'reports for s12-BASIS-control')
    assert selected in found['text'] and unrelated not in found['text']
    missing = ask(store, 'reports for isolate 999', found['context'])
    assert all(s not in missing['text'] for s in (selected, unrelated, 'run-0012', 'run-0013'))
    assert 'control' not in missing and not store.jobs()


def test_result_choice_is_superseded_by_another_request(store, tmp_path):
    for sid in ('A01', 'B01', 'A13'):
        add_run(store, tmp_path, sid, 'run-' + sid.lower(), [REPORT])
    prompt = ask(store, 'reports for isolate 1')
    assert '1. A01' in prompt['text'] and '2. B01' in prompt['text']
    redirected = ask(store, 'check current runs for isolate 13', prompt['context'])
    assert 'run-a13' in redirected['text'] and 'current run' in redirected['text'].lower()
    repeated = ask(store, 'list them', redirected['context'])
    assert 'current run' in repeated['text'].lower() and 'run-a13' in repeated['text'] and 'B01' not in repeated['text']
    assert not store.jobs()


def test_native_navigation_and_saved_metrics_after_result_lookup(store, tmp_path):
    sid, rid = 'S13', 'run-0013'
    output = add_run(store, tmp_path, sid, rid, [ASSEMBLY, REPORT])
    summary = output / 'metadata/run_summary.json'
    summary.parent.mkdir()
    summary.write_text(json.dumps({'isolate': sid, 'quast_gc_percent': 42.5}), encoding='utf-8')
    result = ask(store, 'results for S13')
    value = ask(store, 'check results for GC content of S13', result['context'])
    assert '42.5%' in value['text'] and rid in value['text'] and 'control' not in value
    nav = {'id': 'nav-results', 'label': 'Results', 'kind': 'link', 'nav': True}
    navigation = ask(store, 'open Results', result['context'], controls=[nav])
    assert navigation['control'] == {'op': 'click', 'id': nav['id']}
    assert not store.jobs()


def test_new_draft_confirmation_supersedes_old_result_scope(store, installation, sample):
    inventory = ask(store, 'reports for sample')
    assert 'report' in inventory['text'].lower()
    proposal = ask(store, 'assemble sample', inventory['context'])
    assert proposal['context']['await'] == 'confirm' and not store.all('runs')
    saved = ask(store, 'yes', proposal['context'])
    assert store.get('runs', saved['run_id'])['sample']['id'] == sample['id']
    assert len(store.all('runs')) == 1 and not store.jobs()


def test_followup_about_explicit_run_keeps_its_isolate_and_run(store, tmp_path):
    add_run(store, tmp_path, 'S02', 'run-0002', [REPORT])
    first = add_run(store, tmp_path, 'S13', 'run-0013', [REPORT])
    add_run(store, tmp_path, 'S13', 'run-0014', [REPORT])
    result = ask(store, 'results for run-0013', {'sample': 'S02', 'last_run': 'run-0002'})
    assert 'run-0013' in result['text'] and 'run-0014' not in result['text']
    reports = ask(store, 'reports for this run', result['context'])
    assert 'run-0013' in reports['text'] and all(rid not in reports['text'] for rid in ('run-0002', 'run-0014'))
    paths = ask(store, 'show their paths', reports['context'])
    assert str(first / REPORT) in paths['text']
    possessive = ask(store, 'its reports', result['context'])
    assert 'run-0013' in possessive['text'] and all(rid not in possessive['text'] for rid in ('run-0002', 'run-0014'))


def test_exact_isolate_id_with_number_is_distinct_from_spoken_isolate_number(store, tmp_path):
    for sid in ('isolate1', 'isolate001TB', 'isolate1_illumina_Only'):
        add_run(store, tmp_path, sid, 'run-' + sid.lower(), [REPORT])
    exact = ask(store, 'isolate1 results')
    assert 'run-isolate1' in exact['text'] and all(s not in exact['text'] for s in ('isolate001TB', 'illumina'))
    spoken = ask(store, 'isolate 1 results', exact['context'])
    assert all(name in spoken['text'] for name in ('isolate1', 'isolate001TB', 'isolate1_illumina_Only'))
    chosen = ask(store, 'isolate1', spoken['context'])
    assert 'run-isolate1' in chosen['text'] and all(s not in chosen['text'] for s in ('isolate001TB', 'illumina'))


def test_result_question_supersedes_pending_draft_confirmation(store, installation, sample):
    proposal = ask(store, 'assemble sample')
    assert proposal['context']['await'] == 'confirm'
    inventory = ask(store, 'check my results', proposal['context'])
    assert 'results' in inventory['text'].lower()
    followup = ask(store, 'yes', inventory['context'])
    assert followup['text'] and 'control' not in followup and 'run_id' not in followup
    assert not store.all('runs') and not store.jobs()
