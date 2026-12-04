"""Exercise exact native configurations, receipts and dependencies after plan approval."""
from pathlib import Path
import json

import pytest

from bactologix import lucy_plan_tools as tools
from bactologix.runs import parse_config
from test_lucy_plan_settings import runner
from test_lucy_sequences import fixture as sequence_fixture
from test_native import installation, workspace
from test_setup_advice import make_sample


def step(action, **args):
    return {'action': action, 'args': args}


def test_save_then_launch_links_the_returned_run_and_not_a_different_draft(workspace, runner, make_sample, monkeypatch):
    make_sample(sid='S2')
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda store: None)
    save, launch = tools.prepare(workspace, [step('save_assembly_draft', sample_id='S2', settings={'racon_rounds':1}),
                                            step('run_checked', run_id='$draft')])
    assert len(workspace.all('runs')) == len(workspace.jobs()) == 0
    assert 'S2' in save['label'] and ' = 1' in save['label']
    rows = {r['name']: r for r in save['settings']}
    assert rows['racon_rounds']['after'] == 1 and rows['racon_rounds']['source'] == 'user override'
    created = tools.execute(workspace, save, request_id='p01-0')
    rid = created['created_draft']
    assert len(workspace.jobs()) == 0
    assert parse_config(workspace.get('runs', rid)['config'])['racon_rounds'] == 1
    assert tools.execute(workspace, save, request_id='p01-0')['run_id'] == rid
    launch_result = tools.execute(workspace, launch, request_id='p01-1', prior=[created])
    assert len(launch_result['job_ids']) == 3 and all(j['payload']['run_id'] == rid for j in workspace.jobs())
    assert 'queued' in launch_result['text']
    assert tools.execute(workspace, launch, request_id='p01-1', prior=[created])['job_ids'] == launch_result['job_ids']


def test_edit_then_check_uses_approved_new_revision(workspace, runner, make_sample, monkeypatch):
    make_sample(sid='S2')
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda store: None)
    saved, = tools.prepare(workspace, [step('save_assembly_draft', sample_id='S2')])
    rid = tools.execute(workspace, saved, request_id='p02-0')['run_id']
    edit, launch = tools.prepare(workspace, [step('edit_assembly_draft', run_id=rid, settings={'racon_rounds':1}),
                                            step('run_checked', run_id=rid)])
    updated = tools.execute(workspace, edit, request_id='p02-1')
    assert parse_config(workspace.get('runs', rid)['config'])['racon_rounds'] == 1
    receipt = tools.execute(workspace, launch, request_id='p02-2', prior=[updated])
    assert len(workspace.jobs()) == 3
    assert workspace.get('run_preflight_chains',workspace.job(receipt['job_ids'][0])['payload']['preflight_chain'])['generation'] == 1


def test_replayed_creation_or_edit_cannot_authorize_a_later_revision(workspace, runner, make_sample):
    make_sample(sid='S2')
    saved, = tools.prepare(workspace, [step('save_assembly_draft', sample_id='S2')])
    rid = tools.execute(workspace, saved, request_id='p03-0')['run_id']
    edit, launch = tools.prepare(workspace, [step('edit_assembly_draft', run_id=rid, settings={'racon_rounds':1}),
                                            step('run_checked', run_id=rid)])
    outcome = tools.execute(workspace, edit, request_id='p03-1')
    amended, = tools.prepare(workspace, [step('edit_assembly_draft', run_id=rid, settings={'racon_rounds':3})])
    tools.execute(workspace, amended, request_id='other-edit')
    with pytest.raises(ValueError, match='changed|edited'):
        tools.execute(workspace, saved, request_id='p03-0')
    with pytest.raises(ValueError, match='changed'):
        tools.execute(workspace, edit, request_id='p03-1')
    with pytest.raises(ValueError, match='changed'):
        tools.execute(workspace, launch, request_id='p03-2', prior=[outcome])
    assert not workspace.jobs()


def test_sequence_plan_saves_before_launch_and_replays_atomic_start(workspace, tmp_path, monkeypatch):
    from bactologix import sequences
    sequence_fixture(workspace, tmp_path)
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda store: None)
    create, launch = tools.prepare(workspace, [
        step('save_sequence', sample_ids=['S02', 'S01-B'], stages=['hybas','basis']),
        step('start_sequence', sequence_id='$sequence')])
    assert not workspace.all('sequences') and 'S02' in create['label'] and 'pilot' in create['label']
    with pytest.raises(ValueError):
        tools.execute(workspace, launch, request_id='p04-1')
    result = tools.execute(workspace, create, request_id='p04-0')
    seq = result['sequence_id']
    assert tools.execute(workspace, create, request_id='p04-0')['sequence_id'] == seq
    started = tools.execute(workspace, launch, request_id='p04-1', prior=[result])
    assert 'active' in started['text'] and workspace.get('sequences', seq)['state'] == 'active'
    sequences.control(workspace, seq, 'hold', revision=1)
    assert 'held' in tools.execute(workspace, launch, request_id='p04-1', prior=[result])['text']
    with pytest.raises(ValueError, match='changed'):
        tools.execute(workspace, create, request_id='p04-0')
    assert len(workspace.all('sequences')) == 1 and not workspace.jobs()


def test_typed_read_tools_report_saved_evidence_and_stage_settings(workspace, runner, make_sample):
    make_sample(sid='S2')
    create, = tools.prepare(workspace, [step('save_assembly_draft', sample_id='S2')])
    rid = tools.execute(workspace, create, request_id='p05-0')['run_id']
    run = workspace.get('runs', rid)
    summary = Path(run['output']) / 'metadata/run_summary.json'
    summary.parent.mkdir(parents=True, exist_ok=True)
    summary.write_text(json.dumps({'isolate':'S2','quast_gc_percent':42.5}))
    settings, metrics, runs = tools.prepare(workspace, [step('inspect_assembly_settings', run_id=rid),
        step('read_assembly_metrics', run_id=rid, metrics=['gc']), step('list_runs',sample_id='S2')])
    advice, = tools.prepare(workspace, [step('inspect_assembly_settings', run_id=rid, topic='polishing')])
    assert 'polish' in tools.execute(workspace, advice, request_id='p05-0-advice')['text'].lower()
    assert 'Racon' in tools.execute(workspace, settings, request_id='p05-1')['text']
    assert '42.5%' in tools.execute(workspace, metrics, request_id='p05-2')['text']
    assert tools.execute(workspace, runs, request_id='p05-3')['context']['choices'] == [rid]
    assert not workspace.jobs()


@pytest.mark.parametrize('steps', [
    [step('run_checked', run_id='$draft')], [step('start_sequence', sequence_id='$sequence')],
    [step('find_results', kind='reports', sample_id='unknown')], [step('list_samples', command='sh')],
    [step('save_sequence', sample_ids=['S02','S02'], stages=['hybas'])],
    [step('save_sequence', sample_ids=['S02'], stages=['basis','hybas'])],
    [step('save_assembly_draft',sample_id='S02',cores=True)],
    [step('find_results',kind='reports',run_id=['S02'])],
])
def test_invalid_plans_never_reach_a_write(workspace, tmp_path, steps):
    sequence_fixture(workspace, tmp_path)
    with pytest.raises(ValueError):
        tools.prepare(workspace, steps)
    assert not workspace.jobs() and not workspace.all('runs') and not workspace.all('sequences')
