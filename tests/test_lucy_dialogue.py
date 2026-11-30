from unittest.mock import Mock

import pytest

from bactologix import isolate_assistant, lucy_answers
from bactologix.lucy_dialogue import reply


@pytest.fixture
def chat(monkeypatch):
    store = Mock()
    samples = [{'id': s, 'mode': 'illumina_only', 'path': '/reads/'+s} for s in ('isolate008QC', 'isolate008TB')]
    store.all.return_value = samples
    store.get.side_effect = lambda kind, key, default=None: next((s for s in samples if kind == 'samples' and s['id'] == key), default)
    save = Mock(return_value='run-new')
    monkeypatch.setattr(isolate_assistant, 'local_json', Mock(side_effect=ValueError('Ollama offline')))
    context = {}
    def turn(text):
        result = reply(store, text, context, save_draft=save, saved_outputs=lambda: [])
        context.update(result['context'])
        for key in set(context) - set(result['context']):
            del context[key]
        return result['text']
    return turn, save, store


def test_create_followup_recalls_selection_and_answers_questions(chat):
    turn, save, _ = chat
    first = turn('Could you create a draft for isolate 8?')
    assert 'isolate008QC' in first and 'isolate008TB' in first
    save.assert_not_called()
    assert 'run-new' in turn('the TB one')
    save.assert_called_once_with('isolate008TB', '', 'illumina_only', '')
    assert 'isolate008TB' in turn('Which isolate did I select earlier?')
    assert 'Illumina' in turn('What read type is my selected isolate?')
    assert 'review' in turn('What can I do with my draft?')
    assert 'Illumina' in turn('What read type is my selected isolate?')
    assert 'hybrid' in turn('Tell me more')
    assert 'hybrid' in turn('Tell me more')
    save.assert_called_once()


@pytest.mark.parametrize('message', [
    'Can you tell me why I should create a HybAs draft for isolate008QC?',
    'Do not create a draft for isolate008QC',
    'What if I create a run for isolate008QC?',
    'Create a HybAs draft for isolate008QC and launch it',
    'Create a draft for isolate008QC using 2.5 cores',
    'Run the workflow for isolate008QC',
    'Create a draft for isolate008QC with BUSCO disabled',
])
def test_action_boundaries(chat, message):
    turn, save, _ = chat
    assert turn(message)
    save.assert_not_called()


def test_missing_folder_resumes_original_request_and_asks_for_mode(chat, tmp_path):
    turn, save, store = chat
    store.all.return_value = []
    (tmp_path / 'isolate008TB').mkdir()
    (tmp_path / 'isolate009QC').mkdir()
    assert 'folder' in turn('Create a HybAs draft for isolate 8')
    assert 'Which reads' in turn(str(tmp_path))
    save.assert_not_called()
    assert 'run-new' in turn('Nanopore')
    save.assert_called_once_with('isolate008TB', str(tmp_path), 'ont_only', '')


def test_scanned_folder_and_registered_list_are_distinct(chat, tmp_path):
    turn, save, _ = chat
    (tmp_path / 'isolate007').mkdir()
    assert 'isolate007' in turn(f'Scan {tmp_path}')
    result = turn('List my registered isolates')
    assert 'isolate008QC' in result and 'isolate007' not in result
    save.assert_not_called()


def test_assembly_planning_uses_known_reads_and_waits_for_save(chat):
    turn, save, _ = chat
    assert 'Which isolate' in turn('I wanna run assembly')
    response = turn('isolate008QC')
    assert 'Illumina' in response and 'save the draft?' in response
    assert 'Illumina' in turn('What read type is my selected isolate?')
    save.assert_not_called()
    assert 'run-new' in turn('yes please')
    save.assert_called_once_with('isolate008QC', '', 'illumina_only', '')


def test_plan_current_isolate_and_typo_in_explicit_draft_request(chat):
    turn, save, _ = chat
    assert 'isolate008TB' in turn('use isolate008TB')
    assert 'save the draft?' in turn('I want to assemble this isolate')
    save.assert_not_called()
    assert 'run-new' in turn('creat a run draft for isolate008TB')
    save.assert_called_once()


def test_planned_resources_survive_until_explicit_save(chat):
    turn, save, _ = chat
    assert 'save the draft?' in turn('I want to assemble isolate008QC')
    updated = turn('Use 8 cores and 16 GiB')
    assert '8 CPU cores' in updated and '16,384 MB' in updated
    save.assert_not_called()
    assert 'run-new' in turn('save it')
    save.assert_called_once_with('isolate008QC', '', 'illumina_only', '', cores=8, memory_mb=16384)


def test_polite_create_with_resources_remains_an_action(chat):
    turn, save, _ = chat
    assert 'Which isolate' in turn('Can you create a draft for isolate 8 with 8 cores?')
    assert 'run-new' in turn('the QC one')
    save.assert_called_once_with('isolate008QC', '', 'illumina_only', '', cores=8)
