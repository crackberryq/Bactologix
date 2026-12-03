"""Bind a numbered local folder selection to a reviewed native sample registration."""
from functools import lru_cache
from pathlib import Path
import re
import secrets
from threading import RLock

from . import lucy_aware, lucy_sample_form, runs
from .lucy_dialogue import _position


# Local session memory expires on restart. A stale or forged browser transcript cannot register a path.
_lock = RLock()
MODE_NAMES = {'illumina_only': 'Illumina only', 'ont_only': 'ONT only', 'hybrid': 'Hybrid'}
REGISTER = re.compile(r'(?:yes[, ]+)?(?:please )?(?:register(?: (?:it|(?:this |the |my |the selected )?(?:sample|isolate)))?'
                      r'|save (?:it|(?:this |the |my )?(?:sample|isolate)))(?: please)?', re.I)
CANCEL = re.compile(r'(?:cancel|cancel (?:sample registration|registration|selection)|never ?mind)', re.I)
NUMBER = re.compile(r'(?:choose |pick |use |select )?(?:(?:candidate|folder|number|sample)\s*#?\s*|#)(\d+)', re.I)


@lru_cache(maxsize=128)
def _session(workspace, conversation):
    return {}


def _record(store, cid):
    if not isinstance(cid, str) or not lucy_aware.CID.fullmatch(cid):
        return None
    return _session(str(store.home), cid)


def clear_scan(store, conversation_id):
    with _lock:
        record = _record(store, conversation_id)
        if record is not None:
            record.clear()


def bind_scan(store, conversation_id, root, choices):
    """Retain the scanner's exact ordered candidate IDs and resolved search root."""
    with _lock:
        record = _record(store, conversation_id)
        if record is None:
            return None
        record.clear()
        token = secrets.token_hex(16)
        record.update(scan_id=token, root=str(Path(root).resolve()), choices=tuple(choices))
        return token


def _bound_folder(record):
    path = Path(record['root']) / record['sid']
    if path.parent != Path(record['root']) or path.is_symlink() or path.resolve() != path or not path.is_dir():
        raise ValueError('The selected folder has changed. Search for sample folders again.')
    info = path.stat()
    return str(path), (info.st_dev, info.st_ino)


def answer(store, message, context, *, conversation_id=None):
    state = context.get('sample_scan')
    if not isinstance(state, dict) or not state.get('choices'):
        return None
    text = message.strip().rstrip('.!').strip()
    choices = state['choices'] if isinstance(state['choices'], list) else []
    special = NUMBER.fullmatch(text)
    acknowledgement = text.casefold() in {'yes', 'approve', 'approved', 'confirm'}
    position = None if acknowledgement else _position(text, len(choices))
    if special:
        position = int(special[1])
    mode_words = text.replace('_', ' ').replace('-', ' ')
    mode = lucy_sample_form._field_answer(mode_words) if lucy_sample_form.MODE.fullmatch(mode_words) else None
    register, cancel = REGISTER.fullmatch(text), CANCEL.fullmatch(text)
    named = next((name for name in choices if isinstance(name, str) and name.casefold() == text.casefold()), None)
    if not any((position is not None, mode, register, cancel, named, acknowledgement)):
        return None
    new_context = dict(context)

    def reply(body):
        return {'text': body, 'context': new_context, 'sample_scan': True}

    def restart(body):
        new_context.pop('sample_scan', None)
        return reply(body)

    with _lock:
        record = _record(store, conversation_id)
        if (not record or state.get('scan_id') != record['scan_id'] or
                state.get('root') != record['root'] or tuple(choices) != record['choices']):
            return restart('That folder list is no longer current. Search for sample folders again.')
        if state.get('review') != record.get('review'):
            return reply('This selection has been replaced. Use the latest review or search for sample folders again.')
        if cancel:
            record.clear()
            return restart('Sample registration cancelled.')
        if acknowledgement and record.get('mode'):
            return reply('To confirm this sample registration, say “Register sample”.')
        if register and record.get('receipt'):
            return restart(record['receipt'])
        if register and record.get('mode'):
            sid, mode_id = record['sid'], record['mode']
            try:
                path, identity = _bound_folder(record)
                if identity != record['folder_identity']:
                    raise ValueError('The selected folder was replaced. Search for sample folders again.')
                saved = runs.register_sample(store, sid, path, mode_id)
            except (OSError, ValueError) as exc:
                return reply(f'Could not register {sid}. {exc}')
            record['receipt'] = f"{saved['id']} is registered. Read mode: {MODE_NAMES[saved['mode']]}. Folder: {saved['path']}."
            new_context['sample'] = saved['id']
            return restart(record['receipt'])
        if named or position is not None:
            exact = record['choices']
            if named:
                sid = next((s for s in exact if s.casefold() == named.casefold()), None)
            else:
                sid = exact[position-1] if 1 <= position <= len(exact) else None
            if not sid:
                return reply(f'Choose a folder numbered 1 through {len(exact)} from this list.')
            record.update(sid=sid, review=secrets.token_hex(16))
            record.pop('mode', None)
            record.pop('receipt', None)
            try:
                _, identity = _bound_folder(record)
            except (OSError, ValueError) as exc:
                record.clear()
                return restart(str(exc))
            record['folder_identity'] = identity
            new_context['sample_scan'] = {**state, 'review': record['review']}
            return reply(f'You selected {sid}. Which read mode should I register: Illumina only, ONT only, or hybrid?')
        if not record.get('sid'):
            return reply('Choose a folder by number before setting its read mode.')
        if mode:
            mode_id = mode[1]
            record.update(mode=mode_id, review=secrets.token_hex(16))
            new_context['sample_scan'] = {**state, 'review': record['review']}
            return reply(f"Review sample registration\nSample ID: {record['sid']}\nFolder: {Path(record['root']) / record['sid']}"
                         f"\nRead mode: {MODE_NAMES[mode_id]}\nSay “Register sample” to save, choose another read mode, or cancel.")
        return reply('Choose a read mode first: Illumina only, ONT only, or hybrid.')
