"""Consent boundaries when a researcher questions, disputes, or cancels a review."""
from copy import deepcopy
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from bactologix import lucy_plan_model, lucy_plan_review
from test_lucy_plan_review import chat, plan, review, saved_samples, sequence, step, store, conversation
from test_native import workspace


def protocol(monkeypatch, handler):
    monkeypatch.setattr(lucy_plan_model, 'propose', handler)
    monkeypatch.setattr(lucy_plan_model, 'narrate', lambda *a, **k: {
        'kind': 'preview', 'text': 'These are the steps I propose.'})


@pytest.mark.parametrize(('withdrawal', 'expected'), [
    ('Cancel plan', 'cancelled'),
    ('I never said that dude', 'withdrawn'),
    ("That's not what I asked for", 'withdrawn'),
    ("We didn’t request those settings", 'withdrawn'),
])
def test_withdrawal_discards_tentative_turns_keeps_completed_context_and_rejects_stale_token(
        store, conversation, monkeypatch, withdrawal, expected):
    write_goal = 'Prepare a private two-stage plan for S01-A.'
    earlier_request = 'Show the sample register.'
    calls = []

    def propose(_store, message, ctx, snapshot, turns, *, actions, previous):
        calls.append((message, deepcopy(turns), deepcopy(previous)))
        if message == write_goal:
            return plan(sequence('S01-A'))
        return plan(step('list_samples'))

    protocol(monkeypatch, propose)
    listed = chat(store, conversation, earlier_request)
    receipt = chat(store, conversation, 'Approve plan', plan_id=review(listed)['id'])
    assert receipt['plan_outcomes'][0]['status'] == 'completed'
    pending = chat(store, conversation, write_goal)
    token = review(pending)['id']
    history = [{'role': 'user', 'content': write_goal},
               {'role': 'assistant', 'content': 'I will save the private plan, as requested.'}]
    rejected = chat(store, conversation, withdrawal, plan_id=token, turns=history)
    assert expected in rejected['text'].lower() and 'plan_review' not in rejected
    assert len(calls) == 2
    chat(store, conversation, 'Approve plan', plan_id=token)
    assert not saved_samples(store)
    q = 'How many isdolates do I have?'
    latest = chat(store, conversation, q, context=receipt['context'], turns=history)
    assert [s['action'] for s in review(latest)['actions']] == ['list_samples']
    _, model_history, prior = calls[-1]
    assert prior is None
    assert earlier_request in str(model_history) and 'S02' in str(model_history)
    assert write_goal not in str(model_history) and 'will save' not in str(model_history)
    assert not saved_samples(store)


def test_consultation_keeps_same_exact_plan_and_discussion_request_is_retryable(store, conversation, monkeypatch):
    evidence = [{'id': 'source:fixture', 'title': 'An installed manual'}]
    calls = []

    def propose(_store, message, ctx, snapshot, turns, *, actions, previous):
        calls.append(message)
        if previous:
            return {'kind': 'answer', 'text': 'This is the documented reason.', 'sources': evidence, 'discussion': True}
        return plan(sequence('S01-A'))

    protocol(monkeypatch, propose)
    original = chat(store, conversation, 'Save a HybAs then BaSIS sequence for S01-A.')
    frozen = review(original)
    request = uuid4().hex
    question = 'Why would the pipeline use those settings?'
    for _ in range(2):
        discussed = chat(store, conversation, question, plan_id=frozen['id'], request_id=request)
        assert discussed['plan_discussion'] and discussed['sources'] == evidence
        assert review(discussed) == frozen
        assert discussed['text'] == 'This is the documented reason.'
    restored = chat(store, conversation, 'Review plan status', plan_id=frozen['id'])
    assert restored['text'] == original['text']
    assert not saved_samples(store) and len(calls) == 2
    chat(store, conversation, 'Approve plan', plan_id=frozen['id'])
    assert saved_samples(store) == [['S01-A']]


