"""Use the real workspace dispatcher and draft writer. No workflows are launched."""
from pathlib import Path
import subprocess

import pytest

from bactologix import lucy_plan_tools, output_inputs, reference_catalog
from bactologix.catalog import PIPELINES
from bactologix.runs import parse_config
from test_followup_adapter import screening
from test_lucy_native_guided import Conversation
from test_native import workspace
from test_output_inputs import source
from test_reference_catalog import package


def test_basis_saved_output_stale_approval_and_repeat(screening, tmp_path, monkeypatch):
    store, existing = screening
    first = source(store, tmp_path, 'alpha')
    other = source(store, tmp_path, 'beta')
    store.put('run_visibility', other['id'], {'id': other['id'], 'archived': True})
    monkeypatch.setattr(output_inputs, 'check_run_files', lambda *_a, **_kw: None)
    chat = Conversation(store)
    actions = chat.choose('basis')['guided']['actions']
    assert [a['value'] for a in actions if a['id'] == 'source'] == [first['id']]
    preview = chat.choose('source', first['id'])['plan_review']
    assert preview['actions'][0]['args'] == {'tool': 'basis', 'source_run_id': first['id']}
    assert len(store.all('runs')) == 3
    store.put('run_visibility', first['id'], {'id': first['id'], 'archived': True})
    response = chat.send('Approve plan', plan_id=preview['id'])
    assert response['plan_outcomes'][0]['status'] == 'failed' and len(store.all('runs')) == 3
    store.put('run_visibility', first['id'], {'id': first['id'], 'archived': False})
    fresh = Conversation(store)
    fresh.choose('basis')
    plan = fresh.send('number 1')['plan_review']
    fresh.send('Approve plan', plan_id=plan['id'])
    saved = store.get('runs', fresh.context['last_run'])
    assert saved['tool'] == 'basis' and saved['parent'] == first['id']
    assert 'Review and run' in {a['label'] for a in fresh.view['actions']}
    fresh.send('Approve plan', plan_id=plan['id'])
    assert len(store.all('runs')) == 4 and not store.jobs()


def test_basis_registered_and_empty_workflow_return(screening):
    store, existing = screening
    store.put('samples', existing['sample']['id'], existing['sample'])
    chat = Conversation(store)
    assert 'Select a ready GeneScope' in chat.choose('micpscope')['text']
    assert {a['id'] for a in chat.choose('workflows')['guided']['actions']} == {'assembly', 'basis', 'micpscope'}
    chat.choose('basis')
    plan = chat.choose('registered', existing['sample']['id'])['plan_review']
    chat.send('Approve plan', plan_id=plan['id'])
    child = store.get('runs', chat.context['last_run'])
    assert child['tool'] == 'basis' and child['sample']['id'] == existing['sample']['id']
    assert child.get('parent') is None and not store.jobs()


@pytest.fixture
def genescope(workspace, tmp_path, monkeypatch):
    directory = tmp_path / 'genescope'
    for file in ('MICPscope.smk', 'envs/reference-search.yml', 'src/micpscope/application.py'):
        path = directory / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# software test')
    subprocess.run(['git', 'init', '-q', str(directory)], check=True)
    subprocess.run(['git', '-C', str(directory), 'add', '.'], check=True)
    subprocess.run(['git', '-C', str(directory), '-c', 'user.name=Test', '-c', 'user.email=test@localhost',
                    'commit', '-qm', 'fixture'], check=True)
    sha = subprocess.check_output(['git', '-C', str(directory), 'rev-parse', 'HEAD'], text=True).strip()
    monkeypatch.setitem(PIPELINES['micpscope'], 'commit', sha)
    workspace.put('installs', 'gene', dict(id='gene', tool='micpscope', ready=True, version={'commit': sha},
                                         source=str(directory), controller=str(tmp_path / 'controller')))
    workspace.put('settings', 'active-micpscope', 'gene')
    monkeypatch.setattr(output_inputs, 'check_run_files', lambda *_a, **_kw: None)
    return workspace


def test_genescope_saved_output_selects_and_pins_reference(genescope, tmp_path):
    src = source(genescope, tmp_path, 'gamma')
    chat = Conversation(genescope)
    assert not any(a['id'] == 'source' for a in chat.choose('micpscope')['guided']['actions'])
    final = Path(src['output']) / 'work/final/assembly.final.fasta'
    final.parent.mkdir(parents=True)
    final.write_text('software fixture')
    chat.choose('refresh')
    assert 'Build or register' in chat.choose('source', src['id'])['guided']['description']
    assert not any(a['id'] == 'reference' for a in chat.view['actions'])
    db = package(tmp_path / 'reference', 'Reference A')
    reference_catalog.register(genescope, db)
    chat.choose('refresh')
    reference, = [a for a in chat.view['actions'] if a['id'] == 'reference']
    assert 'Reference A' in reference['label'] and str(db) not in reference['value']
    plan = chat.choose('reference', reference['value'])['plan_review']
    assert 'Reference A' in plan['steps'][0] and len(genescope.all('runs')) == 1
    chat.send('Approve plan', plan_id=plan['id'])
    result = genescope.get('runs', chat.context['last_run'])
    assert result['sample']['micp_handoff']['source_run'] == src['id']
    assert parse_config(result['config'])['reference_database'] == str(db)
    assert parse_config(result['config'])['reference_database_sha256']
    assert not genescope.jobs()


