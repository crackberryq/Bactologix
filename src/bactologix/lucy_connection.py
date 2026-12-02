"""Desktop Lucy preferences and a dedicated settings callback outside the chat command bus."""
import re

from . import isolate_assistant, lucy_credentials, lucy_provider

PROVIDERS = ('offline', 'ollama', 'openai')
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
    return {'provider': provider, 'configured': configured, 'saved': status['saved'],
            'available': status['available'], 'detail': status['detail']}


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
