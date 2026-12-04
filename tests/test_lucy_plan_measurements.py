from copy import deepcopy
from pathlib import Path
import hashlib
import json

import pytest

from bactologix import lucy_plan_tools as tools
from test_native import workspace


def stage(action, **args):
    return {'action':action, 'args':args}


def metric(sample, *keys):
    return stage('read_assembly_metrics', sample_id=sample, metrics=list(keys or ['gc']))


def compare(metric_name='gc', left=1, right=2):
    return stage('compare_measurements', metric=metric_name, left_step=left, right_step=right)


def add_output(store, tmp, rid, sid, values):
    root = tmp / rid
    run = {'id':rid, 'tool':'hybas','sample':{'id':sid}, 'output':str(root)}
    store.put('runs', rid, run)
    path = root / 'metadata/run_summary.json'
    if values is not None:
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'isolate':sid, **values}))
    return path


def test_measurement_steps_ground_two_isolates_and_compare_native_observations(workspace, tmp_path):
    path = add_output(workspace, tmp_path, 'run-s1', 'isolate1', {'quast_gc_percent':45.12})
    add_output(workspace, tmp_path, 'run-s3', 'isolate3', {'quast_gc_percent':45.6})
    add_output(workspace, tmp_path, 'run-empty', 'isolate1', None)
    steps = tools.prepare(workspace, [metric('isolate1'), metric('isolate3'), compare()])
    assert all('45.' not in s['label'] for s in steps)
    assert 'run-s1' in steps[2]['label'] and 'run-s3' in steps[2]['label']
    a, b = [tools.execute(workspace, s, request_id=str(i)) for i,s in enumerate(steps[:2])]
    assert a['measurements'] == [{'sample_id':'isolate1','run_id':'run-s1','metric':'gc','value':45.12,
             'unit':'%','scope':'final_assembly','source':'metadata/run_summary.json','field':'quast_gc_percent',
             'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}]
    result = tools.execute(workspace, steps[2], request_id='gc-compare', prior=[a,b])
    assert result['comparison']['difference'] == '-0.48'
    assert all(s in result['text'] for s in ('isolate1','run-s1','45.12%','isolate3','run-s3',
                                             '45.6%','-0.48 percentage points','metadata/run_summary.json'))
    bad = deepcopy(a)
    bad['measurements'][0]['unit'] = 'fraction'
    with pytest.raises(ValueError, match='units'):
        tools.execute(workspace, steps[2], request_id='wrong-units', prior=[bad,b])
    assert not workspace.jobs()


def test_ambiguous_run_is_never_chosen_and_two_runs_can_be_compared_explicitly(workspace, tmp_path):
    for rid,n in [('run-first',41),('run-other',42)]:
        add_output(workspace, tmp_path, rid, 'S1', {'quast_gc_percent':n})
    with pytest.raises(ValueError) as exc:
        tools.prepare(workspace, [metric('S1')])
    assert all(s in str(exc.value) for s in ('S1','run-first','run-other'))
    reads = [stage('read_assembly_metrics',run_id=rid,metrics=['gc']) for rid in ('run-first','run-other')]
    left,right,comp = tools.prepare(workspace, [*reads,compare()])
    first = tools.execute(workspace, left,request_id='first')
    second = tools.execute(workspace, right,request_id='second')
    assert '-1 percentage points' in tools.execute(workspace, comp,request_id='difference',prior=[first,second])['text']
    for invalid in ([*reads,compare('n50')], [*reads,compare(left=2,right=2)],
                    [compare()], [reads[0],stage('list_samples'),compare()]):
        with pytest.raises(ValueError):
            tools.prepare(workspace, invalid)


@pytest.mark.parametrize('bad', [None, True, 'not measured', -1, 101, 'nan'])
def test_missing_or_invalid_value_cannot_become_zero_in_a_comparison(workspace, tmp_path, bad):
    add_output(workspace, tmp_path, 'run-a', 'S1', {'quast_gc_percent':bad})
    add_output(workspace, tmp_path, 'run-b', 'S2', {'quast_gc_percent':0})
    a,b,comp = tools.prepare(workspace, [metric('S1'),metric('S2'),compare()])
    first = tools.execute(workspace, a,request_id='a')
    second = tools.execute(workspace, b,request_id='b')
    assert first['measurements'] == [] and second['measurements'][0]['value'] == 0
    with pytest.raises(ValueError,match='no single verified GC'):
        tools.execute(workspace, comp, request_id='compare', prior=[first,second])


def test_registered_folder_and_saved_run_require_explicit_source_and_report_identity(workspace, tmp_path):
    a = add_output(workspace, tmp_path, 'run-a', 'S1', {'quast_gc_percent':10})
    folder = tmp_path / 'registered' / 'S1'
    other = folder / 'metadata/run_summary.json'
    other.parent.mkdir(parents=True)
    other.write_text(json.dumps({'isolate':'S1', 'quast_gc_percent':30}))
    workspace.put('samples','S1',{'id':'S1','path':str(folder)})
    with pytest.raises(ValueError,match='registered sample folder'):
        tools.prepare(workspace, [metric('S1')])
    explicit = stage('read_assembly_metrics', sample_id='S1', registered_folder=True, metrics=['gc'])
    native, manual, diff = tools.prepare(workspace, [stage('read_assembly_metrics',run_id='run-a',metrics=['gc']),explicit,compare()])
    direct = tools.execute(workspace,native,request_id='native')
    registered = tools.execute(workspace,manual,request_id='manual')
    result = tools.execute(workspace,diff,request_id='compare',prior=[direct,registered])
    assert 'registered sample folder' in result['text'] and '-20 percentage points' in result['text']
    a.write_text(json.dumps({'isolate':'wrong', 'quast_gc_percent':0}))
    invalid = tools.execute(workspace,native,request_id='new')
    assert invalid['measurements'] == [] and 'does not match' in invalid['text']
