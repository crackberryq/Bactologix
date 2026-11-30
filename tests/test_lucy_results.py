import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from bactologix import isolate_assistant, lucy_results, results
from bactologix.ui_backend import dispatch
from test_native import workspace


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('Results inventory must work without asking Ollama or scanning for input samples.')
    monkeypatch.setattr(isolate_assistant, 'local_json', unexpected)
    monkeypatch.setattr(isolate_assistant, 'folders', unexpected)


def ask(store, text, context=None):
    return dispatch(store, 'lucy_chat', {'request_id': 'results-question', 'message': text,
        'context': context or {}, 'snapshot': {'location': 'Home', 'text': 'No reports here', 'controls': []},
        'history': []})['lucy_reply']


def write(path, data='fixture'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    return path


def register(store, tmp, sample):
    path = tmp / 'registered' / sample
    path.mkdir(parents=True)
    store.put('samples', sample, {'id': sample, 'path': str(path)})
    return path


def run(store, tmp, sid, *, tool='hybas', completed=False):
    output = tmp / 'outputs' / sid
    output.mkdir(parents=True)
    rid = 'run-' + sid
    store.put('runs', rid, {'id': rid, 'sample': {'id': sid}, 'output': str(output),
                            'tool': tool, 'completed': completed})
    return rid, output


@pytest.mark.parametrize('question', ['list the isolates with hybas results', 'list the samples with hybas resuls'])
def test_list_checks_existing_files_not_input_choices(workspace, tmp_path, question):
    native = register(workspace, tmp_path, 'legacy-A')
    write(native / 'work/assembly.final.fasta')
    unrelated = register(workspace, tmp_path, 'unrelated-B')
    for name in ('reads.fastq', 'annotation/unrelated-B.gff', 'reports/multiqc/multiqc_report.html'):
        write(unrelated / name)
    _, product = run(workspace, tmp_path, 'actual-C')
    write(product / 'reports/hybas/report.html')
    _, empty = run(workspace, tmp_path, 'empty-D', completed=True)
    write(empty / 'reports/hybas/results.json', '')
    _, basis = run(workspace, tmp_path, 'basis-E', tool='basis')
    write(basis / 'reports/multiqc/multiqc_report.html')
    r = ask(workspace, question, {'sample': 'my selection', 'last_run': 'previous-draft'})
    assert '2 isolates' in r['text'] and 'legacy-A' in r['text'] and 'actual-C' in r['text']
    assert not any(s in r['text'] for s in ('unrelated-B', 'empty-D', 'basis-E', str(native)))
    paths = ask(workspace, 'where can I find their results?', context=r['context'])
    assert str(native / 'work/assembly.final.fasta') in paths['text']
    assert r['context']['sample'] == 'my selection' and paths['context']['last_run'] == 'previous-draft'
    assert not workspace.jobs() and 'control' not in r


def test_filters_use_real_completion_and_run_visibility(workspace, tmp_path):
    archived, old = run(workspace, tmp_path, 'archived-result', completed=True)
    workspace.put('run_visibility', archived, {'id': archived, 'archived': True})
    write(old / 'work/final/assembly.final.fasta')
    rid, checked = run(workspace, tmp_path, 'dry-only')
    jid = workspace.submit('workflow', {'run_id': rid, 'action': 'dry-run'})
    workspace.update_job(jid, status='succeeded')
    _, current = run(workspace, tmp_path, 'current-report', completed=True)
    write(current / 'reports/identification/report.html')
    folder = register(workspace, tmp_path, 'folder-only')
    write(folder / 'reports/hybas/results.json')
    raw = ask(workspace, 'which isolates have HybAs results?')['text']
    assert all(s in raw for s in ('archived-result', 'current-report', 'folder-only'))
    assert 'dry-only' not in raw
    # An existing product in a validated run folder is evidence of a file,
    # while a successful dry-run job is not evidence of a completed analysis.
    write(checked / 'work/final/assembly.final.fasta')
    r = ask(workspace, 'list isolates with completed HybAs results')['text']
    assert all(s in r for s in ('archived-result', 'current-report'))
    assert 'dry-only' not in r and 'folder-only' not in r
    r = ask(workspace, 'list isolates with current HybAs results')['text']
    assert 'dry-only' in r and 'current-report' in r and 'archived-result' not in r and 'folder-only' not in r
    archived_reply = ask(workspace, 'which isolates have final HybAs assemblies from archived runs?')
    assert '1 isolate' in archived_reply['text'] and 'archived-result' in archived_reply['text']
    assert str(old) in ask(workspace, 'show their paths', archived_reply['context'])['text']
    assert 'current-report' not in ask(workspace, 'which ones?', archived_reply['context'])['text']
    assert 'folder-only' in ask(workspace, 'list registered samples with HybAs results')['text']


def test_real_refresh_and_legacy_summary(workspace, tmp_path):
    rid, _ = run(workspace, tmp_path, 'edition-only')
    path = write(workspace.home / 'report-refreshes' / 'job-edit' / 'edition' / 'report.html')
    workspace.put('reports', 'edition', {'run': rid, 'refresh': True, 'path': str(path), 'producing_job': 'job-edit'})
    fake, _ = run(workspace, tmp_path, 'wrong-edition')
    workspace.put('reports', 'mistake', {'run': fake, 'refresh': True, 'path': str(path), 'producing_job': 'wrong-job'})
    for sid in ('old-summary', 'unrelated-summary'):
        folder = register(workspace, tmp_path, sid)
        content = {'isolate': sid, 'workflow_version': '8.8', 'polish_mode_requested': 'none',
                   'run_mode': 'hybrid', 'kraken_decision_mode': 'off'}
        if sid == 'unrelated-summary':
            del content['workflow_version']
        write(folder / 'metadata/run_summary.json', json.dumps(content))
    r = ask(workspace, 'which isolates have HybAs results?')['text']
    assert 'edition-only' in r and 'old-summary' in r and 'wrong-edition' not in r and 'unrelated-summary' not in r
    r = ask(workspace, 'which isolates have HybAs reports?')['text']
    assert 'refreshed report' in r and 'old-summary' not in r
    r = ask(workspace, 'which isolates have final HybAs assemblies?')['text']
    assert 'no matching HybAs final assemblies' in r


def test_verified_deliveries_and_registered_manual_copies(workspace, tmp_path):
    def zip_at(path, member):
        path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(path, 'w') as archive:
            archive.writestr(member, 'x')
        return str(path)
    rid, _ = run(workspace, tmp_path, 'saved-copy')
    dest = zip_at(tmp_path / 'copy' / 'result.zip', 'work/final/assembly.final.fasta')
    workspace.put('result_deliveries', rid, {'state': 'saved', 'path': dest})
    sequence_rid, _ = run(workspace, tmp_path, 'in-sequence')
    seq_path = zip_at(tmp_path / 'copy' / 'sequence.zip', 'hybas/work/final/assembly.final.fasta')
    workspace.put('sequences', 'seq', {'rows': [{'runs': [sequence_rid], 'delivery': seq_path}]})
    for sid in ('manual-copy', 'wrong-tool'):
        folder = register(workspace, tmp_path, sid)
        zip_at(folder / 'Bactologix Results' / f'{sid}-hybas-run-0123456789ab-123456789abc.zip',
               'other/report.html' if sid == 'wrong-tool' else 'work/final/assembly.final.fasta')
    r = ask(workspace, 'where are the samples with HybAs final assemblies?')['text']
    assert '3 isolates' in r and 'manual-copy' in r and dest in r and seq_path in r and 'wrong-tool' not in r


def test_missing_and_unavailable_paths_remain_distinct(workspace, tmp_path):
    root = register(workspace, tmp_path, 'empty')
    r = ask(workspace, 'list samples with HybAs results')['text']
    assert 'no matching HybAs results' in r and 'fully check' not in r
    root.rmdir()
    r = ask(workspace, 'list samples with HybAs results')['text']
    assert 'couldn’t fully check 1 location' in r
    root.mkdir()
    report = write(tmp_path / 'unrelated' / 'report.html')
    (root / 'reports/hybas').mkdir(parents=True)
    (root / 'reports/hybas/report.html').symlink_to(report)
    r = ask(workspace, 'list samples with HybAs results')['text']
    assert 'couldn’t fully check' in r and 'no matching' in r


def test_inventory_cost_skips_repeated_missing_directories_and_file_payloads(workspace, tmp_path, monkeypatch):
    calls = []
    original = results.file_info
    def inspect(path, limit):
        calls.append(path)
        return original(path, limit)
    monkeypatch.setattr(results, 'file_info', inspect)
    monkeypatch.setattr(results, 'read_file', lambda *args: pytest.fail('Assembly contents must not be loaded'))
    for i in range(25):
        register(workspace, tmp_path, f'empty-{i}')
    sid = 'large-final'
    root = register(workspace, tmp_path, sid)
    path = root / 'work/final/assembly.final.fasta'
    path.parent.mkdir(parents=True)
    with path.open('wb') as f:
        f.truncate(results.REPORT_LIMIT + 1)
    workspace.put('runs', 'duplicate', {'id': 'duplicate', 'output': str(root), 'sample': {'id': sid}, 'tool': 'hybas'})
    r = ask(workspace, 'list samples with HybAs results')['text']
    assert '1 isolate' in r and r.count(sid) == 1 and calls == [path]


def test_unavailable_filter_and_non_lookup_do_not_return_unfiltered_results(workspace, tmp_path):
    root = register(workspace, tmp_path, 'exists')
    write(root / 'reports/hybas/results.json')
    r = ask(workspace, 'which samples have no HybAs results?')['text']
    assert 'Which list' in r and 'exists' not in r
    assert not lucy_results.is_request('show me how to create a BaSIS draft from the sample with HybAs results')
