"""Explain settings from a particular saved run or an unsaved Lucy draft plan."""
import json
from pathlib import Path
import re

from . import draft_edits, hardware, run_config
from .setup_advice_source import HYBAS_PROFILES


PIPELINES = {'hybas': 'HybAs', 'basis': 'BaSIS', 'micpscope': 'GeneScope'}
PLATFORMS = {'illumina_only': ('Illumina',), 'ont_only': ('Nanopore',),
             'hybrid': ('Illumina', 'Nanopore')}
POLISH = re.compile(r'\b(?:polish(?:ing|ers?)?|plish(?:ing)?|pol[yi]polish|racon|medaka|tripolish|basecaller)\b', re.I)
AWARE = re.compile(r'\b(?:aware|kraken2?|taxonom(?:y|ic))\b', re.I)
OVERVIEW = re.compile(r'\b(?:settings?|specs?|specifications?|options?|parameters?|configuration|tunable|best|recommend(?:ation)?s?)\b', re.I)
INPUTS = re.compile(r'\b(?:sequencing (?:type|technology|platform)|instrument|read types?|input(?:s| data)?|reads?)\b', re.I)
FIT = re.compile(r'\b(?:strateg(?:y|ies)|suitab(?:le|ility)|better|recommend(?:ation)?s?|fit|best|choose|compatible)\b', re.I)
ENOUGH = re.compile(r'\b(?:sufficien(?:t|cy)|enough|adequate)\b', re.I)
INSTRUMENT = re.compile(r'\b(?:instrument|sequencer|sequencing machine)\b', re.I)
QUESTION = re.compile(r"^(?:(?:hey|lucy|ok(?:ay)?|and|also|please)[ ,]+)*(?:what|which|how|why|is|are|do (?:i|we) have|can i|could i|should|"
                      r"(?:can|could|would) you (?:suggest|recommend|explain|propose|tell|list|show)|"
                      r"recommend|propose|suggest|show|list|explain|describe|tell me|walk me through)\b", re.I)


def requested(message):
    if not isinstance(message, str):
        return False
    text = message.strip()
    if re.search(r'\b(?:page|screen|menu|tab|button)\b', text, re.I):
        return False
    if (re.search(r'\b(?:configured|currently|saved value|set to|current (?:value|setting))\b', text, re.I)
            and not (FIT.search(text) or ENOUGH.search(text) or re.search(r'\b(?:options|specs|what can i)\b', text, re.I))):
        return False
    asks = QUESTION.match(text) or re.fullmatch(r'(?:settings|options|specs|polishing|plishing|aware)[?!. ]*', text, re.I)
    inputs = INPUTS.search(text)
    evidence = ENOUGH.search(text) and (inputs or re.search(r'\bdata\b', text, re.I))
    return bool(asks and (POLISH.search(text) or AWARE.search(text) or OVERVIEW.search(text)
                          or inputs and FIT.search(text) or evidence or INSTRUMENT.search(text)))


