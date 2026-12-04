import pytest

from bactologix import engine, lucy_run_lifecycle as lifecycle
from bactologix.ui_backend import dispatch
from test_native import installation, sample, workspace


@pytest.fixture
def draft(workspace, installation, sample):
    answer = dispatch(workspace, 'lucy_chat', {
        'message': 'Create a HybAs draft for sample', 'context': {}, 'request_id': 'example'
    })['lucy_reply']
    return workspace.get('runs', answer['run_id'])


@pytest.mark.parametrize(('message', 'action'), [
    ('ok run the draft', 'run'), ('now check enviroments', 'check-environments'),
    ('validate run', 'dry-run'), ('could you check the environments for my saved draft?', 'check-environments'),
    ('how do I run the draft?', None), ('what happens if I validate run?', None),
    ('confirm', None), ('do I need to check environments?', None),
    ('run it and delete the run', None), ('run the analysis on isolate XY', None),
])
def test_only_explicit_workflow_command(message, action):
    assert lifecycle.action_for(message) == action


def test_saved_run_target_and_validation_gates(workspace, draft):
    rid = draft['id']
    ctx = {'last_run': rid}
    decoy = {'id': 'c1', 'kind': 'button', 'run_id': 'run-elsewhere', 'run_action': 'dry-run',
             'requires_confirmation': True}
    nav = {'id': 'c2', 'kind': 'button', 'run_id': rid, 'run_action': 'open'}
    snapshot = {'controls': [decoy, nav]}
    for text in ('ok run the draft', 'now check enviroments'):
        result = lifecycle.answer(workspace, text, ctx, snapshot)
        assert 'needs successful native validation' in result['text'] and rid in result['text']
        assert 'control' not in result
    assert lifecycle.answer(workspace, 'validate run', ctx, snapshot)['control'] == {'op': 'click', 'id': 'c2'}
    only_decoy = lifecycle.answer(workspace, 'validate run', ctx, {'controls': [decoy]})
    assert 'control' not in only_decoy and only_decoy['run_id'] == rid
    button = dict(decoy, id='c7', run_id=rid)
    assert lifecycle.answer(workspace, 'validate run', ctx, {'controls': [decoy, button]})['control']['id'] == 'c7'
    unchecked = dict(button, requires_confirmation=False)
    assert 'control' not in lifecycle.answer(workspace, 'validate run', ctx, {'controls': [unchecked]})
    workspace.put('run_visibility', rid, {'id': rid, 'archived': True})
    assert 'archived' in lifecycle.answer(workspace, 'validate run', ctx, snapshot)['text']
    assert not workspace.jobs()


def test_action_receipt_is_bound_to_run_operation_and_job(workspace, draft, monkeypatch):
    rid, ctx = draft['id'], {'last_run': draft['id']}
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    native = dispatch(workspace, 'workflow', {'ids': [rid], 'action': 'dry-run', 'draft_generation': 0})
    jid = native['workflow_job_id']
    receipt = {'run_id': rid, 'run_action': 'dry-run', 'job_id': jid}
    def inspect(record):
        result = lifecycle.answer(workspace, 'validate run', ctx, {}, [record])
        assert 'control' not in result
        return result['text']
    result = inspect(receipt)
    assert jid in result and rid in result and 'queued' in result and 'passed' not in result
    for wrong in ({'run_id': 'run-decoy'}, {'run_action': 'run'}, {'job_id': 'job-unknown'}):
        assert 'couldn’t verify' in inspect({**receipt, **wrong})
    existing = lifecycle.answer(workspace, 'validate run', ctx, {})
    assert jid in existing['text'] and 'control' not in existing
    assert len(workspace.jobs()) == 1


def test_changed_generation_rejects_native_submission(workspace, draft, monkeypatch):
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    workspace.put('runs', draft['id'], {**draft, 'draft_generation': 1})
    with pytest.raises(ValueError, match='saved draft changed'):
        dispatch(workspace, 'workflow', {'ids': [draft['id']], 'action': 'dry-run', 'draft_generation': 0})
    assert not workspace.jobs()


def test_run_it_offers_individual_checks_or_all_three(workspace, draft):
    rid = draft['id']
    def say(text, context, controls):
        return dispatch(workspace, 'lucy_chat', {'message':text, 'context':context, 'request_id':'m'+str(hash(text)),
                        'snapshot':{'controls':controls, 'run_id':rid}})['lucy_reply']
    result = say('run it', {}, [])
    assert rid in result['text'] and 'check environments' in result['text'] and 'do all three' in result['text']
    choice = {'id':'c8', 'kind':'button', 'run_action':'start-checked-run', 'run_id':rid, 'requires_confirmation':True}
    assert say('do all three', result['context'], [choice])['control']['id'] == 'c8'
    assert say('just the first step', result['context'], [dict(choice, run_action='dry-run', id='c4')])['control']['id'] == 'c4'
    assert not workspace.jobs()
    workspace.put('runs', rid, dict(draft, draft_generation=1))
    stale = say('do all three', result['context'], [choice])
    assert 'changed' in stale['text'] and 'control' not in stale