def test_advice_cannot_replace_a_pending_plan_even_if_the_model_repeats_the_write(
        store, conversation, monkeypatch):
    protocol(monkeypatch, lambda *a, **k: plan(sequence('S01-A')))
    monkeypatch.setattr(lucy_plan_model, 'discussion_intent', lambda msg, previous: True)
    original = review(chat(store, conversation, 'Save the S01-A workflow'))
    discussed = chat(store, conversation, 'What about the strategy for these runs?', plan_id=original['id'])
    assert review(discussed) == original and discussed['plan_discussion']
    assert not saved_samples(store)


def test_consultation_and_concurrent_approval_cannot_execute_during_inference(store, conversation, monkeypatch):
    entered, release = Event(), Event()

    def propose(_store, message, ctx, snapshot, turns, *, actions, previous):
        if previous:
            entered.set()
            assert release.wait(5)
            return {'kind': 'clarify', 'discussion': True, 'text': 'Which setting?'}
        return plan(sequence('S01-A'))

    protocol(monkeypatch, propose)
    original = review(chat(store, conversation, 'Save the S01-A workflow'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        clarifying = pool.submit(chat, store, conversation, 'Why those settings?', plan_id=original['id'])
        try:
            assert entered.wait(5)
            busy = chat(store, conversation, 'Approve plan', plan_id=original['id'])
            assert busy.get('plan_recovery') and not saved_samples(store)
        finally:
            release.set()
        assert review(clarifying.result(timeout=5)) == original
    assert not saved_samples(store)


def test_a_separate_lookup_replaces_the_active_write_goal(store, conversation, monkeypatch):
    def propose(_store, msg, ctx, snapshot, turns, *, actions, previous):
        return plan(step('list_samples')) if 'inventory' in msg else plan(sequence('S01-A'))

    protocol(monkeypatch, propose)
    draft = review(chat(store, conversation, 'Save the S01-A sequence.'))
    lookup = 'Show the registered inventory.'
    fresh = review(chat(store, conversation, lookup, plan_id=draft['id']))
    assert fresh['id'] != draft['id']
    assert [s['action'] for s in fresh['actions']] == ['list_samples']
    chat(store, conversation, 'Approve plan', plan_id=draft['id'])
    assert not saved_samples(store)
    assert store.get(lucy_plan_review.RECORD, conversation)['goal'] == lookup


def test_disputing_advice_without_a_current_plan_cannot_reinstate_old_writes(store, conversation, monkeypatch):
    calls = []
    def reply(*args, **kwargs):
        calls.append(args[1])
        return {'kind': 'answer', 'discussion': True, 'text': 'An advisory statement.'}

    protocol(monkeypatch, reply)
    chat(store, conversation, 'What about those settings?')
    denied = chat(store, conversation, 'i never said that dude')
    assert 'plan_review' not in denied and 'misattribute' in denied['text']
    assert len(calls) == 1 and not saved_samples(store)


def test_disputed_default_is_identified_and_never_presented_as_a_user_instruction(store, conversation, monkeypatch):
    token = uuid4().hex
    sources = [{'name':'racon_rounds', 'source':'installed default', 'active':True,
                'available':True, 'after':2, 'label':'Racon rounds'}]
    store.put(lucy_plan_review.RECORD, conversation,
              {'status':'pending', 'id':token, 'request':'initial', 'goal':'Prepare an assembly draft.',
               'steps':[{'action':'save_assembly_draft', 'args':{'sample_id':'S01-A'},
                         'settings':sources, 'label':'Save the draft'}],
               'narration':'Two rounds as requested.', 'outcomes':[]})

    protocol(monkeypatch, lambda *a, **k: pytest.fail('Disputing consent must not propose a new plan.'))
    request = uuid4().hex
    first = chat(store, conversation, 'I never said that dude', plan_id=token, request_id=request)
    assert 'installed defaults' in first['text']
    assert first == chat(store, conversation, 'I never said that dude', plan_id=token, request_id=request)
    chat(store, conversation, 'Approve plan', plan_id=token)
    assert not store.all('runs')