def _read_declaration(sample, planned_mode):
    """Report only native metadata. A registration label or FASTQ name is not instrument evidence."""
    if sample.get('input_manifest') is None:
        mode = planned_mode or sample.get('mode')
        platforms = PLATFORMS.get(mode, ())
        origin = 'planned read mode' if planned_mode else 'registered read mode'
        return platforms, f'The {origin} is {mode}.' if platforms else 'No read platform is recorded.', False
    from .hybas_manifest_schema import validate_manifest
    try:
        if not isinstance(sample.get('path'), str) or not Path(sample['path']).is_absolute():
            raise ValueError('Missing manifest root.')
        document = validate_manifest({'schema_version': 1, 'samples': [sample['input_manifest']]},
                                     base_dir=sample['path'])
        entry = document['manifest']['samples'][0]
        if entry['sample_id'] != sample.get('id'):
            raise ValueError('Mismatched sample ID.')
    except (OSError, ValueError, TypeError, RecursionError):
        return (), 'The saved library manifest could not be verified for this sample.', True
    selection = document['selections'][0]
    names = {'illumina': 'Illumina', 'ont': 'Nanopore', 'pacbio': 'PacBio'}
    libraries = entry['libraries']
    platforms = tuple(label for key, label in names.items() if any(lib['platform'] == key for lib in libraries))
    descriptions = []
    for lib in libraries:
        detail = lib.get('library_type', '').replace('_', '-') or {'hifi': 'HiFi', 'clr': 'CLR'}.get(lib.get('chemistry'), '')
        label = ' '.join(filter(None, (names[lib['platform']], detail)))
        descriptions.append(label)
    summary = ', '.join(dict.fromkeys(descriptions))
    return platforms, (f'The library manifest declares {len(libraries)} '
                       f'{"library" if len(libraries) == 1 else "libraries"} ({summary}), '
                       f'with selected mode {selection["selected_mode"]}.'), True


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


def _polishing(fields, platforms, profile, *, manifest=False):
    current = _value(fields, 'polish_mode')
    prefix = f'Polishing is set to {current}.' if current != 'unset' else 'The configuration does not set polish_mode.'
    selected_mode = _value(fields, 'run_mode')
    native_modes = {frozenset(values):key for key,values in PLATFORMS.items()}
    native_modes.update({frozenset(('PacBio',)): 'pacbio_only', frozenset(('Illumina','PacBio')): 'illumina_pacbio'})
    mode = native_modes.get(frozenset(platforms))
    if not profile or manifest and profile != 'hybas10':
        return prefix + ' The read-specific stages for this source and input layout have not been verified by the setup adviser. Use the native dry-run to check them.'
    if not mode:
        return prefix + ' Identify the read platforms before choosing a polishing route.'
    if profile == 'hybas10' and selected_mode not in {'unset','auto',mode}:
        return prefix + f' The explicit run_mode ({selected_mode}) differs from the declared read platforms. Resolve that before choosing polishing.'
    if current != 'unset' and (current not in {'auto','none','racon','medaka','tripolish'} or current == 'auto' and profile != 'hybas10'):
        return prefix + ' This mode has no reviewed interpretation for this source. Check the configuration in the native editor and validate the draft.'
    if current == 'auto':
        prefix += ' For this reviewed HybAs 10 version, auto selects the tripolish preset and includes only stages compatible with the input.'
    toggle = _value(fields, 'run_polypolish')
    if 'PacBio' in platforms:
        advice = ' This experimental PacBio route uses Flye polishing and rejects explicit Racon or Medaka.'
        if 'Illumina' in platforms:
            advice += f' The Illumina reads can supply a separate Polypolish finishing step in tripolish mode (run_polypolish={toggle}).'
        return prefix + advice + ' Review the native dry-run for these libraries.'
    if platforms == ('Illumina',):
        return (prefix + ' For Illumina-only reads, Polypolish is the available short-read finishing step. '
                f'To request it, use tripolish with Polypolish enabled (currently {toggle}). '
                'It uses alignments of the paired short reads to correct the draft consensus. '
                'Racon and Medaka are skipped for this input. Choose none for an unpolished comparison.')
    rounds = _value(fields, 'racon_rounds')
    model = _value(fields, 'medaka_model')
    model_text = 'The configuration has no explicit Medaka model.' if model == 'unset' else f'The configured Medaka model is {model}.'
    advice = (' Use racon for long-read consensus rounds. Choose medaka to add a model-based stage after the configured Racon rounds, '
              f'once its model matches the basecaller metadata. The Racon round count is {rounds}. {model_text}')
    if 'Illumina' in platforms:
        advice += (f' With these hybrid libraries, tripolish can also finish with Polypolish using the Illumina alignments '
                   f'(run_polypolish={toggle}).')
    else:
        advice += ' These Nanopore-only reads cannot supply the Illumina alignments Polypolish requires.'
    return prefix + advice + ' Choose none for an unpolished comparison.'


