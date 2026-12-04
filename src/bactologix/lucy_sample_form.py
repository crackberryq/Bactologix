"""Interpret field answers while the native Add a sample dialog is open."""
import re

from .runs import valid_id


LABELS = ('Sample ID', 'Input folder', 'Read mode')
PATH_START = r'(?:[A-Za-z]:[\\/]|\\\\|~/|/)'
FOLDER = re.compile(r'(?:(?:the |my |its )?(?:input )?(?:folder|path)(?: is|:|=)?\s+)?'
                    r'(?P<path>' + PATH_START + r'.*)', re.I)
IDENTIFIER = re.compile(r"(?:(?:the |my |its )?(?:sample |isolate )?(?:id|name)(?: is|:|=)?\s+|"
                        r"(?:(?:my |the )?(?:sample|isolate) is|call it|name it|it['’]s|it is)\s+)(?P<id>[\w.-]+)", re.I)
MODE = re.compile(r'(?:(?:use |using |with |(?:the |my )?(?:read mode|reads|platform) (?:is |are )?))?'
                  r'(?P<mode>illumina|nanopore|ont|hybrid|both|short[ -]reads?|long[ -]reads?|'
                  r'(?:both )?short and long reads|(?:both )?illumina and nanopore)(?: reads?)?(?: only)?', re.I)
RESERVED = set('yes no okay ok hey hi hello stop cancel close done thanks help register save add open import '
               'samples runs jobs back next continue pause resume delete confirm lucy why how what where '
               'please settings notifications refresh'.split())


def _field_answer(text):
    text = text.strip().replace('“', '"').replace('”', '"')
    if text.count('"') not in {0, 2}:
        return None
    if '"' in text:
        # Quote marks are optional around a field value, never part of that value.
        matched = re.fullmatch(r'([^"]*?)"([^"]+)"', text)
        if not matched:
            return None
        text = ''.join(matched.groups())
    mode = MODE.fullmatch(text.rstrip('.'))
    if mode:
        word = mode['mode'].casefold()
        if word in {'both', 'hybrid'} or ' and ' in word:
            return 'Read mode', 'hybrid'
        return 'Read mode', 'illumina_only' if word == 'illumina' or word.startswith('short') else 'ont_only'
    folder = FOLDER.fullmatch(text)
    if folder:
        return 'Input folder', folder['path']
    named = IDENTIFIER.fullmatch(text.rstrip('.'))
    value = named['id'] if named else text
    if not named and value.casefold().rstrip('.') in RESERVED:
        return None
    try:
        return 'Sample ID', valid_id(value)
    except ValueError:
        return None


def _parts(message):
    # Keep quoted folder names intact, including commas and backslashes.
    tokens = re.findall(r'(?:[^,;"“”\n]|"[^"]*"|“[^”]*”)+', message)
    if len(tokens) == 1:
        natural = re.fullmatch(r'(.+?) (?:from|in|at|is at) ("?'+PATH_START+r'.+?)'
                               r'(?: (?:with|using) (.+?))?', message, re.I)
        if natural and _field_answer(natural[1]) and (not natural[3] or MODE.fullmatch(natural[3])):
            tokens = [s for s in natural.groups() if s]
    return [s.strip() for s in tokens if s.strip()]


def sample_form_step(message, snapshot, history):
    """Suggest one verified form edit per step, with no implicit submission."""
    if snapshot.get('location') != 'Add a sample':
        return None
    fields = {}
    for row in snapshot.get('controls', []):
        label = row.get('label')
        if label in LABELS:
            if label in fields or row.get('kind') not in {'field', 'select', 'text', 'input'}:
                return None
            fields[label] = row
    if set(fields) != set(LABELS):
        return None
    text = message.strip()
    if not text or any(text.casefold() == str(row.get('label', '')).casefold() for row in snapshot['controls']):
        return None
    # A single raw path can contain punctuation that would otherwise separate fields.
    if any(char in text for char in ('"', '“', '”')) and sum(text.count(char) for char in ('"', '“', '”')) % 2:
        return {'op': 'answer', 'text': 'A quoted value is missing its closing quote. Could you send it again?'}
    single = _field_answer(text)
    parts = _parts(text)
    if single and (single[0] != 'Input folder' or not any(MODE.fullmatch(s) for s in parts[1:])):
        parts = [text]
    values = {}
    parsed = [_field_answer(part) for part in parts]
    if any(item is None for item in parsed):
        if any(parsed):
            return {'op': 'answer', 'text': 'Please give me the sample name, folder, and read mode separately.'}
        return None
    for label, value in parsed:
        if label in values:
            return {'op': 'answer', 'text': f'I heard two values for {label}. Which one should I use?'}
        values[label] = value
    if not values:
        return None
    for label, value in values.items():
        field = fields[label]
        if field.get('value') == value:
            continue
        if any(row.get('op') == 'set' and row.get('label') == label for row in history):
            return {'op': 'answer', 'text': f'{label} changed before I could verify it. What should it be?'}
        return {'op': 'set', 'id': field['id'], 'value': value}
    missing = [label for label in LABELS[:2] if not fields[label].get('value')]
    if missing:
        return {'op': 'answer', 'text': 'What is the '+missing[0].lower()+' for this sample?'}
    mode = next((opt['label'] for opt in fields['Read mode'].get('options', [])
                 if isinstance(opt, dict) and opt.get('value') == fields['Read mode'].get('value')), '')
    sample = fields['Sample ID']['value']
    return {'op': 'answer', 'text': f'The form is ready for {sample} with {mode or "the selected read mode"}. '
                                     'Say “Register sample” to save it.'}
