import json
from pathlib import Path

import pytest

from bactologix import lucy_basis_results as evidence


@pytest.fixture
def run(tmp_path):
    return {'tool':'basis','id':'run-one','sample':{'id':'sample-one'},'output':str(tmp_path)}


def save(run, path, data):
    path = Path(run['output']) / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf-8')


def row(module, **data):
    return dict(sample_id='sample-one',module=module,execution_status='completed',**data)


def test_amr_counts_only_matching_category_and_distinguishes_partial_unavailable_and_zero(run):
    first = row('amrfinder', findings=[{'category':'amr','evidence_level':'curated_model'},
                                        {'category':'amr','evidence_level':'exploratory'},
                                        {'category':'stress','evidence_level':'curated_model'}])
    save(run, 'safety/evidence/amrfinder.json',first)
    a,b = evidence.read(run,['amr'])
    assert '2 reported AMR findings (1 non-exploratory, 1 exploratory)' in a and 'amrfinder.json' in a
    assert 'no saved module result' in b
    for data, expected in [({'findings':[]}, '0 reported AMR findings'), ({}, 'counts unavailable'),
                           ({'findings':[], 'scope_incomplete':True}, 'partial scope'),
                           ({'execution_status':'not_assessed','findings':[]}, 'No completed result')]:
        save(run, 'safety/evidence/rgi.json', {**row('rgi'), **data})
        assert expected in evidence.read(run,['amr'])[1]


def test_aggregate_identity_scope_and_saved_pf2_prediction(run):
    data = {'schema_version':'basis-report-1','run':{'report_view':'screening'},
            'records':[row('pathogenfinder2',metrics={'prediction_mean':0.42,'prediction_std':0.12,
                                                        'native_phenotype':'Recorded fixture label'})]}
    save(run,'safety/evidence.json',data)
    line, = evidence.read(run,['pf2'])
    assert 'mean 0.42' in line and 'standard deviation 0.12' in line and 'Recorded fixture label' in line
    assert 'Source: safety/evidence.json' in line
    del data['records'][0]['metrics']['native_phenotype']
    save(run,'safety/evidence.json',data)
    assert 'label not recorded' in evidence.read(run,['pf2'])[0]
    data['records'][0]['sample_id'] = 'other'
    save(run,'safety/evidence.json',data)
    assert 'could not verify' in evidence.read(run,['pf2'])[0]
    assert '0.42' not in evidence.read(run,['pf2'])[0]
    assert 'parent screening run run-parent' in evidence.read({**run,'run_type':'followup','parent':'run-parent'},['pf2'])[0]


def test_canonical_identity_invalid_or_linked_module_cannot_be_replaced_with_another_result(run):
    aggregate = {'schema_version':'basis-report-1','run':{},'records':[row('pathogenfinder2',metrics={'prediction_mean':0.125})]}
    save(run,'safety/evidence.json',aggregate)
    path = 'safety/evidence/pathogenfinder2.json'
    for change in [{'module':'amrfinder'}, {'bactologix':{'run_id':'run-other'}},
                   {'metrics':{'prediction_mean':True}}, {'metrics':{'prediction_mean':2}}]:
        save(run,path,{**row('pathogenfinder2'), **change})
        text = evidence.read(run,['pf2'])[0]
        assert 'could not verify' in text and '0.125' not in text
    real_path = Path(run['output'],path)
    real_path.unlink()
    real_path.symlink_to(Path(run['output'],'safety/evidence.json'))
    assert 'could not verify' in evidence.read(run,['pf2'])[0]


def test_uncompleted_model_output_has_no_prediction(run):
    save(run,'safety/evidence/pathogenfinder2.json',{**row('pathogenfinder2',metrics={'prediction_mean':0.4242}),
                                                    'execution_status':'failed'})
    line, = evidence.read(run,['pf2'])
    assert 'failed' in line and '0.4242' not in line


def test_native_symbolic_gene_labels_grouped_per_source_with_duplicates_and_missing_labels(run):
    def finding(label, grade='curated_model', category='amr'):
        return {'gene':label,'evidence_level':grade,'category':category}
    records = [row('amrfinder',findings=[finding('fixture-A'),finding('fixture-A'),finding('fixture-B','exploratory'),
                                         finding(None),finding('out-of-scope','homology','stress')]),
               row('rgi',findings=[finding('fixture-C'),finding('fixture-B','exploratory')])]
    save(run,'safety/evidence.json',dict(schema_version='basis-report-1',run={},records=records))
    a, b = evidence.read(run, ['amr'])
    assert '4 reported AMR findings (3 non-exploratory, 1 exploratory)' in a
    assert 'fixture-A ×2' in a and 'Exploratory gene labels: fixture-B' in a
    assert '(label not recorded)' in a and 'fixture-C' not in a and 'out-of-scope' not in a
    assert 'Non-exploratory gene labels: fixture-C.' in b and 'Exploratory gene labels: fixture-B' in b
    save(run,'safety/evidence.json',dict(schema_version='basis-report-1',run={},records=records+[records[0]]))
    assert all('could not verify' in line and 'duplicate' in line for line in evidence.read(run,['amr']))
