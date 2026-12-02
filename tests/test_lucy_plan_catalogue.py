from pathlib import Path

from bactologix import __version__, lucy_plan_catalogue as catalogue


def test_catalogue_execution_classification_is_evidence_not_permission():
    for key, cls in [('backend:workflow','backend_reference_only'),('backend:update_all','unavailable'),
                     ('field:cleanup-acknowledged','manual_in_workspace'),('ui:archive-run','manual_in_workspace'),
                     ('page:runs','live_native_control'),('ui:app-updates','live_native_control'),
                     ('feature:reports','feature_guide'),('list_saved_drafts','semantic_tool')]:
        row=catalogue.search(key,limit=1)[0]
        assert row['id']==key and row['execution']==cls, row
        assert row['title'] and row['scope'] and row['action_kind'] and row['description']
        assert row['source_id']=='catalogue:'+key and row['version']==__version__
        assert 'url' not in row and (Path(__file__).resolve().parents[1]/row['path']).is_file()
        if key.startswith('backend:'):
            assert 'tool' not in row
    assert catalogue.search('list_saved_drafts')[0]['tool']=='list_drafts'


def test_catalogue_search_retains_area_and_does_not_invent_an_adapter():
    assert catalogue.search('show me the existing drafts', area='Runs')[0]['id']=='list_saved_drafts'
    assert any(r['id'] in ('delete_run','ui:delete-run') for r in catalogue.search('remove a saved run', limit=10))
    assert catalogue.search('page:runs',area='Storage')==[]
    assert catalogue.search('not-a-made-up-catalogue-command')==[]
    assert catalogue.search('runs',limit=0)==[] and len(catalogue.search('', area='Runs',limit=3))==3
