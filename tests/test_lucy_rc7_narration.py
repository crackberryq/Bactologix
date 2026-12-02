"""Review the independent sources of a selected polishing mode and its round count."""
import pytest

from bactologix import isolate_assistant, lucy_plan_model as planner


def frozen_draft(mode='racon', method_source='user override', count_source='installed default'):
    return {'action': 'save_assembly_draft', 'args': {'sample_id': 'isolate1'},
            'label': 'Save a HybAs draft for isolate1', 'read_mode': 'ont_only',
            'settings': [
                {'name': 'aware_mode', 'after': 'off', 'active': True, 'source': 'user override'},
                {'name': 'polish_mode', 'after': mode, 'active': True, 'source': method_source},
                {'name': 'racon_rounds', 'after': 2, 'active': True, 'source': count_source}]}


@pytest.mark.parametrize(('text', 'launch'), [
    ('As requested, I’ll turn off AWARE+ and use Racon polishing, keeping the installed default of two rounds.', False),
    ('As requested, the draft will use Racon polishing and turn AWARE+ off. '
     'Racon will inherit the installed default of two rounds.', False),
    ('As requested, I’ll turn off AWARE+ and use Racon polishing with the installed default of two rounds. '
     'I’ll then queue validation and check the required environments. I’ll run the draft only if both checks pass.', True),
    ('I’ll turn off AWARE+ and switch polishing to Racon as requested, keeping the installed default '
     'of two Racon rounds.', False),
])
def test_humanized_review_accepts_setting_sources_on_first_model_response(monkeypatch, text, launch):
    story = 'I’ll save a HybAs draft for isolate1, whose registered inputs are Oxford Nanopore reads only. ' + text
    steps = [frozen_draft()]
    if launch:
        steps.append({'action': 'run_checked', 'args': {'run_id': '$draft'}, 'label': 'Check and run the draft'})
    calls = []
    def answer(prompt):
        calls.append(prompt)
        return {'kind': 'preview', 'text': story}
    monkeypatch.setattr(isolate_assistant, 'local_json', answer)
    assert planner.narrate(None, 'assemble isolate 1', {}, [], steps=steps) == {'kind': 'preview', 'text': story}
    assert len(calls) == 1


@pytest.mark.parametrize(('story', 'settings'), [
    ('As requested, I’ll use Racon for two rounds.', {}),
    ('As requested, I’ll use Racon with the installed default of eight rounds.', {}),
    ('As requested, I’ll use Racon with the installed default of two rounds.', {'count_source': 'saved setting'}),
    ('I’ll use Racon as requested.', {'mode': 'auto', 'method_source': 'installed default'}),
    ('I’ll save a draft for isolate1 with Illumina reads only.', {}),
    ('I’ll enable AWARE+ and use Racon as requested.', {}),
    ('I’ll use Racon as requested and then launch the workflow.', {}),
    ('I’ll save a HybAs draft for isolate3 and use Racon as requested.', {}),
])
def test_wrong_setting_value_source_target_or_execution_is_still_rejected(story, settings):
    assert planner._ground_prose(story, [frozen_draft(**settings)], {}) is None
