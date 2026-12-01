"""Exercise the model review through the same chat dispatcher as the desktop app."""
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
import re
from pathlib import Path
import subprocess
import sys
from threading import Event
from uuid import uuid4

import pytest

from bactologix import isolate_assistant
from bactologix.ui_backend import dispatch
from bactologix.runs import parse_config, register_sample
from test_lucy_sequences import fixture as populate_sequences
from test_native import sample, workspace


@pytest.fixture
def store(workspace, tmp_path):
    populate_sequences(workspace, tmp_path)
    return workspace


@pytest.fixture
def conversation():
    return uuid4().hex


def chat(store, conversation, message, *, context=None, turns=(), plan_id=None, request_id=None):
    payload = {
        'plan_mode': True, 'conversation_id': conversation, 'request_id': request_id or uuid4().hex,
        'message': message, 'context': context or {}, 'turns': list(turns),
        'snapshot': {'location': 'Activity', 'controls': []}, 'history': [],
    }
    if plan_id is not None:
        payload['plan_id'] = plan_id
    reply = dispatch(store, 'lucy_chat', payload)['lucy_reply']
    if os.environ.get('BACTOLOGIX_LUCY_LIVE_TESTS') == '1':
        labels = (reply.get('plan_review') or {}).get('steps') or []
        logging.getLogger(__name__).info('%s\n%s\n%s', message, reply['text'], '\n'.join(labels))
    return reply


NARRATION = "I’ll check the workspace and use the sample choices we discussed."


def model(monkeypatch, *answers, narration=NARRATION, previews=None):
    """Replace only local inference. Grounding, approvals and workspace tools stay real."""
    pending = iter(answers)
    stories = iter(narration) if isinstance(narration, tuple) else None
    prompts = []

    def local_json(prompt):
        if '\nAPPROVAL PREVIEW\n' in prompt:
            if previews is not None:
                previews.append(prompt)
            story = next(stories) if stories else narration
            if isinstance(story, Exception):
                raise story
            return {'kind': 'preview', 'text': story}
        prompts.append(prompt)
        response = next(pending, None)
        assert response is not None, 'An approved or cancelled plan unexpectedly requested fresh inference.'
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'gemma4:e2b')
    monkeypatch.setattr(isolate_assistant, 'local_json', local_json)
    return prompts


def step(action, **args):
    return {'action': action, 'args': args}


def plan(*steps):
    return {'kind': 'plan', 'steps': list(steps)}


def sequence(*samples):
    return step('save_sequence', stages=['hybas', 'basis'], sample_ids=list(samples))


def review(reply):
    assert 'control' not in reply
    assert 'plan_review' in reply, reply.get('text')
    result = reply['plan_review']
    assert result['id'] and result['steps']
    return result


def saved_samples(store):
    return [[r['sample'] for r in seq['rows']] for seq in store.all('sequences')]


def test_approval_executes_the_displayed_order_and_duplicate_delivery_is_harmless(store, conversation, monkeypatch):
    previews = []
    prompts = model(monkeypatch, plan(step('list_samples'), sequence('S02', 'S01-A')), previews=previews)
    wording = 'My last two were S02 and S01-A. Remind me what is registered, then park those two in the usual HybAs to BaSIS order.'
    proposed = chat(store, conversation, wording)
    preview = review(proposed)
    assert NARRATION in proposed['text']
    assert len(previews) == 1 and all(s in previews[0] for s in ('S02', 'S01-A'))
    assert len(preview['steps']) == 2
    first, second = preview['steps']
    assert 'sample' in first.lower()
    assert all(s in second.casefold() for s in ('s02', 's01-a', 'hybas', 'basis'))
    assert not saved_samples(store) and not store.all('runs') and not store.jobs()
    assert len(prompts) == 1 and wording in prompts[0]

    rid = uuid4().hex
    receipt = chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=preview['id'], request_id=rid)
    saved, = store.all('sequences')
    assert saved_samples(store) == [['S02', 'S01-A']] and saved['steps'] == ['hybas', 'basis']
    assert saved['id'] in receipt['text'] and 'S01-B' in receipt['text']
    assert saved['state'] == 'draft' and not store.jobs()
    chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=preview['id'], request_id=rid)
    chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=preview['id'])
    assert saved_samples(store) == [['S02', 'S01-A']] and len(prompts) == len(previews) == 1