def test_genescope_registered_annotation_supports_descriptors_without_database(genescope, tmp_path):
    parent = source(genescope, tmp_path, 'gamma')
    sample = dict(parent['sample'], path=parent['output'])
    genescope.put('samples', sample['id'], sample)
    chat = Conversation(genescope)
    chat.choose('micpscope')
    chat.choose('registered', sample['id'])
    plan = chat.choose('reference', 'descriptors')['plan_review']
    response = chat.send('Approve plan', plan_id=plan['id'])
    assert response['plan_outcomes'][0]['status'] == 'completed'
    assert response['result_plan_id'] == plan['id']
    assert response['plan_outcomes'][0]['created_draft'] == chat.context['last_run']
    assert not parse_config(genescope.get('runs', chat.context['last_run'])['config']).get('reference_database')
    with pytest.raises(ValueError, match='one registered sample'):
        lucy_plan_tools.prepare(genescope, [{'action': 'save_downstream_draft', 'args': {
            'tool': 'micpscope', 'source_run_id': parent['id'], 'sample_id': sample['id']}}])
    assert not genescope.jobs()


def test_paginated_choices_and_changed_annotation_request_new_review(genescope, tmp_path):
    for index in range(14):
        sid = f'input{index:02}'
        folder = tmp_path / sid
        (folder / 'annotation').mkdir(parents=True)
        (folder / 'annotation' / (sid + '.faa')).write_text('software-only annotation')
        genescope.put('samples', sid, {'id': sid, 'path': str(folder), 'mode': 'illumina_only'})
    chat = Conversation(genescope)
    chat.choose('micpscope')
    assert len([a for a in chat.view['actions'] if a['id'] == 'registered']) == 12
    chat.choose('page', '1')
    chat.send('number 13')
    plan = chat.choose('reference', 'descriptors')['plan_review']
    assert plan['actions'][0]['args']['sample_id'] == 'input12'
    (tmp_path / 'input12/annotation/input12.faa').write_text('replaced')
    result = chat.send('Approve plan', plan_id=plan['id'])
    assert result['plan_outcomes'][0]['status'] == 'failed'
    assert not genescope.all('runs')


def test_registered_input_replacement_during_save_rolls_back(genescope, tmp_path, monkeypatch):
    from bactologix import runs

    first = source(genescope, tmp_path, 'one')
    sample = dict(first['sample'], path=first['output'])
    genescope.put('samples', 'one', sample)
    chat = Conversation(genescope)
    chat.choose('micpscope')
    chat.choose('registered', 'one')
    plan = chat.choose('reference', 'descriptors')['plan_review']
    original = runs.stage_inputs

    def replace_after_staging(*args):
        inputs = original(*args)
        genescope.put('samples', 'one', dict(sample, path=str(tmp_path / 'replacement')))
        return inputs

    monkeypatch.setattr(runs, 'stage_inputs', replace_after_staging)
    reply = chat.send('Approve plan', plan_id=plan['id'])
    assert reply['plan_outcomes'][0]['status'] == 'failed'
    assert len(genescope.all('runs')) == 1 and not genescope.all('lucy_draft_receipts')
    assert list((genescope.home / 'runs').iterdir()) == []


def test_genescope_reference_disappears_before_approval(genescope, tmp_path):
    parent = source(genescope, tmp_path, 'alpha')
    genescope.put('samples', 'alpha', dict(parent['sample'], path=parent['output']))
    database = package(tmp_path / 'local-reference')
    reference_catalog.register(genescope, database)
    chat = Conversation(genescope)
    chat.choose('micpscope')
    chat.choose('registered', 'alpha')
    reference = next(a for a in chat.view['actions'] if a.get('value') not in (None, 'descriptors'))
    review = chat.choose('reference', reference['value'])['plan_review']
    (database / 'completed.json').unlink()
    result = chat.send('Approve plan', plan_id=review['id'])
    assert result['plan_outcomes'][0]['status'] == 'failed'
    assert len(genescope.all('runs')) == 1 and not genescope.all('lucy_draft_receipts')
