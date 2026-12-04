"""Bind an approved catalogue action to one native control at a time."""
from __future__ import annotations

import re

from . import lucy_catalog, lucy_offpage, lucy_view_routes
from .lucy_control_planner import _controls, _options


IDENTITY_FIELDS = ('native_page', 'native_action', 'native_field', 'native_target_id')
MANUAL = re.compile(r'^(?:confirm|execute|delete|remove|uninstall|install|archive|restore|clear|reset|'
                    r'save|register|import|export|download|send|email|apply|cancel|stop|start|run|'
                    r'resume|unlock|repair|release|commit)(?:-|$)')
# These forms stage the user's input until a separate Save button is pressed.
STAGED_FIELDS = {'report-name', 'report-path', 'sample-id', 'sample-mode', 'sample-path'}
FILTER_FIELD = re.compile(r'(?:^|-)(?:filter|search)(?:-|$)')


def _key(control):
    if control.get('native_page'):
        return 'page:' + control['native_page']
    return lucy_offpage.key_for(control)


def _where(snapshot):
    return {k: snapshot.get(k, '') for k in ('page_id', 'dialog_kind', 'run_id')}


def _identity(control):
    return {k: control[k] for k in (*IDENTITY_FIELDS, 'kind', 'label', 'target') if k in control}


def _has_target(control, target):
    return target in (control.get('native_target_id'), control.get('run_id'),
                      control.get('sequence_id'), control.get('target'))


def _visible(key, target, controls, entry):
    found = [c for c in controls if _key(c) == key and (not target or _has_target(c, target))]
    if not found:
        return None
    # An empty-state CTA may duplicate the exact same unscoped form opener.
    if len(found) > 1 and not (entry.get('transit_dialogs') and
            all(c.get('native_target_id') == '' for c in found)):
        raise ValueError(f'{key} matches several visible controls. Give the exact record or open the intended one.')
    control = found[0]
    if not target and (control.get('native_target_id') or control.get('run_id') or control.get('sequence_id')):
        raise ValueError(f'Which record should I use for {key}? Give its exact target ID.')
    return control


def _route(entry, target, controls, snapshot, history):
    moves, _ = lucy_offpage._routes(entry, controls, snapshot.get('page_id', ''),
                                    snapshot.get('dialog_kind', ''), history)
    moves = [c for c in moves if c.get('native_page') or
             (not c.get('native_target_id') or target and _has_target(c, target))]
    if len(moves) == 1:
        return moves[0]
    return None


def manual_reason(key, entry, control, args):
    """Explain the first policy that requires native input, using the executor's precedence."""
    if control:
        if control.get('manual') or control.get('acknowledgement') or control.get('requires_confirmation'):
            return 'The current control requires the user to confirm or supply input in the native workspace.'
        if control.get('readonly') and 'value' in args:
            return 'The current field is read-only.'
    if entry['coverage'] == 'human_input':
        return 'This native input requires a file, credential or personal acknowledgement.'
    policies = entry.get('review_policies', ())
    if 'action_confirmation' in policies:
        return 'This native button requires an action-specific confirmation.'
    group, name = key.split(':', 1)
    if group == 'field':
        if 'value' in args and name not in STAGED_FIELDS and name not in lucy_view_routes.FIELDS and not FILTER_FIELD.search(name):
            return 'Changing this field may persist settings. Its write effect has no reviewed generic binding.'
        return None
    if group == 'page' or name in lucy_view_routes.ACTIONS:
        return None
    if entry.get('transit_dialogs') or policies == ['review_opener']:
        return None
    if MANUAL.match(name):
        return 'The operation name indicates a possible state change. Its generic click has no reviewed execution route.'
    if entry.get('job_types'):
        return 'This handler can submit a job. Its generic click has no reviewed submission route.'
    if policies:
        return 'The native control requires additional review (' + ', '.join(policies) + ').'
    if entry.get('effect_type') not in {'navigation', 'open_dialog', 'inspection', 'preview'}:
        return 'The source identifies a native control or request. Its generic effect has not been verified for chat execution.'
    return None


def _manual(key, entry, control, args):
    return bool(manual_reason(key, entry, control, args))


