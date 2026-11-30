from bactologix.lucy_view_answer import answer


def test_read_log_quotes_actual_text_and_requires_a_matching_view():
    text = 'Job log\nPreparing inputs\nStage 4\nWarning: missing optional result'
    log = {'location': 'Job log', 'text': text}
    reply = answer('Show the warnings in this log', log)
    assert 'Stage 4\nWarning: missing optional result' in reply
    assert 'Preparing inputs' not in reply
    assert answer('Show the job log', {'location': 'Samples', 'text': 'Your isolates'}) is None
    assert answer('Read the log for run-zzz', log) is None


def test_visible_screen_readback_respects_bound_and_ignores_action_requests():
    snapshot = {'location': 'Settings', 'text': 'CPU limit\n' + '8 available cores. ' * 600}
    assert 'CPU limit' in answer('What is on this screen?', snapshot)
    assert len(answer('Read this page', snapshot)) < 2050
    assert answer('Change my CPU limit', snapshot) is None
