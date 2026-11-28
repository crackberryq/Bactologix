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
    receipt = put(store.home / 'resources/basis/deep_catalogue/provenance.json', {
        'schema': 'basis-snakemake-resource-v1', 'resource': 'deep_catalogue', 'status': 'completed',
        'result': {'deep_updates': {'reference_metadata': str(table), 'placement_registry': str(old)},
                   'provenance': {'reference_count': 15000, 'source_files': [{'source': 'Study archive'}],
                                  'reviewed_seed_count': 0, 'available_bundled_seed_count': 33,
                                  'external_catalogue_preserved': True}}})
    view = inventory.inspect_inventory(store, deep={'placement_registry': str(new)})
    assert any(str(receipt) in note for note in view['notes'])
    assert rows(view)['Protein reference records']['count'] == 15000
    assert rows(view)['Protein reference records']['items'] == ['Study archive']
    assert rows(view)['Bundled seeds incorporated']['count'] == 0
    assert rows(view)['Family placement panels']['items'][0].startswith('Selected panel')
    other = tmp_path / 'other.tsv'
    other.write_text('reference_id\ndraft1\ndraft2\n')
    view = inventory.inspect_inventory(store, deep={'reference_metadata': str(other)})
    assert rows(view)['Protein reference records']['count'] == 2
    assert 'Bundled seeds incorporated' not in rows(view)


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
