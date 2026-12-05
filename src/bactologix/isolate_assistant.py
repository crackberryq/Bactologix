"""Read local folder names and propose candidates for a reviewed HybAs draft."""
import base64
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import lucy_capacity
from .local import browse_folders, local_path
from .runs import register_sample, valid_id


def folders(store, root):
    listing = browse_folders(store, root, query='isolate')
    if listing['more'] or listing['limited']:
        raise ValueError('Choose a smaller folder so every candidate can be checked.')
    return [row['name'] for row in listing['folders'] if not row['link'] and
            re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}', row['name'])]


DEFAULT_MODEL = 'gemma4:e2b'
MIN_CONTEXT = 4096
DEFAULT_CONTEXT = 8192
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
    # Classic Lucy can ask Ollama as a fallback. Honor the desktop provider
    # preference for this turn without changing other sessions or processes.
    from . import lucy_provider
    selected = lucy_provider.current()
    if selected and selected.name in ('off', 'openai'):
        return ModelSettings('off', DEFAULT_CONTEXT, 'Local model assistance is turned off.')
    name = os.environ.get('BACTOLOGIX_LUCY_MODEL', DEFAULT_MODEL).strip()
    if name.lower() == 'off':
        return ModelSettings('off', DEFAULT_CONTEXT, 'Local model assistance is turned off.')
    if (len(name) > 200 or not _MODEL_NAME.fullmatch(name)
            or re.search(r'(?:^|[/:._-])cloud(?:$|[/:._-])', name, re.I)):
        return ModelSettings('', DEFAULT_CONTEXT, 'Set BACTOLOGIX_LUCY_MODEL to an installed local model name.')
    context = os.environ.get('BACTOLOGIX_LUCY_CONTEXT_TOKENS', str(DEFAULT_CONTEXT)).strip()
    if not re.fullmatch(r'[0-9]{1,6}', context) or not MIN_CONTEXT <= int(context) <= MAX_CONTEXT:
        return ModelSettings(name, DEFAULT_CONTEXT, 'Set BACTOLOGIX_LUCY_CONTEXT_TOKENS to a number from 4096 to 131072.')
    return ModelSettings(name, int(context))


class OllamaError(ValueError):
    """A safe diagnostic for chat and logs. Raw provider text can contain user data."""
    def __init__(self, code, route, message, status=None):
        super().__init__(message)
        self.code = code
        self.route = route
        self.status = status


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# A workspace prompt must stay on the selected machine's loopback, including
# on a machine with an HTTP proxy or an unexpected server redirect.
urlopen = build_opener(ProxyHandler({}), _NoRedirect()).open
_OLLAMA_BASE = 'http://127.0.0.1:11434/api/'
_OLLAMA_TIMEOUT = 90
_MAX_REPLY = 1_000_000


def _server_error(route, status, body):
    try:
        detail = str(json.loads(body).get('error', '')).lower()
    except (ValueError, TypeError, AttributeError, UnicodeError):
        detail = ''
    # Only match known diagnostic categories. Never display raw request/server
    # text, URLs, paths, prompt fragments or unrecognised subprocess stderr.
    if ('context length' in detail or 'context window' in detail or 'input length' in detail or
            ('input' in detail and ('too long' in detail or 'exceeds' in detail))):
        code, hint = 'context', 'The request exceeds the model context. Try a shorter conversation or a larger configured context.'
    elif 'model' in detail and ('not found' in detail or 'does not exist' in detail):
        code, hint = 'model_missing', 'The selected model was not found on this Ollama server. Check its exact name in the connection test.'
    elif any(term in detail for term in ('memory', 'out of vram', 'out of ram')):
        code, hint = 'memory', 'Ollama reported insufficient memory for this request. Close other GPU or memory-intensive work and retry.'
    elif any(term in detail for term in ('schema', 'grammar', 'invalid format', 'unmarshal', 'thinking', 'think value', 'does not support think')):
        code, hint = 'request_format', 'This Ollama version or model rejected the requested output format or model option. Check the Ollama version.'
    elif any(term in detail for term in ('runner', 'failed to load', 'unable to load')):
        code, hint = 'runner', 'Ollama reported a model runner or loading failure. Check the Ollama server log.'
    elif status == 404:
        code, hint = 'missing', 'Ollama could not find this endpoint or model. Check the selected model and Ollama version.'
    else:
        code, hint = 'server', 'Check the Ollama server log for this request.'
    return OllamaError(code, route, f'Ollama returned HTTP {status} via {route}. {hint}', status)


