"""Read the packaged Lucy catalogue. Looking up a command never executes it."""
from collections import Counter
from functools import cache
from importlib.resources import files
import json
import re

from . import __version__


# Permissions are code. Adding text to the catalogue never grants model access.
ROUTES = frozenset({'count_samples', 'add_samples', 'hybas_results', 'plan_assembly',
                    'draft_settings', 'list_drafts'})
GROUPS = {
    'ui_actions': ('ui', 'Native UI action'),
    'backend_commands': ('backend', 'Backend command'),
    'navigation': ('page', 'Workspace page'),
    'ui_action_families': ('family', 'Native UI action family'),
    'ui_fields': ('field', 'Native UI field'),
    'dialogs': ('dialog', 'Native dialog'),
}
PAGE_SIZE = 8


@cache
def _read(name):
    resource = files('bactologix').joinpath('data', name)
    doc = json.loads(resource.read_text(encoding='utf-8'))
    if doc['schema_version'] != 1:
        raise ValueError(f'Unsupported Lucy catalogue schema in {name}.')
    return doc


def commands():
    return _read('lucy_commands.json')['commands']


def features():
    return _read('lucy_features.json')['features']


def inventory():
    return _read('lucy_native_inventory.json')


def export():
    return {'schema_version': 1, 'app_version': __version__, 'commands': commands(),
            'features': features(), 'native_inventory': inventory()}


def _terms(value):
    return {w.rstrip('s') if len(w) > 3 else w for w in re.findall(r'[a-z0-9]+', value.lower())}


def _labels(row):
    labels = row.get('labels') or []
    return [s for s in labels if isinstance(s, str) and s]


def _native_title(row):
    return row.get('label') or next(iter(_labels(row)), None) or row['id'].replace('-', ' ').replace('_', ' ')


@cache
def _index():
    rows = {}
    for spec in commands():
        rows[spec['id']] = ('Lucy command', spec)
    for guide in features():
        rows[guide['id']] = ('Feature guide', guide)
    for key, (prefix, kind) in GROUPS.items():
        for native in inventory().get(key, []):
            identifier = native.get('id') or native.get('prefix')
            if identifier:
                rows[f'{prefix}:{identifier}'] = (kind, {**native, 'id': identifier})
    return rows


def has_entry(identifier):
    return identifier in _index()


def entry_heading(identifier):
    kind, row = _index()[identifier]
    return f'{identifier} · {_title(kind, row)} · {kind}'


def _title(kind, row):
    return row['title'] if kind in {'Lucy command', 'Feature guide'} else _native_title(row)


def search(query):
    """Rank exact identifiers, titles and domains before examples and aliases."""
    query = query.strip().casefold()
    words = _terms(query) - {'the', 'with', 'and', 'for', 'a', 'command'}
    if not words:
        return []
    matches = []
    for identifier, (kind, row) in _index().items():
        title = _title(kind, row)
        primary = _terms(' '.join((identifier, title, row.get('domain', ''))))
        secondary = _terms(' '.join([row.get('description', ''), *_labels(row),
                                     *row.get('examples', []), *row.get('topics', [])]))
        if identifier.casefold() == query:
            score = 100
        elif words <= (primary | secondary):
            score = len(words & primary) * 6 + int(kind in {'Lucy command', 'Feature guide'}) * 3 + int(query in title.casefold()) * 3
        else:
            continue
        matches.append((-score, identifier))
    return [entry for _, entry in sorted(matches)]


@cache
def _by_route():
    return {s['route']: s for s in commands() if s.get('route') in ROUTES}


def dispatchable(name, conversation):
    return (isinstance(name, str) and name in _by_route() and
            (name != 'draft_settings' or bool(conversation.get('has_draft'))))


