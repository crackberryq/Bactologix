"""Exercise the same asynchronous dispatch and session diagnostics as Lucy chat."""
from contextlib import contextmanager
import json
from uuid import uuid4


@contextmanager
def session(mode, app_path, timeout):
    from bactologix import lucy_tasks, lucy_diagnostics, lucy_provider, isolate_assistant, lucy_plan_review, ui_backend, lucy_credentials
    from bactologix.store import Store
    from bactologix.ui_backend import dispatch
    import os
    store = Store(os.environ['BACTOLOGIX_DEV_HOME'])
    state, turns, context = {}, [], {}
    cid = uuid4().hex
    log = lucy_diagnostics.session_log(state, store)

    def deny(*args, **kwargs):
        raise RuntimeError('This test does not permit that provider.')
    lucy_provider._open = deny
    lucy_credentials.retrieve = deny
    lucy_plan_review._execute = deny
    ui_backend._create_run_drafts = deny
    if mode == 'basic':
        isolate_assistant._ollama_post = deny

    def ask(message):
        request = uuid4().hex
        start = log.total
        data = dict(message=message, request_id=request, origin_turn_id=request, conversation_id=cid,
                    context=dict(context), history=[], snapshot={'location':'Activity','controls':[]})
        if mode == 'local':
            data.update(plan_mode=True, workspace_guided=True, turns=turns[-12:])
        lucy_tasks.handle(store,state,'lucy_chat',data,dispatch)
        result = state['lucy-turn']['future'].result(timeout=timeout)
        reply = result['lucy_reply']
        text = reply.get('text','')
        if not reply.get('screen_observation'):
            if isinstance(reply.get('context'),dict):
                context.clear()
                context.update(reply['context'])
            turns.extend([dict(role='user',content=message),dict(role='assistant',content=text[:1800])])
        trace = []
        for raw in log.snapshot()[0]:
            event = json.loads(raw)
            if event['seq'] <= start:
                continue
            # Keep timing and routing evidence. Do not export prompts, settings,
            # identifiers, credentials or full internal events.
            trace.append({k:event[k] for k in ('event','handler','provider','model','stage','kind',
                         'duration_ms','status','error_type','route','reason','dialogue_kept',
                         'controls_kept','descriptions_kept','prompt_bytes','prompt_fits','earlier_dialogue_omitted') if k in event and isinstance(event[k],(str,int,bool))})
        calls = [e for e in trace if e['event']=='model_call']
        route = reply.get('route') or (calls[-1].get('provider','unknown') if calls else 'basic')
        return dict(text=text,route=route,status='done',trace=trace,model_attempts=len(calls),
                    model_returns=sum(e['event']=='model_call_finished' and e.get('status')=='returned' for e in trace),
                    proposal=any(reply.get(k) for k in ('control','plan_review','run_review')))
    yield ask
