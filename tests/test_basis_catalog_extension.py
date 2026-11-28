import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bactologix import basis_catalog_builder as builder
from bactologix import basis_catalog_extension as extension
from bactologix.store import Store


class CatalogExtensionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = Store(self.tmp / 'workspace')
        self.store.channel = 'dev'
        self.root = self.store.home / 'resources/basis-catalogs/job-1'
        (self.root / 'files').mkdir(parents=True)
        self.original = self.root / 'files/ref-notes.txt'
        self.original.write_text('Reviewed notes.')
        self.saved = {'schema': 'basis-reference-catalog-v1', 'name': 'Lab collection', 'version': '1',
                      'records': [{'id': 'notes', 'kind': 'reference', 'status': 'approved',
                                   'path': 'files/ref-notes.txt', 'sha256': hashlib.sha256(self.original.read_bytes()).hexdigest()},
                                  {'id': 'old', 'kind': 'reference', 'status': 'excluded', 'notes': 'Historical decision.'}]}
        self.save_base()
        self.source = self.tmp / 'additions.json'
        self.additions = {'schema': extension.SPEC, 'name': 'Local records', 'version': '1',
                          'records': [{'id': 'calibration', 'kind': 'reference', 'status': 'pending', 'path': 'notes.txt'}]}
        self.source.write_text(json.dumps(self.additions))
        installation = patch.object(builder, '_installation', return_value={'id': 'b', 'version': {'commit': 'a' * 40}})
        installation.start()
        self.addCleanup(installation.stop)

    def save_base(self):
        data = json.dumps(self.saved).encode()
        (self.root / 'catalog.json').write_bytes(data)
        self.store.put(builder.RESULTS, 'job-1', {'action': 'build', 'output': str(self.root),
                       'catalog_sha256': hashlib.sha256(data).hexdigest()})

    def create(self, **kwargs):
        args = dict(build_id='job-1', version='2', additions=str(self.source))
        return Path(extension.create(self.store, **{**args, **kwargs}))

    def test_fork_preserves_source_records_version_and_relative_additions(self):
        result = self.create()
        self.assertEqual(result, self.create())
        manifest = json.loads(result.read_text())
        self.assertEqual(manifest['version'], '2')
        self.assertEqual(manifest['records'], [
            {**self.saved['records'][0], 'path': str(self.original)}, self.saved['records'][1],
            {**self.additions['records'][0], 'path': str(self.tmp / 'notes.txt')}])
        self.assertEqual(json.loads((self.root / 'catalog.json').read_text()), self.saved)
        payload = builder.request(self.store, 'build', str(result))
        extension.bind_parent(self.store, payload)
        self.assertEqual(payload['parent_catalog']['id'], 'job-1')
        with self.assertRaisesRegex(ValueError, 'changed'):
            extension.bind_parent(self.store, {**payload, 'spec_sha256': '0' * 64})

    def test_imports_pending_native_citation_with_empty_path(self):
        additions = dict(self.additions, records=[{
            'id': 'study-note', 'kind': 'reference', 'status': 'pending', 'citation': 'Study notes', 'path': '',
        }])
        spec = json.loads(self.create(additions=additions).read_text())
        self.assertEqual(spec['records'][-1]['citation'], 'Study notes')
        self.assertNotIn('path', spec['records'][-1])

    def test_extension_records_items_without_attesting_and_keeps_draft_if_index_unavailable(self):
        from bactologix import basis_item_reviews
        draft = self.create()
        page = basis_item_reviews.page(self.store)
        self.assertEqual(page['total'], len(json.loads(draft.read_text())['records']))
        self.assertEqual({i['review_status'] for i in page['items']}, {'Unreviewed'})
        with patch.object(basis_item_reviews, 'collect', side_effect=ValueError('unreadable optional metadata')):
            other = self.create(version='3')
        self.assertTrue(other.is_file())
        self.assertIn('unreadable optional metadata', self.store.get(extension.DRAFTS, other.stem)['review_intake_error'])

    def test_rejects_ambiguous_parent_records_and_modified_package(self):
        with self.assertRaisesRegex(ValueError, 'different version'):
            self.create(version='1')
        self.additions['records'][0]['id'] = 'NOTES'
        self.source.write_text(json.dumps(self.additions))
        with self.assertRaisesRegex(ValueError, 'Duplicate record ID'):
            self.create()
        (self.root / 'catalog.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'differs'):
            self.create()

    def test_second_approved_registry_requires_separate_purposeful_selection(self):
        self.saved['records'][0]['kind'] = 'placement_registry'
        self.save_base()
        self.additions['records'][0].update(kind='placement_registry', status='approved')
        self.source.write_text(json.dumps(self.additions))
        with self.assertRaisesRegex(ValueError, 'one approved placement registry'):
            self.create()

        self.additions['records'][0]['sha256'] = 'a' * 64
        self.source.write_text(json.dumps(self.additions))
        result = self.create(replace_registry=True)
        records = json.loads(result.read_text())['records']
        self.assertEqual([records[i]['kind'] for i in (0, 2)], ['reference', 'placement_registry'])
        self.assertEqual(records[0]['sha256'], self.saved['records'][0]['sha256'])
        self.assertEqual(json.loads((self.root / 'catalog.json').read_text())['records'][0]['kind'], 'placement_registry')
        payload = builder.request(self.store, 'check', str(result))
        extension.bind_parent(self.store, payload)
        self.assertEqual(payload['parent_catalog']['registry_change']['selected']['sha256'], 'a' * 64)

    def test_extension_from_a_workspace_receipt_pins_both_files_and_retains_terms(self):
        registry = self.tmp / 'placement.json'
        registry.write_text('{}')
        receipt = self.tmp / 'receipt.json'
        receipt.write_text('{"status":"completed"}')
        sha = lambda file: hashlib.sha256(file.read_bytes()).hexdigest()
        base = {'receipt': receipt, 'registry': registry, 'version': 'local-base', 'receipt_sha256': sha(receipt),
                'registry_sha256': sha(registry)}
        with patch.object(extension, 'workspace_extension_source', return_value=base):
            data = dict(build_id='workspace', reviewer='Lab curator', license_terms='Local lab terms',
                        base_identity=base['receipt_sha256'])
            path = self.create(**data)
            records = json.loads(path.read_text())['records']
            self.assertEqual([r['path'] for r in records[:2]], [str(registry), str(receipt)])
            self.assertEqual(records[0]['license'], 'Local lab terms')
            with self.assertRaisesRegex(ValueError, 'Inspect the current bundle'):
                self.create(**{**data, 'base_identity': '0' * 64})
            registry.write_text('changed')
            with self.assertRaisesRegex(ValueError, 'source file has changed'):
                self.create(**data)

    def test_uploaded_records_need_an_absolute_path_but_pending_citation_needs_none(self):
        with self.assertRaisesRegex(ValueError, 'absolute file paths'):
            self.create(additions=self.additions)
        row = self.additions['records'][0]
        row['path'] = str(self.tmp / 'notes.txt')
        self.assertEqual(json.loads(self.create(additions=self.additions).read_text())['records'][-1], row)
        del row['path']
        row['citation'] = 'Field notes'
        self.assertEqual(json.loads(self.create(additions=self.additions).read_text())['records'][-1], row)

    def test_missing_review_and_repeated_json_fields_do_not_create_a_draft(self):
        with self.assertRaisesRegex(ValueError, 'person reviewing'):
            self.create(build_id='bundled')
        self.source.write_text('{"schema": "a", "schema": "b"}')
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON field'):
            self.create()
        self.assertFalse(self.store.all(extension.DRAFTS))
