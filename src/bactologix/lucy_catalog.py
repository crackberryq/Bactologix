"""Read the packaged Lucy catalogue. Looking up a command never executes it."""
from collections import Counter
from difflib import get_close_matches
from functools import cache
from importlib.resources import files
import json
import re

from . import __version__
from .lucy_native_catalog import enrich_native
from .lucy_plan_routes import NATIVE_GOAL_ROUTES, native_view_effects
from .lucy_read_hints import REPORT_ROUTES, RESOURCE_ROUTES


# Permissions are code. Adding text to the catalogue never grants model access.
ROUTES = frozenset({'count_samples', 'add_samples', 'hybas_results', 'plan_assembly',
                    'draft_settings', 'list_drafts', *REPORT_ROUTES, *RESOURCE_ROUTES})
GROUPS = {
    'ui_actions': ('ui', 'Native UI action'),
    'backend_commands': ('backend', 'Backend command'),
    'navigation': ('page', 'Workspace page'),
    'ui_action_families': ('family', 'Native UI action family'),
    'ui_fields': ('field', 'Native UI field'),
    'dialogs': ('dialog', 'Native dialog'),
    'dynamic_sites': ('site', 'Dynamic source site'),
}
# Type names can be used directly by a researcher or by the command-line interface.
TYPE_NAMES = {
    'commands': ('conversational commands', 'chat commands', 'commands', 'command'),
    'features': ('feature guides', 'guides', 'guide', 'features'),
    'readings': ('screen readings', 'readings', 'visible readings', 'screen observations'),
    'ui_actions': ('native controls', 'ui controls', 'native ui actions', 'ui actions', 'controls', 'buttons'),
    'backend_commands': ('backend commands', 'backend requests', 'backend operations', 'backend'),
    'ui_fields': ('form fields', 'native fields', 'fields'),
    'navigation': ('workspace pages', 'pages', 'navigation'),
    'dialogs': ('native dialogs', 'dialogs', 'windows'),
    'ui_action_families': ('action families', 'control families', 'families'),
    'dynamic_sites': ('dynamic source sites', 'dynamic sites', 'source sites'),
}
COVERAGE_LABELS = {
    'internal_reference': 'Internal backend reference',
    'unavailable': 'Unavailable in this build',
    'conversation_linked': 'Native entry linked to a conversational command',
    'live_control': 'Control requires the current native view',
    'live_page': 'Page requires workspace navigation',
    'live_dialog': 'Dialog requires a current target or entry point',
    'runtime_family': 'Control family resolved at runtime',
    'dynamic_source_site': 'Dynamic expression resolved at runtime',
    'human_input': 'Manual input in the native workspace',
    'assistant_interface': 'Lucy chat interface',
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


def readings():
    return _read('lucy_screen_readings.json')['readings']


def inventory():
    return _read('lucy_native_inventory.json')


@cache
def native_catalogue():
    """Attach semantic records to the source evidence; never infer an executable binding."""
    native = inventory()
    descriptions = enrich_native(native, commands(), features())
    from .lucy_plan_native import catalogue_access
    view_effects = native_view_effects()
    rows = {}
    for group, (prefix, _) in GROUPS.items():
        for entry in native[group]:
            name = entry.get('id') or entry['prefix']
            identifier = f'{prefix}:{name}'
            rows[identifier] = {**entry, **descriptions[identifier], 'id': identifier, 'type': group}
            if prefix in {'ui','page','field'}:
                rows[identifier]['native_access'] = catalogue_access(identifier, rows[identifier])
            if identifier in view_effects:
                rows[identifier]['reviewed_view_effect'] = view_effects[identifier]
            if identifier in NATIVE_GOAL_ROUTES:
                rows[identifier]['dedicated_routes'] = NATIVE_GOAL_ROUTES[identifier]
    return rows


@cache
def coverage():
    by_type = {group: Counter() for group in GROUPS}
    by_kind = Counter()
    for row in native_catalogue().values():
        by_type[row['type']][row['coverage']] += 1
        by_kind[row['coverage']] += 1
    return {
        'types': {'commands': len(commands()), 'features': len(features()), 'readings': len(readings()),
                  **{group: len(inventory()[group]) for group in GROUPS}},
        'commands_with_handler_and_test_references': sum(bool(c.get('source') and c.get('tests')) for c in commands()),
        'model_routes': len(_by_route()),
        'native_entries_by_evidence': dict(sorted(by_kind.items())),
        'native_evidence_by_type': {group: dict(sorted(counts.items())) for group, counts in by_type.items()},
        'evidence_labels': COVERAGE_LABELS,
        'screen_readings_by_access': dict(sorted(Counter(r['access'] for r in readings()).items())),
    }


def export():
    from . import lucy_screen_map
    return {'schema_version': 1, 'app_version': __version__, 'commands': commands(),
            'features': features(), 'screen_readings': readings(),
            'screen_reading_access_modes': _read('lucy_screen_readings.json')['access_modes'],
            'native_inventory': inventory(),
            'native_catalogue': native_catalogue(), 'coverage_summary': coverage(),
            'screen_map': lucy_screen_map.data()}


def _terms(value):
    return {w.rstrip('s') if len(w) > 3 else w for w in re.findall(r'[a-z0-9]+', value.lower())}


def _keywords(query):
    return _terms(query) - {'the', 'with', 'and', 'for', 'a', 'an', 'to', 'of', 'i', 'can', 'how', 'do',
                            'in', 'what', 'my', 'me', 'on', 'at', 'is', 'are', 'we', 'our', 'command'}


@cache
def _index():
    rows = {row['id']: ('Lucy command', row) for row in commands()}
    rows.update({row['id']: ('Feature guide', row) for row in features()})
    rows.update({row['id']: ('Screen reading', row) for row in readings()})
    for identifier, row in native_catalogue().items():
        rows[identifier] = (GROUPS[row['type']][1], row)
    return rows


def has_entry(identifier):
    return identifier in _index()


def entry_heading(identifier):
    kind, row = _index()[identifier]
    return f'{identifier} · {row["title"]} · {kind}'


def _domains(row):
    return [row['domain']] if 'domain' in row else row['domains']


@cache
def areas():
    return sorted({area for _, row in _index().values() for area in _domains(row)}, key=str.casefold)


def group_for(name):
    norm = name.strip().casefold().replace('_', ' ')
    return next((g for g, names in TYPE_NAMES.items() if norm == g.replace('_', ' ') or norm in names), None)


@cache
def _search_documents():
    docs = {}
    for identifier, (_, row) in _index().items():
        names = [row['title'], identifier.partition(':')[2] or identifier,
                 *row.get('labels', []), *row.get('aliases', [])]
        primary = _terms(' '.join(names))
        searchable = ' '.join([row.get('intent', row.get('description', '')),
                               row.get('reviewed_view_effect', ''),
                               *row.get('examples', []), *row.get('topics', []),
                               *_domains(row), *row.get('parameters', [])])
        # Native labels use “download” for exported files. Include the user's ordinary
        # wording in discovery and keep it below an exact label in the rank.
        alternate = {'export'} if 'download' in primary else set()
        docs[identifier] = (primary, primary | alternate | _terms(searchable),
                            [_keywords(s) for s in names if s.strip()],
                            {_normalized(s) for s in names if s.strip()},
                            primary | alternate | _terms(row.get('intent', row.get('description', ''))))
    return docs


def _normalized(text):
    return ' '.join(re.findall(r'[a-z0-9]+', text.casefold()))


def browse(group='', area=''):
    """Stable inventory order for browsing, with explicit scope and no workspace side effects."""
    area = area.strip().casefold()
    return [identifier for identifier, (kind, row) in _index().items()
            if (not group or group == row.get('type') or
                (group == 'commands' and kind == 'Lucy command') or (group == 'features' and kind == 'Feature guide') or (group == 'readings' and kind == 'Screen reading'))
            and (not area or any(d.casefold() == area for d in _domains(row)))]


def literal_search(query, *, group='', area=''):
    """Rank qualified IDs, labels and natural aliases before descriptions and examples."""
    query = query.strip().casefold()
    words = _keywords(query)
    if not words:
        return []
    matches = []
    documents = _search_documents()
    phrase = _normalized(query)
    for identifier in browse(group, area):
        primary, all_words, name_sets, names, intent_terms = documents[identifier]
        if identifier.casefold() == query:
            score = 10000
        elif words <= all_words:
            score = (100 * (phrase in names) + 50 * (words in name_sets)
                     + 5 * (words <= intent_terms) + 10 * len(words & primary) + 3 * int(':' not in identifier or identifier.startswith('feature:'))
                     + int(identifier.startswith('ui:')))
        else:
            continue
        matches.append((-score, identifier))
    return [entry for _, entry in sorted(matches)]


# Approximate matches can suggest a lookup or a page. They never resolve a
# record ID, select a control, or grant permission to dispatch a command.
_LOOKUPS = frozenset({
    'count_samples', 'list_samples', 'recall_isolate', 'list_saved_drafts',
    'list_isolate_runs', 'draft_status', 'workspace_results', 'hybas_results',
    'list_controls', 'read_view', 'read_control', 'host_capacity', 'job_resource_usage',
    'ask_open_report', 'list_jobs',
})
_FILLER = frozenset('show list check any please get open take find about many have there you this that here '
                    'use ask which one where something'.split())


def _topics(text):
    # Discard punctuation typed inside words ("re[ortd"). This representation
    # is only used to find topics, never to rewrite names in the actual request.
    words = _keywords(re.sub(r'[^\w\s-]', '', text)) - _FILLER
    return {word for word in words if word.isalpha() and len(word) >= 3}


def _fragments(text):
    phrase = ' ' + _normalized(text) + ' '
    return {phrase[i:i+3] for i in range(len(phrase) - 2)}


@cache
def _lookup_phrases():
    phrases = {}
    vocabulary = set()
    for identifier, (_, row) in _index().items():
        if identifier.startswith('page:'):
            texts = [row['title'], *row.get('labels', [])]
        elif identifier in _LOOKUPS and row.get('operation') == 'read':
            texts = [row['title'], *row['examples']]
        else:
            continue
        phrases[identifier] = [(_topics(text), _fragments(text)) for text in texts]
        for words, _ in phrases[identifier]:
            vocabulary.update(words)
    return phrases, vocabulary


def _overlap(left, right):
    return 2 * len(left & right) / (len(left) + len(right))


def lookup_suggestions(query, *, group='', area=''):
    """Rank a few close, read-only catalogue topics without changing user input."""
    if not query or len(query) > 2000:
        return []
    # Keep qualified IDs, filenames and names with digits out of the spelling
    # vocabulary while still recognising the surrounding question.
    query = ' '.join(word for word in query.split() if not re.search(r'[\d:_./\\-]', word.strip('.')))
    if not query:
        return []
    phrases, vocabulary = _lookup_phrases()
    wanted = set()
    for word in _topics(query):
        if word in vocabulary:
            wanted.add(word)
        elif 4 <= len(word) <= 30:
            wanted.update(get_close_matches(word, vocabulary, n=2, cutoff=0.75))
    if not wanted:
        return []
    if 'isolate' in wanted:
        wanted.add('sample')
    fragments = _fragments(query)
    allowed = set(browse(group, area)) if group or area else None
    ranked = []
    for identifier, examples in phrases.items():
        if allowed is not None and identifier not in allowed:
            continue
        # Match subjects even when word order changes. Character triples
        # retain useful distinctions such as "how many" versus "show me".
        score = max((_overlap(wanted, words) + _overlap(fragments, chars)
                     for words, chars in examples if wanted & words), default=0)
        if score >= 0.35:
            ranked.append((score, identifier))
    if not ranked:
        return []
    ranked.sort(key=lambda match: (-match[0], match[1]))
    return [identifier for score, identifier in ranked[:3] if score >= ranked[0][0] * 0.75]


def with_suggestions(query, matches, *, group='', area=''):
    # Preserve exact identifiers, native labels and existing non-read matches.
    suggestions = lookup_suggestions(query, group=group, area=area)
    if not suggestions:
        return matches
    first = matches[:1]
    if first and _normalized(query) in _search_documents()[first[0]][3]:
        return matches
    if first and first[0] in _LOOKUPS:
        first = []
    return list(dict.fromkeys([*first, *suggestions, *matches]))


def search(query, *, group='', area=''):
    matches = literal_search(query, group=group, area=area)
    return with_suggestions(query, matches, group=group, area=area)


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


def native_hint(action_id):
    """Short advisory text for an observed control. The native capture still owns its ID."""
    if not isinstance(action_id, str):
        return None
    identifier = action_id if ':' in action_id else 'ui:' + action_id
    row = native_catalogue().get(identifier)
    if row is None:
        for family in inventory()['ui_action_families']:
            if identifier.startswith('ui:' + family['prefix']):
                row = native_catalogue()['family:' + family['prefix']]
                break
    if row is None:
        return None
    return ' '.join([row['intent'], *row.get('aliases', [])]).strip()[:180]


def coverage_text():
    data = coverage()
    counts = data['types']
    lines = [f"Catalogue coverage · Bactologix {__version__}",
             f"{data['commands_with_handler_and_test_references']} conversational commands cite their implementation and tests. "
             f"{data['model_routes']} are registered model routes. {counts['features']} guides describe workflows.",
             "Native inventory by type"]
    lines.extend(f"{TYPE_NAMES[group][0].capitalize()} · {counts[group]}" for group in GROUPS)
    lines.append(f"Screen reading families · {counts['readings']}")
    for access, count in data['screen_readings_by_access'].items():
        lines.append(f"{_read('lucy_screen_readings.json')['access_modes'][access]} · {count}")
    lines.append("Evidence for native entries")
    lines.extend(f"{COVERAGE_LABELS.get(key, key)} · {count}"
                 for key, count in data['native_entries_by_evidence'].items())
    lines.append('Source counts describe this build. Actual availability depends on the selected item and active view. '
                 'Ask “Show the screen map” for item-level sources and browser scenarios.')
    return '\n'.join(lines)


def overview():
    counts = coverage()['types']
    return (f'Lucy command catalogue · Bactologix {__version__}\n'
            f'{counts["commands"]} conversational commands, {counts["features"]} feature guides, '
            f'{counts["readings"]} screen reading families, {counts["ui_actions"]} native UI actions and {counts["backend_commands"]} backend commands.\n'
            + 'Areas: ' + ', '.join(areas()) + '.\n'
            'Try “Show the screen map”, “List catalogue commands”, “List screen readings in Runs”, “List native controls in Storage”, “Show catalogue coverage”, '
            '“Search the catalogue for drafts”, or “How do I check my environments?”.')


def describe(identifier):
    record = _index().get(identifier)
    if not record:
        return f'No catalogue entry has the ID “{identifier}”. Try searching the catalogue by task.'
    kind, row = record
    lines = [f'{row["title"]} · {identifier}', kind]
    if kind == 'Lucy command':
        lines.extend([row['description'], 'Context: ' + ' '.join(row['context'])] if row['context'] else [row['description']])
        for arg in row['inputs']:
            required = 'required' if arg['required'] else 'optional'
            lines.append(f'{arg["name"]} ({arg["type"]}, {required}): {arg["description"]}')
        for label, key in [('Effect', 'effects'), ('Confirmation', 'confirmation'), ('Verified by', 'verification')]:
            lines.append(f'{label}: {row[key]}')
        lines.extend('Try: ' + x for x in row['examples'][:3])
        lines.append('Source: ' + row['source'])
        lines.append('Test references: ' + ', '.join(row['tests']))
        lines.append('Model route: ' + (row['route'] or 'Handled by the conversation or current native control.'))
    elif kind == 'Screen reading':
        access = _read('lucy_screen_readings.json')['access_modes'][row['access']]
        lines.extend([row['description'], f"Read access: {access}", f"Visible when: {row['scope']}",
                      'Workspace views: ' + ', '.join(row['views']),
                      'Renderer: ' + ', '.join(row['sources'])])
    elif kind == 'Feature guide':
        lines.extend([row['description'], *row['context'], row['effects'], row['confirmation'], row['verification'],
                      'These actions use the controls available for the selected item in the native workspace.',
                      'Related entries: ' + ', '.join(row['native_refs'])])
    else:
        lines.extend([row['intent'], 'Area: ' + ', '.join(_domains(row)),
                      'Coverage: ' + COVERAGE_LABELS.get(row['coverage'], row['coverage'])])
        for label, key in [('Where', 'scope'), ('Target', 'target'), ('Available when', 'eligibility'),
                           ('Effect', 'effect'), ('Confirmation', 'confirmation'), ('Check the result', 'verification')]:
            lines.append(f'{label}: {row[key]}')
        if row.get('native_access'):
            access = row['native_access']
            lines.append(f"Native access · {access['execution'].replace('_', ' ')} · {access['reason']}")
        if row.get('reviewed_view_effect'):
            lines.append('Native effect · ' + row['reviewed_view_effect'])
        for route in row.get('dedicated_routes', ()):
            lines.append(f"Reviewed goal · {route['tool']} · {route['scope']}")
        for name, explanation in row.get('parameter_descriptions', {}).items():
            lines.append(f'Input {name}: {explanation}')
        for label, key in [('Control labels', 'labels'), ('Input types', 'field_types'), ('Choices', 'choices'),
                           ('Observed request fields', 'payload_fields'), ('Backend requests', 'backend_requests'),
                           ('Possible job types', 'job_types'), ('Observed response fields', 'response_fields'),
                           ('Recorded responses', 'response_notes'), ('Implementation calls', 'implementation_calls'),
                           ('Related entries', 'related')]:
            if row.get(key):
                lines.append(label + ': ' + ', '.join(row[key]))
        lines.extend('Example: ' + example for example in row['examples'][:3])
        if row.get('sources'):
            lines.append('Source: ' + ', '.join(row['sources'][:4]))
    return '\n'.join(lines)


def _listing(query, offset, group='', area=''):
    matches = search(query, group=group, area=area) if query else browse(group or ('' if area else 'commands'), area)
    if not matches:
        subject = query or ' '.join([TYPE_NAMES[group][0] if group else 'entries', 'in', area]).strip()
        return f'No catalogue entries match “{subject}”. Try a page name or a task such as “drafts”.', None
    if offset >= len(matches):
        return 'There are no further catalogue entries in this list.', None
    page = matches[offset:offset + PAGE_SIZE]
    heading = f'{len(matches)} ' + (TYPE_NAMES[group][0] if group else 'catalogue entries')
    if area:
        heading += f' in {area}'
    if query:
        heading += f' matching “{query}”'
    lines = [heading + f' · {offset + 1}–{offset + len(page)}']
    for identifier in page:
        lines.append(entry_heading(identifier))
    next_page = offset + len(page)
    if next_page < len(matches):
        lines.append('Say “more commands” for the next page.')
    lines.append('Ask what a listed control does, or say “explain command” followed by its ID.')
    return '\n'.join(lines), next_page if next_page < len(matches) else None


def _how_to(text):
    """Keep workspace questions with the live handlers and answer general questions from the catalogue."""
    question = _normalized(text)
    if re.search(r'\b(?:this|my|the current) draft\b|\band then\b', question):
        return None
    field_question = re.fullmatch(r'(?:what can (?:i|we) enter (?:for|in)|'
                                  r'(?:what|which) (?:values|options|choices) are (?:allowed|available|valid) for|'
                                  r'where (?:is|can i find)) (?:the )?(.+?)(?: field)?', question)
    if field_question:
        query = field_question[1]
        keys = [key for key in search(query, group='ui_fields') if _keywords(query) in _search_documents()[key][2]]
        if len(keys) == 1:
            return describe(keys[0])
    match = re.fullmatch(r'(?:how|where) (?:do|can|should) (?:i|we) (.+)|'
                         r'what can (?:i|we) do (?:in|with|on) (.+)|'
                         r'what does (.+?) do|(?:explain|describe) (?:the )?(.+?) (?:button|control|field)', question)
    if not match:
        return None
    query = next(part for part in match.groups() if part)
    target_type = 'ui_fields' if re.search(r'\bfield(?: do)?$', question) else 'ui_actions'
    query = re.sub(r' (?:button|control|field)$', '', query)
    words = ' ' + question + ' '
    guides = [guide for guide in features() if any(' ' + topic + ' ' in words for topic in guide['topics'])]
    query_words = _keywords(query)
    documents = _search_documents()
    # An area match can help someone browse. By itself it does not establish
    # that a control performs the operation in their question.
    controls = [key for key in search(query, group=target_type) if query_words <= documents[key][4]]
    exact = [key for key in controls if query_words in documents[key][2]]
    if len(guides) == 1 and not (match[3] or match[4]):
        guide = guides[0]
        return '\n\n'.join([guide['title'], ' '.join(guide['context']), guide['effects'],
                                guide['confirmation'], guide['verification']])
    if len(exact) == 1:
        return describe(exact[0])
    # If the name is shared, let the reader choose among actual controls; this is help only.
    if controls and (len(query_words) > 1 or match[3] or match[4]):
        if len(controls) == 1:
            return describe(controls[0])
        return 'Matching catalogue entries\n' + '\n'.join(entry_heading(key) for key in controls[:5])
    return None


def _browse_request(text):
    """Accept native inventory requests without diverting questions about controls on the active screen."""
    request = _normalized(text)
    match = re.fullmatch(r'(?:list|show|browse)(?: me)? (?:all |the |your )?(.+)|'
                         r'(?:what|which) (.+?) (?:are available|are there|can i browse)(.*)', request)
    if not match:
        return None
    subject = match[1] or (match[2] + match[3])
    subject = re.sub(r'^catalog(?:ue)? ', '', subject)
    parts = re.split(r' (?:in|for|under|from) ', subject, maxsplit=1)
    group_text = parts[0]
    area = parts[1] if len(parts) == 2 else ''
    group = group_for(group_text)
    if group is None:
        return None
    if not area and group_text in {'controls', 'buttons'} and 'catalog' not in request:
        return None
    if area:
        for name in areas():
            if area == name.casefold():
                return group, name
        return None
    return group, ''


def reading_help(message, context):
    """Recognize explicit reading catalogue requests ahead of either conversation mode."""
    from . import lucy_screen_map
    if result := lucy_screen_map.chat(message, context):
        return result
    text = re.sub(r'^(?:please |lucy[, ]+)', '', message.strip().strip('.!?'), flags=re.I)
    cursor = context.get('catalogue_page')
    if re.fullmatch(r'(?:show )?(?:more|next) (?:commands|entries|pages|results|readings)', text, re.I):
        if isinstance(cursor, dict) and cursor.get('group') == 'readings':
            return chat(text, context)
        if text.casefold().endswith('readings'):
            return {'text': 'There are no further screen readings in this list. Ask “List screen readings”.', 'context': context}
        return None
    if not re.search(r'\breadings?\b', text, re.I):
        return None
    group_area = _browse_request(text)
    detail = re.fullmatch(r'(?:explain|describe|help (?:me )?with) (?:the )?command [`"]?reading:[\w-]+[`"]?', text, re.I)
    if detail or (group_area and group_area[0] == 'readings'):
        return chat(text, context)
    return None


def chat(message, context):
    """Read-only help remains available with Ollama offline, during a draft conversation."""
    from . import lucy_screen_map
    if result := lucy_screen_map.chat(message, context):
        return result
    text = re.sub(r'^(?:please |lucy[, ]+)', '', message.strip().strip('.!?'), flags=re.I)
    if re.fullmatch(r'(?:help|what can you do(?: in bactologix)?|(?:show(?: me)? |open |browse )?(?:the |your )?(?:command )?catalog(?:ue)?)', text, re.I):
        return {'text': overview(), 'context': context}
    if re.fullmatch(r'(?:(?:show|list|what is)(?: me)? (?:the )?)?(?:command |catalog(?:ue)? |command catalog(?:ue)? )coverage|'
                    r'(?:what|which) commands (?:are|have been) tested', text, re.I):
        return {'text': coverage_text(), 'context': context}
    if re.fullmatch(r'(?:list|show)(?: me)? (?:the )?(?:catalog(?:ue)? )?areas|(?:what|which) areas can i browse', text, re.I):
        return {'text': 'Catalogue areas · ' + ', '.join(areas()) + '.\nTry “List native controls in Storage”.',
                'context': context}
    if re.fullmatch(r'(?:list|show)(?: me)? (?:all |the )?feature guides', text, re.I):
        entries = ['Bactologix feature guides', *(entry_heading(g['id']) for g in features()),
                   'Say “explain command” followed by a guide ID for its controls and details.']
        return {'text': '\n'.join(entries), 'context': context}
    detail = re.fullmatch(r'(?:explain|describe|help (?:me )?with) (?:the )?command [`"]?([\w:.*-]+)[`"]?', text, re.I)
    if detail:
        return {'text': describe(detail[1].casefold()), 'context': context}
    find = re.fullmatch(r'(?:search|find in|look (?:in|through)) (?:the |your )?(?:command )?catalog(?:ue)?(?: for)? (.{1,200})', text, re.I)
    group_area = _browse_request(text) if not find else None
    next_page = re.fullmatch(r'(?:show )?(?:more|next) (?:commands|controls|entries|fields|pages|results|readings)', text, re.I)
    if not (find or group_area or next_page):
        guidance = _how_to(text)
        return {'text': guidance, 'context': context} if guidance else None
    ctx = dict(context)
    cursor = ctx.pop('catalogue_page', None)
    if next_page:
        if (not isinstance(cursor, dict) or not isinstance(cursor.get('query'), str)
                or len(cursor['query']) > 200 or type(cursor.get('offset')) is not int
                or cursor['offset'] < PAGE_SIZE or cursor['offset'] % PAGE_SIZE
                or not isinstance(cursor.get('group', ''), str) or cursor.get('group', '') not in ('', *TYPE_NAMES)
                or not isinstance(cursor.get('area', ''), str) or cursor.get('area', '') not in ('', *areas())):
            return {'text': 'There are no further catalogue entries in this list.', 'context': ctx}
        query, offset = cursor['query'], cursor['offset']
        group, area = cursor.get('group', ''), cursor.get('area', '')
    else:
        query = find[1].strip(' “”.\'"') if find else ''
        offset = 0
        group, area = group_area or ('', '')
    result, following = _listing(query, offset, group, area)
    if following is not None:
        ctx['catalogue_page'] = {'query': query, 'offset': following, 'group': group, 'area': area}
    return {'text': result, 'context': ctx}
