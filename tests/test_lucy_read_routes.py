from unittest.mock import Mock

import pytest

from bactologix import isolate_assistant, lucy_report_values, lucy_resource_status
from bactologix.lucy_control_planner import next_step
from test_lucy_report_values import saved, save_json, say
from bactologix.store import Store


@pytest.mark.parametrize(('utterance','route','expected'), [
    ('How much of that assembly is guanine and cytosine?', 'assembly_metrics', '42%'),
    ('What antibiotic resistance markers did it have?', 'basis_amr_report', 'TEST-GENE'),
    ('What score did that pathogenicity predictor give it?', 'basis_pf2_report', '0.125'),
    ('How much headroom does this workstation have?', 'host_capacity', 'host capacity'),
    ('What footprint is this run using?', 'job_resource_usage', 'Resource observations for run-ab12'),
])
def test_model_read_routes_use_the_original_question_and_have_no_side_effects(tmp_path, monkeypatch, utterance, route, expected):
    model = Mock(return_value={'op':'capability','name':route})
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    store = Store(tmp_path/'app')
    tool = 'basis' if route.startswith('basis_') else 'hybas'
    output = tmp_path/'result'
    saved(store, output, 'run-ab12', 'caseA', tool)
    if tool == 'hybas':
        save_json(output, 'metadata/run_summary.json', {'isolate':'caseA','quast_gc_percent':42})
    else:
        common = dict(sample_id='caseA', execution_status='completed', schema_version=1)
        save_json(output,'safety/evidence/amrfinder.json',dict(common,module='amrfinder',
            findings=[dict(category='amr',gene='TEST-GENE',evidence_level='curated_model')]))
        save_json(output,'safety/evidence/pathogenfinder2.json',dict(common,module='pathogenfinder2',
            metrics={'prediction_mean':0.125, 'native_phenotype':'Recorded test label'}))
    result = say(store, utterance, {'last_run':'run-ab12'}, run_id='run-ab12')
    assert expected.casefold() in result['text'].casefold(), result
    model.assert_called_once()
    assert 'control' not in result and not store.jobs()
    assert len(store.all('runs')) == len(store.all('samples')) == 1
    assert route in model.call_args.args[0]


def test_read_only_routes_do_not_retarget_missing_or_unsupported_subjects(tmp_path):
    store = Store(tmp_path/'app')
    path = tmp_path/'result'
    saved(store,path,'run-a','one','hybas')
    save_json(path,'metadata/run_summary.json',{'isolate':'one','quast_gc_percent':42,'quast_n50':900,
                                              'busco_complete_percent':60})
    ctx={'last_run':'run-a'}
    for request in ('How much guanine and cytosine is in gone?', 'Guanine and cytosine for sample unknown?',
                    'Which of the two has the largest fraction of guanine and cytosine?',
                    'How much guanine and cytosine for run-unknown?'):
        result=lucy_report_values.answer(store,request,ctx,inferred='assembly_metrics')
        assert '42%' not in result['text'] and 'control' not in result
    for request in ('N50 before polishing', 'GC content of raw reads', 'Duplicated BUSCO percentage', 'GC-rich is isolate missing', 'N50 in XYUNKNOWN'):
        result=lucy_report_values.answer(store,request,ctx)
        assert not any(value in result['text'] for value in ('900','42%','60%'))
    for request in ('Headroom on remote server X?', 'What breathing room is left for an unknown job?',
                    'What GPU memory is available?', 'How much buffer space remains on D:?'):
        result=lucy_resource_status.answer(store,request,ctx,inferred='host_capacity')
        assert 'host capacity at' not in result['text'].casefold()
    assert '42%' in lucy_report_values.answer(store,'Read GC for run-a',ctx)['text']
    assert not store.jobs()


def test_report_schema_cannot_supply_target_or_invent_new_route(monkeypatch):
    for proposal in ({'op':'capability','name':'assembly_metrics','run_id':'run-other'},
                     {'op':'capability','name':'assembly_stats_arbitrary'}):
        monkeypatch.setattr(isolate_assistant,'local_json', lambda _, value=proposal:value)
        assert next_step('How GC-rich is that assembly?',{'location':'Home','controls':[]}) == {'op':'unhandled'}


def test_default_model_window_keeps_original_tools_and_adds_eligible_lookups():
    from bactologix import lucy_catalog as catalogue, lucy_control_planner as planner
    budget = isolate_assistant.ModelSettings('local',4096).prompt_bytes
    message = 'What is the headcount in our strain collection?'
    view={'conversation':{'has_draft':True},'controls':[]}
    controls=[{'id':f'c{i}','kind':'button','label':'Inspect entry','target':str(i)} for i in range(100)]
    prompt, offered, _ = planner._model_input(message,view,controls,'',[],True,budget)
    original={'add_samples','draft_settings','count_samples','hybas_results','list_drafts','plan_assembly'}
    assert original <= offered.keys() == catalogue.ROUTES
    assert len(prompt.encode('utf-8')) <= budget