def _timeout(route):
    return OllamaError('timeout', route, f'Ollama did not finish within {_OLLAMA_TIMEOUT} seconds via {route}. '
                       'Try a short message after the model has loaded.')


def _unreachable(route):
    return OllamaError('unreachable', route, f'Lucy could not connect to {route} on port 11434. '
                       'Open Ollama on that machine, then use Test Ollama connection.')


def _windows_program(name, relative):
    found = shutil.which(name)
    if found and Path(found).name.lower() == name.lower():
        return found
    # WSL can turn off Windows PATH import or use a custom drive mount root.
    if 'WSL_DISTRO_NAME' in os.environ or 'WSL_INTEROP' in os.environ:
        from .disk_capacity import _drvfs_mounts, _mapped_path
        system32 = _mapped_path(r'C:\Windows\System32', _drvfs_mounts())
        candidate = (system32 or Path('/mnt/c/Windows/System32')) / relative
        if candidate.is_file():
            return str(candidate)
    return None


def _run_bridge(args, payload, *, timeout=_OLLAMA_TIMEOUT + 5):
    if not lucy_capacity.monitored():
        return subprocess.run(args, input=payload, capture_output=True, check=True, timeout=timeout)
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as client:
        try:
            with lucy_capacity.interruptible(client.kill):
                stdout, stderr = client.communicate(payload, timeout=timeout)
        except BaseException as exc:
            client.kill()
            if isinstance(exc, OSError):
                # Once started, this client may already have sent the request.
                raise OllamaError('bridge', 'Windows localhost', 'The Windows HTTP client stopped responding.') from exc
            raise
        result = subprocess.CompletedProcess(args, client.returncode, stdout, stderr)
        result.check_returncode()
        return result