def retrieve(message, conversation, *, byte_budget):
    """Return only bound routes, ranked and sized for the specific model request."""
    words = _terms(message)
    available = [s for name, s in _by_route().items() if dispatchable(name, conversation)]
    def rank(spec):
        return len(words & _terms(' '.join([spec['title'], spec['description'], *spec['examples']])))
    ranked = sorted(available, key=rank, reverse=True)
    selected = {}
    for spec in ranked:
        candidate = {**selected, spec['route']: spec['description']}
        if len(json.dumps(candidate).encode()) <= byte_budget:
            selected = candidate
    # Spend remaining context on examples only after including the eligible routes.
    for spec in ranked:
        key = spec['route']
        if key in selected and spec['examples']:
            example = max(spec['examples'], key=lambda e: len(words & _terms(e)))
            candidate = {**selected, key: selected[key] + ' Example: ' + example}
            if len(json.dumps(candidate).encode()) <= byte_budget:
                selected = candidate
    return selected


def tool_schemas():
    """Portable schema for the model's choice. Arguments always come from the app."""
    return [{'type': 'function', 'function': {'name': name, 'description': spec['description'],
             'parameters': {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False}}}
            for name, spec in sorted(_by_route().items())]


@cache
def _native_hints():
    hints = {}
    for row in inventory().get('ui_actions', []):
        labels = _labels(row)
        if labels:
            hints[row['id']] = ' / '.join(dict.fromkeys(labels))[:180]
    for guide in features():
        for ref in guide['native_refs']:
            if ref.startswith('ui:'):
                action = ref[3:]
                # Keep the individual action visible when supplying its feature context.
                label = hints.get(action, action.replace('-', ' '))
                hints[action] = f'{label} ({guide["title"]})'[:180]
    for spec in commands():
        for ref in spec.get('native_refs', []):
            if ref.startswith('ui:'):
                hints[ref[3:]] = spec['description'][:180]
    return hints


def native_hint(action_id):
    return _native_hints().get(action_id)


def overview():
    domains = Counter(s['domain'] for s in commands())
    native = inventory()
    return (f'Lucy command catalogue · Bactologix {__version__}\n'
            f'{len(commands())} conversational commands across {len(domains)} areas and {len(features())} feature guides. '
            f'The source inventory also indexes {len(native["ui_actions"])} native UI actions '
            f'and {len(native["backend_commands"])} backend commands.\n'
            + 'Areas: ' + ', '.join(sorted(domains)) + '.\n'
            'Try “List catalogue commands”, “List feature guides”, “Search the catalogue for drafts”, '
            'or “How do I check my environments?”.')


def describe(identifier):
    record = _index().get(identifier)
    if not record:
        return f'No catalogue entry has the ID “{identifier}”. Try searching the catalogue by task.'
    kind, row = record
    lines = [f'{_title(kind, row)} · {identifier}', kind]
    if kind == 'Lucy command':
        lines.extend([row['description'], 'Context: ' + ' '.join(row['context'])] if row['context'] else [row['description']])
        for arg in row['inputs']:
            required = 'required' if arg['required'] else 'optional'
            lines.append(f'{arg["name"]} ({arg["type"]}, {required}): {arg["description"]}')
        for label, key in [('Effect', 'effects'), ('Confirmation', 'confirmation'), ('Verified by', 'verification')]:
            lines.append(f'{label}: {row[key]}')
        lines.extend('Try: ' + x for x in row['examples'][:3])
        lines.append('Source: ' + row['source'])
    elif kind == 'Feature guide':
        lines.extend([row['description'], *row['context'], row['effects'], row['confirmation'], row['verification'],
                      'These actions use the controls available for the selected item in the native workspace.',
                      'Related entries: ' + ', '.join(row['native_refs'])])
    else:
        lines.append('This is a source inventory entry. Lucy checks the controls available in your current view before acting.'
                     if kind != 'Backend command' else 'Bactologix handles this operation internally. Its identifier is for reference.')
        for label, key in [('Control labels', 'labels'), ('Observed request fields', 'payload_fields'), ('Backend requests', 'backend_requests')]:
            if row.get(key):
                lines.append(label + ': ' + ', '.join(row[key]))
        if row.get('sources'):
            lines.append('Source: ' + ', '.join(row['sources'][:4]))
    return '\n'.join(lines)


