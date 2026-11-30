import pytest

from bactologix import isolate_assistant, lucy_sample_inventory
from bactologix.ui_backend import dispatch
from test_native import workspace


def ask(store, message, *, context=None, controls=(), location='Home', history=()):
    return dispatch(store, 'lucy_chat', {
        'request_id': 'inventory-turn', 'message': message, 'context': context or {},
        'snapshot': {'location': location, 'text': 'Visible mock count: 500', 'controls': list(controls)},
        'history': list(history),
    })['lucy_reply']


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail('This request must work offline without an LLM')
    monkeypatch.setattr(isolate_assistant, 'local_json', fail)


@pytest.mark.parametrize('message', [
    'how many isolates do i have as registered samples',
    'how many registered samples do i have?', 'What is the registered sample count?',
])
def test_count_uses_only_live_register(workspace, tmp_path, message):
    ctx = {'root':str(tmp_path), 'choices':['folder-one', 'folder-two'], 'sample':'previous'}
    for i in range(3):
        workspace.put('samples', f'input-{i}', {'id': f'input-{i}'})
    workspace.put('runs', 'stale-record', {'sample':{'id':'old-isolate'}})
    result = ask(workspace, message, context=ctx)
    assert result['text'] == 'You have 3 registered samples in this workspace.'
    names = ask(workspace, 'Which ones?', context=result['context'])
    assert names['text'].splitlines()[1:] == ['1. input-0', '2. input-1', '3. input-2']
    assert result['context']['sample'] == 'previous' and result['context']['root'] == str(tmp_path)


def test_filtered_count_is_not_the_total_and_count_updates(workspace):
    assert '0 registered samples' in ask(workspace, 'How many samples?')['text']
    workspace.put('samples', 's1', {'id':'s1'})
    assert '1 registered sample in' in ask(workspace, 'How many samples?')['text']
    assert lucy_sample_inventory.answer(workspace, 'How many hybrid samples?', {}, {}, []) is None
    answer = lucy_sample_inventory.answer(workspace, 'How many hybrid samples?', {}, {}, [],
                                          intent_hint='count_samples')
    assert '1 registered sample' not in answer['text']


def test_sample_registration_navigates_and_stops_at_form(workspace):
    home = [{'id':'n','kind':'nav','label':'Samples'}]
    samples = [{'id':'a','kind':'button','label':'Add sample'}]
    fields = [{'id':k,'kind':'text','label':k} for k in ('Sample ID','Input folder')]
    goal = 'add samples'
    pending = {'await':'confirm','draft':'hybas','planning':True,'choices':['s1'], 'sample':'s1'}
    step = ask(workspace, goal, controls=home, context=pending)
    assert step['context']['sample'] == 's1'
    assert not {'await','draft','planning','choices'} & step['context'].keys()
    assert step['control'] == {'id':'n','op':'click'}
    history = [dict(step['control'], label='Samples', outcome='Opened Samples')]
    step = ask(workspace, goal, controls=samples, context=step['context'], history=history, location='Samples')
    assert step['control'] == {'id':'a','op':'click'}
    history.append(dict(step['control'], label='Add sample', outcome='Opened Add a sample'))
    result = ask(workspace, goal, controls=fields, context=step['context'], history=history, location='Add a sample')
    assert 'control' not in result and 'sample ID' in result['text'] and 'Illumina' in result['text']
    assert 'registration_goal' not in result['context']
    assert not workspace.all('samples')
    assert ask(workspace, goal, controls=fields, location='Add a sample')['text'] == result['text']


def test_semantic_registration_resumes_without_reclassifying(workspace):
    goal = 'Bring me to the place to connect another input'
    original = lucy_sample_inventory.answer(workspace, goal, {}, {
        'controls':[{'label':'Samples','kind':'nav','id':'nav'}]}, [], intent_hint='add_samples')
    after_nav = ask(workspace, goal, controls=[{'label':'Add sample','kind':'button','id':'add'}],
                    context=original['context'], history=[dict(label='Samples',outcome='Opened Samples')])
    assert after_nav['control']['id'] == 'add'


def test_register_sample_uses_native_submit_and_observed_receipt(workspace):
    fields = [
        {'id':'sid','kind':'text','label':'Sample ID','value':'AFB01'},
        {'id':'root','kind':'text','label':'Input folder','value':'/tmp/AFB01'},
        {'id':'mode','kind':'select','label':'Read mode','value':'hybrid'},
        {'id':'submit','kind':'button','label':'Register sample','requires_confirmation':True},
    ]
    result = ask(workspace, 'Register sample', controls=fields, location='Add a sample')
    assert result['control'] == {'op':'click','id':'submit'}
    receipt = 'Sample registered.'
    outcome = ask(workspace, 'Register sample', context=result['context'], location='Samples',
                  history=[dict(result['control'], label='Register sample', outcome=receipt)])
    assert receipt in outcome['text'] and 'control' not in outcome


def test_count_then_numbered_register_list_selects_from_exact_display(workspace):
    for i in range(53):
        name = f'sample-{i:03}'
        workspace.put('samples', name, {'id': name, 'mode':'illumina_only'})
    count = ask(workspace, 'How many samples?', context={'root':'/previous-scan', 'choices':['folder']})
    assert count['context']['choices'] == ['folder']
    listing = ask(workspace, 'List them', context=count['context'])
    assert '50. sample-049' in listing['text'] and 'first 50 of 53' in listing['text']
    assert 'root' not in listing['context']
    invalid = ask(workspace, '51', context=listing['context'])
    assert '50 displayed options' in invalid['text']
    choice = ask(workspace, 'number 50 in the list', context=invalid['context'])
    assert choice['context']['sample'] == 'sample-049'
    assert not workspace.all('runs') and not workspace.jobs()
