"""Explain settings from a particular saved run or an unsaved Lucy draft plan."""
import json
from pathlib import Path
import re

from . import draft_edits, hardware, run_config
from .setup_advice_source import HYBAS_PROFILES


PIPELINES = {'hybas': 'HybAs', 'basis': 'BaSIS', 'micpscope': 'GeneScope'}
PLATFORMS = {'illumina_only': ('Illumina',), 'ont_only': ('Nanopore',),
             'hybrid': ('Illumina', 'Nanopore')}
POLISH = re.compile(r'\b(?:polish(?:ing|ers?)?|plish(?:ing)?|polypolish|racon|medaka|tripolish)\b', re.I)
AWARE = re.compile(r'\b(?:aware|kraken2?|taxonom(?:y|ic))\b', re.I)
OVERVIEW = re.compile(r'\b(?:settings?|specs?|specifications?|options?|parameters?|configuration|tunable|best|recommend(?:ation)?s?)\b', re.I)
QUESTION = re.compile(r"^(?:(?:hey|lucy|ok(?:ay)?|and|also|please)[ ,]+)*(?:what|which|how|why|can i|could i|should|"
                      r"(?:can|could|would) you (?:suggest|recommend|explain|propose|tell|list|show)|"
                      r"recommend|propose|suggest|show|list|explain|describe|tell me|walk me through)\b", re.I)


def requested(message):
    if not isinstance(message, str):
        return False
    text = message.strip()
    if re.search(r'\b(?:page|screen|menu|tab|button)\b', text, re.I):
        return False
    if re.search(r'\b(?:configured|current(?:ly)?|saved value|set to)\b', text, re.I) and not re.search(r'\b(?:best|recommend|options|specs|what can i)\b', text, re.I):
        return False
    asks = QUESTION.match(text) or re.fullmatch(r'(?:settings|options|specs|polishing|plishing|aware)[?!. ]*', text, re.I)
    return bool(asks and (POLISH.search(text) or AWARE.search(text) or OVERVIEW.search(text)))


def _platforms(sample, planned_mode):
    manifest = sample.get('input_manifest')
    if isinstance(manifest, dict):
        platforms = {row.get('platform') for row in manifest.get('libraries', []) if isinstance(row, dict)}
        names = {'illumina':'Illumina', 'ont':'Nanopore', 'pacbio':'PacBio'}
        return tuple(names[key] for key in names if key in platforms)
    return PLATFORMS.get(planned_mode or sample.get('mode'), ())


def _aware_plus(source):
    if not source:
        return False
    path = Path(source) / 'app/aware-outputs.json'
    try:
        if not path.is_file() or path.stat().st_size > 128_000 or not path.resolve().is_relative_to(Path(source).resolve()):
            return False
        document = json.loads(path.read_bytes())
        return isinstance(document, dict) and type(document.get('modes_interface')) is int and document['modes_interface'] == 1
    except (OSError, ValueError, RecursionError):
        return False


def _value(fields, name):
    field = fields.get(name)
    if not field or not field['included']:
        return 'unset'
    value = field['value']
    if value is None or value == '':
        return 'unset'
    return str(value).lower() if type(value) is bool else str(value)


def _polishing(fields, platforms, profile):
    current = _value(fields, 'polish_mode')
    prefix = f'Polishing is set to {current}.'
    selected_mode = _value(fields, 'run_mode')
    native_modes = {frozenset(values):key for key,values in PLATFORMS.items()}
    native_modes.update({frozenset(('PacBio',)): 'pacbio_only', frozenset(('Illumina','PacBio')): 'illumina_pacbio'})
    if profile == 'hybas10' and selected_mode not in {'unset','auto',native_modes.get(frozenset(platforms))}:
        return prefix + f' The explicit run_mode ({selected_mode}) differs from the declared read platforms. Resolve that before choosing polishing.'
    if not profile:
        return prefix + ' The editor exposes the polishing setting, but the read-specific stages for this source have not been verified by the setup adviser. Use the native dry-run to check them.'
    if not platforms:
        return prefix + ' Identify the read platforms before choosing a polishing route.'
    if 'PacBio' in platforms:
        return prefix + ' The experimental PacBio route uses Flye polishing and rejects explicit Racon or Medaka. Review the native dry-run for the selected libraries.'
    if platforms == ('Illumina',):
        toggle = _value(fields, 'run_polypolish')
        return (prefix + f' For Illumina-only reads, Polypolish is the available short-read finishing step. '
                f'To request it, use tripolish with Polypolish enabled (currently {toggle}). '
                'Racon and Medaka are skipped for this input. For a comparison without polishing, choose none.')
    if 'Nanopore' in platforms:
        short = ' Hybrid inputs can also use Polypolish with the Illumina reads.' if 'Illumina' in platforms else ' Polypolish needs Illumina reads.'
        if current == 'none':
            return prefix + ' Use none for an unpolished baseline. For ONT polishing, compare the available routes after checking the basecaller metadata.' + short
        options = (fields.get('polish_mode') or {}).get('options', [])
        choices = (' The editor offers '+', '.join(options)+'.') if options else ''
        return (prefix + choices + f' The configured Racon round count is {_value(fields, "racon_rounds")}. '
                'If you choose a route that includes Medaka, check that its model fits the basecaller metadata.' + short)
    return prefix


