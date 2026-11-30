"""Read local folder names and propose candidates for a reviewed HybAs draft."""
import base64
from dataclasses import dataclass
import json
import os
import re
import shutil
import subprocess
from urllib.request import Request, urlopen

from .local import browse_folders, local_path
from .runs import register_sample, valid_id


def folders(store, root):
    listing = browse_folders(store, root, query='isolate')
    if listing['more'] or listing['limited']:
        raise ValueError('Choose a smaller folder so every candidate can be checked.')
    return [row['name'] for row in listing['folders'] if not row['link'] and
            re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}', row['name'])]


DEFAULT_MODEL = 'gemma4:e2b'
DEFAULT_CONTEXT = 4096
MAX_CONTEXT = 131072
# Ollama model names and optional namespaces/tags. An endpoint, an absolute
# path or shell syntax is never accepted as a model selector.
_MODEL_NAME = re.compile(r'(?:[a-zA-Z0-9][a-zA-Z0-9._-]*/){0,2}[a-zA-Z0-9][a-zA-Z0-9._-]*(?::[a-zA-Z0-9][a-zA-Z0-9._-]*)?')


@dataclass(frozen=True)
class ModelSettings:
    model: str
    context_tokens: int
    unavailable_reason: str = ''

    @property
    def enabled(self):
        return not self.unavailable_reason

    @property
    def prompt_bytes(self):
        # An estimate for packing the prompt before Ollama applies its own
        # tokenizer. Reserve room for a response and cap serialized UI data.
        return min(196608, (self.context_tokens - 512) * 3)


def model_settings():
    name = os.environ.get('BACTOLOGIX_LUCY_MODEL', DEFAULT_MODEL).strip()
    if name.lower() == 'off':
        return ModelSettings('off', DEFAULT_CONTEXT, 'Local model assistance is turned off.')
    if (len(name) > 200 or not _MODEL_NAME.fullmatch(name)
            or re.search(r'(?:^|[/:._-])cloud(?:$|[/:._-])', name, re.I)):
        return ModelSettings('', DEFAULT_CONTEXT, 'Set BACTOLOGIX_LUCY_MODEL to an installed local model name.')
    context = os.environ.get('BACTOLOGIX_LUCY_CONTEXT_TOKENS', str(DEFAULT_CONTEXT)).strip()
    if not re.fullmatch(r'[0-9]{1,6}', context) or not DEFAULT_CONTEXT <= int(context) <= MAX_CONTEXT:
        return ModelSettings(name, DEFAULT_CONTEXT, 'Set BACTOLOGIX_LUCY_CONTEXT_TOKENS to a number from 4096 to 131072.')
    return ModelSettings(name, int(context))


def _ollama_post(endpoint, data):
    # The endpoint is selected by the caller from two fixed local routes.
    url = 'http://127.0.0.1:11434/api/' + endpoint
    payload = json.dumps(data)
    ps = shutil.which('powershell.exe')
    if ps:
        # Ollama is on Windows loopback while the desktop backend runs in WSL.
        command = "$ErrorActionPreference='Stop';$body=[Console]::In.ReadToEnd();(Invoke-WebRequest -UseBasicParsing -TimeoutSec 90 -Uri '" + url + "' -Method Post -ContentType 'application/json' -Body $body).Content"
        result = subprocess.run([ps, '-NoProfile', '-NonInteractive', '-EncodedCommand',
            base64.b64encode(command.encode('utf-16-le')).decode()], input=payload,
            text=True, capture_output=True, check=True, timeout=95).stdout
    else:
        with urlopen(Request(url, payload.encode(), {'Content-Type': 'application/json'}), timeout=90) as response:
            result = response.read(1000000)
    return json.loads(result)


def local_json(prompt):
    settings = model_settings()
    if not settings.enabled:
        raise ValueError(settings.unavailable_reason)
    if len(prompt.encode('utf-8')) > settings.prompt_bytes:
        raise ValueError('This request exceeds the configured local model context budget.')
    data = dict(model=settings.model, stream=False, keep_alive=0, truncate=False, format='json', prompt=prompt,
                options={'temperature': 0, 'num_ctx': settings.context_tokens})
    try:
        # An alias on a local Ollama server can point to a cloud model. Check
        # user-selected models before including any workspace data in a request.
        if settings.model == DEFAULT_MODEL:
            data['think'] = False
        else:
            details = _ollama_post('show', {'model': settings.model})
            if (not isinstance(details, dict) or not details or details.get('error')
                    or details.get('remote_model') or details.get('remote_host')):
                raise ValueError('Select a model installed locally in Ollama.')
            thinking = details.get('thinking') or {}
            if isinstance(thinking, dict) and False in (thinking.get('values') or []):
                data['think'] = False
        return json.loads(_ollama_post('generate', data)['response'])
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError('The local Ollama model could not answer.') from exc


