from bactologix.lucy_sample_form import sample_form_step


def form():
    return {'location': 'Add a sample', 'controls': [
        {'id': 'c1', 'kind': 'field', 'label': 'Sample ID', 'value': ''},
        {'id': 'c2', 'kind': 'field', 'label': 'Input folder', 'value': ''},
        {'id': 'c3', 'kind': 'select', 'label': 'Read mode', 'value': 'hybrid',
         'options': [{'label': 'Illumina only', 'value': 'illumina_only'}]},
        {'id': 'c4', 'kind': 'button', 'label': 'Register sample'},
    ]}


def test_fill_compound_answer_using_native_controls_only():
    for message, path in [
            (r'AFB01, C:\Study\My Results\AFB01, Illumina only', r'C:\Study\My Results\AFB01'),
            ('AFB01 from "/tmp/My Samples" using short reads', '/tmp/My Samples'),
            ('My sample is AFB01, the folder is "/tmp/Set A, Rep 2", use Illumina', '/tmp/Set A, Rep 2')]:
        snapshot = form()
        history = []
        for row, value in zip(snapshot['controls'], ('AFB01', path, 'illumina_only')):
            assert sample_form_step(message, snapshot, history) == {'op': 'set', 'id': row['id'], 'value': value}
            row['value'] = value
            history.append({'op':'set', 'label':row['label'], 'outcome':'field changed'})
        assert sample_form_step(message, snapshot, history)['op'] == 'answer'


def test_single_replies_and_only_in_active_sample_dialog():
    snapshot = form()
    assert sample_form_step('AFB01', snapshot, [])['value'] == 'AFB01'
    assert sample_form_step(r'The folder is \\server\Share A', snapshot, [])['value'] == r'\\server\Share A'
    assert sample_form_step('Use Nanopore', snapshot, [])['value'] == 'ont_only'
    for text in ('Register sample', 'yes.', 'close', 'how do I add samples?', 'open Jobs'):
        assert sample_form_step(text, snapshot, []) is None
    snapshot['location'] = 'Runs'
    assert sample_form_step('AFB01', snapshot, []) is None


def test_concurrent_edit_and_conflicting_ids_need_clarification():
    snapshot = form()
    snapshot['controls'][0]['value'] = 'AFB09'
    assert sample_form_step('AFB01', snapshot, [{'op':'set','label':'Sample ID'}])['op'] == 'answer'
    assert sample_form_step('AFB01, AFB02', snapshot, [])['op'] == 'answer'