def _listing(query, offset):
    matches = search(query) if query else [row['id'] for row in commands()]
    if not matches:
        return f'No catalogue entries match “{query}”. Try a page name or a task such as “drafts”.', None
    if offset >= len(matches):
        return 'There are no further catalogue entries in this list.', None
    page = matches[offset:offset + PAGE_SIZE]
    heading = f'{len(matches)} catalogue entries' + (f' matching “{query}”' if query else '')
    lines = [heading + f' · {offset + 1}–{offset + len(page)}']
    for identifier in page:
        lines.append(entry_heading(identifier))
    next_page = offset + len(page)
    if next_page < len(matches):
        lines.append('Say “more commands” for the next page.')
    lines.append('Say “explain command” followed by an ID for details.')
    return '\n'.join(lines), next_page if next_page < len(matches) else None


def _feature_question(text):
    """Answer explicit how-to questions using an unambiguous curated topic."""
    question = ' '.join(re.findall(r'[a-z0-9]+', text.casefold()))
    if not re.match(r'^(?:(?:how|where) (?:do|can|should) (?:i|we) |what can (?:i|we) do (?:in|with|on) )', question):
        return None
    # Draft-specific guidance can depend on the run's read mode and saved settings.
    if re.search(r'\b(?:this|my|the current) draft\b|\band then\b', question):
        return None
    words = ' ' + question + ' '
    matches = [guide for guide in features()
               if any(' ' + topic + ' ' in words for topic in guide['topics'])]
    if len(matches) != 1:
        return None
    guide = matches[0]
    return '\n\n'.join([guide['title'], ' '.join(guide['context']), guide['effects'],
                        guide['confirmation'], guide['verification']])


def chat(message, context):
    """Read-only help remains available with Ollama offline, during a draft conversation."""
    text = re.sub(r'^(?:please |lucy[, ]+)', '', message.strip().strip('.!?'), flags=re.I)
    if re.fullmatch(r'(?:help|what can you do(?: in bactologix)?|(?:show(?: me)? |open |browse )?(?:the |your )?(?:command )?catalog(?:ue)?)', text, re.I):
        return {'text': overview(), 'context': context}
    if re.fullmatch(r'(?:list|show)(?: me)? (?:all |the )?feature guides', text, re.I):
        entries = ['Bactologix feature guides', *(entry_heading(g['id']) for g in features()),
                   'Say “explain command” followed by a guide ID for its controls and details.']
        return {'text': '\n'.join(entries), 'context': context}
    detail = re.fullmatch(r'(?:explain|describe|help (?:me )?with) (?:the )?command [`"]?([\w:.*-]+)[`"]?', text, re.I)
    if detail:
        return {'text': describe(detail[1].casefold()), 'context': context}
    find = re.fullmatch(r'(?:search|find in|look (?:in|through)) (?:the |your )?(?:command )?catalog(?:ue)?(?: for)? (.{1,200})', text, re.I)
    listing = re.fullmatch(r'(?:list|show)(?: me)? (?:all |the |your )?(?:catalog(?:ue)? )?commands', text, re.I)
    next_page = re.fullmatch(r'(?:show )?(?:more|next) commands', text, re.I)
    if not (find or listing or next_page):
        guidance = _feature_question(text)
        return {'text': guidance, 'context': context} if guidance else None
    ctx = dict(context)
    cursor = ctx.pop('catalogue_page', None)
    if next_page:
        if (not isinstance(cursor, dict) or not isinstance(cursor.get('query'), str)
                or len(cursor['query']) > 200 or type(cursor.get('offset')) is not int
                or cursor['offset'] < PAGE_SIZE or cursor['offset'] % PAGE_SIZE):
            return {'text': 'There are no further catalogue entries in this list.', 'context': ctx}
    query = cursor['query'] if next_page else find[1].strip(' “”.\'"') if find else ''
    offset = cursor['offset'] if next_page else 0
    result, following = _listing(query, offset)
    if following is not None:
        ctx['catalogue_page'] = {'query': query, 'offset': following}
    return {'text': result, 'context': ctx}
