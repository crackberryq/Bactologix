"""Compact, per-target evidence for discussing an unexecuted assembly draft."""
import re

from .lucy_plan_settings import FIELDS


# The most useful settings for explaining a default assembly proposal. Include
# any explicit overrides and additional fields mentioned in a question too.
SUMMARY_FIELDS = {
    'aware_mode', 'aware_run_until', 'polish_mode', 'racon_rounds',
    'run_polypolish', 'medaka_model_selection_policy',
}


def settings_evidence(steps, terms=()):
    """Keep provenance and applicability attached to each native setting and target."""
    words = set(re.findall(r'[a-z0-9]+', (
        terms if isinstance(terms, str) else ' '.join(terms)).casefold()))
    evidence = []
    for step in steps:
        if step.get('action') not in ('save_assembly_draft', 'edit_assembly_draft'):
            continue
        args = step['args']
        target = {k: args[k] for k in ('sample_id', 'run_id') if args.get(k)}
        settings = {}
        for row in step.get('settings', ()):
            name = row['name']
            if name not in FIELDS or row.get('available') is not True:
                continue
            if (name not in SUMMARY_FIELDS and row['source'] not in ('user override', 'compatibility')
                    and not words.intersection(name.split('_'))):
                continue
            setting = {'source': row['source'], 'applicable': row.get('active')}
            if row.get('active') is True:
                setting['value'] = row['after']
            if row.get('reason'):
                setting['reason'] = row['reason']
            settings[name] = setting
        if target and settings:
            evidence.append({**target, 'settings': settings})
    return evidence