def _aware(fields, source, run_id):
    mode = _value(fields, 'aware_mode')
    kraken, decision = _value(fields, 'run_kraken'), _value(fields, 'kraken_decision_mode')
    if not _aware_plus(source):
        qualifier = f' The recorded AWARE+ mode is {mode}.' if mode not in {'unset','legacy'} else ''
        options = (fields.get('kraken_decision_mode') or {}).get('options', [])
        controls = ' The editor lists '+', '.join(options)+' under Kraken decision mode.' if options else ''
        return (f'AWARE / Kraken has run_kraken={kraken} and decision mode {decision}.{qualifier} '
                f'The {"frozen" if run_id else "selected"} source does not advertise a readable AWARE+ mode interface. '
                'Review the existing Kraken controls for this version before changing how reads are classified or filtered.' + controls)
    mode = 'legacy (existing Kraken settings)' if mode in {'unset','legacy'} else mode
    return (f'AWARE+ is set to {mode}. The Kraken switch is {kraken} and its decision mode is {decision}. '
            'If you want to check identity while retaining the parent reads, choose taxonomy. '
            'Use off to skip Kraken, auto for filtering with review on weak or conflicting evidence, '
            'or split when you want to select separate groups for downstream assemblies.')


def answer(store, message, ctx, *, run_id=None):
    """Return a grounded answer string, or None when this turn belongs elsewhere."""
    if not requested(message):
        return None
    named = re.search(r'\brun-[0-9a-f]{4,12}\b', message, re.I)
    planned = bool(ctx.get('planning')) and not (run_id or named or re.search(r'\b(?:last|previous|saved)\b', message, re.I))
    rid = None if planned else (named[0].lower() if named else run_id or ctx.get('last_run'))
    if not planned and not rid:
        return None
    if planned:
        tool = ctx.get('draft') or 'hybas'
        if tool not in PIPELINES:
            return None
        sid = ctx.get('sample')
        sample = store.get('samples', sid, {}) if sid else {}
        install = store.get('installs',store.get('settings', 'active-'+tool), {}) or {}
        source, commit = install.get('source'), (install.get('version') or {}).get('commit')
        text = run_config.defaults(store, tool)
        budget = {**hardware.run_defaults(store, tool), **(ctx.get('resources') or {})}
        subject = 'Your unsaved '+PIPELINES[tool]+' plan'
    else:
        run = store.get('runs', rid)
        if not run:
            return f'I couldn’t find {rid} in this workspace. Which saved draft should I use?'
        tool, sample = run.get('tool'), run.get('sample') or {}
        if tool not in PIPELINES:
            return None
        sid, commit = sample.get('id'), run.get('commit')
        install = store.get('installs', run.get('installation'), {}) or {}
        source = Path(run['folder']) / 'workflow' if run.get('folder') else None
        text, budget = run.get('config'), run
        subject = f'{PIPELINES[tool]} run {rid}'
    if not isinstance(text, str) or not text.strip():
        return f'{subject} has no readable configuration.'
    fields = {field['name']:field for field in run_config.editor(tool,text)['fields'] if not field['managed']}
    platforms = _platforms(sample, ctx.get('mode') if planned else None)
    version = install.get('version') or {}
    label = version.get('ref') if commit and version.get('commit') == commit else ''
    version_info = ' · '.join(filter(None, (label, str(commit)[:12] if commit else '')))
    heading = subject + (f' · {sid}' if sid else '') + (' · '+ ' and '.join(platforms)+' reads' if platforms else '')
    if version_info:
        heading += ' · '+version_info
    parts = [heading+'.']
    if not planned:
        archived = (store.get('run_visibility',rid) or {}).get('archived')
        if archived:
            parts.append('This run is archived. You can inspect its saved settings here.')
        elif run.get('output') and not draft_edits.available(store,run,draft_edits.jobs_for(store,run)):
            parts.append('The current run is not editable in place. Its settings below are the recorded values.')
    polish, aware = bool(POLISH.search(message)), bool(AWARE.search(message))
    summary = not (polish or aware)
    if summary:
        groups = list(dict.fromkeys(f['group'] for f in fields.values() if f['included'] and f['group'] not in {'Other settings','Managed by Bactologix'}))
        if groups:
            parts.append('The editor groups the available settings under '+', '.join(groups)+'.')
        if isinstance(budget.get('cores'),int) and isinstance(budget.get('memory_mb'),int):
            parts.append(f'The CPU and memory budget is {budget["cores"]} cores and {budget["memory_mb"]:,} MB. '
                         'I’d keep this as a starting point unless the native checks or observed resource use identify a constraint.')
    if tool == 'hybas':
        if summary or polish:
            parts.append(_polishing(fields, platforms, HYBAS_PROFILES.get(commit)))
        if summary or aware:
            parts.append(_aware(fields, source, rid))
        if summary and any(name in fields and fields[name]['included'] for name in ('run_busco','run_prokka','run_multiqc')):
            values = ', '.join(name+'='+_value(fields,name) for name in ('run_busco','run_prokka','run_multiqc') if name in fields and fields[name]['included'])
            parts.append('For quality checks and annotation, the configured switches are '+values+'.')
    elif polish:
        parts.append(f'Assembly polishing belongs to the upstream HybAs run. {PIPELINES[tool]} uses annotated inputs.')
    if tool == 'basis' and (summary or aware) and 'deep.aware.preset' in fields:
        parts.append('BaSIS AWARE uses the configured evidence preset '+_value(fields,'deep.aware.preset')+'. '
                     'The native editor lists '+', '.join(fields['deep.aware.preset']['options'])+'.')
    if tool=='micpscope' and aware:
        parts.append('HybAs AWARE configures the upstream assembly. GeneScope uses a selected reference database for its searches.')
    if tool=='micpscope' and summary:
        parts.append('For GeneScope, check the selected reference database and search filters against your research question.')
    return '\n\n'.join(parts)
