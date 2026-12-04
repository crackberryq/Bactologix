import json
import sys

from bactologix import cli, lucy_catalog as catalogue
from bactologix.lucy_control_planner import _shortlist


def test_native_catalogue_covers_every_source_entry_and_reports_evidence():
    exported = catalogue.export()
    native = exported['native_catalogue']
    inventory = exported['native_inventory']
    expected = {prefix + ':' + (row.get('id') or row['prefix'])
                for group, (prefix, _) in catalogue.GROUPS.items() for row in inventory[group]}
    assert native.keys() == expected
    assert sum(exported['coverage_summary']['native_entries_by_evidence'].values()) == len(expected)
    for identifier, row in native.items():
        assert row['id'] == identifier and row['coverage'] in catalogue.COVERAGE_LABELS
        assert row['sources'] and row['type'] in catalogue.GROUPS
        assert all(row[k] for k in ('intent', 'scope', 'eligibility', 'verification', 'effect', 'confirmation', 'target'))
        assert not catalogue.dispatchable(identifier, {'has_draft': True})
    assert native['backend:workflow']['coverage'] == 'internal_reference'
    assert native['backend:clone']['coverage'] == 'unavailable'
    assert native['field:sample-id']['field_types'] == ['text']
    assert 'backend:queue_control' in native['ui:hold-job']['related']


def test_browse_filters_follow_up_and_detail_preserve_active_work():
    context = {'sample': 'soil-1', 'run_id': 'run-10'}
    first = catalogue.chat('Show me the native controls in Storage', context)
    assert 'native controls in Storage' in first['text']
    assert first['context']['sample'] == context['sample'] and first['context']['run_id'] == context['run_id']
    ids = [line.split(' · ', 1)[0] for line in first['text'].splitlines() if line.startswith('ui:')]
    assert ids == catalogue.browse('ui_actions', 'Storage')[:len(ids)] and ids
    assert all('Storage' in catalogue.native_catalogue()[key]['domains'] for key in ids)
    details = catalogue.chat('Explain command ' + ids[0], first['context'])
    assert details['context'] == first['context']
    assert all(label in details['text'] for label in ('Available when', 'Target', 'Coverage', 'Check the result', 'Source'))
    pages = catalogue.chat('List backend commands', context)
    more = catalogue.chat('More entries', pages['context'])
    assert pages['context']['catalogue_page']['group'] == 'backend_commands'
    assert '9–16' in more['text'] and 'backend:' in more['text']
    assert 'controls' in catalogue.chat('Show catalogue coverage', context)['text'].lower()
    assert catalogue.chat('List controls on this screen', context) is None
    assert catalogue.chat('Run this draft', context) is None
    assert catalogue.chat('What settings do you recommend for this draft?', context) is None


def test_natural_lookup_by_label_and_live_model_hints():
    field = catalogue.chat('What does the Sample ID field do?', {})
    assert 'field:sample-id' in field['text']
    assert 'field:sample-id' in catalogue.chat('What can I enter for the Sample ID field?', {})['text']
    field_detail = catalogue.describe('field:sample-mode')
    assert 'Illumina only' in field_detail and 'Choices:' in field_detail
    assert 'Input draft_generation:' in catalogue.describe('backend:workflow')
    action = catalogue.chat('What does Hold job do?', {})
    assert 'ui:hold-job' in action['text']
    assert 'ui:download-comparison' in catalogue.chat('How do I export a comparison?', {})['text']
    assert catalogue.chat('Where can I deploy a moon rocket?', {}) is None
    assert 'backend:workflow' == catalogue.search('backend:workflow')[0]
    for key in ('field:sample-id', 'page:storage', 'dialog:sample', 'site:btn', 'backend:workflow',
                'family:go-', 'ui:hold-job', 'ui:go-somepage'):
        assert catalogue.native_hint(key)
    assert catalogue.native_hint('ui:unknown_action_zzzzz') is None
    controls = [{'id': 'c1', 'kind': 'nav', 'native_page': 'storage', 'label': 'Storage'},
                {'id': 'c2', 'kind': 'text', 'native_field': 'sample-id', 'label': 'Sample ID'},
                {'id': 'c3', 'kind': 'button', 'native_action': 'hold-job', 'label': 'Hold job'}]
    candidates, hints = _shortlist(controls, 'Where is the sample ID?', 4096)
    assert {actual['id'] for _, actual in candidates} == {'c1', 'c2', 'c3'}
    assert all(hints[record['hint']] for record, _ in candidates)


def test_installed_cli_supports_scoped_search_and_exports(monkeypatch, capsys):
    def run(*args):
        monkeypatch.setattr(sys, 'argv', ['bactologix-dev', 'catalogue', *args])
        cli.main()
        return capsys.readouterr().out
    assert 'ui:preview-cleanup' in run('--type', 'controls', '--area', 'storage')
    assert 'ui:hold-job' in run('--search', 'hold job', '--type', 'controls')
    assert 'Backend command' in run('--detail', 'backend:workflow')
    assert 'Internal backend reference' in run('--coverage')
    assert 'ui:hold-job' in json.loads(run('--json'))['native_catalogue']