def _windows_ollama(*, start):
    powershell = _windows_program('powershell.exe', 'WindowsPowerShell/v1.0/powershell.exe')
    if not powershell:
        return 'unavailable'
    # Resolve the application in the Windows user's session. The command is
    # fixed and receives no chat text, workspace paths, or model parameters.
    script = r"""
$ErrorActionPreference = 'Stop'
function Test-OllamaPort {
    $client = New-Object Net.Sockets.TcpClient
    try {
        $connection = $client.ConnectAsync('127.0.0.1', 11434)
        return ($connection.Wait(250) -and $client.Connected)
    } catch {
        return $false
    } finally {
        $client.Dispose()
    }
}
if (Test-OllamaPort) { exit 0 }
$app = Get-Command 'ollama app.exe' -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty Source
if (-not $app) {
    $app = @('Programs\Ollama\ollama app.exe', 'Ollama\ollama app.exe') |
        ForEach-Object { Join-Path $env:LOCALAPPDATA $_ } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
}
if (-not $app) { exit 2 }
if (-not $start) { exit 4 }
if (-not (Get-Process -Name 'ollama app' -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $app -WorkingDirectory ([IO.Path]::GetDirectoryName($app))
}
$timer = [Diagnostics.Stopwatch]::StartNew()
while ($timer.Elapsed.TotalSeconds -lt 12) {
    if (Test-OllamaPort) { exit 0 }
    Start-Sleep -Milliseconds 250
}
exit 3
"""
    script = ('$start = $true\n' if start else '$start = $false\n') + script
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    try:
        _run_bridge([powershell, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                    b'', timeout=18 if start else 5)
    except subprocess.CalledProcessError as exc:
        return {2: 'missing', 4: 'installed'}.get(exc.returncode, 'unavailable')
    except (OSError, subprocess.TimeoutExpired):
        return 'unavailable'
    return 'running'


def _start_windows_ollama(route):
    status = _windows_ollama(start=True)
    if status == 'running':
        return
    if status == 'missing':
        raise OllamaError('unreachable', route,
                          'Lucy could not find the installed Windows Ollama app. Install Ollama or open it from its installation folder.')
    raise OllamaError('unreachable', route,
                      'Lucy could not start Windows Ollama on port 11434. Check the Ollama app and try again.')


def _windows_http(executable, url, payload, use_curl):
    route = 'Windows localhost via ' + ('curl.exe' if use_curl else 'PowerShell')
    if use_curl:
        args = [executable, '-q', '--silent', '--show-error', '--noproxy', '*',
                '--connect-timeout', '5', '--max-time', str(_OLLAMA_TIMEOUT),
                '--write-out', r'\n%{http_code}', '--header', 'Content-Type: application/json; charset=utf-8']
        if payload is not None:
            args.extend(['--data-binary', '@-'])
        args.append(url)
    else:
        # Windows PowerShell 5.1 may decode Console.ReadToEnd()/web output with
        # an OEM code page. Move both HTTP bodies across WSL as uninterpreted bytes.
        script = (
            "$ErrorActionPreference='Stop';$r=[Net.HttpWebRequest]::Create('" + url + "');"
            f"$r.Proxy=$null;$r.AllowAutoRedirect=$false;$r.Timeout={_OLLAMA_TIMEOUT * 1000};$r.ReadWriteTimeout=$r.Timeout;try{{"
        )
        if payload is not None:
            script += (
                "$r.Method='POST';$r.ContentType='application/json; charset=utf-8';"
                "$b=New-Object IO.MemoryStream;[Console]::OpenStandardInput().CopyTo($b);"
                "$r.ContentLength=$b.Length;$o=$r.GetRequestStream();$b.Position=0;$b.CopyTo($o);$o.Close();"
            )
        script += (
            "$res=$r.GetResponse()}catch [Net.WebException]{$res=$_.Exception.Response;"
            "if($null -eq $res){if($_.Exception.Status -eq 'Timeout'){exit 28};exit 7}};"
            "$res.GetResponseStream().CopyTo([Console]::OpenStandardOutput());"
            "if([int]$res.StatusCode -ge 300){[Console]::Error.Write([int]$res.StatusCode);exit 22}"
        )
        args = [executable, '-NoProfile', '-NonInteractive', '-EncodedCommand',
                base64.b64encode(script.encode('utf-16-le')).decode('ascii')]
    try:
        proc = _run_bridge(args, payload or b'')
    except subprocess.TimeoutExpired as exc:
        raise _timeout(route) from exc
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 28:
            raise _timeout(route) from exc
        if exc.returncode == 7:
            raise _unreachable(route) from exc
        if not use_curl and exc.returncode == 22 and re.fullmatch(rb'[1-5]\d\d', (exc.stderr or b'').strip()):
            raise _server_error(route, int(exc.stderr), exc.stdout) from exc
        raise OllamaError('bridge', route, f'{route} exited with code {exc.returncode}. '
                          'Check that Windows programs can run from WSL.') from exc
    body = proc.stdout
    if use_curl:
        body, marker, code = body.rpartition(b'\n')
        if not marker or not re.fullmatch(rb'[1-5]\d\d', code):
            raise OllamaError('bridge', route, f'{route} did not return a valid HTTP status.')
        if int(code) >= 300:
            raise _server_error(route, int(code), body)
    return body, route


def _local_http(endpoint, url, payload):
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    if not lucy_capacity.monitored():
        with urlopen(Request(url, payload, headers), timeout=_OLLAMA_TIMEOUT) as response:
            return response.read(_MAX_REPLY + 1)
    # Keep the connected socket available even while waiting for response headers.
    # Closing only this socket lets Ollama cancel the request without stopping peers.
    conn = HTTPConnection('127.0.0.1', 11434, timeout=_OLLAMA_TIMEOUT)
    try:
        conn.connect()
        sock = conn.sock
        with lucy_capacity.interruptible(lambda: sock.shutdown(socket.SHUT_RDWR)):
            conn.request('POST' if payload is not None else 'GET', '/api/' + endpoint, payload, headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise _server_error('Linux localhost', response.status, response.read(4096))
                return response.read(_MAX_REPLY + 1)
    finally:
        conn.close()


def _observe_release(program=None, use_curl=False):
    # An interrupted request may outlive its client. Record one brief snapshot,
    # never issue an unload against an Ollama instance shared with other apps.
    from . import lucy_diagnostics
    count = None
    url = _OLLAMA_BASE + 'ps'
    try:
        if program is None:
            with urlopen(Request(url), timeout=1) as response:
                body = response.read(65536)
        elif use_curl:
            body = subprocess.run([program, '-q', '--silent', '--fail', '--noproxy', '*',
                                   '--max-time', '1', '--max-filesize', '65536', url],
                                  capture_output=True, check=True, timeout=2).stdout
        else:
            # Don't start another PowerShell session under pressure.
            body = b'{}'
        result = json.loads(body)
        if isinstance(result, dict) and isinstance(result.get('models'), list):
            count = len(result['models'])
    except (ValueError, OSError, HTTPException, subprocess.SubprocessError):
        pass
    lucy_diagnostics.event('local_release', resident_count=count,
                           observation='unverified' if count is None else 'models_resident' if count else 'empty')


def _ollama_request(endpoint, data=None):
    if endpoint not in ('tags', 'show', 'generate'):
        raise ValueError('Unsupported local Ollama endpoint.')
    url = _OLLAMA_BASE + endpoint
    payload = json.dumps(data, ensure_ascii=True).encode('ascii') if data is not None else None
    unavailable_bridge = False
    for name, relative, use_curl in (
        ('curl.exe', 'curl.exe', True),
        ('powershell.exe', 'WindowsPowerShell/v1.0/powershell.exe', False),
    ):
        program = _windows_program(name, relative)
        if program:
            try:
                try:
                    body, route = _windows_http(program, url, payload, use_curl)
                except OllamaError as exc:
                    if exc.code != 'unreachable':
                        raise
                    # The connection failed before sending a request. Only
                    # this failure can safely retry a generation after startup.
                    _start_windows_ollama(exc.route)
                    body, route = _windows_http(program, url, payload, use_curl)
            except OllamaError as exc:
                if endpoint == 'generate' and exc.code == 'sleeping':
                    _observe_release(program, use_curl)
                raise
            except OSError:
                # The executable is present but Windows interop cannot start
                # it. Only this pre-dispatch case can safely try another route.
                unavailable_bridge = True
                continue
            break
    else:
        route = 'Linux localhost'
        try:
            body = _local_http(endpoint, url, payload)
        except OllamaError as exc:
            if endpoint == 'generate' and exc.code == 'sleeping':
                _observe_release()
            raise
        except HTTPError as exc:
            raise _server_error(route, exc.code, exc.read(4096)) from exc
        except (OSError, URLError, HTTPException) as exc:
            if isinstance(getattr(exc, 'reason', exc), TimeoutError):
                raise _timeout(route) from exc
            if unavailable_bridge or os.environ.get('WSL_DISTRO_NAME'):
                raise OllamaError('bridge', route, 'Lucy could not start a Windows HTTP client from WSL or connect to '
                                  'Ollama on Linux localhost. Check that Windows programs such as curl.exe can run from WSL.') from exc
            raise _unreachable(route) from exc
    if len(body) > _MAX_REPLY:
        raise OllamaError('invalid_response', route, f'The response from {route} was too large to read.')
    try:
        result = json.loads(body)
        if not isinstance(result, dict):
            raise TypeError()
    except (ValueError, TypeError, UnicodeError) as exc:
        raise OllamaError('invalid_response', route, f'Ollama answered via {route} with an unreadable API response.') from exc
    if result.get('error'):
        raise _server_error(route, 200, body)
    return result


def _ollama_post(endpoint, data):
    if endpoint == 'generate':
        from . import lucy_diagnostics
        with lucy_diagnostics.model_call('ollama', data.get('model')):
            return _ollama_request(endpoint, data)
    return _ollama_request(endpoint, data)


def ollama_models():
    models = _ollama_request('tags').get('models')
    if not isinstance(models, list):
        raise OllamaError('invalid_response', 'model listing', 'Ollama answered but did not return its installed model list.')
    return [row['name'] for row in models if isinstance(row, dict) and isinstance(row.get('name'), str)]


_RESPONSE_SCHEMA = ContextVar('lucy_response_schema', default=None)


@contextmanager
def response_schema(schema):
    """Scope structured decoding to this model call; other consumers still request ordinary JSON."""
    token = _RESPONSE_SCHEMA.set(schema)
    try:
        yield
    finally:
        _RESPONSE_SCHEMA.reset(token)


def local_json(prompt):
    settings = model_settings()
    if not settings.enabled:
        raise ValueError(settings.unavailable_reason)
    if len(prompt.encode('utf-8')) > settings.prompt_bytes:
        raise ValueError('This request exceeds the configured local model context budget.')
    data = dict(model=settings.model, stream=False, keep_alive=0, truncate=False,
                format=_RESPONSE_SCHEMA.get() or 'json', prompt=prompt,
                options={'temperature': 0, 'num_ctx': settings.context_tokens})
    try:
        from . import lucy_provider
        with lucy_capacity.admission():
            lucy_provider.note_route('ollama')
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
            response = _ollama_post('generate', data)
        if response.get('done_reason') == 'length':
            raise OllamaError('context', 'generation', 'Ollama reached its output or context limit before finishing the reply.')
        try:
            reply = json.loads(response['response'])
            if not isinstance(reply, dict):
                raise TypeError()
        except (KeyError, ValueError, TypeError) as exc:
            raise OllamaError('invalid_model_json', 'generation', 'Ollama generated a reply, but the model did not return a JSON object.') from exc
        return reply
    except OllamaError:
        raise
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
        if isinstance(exc, OllamaError) and exc.code in ('sleeping', 'busy'):
            raise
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
        with lucy_capacity.workspace(store):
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