def test_revision_and_cancel_invalidate_approvals_for_the_superseded_preview(store, conversation, monkeypatch):
    prompts = model(monkeypatch, plan(sequence('S02')), plan(sequence('S01-A')))
    original = chat(store, conversation, 'Let’s save the two-stage setup for S02.')
    old = review(original)
    correction = 'Actually use S01-A in its place.'
    changed = chat(store, conversation, correction, context=original['context'], plan_id=old['id'],
                   turns=[{'role': 'assistant', 'content': original['text']}])
    new = review(changed)
    assert new['id'] != old['id'] and 'S01-A' in new['steps'][0]
    assert len(prompts) == 2 and correction in prompts[1] and 'S02' in prompts[1]
    chat(store, conversation, 'Approve plan', context=original['context'], plan_id=old['id'])
    assert not saved_samples(store)
    chat(store, conversation, 'Cancel plan', context=changed['context'], plan_id=new['id'])
    chat(store, conversation, 'Approve plan', context=changed['context'], plan_id=new['id'])
    assert not saved_samples(store) and not store.jobs()


def test_approval_belongs_to_the_conversation_that_displayed_it(store, conversation, monkeypatch):
    model(monkeypatch, plan(sequence('S02')))
    proposed = chat(store, conversation, 'Have the S02 setup ready as a draft.')
    token = review(proposed)['id']
    chat(store, uuid4().hex, 'Approve plan', context=proposed['context'], plan_id=token)
    assert not saved_samples(store)
    chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=token)
    assert saved_samples(store) == [['S02']]


def test_missing_model_cannot_turn_a_correction_into_an_execution(store, conversation, monkeypatch):
    model(monkeypatch, plan(sequence('S02')), ValueError('The local Ollama model could not answer.'))
    proposed = chat(store, conversation, 'Keep the pipeline for S02.')
    token = review(proposed)['id']
    correction = chat(store, conversation, 'Use S01-B instead.', context=proposed['context'], plan_id=token)
    assert 'plan_review' not in correction and any(w in correction['text'].lower() for w in ('ollama', 'unavailable', 'connect'))
    chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=token)
    assert not saved_samples(store) and not store.jobs()


def test_a_failed_workspace_function_stops_all_remaining_steps(store, conversation, monkeypatch):
    from bactologix import lucy_result_inventory

    prompts = model(monkeypatch, plan(step('find_results', kind='reports', sample_id='S02'), sequence('S02')))
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(kwargs)
        raise ValueError('The saved report location is unavailable.')

    monkeypatch.setattr(lucy_result_inventory, 'lookup', unavailable)
    proposed = chat(store, conversation, 'First find the reports for S02. Then save the two-stage setup for S02.')
    token = review(proposed)['id']
    assert not calls
    receipt = chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=token)
    assert 'report location is unavailable' in receipt['text']
    assert len(calls) == 1 and len(prompts) == 1
    assert not saved_samples(store) and not store.jobs()
    chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=token)
    assert len(calls) == 1 and not saved_samples(store)