def catalogue_access(key, entry):
    """Classify native access without claiming the target is visible in the user's current view."""
    if entry['coverage'] == 'assistant_interface':
        return {'execution': 'catalogue_reference_only', 'reason': 'This is an internal Lucy interface control.'}
    if entry['coverage'] == 'unavailable':
        return {'execution': 'unavailable', 'reason': 'This release has no available implementation.'}
    reason = manual_reason(key, entry, None, {'value': True})
    if reason:
        return {'execution': 'manual_in_workspace', 'reason': reason}
    return {'execution': 'live_native_control', 'reason': 'The target must match a currently available native control; its live state is rechecked at execution.'}


def _unavailable(control):
    return control.get('disabled') or control.get('busy')


def _validate_value(control, value):
    kind = control['kind']
    if kind in ('checkbox', 'radio'):
        valid = isinstance(value, bool) and (kind != 'radio' or value)
    elif kind == 'select':
        valid = isinstance(value, str) and any(value == choice for _, choice in _options(control))
    else:
        valid = isinstance(value, str)
    if not valid:
        raise ValueError('The reviewed value is not an available choice for this native field.')


def prepare(store, args, snapshot):
    if not isinstance(args, dict) or set(args) - {'catalog_id', 'target_id', 'value'}:
        raise ValueError('A native plan step needs a catalogue ID and any exact target or field value.')
    key, target = args.get('catalog_id'), args.get('target_id')
    entry = lucy_catalog.native_catalogue().get(key) if isinstance(key, str) else None
    if not entry or key.split(':')[0] not in {'ui', 'page', 'field'} or entry['coverage'] in {'assistant_interface', 'unavailable'}:
        raise ValueError('Choose a Bactologix page, native control, or field identified in the catalogue.')
    if target is not None and not (isinstance(target, str) and 0 < len(target) <= 280):
        raise ValueError('Give the exact workspace target of this control.')
    if 'value' in args and (not key.startswith('field:') or not isinstance(args['value'], (str, bool))
                            or isinstance(args['value'], str) and len(args['value']) > 2000):
        raise ValueError('Supply a literal text or on/off value for a native field.')
    if not isinstance(snapshot, dict):
        raise ValueError('Lucy needs a current workspace view for this native action.')
    controls = _controls(snapshot)
    control = _visible(key, target, controls, entry)
    title = control['label'] if control else entry['title']
    if 'value' in args and (entry['coverage'] == 'human_input' or control and control.get('manual')):
        raise ValueError('Use the native field directly for a file, credential or manual acknowledgement.')
    if control and _unavailable(control):
        raise ValueError(f'{title} is currently unavailable on this surface.')
    if control and 'value' in args and not _manual(key, entry, control, args):
        _validate_value(control, args['value'])
    first = None if control else _route(entry, target, controls, snapshot, [])
    if not control and not first:
        raise ValueError(f'{title} has no visible control or reachable catalogue location from this view.')
    target_fields = {'id', 'ids', 'run_id', 'sample_id', 'sequence_id', 'job_id'}
    if not control and not target and target_fields.intersection(entry.get('request_fields', ())):
        raise ValueError(f'Give the exact record ID for {title}.')
    manual = _manual(key, entry, control, args)
    if manual:
        label = 'Show where to review ' + title + ' in the workspace'
    elif key.startswith('field:'):
        label = ('Set ' + title + ' to ' + str(args['value'])) if 'value' in args else ('Read ' + title)
    elif key.startswith('ui:') and key[3:] in lucy_view_routes.ACTIONS:
        label = lucy_view_routes.ACTIONS[key[3:]].removesuffix('.')
    else:
        label = 'Open ' + title
    if target:
        label += ' for ' + target
    if first:
        label = 'Open ' + first['label'] + ', then ' + label[0].lower() + label[1:] + ' if available'
    binding = {'where': _where(snapshot), 'live': _identity(control) if control else None,
               'first': _identity(first) if first else None, 'manual': manual}
    return {'action': 'use_native_control', 'args': dict(args), 'label': label, 'bindings': binding}


