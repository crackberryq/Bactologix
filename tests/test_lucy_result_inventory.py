from zipfile import ZipFile

from bactologix.lucy_result_inventory import lookup
from test_lucy_results import register, run, write
from test_native import workspace


def test_inventory_separates_registered_reports_data_and_assemblies(workspace, tmp_path):
    _, basis = run(workspace, tmp_path, 'A', tool='basis')
    write(basis / 'safety/evidence.json')
    _, gene = run(workspace, tmp_path, 'B', tool='micpscope')
    write(gene / 'micpscope/report.html')
    _, checked = run(workspace, tmp_path, 'C', completed=True)
    write(checked / 'work/final/assembly.final.fasta', '')
    manual = write(tmp_path / 'D-report.html')
    workspace.put('reports', 'manual', {'name': 'Imported page', 'run': 'External report',
                                        'sample': 'User-selected', 'path': str(manual)})
    folder = register(workspace, tmp_path, 'D')
    final = write(folder / 'work/assembly.final.fasta')
    unrelated = write(folder / 'reports/multiqc/multiqc_report.html')
    write(folder / 'raw/input.fasta')
    assert '4 saved results' in lookup(workspace, kind='results')
    reports = lookup(workspace, kind='reports', show_paths=True)
    assert '2 saved reports' in reports and str(manual) in reports and str(gene) in reports
    assert str(unrelated) not in reports and 'run-C' not in reports
    assert 'no saved reports for D' in lookup(workspace, kind='reports', sample='D')
    assert str(final) in lookup(workspace, kind='assemblies', sample='D', show_paths=True)
    assert 'no saved final assemblies for C' in lookup(workspace, kind='assemblies', sample='C')
    assert 'no saved reports for A' in lookup(workspace, kind='reports', sample='A')
    narrowed = lookup(workspace, kind='results', tool='micpscope')
    assert 'GeneScope report' in narrowed and 'Imported page' not in narrowed and 'BaSIS' not in narrowed
    assert not workspace.jobs()


def test_owned_followup_registered_folder_and_report_only_edition(workspace, tmp_path):
    parent, folder = run(workspace, tmp_path, 'A', tool='basis')
    deep = write(folder / 'safety/deepsafe-report/evidence.json')
    write(folder / 'safety/report.html')
    child = {**workspace.get('runs', parent), 'id': 'child', 'parent': parent, 'run_type': 'followup'}
    workspace.put('runs', 'child', child)
    workspace.put('followup_output_owner', parent, 'child')
    workspace.put('samples', 'A', {'id': 'A', 'path': str(folder)})
    assert str(deep) not in lookup(workspace, kind='results', run_id=parent, show_paths=True)
    assert str(deep) in lookup(workspace, kind='results', run_id='child', show_paths=True)
    inventory = lookup(workspace, kind='results', sample='A', show_paths=True)
    assert inventory.count(str(deep)) == 1 and '2 saved results' in inventory
    edition = write(workspace.home / 'report-refreshes/job-1/edition/report.html')
    for rid, producing_job in [('valid', 'job-1'), ('invalid', '..')]:
        workspace.put('reports', rid, {'run': 'child', 'refresh': True, 'path': str(edition),
                                       'name': rid, 'producing_job': producing_job})
    scoped = lookup(workspace, kind='reports', run_id='child')
    assert '1 saved report' in scoped and 'valid' in scoped and 'invalid' not in scoped


def test_zip_member_scope_deduplication_and_missing_sources(workspace, tmp_path):
    rid, root = run(workspace, tmp_path, 'A')
    final = 'work/final/assembly.final.fasta'
    page = 'reports/hybas/report.html'
    path = tmp_path / 'sequence.zip'
    with ZipFile(path, 'w') as archive:
        archive.writestr('hybas/' + final, 'present')
        archive.writestr('basis/safety/report.html', 'other stage')
        archive.writestr('hybas/' + page, '')
    workspace.put('sequences', 'seq', {'rows': [{'runs': [rid], 'delivery': str(path)}]})
    assert 'no saved reports' in lookup(workspace, kind='reports')
    ready = lookup(workspace, kind='assemblies', show_paths=True)
    assert '1 saved final assembly' in ready and str(path) in ready and 'hybas/' + final in ready
    write(root / final)
    assert '1 saved final assembly' in lookup(workspace, kind='assemblies', show_paths=True)
    path.write_bytes(b'damaged')
    (root / final).unlink()
    missing = lookup(workspace, kind='results', sample='A')
    assert 'no saved results' in missing and 'fully check' in missing


def test_read_only_recognizes_registered_pipeline_locations_and_bounded_manual_copy(workspace, tmp_path):
    root = register(workspace, tmp_path, 'A')
    write(root / 'micpscope/results.json')
    folder = root / 'Bactologix Results'
    folder.mkdir()
    name = 'A-basis-run-0123456789ab-123456789abc.zip'
    with ZipFile(folder / name, 'w') as archive:
        archive.writestr('safety/report.html', 'present')
    assert 'GeneScope results' in lookup(workspace, kind='results', sample='A')
    assert name in lookup(workspace, kind='reports', tool='basis', show_paths=True)
    assert 'no saved final assemblies' in lookup(workspace, kind='assemblies')


def test_distinct_isolates_come_from_runs_or_registered_folders(workspace, tmp_path):
    _, folder = run(workspace, tmp_path, 'A')
    write(folder / 'reports/hybas/report.html')
    write(folder / 'reports/aware/report.html')
    # Another run for the same isolate is a second source, not another isolate.
    rid, other = run(workspace, tmp_path, 'another-run', tool='basis')
    workspace.put('runs', rid, {**workspace.get('runs', rid), 'sample': {'id': 'A'}})
    write(other / 'safety/report.html')
    b = register(workspace, tmp_path, 'B')
    page = write(b / 'micpscope/report.html')
    workspace.put('reports', 'manual', {'sample': 'User-selected', 'run': 'External report',
                                        'path': str(page), 'name': 'Manual copy'})
    smoke = write(tmp_path / 'test.html')
    workspace.put('smoke', 'test', {'id': 'test', 'report': str(smoke)})
    assert lookup(workspace, kind='reports', by_sample=True).splitlines() == [
        '2 isolates have saved reports.', 'A', 'B']
    assert lookup(workspace, kind='results', by_sample=True, tool='basis').splitlines() == [
        '1 isolate has saved results for BaSIS.', 'A']
    paths = lookup(workspace, kind='reports', by_sample=True, show_paths=True)
    assert str(page) in paths and 'Manual copy' not in paths and 'Software smoke test' not in paths
    assert 'no isolates with saved final assemblies' in lookup(workspace, kind='assemblies', by_sample=True)
