from bactologix import isolate_assistant, lucy_answers
from bactologix.store import Store


def test_read_mode_followup_explains_registered_mode_without_model(tmp_path, monkeypatch):
    store = Store(tmp_path / 'ws')
    store.put('samples', 'QC8', {'id': 'QC8', 'mode': 'illumina_only', 'path': '/my/input/QC8'})
    monkeypatch.setattr(isolate_assistant, 'local_json', lambda *_: (_ for _ in ()).throw(AssertionError()))
    ctx = {'sample': 'QC8'}
    question = 'What read type does my selected isolate use?'
    first = lucy_answers.answer(store, question, ctx)
    assert 'QC8' in first and 'Illumina only' in first
    second = lucy_answers.answer(store, 'tell me more', dict(ctx, last_question=question))
    assert 'Illumina only' in second and 'Nanopore for long reads' in second
    assert 'no matching sample registration' in lucy_answers.answer(store, question, dict(ctx, root='/another/root'))


def test_local_model_selects_facts_and_never_supplies_a_success_message(tmp_path, monkeypatch):
    store = Store(tmp_path / 'ws')
    run = {'id': 'run-xyz', 'sample': {'id': 'QC8'}, 'cores': 8, 'memory_mb': 16384}
    store.put('runs', run['id'], run)
    store.put('run_visibility', run['id'], {'archived': True})
    def model(prompt):
        assert 'run-xyz' not in prompt
        return {'answer': 'I started a new job.', 'topics': ['status', {}, 'launch', 'where', 'settings']}
    monkeypatch.setattr(isolate_assistant, 'local_json', model)
    text = lucy_answers.answer(store, 'Give me the particulars.', {'last_run': run['id']})
    assert 'archived' in text and 'run-xyz' in text and '16,384 MB' in text
    assert 'started' not in text and not store.jobs()
    assert 'no longer' in lucy_answers.answer(store, 'Give me the particulars.', {'last_run': 'gone'})


def test_offline_and_unknown_questions(tmp_path, monkeypatch):
    def offline(prompt):
        raise ValueError('offline')
    monkeypatch.setattr(isolate_assistant, 'local_json', offline)
    store = Store(tmp_path / 'ws')
    assert 'review the read mode' in lucy_answers.answer(store, 'What can I do with my draft?', {})
    assert 'Which isolate' in lucy_answers.answer(store, 'Where are the input files located?', {})
    assert 'Which would you like' in lucy_answers.answer(store, 'Rank every genome in Europe', {})
    assert 'haven’t saved' in lucy_answers.answer(store, 'Where can I find my last run?', {})


def test_model_explains_setup_in_its_own_words_with_verified_evidence(tmp_path, monkeypatch):
    store = Store(tmp_path / 'ws')
    ctx = {'last_question': 'Which Medaka model should I pick?', 'last_answer': 'You can specify the model.'}
    def explain(prompt):
        assert 'You can specify the model.' in prompt and 'previous_question' in prompt
        return {'topics': [], 'explanation': 'If you leave the model blank, selection uses the ONT basecaller metadata. Do you already have an explicit model in mind?',
                'evidence': [{'source': 'medaka', 'quote': 'Blank requests selection from ONT basecaller metadata'}]}
    monkeypatch.setattr(isolate_assistant, 'local_json', explain)
    text = lucy_answers.answer(store, 'Tell me more', ctx)
    assert 'Do you already have an explicit model in mind?' in text and 'Settings help' in text
    assert not store.jobs()


def test_unsupported_quote_or_action_claim_falls_back_to_editor_help(tmp_path, monkeypatch):
    store = Store(tmp_path / 'ws')
    def response(text, quote):
        return {'topics': [], 'explanation': text, 'evidence': [{'source': 'aware', 'quote': quote}]}
    for candidate in [response('Your analysis is already running.', 'This phrase does not exist'),
                      response('I’ve saved the assembly and queued the requested reports.', 'Assembly runs the complete workflow.')]:
        monkeypatch.setattr(isolate_assistant, 'local_json', lambda _, r=candidate: r)
        text = lucy_answers.answer(store, 'Explain the AWARE endpoint', {})
        assert text.startswith('Assembly runs the complete workflow.')
        assert candidate['explanation'] not in text


def test_planning_reflects_overrides_and_defaults_instead_of_old_run(tmp_path, monkeypatch):
    store = Store(tmp_path / 'ws')
    store.put('resource_defaults', 'hybas', {'cores': 2, 'memory_mb': 10240})
    store.put('runs', 'run-old', {'id': 'run-old', 'cores': 24, 'memory_mb': 65536})
    ctx = {'planning': True, 'mode': 'ont_only', 'last_run': 'run-old', 'resources': {'cores': 6}}
    assert '6 CPU cores and 10,240 MB' in lucy_answers.answer(store, 'How much memory is set for this draft?', ctx)
    assert 'planned draft uses Nanopore only' in lucy_answers.answer(store, 'What read type is this?', ctx)
    assert '24 CPU cores' in lucy_answers.answer(store, 'What memory did my previous draft use?', ctx)


def test_readback_uses_frozen_settings_or_unsaved_plan_defaults(tmp_path):
    store = Store(tmp_path / 'ws')
    store.put('configs', 'hybas', 'polish_mode: auto')
    store.put('runs', 'run-old', {'id': 'run-old', 'tool': 'hybas', 'config': 'polish_mode: none'})
    ctx = {'planning': True, 'draft': 'hybas', 'last_run': 'run-old'}
    assert 'polish_mode = auto' in lucy_answers.answer(store, 'What polishing is my plan configured for?', ctx)
    assert 'polish_mode = none' in lucy_answers.answer(store, 'What polishing was my previous run configured for?', ctx)