def _sufficiency(tool, snapshots):
    rows = [row for row in snapshots if isinstance(row, dict) and isinstance(row.get('path'), str)]
    if tool == 'hybas':
        reads = [r for r in rows if re.search(r'\.(?:fq|fastq)(?:\.gz)?$', r['path'], re.I)]
        if reads:
            amount = ''
            if all(type(row.get('size')) is int and row['size'] >= 0 for row in reads):
                amount = f' totalling {sum(row["size"] for row in reads):,} bytes on disk'
            observed = f'The input snapshot lists {len(reads)} FASTQ file{"s" if len(reads) != 1 else ""}{amount}. '
        else:
            observed = 'There is no recorded FASTQ count in this context. '
        return (observed + 'Read declarations identify compatible tools. To judge whether there is enough usable data, '
                'review read quality, depth and alignment support. Native validation checks the setup. '
                'To assess polishing, compare a retained pre-polishing stage with the polished stage using independent evidence where available.')
    suffixes = sorted({Path(row['path']).suffix.lower() for row in rows} & {'.faa', '.gff', '.fna', '.gbk'})
    observed = 'The input snapshot includes '+', '.join(suffixes)+' files. ' if suffixes else 'No annotation files are listed in this input snapshot. '
    return observed + 'Assess annotation provenance, completeness and reference database coverage for the question you want to answer.'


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


