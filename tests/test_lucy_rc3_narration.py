"""Regressions from a Windows session with a cancelled mixed-input plan."""
import json

import pytest

from bactologix import isolate_assistant, lucy_plan_model as planner


def draft(sample, racon_active):
    return {'action': 'save_assembly_draft', 'label': f'Save a HybAs draft for {sample}',
            'args': {'sample_id': sample}, 'settings': [
                {'name': 'racon_rounds', 'after': 2, 'active': racon_active,
                 'source': 'installed default'},
                {'name': 'run_polypolish', 'after': 'auto', 'active': not racon_active,
                 'source': 'installed default'}]}


def test_preview_uses_only_current_actions_after_cancellation(monkeypatch):
    stale = 'I will save both drafts and enable AWARE.'
    request = 'How many isdolates do I have?'
    current = [{'action': 'list_samples', 'args': {}, 'label': 'List and count registered samples'}]

    def generate(prompt):
        data = json.loads(prompt.split('\nAPPROVAL PREVIEW\n', 1)[1])
        assert stale not in prompt and 'isolate3' not in prompt
        assert data['steps'] == current and data['request'] == request
        return {'kind': 'preview', 'text': 'I will count the samples in your register. Shall I proceed?'}

    monkeypatch.setattr(isolate_assistant, 'local_json', generate)
    reply = planner.narrate(None, request, {}, [{'role': 'assistant', 'content': stale}],
                            previous={'steps': [draft('isolate3', False)]}, steps=current)
    assert reply == {'kind': 'preview', 'text': 'I will count the samples in your register. Shall I proceed?'}


@pytest.mark.parametrize('stray', [
    'I will count the samples and then save the assembly draft.',
    'I will also create two drafts.',
    'I will count isolate7 and isolate9 for you.',
])
def test_invalid_generated_read_preview_still_offers_its_exact_verified_steps(monkeypatch, stray):
    calls = []

    def generate(prompt):
        calls.append(prompt)
        return {'kind': 'preview', 'text': stray}

    monkeypatch.setattr(isolate_assistant, 'local_json', generate)
    current = [{'action': 'list_samples', 'args': {}, 'label': 'List and count registered samples'}]
    preview = planner.narrate(None, 'How many?', {}, [], steps=current)
    assert len(calls) == 2
    assert preview['kind'] == 'preview' and '1. List and count registered samples' in preview['text']
    assert 'save' not in preview['text'].lower()


@pytest.mark.parametrize('story', [
    'For isolate3, I will use two Racon rounds. For isolate1, I will skip Racon.',
    'For isolate3, Racon is inactive. For isolate1, I will use two Racon rounds as requested.',
    'For isolate3, Racon is inactive. For isolate1, I will set Racon rounds to 8.',
    'For isolate1, Polypolish is active.',
])
def test_mixed_draft_preview_checks_each_sample_and_its_setting_sources(monkeypatch, story):
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'preview', 'text': story})
    steps = [draft('isolate3', False), draft('isolate1', True)]
    result = planner.narrate(None, 'Prepare both assembly drafts.', {}, [], steps=steps)
    assert result['kind'] == 'invalid'


def test_grounded_mixed_draft_narration_is_preserved(monkeypatch):
    story = ('For isolate3, Racon is inactive. Polypolish stays on automatic. '
             'For isolate1, two Racon rounds are the installed default. Would you like to save the drafts?')
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'preview', 'text': story})
    steps = [draft('isolate3', False), draft('isolate1', True)]
    assert planner.narrate(None, 'Prepare both assembly drafts.', {}, [], steps=steps) == {
        'kind': 'preview', 'text': story}


@pytest.mark.parametrize('artifact', ['Target: None', 'Sample ID = null', 'Record: N/A'])
def test_collection_preview_repairs_empty_field_template(monkeypatch, artifact):
    story = "I'll count the samples registered in your workspace. Shall I check?"
    answers = iter([f'I will list the samples. {artifact}', story])
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'preview', 'text': next(answers)})
    steps = [{'action': 'list_samples', 'args': {}, 'label': 'List and count registered samples'}]
    assert planner.narrate(None, 'How many do I have?', {}, [], steps=steps)['text'] == story


def test_mixed_input_preview_repairs_actual_gemma_cross_assignment(monkeypatch):
    steps = [draft('isolate3', False), draft('isolate1', True)]
    for step, mode in zip(steps, ['illumina_only', 'ont_only']):
        step['read_mode'] = mode
        step['label'] += f' ({mode}, 4 CPU cores, 16,000 MB RAM)'
    observed = ('I will save a HybAs draft for isolate3, specifying Illumina-only, 4 CPU cores, and '
                '16,000 MB of RAM. Then, I will save a HybAs draft for isolate1, also specifying '
                'Illumina-only, 4 CPU cores, and 16,000 MB of RAM.')
    corrected = ('I will prepare the Illumina-only draft for isolate3. '
                 'For isolate1 I will prepare a Nanopore-only draft.')
    replies = iter((observed, corrected))
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'preview', 'text': next(replies)})
    assert planner.narrate(None, 'Draft both', {}, [], steps=steps)['text'] == corrected


@pytest.mark.parametrize('text', ['For isolate1, I will use Illumina-only input.', 'For isolate1 I will use '
                                  'Nanopore-only as you requested.'])
def test_legacy_mixed_draft_read_mode_from_native_label(monkeypatch, text):
    step = draft('isolate1', True)
    step['label'] += ' (ont_only, 4 CPU cores, 16,000 MB RAM)'
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda _: {'kind': 'preview', 'text': text})
    assert planner.narrate(None, 'Draft this sample', {}, [], steps=[step])['kind'] == 'invalid'
