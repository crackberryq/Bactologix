import json
from pathlib import Path
import subprocess
import sys

from bactologix import __version__, lucy_manuals as manuals
from test_native import workspace


ROOT = Path(__file__).resolve().parents[1]


def test_packaged_operator_and_scientific_citations_are_current_and_bounded():
    subprocess.run([sys.executable,str(ROOT/'scripts/generate_lucy_manuals.py'),'--check'],check=True)
    questions = ('Why is recon off for Illumina only?', 'why does HybAs skip Racon on short reads?')
    for q in questions:
        refs = manuals.retrieve(None,q,limit=3,byte_budget=1900)
        best = refs[0]
        assert 'skips Racon' in best['title'] and 'Illumina-only' in best['excerpt']
        assert best['path'] == 'docs/lucy-scientific-rationale.md' and best['version'] == __version__
        assert best['id'].endswith('#why-hybas-skips-racon-with-illumina-only-reads')
        assert 'url' not in best and 'Illumina-only' in (ROOT/best['path']).read_text().splitlines()[best['line']-1]
        assert any('/lbcb-sci/racon' in r['url'] for r in best['references'])
        assert len(json.dumps(refs,ensure_ascii=False,separators=(',',':')).encode()) <= 1900
    for q in ('What is the foundation of Bactologix?', 'What does BaSIS AWARE decide?'):
        assert manuals.retrieve(None,q,limit=1)[0]['path'] == 'docs/lucy-design-foundations.md'
    comparison = manuals.retrieve(None,'what is the design difference between BaSIS AWARE and HybAs AWARE?')
    assert all(any(prefix in ref['title'] for ref in comparison) for prefix in ('HybAs','BaSIS'))
    references = [r for ref in comparison for r in ref['references']]
    assert any(r.get('path') == 'docs/AWARE_OUTPUTS.md' for r in references)
    assert all('url' not in r for r in references if 'path' in r)
    first = manuals.retrieve(None,'why does Polypolish use short-read alignments in repeated regions?',limit=1)[0]
    assert first['doi'] == '10.1371/journal.pcbi.1009802' and first['doi_url'].startswith('https://doi.org/')
    manual = manuals.retrieve(None,'How do I check and repair tool environments?',limit=1)[0]
    assert 'environment' in manual['title'].lower() and manual['path']=='README.md'
    assert manuals.retrieve(None, 'zyxqfrxv') == []


def test_pinned_git_blobs_follow_exact_run_version_and_skip_worktree_and_inputs(workspace,tmp_path,monkeypatch):
    repo = tmp_path/'src'
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),'-c','user.name=Test','-c','user.email=test@example.test',
                                        *args],text=True).strip()
    git('init','-q')
    (repo/'docs').mkdir()
    path=repo/'docs'/'workflow.md'
    path.write_text('# Repair widgetmarker\n\nThe older immutable source ran widgetmarker in dual mode.\n')
    (repo/'inputs').mkdir()
    (repo/'inputs'/'secrets.md').write_text('# Secretmarker\nprivate data')
    (repo/'docs'/'linked.md').symlink_to(repo/'inputs'/'secrets.md')
    git('add','.')
    git('commit','-qm','first')
    old=git('rev-parse','HEAD')
    path.write_text('# Repair widgetmarker\n\nThe newer immutable source runs widgetmarker in shared mode.\n')
    git('add','docs/workflow.md')
    git('commit','-qm','second')
    new=git('rev-parse','HEAD')
    path.write_text('# Repair widgetmarker\n\nUncommitted advice should never reach chat.\n')
    monkeypatch.setattr(manuals,'supported',lambda tool,commit,store: tool=='hybas' and commit in {old,new})
    install={'tool':'hybas','source':str(repo),'ready':True,'version':{'commit':new}}
    install['version']['ref'] = 'v10.0.0a13'
    workspace.put('installs','active',install)
    workspace.put('installs','earlier',dict(install,version={'ref':'HybAs_v9.0.0-AWARE','commit':old}))
    workspace.put('settings','active-hybas','active')
    workspace.put('runs','run-old',{'id':'run-old','tool':'hybas','commit':old,'installation':'obsolete'})
    latest=manuals.retrieve(workspace,'widgetmarker',limit=1)[0]
    prior=manuals.retrieve(workspace,'widgetmarker',{'last_run':'run-old'},limit=1)[0]
    assert latest['version']==new and 'newer immutable' in latest['excerpt']
    assert prior['version']==old and 'older immutable' in prior['excerpt']
    assert 'url' not in latest and latest['path']=='docs/workflow.md' and latest['line']==3
    monkeypatch.setitem(manuals.PIPELINES['hybas'], 'previous_commits', [new])
    verified = manuals.retrieve(workspace,'widgetmarker',limit=1)[0]
    assert verified['url'].endswith('/'+new+'/docs/workflow.md#L3')
    for q in ('widgetmarker in HybAs 9', 'widgetmarker in the previous installed release'):
        found = manuals.retrieve(workspace,q,limit=1)[0]
        assert found['version']==old and 'older immutable' in found['excerpt']
    assert manuals.retrieve(workspace,'widgetmarker HybAs 11')==[]
    both = manuals.retrieve(workspace,'Compare HybAs v9 and v10 widgetmarker')
    assert {r['version'] for r in both} == {old,new} and len({r['id'] for r in both})==2
    assert manuals.retrieve(workspace,'secretmarker')==[]
    assert manuals.retrieve(workspace,'widgetmarker',{'tool':'basis'})==[]
    # A different source may be active and lack the requested immutable object.
    workspace.put('runs','run-absent',{'id':'run-absent','tool':'hybas','commit':'d'*40,'installation':'active'})
    assert manuals.retrieve(workspace,'widgetmarker',{'run_id':'run-absent'})==[]
