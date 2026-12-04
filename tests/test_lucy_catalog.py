import ast
from copy import deepcopy
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from bactologix import __version__, lucy_actions, lucy_catalog as catalogue


ROOT = Path(__file__).resolve().parents[1]


@cache
def python_functions(path):
    return {node.name for node in ast.parse(path.read_text(encoding='utf-8')).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_command_records_link_to_their_implementation_and_tests():
    commands = catalogue.commands()
    assert commands and len({row['id'] for row in commands}) == len(commands)
    for row in commands:
        for key in ('id', 'title', 'description', 'domain', 'operation', 'effects', 'confirmation', 'verification'):
            assert isinstance(row[key], str) and row[key].strip(), (row['id'], key)
        assert re.fullmatch(r'[a-z][a-z0-9_]*', row['id'])
        for key in ('context', 'examples', 'tests'):
            assert isinstance(row[key], list) and row[key] and all(isinstance(v, str) and v.strip() for v in row[key]), (row['id'], key)
        assert len({arg['name'] for arg in row['inputs']}) == len(row['inputs'])
        for arg in row['inputs']:
            assert arg['name'] and arg['description'] and type(arg['required']) is bool
            assert arg['type'] in {'array', 'boolean', 'integer', 'number', 'string', 'object'}
            if 'enum' in arg:
                assert arg['enum'] and len(set(arg['enum'])) == len(arg['enum'])
        assert all(catalogue.has_entry(ref) for ref in row.get('native_refs', [])), row['id']
        source, function = row['source'].rsplit(':', 1)
        path = ROOT / source
        if path.suffix == '.js':
            assert re.search(r'\bfunction\s+' + re.escape(function) + r'\s*\(', path.read_text(encoding='utf-8')), row['source']
        else:
            assert function in python_functions(path), row['source']
        for ref in row['tests']:
            path, name = ref.split('::')
            assert name in python_functions(ROOT / path), ref


@pytest.mark.parametrize(('goal', 'command'), [
    ('list jobs', 'list_jobs'),
    ('hold job', 'hold_job'),
    ('release job', 'release_job'),
    ('list reference builds', 'list_reference_builds'),
    ('delete reference build', 'delete_reference_build'),
])
def test_management_goals_are_searchable_and_refer_to_registered_tools(goal, command):
    assert command in catalogue.literal_search(goal)
    record = next(row for row in catalogue.commands() if row['id'] == command)
    assert record['native_refs']
    assert all(catalogue.has_entry(ref) for ref in record['native_refs'])
    assert not catalogue.dispatchable(command, {})


def test_native_inventory_resolves_sources_and_related_actions():
    native = catalogue.inventory()
    sources = {}
    for path, digest in native['source_digests'].items():
        content = (ROOT / path).read_text(encoding='utf-8')
        assert hashlib.sha256(content.encode('utf-8')).hexdigest() == digest, path
        sources[path] = len(content.splitlines())
    backend = {row['id'] for row in native['backend_commands']}
    families = {row['prefix'] for row in native['ui_action_families']}
    for group in (*catalogue.GROUPS, 'dynamic_sites'):
        rows = native[group]
        key = 'prefix' if group == 'ui_action_families' else 'id'
        assert rows and len({r[key] for r in rows}) == len(rows)
        for row in rows:
            if group in catalogue.GROUPS:
                prefix, _ = catalogue.GROUPS[group]
                assert catalogue.has_entry(f'{prefix}:{row[key]}')
            assert row['sources'], (group, row)
            for ref in row['sources']:
                path, line = ref.rsplit(':', 1)
                assert path in sources and 0 < int(line) <= sources[path], ref
            assert set(row.get('backend_requests', [])) <= backend, row
            assert set(row.get('matching_prefixes', [])) <= families, row


def test_export_and_model_schemas_reflect_bound_routes_only():
    exported = catalogue.export()
    assert exported['app_version'] == __version__
    assert exported['schema_version'] == exported['native_inventory']['schema_version'] == 1
    assert exported['commands'] == catalogue.commands()
    functions = {tool['function']['name']: tool['function'] for tool in catalogue.tool_schemas() if tool['type'] == 'function'}
    routes = [c['route'] for c in exported['commands'] if c['route'] is not None]
    assert len(routes) == len(set(routes))
    assert functions.keys() == set(routes) == catalogue.ROUTES
    for function in functions.values():
        assert function['parameters'] == {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False}
    assert not catalogue.dispatchable('backend:workflow', {'has_draft': True})
    assert not catalogue.dispatchable(['count_samples'], {})


def test_retrieval_uses_relevance_context_and_serialized_size():
    no_draft = catalogue.retrieve('How many registered samples do I have?', {}, byte_budget=16384)
    assert next(iter(no_draft)) == 'count_samples'
    assert 'draft_settings' not in no_draft
    ctx = {'has_draft': True}
    message = 'Which polishing options apply to this draft?'
    full = catalogue.retrieve(message, ctx, byte_budget=16384)
    assert full.keys() == catalogue.ROUTES
    assert next(iter(full)) == 'draft_settings'
    assert message in full['draft_settings']
    for budget in (2, 50, 155, 300, 500, 800):
        limited = catalogue.retrieve(message, ctx, byte_budget=budget)
        assert len(json.dumps(limited).encode('utf-8')) <= budget
        assert all(catalogue.dispatchable(name, ctx) for name in limited)


def test_discovery_preserves_context():
    context = {'choices': ['isolate001', 'isolate1'], 'sample': 'isolate1', 'last_run': 'run-example',
               'pending_review': {'run_id': 'run-example'}}
    original = deepcopy(context)
    store = Mock(spec_set=['get'])
    store.get.return_value = None
    save = Mock(side_effect=AssertionError('Catalogue lookup tried to save a run'))
    def say(message, current):
        payload = {'message': message, 'context': current, 'request_id': 'catalogue-help'}
        reply = lucy_actions.handle(store, payload, save)['lucy_reply']
        assert {k: v for k, v in reply['context'].items() if k != 'catalogue_page'} == original
        return reply

    overview = say('Show the command catalogue', context)
    assert __version__ in overview['text']
    page = say('List catalogue commands', context)
    ids = []
    while True:
        ids.extend(line.split(' · ')[0] for line in page['text'].splitlines() if ' · Lucy command' in line)
        if 'catalogue_page' not in page['context']:
            break
        assert page['context']['catalogue_page']['offset'] == len(ids)
        detail = say('Explain command backend:workflow', page['context'])
        assert detail['context'] == page['context'] and 'Backend command' in detail['text']
        page = say('More commands', detail['context'])
    assert ids == [command['id'] for command in catalogue.commands()]
    assert 'no further' in say('More commands', page['context'])['text'].lower()
    search = say('Search the catalogue for ui:new-sample', context)
    assert search['text'].splitlines()[1].startswith('ui:new-sample ·')
    assert 'No catalogue entry' in say('Explain command imaginary_action', context)['text']
    assert 'No catalogue entries match' in say('Search the catalogue for zzzzzzz', context)['text']
    assert context == original
    assert all(args[0] == 'lucy_draft_receipts' for args, _ in store.get.call_args_list)
    save.assert_not_called()
    assert catalogue.chat('Do I have any saved drafts?', context) is None


@pytest.mark.parametrize('invalid', [True, {'offset': '8'}, {'query': '', 'offset': -1},
                                      {'query': [], 'offset': 8}, {'query': '', 'offset': True},
                                      {'query': '', 'offset': 8000}])
def test_stale_catalogue_cursor_can_be_dismissed_without_losing_selection(invalid):
    reply = catalogue.chat('more commands', {'sample': 'chosen', 'catalogue_page': invalid})
    assert 'no further' in reply['text'].lower()
    assert reply['context'] == {'sample': 'chosen'}


def test_feature_guides_resolve_native_references_without_adding_routes():
    guides = catalogue.export()['features']
    assert guides and len({guide['id'] for guide in guides}) == len(guides)
    for guide in guides:
        key = guide['id']
        assert key.startswith('feature:') and catalogue.search(key)[0] == key
        assert guide['description'] in catalogue.describe(key)
        for field in ('title', 'domain', 'context', 'effects', 'confirmation', 'verification', 'examples'):
            assert guide[field], (key, field)
        assert guide['native_refs'] and all(catalogue.has_entry(ref) for ref in guide['native_refs']), key
        assert not catalogue.dispatchable(key, {'has_draft': True})


@pytest.mark.skipif(shutil.which('node') is None, reason='Regenerating the source inventory requires Node')
def test_generator_reads_crlf_and_unicode_with_portable_source_references(tmp_path):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    for name in ('generate_lucy_inventory.py', 'lucy_ui_inventory.cjs', 'lucy_render_surfaces.cjs'):
        shutil.copyfile(ROOT / 'scripts' / name, scripts / name)
    pkg = tmp_path / 'src/bactologix'
    (pkg / 'ui').mkdir(parents=True)
    (pkg / 'data').mkdir()
    files = {
        'ui/workspace.js': "// Lucy’s menu\nbtn('detail', 'Détails');\n",
        'ui/shell.html': '<button data-action="receipt" title="Reçu">Reçu</button>\n',
        'ui_backend.py': 'def dispatch(kind, p):\n    if kind == "detail":\n        return p.get("id")\n',
        'async_tasks.py': 'ACTIONS = frozenset({"example_async"})\n',
        'isolate_actions.py': 'ACTIONS = frozenset({"example_isolate"})\n',
    }
    for file, content in files.items():
        (pkg / file).write_text(content, encoding='utf-8', newline='\r\n')
    subprocess.run([sys.executable, 'scripts/generate_lucy_inventory.py'], cwd=tmp_path, check=True)
    generated = (pkg / 'data/lucy_native_inventory.json').read_bytes()
    assert b'\r' not in generated
    doc = json.loads(generated)
    assert doc['source_digests']['src/bactologix/ui/workspace.js'] == hashlib.sha256(files['ui/workspace.js'].encode()).hexdigest()
    actions = {r['id']: r for r in doc['ui_actions']}
    assert actions['detail']['sources'] == ['src/bactologix/ui/workspace.js:2']
    assert actions['detail']['labels'] == ['Détails']
    assert actions['receipt']['sources'] == ['src/bactologix/ui/shell.html:1']
    assert actions['receipt']['labels'] == ['Reçu']
    detail = next(row for row in doc['backend_commands'] if row['id'] == 'detail')
    assert detail['payload_fields'] == ['id']
