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


def local_json(prompt):
    payload = json.dumps(dict(model='gemma4:e2b', stream=False, think=False, keep_alive=0,
        options={'temperature': 0, 'num_ctx': 4096}, format='json',
        prompt=prompt))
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
        return json.loads(json.loads(result)['response'])
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as exc:
        raise ValueError('The local Ollama model could not answer.') from exc


def ask_model(names, question, subject='folder names'):
    prompt = (f'Suggest matching {subject} from this JSON. Return {{"names":[]}} for no match. '
              'Include every plausible match. ' + json.dumps({'folders': names, 'request': question}))
    try:
        suggested = local_json(prompt)['names']
        if not isinstance(suggested, list):
            raise ValueError()
        return [name for name in names if name in suggested]
    except (ValueError, KeyError, TypeError) as exc:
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
    if sum(map(len,labels)) > 9500:
        raise ValueError('Narrow the search to one isolate before asking Gemma.')
    return [labels[label] for label in ask_model(list(labels), question, 'saved assembly descriptions')]
