"""Scoped Ollama and OpenAI providers for Lucy."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from http.client import HTTPException
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPRedirectHandler, Request

from . import isolate_assistant, lucy_credentials, lucy_diagnostics

DEFAULT_OPENAI_MODEL = 'gpt-6.2-sol'
_ENDPOINT = 'https://api.openai.com/v1/responses'
_REPLY_LIMIT = 512 * 1024
_ACTIVE = ContextVar('lucy_planner', default=None)
_TURN = ContextVar('lucy_route', default=None)

# A cloud answer can suggest exactly one ordinary lookup for the user to
# request locally. It never supplies function names, parameters or approvals.
LOOKUPS = ('List saved drafts', 'List my samples', 'Check resources', 'List reports', 'List jobs')


@contextmanager
def track_route():
    """Record actual transport use inside this worker, independent of preferences."""
    turn = {'route': 'basic'}
    token = _TURN.set(turn)
    try:
        yield turn
    finally:
        _TURN.reset(token)


def note_route(name, message=''):
    turn = _TURN.get()
    if turn is not None:
        turn.update(route=name, message=message)


def unresolved():
    turn = _TURN.get()
    if turn is not None:
        turn['unresolved'] = True


def pause_reason():
    turn = _TURN.get()
    return turn['message'] if turn and turn['route'] in ('sleeping', 'busy') else ''


class ProviderError(ValueError):
    """A short, shareable provider error without the request or response body."""

    def __init__(self, message, *, invalid=False):
        super().__init__(message)
        self.invalid = invalid


class _NoRedirect(HTTPRedirectHandler):
    # A redirect must never forward the API key or a workspace message.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_open = build_opener(_NoRedirect()).open


def _api_key():
    try:
        return lucy_credentials.retrieve() or ''
    except lucy_credentials.CredentialError as exc:
        raise ProviderError(str(exc)) from None


def _configuration_error(model, key):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._:-]{0,159}', model):
        return 'Lucy requires a valid OpenAI model ID.'
    if not key:
        return 'Save an OpenAI API key in Lucy settings.'
    if not re.fullmatch(r'[!-~]+', key):
        return 'Replace the saved OpenAI key in Lucy settings.'
    return ''


def _cloud_text(text, key):
    """Strip common local paths and credentials from chat history and workspace descriptions."""
    if key:
        text = text.replace(key, '[redacted]')
    text = re.sub(r'\bsk-[A-Za-z0-9_-]{12,}', '[redacted]', text)
    text = re.sub(r'(?i)\bbearer\s+[\w.+=/-]+', 'Bearer [redacted]', text)
    text = re.sub(r'''(?i)\b(password|api[_ -]?key|secret|token)(["']?\s*[:=]\s*["']?)[^,;\s"'}]+''',
                  r'\1\2[redacted]', text)
    text = re.sub(r'''(?i)(?<![\w:/])(?:[a-z]:[\\/]+|/(?:home|users|mnt|media|private|tmp|workspace)/)[^"\n,;]*''',
                  '[local path]', text)
    return re.sub(r'(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b', '[email]', text)


def _request(model, fields, key):
    error = _configuration_error(model, key)
    if error:
        lucy_diagnostics.event('provider_unavailable', provider='openai', model=model, error=error)
        raise ProviderError(error)
    note_route('openai')
    with lucy_diagnostics.model_call('openai', model):
        return _openai_response(model, fields, key)


def _openai_response(model, fields, key):
    payload = {'model': model, 'store': False, 'max_output_tokens': 4096, **fields}
    request = Request(_ENDPOINT, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                      headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    try:
        with _open(request, timeout=90) as response:
            raw = response.read(_REPLY_LIMIT + 1)
    except HTTPError as exc:
        hints = {401: 'Check the API key configured for Lucy.', 403: 'Check project access to the selected model.',
                 404: 'Check project access to the selected model.',
                 429: 'Check the API project’s credits and rate limits.'}
        raise ProviderError(f'OpenAI returned HTTP {exc.code}. ' + hints.get(exc.code, 'Please retry the request.')) from None
    except (OSError, URLError, HTTPException):
        raise ProviderError('Lucy could not reach the OpenAI API. Check the internet connection and retry.') from None
    try:
        if len(raw) > _REPLY_LIMIT:
            raise ValueError()
        reply = json.loads(raw)
        if not isinstance(reply, dict) or not isinstance(reply.get('output'), list):
            raise ValueError()
        if reply.get('status') != 'completed':
            raise ProviderError('OpenAI did not complete the response. Retry or shorten the request.')
        if any(not isinstance(item, dict) for item in reply['output']):
            raise ValueError()
        return reply['output']
    except ProviderError:
        raise
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ProviderError('Lucy could not read the OpenAI response.', invalid=True) from None


def openai_text(instructions, question):
    """Run a user-requested explanation without tools or workspace write access."""
    # This function is reached only by the explicit guided Ask GPT gesture.
    key = _api_key()
    fields = {'instructions': _cloud_text(instructions, key), 'input': _cloud_text(question, key)}
    output = _request(DEFAULT_OPENAI_MODEL, fields, key)
    pieces = []
    for item in output:
        if item.get('type') != 'message' or not isinstance(item.get('content'), list):
            continue
        for part in item['content']:
            if not isinstance(part, dict):
                continue
            if part.get('type') == 'refusal':
                raise ProviderError('OpenAI declined this explanation.')
            if part.get('type') == 'output_text' and isinstance(part.get('text'), str):
                pieces.append(part['text'])
    answer = '\n'.join(pieces).strip()
    if not answer:
        raise ProviderError('OpenAI returned no explanation.', invalid=True)
    return answer


def ask_cloud(question):
    """Send just the reviewed question and a fixed public interface description."""
    key = _api_key()
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['answer', 'lookup'],
              'properties': {'answer': {'type': 'string'},
                             'lookup': {'type': 'string', 'enum': ['', *LOOKUPS]}}}
    output = _request(DEFAULT_OPENAI_MODEL, {
        'instructions': ('Give concise general help with the Bactologix interface. You cannot see workspace '
                         'data, previous turns or the current screen. You cannot take actions or grant approvals. '
                         'Never invent observations or claim to perform work. For a matching read request, suggest '
                         'one listed local lookup the user can choose separately. Otherwise return an empty lookup.'),
        'input': _cloud_text(question, key),
        'text': {'format': {'type': 'json_schema', 'name': 'lucy_help', 'strict': True, 'schema': schema}},
    }, key)
    try:
        messages = [item for item in output if item.get('type') != 'reasoning']
        message, = messages
        part, = message['content']
        if message.get('type') != 'message' or part['type'] != 'output_text':
            raise ValueError()
        value = json.loads(part['text'])
        if not isinstance(value, dict) or set(value) != {'answer', 'lookup'}:
            raise ValueError()
        answer, lookup = value['answer'], value['lookup']
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 12000 or lookup not in ('', *LOOKUPS):
            raise ValueError()
    except (KeyError, TypeError, ValueError, RecursionError):
        raise ProviderError('OpenAI did not return a valid help answer. No workspace action was taken.', invalid=True) from None
    result = {'text': _cloud_text(answer.strip(), key)}
    if lookup:
        result['cloud_suggestion'] = lookup
    return result


@dataclass(frozen=True)
class Planner:
    name: str
    label: str
    settings: isolate_assistant.ModelSettings

    def propose(self, prompt, schema):
        if self.name != 'openai' or not self.settings.enabled:
            raise ProviderError(self.settings.unavailable_reason or 'OpenAI planning is disabled.')
        # A single tool can only submit a proposal. Existing Lucy validators bind
        # the nested actions, parameters, defaults and review before execution.
        parameters = {'type': 'object', 'properties': {'reply': schema}, 'required': ['reply'],
                      'additionalProperties': False}
        tool = {'type': 'function', 'name': 'submit_lucy_reply', 'description': 'Return the proposed Lucy reply.',
                'parameters': parameters, 'strict': False}
        key = _api_key()
        output = _request(self.settings.model, {
            'instructions': 'Interpret this Bactologix request. Submit exactly the requested JSON object in the reply argument.',
            'input': _cloud_text(prompt, key), 'tools': [tool], 'parallel_tool_calls': False,
            'tool_choice': {'type': 'function', 'name': tool['name']},
        }, key)
        calls = [item for item in output if item.get('type') == 'function_call']
        if len(calls) == 1 and calls[0].get('name') == tool['name']:
            try:
                args = json.loads(calls[0]['arguments'])
                if isinstance(args, dict) and set(args) == {'reply'} and isinstance(args['reply'], dict):
                    return args['reply']
            except (KeyError, ValueError, TypeError, RecursionError):
                pass
        raise ProviderError('OpenAI returned no valid Lucy proposal.', invalid=True)

    def check(self):
        schema = {'type': 'object', 'properties': {'status': {'type': 'string', 'enum': ['ok']}},
                  'required': ['status'], 'additionalProperties': False}
        return self.propose('Return only {"status":"ok"}.', schema) == {'status': 'ok'}


@contextmanager
def active(planner):
    """Use the selected provider only while Lucy processes a single turn."""
    token = _ACTIVE.set(planner)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def current():
    return _ACTIVE.get()


def settings():
    planner = current()
    return planner.settings if planner else isolate_assistant.model_settings()
