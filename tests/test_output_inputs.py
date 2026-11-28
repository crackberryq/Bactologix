from pathlib import Path

import pytest
import yaml

from bactologix import output_inputs
from bactologix.runs import check_run_files, template
from bactologix.ui_backend import dispatch
from test_followup_adapter import screening


def source(store, directory, sid):
    output = directory / sid
    (output / 'annotation').mkdir(parents=True)
    for extension in ['fna', 'faa', 'gff']:
        (output / 'annotation' / f'{sid}.{extension}').write_text('fixture')
    run = dict(id='src-' + sid, tool='hybas', sample={'id': sid, 'mode': 'hybrid'}, output=str(output),
               commit='b' * 40, config='polish_mode: tripolish\nracon_rounds: 2\nkraken_decision_mode: aware\n',
               completed='saved', label='Hybrid assembly ' + sid)
    store.put('runs', run['id'], run)
    return run


def test_picker_uses_actual_outputs_and_frozen_settings(screening, tmp_path):
    store, _ = screening
    src = source(store, tmp_path / 'sources', 's1')
    cfg = yaml.safe_load(src['config'])
    assert output_inputs.targets(src, 'completed', False) == ['basis']
    assert output_inputs.targets(src, 'completed', True) == []
    assert output_inputs.targets(src, 'running', False) == []
    (Path(src['output']) / 'work/final').mkdir(parents=True)
    (Path(src['output']) / 'work/final/assembly.final.fasta').write_text('fixture')
    assert output_inputs.targets(src, 'completed', False) == ['basis', 'micpscope']
    assert output_inputs.description(src, cfg) == 'AWARE on (legacy) · Tri-polish · 2 Racon rounds'
    assert output_inputs.description(src, dict(aware_mode='off', polish_mode='none', racon_rounds=2)) == 'AWARE+ off · No polishing'
    assert 'Automatic polishing' in output_inputs.description(src, dict(polish_mode='auto'))
    assert 'unrecorded' in output_inputs.description(src, {})


def test_regular_saved_output_batch_preserves_choices_and_source(screening, tmp_path, monkeypatch):
    store, _ = screening
    runs = [source(store, tmp_path / 'sources', sid) for sid in ['s1', 's2']]
    monkeypatch.setattr(output_inputs, 'check_run_files', lambda *args, **kwargs: None)
    cfg = yaml.safe_load(template('basis'))
    cfg['extra_setting'] = 'batch'
    payload = dict(tool='basis', source_run_ids=[r['id'] for r in runs], cores=3, memory_mb=4096,
                   config={'tool': 'basis', 'text': yaml.safe_dump(cfg)})
    reply = dispatch(store, 'create_runs', payload)
    children = [store.get('runs', rid) for rid in reply['created_output_draft_ids']]
    assert len(children) == 2
    for child, src in zip(children, runs):
        assert child['parent'] == src['id']
        assert child['sample']['output_source']['label'] == src['label']
        assert child['sample']['path'] == src['output']
        assert (child['cores'], child['memory_mb']) == (3, 4096)
        assert yaml.safe_load(child['config'])['extra_setting'] == 'batch'
        assert Path(child['output']) != Path(src['output'])
        check_run_files(child)
    assert store.jobs() == []


def test_source_batch_rejects_conflicts_and_rolls_back(screening, tmp_path, monkeypatch):
    store, _ = screening
    sources = [source(store, tmp_path / 'sources', sid) for sid in ['s1', 's2']]
    cfg = template('basis')
    ids = [s['id'] for s in sources]
    original = {p.name for p in (store.home / 'runs').iterdir()}
    with pytest.raises(ValueError, match='registered isolates or saved outputs'):
        dispatch(store, 'create_runs', dict(tool='basis', source_run_ids=ids, ids=['sample']))
    with pytest.raises(ValueError, match='one saved output per isolate'):
        output_inputs.create_drafts(store, 'basis', sources + sources, cfg, 1, 1024, {})
    monkeypatch.setattr(output_inputs, 'check_run_files', lambda *args, **kwargs: None)
    reg = store.register_runs
    def register(drafts, *, sources):
        store.put('run_visibility', ids[-1], {'archived': True})
        reg(drafts, sources=sources)
    monkeypatch.setattr(store, 'register_runs', register)
    with pytest.raises(ValueError, match='source run changed'):
        output_inputs.create_drafts(store, 'basis', sources, cfg, 1, 1024, {})
    assert {p.name for p in (store.home / 'runs').iterdir()} == original
    assert len(store.all('runs')) == 3


def test_adviser_checks_selected_products_and_binds_exact_run(screening, tmp_path):
    from bactologix import setup_advice

    store, _ = screening
    src = source(store, tmp_path / 'sources', 's1')
    root = Path(src['output'])
    (root / 'work/final').mkdir(parents=True)
    assembly = root / 'work/final/assembly.final.fasta'
    assembly.write_text('assembly fixture')
    same_paths = dict(src, id='another-completed-run')
    store.put('runs', same_paths['id'], same_paths)
    payload = {'tool': 'micpscope', 'source_run_ids': [src['id']],
               'config': {'tool': 'micpscope', 'text': template('micpscope')}, 'cores': 2, 'memory_mb': 2048}
    doc = setup_advice.review(store, payload)
    rows = doc['samples'][0]['inputs']
    assert [(r['label'], r['status']) for r in rows] == [
        ('Annotation .faa', 'present'), ('Annotation .gff', 'present'), ('Final assembly FASTA', 'present')]
    assert all('Optional' not in r['detail'] for r in rows)
    changed = dict(payload, source_run_ids=[same_paths['id']])
    assert setup_advice.review(store, changed)['signature'] != doc['signature']
    with pytest.raises(ValueError, match='out of date'):
        setup_advice.apply(store, dict(changed, signature=doc['signature']))
    assembly.unlink()
    with pytest.raises(ValueError, match='no available completed outputs'):
        setup_advice.review(store, payload)
