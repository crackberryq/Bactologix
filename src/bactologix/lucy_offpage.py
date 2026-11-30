"""Resolve catalogue names through the same navigation and controls the browser presents."""
from collections import defaultdict
from functools import cache
import re

from . import lucy_catalog


# These toolbar controls may reset temporary UI fields or refresh a read-only listing
# before showing a dialog. Other intermediate buttons require source-proven transit.
TOOLBAR = {'notifications': 'notifications', 'app-updates': 'app-update', 'get-support': 'support'}
ARTICLES = {'a', 'an', 'the', 'my'}
GENERIC = {'ok', 'yes', 'no', 'back', 'cancel', 'close', 'continue', 'next', 'open', 'register',
           'save', 'confirm', 'edit', 'view', 'show', 'update', 'refresh', 'delete', 'restore',
           'clear', 'previous', 'select', 'choose', 'copy', 'download', 'search', 'options', 'apply'}


def _words(text):
    return ' '.join(w for w in re.findall(r'[^\W_]+', text.casefold()) if w not in ARTICLES)


@cache
def _indexes():
    names = defaultdict(set)
    openers = defaultdict(list)
    for key, row in lucy_catalog.native_catalogue().items():
        group, name = key.split(':', 1)
        if group not in {'ui', 'field'}:
            continue
        for phrase in [name, *row.get('labels', []), *row.get('aliases', [])]:
            term = _words(phrase)
            if term and term not in GENERIC:
                names[(group, term)].add(key)
        if group == 'ui':
            dialogs = set(row.get('transit_dialogs', []))
            if TOOLBAR.get(name) in row.get('opens_dialogs', []):
                dialogs.add(TOOLBAR[name])
            for dialog in dialogs:
                openers[dialog].append(key)
    return names, openers


def _matches(op, target):
    names, _ = _indexes()
    group = 'ui' if op == 'click' else 'field'
    target = target.strip(' .!?"“”')
    # People use an exact visible noun phrase or a qualified native ID. Accept
    # an explicit row qualifier only where its remaining text can be verified.
    if target.casefold().startswith(group + ':'):
        key = target.casefold()
        if key in lucy_catalog.native_catalogue():
            return {key}, ''
    exact = names.get((group, _words(target)))
    if exact:
        return exact, ''
    parts = re.split(r'\s+(?:for|on)\s+', target, maxsplit=1, flags=re.I)
    if len(parts) == 2:
        return names.get((group, _words(parts[0])), set()), parts[1].strip(' .!?"“”')
    return set(), ''


def key_for(control):
    if control.get('native_field'):
        return 'field:' + str(control['native_field'])
    if control.get('native_action'):
        return 'ui:' + str(control['native_action'])
    return ''


def observed_match(op, target, observed):
    key = key_for(observed)
    if not key:
        return False
    matches, scope = _matches(op, target)
    return key in matches and (not scope or _words(scope) in _words(observed.get('target', '')))


def _choose_live(found, qualifier):
    if qualifier:
        wanted = _words(qualifier)
        parts = [c for c in found if (' ' + wanted + ' ') in (' ' + _words(c.get('target', '')) + ' ')]
        if not parts:
            return {'op': 'ask', 'text': 'Which visible target should I use? I could not match “' + qualifier + '” here.'}
        found = parts
    if len(found) > 1:
        labels = [c['label'] + (' · ' + c['target'] if c.get('target') else '') for c in found[:12]]
        return {'op': 'ask', 'text': 'Which control did you mean?\n' + '\n'.join(labels)}
    return found[0]


def _routes(row, controls, page_id, dialog_kind, history):
    """Order reachable, live prerequisite controls by distance. A source location
    describes a possible renderer; selection and visibility come from the next capture."""
    _, openers = _indexes()
    native = lucy_catalog.native_catalogue()
    pages = set(row.get('in_pages', []))
    doors = set()
    for dialog in row.get('in_dialogs', []):
        if dialog == dialog_kind:
            continue
        for key in openers.get(dialog, ()):
            doors.add(key)
            pages.update(native[key].get('in_pages', []))
    # A dialog opener takes precedence over changing pages. Repeated rows need
    # a target; never silently open the first sample/run/job from the list.
    live_doors = [c for c in controls if key_for(c) in doors and
                  not (c.get('disabled') or c.get('manual') or c.get('busy') or c.get('requires_confirmation'))]
    if live_doors:
        # An empty-state call to action often repeats the toolbar's unscoped
        # form opener. Collapse only equal, source-proven pure native bindings.
        if (len({key_for(c) for c in live_doors}) == 1 and
                native[key_for(live_doors[0])].get('transit_dialogs') and
                all(c.get('native_target_id') == '' for c in live_doors)):
            return live_doors[:1], pages
        return live_doors, pages
    if dialog_kind:
        return [], pages
    traversed = {page_id, *(step.get('from_page') for step in history), *(step.get('native_page') for step in history)}
    links = [c for c in controls if c.get('kind') in {'nav','navigation'} and
             c.get('native_page') in pages - traversed and not (c.get('disabled') or c.get('manual') or c.get('busy'))]
    # Prefer the feature's main page among the observed rendering locations.
    guides = lucy_catalog.features()
    preferred = [ref[5:] for guide in guides if row['id'] in guide['native_refs']
                 for ref in guide['native_refs'] if ref.startswith('page:')]
    ordered = sorted(links, key=lambda c: (
        preferred.index(c['native_page']) if c['native_page'] in preferred else len(preferred),
        c['native_page']))
    return ordered[:1], pages


def resolve(op, target, value, message, snapshot, controls, clarification, history):
    """Return a single revalidatable step or a specific reason the target is unavailable."""
    from .lucy_control_planner import _step
    matches, qualifier = _matches(op, target)
    if not matches:
        return None
    native = lucy_catalog.native_catalogue()
    visible = [c for c in controls if key_for(c) in matches]
    if visible:
        choice = _choose_live(visible, qualifier or (clarification if len(visible) > 1 else ''))
        if 'op' in choice:
            return choice
        return _step(choice, op, value, message)
    if len(matches) > 1:
        if clarification:
            selected = {key for key in matches if key.casefold() == clarification.casefold().strip()}
            if len(selected) == 1:
                matches = selected
        if len(matches) > 1:
            return {'op':'ask', 'text':'Several workspace controls match. Which one should I look for?\n' +
                    '\n'.join(sorted(matches)[:12])}
    row = native[next(iter(matches))]
    page_id, dialog_kind = snapshot.get('page_id'), snapshot.get('dialog_kind')
    moves, pages = _routes(row, controls, page_id, dialog_kind, history)
    if moves:
        qualified_door = bool(qualifier and len(moves) > 1 and not moves[0].get('native_page'))
        choice = _choose_live(moves, (qualifier or clarification) if qualified_door or len(moves) > 1 else '')
        return choice if 'op' in choice else _step(choice, 'click', None, message)
    places = [native['page:' + p].get('label') or p for p in sorted(pages) if 'page:' + p in native]
    label = (row.get('labels') or [row['id']])[0]
    if dialog_kind and dialog_kind not in row.get('in_dialogs', []):
        return {'op':'answer', 'text': f'{label} is outside the current dialog. Close it when you are ready' +
                (f' and ask again from {", ".join(places)}.' if places else ', then ask me again.')}
    if places:
        return {'op':'answer', 'text':f'{label} is not available in the current selection. '
                f'Its workspace locations include {", ".join(places)}. Check the selected item and active tab.'}
    return {'op':'answer', 'text':f'{label} is in the catalogue, but I cannot see a matching control or a route to it from this view.'}
