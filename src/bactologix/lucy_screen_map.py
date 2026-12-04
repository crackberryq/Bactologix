"""Browse versioned source evidence locally without loading a live workspace or a model."""
from functools import cache
from importlib.resources import files
import json
import re

from . import __version__
from .lucy_aware import PAGES


GROUPS = {
    'surfaces': 'Screens and dialogs', 'control_sites': 'Control sites', 'read_sites': 'Display sites',
    'scenarios': 'Source conditions', 'config_fields': 'Default configuration fields',
    'gaps': 'Source gaps and runtime limits', 'runtime_checks': 'Browser scenarios',
}
ALIASES = {
    'controls': 'control_sites', 'readings': 'read_sites', 'states': 'scenarios',
    'fields': 'config_fields', 'checks': 'runtime_checks',
}
PAGE_SIZE = 8
MAP = r'(?:the |my |your )?(?:full |detailed )?(?:streamlit |workspace )?screen map'
ID = r'[a-z][\w.-]*:[\w:.*-]+'
GUIDE = ('Source records describe what the application can render. Browser scenarios identify the fixtures '
         'and assertions checked at runtime. Ask “Show screen map in Runs”, “Search the screen map for swap”, '
         'or “List screen map gaps”.')


# A map is a historical source audit. Never relabel older browser evidence.
REFERENCE_VERSION = {'0.1.0a178.dev1': '0.1.0a177.dev1'}.get(__version__, __version__)


def provenance():
    return (f'Source snapshot · Bactologix {data()["app_version"]}. '
            'Line numbers and browser observations refer to that build. Use the live view for current controls.')


@cache
def data():
    doc = json.loads(files(__package__).joinpath('data', 'lucy_screen_map.json').read_text(encoding='utf-8'))
    if doc['schema_version'] != 1 or doc['app_version'] != REFERENCE_VERSION:
        raise ValueError('The packaged screen map has a different schema or application version.')
    return doc


def group_name(value):
    value = value.lower().replace(' ', '_')
    return ALIASES.get(value, value)


def _areas(row):
    areas = {a.casefold() for a in (*row.get('surfaces', []), *row.get('in_dialogs', []), *row.get('in_pages', []))}
    areas.update(a.partition(':')[2] for a in tuple(areas) if ':' in a)
    areas.update(title.casefold() for key, title in PAGES.items() if key in areas)
    return areas


def _terms(text):
    split_names = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    return set(re.findall(r'[^\W_]+', (text + ' ' + split_names).casefold()))


@cache
def _index():
    index = {}
    for group in GROUPS:
        for row in data()[group]:
            key = row['id'].casefold()
            area = _areas(row)
            labels = _terms(row['label'] + ' ' + row['id'])
            # Exact source and handler/selector queries are useful for catalogue maintenance.
            text = json.dumps(row, ensure_ascii=False) + ' ' + ' '.join(sorted(area))
            index[key] = (group, row, area, labels, _terms(text))
    return index


def find(query='', area='', group=''):
    words = _terms(query.strip())
    query = query.strip().casefold()
    area = area.strip().casefold()
    matches = []
    for key, (category, row, locations, terms, fulltext) in _index().items():
        if (group and category != group) or (area and area not in locations):
            continue
        if query and query != key and not words <= fulltext:
            continue
        rank = (query == key, bool(query and query == row['label'].casefold()), len(words & terms))
        matches.append((rank, key))
    # Preserve stable source/browse order when relevance ties.
    matches.sort(key=lambda match: match[0], reverse=True)
    return [key for _, key in matches]


def _clip(value, length):
    return value if len(value) <= length else value[:length - 1].rstrip() + '…'


def heading(identifier):
    group, row, *_ = _index()[identifier.casefold()]
    return f'{row["id"]} · {_clip(row["label"], 96)} · {GROUPS[group]}'