def answer(store, message, ctx, *, run_id=None, inferred=False):
    """Return a grounded answer string, or None when this turn belongs elsewhere."""
    if not inferred and not requested(message):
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
        snapshots = sample.get('inputs') or []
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
        snapshots = run.get('inputs') or []
        subject = f'{PIPELINES[tool]} run {rid}'
    if not isinstance(text, str) or not text.strip():
        return f'{subject} has no readable configuration.'
    fields = {field['name']:field for field in run_config.editor(tool,text)['fields'] if not field['managed']}
    platforms, declaration, manifest = (), '', False
    if tool == 'hybas':
        platforms, declaration, manifest = _read_declaration(sample, ctx.get('mode') if planned else None)
    version = install.get('version') or {}
    label = version.get('ref') if commit and version.get('commit') == commit else ''
    version_info = ' · '.join(filter(None, (label, str(commit)[:12] if commit else '')))
    heading = subject + (f' · {sid}' if sid else '') + (' · '+ ' and '.join(platforms)+' reads' if platforms else '')
    if version_info:
        heading += ' · '+version_info
    parts = [heading+'.']
    if planned:
        parts.append('These are the workspace defaults for this plan, with any CPU and memory choices already made in chat.')
    elif re.search(r'\bdefault', message, re.I):
        parts.append('These are the values recorded in the saved configuration. Workspace defaults apply to new drafts.')
    if not planned:
        archived = (store.get('run_visibility',rid) or {}).get('archived')
        if archived:
            parts.append('This run is archived. You can inspect its saved settings here.')
        elif run.get('output') and not draft_edits.available(store,run,draft_edits.jobs_for(store,run)):
            parts.append('The current run is not editable in place. Its settings below are the recorded values.')
    polish, aware = bool(POLISH.search(message)), bool(AWARE.search(message))
    enough = bool(ENOUGH.search(message))
    fit = bool(INPUTS.search(message) and FIT.search(message))
    instrument = bool(INSTRUMENT.search(message))
    summary = not (polish or aware or enough or instrument or fit)
    if summary:
        groups = list(dict.fromkeys(f['group'] for f in fields.values() if f['included'] and f['group'] not in {'Other settings','Managed by Bactologix'}))
        if groups:
            parts.append('The editor groups the available settings under '+', '.join(groups)+'.')
        if isinstance(budget.get('cores'),int) and isinstance(budget.get('memory_mb'),int):
            parts.append(f'The CPU and memory budget is {budget["cores"]} cores and {budget["memory_mb"]:,} MB. '
                         'I’d keep this as a starting point unless the native checks or observed resource use identify a constraint.')
    if tool == 'hybas':
        parts.append(declaration)
        if instrument:
            parts.append('The Bactologix read declaration has no instrument model field. Use the sequencing facility’s run sheet to identify the instrument. The platform describes the sequencing technology and gives no organism identification.')
        if summary or polish or fit:
            parts.append(_polishing(fields, platforms, HYBAS_PROFILES.get(commit), manifest=manifest))
            if platforms and (polish or fit or re.search(r'\b(?:best|recommend\w*|propose)\b', message, re.I)):
                parts.append('Use the native dry-run to confirm planned stages. A choice that fits these inputs still needs a comparison of the draft and polished outputs to establish an improvement.')
        if summary or aware:
            parts.append(_aware(fields, source, rid))
        if summary and any(name in fields and fields[name]['included'] for name in ('run_busco','run_prokka','run_multiqc')):
            values = ', '.join(name+'='+_value(fields,name) for name in ('run_busco','run_prokka','run_multiqc') if name in fields and fields[name]['included'])
            parts.append('For quality checks and annotation, the configured switches are '+values+'.')
    elif polish or fit:
        parts.append(f'Assembly polishing belongs to the upstream HybAs run. {PIPELINES[tool]} uses annotated inputs.')
    if tool != 'hybas' and (fit or summary):
        controls = ('resources.policy', 'extend') if tool == 'basis' else ('reference_database',)
        actual = [fields[key]['label']+'='+_value(fields, key) for key in controls if fields.get(key, {}).get('included')]
        if actual:
            parts.append('The configured settings include '+', '.join(actual)+'.')
        if tool == 'basis':
            parts.append('Review the scope of the annotations and the available reference resources for your analysis.')

    if tool == 'basis' and (summary or aware) and (fields.get('deep.aware.preset') or {}).get('included'):
        parts.append('BaSIS AWARE uses the configured evidence preset '+_value(fields,'deep.aware.preset')+'. '
                     'The native editor lists '+', '.join(fields['deep.aware.preset']['options'])+'.')
    if tool=='micpscope' and aware:
        parts.append('HybAs AWARE configures the upstream assembly. GeneScope uses a selected reference database for its searches.')
    if tool == 'micpscope' and (fit or summary):
        if _value(fields, 'reference_database') == 'unset':
            parts.append('There is no explicit reference database in this configuration.')
        parts.append('Choose a reference database whose coverage matches the research question.')
    if enough:
        parts.append(_sufficiency(tool, snapshots))
    if tool != 'hybas' and instrument:
        parts.append(f'{PIPELINES[tool]} works from annotations. Identify the sequencing instrument from the upstream sequencing record.')
    return '\n\n'.join(parts)


def conversation_answer(store, message, context, snapshot, *, run_id=None, inferred=False):
    """Anchor read-only advice to the open run, saved reference or unsaved plan."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    visible = snapshot.get('run_id')
    if (not run_id and not context.get('planning') and not snapshot.get('dialog_kind')
            and not snapshot.get('cleanup_plan_id') and isinstance(visible, str)
            and re.fullmatch(r'run-[a-f0-9]{4,12}', visible)
            and not re.search(r'\b(?:last|previous|earlier)\b', message, re.I)):
        run_id = visible
    text = answer(store, message, context, run_id=run_id, inferred=inferred)
    if text is None:
        return None
    ctx = dict(context)
    pending = ctx.get('draft_edit')
    if pending:
        text += '\nYou also have unsaved changes for '+pending['id']+'.'
    elif run_id and not ctx.get('planning'):
        referenced = store.get('runs', run_id)
        if referenced:
            ctx.update(last_run=run_id, sample=referenced['sample']['id'])
    return {'text': text, 'context': ctx}
