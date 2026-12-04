"""Explain a guided assembly using the installed version's portable manual entries."""
from functools import cache
import json

from . import lucy_provider, lucy_manuals
from .catalog import DATA


@cache
def _guide():
    return json.loads((DATA / 'lucy_assembly_guidance.json').read_text(encoding='utf-8'))


def _public_settings(settings):
    # The API never receives arbitrary config fields or free-text values.
    public = {}
    for key, allowed in (
        ('aware_mode', ('off', 'taxonomy', 'auto', 'split', 'legacy')),
        ('polish_mode', ('none', 'racon', 'medaka', 'tripolish', 'auto')),
    ):
        if settings.get(key) in allowed:
            public[key] = settings[key]
    if type(settings.get('run_polypolish')) is bool:
        public['run_polypolish'] = settings['run_polypolish']
    rounds = settings.get('racon_rounds')
    if type(rounds) is int and 0 <= rounds <= 100:
        public['racon_rounds'] = rounds
    return public


def assembly_advice(*, read_mode, settings, pipeline_version, topic='overview', ask_gpt=False):
    """Return local guidance, optionally explaining the same evidence through OpenAI."""
    guide = _guide()
    missing = {'provider': 'local', 'source': 'Lucy assembly guidance'}
    if pipeline_version not in (guide['release'], guide['release'].removeprefix('v'), guide['commit']):
        return {**missing, 'message': 'Lucy has no reviewed assembly guide for this workflow version.'}
    if read_mode not in guide['by_read_mode'] or topic not in guide['topics']:
        return {**missing, 'message': 'Lucy has no reviewed assembly guide for this read mode and subject.'}
    anchors = guide['by_read_mode'][read_mode].get(topic, guide['topics'][topic])
    passages = [row for anchor in anchors for row in lucy_manuals._packaged()
                if row['path'] == guide['manual'] and row['anchor'] == anchor]
    if {row['anchor'] for row in passages} != set(anchors):
        return {**missing, 'message': 'The matching manual passages are missing from this Bactologix release.'}

    values = _public_settings(settings)
    settings_text = ', '.join(f'{key.replace("_", " ")} = {value}' for key, value in values.items())
    header = f'HybAs {guide["release"]} · {read_mode.replace("_", " ")}'
    body = '\n\n'.join(row['text'] for row in passages)
    message = '\n\n'.join(filter(None, [header, settings_text, body]))
    lines = ', '.join(str(row['line']) for row in passages)
    source = f'{guide["manual"]} (lines {lines}) · HybAs {guide["release"]} · {guide["commit"][:12]}'
    result = {'message': message, 'source': source, 'provider': 'local'}
    if ask_gpt is not True:
        return result
    evidence = {'pipeline': 'HybAs', 'version': guide['release'], 'read_mode': read_mode,
                'settings': values, 'topic': topic, 'excerpts': [row['text'] for row in passages]}
    instructions = (
        'Explain the assembly choices in a few plain-English sentences using the supplied manual excerpts. '
        'Mention the read type and relevant selected settings. Distinguish configured values from stages '
        'that apply to these inputs. If the evidence does not establish a best choice, say so. '
        'Give advice only. You cannot change a draft, inspect files or run the workflow.'
    )
    try:
        reply = lucy_provider.openai_text(instructions, json.dumps(evidence, ensure_ascii=False))
    except lucy_provider.ProviderError as exc:
        return {**result, 'message': f'{exc}\n\nLocal guidance\n\n{message}'}
    return {**result, 'message': reply, 'provider': 'openai'}
