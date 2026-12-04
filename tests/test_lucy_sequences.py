from bactologix import lucy_actions, sequences
from bactologix.store import Store
import pytest


def chat(store, message, ctx=None, *, controls=(), history=(), request='turn'):
    return lucy_actions.handle(store, dict(message=message, context=ctx or {}, request_id=request,
                                           snapshot={'location':'Home','controls':list(controls)}, history=list(history)),
                               None)['lucy_reply']


def fixture(store, tmp_path):
    for sid in ['S01-A', 'S01-B', 'S02']:
        store.put('samples', sid, dict(id=sid, mode='illumina_only', path=str(tmp_path)))
    for tool in ('hybas', 'basis'):
        store.put('installs', tool, dict(id=tool, tool=tool, ready=True, version={'commit':tool}))
        store.put('settings', 'active-'+tool, tool)


def test_sequence_saves_ordered_steps_and_starts_reviewed_native_target(tmp_path, monkeypatch):
    store = Store(tmp_path/'workspace')
    fixture(store, tmp_path)
    draft = chat(store, 'Create a pipeline sequence with HybAs then BaSIS for S02 and S01-A, then run it')
    assert 'HybAs → BaSIS' in draft['text'] and 'S02 runs first' in draft['text']
    assert not store.all('sequences') and not store.jobs()
    nav = {'id':'n','kind':'nav','nav':True,'native_page':'sequences','label':'Pipeline sequences'}
    reply = chat(store, 'yes', draft['context'], controls=[nav])
    sid = reply['context']['last_sequence']
    assert reply['control'] == {'op':'click','id':'n'}
    plan = store.get('sequences', sid)
    assert plan['steps'] == ['hybas', 'basis'] and plan['state'] == 'draft'
    assert [r['sample'] for r in plan['rows']] == ['S02','S01-A'] and plan['pilot']
    assert chat(store, 'yes', draft['context'])['context']['last_sequence'] == sid
    assert len(store.all('sequences')) == 1
    history = [dict(op='click',label='Pipeline sequences',outcome='Opened Pipeline sequences')]
    start = {'kind':'button','id':'yes','native_action':'sequence-start','label':'Start sequence',
             'sequence_id':sid,'requires_confirmation':True}
    bound = chat(store, 'yes', reply['context'], controls=[dict(start,id='wrong',sequence_id='sequence-other'),start], history=history)
    assert bound['control'] == {'op':'click','id':'yes'}
    assert not store.jobs() and store.get('sequences',sid)['state'] == 'draft'
    monkeypatch.setattr('bactologix.engine.launch_worker', lambda _: None)
    with pytest.raises(ValueError,match='Another window'):
        sequences.control(store,sid,'start',revision=0)
    sequences.control(store,sid,'start',revision=plan['revision'])
    history.append({'native_action':'sequence-start','sequence_id':sid,'outcome':'Sequence updated.'})
    observed = chat(store,'yes',bound['context'],history=history)
    assert sid in observed['text'] and 'active' in observed['text'] and 'control' not in observed
    assert not store.jobs()


def test_sequence_collects_stages_and_strict_sample_identity(tmp_path):
    store = Store(tmp_path/'workspace')
    fixture(store, tmp_path)
    ctx = chat(store,'create a pipeline')['context']
    assert 'could not map every' in chat(store,'HybAs then other',ctx)['text']
    samples = chat(store,'HybAs then BaSIS',ctx)
    assert 'Which registered samples' in samples['text']
    ambiguous = chat(store,'isolate 1, S02',samples['context'])
    assert '1. S01-A' in ambiguous['text'] and '2. S01-B' in ambiguous['text']
    ready = chat(store,'2',ambiguous['context'])
    assert 'S01-B, S02' in ready['text']
    cancelled = chat(store,'cancel',ready['context'])
    assert 'sequence_builder' not in cancelled['context'] and not store.all('sequences')
    unknown = chat(store,'create a pipeline with HybAs for S02 and not-registered')
    assert 'could not match' in unknown['text'] and not store.all('sequences')


def test_sequence_explicit_sample_and_stage_order_and_cancelled_launch(tmp_path):
    store = Store(tmp_path/'workspace')
    fixture(store, tmp_path)
    preview = chat(store, "Create a pipeline for S02 and S01-A using HybAs then BaSIS, then run it")
    assert 'HybAs → BaSIS' in preview['text'] and 'S02, S01-A' in preview['text']
    reply = chat(store, "don't run it", preview['context'])
    assert not reply['context']['sequence_builder']['start']
    saved = chat(store, 'yes', reply['context'])
    sid = saved['context']['last_sequence']
    assert sid in saved['text'] and store.get('sequences', sid)['state'] == 'draft'
    from bactologix.sequences import control
    control(store,sid,'delete')
    retry = chat(store, 'yes', reply['context'])
    assert 'has since been removed' in retry['text'] and not store.all('sequences')


