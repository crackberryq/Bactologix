"""Resolve Lucy messages against workspace records and native run controls."""
import hashlib
import json
import re

from . import output_inputs
from .lucy_diagnostics import routed
from .isolate_assistant import folders
from .local import local_path
from .runs import parse_config, run_status, sample_record, valid_id


def saved_outputs(store):
    jobs = store.jobs()
    archived = {entry['id'] for entry in store.all('run_visibility') if entry.get('archived')}
    rows = []
    for run in store.all('runs'):
        if run['tool'] != 'hybas' or run['id'] in archived:
            continue
        if 'basis' not in output_inputs.targets(run, run_status(run, jobs, False), False):
            continue
        description = output_inputs.description(run, parse_config(run['config']))
        label = ' · '.join(filter(None, (run.get('label'), run['sample'].get('mode'),
                                         description, run.get('created'))))
        rows.append(dict(id=run['id'], sample=run['sample']['id'], description=description, label=label))
    return rows


def handle(store, payload, make_drafts):
    from .lucy_dialogue import reply
    message, context, request_id = (payload.get(k) for k in ('message', 'context', 'request_id'))
    if not isinstance(message, str) or not message.strip() or len(message) > 2000:
        raise ValueError('Enter a message of up to 2,000 characters.')
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', request_id):
        raise ValueError('Send the message again with a new message ID.')
    if 'report_op' in payload and context is None:
        payload = {**payload, 'context': {}}
        context = payload['context']
    if not isinstance(context, dict):
        raise ValueError('Invalid conversation context.')
    # Visible readings belong to this local turn. A model-mediated request can
    # still use the existing native-control snapshot without receiving these rows.
    observations = None
    raw_snapshot = payload.get('snapshot')
    if isinstance(raw_snapshot, dict) and 'observations' in raw_snapshot:
        snapshot = dict(raw_snapshot)
        observations = snapshot.pop('observations')
        payload = {**payload, 'snapshot': snapshot}
    identity = [message, context]
    if 'aware_origin' in payload:
        identity.append(payload['aware_origin'])
    encoded = json.dumps(identity, sort_keys=True, allow_nan=False).encode()
    if len(encoded) > 140000:
        raise ValueError('The conversation context is too large. Start a new selection.')
    if not payload.get('history') and not payload.get('guided') and payload.get('report_op') in (None, 'ask'):
        from . import lucy_catalog
        metadata = lucy_catalog.reading_help(message, context)
        if metadata is not None:
            routed('catalogue', metadata)
            return {'lucy_reply': {'text': metadata['text'], 'reading_catalogue': True,
                                   'catalogue_page': metadata['context'].get('catalogue_page')}, 'keep_modal': True}
    if 'aware_origin' in payload or 'report_op' in payload:
        from . import lucy_aware, lucy_tasks
        payload, answer = lucy_aware.prepare(store, payload, lucy_tasks.awareness())
        if answer is not None:
            return {'lucy_reply': answer, 'keep_modal': True}
        context = payload['context']
    if (getattr(store, 'channel', None) == 'dev' and not payload.get('history')
            and not payload.get('guided') and not payload.get('report_op')):
        from . import lucy_aware, lucy_workspace_reads
        text = lucy_workspace_reads.answer(store, message) or lucy_aware.report_instructions(message)
        if text is not None:
            routed('workspace_read', {'text': text})
            return {'lucy_reply': {'text': text, 'context': context, 'screen_observation': True}, 'keep_modal': True}
    if (observations is not None and store.channel == 'dev' and not payload.get('history')
            and not payload.get('report_op') and not payload.get('guided')):
        from . import lucy_screen_read
        snapshot = payload.get('snapshot') or {}
        origin = snapshot.get('aware_origin') or {'page': snapshot.get('page_id'), 'dialog': snapshot.get('dialog_kind')}
        text = lucy_screen_read.answer(message, observations, origin, visible_text=snapshot.get('text'))
        if text is not None:
            routed('screen_observation', {'text': text})
            return {'lucy_reply': {'text': text, 'context': context, 'screen_observation': True}, 'keep_modal': True}
    if (getattr(store, 'channel', None) == 'dev' and not payload.get('history') and not payload.get('report_op')
            and not payload.get('guided')):
        from . import lucy_sample_scan, lucy_sample_registration
        conversation_id = payload.get('conversation_id')
        scan = lucy_sample_scan.answer(store, message, context, conversation_id=conversation_id,
                                      pending_review=bool(payload.get('plan_id')))
        if scan is None and context.get('sample_scan') and not payload.get('plan_id'):
            scan = lucy_sample_registration.answer(store, message, context, conversation_id=conversation_id)
        if scan is not None:
            routed('sample_scan', scan)
            return {'lucy_reply': scan, 'keep_modal': True}
    if 'sample_scan' in context:
        context = {k:v for k,v in context.items() if k != 'sample_scan'}
        payload = {**payload, 'context': context}
    if (getattr(store, 'channel', None) == 'dev' and not payload.get('plan_mode') and not payload.get('plan_id')
            and not payload.get('report_op') and not payload.get('guided')):
        from . import lucy_view_routes, lucy_workspace_commands
        view_reply = lucy_view_routes.classic_view(message, payload.get('snapshot'), payload.get('history', []), context)
        if view_reply is not None:
            routed('workspace_view', view_reply)
            return {'lucy_reply': view_reply, 'keep_modal': True}
        if payload.get('conversation_id') and not payload.get('history'):
            from . import lucy_plan_review
            direct = lucy_workspace_commands.direct_request(message)
            if direct is None and lucy_workspace_commands.ordinal_reply(message):
                record = store.get(lucy_plan_review.RECORD, payload['conversation_id'], {})
                direct = lucy_workspace_commands.followup_position(message, record)
            if direct is not None:
                answer = lucy_plan_review.handle(store, payload)
                if answer.get('plan_review'):
                    answer['workspace_command_review'] = True
                return {'lucy_reply': answer, 'keep_modal': True}
    if payload.get('plan_mode') is True:
        from .lucy_plan_review import handle as review
        return {'lucy_reply': review(store, payload), 'keep_modal': True}
    if payload.get('plan_id'):
        raise ValueError('Return to the reviewed plan before approving it.')
    signature = hashlib.sha256(encoded).hexdigest()

    def previous():
        record = store.get('lucy_draft_receipts', request_id)
        if record is None:
            return None
        if record['signature'] != signature:
            raise ValueError('That message ID was already used for a different request.')
        # This also covers a desktop restart after saving and before acknowledgement.
        rid, sid = record['run_id'], record['sample']
        run = store.get('runs', rid)
        restored = dict(context, sample=sid, last_run=rid)
        for key in ('planning', 'resources', 'await', 'draft', 'mode', 'resume'):
            restored.pop(key, None)
        if record['tool'] == 'basis' and run:
            restored.update(source=run['parent'], choices=[run['parent']], kind='output')
        else:
            restored.pop('source', None)
            restored.update(choices=[sid], kind='isolate')
        if not run:
            return {'text': f'This request created {rid} for {sid}. That draft has since been removed.',
                    'context': restored}
        return {'text': f'This request already created {rid} for {sid}. You can find it in Runs.',
                'context': restored, 'run_id': rid}

    def save_draft(sample_id, root, mode, source_run_id, *, cores=None, memory_mb=None):
        valid_id(sample_id)
        folder_sample = None
        if source_run_id:
            source = store.get('runs', source_run_id)
            if not source or source['sample']['id'] != sample_id:
                raise ValueError('That saved HybAs assembly is no longer available for this isolate.')
            params = {'tool': 'basis', 'source_run_ids': [source_run_id]}
        else:
            if root:
                directory = local_path(root)
                if sample_id not in folders(store, str(directory)):
                    raise ValueError('That isolate folder changed. Scan the folder again.')
                folder_sample = sample_record(sample_id, str(directory / sample_id), mode)
                # Preserve richer metadata, including manifests, when a scanned
                # folder already belongs to a registered isolate.
                existing = next((row for row in store.all('samples')
                                 if row['id'].casefold() == sample_id.casefold()), None)
                if existing:
                    if existing['path'] != folder_sample['path'] or existing['mode'] != mode:
                        raise ValueError('That sample ID is already registered with different inputs')
                    sample_id = existing['id']
                    folder_sample = None
            else:
                sample = store.get('samples', sample_id)
                if not sample:
                    raise ValueError('That isolate is no longer registered. Select an isolate again.')
                if mode and mode != sample.get('mode'):
                    raise ValueError(f"{sample_id} is registered with read mode {sample.get('mode')}.")
            params = {'tool': 'hybas', 'ids': [sample_id]}
        if cores is not None:
            params['cores'] = cores
        if memory_mb is not None:
            params['memory_mb'] = memory_mb
        from .lucy_tasks import begin_draft
        recovery = begin_draft(params['tool'], sample_id)
        receipt = (request_id, signature, recovery) if recovery else (request_id, signature)
        drafts = make_drafts(store, params, receipt=receipt, folder_sample=folder_sample)
        return drafts[0]['id']

    answer = routed('draft_receipt', previous())
    if answer is None:
        try:
            from . import lucy_result_queries, lucy_results, lucy_run_lookup, lucy_run_management, lucy_sample_inventory, lucy_saved_draft
            snapshot, history = payload.get('snapshot'), payload.get('history', [])
            if not history:
                from .lucy_catalog import chat
                answer = routed('catalogue', chat(message, context))
                if answer is None:
                    from . import lucy_report_values
                    answer = routed('report_values', lucy_report_values.answer(store, message, context, snapshot))
                    if answer is None and 'report_choices' in context:
                        context = {k: v for k, v in context.items() if k != 'report_choices'}
            inventory_answer = None
            if answer is None and not history:
                inventory_answer = routed('result_queries', lucy_result_queries.answer(store, message, context, snapshot))
                answer = inventory_answer
            if inventory_answer is None and lucy_result_queries.STATE in context:
                # A different conversational goal supersedes the result selection.
                context = lucy_result_queries.end_lookup(context)
                if answer is not None:
                    answer = {**answer, 'context': lucy_result_queries.end_lookup(answer['context'])}
            if answer is None:
                from . import lucy_sequences
                answer = routed('sequences', lucy_sequences.answer(store, message, context, snapshot, history, request_id))
            if answer is None and not history:
                context = {k: v for k, v in context.items() if k not in ('last_subject', 'sequence_start_goal', 'sequence_builder')}
            if answer is None:
                answer = routed('run_management', lucy_run_management.answer(store, message, context, snapshot, history))
            if answer is None and not history:
                from . import lucy_resource_status
                context = {k: v for k, v in context.items() if k != 'run_management'}
                answer = routed('resource_status', lucy_resource_status.answer(store, message, context, snapshot))
                if answer is None:
                    answer = routed('run_lookup', lucy_run_lookup.answer(store, message, context))
            if answer is None and not history:
                context = {k: v for k, v in context.items() if k != 'run_lookup_choices'}
                answer = routed('results', lucy_results.answer(store, message, context))
            if answer is None:
                answer = routed('saved_draft', lucy_saved_draft.answer(store, message, context, snapshot, history))
            if answer is None:
                answer = routed('sample_inventory', lucy_sample_inventory.answer(store, message, context, snapshot, history))
            if answer is None and 'snapshot' in payload:
                from .lucy_workspace import route
                answer = routed('workspace_controls', route(message.strip(), context, payload['snapshot'], payload.get('history', [])))
            # The planner can only return these internal capabilities. Each is
            # resolved against the workspace; the capability itself never reaches the UI.
            intent_hint = answer.get('capability') if isinstance(answer, dict) else None
            from .lucy_read_hints import REPORT_ROUTES, RESOURCE_ROUTES
            if intent_hint in REPORT_ROUTES:
                answer = routed('report_values', lucy_report_values.answer(store, message, context, snapshot, inferred=intent_hint))
            if intent_hint in RESOURCE_ROUTES:
                answer = routed('resource_status', lucy_resource_status.answer(store, message, context, snapshot, inferred=intent_hint))
            if intent_hint == 'list_drafts':
                answer = routed('run_lookup', lucy_run_lookup.answer(store, message, context, inferred_drafts=True))
            if intent_hint == 'hybas_results':
                answer = routed('results', lucy_results.answer(store, message, context, inferred=True))
            if intent_hint == 'draft_settings':
                from .lucy_settings_advice import conversation_answer
                answer = routed('settings_advice', conversation_answer(store, message, context, snapshot, inferred=True)) or {
                    'text': 'Which saved run should I review?', 'context': context}
            if intent_hint in ('count_samples', 'add_samples'):
                answer = routed('sample_inventory', lucy_sample_inventory.answer(store, message, context, payload.get('snapshot'),
                                                      payload.get('history', []), intent_hint=intent_hint))
            if answer is None or intent_hint == 'plan_assembly':
                context = {k: v for k, v in context.items() if k not in ('workspace_question', 'registration_goal')}
                kwargs = {'intent_hint': 'plan'} if intent_hint == 'plan_assembly' else {}
                answer = routed('isolate_dialogue', reply(store, message.strip(), context, save_draft=save_draft,
                               saved_outputs=lambda: saved_outputs(store), **kwargs))
        except Exception:
            # A simultaneous delivery can win the atomic registration while this
            # copy stages files. The normal writer removes the losing draft.
            answer = routed('draft_receipt', previous())
            if answer is None:
                raise
    return {'lucy_reply': answer, 'keep_modal': True}
