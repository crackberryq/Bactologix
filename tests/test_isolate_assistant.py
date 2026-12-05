from bactologix import isolate_assistant as assistant
from bactologix.store import Store


def test_scan_match_and_open(tmp_path, monkeypatch):
    store = Store(tmp_path / 'store')
    root = tmp_path / 'inputs'
    names = ['isolate008QC', 'isolate008TB', 'isolate013TB']
    for name in names:
        (root / name).mkdir(parents=True)
    params = {'root': str(root)}
    assert assistant.handle(store, 'assistant_scan', params)['assistant_list']['names'] == names
    def match(q, **kw):
        return assistant.handle(store, 'assistant_match', dict(params, question=q, **kw))['assistant_list']['matches']
    assert match('use number 8') == names[:2]
    assert match('use number 18') == []
    def suggest(candidates, question):
        assert candidates == names[:2]
        return [names[0]]
    monkeypatch.setattr(assistant, 'ask_model', suggest)
    assert match('the QC one', previous=names[:2]) == [names[0]]
    row = assistant.handle(store, 'assistant_open_draft', dict(params, name=names[0], mode='illumina_only'))
    assert row['assistant_selected'] == names[0]
    assert store.get('samples', names[0])['path'] == str(root / names[0])
    assert not store.all('runs')


def test_saved_output_selection_preserves_versions(monkeypatch):
    def row(key, sample, description):
        return dict(id=key, sample=sample, description=description, label=description)
    rows = [row('a','isolate008TB','AWARE+ auto · Medaka'),
            row('b','isolate008TB','AWARE on (legacy) · Racon'),
            row('c','isolate008TB','AWARE off · Racon'),
            row('d','isolate018TB','AWARE+ split · Medaka'),
            row('e','isolate008TB','AWARE setting unrecorded')]
    assert assistant.saved_matches(rows, 'Use the AWARE assembly for isolate 8') == ['a','b']
    assert assistant.saved_matches(rows, 'isolate008TB without AWARE') == ['c']
    assert assistant.saved_matches(rows, 'isolate 7') == []
    def suggest(labels, question, subject):
        assert len(labels) == 2
        return [s for s in labels if 'Medaka' in s]
    monkeypatch.setattr(assistant, 'ask_model', suggest)
    assert assistant.saved_matches(rows, 'isolate 8 with AWARE and Medaka') == ['a']


def test_default_ollama_request_and_larger_local_model(monkeypatch):
    import io
    import json
    import pytest

    monkeypatch.delenv('BACTOLOGIX_LUCY_MODEL', raising=False)
    monkeypatch.delenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', raising=False)
    monkeypatch.setattr(assistant.shutil, 'which', lambda _: None)
    requests = []
    metadata = {'details': {'format': 'gguf', 'family': 'gemma'}, 'thinking': {'values': [False, True]}}
    def response(req, timeout):
        assert timeout == 90
        assert req.full_url.startswith('http://127.0.0.1:11434/api/')
        route = req.full_url.rsplit('/', 1)[-1]
        requests.append((route, json.loads(req.data)))
        body = metadata if route == 'show' else {'response': '{"names": ["isolate1"]}'}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(assistant, 'urlopen', response)
    assert assistant.local_json('small request')['names'] == ['isolate1']
    default = requests.pop()
    assert default[0] == 'generate' and default[1]['model'] == 'gemma4:e2b' and default[1]['think'] is False
    assert default[1]['options'] == {'num_ctx': 8192, 'temperature': 0}
    large_prompt = 'choose from this local catalog ' * 900
    with pytest.raises(ValueError, match='budget'):
        assistant.local_json(large_prompt)
    assert not requests

    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'team/local-model:12b-q4_K_M')
    monkeypatch.setenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', '32768')
    assert assistant.local_json(large_prompt) == {'names': ['isolate1']}
    check, generation = requests
    assert check == ('show', {'model': 'team/local-model:12b-q4_K_M'})
    assert generation[0] == 'generate' and generation[1]['model'] == 'team/local-model:12b-q4_K_M'
    assert generation[1]['options']['num_ctx'] == 32768 and generation[1]['prompt'] == large_prompt
    assert generation[1]['format'] == 'json' and generation[1]['think'] is False

    # Older Ollama releases may omit both the format and thinking metadata.
    requests.clear()
    metadata.clear()
    metadata.update(details={'family': 'llama'}, template='legacy template')
    assert assistant.local_json('short') == {'names': ['isolate1']}
    assert 'think' not in requests[-1][1]