@pytest.mark.parametrize('request_text', [
    'can we build  pipeline', "let’s make a new pipeline", 'could you help me set up a pipeline?',
    'pipeline sequnce', 'pipeline seqeunce',
])
def test_sequence_informal_create_offline(tmp_path, monkeypatch, request_text):
    store = Store(tmp_path/'workspace')
    monkeypatch.setattr('bactologix.isolate_assistant.local_json',
                        lambda *_: pytest.fail('Starting a sequence should work offline.'))
    reply = chat(store, request_text)
    assert 'Which pipelines should run, and in what order?' in reply['text']
    assert reply['context']['sequence_builder']['await'] == 'steps'
    assert 'control' not in reply and not store.all('sequences') and not store.jobs()


def test_sequence_topic_resumes_current_step(tmp_path, monkeypatch):
    store = Store(tmp_path/'workspace')
    fixture(store, tmp_path)
    monkeypatch.setattr('bactologix.isolate_assistant.local_json',
                        lambda *_: pytest.fail('Resuming a sequence should work offline.'))
    first = chat(store, 'can we build  pipeline', request='first')
    again = chat(store, 'pipeline sequnce', first['context'], request='next')
    assert first['context']['sequence_builder'] == again['context']['sequence_builder']
    samples = chat(store, 'HybAs then BaSIS', again['context'])
    assert chat(store, 'pipeline sequence', samples['context'])['text'] == samples['text']
    which = chat(store, 'isolate 1, S02', samples['context'])
    repeat = chat(store, 'pipeline sequence', which['context'])
    assert '1. S01-A' in repeat['text'] and '2. S01-B' in repeat['text']
    preview = chat(store, '2', repeat['context'])
    reviewed = chat(store, 'pipeline sequence', preview['context'])
    assert 'HybAs → BaSIS for S01-B, S02' in reviewed['text']
    assert reviewed['text'] == preview['text'] and not store.all('sequences') and not store.jobs()
    # A topic break after a save offer cannot approve it or give a later turn a stale confirmation.
    transition = chat(store, 'anyway', {**reviewed['context'], 'sample':'S02', 'last_run':'run-old',
                                       'await':'confirm', 'draft':'hybas', 'run_management':{'action':'delete'}})
    assert transition['context'] == {'sample':'S02', 'last_run':'run-old'}
    assert transition['text'] == 'What would you like to work on next?' and transition['cancel_run_review']
    assert 'control' not in transition and not store.all('sequences') and not store.jobs()


def test_launch_shorthand_binds_exact_saved_sequence_across_native_review(tmp_path):
    store = Store(tmp_path/'workspace')
    fixture(store, tmp_path)
    first = sequences.save_inputs(store, [{'sample':'S02'}], ['hybas'], True)['id']
    second = sequences.save_inputs(store, [{'sample':'S01-A'}], ['hybas'], True)['id']
    context = {'last_sequence':first, 'last_subject':'sequence'}
    nav = {'id':'nav', 'label':'Pipeline sequences', 'nav':True, 'native_page':'sequences'}
    start = [{'id':sid, 'native_action':'sequence-start', 'sequence_id':sid, 'requires_confirmation':True}
             for sid in (first, second)]
    for request, expected in [('run the sequence', first), ('can we run the sequence?', first),
                              ('help me run the sequence', first), ('run '+second, second)]:
        reply = chat(store, request, context, controls=[nav])
        assert reply['control']['id'] == 'nav' and reply['context']['last_sequence'] == expected
        review = chat(store, request, reply['context'], controls=start,
                      history=[{'label':'Pipeline sequences', 'outcome':'Opened sequences'}])
        assert review['control']['id'] == expected and 'sequence_builder' not in review['context']
    for article in ('a', 'a new'):
        preview = chat(store, f'Can we run {article} sequence with HybAs for S02?', context)
        assert preview['context']['sequence_builder']['start'] and 'Save this sequence draft?' in preview['text']
        again = chat(store, 'run the sequence', preview['context'])
        assert 'Save this sequence draft?' in again['text'] and 'control' not in again
    missing = chat(store, 'run sequence-missing', context, controls=start)
    assert 'could not find' in missing['text'] and 'control' not in missing
    assert len(store.all('sequences')) == 2 and not store.jobs()
