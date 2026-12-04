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


def test_misspelled_assembly_on_actual_isolate_is_a_plan(chat):
    turn, save, store = chat
    store.all.return_value = [dict(id='AFB01', mode='ont_only'), dict(id='isolate010', mode='hybrid')]
    result = turn('i need to run an assmble on isolate 1')
    assert 'HybAs assembly for AFB01' in result and 'Nanopore' in result
    assert 'CPU cores' in turn('what settings would you use?')
    updated = turn('change it to 6 cores and 12 GiB')
    assert 'AFB01' in updated and '6 CPU cores' in updated and '12,288 MB' in updated
    assert '6 CPU cores' in turn('settings')
    save.assert_not_called()
    assert 'run-new' in turn('save it')
    save.assert_called_once_with('AFB01', '', 'ont_only', '', cores=6, memory_mb=12288)


def test_typo_does_not_create_or_launch_one_of_multiple_or_missing_matches(chat):
    turn, save, store = chat
    store.all.return_value = [{'id':sid,'mode':'hybrid'} for sid in ('isolate001TB','isolate001QC','isolate010QC')]
    result = turn('Run an assmble on isolate 1')
    assert 'isolate001TB' in result and 'isolate001QC' in result and 'isolate010QC' not in result
    assert 'isolate001QC' in turn('the QC one')
    assert 'no isolate numbered 3' in turn('run an assmebly on isolate 3')
    save.assert_not_called()


def test_explicit_launch_of_saved_assembly_never_becomes_preparation(chat):
    from bactologix.lucy_dialogue import _intent
    for text in ('launch the existing assembly run', 'run the assembly draft run-abcdef', 'run assembly for existing run run-abc123'):
        assert _intent(text, {}, None, classify=False) == 'unsupported'


@pytest.mark.parametrize('msg', ['put the reads from isolate008TB together for me',
                                 'Could you put my reads together for isolate008TB?'])
def test_semantic_assembly_hint_preserves_real_identifier_without_writing(chat, msg):
    _, save, store = chat
    result = reply(store, msg, {}, save_draft=save, saved_outputs=lambda:[], intent_hint='plan')
    assert result['context']['planning'] and result['context']['sample'] == 'isolate008TB'
    assert 'save the draft?' in result['text']
    save.assert_not_called()


def test_exact_numbered_shortlist_uses_visible_position_and_preserves_plan():
    store = Mock()
    names = [f'isolate{i:03}TB' for i in range(14)] + ['isolate1','isolate1_illumina_Only']
    store.all.return_value = [dict(id=name, mode='illumina_only') for name in names]
    store.get.side_effect = lambda kind, key, default=None: default
    save = Mock(return_value='run-new')
    def ask(message, ctx):
        return reply(store, message, ctx, save_draft=save, saved_outputs=lambda:[])
    previous = {'last_run':'run-older', 'draft_edit':{'id':'run-older'}, 'last_lookup':'registered_samples'}
    first = ask('i wanna assemble isolate 1 illumina only', previous)
    assert first['context']['choices'] == ['isolate001TB','isolate1','isolate1_illumina_Only']
    assert '3. isolate1_illumina_Only' in first['text']
    assert 'draft_edit' not in first['context'] and 'last_lookup' not in first['context']
    invalid = ask('16', first['context'])
    assert '3 displayed options' in invalid['text'] and invalid['context']['choices'] == first['context']['choices']
    choice = ask('3', invalid['context'])
    assert 'isolate1_illumina_Only' in choice['text'] and 'Illumina' in choice['text']
    assert choice['context']['mode'] == 'illumina_only' and choice['context']['await'] == 'confirm'
    save.assert_not_called()
    saved = ask('save draft', choice['context'])
    assert saved['run_id'] == saved['context']['last_run'] == 'run-new'
    save.assert_called_once_with('isolate1_illumina_Only', '', 'illumina_only', '')


@pytest.mark.parametrize('utterance', ['16', 'number 16 in the list', 'use number 16 from the list'])
def test_numbered_registered_list_uses_displayed_name_not_digits(utterance):
    store = Mock()
    names = [f'isolate{i:03}TB' for i in range(14)] + ['isolate1','isolate1_illumina_Only']
    store.all.return_value = [dict(id=name, mode='illumina_only') for name in names]
    save = Mock()
    def ask(message, ctx):
        return reply(store, message, ctx, save_draft=save, saved_outputs=lambda:[])
    listing = ask('List my registered isolates', {})
    assert '16. isolate1_illumina_Only' in listing['text']
    assert ask(utterance, listing['context'])['context']['sample'] == names[15]
    explicit = ask('use isolate 16', listing['context'])
    assert 'no isolate numbered 16' in explicit['text'] and 'sample' not in explicit['context']
    save.assert_not_called()


def test_numbered_saved_output_removed_between_turns_never_shifts_the_selection():
    store = Mock()
    store.all.return_value = []
    outputs = [dict(id=f'run-{i}', sample='sample', label=f'Assembly {i}', description='AWARE off') for i in range(4)]
    save = Mock()
    def ask(message, ctx):
        return reply(store, message, ctx, save_draft=save, saved_outputs=lambda:outputs)
    first = ask('List available saved assemblies', {})
    del outputs[2]
    expired = ask('3', first['context'])
    assert 'no longer available' in expired['text'] and 'source' not in expired['context']
    assert expired['context']['choices'] == ['run-0','run-1','run-3']
    assert ask('3', expired['context'])['context']['source'] == 'run-3'
    save.assert_not_called()
