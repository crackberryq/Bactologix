import hashlib
import json

import pytest

from bactologix import basis_deep_inventory as inventory
from bactologix.store import Store
from bactologix.ui_backend import dispatch


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def registry(name, refs=4):
    return {'registry_id': name, 'schema_version': 1, 'panels': [
        {'panel_id': name, 'display_name': name, 'groups': [{'group_id': 'A'}, {'group_id': 'B'}],
         'references': [{} for _ in range(refs)]}]}


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / 'workspace')
    src = tmp_path / 'installed'
    base = src / inventory.RESOURCE_PATH
    panel = base / 'comparators/reviewed-v1'
    (panel / 'profiles').mkdir(parents=True)
    (panel / 'profiles/study.yaml').touch()
    (panel / 'references.tsv').write_text('reference_id\tfamily\none\talpha\ntwo\talpha\n')
    put(panel / 'coverage.json', [{'profile_id': 'alpha', 'reference_count': 2, 'tree_ready': False}])
    put(base / 'motifs/rules-v1.json', {'registry_id': 'motifs', 'rules': [{'rule_id': 'example'}]})
    put(base / 'placement/registry-v2.json', registry('Prepared example', 5))
    put(base / 'placement/registry-v1.json', registry('Fallback example', 3))
    (base.parent / 'bootstrap_deep.py').write_text('joinpath("resources", "placement", "registry-v2.json")')
    store.put('installs', 'b', {'id': 'b', 'tool': 'basis', 'source': str(src),
                                'version': {'ref': 'dev-1', 'commit': 'a' * 40}})
    store.put('settings', 'active-basis', 'b')
    return store


def rows(view):
    return {row['label']: row for row in view['rows']}


def test_installed_and_bare_fallback_have_different_scope(store, monkeypatch):
    monkeypatch.setattr('bactologix.basis_catalog_extension.supports_starter', lambda *args: True)
    view = dispatch(store, 'basis_deep_inventory', {'catalog_id': 'bundled'})['inventory']
    assert view['extendable'] and view['version'].startswith('BaSIS dev-1')
    assert rows(view)['Protein reference records']['count'] == 2
    assert rows(view)['Family profile files']['items'] == ['study']
    assert '0 of 1' in rows(view)['Seed family coverage']['detail']
    assert rows(view)['Family placement panels']['items'][0].startswith('Prepared example · 5 references')
    assert rows(view)['Motif rules']['items'] == ['example']
    view = inventory.inspect_inventory(store, deep={'family_placement': False}, scope='followup')
    assert rows(view)['Family placement panels']['items'][0].startswith('Fallback example · 3 references')
    assert rows(view)['Family profile files']['count'] is None
    assert any('placement is off' in note for note in view['notes'])


def test_prepared_counts_and_explicit_resource_precedence(tmp_path, store):
    table = tmp_path / 'prepared.tsv'
    table.write_text('reference_id\none\n')
    old = put(tmp_path / 'old.json', registry('Old panel'))
    new = put(tmp_path / 'selected.json', registry('Selected panel'))
    profiles = tmp_path / 'seed/profiles'
    profiles.mkdir(parents=True)
    put(profiles.parent / 'coverage.json', [dict(profile_id='alpha', reference_count=2, tree_ready=False)])
    receipt = put(store.home / 'resources/basis/deep_catalogue/provenance.json', {
        'schema': 'basis-snakemake-resource-v1', 'resource': 'deep_catalogue', 'status': 'completed',
        'result': {'deep_updates': {'reference_metadata': str(table), 'placement_registry': str(old),
                                    'profiles_dir': str(profiles)},
                   'provenance': {'reference_count': 15000, 'source_files': [{'source': 'Study archive'}],
                                  'reviewed_seed_count': 0, 'available_bundled_seed_count': 33,
                                  'external_catalogue_preserved': True}}})
    view = inventory.inspect_inventory(store, deep={'placement_registry': str(new)})
    assert any(str(receipt) in note for note in view['notes'])
    assert rows(view)['Protein reference records']['count'] == 15000
    assert rows(view)['Protein reference records']['items'] == ['Study archive']
    assert rows(view)['Bundled seeds incorporated']['count'] == 0
    assert 'researcher-supplied reference catalog' in rows(view)['Seed family coverage']['detail']
    assert rows(view)['Family placement panels']['items'][0].startswith('Selected panel')
    other = tmp_path / 'other.tsv'
    other.write_text('reference_id\ndraft1\ndraft2\n')
    view = inventory.inspect_inventory(store, deep={'reference_metadata': str(other)})
    assert rows(view)['Protein reference records']['count'] == 2
    assert 'Bundled seeds incorporated' not in rows(view)


