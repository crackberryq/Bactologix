"""DeepSafe inventory, versioned extension and preserved draft navigation."""
import csv
import os

import pytest

from bactologix import run_config
from bactologix.store import Store
from test_browser import render_component

pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance job to run Chromium')


def test_inspect_and_extend_from_basis_setup(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    store = Store(tmp_path / 'workspace')
    store.channel = 'dev'
    source = store.home / 'source'
    (source / 'scripts').mkdir(parents=True)
    (source / 'scripts/reference_catalog.py').touch()
    item = {'id': 'basis-fixture', 'source': str(source), 'controller': str(source),
            'ready': True, 'tool': 'basis', 'version': {'commit': 'a' * 40, 'ref': 'Reviewed fixture'}}
    store.put('installs', item['id'], item)
    store.put('settings', 'active-basis', item['id'])
    store.put('samples', 'one', {'id': 'one', 'path': str(tmp_path), 'mode': 'assembly'})
    config = 'deep:\n  enabled: false\n  placement_registry: /local/selected.json\n'
    store.put('configs', 'basis', config)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.route('http://workspace.test/**', lambda r: r.fulfill(body='<html><body></body></html>'))
        page.goto('http://workspace.test/')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        render_component(page, store)

        def respond(kind, **result):
            event = page.evaluate('window.acceptanceEvents.at(-1).value')
            assert event['kind'] == kind
            page.evaluate('r => window.acceptanceRender(r)', {
                'id': event['id'], 'ok': True, 'keep_modal': True, **result})
            return event['payload']

        def inventory(source_name, parent=''):
            return {'title': 'DeepSafe reference inventory', 'source': source_name,
                    'version': 'Fixture 1', 'extendable': bool(parent), 'extension_id': parent,
                    'rows': [{'label': 'Family placement panels', 'count': 1, 'status': 'Recorded',
                              'items': ['Control panel · 2 references · 1 group'],
                              'detail': 'Recorded panel metadata'}], 'notes': []}

        page.get_by_role('link', name='Runs', exact=True).click()
        page.get_by_role('button', name='Create run drafts', exact=True).first.click()
        page.locator('[data-action="run-purpose"][data-id="basis"]').click()
        page.get_by_role('button', name='Continue to inputs', exact=True).click()
        respond('run_config_editor', run_config=run_config.editor('basis', config), run_config_view='samples')
        page.locator('[data-sample="one"]').check()
        page.get_by_role('button', name='Continue to settings', exact=True).click()
        page.get_by_role('button', name='DeepSafe', exact=True).click()
        families = [
            {'profile_id': '=SAMPLE()', 'comparator_reference_count': 3, 'comparator_gap_count': 2, 'seed_tree_ready': False,
             'placement_status': 'declared', 'placement_panels': ['Example'], 'panel_statuses': [
                 {'panel_id': 'p1', 'display_name': 'Example', 'validation_status': 'in_review',
                  'calibration_status': 'pending'}]},
            {'profile_id': 'control-B', 'comparator_reference_count': 0, 'comparator_gap_count': 0, 'seed_tree_ready': True,
             'placement_status': 'unmatched', 'placement_panels': []},
            {'profile_id': 'control-C', 'comparator_reference_count': 1, 'seed_tree_ready': None,
             'placement_status': 'unknown', 'placement_panels': []}]
        draft_inventory = inventory('Configured draft resources')
        draft_inventory['rows'].append({
            'label': 'Seed family coverage', 'families': families, 'status': 'Recorded', 'count': 3,
            'detail': 'Fixture coverage', 'placement_counts': {'declared': 1, 'unmatched': 1, 'unknown': 1}})
        inspected = respond('basis_deep_inventory', inventory=draft_inventory)
        assert inspected['installation'] == item['id']
        assert inspected['deep']['placement_registry'] == '/local/selected.json'
        panel = page.get_by_role('region', name='Reference coverage')
        expect(panel.get_by_text('Control panel · 2 references · 1 group')).to_be_visible()
        panel.get_by_text('View coverage by family (3)').click()
        table = panel.get_by_role('table', name='Coverage by family')
        expect(table.get_by_role('rowheader', name='=SAMPLE()')).to_be_visible()
        expect(table.get_by_text('Missing comparison groups · 2', exact=True)).to_be_visible()
        expect(table.get_by_text('Missing comparison groups · Unknown', exact=True)).to_be_visible()
        expect(table.get_by_text('Validation · in review', exact=False)).to_be_visible()
        expect(table.get_by_text('No exact label match')).to_be_visible()
        expect(table.locator('tbody tr').last.locator('td').last).to_contain_text('Unknown')
        page.set_viewport_size({'width': 390, 'height': 844})
        assert table.evaluate('t => t.scrollWidth <= t.parentElement.clientWidth + 1')
        page.set_viewport_size({'width': 1440, 'height': 1000})
        with page.expect_download() as exporting:
            panel.get_by_role('button', name='Download coverage TSV').click()
        exported = exporting.value
        assert exported.suggested_filename == 'deepsafe-family-coverage.tsv'
        path = tmp_path / 'coverage.tsv'
        exported.save_as(path)
        with path.open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream, delimiter='\t'))
        assert rows[0]['Family'] == "'=SAMPLE()"
        assert rows[0]['Panel ID'] == 'p1' and rows[0]['Validation'] == 'in_review'
        assert rows[1]['Comparator references'] == '0' and rows[2]['Seed tree'] == 'Unknown'
        assert [r['Missing comparison groups'] for r in rows] == ['2', '0', 'Unknown']
        assert len(rows) == len(families)

        page.get_by_role('button', name='Manage DeepSafe references').click()
        older = inventory('Workspace resources')
        older['rows'].append({'label': 'Seed family coverage', 'status': 'Recorded', 'count': 1,
                              'items': ['Legacy profile entry'], 'detail': 'Saved summary'})
        respond('basis_deep_inventory', inventory=older)
        expect(panel.get_by_text('Per-family placement coverage is unavailable in this inventory.')).to_be_visible()
        expect(panel.get_by_role('button', name='Download coverage TSV')).to_have_count(0)
        footer = page.locator('.database-footer')
        expect(footer).to_have_css('position', 'static')
        location = page.get_by_label('BaSIS deep reference bundle location')
        location.fill('/local/new-package')
        location.press('Tab')
        expect(footer).to_have_css('position', 'sticky')
        location.fill('')
        location.press('Tab')
        expect(footer).to_have_css('position', 'static')
        page.get_by_role('button', name='Explore release starter').click()
        inspected = respond('basis_deep_inventory', inventory=inventory('Installed BaSIS starter', 'bundled'))
        assert inspected['catalog_id'] == 'bundled'
        page.get_by_role('button', name='Extend this catalog').click()
        prepare = page.get_by_role('button', name='Prepare combined manifest')
        expect(prepare).to_be_disabled()
        page.get_by_label('New catalog version').fill('2.0.0')
        page.get_by_label('Add records from').select_option('citation')
        page.get_by_label('Reference ID').fill('control-notes')
        page.get_by_label('Citation', exact=True).fill('Calibration study')
        page.get_by_label('Reviewed by').fill('Test curator')
        expect(prepare).to_be_enabled()
        prepare.click()
        extension = respond('basis_catalog_extension', basis_extension_spec='/local/combined.json')
        assert extension['reviewer'] == 'Test curator'
        assert extension['additions']['records'] == [
            {'id': 'control-notes', 'kind': 'reference', 'status': 'pending', 'citation': 'Calibration study'}]
        assert extension['replace_registry'] is False
        expect(page.get_by_label('Reference catalog JSON path')).to_have_value('/local/combined.json')
        expect(page.get_by_role('button', name='Build catalog', exact=True)).to_be_visible()
        page.get_by_role('button', name='Resume editing', exact=True).click()
        respond('basis_deep_inventory', inventory=inventory('Configured draft resources'))
        expect(page.get_by_text('Configured draft resources', exact=False).first).to_be_visible()
        assert not errors
        browser.close()
