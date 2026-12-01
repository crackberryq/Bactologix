"""Installed-source setting discovery, native compilation and durable draft edits."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

import pytest

from bactologix import lucy_plan_settings as settings, run_config
from bactologix.catalog import PIPELINES
from bactologix.runs import create_run, parse_config
from test_native import installation, sample, workspace
from test_setup_advice import make_sample


@pytest.fixture
def runner(workspace, installation, monkeypatch):
    root = Path(installation['source'])
    (root / 'config.example.yaml').write_text('racon_rounds: 2\npolish_mode: tripolish\n'
        'run_polypolish: true\nrun_kraken: true\nkraken_decision_mode: aware\n'
        'run_busco: true\nmedaka_model: /private/path/model\n')
    subprocess.run(['git', '-C',str(root),'add','config.example.yaml'],check=True)
    subprocess.run(['git','-C',str(root),'-c','user.name=Test','-c','user.email=test@localhost',
                    'commit','-qm','save native settings fixture'],check=True)
    commit = subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    installation['version']['commit'] = commit
    monkeypatch.setitem(PIPELINES['hybas'], 'commit', commit)
    workspace.put('installs', installation['id'], installation)
    workspace.put('configs','hybas',(root/'config.example.yaml').read_text() +
                  'private_token: should_never_appear\ndb_root: /workspace/secret\n')
    return installation


def test_native_options_and_compilation_are_scoped_to_source_and_input(workspace, runner, make_sample):
    sample = make_sample(mode='hybrid')
    doc = settings.planning_options(workspace, sample=sample)
    options = {r['name']:r for r in doc['fields']}
    assert options['racon_rounds']['value'] == 2 and options['racon_rounds']['active'] is True
    assert options['aware_mode']['options'] == ['off'] and options['aware_mode']['value'] == 'legacy'
    assert not options['run_prokka']['available'] and options['run_prokka']['default'] is None
    assert not any(s in json.dumps(doc) for s in ('private_token','should_never_appear','/workspace','/private'))
    changes, rows = settings.resolve_settings(workspace, {'aware_mode':'off','racon_rounds':1}, sample=sample)
    cfg = parse_config(run_config.compile_config('hybas',run_config.defaults(workspace,'hybas'),changes))
    assert cfg['racon_rounds'] == 1 and not cfg['run_kraken'] and cfg['kraken_decision_mode']=='off'
    assert 'aware_mode' not in cfg and cfg['private_token'] == 'should_never_appear'
    review = {r['name']: r for r in rows}
    assert (review['racon_rounds']['before'], review['racon_rounds']['after']) == (2,1)
    assert review['aware_mode']['source'] == 'user override'
    assert review['run_kraken']['source'] == 'compatibility' and review['run_kraken']['after'] is False
    unchanged, default_rows = settings.resolve_settings(workspace, {}, sample=sample)
    assert unchanged == {} and all(r['source'] in {'installed default', 'workspace setting'} for r in default_rows)
    with pytest.raises(ValueError, match='does not expose'):
        settings.resolve_settings(workspace, {'run_prokka':True},sample=sample)
    with pytest.raises(ValueError, match='Nanopore'):
        settings.resolve_settings(workspace, {'racon_rounds':1},sample={'mode':'illumina_only'})
    with pytest.raises(ValueError, match='disabled'):
        settings.resolve_settings(workspace, {'polish_mode':'none','racon_rounds':1},sample=sample)
    with pytest.raises(ValueError, match='supported value'):
        settings.resolve_settings(workspace, {'racon_rounds':True},sample=sample)
    assert not workspace.jobs()


def test_saved_edit_uses_frozen_source_and_idempotent_native_revision(workspace, runner, make_sample):
    sample = make_sample(mode='hybrid')
    run = create_run(workspace,'hybas',sample,run_config.defaults(workspace,'hybas'))
    expected = settings.planning_options(workspace,run['id'])['signature']
    workspace.put('settings','active-hybas','different')
    desired = {'racon_rounds':1,'aware_mode':'off'}
    def save():
        return settings.save_settings(workspace,run['id'],desired,expected,receipt=('edit-request','request-signature'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = [f.result(timeout=15) for f in [pool.submit(save),pool.submit(save)]]
    assert a == b == save() and len(a['draft_edit_history']) == a['draft_generation'] == 1
    cfg = parse_config(a['config'])
    assert cfg['racon_rounds'] == 1 and cfg['kraken_decision_mode'] == 'off'
    assert a['inputs'] == run['inputs'] and a['output'] == run['output'] and a['id'] == run['id']
    with pytest.raises(ValueError,match='different edit'):
        settings.save_settings(workspace,run['id'],desired,expected,receipt=('edit-request','different'))
    with pytest.raises(ValueError,match='changed'):
        settings.save_settings(workspace,run['id'],{'racon_rounds':2},expected,receipt=('second','new'))
    assert workspace.get('lucy_plan_edit_receipts','second') is None and not workspace.jobs()

    next_revision = settings.save_settings(workspace,run['id'],{'racon_rounds':2},
                     settings.planning_options(workspace,run['id'])['signature'],receipt=('third','changed'))
    assert next_revision['draft_generation'] == 2
    with pytest.raises(ValueError,match='has since changed'):
        save()
    receipt = workspace.get('lucy_plan_edit_receipts','edit-request')
    assert receipt['run_signature'] == settings.run_revisions.signature(a)
