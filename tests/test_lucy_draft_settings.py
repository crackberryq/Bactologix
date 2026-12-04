"""Conversational draft edits preserve the saved run and its input provenance."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from bactologix import draft_edits, lucy_draft_settings as settings, release_contract, run_config
from bactologix.runs import create_run, parse_config
from test_native import installation, sample, workspace


def test_legacy_in_place_edit_is_atomic_and_idempotent(workspace, installation, sample, monkeypatch):
    monkeypatch.setitem(settings.HYBAS_PROFILES, installation['version']['commit'], 'hybas9')
    run = create_run(workspace, 'hybas', sample, "run_kraken: true\nkraken_decision_mode: aware\n"
                     "polish_mode: none\nrun_polypolish: false\ncustom_setting: original\n")
    workspace.put('runs', run['id'], dict(run, dry_run_ok=True))
    before = workspace.get('runs', run['id'])
    proposal = settings.preview(workspace, run['id'], ['aware_off', 'polypolish_only'])
    assert proposal['changed'] and 'Polypolish' in proposal['summary']
    assert workspace.get('runs', run['id']) == before
    saved = settings.save(workspace, proposal['pending'])
    cfg = parse_config(saved['config'])
    assert (cfg['run_kraken'], cfg['kraken_decision_mode']) == (False, 'off')
    assert 'aware_mode' not in cfg
    assert (cfg['polish_mode'], cfg['run_polypolish']) == ('tripolish', True)
    assert cfg['custom_setting'] == 'original' and not saved['dry_run_ok']
    assert (saved['id'], saved['inputs'], saved['output'], saved['folder']) == (run['id'], run['inputs'], run['output'], run['folder'])
    assert settings.save(workspace, proposal['pending']) == saved
    assert not settings.preview(workspace, run['id'], ['aware_off', 'polypolish_only'])['changed']
    assert saved['draft_generation'] == 1 and len(workspace.all('runs')) == 1 and not workspace.jobs()


def test_stale_preview_fails_without_overwriting_other_changes(workspace, installation, sample):
    run = create_run(workspace, 'hybas', sample, 'run_kraken: true\nkraken_decision_mode: aware\n')
    pending = settings.preview(workspace, run['id'], ['aware_off'])['pending']
    other_edit = draft_edits.save(workspace, run, run['config'], 2, 2048, pending['signature'])
    with pytest.raises(ValueError, match='changed since'):
        settings.save(workspace, pending)
    assert workspace.get('runs', run['id']) == other_edit


@pytest.mark.parametrize('issue', ['run_state','archives','mode','commit','damaged_source'])
def test_guards_preserve_all_settings(workspace, installation, sample, monkeypatch, issue):
    run = create_run(workspace, 'hybas', sample, 'run_kraken: true\npolish_mode: none\n')
    ops = ['aware_off','polypolish_only']
    if issue != 'commit':
        monkeypatch.setitem(settings.HYBAS_PROFILES, run['commit'], 'hybas9')
    if issue == 'run_state':
        workspace.put('runs', run['id'], dict(run, completed='saved'))
    elif issue == 'archives':
        workspace.put('run_visibility', run['id'], {'archived':True})
    elif issue == 'mode':
        workspace.put('runs', run['id'], dict(run, sample=dict(sample, mode='hybrid')))
    elif issue == 'damaged_source':
        pending = settings.preview(workspace, run['id'], ops)['pending']
        (Path(run['folder'])/'workflow/Hybas.smk').write_text('changed')
        with pytest.raises(ValueError, match='workflow source changed'):
            settings.save(workspace, pending)
        assert workspace.get('runs', run['id']) == run
        return
    before = workspace.get('runs', run['id'])
    with pytest.raises(ValueError):
        settings.preview(workspace, run['id'], ops)
    assert workspace.get('runs', run['id']) == before and not workspace.jobs()


def test_pinned_hybas_10_draft_edit(workspace, sample):
    supplied = os.environ.get('BACTOLOGIX_HYBAS_V2_SOURCE')
    if not supplied:
        pytest.skip('Immutable HybAs v2 checkout not supplied')
    source = Path(supplied).resolve()
    rows = json.loads((Path(__file__).parents[1] / 'compatibility/development-v1.json').read_text())['builds']
    review = next(row for row in rows if row['tool'] == 'hybas' and row['preferred'])
    commit = subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
    assert commit == review['commit']
    installed = dict(id='pinned',tool='hybas',version=dict(commit=commit,ref=review['tag']),
                     ready=True,source=str(source),controller=sys.prefix)
    workspace.put('installs', 'pinned', installed)
    workspace.put('settings','active-hybas','pinned')
    workspace.put('release_approvals','hybas:'+commit, review)
    release_contract.preflight(workspace, 'hybas', commit, source)
    run = create_run(workspace, 'hybas', sample, run_config.defaults(workspace, 'hybas'))
    assert parse_config(run['config'])['aware_mode'] == 'auto'
    pending = settings.preview(workspace, run['id'], ['aware_off','polypolish_only'])['pending']
    saved = settings.save(workspace, pending)
    cfg = parse_config(saved['config'])
    assert (cfg['aware_mode'], cfg['run_kraken'], cfg['kraken_decision_mode']) == ('off',False,'off')
    assert (cfg['polish_mode'], cfg['run_polypolish']) == ('tripolish', True)
    assert parse_config((Path(run['folder'])/'config.yaml').read_text()) == cfg
    assert saved['commit'] == commit and saved['id'] == pending['id'] and not workspace.jobs()