def test_family_coverage_uses_only_labels_declared_by_the_selected_registry(tmp_path, store):
    profile_dir = tmp_path / 'seed/profiles'
    profile_dir.mkdir(parents=True)
    put(profile_dir.parent / 'coverage.json', [
        dict(profile_id='Family A', reference_count=3, tree_ready=False, missing_comparison_groups=['A', 'B']),
        dict(profile_id='Family AB', reference_count=0, tree_ready=True, missing_comparison_groups=[]),
        dict(profile_id='Family B', reference_count=4, tree_ready=False),
    ])
    first = registry('First')['panels'][0]
    first.update(candidate_aliases=[' family   A '], validation_status='reviewed', calibration_status='pending')
    second = registry('Second')['panels'][0]
    second.update(candidate_aliases=['family a', 'FAMILY B'])
    panel_doc = {'panels': [first, second]}
    panel_path = put(tmp_path / 'selected.json', panel_doc)
    selection = {'profiles_dir': str(profile_dir), 'placement_registry': str(panel_path), 'family_placement': False}
    view = inventory.inspect_inventory(store, deep=selection, scope='followup')
    row = rows(view)['Seed family coverage']
    assert row['placement_counts'] == dict(declared=2, unmatched=1, unknown=0)
    assert '7 seed comparator references' in row['detail']
    assert any('placement is off' in note for note in view['notes'])
    a, ab, b = row['families']
    assert [entry['comparator_gap_count'] for entry in (a, ab, b)] == [2, 0, None]
    assert a['placement_panels'] == ['First', 'Second']
    assert a['panel_statuses'] == [
        dict(panel_id='First', display_name='First', validation_status='reviewed', calibration_status='pending'),
        dict(panel_id='Second', display_name='Second', validation_status='unknown', calibration_status='unknown'),
    ]
    assert a['comparator_reference_count'] == 3 and a['seed_tree_ready'] is False
    assert ab['placement_status'] == 'unmatched' and not ab['placement_panels']
    assert b['placement_panels'] == ['Second']
    # An incomplete panel can make an unseen label indeterminate while preserving known declarations.
    panel_doc['panels'].append(registry('Legacy')['panels'][0])
    put(panel_path, panel_doc)
    row = rows(inventory.inspect_inventory(store, deep=selection))['Seed family coverage']
    assert row['placement_counts'] == dict(declared=2, unmatched=0, unknown=1)
    panel_path.unlink()
    row = rows(inventory.inspect_inventory(store, deep=selection))['Seed family coverage']
    assert row['placement_counts'] == dict(declared=0, unmatched=0, unknown=3)
    put(panel_path, {'panels': []})
    row = rows(inventory.inspect_inventory(store, deep=selection))['Seed family coverage']
    assert row['placement_counts'] == dict(declared=0, unmatched=3, unknown=0)


def test_exportable_family_inventory_keeps_all_rows_and_handles_unavailable_metadata(tmp_path, store, monkeypatch):
    monkeypatch.setattr(inventory, 'DISPLAY_LIMIT', 1)
    profile_dir = tmp_path / 'catalog/profiles'
    profile_dir.mkdir(parents=True)
    selection = {'profiles_dir': str(profile_dir)}
    missing = rows(inventory.inspect_inventory(store, deep=selection))['Seed family coverage']
    assert missing['status'] == 'Unavailable' and 'families' not in missing
    groups = [dict(profile_id=str(i), reference_count=i, tree_ready=False) for i in range(3)]
    put(profile_dir.parent / 'coverage.json', groups)
    preview = rows(inventory.inspect_inventory(store, deep=selection))['Seed family coverage']
    assert len(preview['items']) == 1
    assert len(preview['families']) == 3 and preview['placement_counts']['unknown'] == 3
    put(profile_dir.parent / 'coverage.json', groups + groups)
    duplicate = rows(inventory.inspect_inventory(store, deep=selection))['Seed family coverage']
    assert duplicate['status'] == 'Unavailable' and duplicate['count'] is None