def test_disabled_invalid_and_cloud_models_never_receive_prompts(monkeypatch):
    import pytest

    def unexpected(*args):
        pytest.fail('No transport should run with this configuration')
    monkeypatch.setattr(assistant, '_ollama_post', unexpected)
    for name in ('off', '', 'https://models.example:443', '../test', 'x;exit', 'model:70b-cloud', 'model:cloud'):
        monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', name)
        assert not assistant.model_settings().enabled
        with pytest.raises(ValueError):
            assistant.local_json('workspace information')
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'custom')
    for size in ('0', '-1', '9999999', '131073', 'large'):
        monkeypatch.setenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', size)
        assert not assistant.model_settings().enabled
        with pytest.raises(ValueError, match='4096'):
            assistant.local_json('workspace information')
    monkeypatch.setenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', '131072')
    assert assistant.model_settings().enabled
    calls = []
    def metadata(route, data):
        calls.append((route, data))
        return {'remote_model': 'remote', 'remote_host': 'https://ollama.com', 'details': {'format': 'gguf'}}
    monkeypatch.setattr(assistant, '_ollama_post', metadata)
    with pytest.raises(ValueError, match='could not answer'):
        assistant.local_json('workspace information')
    assert calls == [('show', {'model': 'custom'})]


def test_windows_bridge_uses_configured_model_and_stdin(monkeypatch):
    import base64
    import json
    from types import SimpleNamespace

    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'my-gemma:27b')
    monkeypatch.setenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', '8192')
    monkeypatch.setattr(assistant.shutil, 'which', lambda _: 'powershell.exe')
    calls = []
    def post(args, **kwargs):
        script = base64.b64decode(args[-1]).decode('utf-16-le')
        assert args[:4] == ['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand']
        assert 'my-gemma' not in script and 'sample names' not in script
        assert 'http://127.0.0.1:11434/api/' in script and kwargs['timeout'] == 95
        body = json.loads(kwargs['input'])
        calls.append(body)
        result = {'details': {'family': 'gemma'}} if '/api/show' in script else {'response': '{"names":[]}'}
        return SimpleNamespace(stdout=json.dumps(result))
    monkeypatch.setattr(assistant.subprocess, 'run', post)
    assert assistant.local_json('sample names') == {'names': []}
    assert calls[0] == {'model': 'my-gemma:27b'}
    assert calls[1]['options']['num_ctx'] == 8192


def test_alias_replaced_with_cloud_model_between_turns(monkeypatch):
    import pytest
    monkeypatch.setenv('BACTOLOGIX_LUCY_MODEL', 'my-alias')
    monkeypatch.delenv('BACTOLOGIX_LUCY_CONTEXT_TOKENS', raising=False)
    replies = iter(({'details': {'format': 'gguf'}}, {'response': '{}'}, {'remote_host': 'remote'}))
    routes = []
    def post(route, data):
        routes.append(route)
        return next(replies)
    monkeypatch.setattr(assistant, '_ollama_post', post)
    assert assistant.local_json('first request') == {}
    with pytest.raises(ValueError):
        assistant.local_json('second request')
    assert routes == ['show', 'generate', 'show']


def test_windows_ollama_starts_and_retries_only_after_connection_failure(monkeypatch):
    from bactologix import isolate_assistant as assistant

    calls = []
    route = 'Windows localhost via curl.exe'

    def request(program, url, payload, use_curl):
        calls.append((url, payload))
        if len(calls) == 1:
            raise assistant._unreachable(route)
        return b'{"models":[]}', route

    monkeypatch.setattr(assistant, '_windows_program', lambda name, relative: name)
    monkeypatch.setattr(assistant, '_windows_http', request)
    monkeypatch.setattr(assistant, '_start_windows_ollama', lambda target: calls.append(target))
    assert assistant.ollama_models() == []
    assert calls == [(assistant._OLLAMA_BASE + 'tags', None), route,
                     (assistant._OLLAMA_BASE + 'tags', None)]


def test_lucy_settings_detects_ollama_without_starting_it(monkeypatch):
    from types import SimpleNamespace
    from bactologix import isolate_assistant, lucy_connection

    calls = []

    def windows_ollama(*, start):
        calls.append(start)
        return 'running' if start else 'installed'

    monkeypatch.setattr(isolate_assistant, '_windows_ollama', windows_ollama)
    store = SimpleNamespace(channel='dev')
    session = {}
    detect = {'id': '1' * 32, 'op': 'ollama-status'}
    start = {'id': '2' * 32, 'op': 'ollama-run'}

    assert lucy_connection.handle_settings(store, detect, session)['ollama'] == 'installed'
    assert lucy_connection.handle_settings(store, start, session)['ollama'] == 'running'
    assert lucy_connection.handle_settings(store, start, session)['ollama'] == 'running'
    assert calls == [False, True]
