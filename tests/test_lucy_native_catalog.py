from copy import deepcopy
from functools import cache

from bactologix import lucy_catalog
from bactologix.lucy_native_catalog import PREFIXES, _GLOSSES, enrich_native


@cache
def native_entries():
    return enrich_native(lucy_catalog.inventory(), lucy_catalog.commands(), lucy_catalog.features())


def test_every_native_entry_has_actionable_lookup_metadata_and_evidence():
    inventory = lucy_catalog.inventory()
    entries = native_entries()
    identifiers = {p+':'+(r.get('id') or r['prefix']) for group,p in PREFIXES.items() for r in inventory[group]}
    assert entries.keys() == identifiers
    assert set(_GLOSSES) <= identifiers
    all_ids = identifiers | {r['id'] for r in [*lucy_catalog.commands(), *lucy_catalog.features()]}
    for key, item in entries.items():
        assert all(item[field] for field in ('title', 'intent', 'aliases', 'examples', 'domains', 'scope', 'target',
                                              'effect', 'effect_type', 'confirmation', 'eligibility', 'coverage', 'verification')), key
        assert set(item['related']) <= all_ids and key not in item['related']
        assert isinstance(item['parameters'], list)
    assert 'ui:delete' not in entries   # Lucy transport action, not a native workspace button
    assert not any(ref.startswith('backend:') for ref in lucy_catalog.ROUTES)
    assert len({e['coverage'] for e in entries.values()}) >= 8


def test_native_controls_explain_consequences_targets_and_live_confirmation():
    entries = native_entries()
    hold = entries['ui:hold-job']
    assert 'waiting job' in hold['intent'] and 'confirmation' in hold['confirmation']
    assert 'put this waiting job on hold' in hold['aliases']
    assert {'action','id','revision'} <= set(hold['parameters'])
    assert {'page:jobs','backend:queue_control'} <= set(hold['related'])
    # The dedicated conversation entry has its own confirmation. It does
    # not grant generic access to the underlying workspace button.
    assert hold['coverage'] == 'conversation_linked'
    assert 'hold_job' in hold['related']
    assert lucy_catalog.native_catalogue()['ui:hold-job']['native_access']['execution'] == 'manual_in_workspace'
    assert 'files and reports are preserved' in entries['ui:archive-run']['intent']
    assert 'hidden by display filters' in entries['ui:download-comparison']['intent']
    assert entries['ui:new-sample']['coverage'] == 'conversation_linked'
    assert {'add_samples','dialog:sample'} <= set(entries['ui:new-sample']['related'])
    assert entries['ui:clear-job-history']['effect_type'] == 'open_dialog'
    assert 'review' in entries['ui:clear-job-history']['confirmation']
    assert 'confirmation' in entries['ui:confirm-clear-job-history']['confirmation']


def test_native_field_types_options_and_review_are_observed_from_source():
    entries = native_entries()
    mode = entries['field:sample-mode']
    assert {'Hybrid','Illumina only','ONT only','select'} == set(mode['parameters'])
    assert 'dialog:sample' in mode['related']
    assert entries['field:sample-upload']['coverage'] == 'human_input'
    assert 'file picker' in entries['field:sample-upload']['confirmation']
    assert entries['field:cleanup-confirmation']['coverage'] == 'human_input'
    assert entries['field:lucy-message']['coverage'] == 'assistant_interface'


def test_backend_catalogue_distinguishes_unavailable_commands_and_possible_job_types():
    backend = {r['id']: r for r in lucy_catalog.inventory()['backend_commands']}
    entries = native_entries()
    assert entries['backend:clone']['coverage'] == 'unavailable'
    assert 'replaced' in entries['backend:clone']['intent']
    assert entries['backend:update_all']['coverage'] == 'unavailable'
    assert entries['backend:workflow']['coverage'] == 'internal_reference'
    assert entries['backend:workflow']['effect_type'] == 'job_request'
    assert backend['check_install']['job_types'] == ['check']
    assert 'job_types' not in backend['use_install']
    assert 'Version selected for future drafts.' in backend['use_install']['response_notes']
    assert 'store.activate_installation' in backend['use_install']['implementation_calls']
    assert {'release_id','version'} <= set(backend['update_app']['payload_fields'])
    assert 'app_update' in backend['update_app']['job_types']
    assert 'ui:install-app-release' in entries['backend:update_app']['related']


def test_dialog_page_family_and_dynamic_sites_are_descriptive_and_resolve_to_real_sources():
    entries = native_entries()
    assert 'separate' in entries['dialog:app-update']['intent'].lower()
    assert 'ui:compare-configurations' in entries['page:comparisons']['related']
    assert 'ui:methods-download-json' in entries['family:methods-download-']['related']
    method_json = entries['ui:methods-download-json']
    assert {'family:methods-download-', 'backend:download_methods'} <= set(method_json['related'])
    assert method_json['effect_type'] == 'export' and {'id','format'} <= set(method_json['parameters'])
    assert entries['family:methods-download-']['coverage'] == 'runtime_family'
    assert entries['site:btn']['coverage'] == 'dynamic_source_site'
    assert 'runtime' in entries['site:btn']['eligibility']
    assert 'ui:save-sample' in entries['dialog:sample']['related']


def test_native_caption_and_metadata_changes_propagate_without_assuming_authorization():
    inventory = deepcopy(lucy_catalog.inventory())
    action = next(row for row in inventory['ui_actions'] if row['id']=='hold-job')
    action['labels'] = ['Temporarily hold this waiting job']
    action['review_policies'] = []
    row = enrich_native(inventory, [], [])['ui:hold-job']
    assert action['labels'][0] == row['title']
    assert action['labels'][0] in row['aliases']
    assert 'captured element' in row['confirmation']
    assert 'feature:job-queue' not in row['related']
