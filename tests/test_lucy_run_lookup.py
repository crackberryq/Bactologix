from bactologix.ui_backend import dispatch
from test_native import workspace, installation, sample


def test_inventory_resumes_after_numbered_selection(workspace, installation, sample):
    names = ['isolate001TB','isolate1','isolate1_illumina_Only']
    for name in names:
        workspace.put('samples', name, dict(sample, id=name))
    ctx = {}
    def say(message):
        nonlocal ctx
        reply = dispatch(workspace,'lucy_chat',dict(request_id='m'+str(hash(message)),message=message,
                         context=ctx,snapshot=dict(location='Activity',controls=[])))['lucy_reply']
        ctx = reply['context']
        return reply['text']
    assert '0 saved drafts' in say('do i have any drafts waiting?')
    say('Create a HybAs draft for isolate1')
    assert '1 saved draft' in say('do i have any drafts?')
    assert '2. isolate1\n' in say('check current runs for isolate 1')
    result = say('2')
    assert 'run-' in result and 'isolate1 · hybas' in result
