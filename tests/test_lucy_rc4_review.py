from bactologix import lucy_plan_model
from test_lucy_plan_review import chat, conversation, plan, review, step, store
from test_lucy_rc3_review import protocol
from test_native import workspace


def test_incomplete_compound_request_cannot_offer_save(monkeypatch, store, conversation):
    calls = []
    def propose(*args, **kwargs):
        calls.append(args[1])
        return plan(step('save_assembly_draft', sample_id='S01-A'))
    protocol(monkeypatch, propose)
    monkeypatch.setattr(lucy_plan_model, '_ask', lambda *args: ({}, None))
    reply = chat(store, conversation, 'Compare them and propose a pipeline for S01-A and check AMR',
                 context={'choices': ['S01-A', 'S02-C']})
    assert len(calls) == 1
    assert 'plan_review' not in reply and 'both' in reply['text']
    assert 'BaSIS' in reply['text'] and 'settings' in reply['text']


def test_number_inspects_same_review_without_inference(monkeypatch, store, conversation):
    protocol(monkeypatch, lambda *a, **k: plan(step('list_samples')))
    original = review(chat(store, conversation, 'List the samples'))
    def unexpected(*a, **kw):
        raise AssertionError('Inspection invoked the planner')
    monkeypatch.setattr(lucy_plan_model, 'propose', unexpected)
    answer = chat(store, conversation, '1', plan_id=original['id'])
    assert review(answer)['id'] == original['id']
    assert 'Approve plan' in answer['text'] and 'plan_outcomes' not in answer
