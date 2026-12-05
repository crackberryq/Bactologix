"""Desktop Lucy preferences and a dedicated settings callback outside the chat command bus."""
from contextlib import contextmanager
import re

from . import isolate_assistant, lucy_capacity, lucy_credentials, lucy_provider

LOCAL = ('ollama', 'assisted')
PROVIDERS = ('offline', *LOCAL, 'openai')
PREFERENCE = 'lucy-chat-provider'


class _InputError(ValueError):
    """A validated, public explanation of a settings input error."""


def _selection(store):
    value = store.get('settings', PREFERENCE)
    if value in PROVIDERS:
        return value, True
    return ('ollama' if isolate_assistant.model_settings().enabled else 'offline'), False


def public_settings(store):
    provider, configured = _selection(store)
    status = lucy_credentials.status()
    result = {'provider': provider, 'configured': configured, 'saved': status['saved'],
              'available': status['available'], 'detail': status['detail']}
    if provider in LOCAL:
        result['capacity'] = lucy_capacity.status(store)
    return result


def planner(store, *, provider=None):
    if provider is None:
        provider, _ = _selection(store)
    if provider == 'openai':
        model = lucy_provider.DEFAULT_OPENAI_MODEL
        settings = isolate_assistant.ModelSettings(model, 16384)
        return lucy_provider.Planner('openai', 'OpenAI', settings)
    if provider == 'offline':
        settings = isolate_assistant.ModelSettings('off', isolate_assistant.DEFAULT_CONTEXT,
                                                 'Lucy is in offline mode. Choose a provider in Lucy settings for model chat.')
        return lucy_provider.Planner('off', 'Offline', settings)
    return lucy_provider.Planner('ollama', 'Ollama', isolate_assistant.model_settings())


def _cloud_question(store, payload):
    # Consent applies only to this standalone message. Never pass this through
    # the chat planner, the command catalogue, or an existing approval record.
    if store.channel != 'dev' or _selection(store)[0] != 'assisted':
        raise ValueError('Select Assisted in Lucy settings to ask OpenAI a single question.')
    allowed = {'cloud_question', 'message', 'request_id', 'conversation_id', 'origin_turn_id', 'context'}
    if payload['cloud_question'] is not True or set(payload) - allowed or payload.get('context', {}) != {}:
        raise ValueError('Review and send just this question with Ask cloud.')
    message = payload.get('message')
    if not isinstance(message, str) or not message.strip() or len(message) > 2000:
        raise ValueError('Review a question of up to 2,000 characters.')
    if not isinstance(payload.get('request_id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', payload['request_id']):
        raise ValueError('Send the question again with a new message ID.')
    try:
        reply = lucy_provider.ask_cloud(message)
    except lucy_provider.ProviderError as exc:
        reply = {'text': str(exc), 'retryable': True}
    return {'lucy_reply': reply, 'keep_modal': True}


@contextmanager
def desktop(store, payload):
    """Bind local capacity and the chosen provider in the actual dispatching thread."""
    with lucy_capacity.workspace(store):
        if store.channel == 'dev' and lucy_provider.current() is None:
            selected, _ = _selection(store)
            if payload.get('expected_provider', selected) != selected:
                raise ValueError('Lucy settings changed. Check the selected level before sending your message again.')
            with lucy_provider.active(planner(store, provider=selected)):
                yield
        else:
            yield


def chat(store, payload, make_drafts):
    from . import lucy_actions
    with desktop(store, payload), lucy_provider.track_route() as turn:
        if 'cloud_question' in payload:
            result = _cloud_question(store, payload)
        else:
            result = lucy_actions.handle(store, payload, make_drafts)
        if store.channel != 'dev' or 'lucy_reply' not in result:
            return result
        reply = dict(result['lucy_reply'], route=turn['route'])
        blocked = turn['route'] in ('sleeping', 'busy')
        if blocked and turn['message'] not in reply.get('text', ''):
            reply['text'] = (reply.get('text', '') + '\n\n' + turn['message']).strip()
        if blocked or turn.get('unresolved'):
            reply['retryable'] = True
            if _selection(store)[0] == 'assisted':
                reply['offer_cloud'] = True
        return {**result, 'lucy_reply': reply}


def _apply(store, request):
    if store.channel != 'dev':
        raise _InputError('Lucy connection settings are available in Bactologix Dev.')
    op = request.get('op')
    if op == 'save':
        if set(request) - {'id', 'op', 'provider', 'key'} or request.get('provider') not in PROVIDERS:
            raise _InputError('Select an available Lucy provider.')
        provider = request['provider']
        if 'key' in request:
            lucy_credentials.save(request['key'])
        elif provider == 'openai' and not lucy_credentials.status()['saved']:
            raise _InputError('Enter your OpenAI API key to enable cloud planning.')
        store.put('settings', PREFERENCE, provider)
        return 'Lucy settings saved.'
    if set(request) != {'id', 'op'}:
        raise _InputError('Invalid Lucy settings request.')
    if op == 'refresh':
        return ''
    if op == 'remove':
        lucy_credentials.remove()
        if _selection(store)[0] == 'openai':
            store.put('settings', PREFERENCE, 'offline')
        return 'Saved key removed.'
    if op == 'test':
        selected = planner(store, provider='openai')
        with lucy_provider.active(selected):
            if selected.check():
                return 'OpenAI returned the expected reply.'
        raise _InputError('OpenAI returned an unexpected reply.')
    raise _InputError('Unknown Lucy settings request.')


def handle_settings(store, request, session):
    """Only a settings gesture calls this. Retain public results for delivery retries."""
    if not isinstance(request, dict) or not isinstance(request.get('id'), str) or not re.fullmatch('[a-f0-9]{32}', request['id']):
        return {'id': '', 'ok': False, 'message': 'Invalid Lucy settings reference.'}
    seen = session.setdefault('lucy-settings-receipts', {})
    ref = request['id']
    if ref in seen:
        return seen[ref]
    try:
        op = request.get('op')
        if store.channel == 'dev' and set(request) == {'id', 'op'} and op in ('ollama-status', 'ollama-run'):
            with lucy_capacity.workspace(store):
                status = isolate_assistant._windows_ollama(start=op == 'ollama-run')
            result = {'id': ref, 'ok': True, 'message': '', 'ollama': status}
        else:
            message = _apply(store, request)
            result = {'id': ref, 'ok': True, 'message': message}
    except (_InputError, lucy_credentials.CredentialError, lucy_provider.ProviderError) as exc:
        result = {'id': ref, 'ok': False, 'message': str(exc)}
    except Exception:
        result = {'id': ref, 'ok': False, 'message': 'Lucy could not complete the connection settings request.'}
    seen[ref] = result
    if len(seen) > 128:
        del seen[next(iter(seen))]
    return result
