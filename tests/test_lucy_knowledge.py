import json

from bactologix import __version__, lucy_knowledge
from bactologix.lucy_plan_tools import catalogue


def test_portable_pack_contains_examples_sources_and_reviewed_adapter_signatures():
    pack = lucy_knowledge.pack()
    assert (pack['schema_version'], pack['bactologix_version']) == (1, __version__)
    resources = pack['resources']
    commands = {row['id']: row for row in resources['lucy_commands.json']['commands']}
    assert commands['count_samples']['examples']
    assert resources['lucy_manuals.json']['sections'][0]['path']
    assert resources['lucy_assembly_guidance.json']
    assert resources['lucy_native_inventory.json']['backend_commands']
    mapping = pack['command_to_adapter']
    assert set(mapping) <= set(commands)
    assert set(mapping.values()) <= set(pack['adapters'])
    assert mapping['count_samples'] == 'list_samples'
    assert 'backend:workflow' not in pack['adapters']
    assert pack['adapters'] == catalogue()


def test_export_is_identical_across_providers_and_excludes_local_content(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'local-workspace.json').write_text('private-fixture-note')
    target = tmp_path / 'lucy-knowledge.json'
    lucy_knowledge.main([str(target)])
    original = target.read_bytes()
    monkeypatch.setenv('LUCY_LAB_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY', 'test-secret-for-knowledge-pack')
    lucy_knowledge.main([str(target)])
    assert target.read_bytes() == original
    assert b'test-secret-for-knowledge-pack' not in original
    assert b'private-fixture-note' not in original
    assert json.loads(original) == lucy_knowledge.pack()