def ask_model(names, question, subject='folder names'):
    prompt = (f'Suggest matching {subject} from this JSON. Return {{"names":[]}} for no match. '
              'Include every plausible match. ' + json.dumps({'folders': names, 'request': question}))
    if len(prompt.encode('utf-8')) > model_settings().prompt_bytes:
        raise ValueError('Narrow the candidate list before asking the local model.')
    try:
        suggested = local_json(prompt)['names']
        if not isinstance(suggested, list):
            raise ValueError()
        return [name for name in names if name in suggested]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError('Lucy could not match that wording. Choose a scanned folder or check your local Ollama model.') from exc


def resolve(names, question):
    query = question.strip().casefold()
    if not query or len(query) > 400:
        raise ValueError('Enter a selection of up to 400 characters.')
    exact = [n for n in names if n.casefold() == query]
    if exact:
        return exact
    number = re.fullmatch(r'(?:use\s+|select\s+|choose\s+)?(?:number\s*|isolate\s*|#\s*)?(\d+)\s*[.!]?', query)
    if number:
        return [n for n in names if any(int(i) == int(number[1]) for i in re.findall(r'\d+', n))]
    return ask_model(names, query) if names else []


def handle(store, kind, p):
    root = str(local_path(p['root']))
    names = folders(store, root)
    if kind == 'assistant_open_draft':
        name = valid_id(p['name'])
        if name not in names:
            raise ValueError('That folder changed. Scan again.')
        path = local_path(root) / name
        register_sample(store, name, str(path), p['mode'])
        return {'assistant_selected': name, 'keep_modal': True}
    candidates = names
    if kind == 'assistant_match':
        previous = p.get('previous')
        if isinstance(previous, list) and re.search(r'\b(?:one|those|them)\b', p['question'], re.I):
            candidates = [n for n in names if n in previous]
        matches = resolve(candidates, p['question'])
    else:
        matches = names
    return {'assistant_list': {'root': root, 'names': names, 'matches': matches}, 'keep_modal': True}


def saved_matches(rows, question):
    """Resolve common isolate/AWARE requests and keep every matching source."""
    if not isinstance(question, str) or not question.strip() or len(question) > 400:
        raise ValueError('Describe the saved assembly in up to 400 characters.')
    if not isinstance(rows, list) or len(rows) > 150:
        raise ValueError('Choose an isolate first to narrow the saved assemblies.')
    options = {}
    for row in rows:
        if not all(isinstance(row.get(k), str) and len(row[k]) <= 1000 for k in ('id', 'sample', 'description', 'label')):
            raise ValueError('Refresh the saved outputs and try again.')
        options[row['id']] = row
    q = question.lower().strip()
    number = re.search(r'\b(?:isolate|sample|number)\s*#?\s*(\d+)\b', q)
    exact = {r['sample'] for r in rows if re.search(r'(?<!\w)' + re.escape(r['sample']) + r'(?!\w)', q, re.I)}
    if exact:
        options = {k:r for k,r in options.items() if r['sample'] in exact}
    elif number:
        options = {k:r for k,r in options.items() if any(int(v)==int(number[1]) for v in re.findall(r'\d+', r['sample']))}
    if re.search(r'\baware\b', q):
        off = bool(re.search(r'\b(?:no|without|non|disabled)\W+aware\b|\baware\W+(?:off|disabled)\b', q))
        pattern = r'^AWARE\+? off\b' if off else r'^AWARE(?:\+ (?:taxonomy|auto|split)| on)\b'
        options = {k:r for k,r in options.items() if re.search(pattern,r['description'],re.I)}
    # Common requests preserve all versions. Other qualifiers go to the local model.
    rest = q
    for name in exact:
        rest = rest.replace(name.lower(), ' ')
    rest = re.sub(r'\b(?:use|the|one|my|all|find|select|choose|please|for|isolate|sample|number|assembly|assemblies|aware|without|with|no|non|on|off|disabled|from|please|of|a|an|basis|draft|make|create|prepare|saved|run|me|show|outputs?|hybas|\d+)\b|[^\w]', ' ', rest)
    if not rest.strip() or not options:
        return list(options)
    labels = {f"{i}. {r['sample']} | {r['label']}": key for i,(key,r) in enumerate(options.items(),1)}
    return [labels[label] for label in ask_model(list(labels), question, 'saved assembly descriptions')]
