"""Preview candidate sample folders at one location explicitly supplied in chat."""
import re

from . import isolate_assistant, local


CANDIDATES = r'(?:new\s+)?(?:samples?|isolates?)(?:\s+folders?)?'
PREFIX = r'(?:(?:please|lucy)[ ,]+|(?:can|could|would) you |i (?:want to|wanna|need to) )*'
LOCATION_LAST = re.compile(
    PREFIX + r'(?:add\s+' + CANDIDATES + r'\s+(?:from|in|on)|'
    r'(?:find|look for|search for|scan for|list)\s+' + CANDIDATES +
    r'\s+(?:in|on|under|inside|from)|search\s+' + CANDIDATES + r'\s+(?:in|on))\s+(.+)', re.I)
LOCATION_FIRST = re.compile(
    PREFIX + r'(?:search|scan|check|look (?:in|on|under))\s+(.+?)\s+for\s+' + CANDIDATES + r'[.?!]?', re.I)
ASK_LOCATION = re.compile(
    PREFIX + r'(?:(?:find|scan for|search for|look for)\s+(?:new )?(?:sample|isolate) folders'
    r'|(?:scan|search) (?:a|my|the) (?:drive|folder)(?: for ' + CANDIDATES + r')?'
    r'|(?:find|look for|search for) ' + CANDIDATES + r' on (?:my|a) drive)[.?!]?', re.I)
DRIVE = re.compile(r'(?:the )?(?:drive\s+([a-z]):?|([a-z]):?\s+drive|([a-z]):)[\\/]?[.?!]?', re.I)


def _named_path(value):
    value = value.strip()
    if drive := DRIVE.fullmatch(value):
        letter = next(part for part in drive.groups() if part)
        return letter.upper() + ':\\'
    value = re.sub(r'^(?:the )?(?:folder|directory|path|drive)\s+', '', value, flags=re.I)
    quoted = re.fullmatch(r'''(?:"([^"]+)"|'([^']+)'|“([^”]+)”|‘([^’]+)’)[.?!]?''', value)
    if quoted:
        value = next(part for part in quoted.groups() if part)
    if DRIVE.fullmatch(value):
        return _named_path(value)
    if re.match(r'(?:[A-Za-z]:[\\/]|/|~/|\\\\)', value):
        return value
    return None


def _ask(store):
    drives = [b['name'].removeprefix('Windows ') for b in local.bookmarks(store)
              if re.fullmatch('Windows [A-Z]:', b['name'])]
    text = 'Which drive or folder should I search? Enter a drive letter such as D: or the full Windows or Linux folder path.'
    if drives:
        text += ' Available Windows drives: ' + ', '.join(drives) + '.'
    return text


def answer(store, message, context, *, conversation_id=None, pending_review=False):
    text = message.strip()
    state = context.get('sample_scan')
    waiting = isinstance(state, dict) and state.get('await') == 'location'
    match = LOCATION_LAST.fullmatch(text) or LOCATION_FIRST.fullmatch(text)
    if match:
        raw = _named_path(match[1])
    elif direct_drive := re.fullmatch(PREFIX + r'(?:scan|search)\s+(.+)', text, re.I):
        if not DRIVE.fullmatch(direct_drive[1]) and not ASK_LOCATION.fullmatch(text):
            return None
        raw = _named_path(direct_drive[1])
    elif ASK_LOCATION.fullmatch(text):
        raw = None
    elif waiting:
        raw = _named_path(text)
        if not raw:
            return None
    else:
        return None

    if pending_review:
        return {'text': 'Finish or cancel the displayed plan before searching for sample folders.',
                'context': context, 'sample_scan': True}

    def reply(body, scan):
        return {'text': body, 'context': {**context, 'sample_scan': scan}, 'sample_scan': True}

    from . import lucy_sample_registration
    lucy_sample_registration.clear_scan(store, conversation_id)
    if not raw:
        return reply(_ask(store), {'await': 'location'})
    try:
        candidate = local.host_path(raw)
        if candidate.is_symlink() or any(parent.is_symlink() for parent in candidate.parents):
            raise ValueError('Choose a folder directly on the drive instead of a symbolic link.')
        path = local.local_path(raw)
        names = isolate_assistant.folders(store, str(path))
    except (OSError, ValueError) as exc:
        return reply(f'I couldn’t scan that location. {exc} Enter another drive or full folder path.', {'await': 'location'})
    total = len(names)
    text = f"I found {total} candidate isolate {'folder' if total == 1 else 'folders'} directly inside {path}."
    if not names:
        text += ' I checked the immediate child folder names for “isolate”. If your samples are inside a project folder, enter its full path.'
        return reply(text, {'await': 'location'})
    text += '\n' + '\n'.join(f'{i}. {name}' for i, name in enumerate(names, 1))
    text += '\nChoose a candidate by number or name to review it for registration.'
    scan = {'root': str(path), 'choices': names}
    if scan_id := lucy_sample_registration.bind_scan(store, conversation_id, str(path), names):
        scan['scan_id'] = scan_id
    return reply(text, scan)
