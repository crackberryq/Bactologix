"""Local entry points for exact workspace requests. Other language uses the configured planner."""
import re


BUILD_ID = r'reference-[A-Za-z0-9][A-Za-z0-9_-]{0,95}'
JOB_ID = r'job-[A-Za-z0-9][A-Za-z0-9_-]{0,95}'
DELETE_ACK = re.compile(r'DELETE (' + BUILD_ID + r')')
ORDINALS = ('first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth')


def direct_request(message):
    """Recognize whole commands only. The caller grounds IDs and runs the regular plan review."""
    text = ' '.join(message.strip().rstrip('.!?').split())
    text = re.sub(r'^(?:(?:lucy,? |please |(?:can|could|would) you (?:please )?))+', '', text, flags=re.I)
    if re.fullmatch(r'(?:list|show)(?: me)? (?:(?:the|my|all) )?(?:genescope (?:database |reference )?builds|reference builds)', text, re.I):
        return {'action': 'list_reference_builds', 'args': {}}
    if re.fullmatch(r'(?:list|show)(?: me)? (?:(?:my|the|all|workspace) )?jobs', text, re.I):
        return {'action': 'list_jobs', 'args': {}}
    job = re.fullmatch(r'(hold|release|show|check) (?:job )?(' + JOB_ID + ')', text, re.I)
    if job:
        action = {'hold': 'hold_job', 'release': 'release_job', 'show': 'list_jobs', 'check': 'list_jobs'}[job[1].lower()]
        return {'action': action, 'args': {'job_id': job[2]}}
    build = re.fullmatch(r'(?:delete|remove) (?:(?:the )?(?:genescope )?(?:database |reference )?build )?(' + BUILD_ID + ')', text, re.I)
    if build:
        return {'action': 'delete_reference_build', 'args': {'build_id': build[1]}}
    ordinal = re.fullmatch(r'(?:delete|remove) (?:the )?(?:genescope )?(?:database |reference )?build (?:number |#)?([1-9][0-9]{0,3})(?: in the list)?', text, re.I)
    if ordinal:
        return {'select_build': int(ordinal[1])}
    duplicate = re.fullmatch(r'(?:delete|remove) (?:the |my |a )?(?:duplicate |extra |second )(?:(?:[\w.-]+) )?(?:genescope )?(?:database|reference|build)(?: build)?', text, re.I)
    if duplicate:
        return {'action': 'list_reference_builds', 'args': {}, 'select_after_listing': True}
    return None


def displayed_builds(record):
    if record.get('status') == 'done' and record.get('steps') and record.get('outcomes'):
        if record['steps'][-1]['action'] == 'list_reference_builds':
            context = record['outcomes'][-1].get('context') or {}
            if context.get('kind') == 'reference_build':
                return context.get('choices', [])
    return []


def ordinal_reply(message):
    text = ' '.join(message.lower().strip(' .!?').split())
    match = re.fullmatch(r'(?:delete|remove) (?:the )?(?:number |#)?([1-9][0-9]{0,3}|'
                         + '|'.join(ORDINALS) + r')(?: one| build)?', text)
    if match:
        return int(match[1]) if match[1].isdecimal() else ORDINALS.index(match[1]) + 1
    if re.fullmatch(r'[1-9][0-9]{0,3}', text):
        return int(text)
    return None


def followup_position(message, record):
    """Bind a short follow-up to the last list that this chat actually displayed."""
    if not displayed_builds(record):
        return None
    if message.strip(' .!?').isdigit() and not record.get('select_after_listing'):
        return None
    return ordinal_reply(message)


def deletion_acknowledgement(steps):
    for step in steps:
        if step['action'] == 'delete_reference_build':
            return 'DELETE ' + step['args']['build_id']
    return None