def issue(control, snapshot, token):
    found = [c for c in _controls(snapshot) if c['id'] == control.get('id')]
    if len(found) != 1:
        raise ValueError('The issued control no longer matches its captured surface.')
    row = found[0]
    expected = {'native_plan_id': token, 'op': control['op'], 'id': control['id'],
                'label': row['label'], 'target': row.get('target') or ''}
    expected.update((key, row[key]) for key in IDENTITY_FIELDS if key in row)
    if 'value' in control:
        expected['value'] = control['value']
    return expected


def matches(observation, issued, token):
    if not isinstance(observation, dict) or not isinstance(issued, dict) or issued.get('native_plan_id') != token:
        return False
    return (all(observation.get(k) == issued.get(k) and type(observation.get(k)) is type(issued.get(k))
                for k in ('op', 'id', 'label', 'target', 'value', 'native_plan_id', *IDENTITY_FIELDS))
            and isinstance(observation.get('outcome'), str) and bool(observation['outcome'].strip()))


def _done(text, status='completed'):
    return {'text': text, 'status': status, 'done': True}


def next_step(store, step, snapshot, history):
    args, binding = step['args'], step['bindings']
    key, target = args['catalog_id'], args.get('target_id')
    entry = lucy_catalog.native_catalogue()[key]
    if not isinstance(snapshot, dict) or not isinstance(history, list):
        return _done('The native workspace view is unavailable.', 'failed')
    if history:
        last = history[-1]
        if last.get('ok') is False:
            return _done(last['outcome'], 'failed')
        if _key(last) == key:
            if key.startswith('page:') and snapshot.get('page_id') != key[5:]:
                return _done('The workspace did not show the requested page.', 'failed')
            if key.startswith('ui:'):
                view_error = lucy_view_routes.view_error(key[3:], snapshot, target)
                if view_error:
                    return _done(view_error, 'failed')
            dialogs = entry.get('transit_dialogs')
            if dialogs and snapshot.get('dialog_kind') not in dialogs:
                return _done('The workspace did not open the reviewed dialog.', 'failed')
            if 'value' in args:
                try:
                    field = _visible(key, target, _controls(snapshot), entry)
                except ValueError as exc:
                    return _done(str(exc), 'failed')
                if not field or field.get('value') != args['value']:
                    return _done('The workspace did not show the reviewed field value.', 'failed')
            return _done(last['outcome'])
    if not history and _where(snapshot) != binding['where']:
        return _done('Your workspace selection changed since the preview. Request a fresh plan.', 'failed')
    if key.startswith('page:') and key[5:] == snapshot.get('page_id') and not snapshot.get('dialog_kind'):
        return _done('The workspace is showing ' + entry['title'] + '.')
    try:
        controls = _controls(snapshot)
        control = _visible(key, target, controls, entry)
        if not control:
            if binding['live'] or len(history) >= 4:
                return _done('The reviewed control is no longer visible on this surface.', 'failed')
            move = _route(entry, target, controls, snapshot, history)
            if not move or not history and _identity(move) != binding['first'] or any(_key(h) == _key(move) for h in history):
                return _done('The workspace could not reach the reviewed control from this view.', 'failed')
            return {'control': {'op': 'click', 'id': move['id']}, 'text': ''}
        if _unavailable(control) or binding['live'] and _identity(control) != binding['live']:
            return _done('The reviewed control or target is unavailable or changed.', 'failed')
        if binding['manual'] or _manual(key, entry, control, args):
            return _done('Use the native “' + control['label'] + '” control in ' +
                         (snapshot.get('location') or 'the workspace') +
                         (' for ' + target if target else '') + ' to review and complete this step.', 'manual')
        if key.startswith('field:'):
            if 'value' not in args:
                if 'value' not in control:
                    return _done('The field did not expose a readable value.', 'failed')
                return _done(f'{control["label"]} currently shows {control["value"]!s}.')
            _validate_value(control, args['value'])
            if control.get('value') == args['value']:
                return _done(f'{control["label"]} already shows {args["value"]!s}.')
            return {'control': {'op': 'set', 'id': control['id'], 'value': args['value']}, 'text': ''}
        return {'control': {'op': 'click', 'id': control['id']}, 'text': ''}
    except ValueError as exc:
        return _done(str(exc), 'failed')