def test_redelivery_during_execution_cannot_dispatch_the_same_steps_twice(store, conversation, monkeypatch):
    from bactologix import lucy_result_inventory

    model(monkeypatch, plan(step('find_results', kind='reports', sample_id='S02'), sequence('S02')))
    proposed = chat(store, conversation, 'Find my S02 reports and leave its pipeline ready as a draft.')
    token = review(proposed)['id']
    lookup = lucy_result_inventory.lookup
    entered, release, second_started = Event(), Event(), Event()
    calls = []

    def delayed(*args, **kwargs):
        calls.append(kwargs)
        entered.set()
        assert release.wait(6)
        return lookup(*args, **kwargs)

    def approve(second=False):
        if second:
            second_started.set()
        return chat(store, conversation, 'Approve plan', context=proposed['context'], plan_id=token)

    monkeypatch.setattr(lucy_result_inventory, 'lookup', delayed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(approve)
        try:
            assert entered.wait(5)
            other = pool.submit(approve, True)
            assert second_started.wait(5)
        finally:
            release.set()
        first.result(timeout=10)
        other.result(timeout=10)
    assert len(calls) == 1 and saved_samples(store) == [['S02']]


def test_narration_failure_does_not_publish_an_approvable_plan(store, conversation, monkeypatch):
    model(monkeypatch, plan(sequence('S02')), narration=ValueError('The local Ollama model could not answer.'))
    reply = chat(store, conversation, 'Save the S02 sequence after review.')
    assert 'plan_review' not in reply and 'control' not in reply
    assert any(w in reply['text'].lower() for w in ('ollama', 'unavailable', 'connect'))
    assert not saved_samples(store) and not store.jobs()


def test_unknown_model_function_cannot_run_through_the_native_dispatcher(store, conversation, monkeypatch):
    model(monkeypatch, plan(step('delete_run', run_id='run-0001')))
    reply = chat(store, conversation, 'That run has served its purpose.')
    assert 'plan_review' not in reply and 'control' not in reply
    assert not store.jobs()


@pytest.fixture
def pinned_hybas(workspace):
    from bactologix import release_contract

    checkout = os.environ.get('BACTOLOGIX_HYBAS_V2_SOURCE')
    if not checkout:
        pytest.skip('The pinned HybAs 10 checkout is required for its AWARE option contract.')
    source = Path(checkout).resolve()
    registry = Path(__file__).resolve().parents[1] / 'compatibility/development-v1.json'
    build = next(row for row in json.loads(registry.read_text())['builds']
                 if row['tool'] == 'hybas' and row.get('preferred'))
    commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    assert commit == build['commit']
    workspace.put('installs', 'pinned', {'id': 'pinned', 'tool': 'hybas', 'controller': sys.prefix, 'ready': True,
                                         'source': str(source), 'version': {'commit': commit, 'ref': build['tag']}})
    workspace.put('settings', 'active-hybas', 'pinned')
    workspace.put('release_approvals', 'hybas:' + commit, build)
    release_contract.preflight(workspace, 'hybas', commit, source)

    return workspace


def test_revising_an_unsaved_aware_setting_changes_only_the_review_until_approved(pinned_hybas, sample, conversation, monkeypatch):
    workspace = pinned_hybas
    args = {'sample_id': sample['id']}
    model(monkeypatch, plan(step('save_assembly_draft', **args)),
          plan(step('save_assembly_draft', **args, settings={'aware_mode': 'off'})))
    proposed = chat(workspace, conversation, 'Make a HybAs assembly draft for sample.')
    old = review(proposed)
    revised = chat(workspace, conversation, 'Actually switch AWARE off for that same draft.',
                   context=proposed['context'], plan_id=old['id'])
    new = review(revised)
    assert old['id'] != new['id'] and 'off' in ' '.join(new['steps']).lower()
    assert not workspace.all('runs') and not list((workspace.home / 'runs').iterdir()) and not workspace.jobs()
    chat(workspace, conversation, 'Approve plan', context=proposed['context'], plan_id=old['id'])
    assert not workspace.all('runs')
    receipt = chat(workspace, conversation, 'Approve plan', context=revised['context'], plan_id=new['id'])
    saved, = workspace.all('runs')
    assert saved['id'] in receipt['text'] and saved['sample']['id'] == sample['id']
    assert parse_config(saved['config'])['aware_mode'] == 'off'
    assert parse_config((Path(saved['folder']) / 'config.yaml').read_text())['aware_mode'] == 'off'
    assert not workspace.jobs()


@pytest.mark.skipif(os.environ.get('BACTOLOGIX_LUCY_LIVE_TESTS') != '1',
                    reason='Set BACTOLOGIX_LUCY_LIVE_TESTS=1 to evaluate an installed local model.')
@pytest.mark.parametrize('wording', [
    'For the latter isolate, what reports have landed?',
    'Has the second one got any saved reports yet?',
])
def test_installed_model_interprets_unseen_followup_using_displayed_order(store, conversation, wording):
    turns = [{'role': 'user', 'content': 'Which two are we comparing?'},
             {'role': 'assistant', 'content': '1. S01-A\n2. S02'}]
    proposed = chat(store, conversation, wording, turns=turns)
    labels = ' '.join(review(proposed)['steps']).lower()
    assert 'report' in labels and 's02' in labels and 's01-a' not in labels
    assert not saved_samples(store) and not store.jobs()


@pytest.mark.skipif(os.environ.get('BACTOLOGIX_LUCY_LIVE_TESTS') != '1',
                    reason='Set BACTOLOGIX_LUCY_LIVE_TESTS=1 to evaluate an installed local model.')
def test_installed_model_can_revise_a_sequence_plan_before_its_only_save(store, conversation):
    original = chat(store, conversation, 'Set aside a HybAs then BaSIS pipeline for S01-A and S02 as a draft.')
    first = review(original)
    assert all(s in ' '.join(first['steps']).lower() for s in ('s01-a', 's02', 'hybas', 'basis'))
    changed = chat(store, conversation, 'Actually leave S01-A out. Keep the stages the same and keep it as a draft.',
                   turns=[{'role': 'assistant', 'content': original['text']}],
                   context=original['context'], plan_id=first['id'])
    revised = review(changed)
    labels = ' '.join(revised['steps']).lower()
    assert 's01-a' not in labels and all(s in labels for s in ('s02', 'hybas', 'basis'))
    assert not saved_samples(store) and not store.jobs()
    chat(store, conversation, 'Approve plan', context=changed['context'], plan_id=revised['id'])
    assert saved_samples(store) == [['S02']] and not store.jobs()
    saved, = store.all('sequences')
    assert saved['state'] == 'draft' and saved['steps'] == ['hybas', 'basis']


def _exercise_platform_revision(store, tmp_path, conversation, mode):
    sid = 'River-17'
    root = tmp_path / sid
    platform = 'nanopore' if mode == 'ont_only' else 'illumina'
    raw = root / 'raw' / platform
    raw.mkdir(parents=True)
    files = ['fixture.fastq'] if mode == 'ont_only' else ['fixture_R1.fastq', 'fixture_R2.fastq']
    for name in files:
        (raw / name).write_text('@fixture\nA\n+\nI\n')
    register_sample(store, sid, str(root), mode)
    request = f'Prepare a HybAs assembly draft for {sid}. Talk me through the default settings you would use before I approve.'
    proposed = chat(store, conversation, request)
    original = review(proposed)
    assert sid.lower() in proposed['text'].lower()
    narrative = proposed['text'].lower()
    assert any(k in narrative for k in ('aware', 'racon', 'polish')), narrative
    assert re.search(r'\b(?:auto(?:matic(?:ally)?)?|two|2)\b', narrative), narrative
    assert not store.all('runs') and not store.jobs()
    turns = [{'role': 'user', 'content': request}, {'role': 'assistant', 'content': proposed['text']}]
    revised = chat(store, conversation, 'For that same draft, turn AWARE off and make it one Racon round.',
                   context=proposed['context'], turns=turns, plan_id=original['id'])
    assert not store.all('runs') and not store.jobs()
    if mode == 'illumina_only':
        assert 'plan_review' not in revised, revised
        assert any(k in revised['text'].lower() for k in ('racon', 'nanopore', 'long read')), revised['text']
        return
    changed = review(revised)
    assert changed['id'] != original['id']
    labels = ' '.join(changed['steps']).lower()
    assert 'aware' in labels and 'off' in labels and 'racon' in labels and '1' in labels, labels
    narrative = revised['text'].lower()
    assert all(k in narrative for k in ('aware', 'racon')), narrative
    assert re.search(r'\b(?:off|disabled?|skip(?:ped)?)\b', narrative), narrative
    assert re.search(r'\b(?:one|single|1)\b', narrative), narrative
    receipt = chat(store, conversation, 'Approve plan', context=revised['context'], plan_id=changed['id'])
    saved, = store.all('runs')
    assert saved['id'] in receipt['text'] and saved['sample']['id'] == sid
    from bactologix.hardware import run_defaults
    defaults = run_defaults(store, 'hybas')
    assert (saved['cores'], saved['memory_mb']) == (defaults['cores'], defaults['memory_mb'])
    for cfg in (saved['config'], (Path(saved['folder']) / 'config.yaml').read_text()):
        effective = parse_config(cfg)
        assert (effective['aware_mode'], effective['racon_rounds']) == ('off', 1)
    assert not store.jobs()


@pytest.mark.parametrize('mode', ['ont_only', 'illumina_only'])
def test_approved_platform_specific_overrides_reach_only_a_compatible_draft(pinned_hybas, tmp_path, conversation, mode, monkeypatch):
    args = {'sample_id': 'River-17'}
    model(monkeypatch, plan(step('save_assembly_draft', **args)),
          plan(step('save_assembly_draft', **args, settings={'aware_mode': 'off', 'racon_rounds': 1})),
          narration=('I’ll save River-17 with the installed default AWARE auto and the default polishing mode.',
                     'I’ll save River-17 with AWARE off and one Racon round.'))
    _exercise_platform_revision(pinned_hybas, tmp_path, conversation, mode)


@pytest.mark.skipif(os.environ.get('BACTOLOGIX_LUCY_LIVE_TESTS') != '1',
                    reason='Set BACTOLOGIX_LUCY_LIVE_TESTS=1 to evaluate an installed local model.')
@pytest.mark.parametrize('mode', ['ont_only', 'illumina_only'])
def test_installed_model_revises_aware_and_racon_for_the_selected_platform(pinned_hybas, tmp_path, conversation, mode):
    _exercise_platform_revision(pinned_hybas, tmp_path, conversation, mode)


def test_explanation_in_chat_is_grounded_in_the_retrieved_manual_and_performs_no_action(store, conversation, monkeypatch):
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'gemma4:e2b')
    reference = {}
    sentence = 'Racon requires long-read input for this HybAs polishing route.'

    def answer_with_source(prompt):
        data = json.loads(prompt.split('\nWORKSPACE REQUEST\n', 1)[1])
        passages = data['manuals']
        passage = next(p for p in passages if 'racon' in p['excerpt'].lower())
        reference.update(passage)
        return {'kind': 'answer', 'text': sentence, 'sources': [passage['id']]}

    monkeypatch.setattr(isolate_assistant, 'local_json', answer_with_source)
    result = chat(store, conversation, 'Why do Racon and Polypolish use different reads in HybAs?')
    assert result['text'] == sentence and 'plan_review' not in result
    source, = result['sources']
    assert source['id'] == reference['id'] and source['title'] == reference['title'] and source['path']
    assert not saved_samples(store) and not store.all('runs') and not store.jobs()