def describe(identifier):
    record = _index().get(identifier.casefold())
    if record is None:
        return None
    group, row, *_ = record
    parts = [heading(identifier), provenance(), 'Source · ' + row['source']]
    for key, value in row.items():
        if key in {'id', 'label', 'source'} or value is None or value == [] or value == '':
            continue
        content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        parts.append(key.replace('_', ' ').capitalize() + ' · ' + _clip(content, 280))
    parts.append('Evidence · ' + ('Observed in the identified browser fixture.' if group == 'runtime_checks'
                                  else 'Static application source. Availability depends on workspace state.'))
    return '\n'.join(parts)


def summary():
    mapping = data()
    gaps = ', '.join(f'{kind.replace("_", " ")} ({count})' for kind, count in mapping['gap_kinds'].items())
    return '\n'.join([f'Workspace screen map · Bactologix {__version__}', provenance(),
                      *(f'{label} · {mapping["coverage"][group]}' for group, label in GROUPS.items()),
                      'Gap detail · ' + gaps, GUIDE])


def page(query, area, group, offset, size):
    matches = find(query, area, group)
    selected = matches[offset:offset+size]
    if not selected:
        return 'No screen-map entries on this page for these filters.', None
    end = offset + len(selected)
    title = GROUPS.get(group, 'Screen map') + (f' in {area}' if area else '') + (f' matching “{query}”' if query else '')
    text = '\n'.join([f'{title} · {offset + 1}–{end} of {len(matches)}', provenance(), *(heading(key) for key in selected)])
    return text, end if end < len(matches) else None


def chat(message, context):
    """Only explicit metadata requests enter the map. Keep raw map data out of planning contexts."""
    text = re.sub(r'^(?:please |lucy[, ]+)', '', message.strip().strip('.!?'), flags=re.I)
    cursor = context.get('catalogue_page')
    following = re.fullmatch(r'(?:show )?(?:more|next) screen map (?:entries|items|results)', text, re.I)
    if not following and not re.search(r'\bscreen map\b', text, re.I):
        return None
    ctx = dict(context)
    ctx.pop('catalogue_page', None)
    query = area = group = ''
    offset = 0
    if following:
        if not isinstance(cursor, dict) or cursor.get('group') != 'screen_map':
            return {'text': 'Ask for a screen map listing first.', 'context': ctx}
        offset, group = cursor.get('offset'), cursor.get('map_type')
        query, area = cursor.get('query'), cursor.get('area')
        if (type(offset) is not int or offset < PAGE_SIZE or offset % PAGE_SIZE or
                group not in ('', *GROUPS) or not isinstance(query, str) or len(query) > 200 or
                not isinstance(area, str) or len(area) > 150):
            return {'text': 'Ask for a new screen map listing.', 'context': ctx}
    elif detail := re.fullmatch(r'(?:explain|describe|show) ' + MAP + r' (?:entry )?(' + ID + r')', text, re.I):
        return {'text': describe(detail[1]) or 'No screen map entry matches that ID.', 'context': ctx}
    elif search := re.fullmatch(r'(?:search|find in) ' + MAP + r' for (.{1,200})', text, re.I):
        query = search[1].strip(' “”.\'"')
    elif listing := re.fullmatch(r'(?:show|list|browse|open)(?: me)? ' + MAP +
                                 r'(?: (entries|items|controls|readings|fields|states|gaps|checks|surfaces))?'
                                 r'(?: (?:in|for) (.{1,150}))?', text, re.I):
        if not listing[1] and not listing[2]:
            return {'text': summary(), 'context': ctx}
        group = group_name(listing[1] or '') if (listing[1] or '').lower() not in ('entries', 'items') else ''
        area = listing[2] or ''
    else:
        return None
    output, more = page(query, area, group, offset, PAGE_SIZE)
    if more is not None:
        ctx['catalogue_page'] = {'group': 'screen_map', 'map_type': group, 'query': query, 'area': area, 'offset': more}
        output += '\nSay “More screen map entries” to continue.'
    output += '\nSay “Explain screen map entry” and its ID for the source and conditions.'
    return {'text': output, 'context': ctx}