def test_historical_defaults_broken_inputs_and_legacy_boolean(tmp_path, store):
    reg = put(tmp_path / 'new.json', registry('Future'))
    store.put('configs', 'basis', json.dumps({'deep': {'placement_registry': str(reg)}}))
    assert rows(inventory.inspect_inventory(store))['Family placement panels']['items'][0].startswith('Future')
    assert rows(inventory.inspect_inventory(store, deep={}))['Family placement panels']['items'][0].startswith('Prepared')
    store.put('configs', 'basis', 'deep: false')
    assert 'DeepSafe is off' in ' '.join(inventory.inspect_inventory(store)['notes'])
    big = tmp_path / 'large.tsv'
    with big.open('wb') as stream:
        stream.truncate(inventory.LIMIT + 1)
    view = inventory.inspect_inventory(store, deep={'reference_metadata': str(big), 'placement_registry': str(tmp_path / 'missing')})
    for label in ('Family placement panels', 'Protein reference records'):
        assert rows(view)[label]['status'] == 'Unavailable'
        assert rows(view)[label]['count'] is None
    store.put('settings', 'active-basis', 'none')
    assert not inventory.inspect_inventory(store, catalog_id='bundled')['extendable']


def test_built_catalog_uses_hash_bound_members(tmp_path, store):
    root = store.home / 'resources/basis-catalogs/job-x'
    reg = put(root / 'files/ref-example.json', registry('Saved panel'))
    manifest = put(root / 'catalog.json', {
        'schema': 'basis-reference-catalog-v1', 'name': 'Research archive', 'version': '2',
        'records': [{'id': 'example', 'kind': 'placement_registry', 'status': 'approved',
                     'path': 'files/ref-example.json', 'reviewer': 'Researcher',
                     'sha256': hashlib.sha256(reg.read_bytes()).hexdigest()},
                    {'id': 'paper', 'kind': 'reference', 'status': 'pending'}]})
    store.put('basis_catalog_results', 'job-x', {'action': 'build', 'output': str(root),
              'placement_registry': str(reg), 'catalog_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()})
    view = inventory.inspect_inventory(store, catalog_id='job-x')
    assert view['title'] == 'Research archive' and view['version'] == '2'
    assert 'Researcher' in rows(view)['Approved records']['items'][0]
    assert rows(view)['Pending records']['count'] == 1
    assert 'Seed family coverage' not in rows(view)
    reg.write_bytes(b'{}')
    with pytest.raises(ValueError, match='registry differs'):
        inventory.inspect_inventory(store, catalog_id='job-x')
    manifest.write_bytes(b'{}')
    with pytest.raises(ValueError, match='manifest differs'):
        inventory.package_manifest(store, 'job-x')
    with pytest.raises(ValueError):
        inventory.package_manifest(store, '../job-x')


def test_prepared_extension_requires_exact_workspace_receipt_and_registry(tmp_path, store):
    reg = put(tmp_path / 'reviewed.json', registry('Study'))
    digest = hashlib.sha256(reg.read_bytes()).hexdigest()
    doc = {'schema': 'basis-snakemake-resource-v1', 'status': 'completed', 'provider': 'deep_catalogue',
           'resource': 'deep_catalogue', 'artifacts': {str(reg): {'bytes': reg.stat().st_size, 'sha256': digest}},
           'result': {'deep_updates': {'placement_registry': str(reg)}}}
    receipt = put(store.home / 'resources/basis/deep_catalogue/provenance.json', doc)
    view = inventory.inspect_inventory(store)
    assert view['extension_id'] == 'workspace'
    assert view['base_identity'] == hashlib.sha256(receipt.read_bytes()).hexdigest()
    assert inventory.workspace_extension_source(store)['registry_sha256'] == digest
    assert not inventory.inspect_inventory(store, deep={})['extendable']
    reg.write_bytes(b'{}')
    assert not inventory.inspect_inventory(store)['extendable']
    assert inventory.workspace_extension_source(store) is None
