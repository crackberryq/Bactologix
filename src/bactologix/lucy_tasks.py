"""Run an ordered Lucy turn outside the Streamlit callback that receives it."""
from concurrent.futures import Future
from threading import BoundedSemaphore, Thread

_slots = BoundedSemaphore(8)


def handle(store, session, kind, payload, dispatch):
    turn_id = payload.get('request_id')
    if not isinstance(turn_id, str) or not turn_id or len(turn_id) > 160:
        raise ValueError('Lucy needs a valid message ID.')
    workspace = (str(store.home), store.channel)
    current = session.get('lucy-turn')
    if current and current['workspace'] != workspace:
        current = None
    if current and current['id'] == turn_id:
        future = current['future']
        if future.done():
            return future.result()
    else:
        if kind == 'lucy_poll':
            raise ValueError('This Lucy session has ended. Check Runs for any saved draft.')
        if current and not current['future'].done():
            raise ValueError('Lucy is still working on the previous message.')
        if not _slots.acquire(blocking=False):
            raise ValueError('Lucy is busy. Please send your message again in a moment.')
        future = Future()

        def work():
            try:
                future.set_result(dispatch(store, 'lucy_chat', payload))
            except Exception as exc:
                future.set_exception(exc)
            finally:
                _slots.release()

        try:
            Thread(target=work, name='lucy-chat', daemon=True).start()
        except RuntimeError:
            _slots.release()
            raise
        session['lucy-turn'] = {'workspace': workspace, 'id': turn_id, 'future': future}
    return {'lucy_pending': turn_id, 'keep_modal': True}