def test_preflight_chain_orders_real_jobs_and_rechecks_environment(workspace, draft, monkeypatch):
    from bactologix import readiness, run_preflight_chain as chain
    from bactologix.store import Store
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    rid, token = draft['id'], 'a'*32
    record = chain.start(workspace, rid, 0, token)
    validation, check, launch = record['jobs']
    assert chain.start(workspace, rid, 0, token) == record
    assert len(workspace.jobs()) == 3
    # Reordering the native queue cannot change the dependency order.
    with workspace.connect() as db:
        db.execute('UPDATE job_queue SET position=0 WHERE job_id=?', (launch,))
    first = workspace.claim()
    assert first['id'] == validation and not workspace.claim()
    chain.check_stage(workspace, draft, first)
    workspace.update_job(validation, status='succeeded')
    second = workspace.claim()
    assert second['id'] == check and not workspace.claim()
    chain.check_stage(workspace, draft, second)
    folder = workspace.home / 'envs' / 'example'
    receipt = {'id':rid, 'job':check, 'status':'checked', 'identity':readiness.identity(workspace, draft),
               'rows':[{'name':'example', 'path':str(folder)}]}
    workspace.put('run_environment_checks', rid, receipt)
    workspace.update_job(check, status='succeeded')
    # Restart the application between the two checks and actual execution.
    restarted = Store(workspace.home)
    final = restarted.claim()
    assert final['id'] == launch
    with pytest.raises(ValueError, match='missing or incomplete'):
        chain.check_stage(restarted, draft, final)
    (folder / 'conda-meta').mkdir(parents=True)
    (folder / 'conda-meta/history').touch()
    folder.with_suffix('.env_setup_done').touch()
    chain.check_stage(restarted, draft, final)
    restarted.put('run_environment_checks', rid, dict(receipt, job='job-other'))
    with pytest.raises(ValueError, match='no longer current'):
        chain.check_stage(restarted, draft, final)
    with pytest.raises(ValueError, match='revision has changed'):
        chain.check_stage(restarted, dict(draft, draft_generation=1), final)
    observed = lifecycle.answer(restarted, 'do all three', {'last_run':rid}, {}, [
        {'run_action':'start-checked-run','run_id':rid,'job_id':validation}])
    assert all(jid in observed['text'] for jid in record['jobs']) and 'Execution' in observed['text']
    assert lifecycle.answer(restarted, 'check run chain status', {'last_run':rid})['text'] == observed['text']


@pytest.mark.parametrize('terminal', ['failed', 'cancelled', 'interrupted'])
def test_failed_preflight_never_claims_execution_after_restart(workspace, draft, monkeypatch, terminal):
    from bactologix import run_preflight_chain as chain
    from bactologix.store import Store
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    record = chain.start(workspace, draft['id'], 0, 'b'*32)
    first, second, third = record['jobs']
    assert workspace.claim()['id'] == first
    workspace.update_job(first, status=terminal)
    restarted = Store(workspace.home)
    assert restarted.claim() is None
    assert all(restarted.job(jid)['status'] == 'cancelled' for jid in (second, third))
    assert chain.start(restarted, draft['id'], 0, 'b'*32)['jobs'] == record['jobs']
    assert len(restarted.jobs()) == 3


def test_cancel_waiting_step_stops_the_entire_chain(workspace, draft, monkeypatch):
    from bactologix import run_preflight_chain as chain
    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    first, second, third = chain.start(workspace, draft['id'], 0, 'c'*32)['jobs']
    workspace.cancel(second)
    assert workspace.claim() is None
    assert [workspace.job(jid)['status'] for jid in (first, second, third)] == ['cancelled']*3


def test_checked_chain_drives_the_normal_workflow_executor(workspace, installation, sample, monkeypatch):
    from bactologix import run_preflight_chain, runs

    monkeypatch.setattr(engine, 'launch_worker', lambda store: None)
    monkeypatch.setattr(engine, 'find_conda', lambda store: '/fixture/conda')
    run = runs.create_run(workspace, 'hybas', sample, 'threads: 1\nrun_kraken: false\n')
    record = run_preflight_chain.start(workspace, run['id'], 0, 'd'*32)
    commands = []
    class Context:
        store = workspace
        def write(self, text): pass
        def check_cancel(self): pass
        def command(self, argv, **kwargs):
            commands.append(argv)
            if '--list-conda-envs' in argv:
                kwargs['stdout'].write('environment\tcontainer\tlocation\n')
    ctx = Context()
    for job_id in record['jobs']:
        ctx.job = workspace.claim()
        assert ctx.job['id'] == job_id
        runs.execute_workflow(ctx)
        workspace.update_job(job_id, status='succeeded')
    assert '--dry-run' in commands[0] and '--list-conda-envs' in commands[1]
    assert any(str(arg).endswith('run_existing.py') for arg in commands[2])
    assert len(commands) == 3 and workspace.get('runs', run['id'])['completed']
    assert workspace.get('run_environment_checks', run['id'])['job'] == record['jobs'][1]
