"""Require a user's exact target for model-proposed queue changes and build removal."""
import re

from . import lucy_workspace_commands


# This verifies proposed writes. It does not select a tool or run an operation.
OPERATIONS = {
    'delete_reference_build': ('build_id', 'reference-', r'delete|remove|discard|erase', 'delete the build'),
    'archive_run': ('run_id', 'run-', r'archive|move|put', 'archive the run'),
    'restore_run': ('run_id', 'run-', r'restore|unarchive|move|put', 'restore the run'),
    'hold_job': ('job_id', 'job-', r'hold|suspend|put|place', 'hold the job'),
    'release_job': ('job_id', 'job-', r'release|unhold|take|remove|lift', 'release the job'),
}
INTRO = re.compile(r"^\s*(?:(?:please|now|also|just|okay|ok|go ahead and|can you|could you|would you|"
                   r"will you|i want(?: you)? to|i(?:'d| would) like(?: you)? to)\s+)*", re.I)
NEGATIVE = re.compile(r"\b(?:if|whether|unless|without|never|not|except|avoid|before deciding)\b|n't\b", re.I)
CLAUSE = re.compile(r"[,;.!?\n]|\b(?:and|but|then)\b", re.I)
IDENTIFIER = re.compile(r'(?<![\w-])(?:job|reference|run)-[\w-]+', re.I)


def is_management_lookup_or_change(message):
    """Decide whether loading a pipeline settings editor would be irrelevant to this whole turn."""
    if lucy_workspace_commands.direct_request(message):
        return True
    text = INTRO.sub('', ' '.join(message.casefold().replace('’', "'").split())).rstrip('.!?')
    run_id = r'run-[\w-]+'
    return bool(re.fullmatch(r'(?:(?:archive|restore|unarchive) (?:the )?(?:run )?' + run_id +
                             r'|(?:move|put) (?:the )?(?:run )?' + run_id +
                             r' (?:back )?(?:to|in|into) (?:the )?(?:archive|archived|current)(?: runs)?)', text))


def clarification(steps, message):
    """A model choice or a number in a directory is not a user's selection."""
    request = message.casefold().replace('’', "'")
    clauses = [INTRO.sub('', clause).strip() for clause in CLAUSE.split(request)]
    for step in steps:
        rule = OPERATIONS.get(step['action'])
        if rule is None:
            continue
        param, prefix, verbs, description = rule
        target = step['args'].get(param)
        if isinstance(target, str) and target.casefold().startswith(prefix):
            for clause in clauses:
                if not re.match('(?:' + verbs + r')\b', clause) or NEGATIVE.search(clause):
                    continue
                if {key for key in IDENTIFIER.findall(clause) if key.startswith(prefix)} != {target.casefold()}:
                    continue
                # Generic verbs only mean queue control when they explicitly concern a hold.
                if step['action'] == 'hold_job' and clause.startswith(('put ', 'place ')) and 'on hold' not in clause:
                    continue
                if step['action'] == 'release_job' and clause.startswith(('take ', 'remove ', 'lift ')) and not re.search(r'\bhold\b', clause):
                    continue
                if clause.startswith(('move ', 'put ')) and step['action'] in ('archive_run', 'restore_run'):
                    destination = 'archiv(?:e|ed)' if step['action'] == 'archive_run' else 'current'
                    if not re.search(r'\b(?:to|in|into) (?:the )?' + destination + r'\b', clause):
                        continue
                break
            else:
                return f'To {description}, give the intended action and exact {param.replace("_", " ")} together.'
        else:
            return f'Which exact {param.replace("_", " ")} should I use to {description}?'
    return None
