"""Keep conversation about a saved draft attached to its recorded run and revision."""
import re

from . import lucy_draft_settings, lucy_settings_advice

RUN_ID = re.compile(r'\brun-[\w-]+\b', re.I)
SAVE = re.compile(r'(?:(?:please|ok|okay|now) )*(?:save(?: (?:the|this|that|my|existing|current))? (?:draft|changes)|save it|apply (?:these|those|the) changes)[.! ]*', re.I)
DISCARD = re.compile(r'(?:cancel|forget it|never ?mind|discard (?:these |the |pending )?(?:edits|changes))[.! ]*', re.I)
POLYPOLISH = r'pol[yi]polish'
AWARE = r'aware\+?'
QUALIFIER = re.compile(r'^(?:(?:ok|okay|please|now|and|then|also|just|lucy|so)\s+|'
                       r'(?:this is|it is|it.s) illumina[ -]only(?: so)?\s+|'
                       r'(?:i|we) (?:only )?(?:want|need|would like)(?: you)?(?: to)?\s+)+')
DRAFT_REF = re.compile(r'\s+(?:for|on|in) (?:this|that|my|the|current|saved) (?:draft|run)$')


def edits_requested(message):
    """Accept a complete edit instruction. A question or unmatched clause stays uncommitted."""
    q = ' '.join(message.casefold().strip(' .!').replace(',', ' ').split())
    if not re.search(r'\b(?:aware|pol[yi]polish)\b', q):
        return []
    operations = []
    for part in re.split(r'\s+(?:and|with)\s+', q):
        part = DRAFT_REF.sub('', QUALIFIER.sub('', part))
        if re.fullmatch(r'(?:turn|switch|set) off ' + AWARE + r'|(?:disable|skip) ' + AWARE
                        + r'|(?:(?:turn|switch|set) )?' + AWARE + r' (?:to )?off', part):
            operations.append('aware_off')
        elif re.fullmatch(r'(?:(?:use|enable|select|apply|keep|run|only|just) )*' + POLYPOLISH + r'(?: only| alone)?', part):
            operations.append('polypolish_only')
        else:
            return []
    return list(dict.fromkeys(operations))


def answer(store, message, context, snapshot=None, history=None):
    from . import lucy_run_lifecycle
    ids = set(RUN_ID.findall(message.lower()))
    # Replace an explicit run reference only for interpreting a saved-draft command.
    target = next(iter(ids)) if len(ids) == 1 else context.get('last_run')
    normalized = RUN_ID.sub('the draft', message).strip()
    normalized = re.sub(r'\b(draft|run) the draft\b', 'the draft', normalized, flags=re.I) if re.search(
        r'\b(?:validate|launch|start|save|check)\b', message, re.I) else normalized
    normalized = re.sub(r'\b(?:for|on) the draft$', 'for this draft', normalized, flags=re.I)
    action = lucy_run_lifecycle.action_for(normalized)
    if history:
        # Replan every step of the same native action against the same target.
        return lucy_run_lifecycle.answer(store, normalized, context, snapshot, history, run_id=target)
    operations = edits_requested(normalized)
    saving = SAVE.fullmatch(normalized)
    pending = context.get('draft_edit')
    planning = bool(context.get('draft') or context.get('planning') or context.get('await'))
    if len(ids) > 1 and (operations or saving or action or lucy_settings_advice.requested(message)):
        return {'text': 'Which single run ID should I use for this request?', 'context': context}
    ctx = dict(context)
    if pending and re.fullmatch(r'(?:yes|confirm|ok|okay)[.! ]*', message.strip(), re.I):
        return {'text': f'The changes for {pending["id"]} are ready. Say “save draft” to apply them.', 'context': ctx}
    if pending and DISCARD.fullmatch(message.strip()):
        ctx.pop('draft_edit', None)
        return {'text': 'I discarded the proposed changes to '+pending['id']+'.', 'context': ctx}
    if not (operations or action or saving):
        text = lucy_settings_advice.answer(store, message, ctx, run_id=target if ids else None)
        if text:
            if pending:
                text += '\nYou also have unsaved changes for '+pending['id']+'.'
            if ids and not pending:
                referenced = store.get('runs', target)
                if referenced:
                    ctx.update(last_run=target, sample=referenced['sample']['id'])
            return {'text': text, 'context': ctx}
        return None
    if planning and not ids:
        if saving and not pending:
            return None
        if action or operations:
            return {'text': 'Finish saving the assembly you are planning, or give me the ID of the saved draft you mean.', 'context': ctx}
    if not target:
        if saving:
            return None
        return {'text': 'Which saved draft should I use? Give me the run ID or open it from its Lucy message.', 'context': ctx}
    if pending and pending.get('id') != target:
        return {'text': 'There are unsaved changes for '+str(pending.get('id'))+
                        '. Save them or say “discard changes” before switching drafts.', 'context': ctx}
    run = store.get('runs', target)
    if not run:
        return {'text': f'I couldn’t find {target} in this workspace. Which saved draft should I use?', 'context': ctx}
    ctx.update(last_run=target, sample=run['sample']['id'])
    ctx.pop('workspace_question', None)
    if action:
        if pending:
            return {'text': f'The changes to {target} are still a preview. Say “save draft” or “discard changes”, then ask again.', 'context': ctx}
        return lucy_run_lifecycle.answer(store, normalized, ctx, snapshot, history)
    if saving and not pending:
        return {'text': f'{target} is already saved for {ctx["sample"]}. There are no pending changes in this chat.',
                'context': ctx, 'run_id': target}
    try:
        if saving:
            saved = lucy_draft_settings.save(store, pending)
            ctx.pop('draft_edit', None)
            return {'text': f'I saved the changes to {saved["id"]} for {ctx["sample"]}.',
                    'context': ctx, 'run_id': saved['id']}
        if pending:
            operations = list(dict.fromkeys([*pending['operations'], *operations]))
        preview = lucy_draft_settings.preview(store, target, operations)
        if pending and pending['signature'] != preview['pending']['signature']:
            ctx.pop('draft_edit', None)
            return {'text': f'{target} changed after the previous preview. Ask for your changes again against its current settings.', 'context': ctx}
        if preview['changed']:
            ctx['draft_edit'] = preview['pending']
            text = f'For {target} ({ctx["sample"]}), the proposed settings are {preview["summary"]}. Say “save draft” to apply them to this run.'
        else:
            ctx.pop('draft_edit', None)
            text = f'{target} already has these settings: {preview["summary"]}.'
        return {'text': text, 'context': ctx}
    except (ValueError, OSError) as exc:
        return {'text': f'I couldn’t apply that request to {target}. {exc}', 'context': ctx}
