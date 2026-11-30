"""Read local folder names and propose candidates for a reviewed HybAs draft."""
import base64
import json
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


def ask_model(names, question):
    payload = json.dumps(dict(model='gemma4:e2b', stream=False, think=False, keep_alive=0,
        options={'temperature': 0, 'num_ctx': 4096}, format='json',
        prompt='Suggest matching folder names from this JSON. Return {"names":[]} for no match. '
               'Include every plausible match. ' + json.dumps({'folders': names, 'request': question})))
    endpoint = 'http://127.0.0.1:11434/api/generate'
    ps = shutil.which('powershell.exe')
    try:
        if ps:
            # Ollama is on Windows loopback while the desktop backend runs in WSL.
            command = "$ErrorActionPreference='Stop';$body=[Console]::In.ReadToEnd();(Invoke-WebRequest -UseBasicParsing -TimeoutSec 90 -Uri '" + endpoint + "' -Method Post -ContentType 'application/json' -Body $body).Content"
            result = subprocess.run([ps, '-NoProfile', '-NonInteractive', '-EncodedCommand',
                base64.b64encode(command.encode('utf-16-le')).decode()], input=payload,
                text=True, capture_output=True, check=True, timeout=95).stdout
        else:
            with urlopen(Request(endpoint, payload.encode(), {'Content-Type': 'application/json'}), timeout=90) as response:
                result = response.read(1000000)
        suggested = json.loads(json.loads(result)['response'])['names']
        if not isinstance(suggested, list):
            raise ValueError()
        return [name for name in names if name in suggested]
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as exc:
        raise ValueError('Gemma could not answer. Choose a scanned folder or check that Windows Ollama is running.') from exc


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
