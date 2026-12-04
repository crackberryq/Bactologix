"""Use saved HybAs products as inputs to independently configured downstream drafts."""
from pathlib import Path
import shutil

from . import micp_handoff
from .runs import basis_annotation_problem, check_run_files, create_run, parse_config, run_status
from .storage_guard import mutation


def targets(run, status, archived):
    if run['tool'] != 'hybas' or status != 'completed' or archived:
        return []
    available = []
    if basis_annotation_problem(run['output'], run['sample']['id']) is None:
        available.append('basis')
    try:
        micp_handoff.source_files(run)
    except (ValueError, OSError):
        pass
    else:
        available.append('micpscope')
    return available


def description(run, cfg):
    """Report recorded configuration, including legacy HybAs decision modes."""
    mode = cfg.get('aware_mode')
    decision = cfg.get('kraken_decision_mode')
    if mode in ('off', 'taxonomy', 'auto', 'split'):
        aware = 'AWARE+ ' + mode
    elif cfg.get('run_kraken') is False or decision == 'off':
        aware = 'AWARE off'
    elif decision == 'aware':
        aware = 'AWARE on (legacy)'
    elif decision in ('auto', 'manual'):
        aware = 'Kraken ' + decision + ' (legacy)'
    else:
        aware = 'AWARE setting unrecorded'
    fields = [aware]
    selection = run.get('identification', {}).get('selection') or {}
    if selection.get('mode'):
        fields.append('Reviewed ' + str(selection['mode']))
    target = selection.get('taxid') or (cfg.get('target_taxid') if decision == 'manual' else None)
    if target:
        fields.append('TaxID ' + str(target))
    polish = cfg.get('polish_mode')
    if polish:
        fields.append({'none': 'No polishing', 'racon': 'Racon', 'medaka': 'Medaka',
                       'tripolish': 'Tri-polish', 'auto': 'Automatic polishing'}.get(str(polish), str(polish)))
    input_mode = run['sample'].get('mode')
    rounds = cfg.get('racon_rounds')
    if polish in ('racon', 'medaka', 'tripolish') and input_mode in ('hybrid', 'ont_only') and rounds is not None:
        fields.append(f'{rounds} Racon round' + ('' if rounds == 1 else 's'))
    polypolish = cfg.get('run_polypolish')
    if polish == 'tripolish' and input_mode in ('hybrid', 'illumina_only', 'illumina_pacbio'):
        if isinstance(polypolish, bool):
            fields.append('Polypolish ' + ('on' if polypolish else 'off'))
        elif polypolish == 'auto':
            fields.append('Polypolish auto')
    return ' · '.join(fields)


def validate_sources(store, tool, sources):
    if tool not in ('basis', 'micpscope'):
        raise ValueError('Select a pipeline that accepts saved assembly and annotation outputs.')
    if len({s['sample']['id'] for s in sources}) != len(sources):
        raise ValueError('Choose one saved output per isolate for this batch.')
    jobs = store.jobs()
    for source in sources:
        archived = store.get('run_visibility', source['id'], {}).get('archived')
        if tool not in targets(source, run_status(source, jobs, False), archived):
            raise ValueError(f"{source['sample']['id']}: the selected HybAs run has no available completed outputs for this pipeline.")


@mutation
def create_drafts(store, tool, sources, config, cores, memory, destinations, *, receipt=None, review_check=None):
    validate_sources(store, tool, sources)
    if tool == 'micpscope' and not parse_config(config).get('reference_database'):
        raise ValueError('Select a completed GeneScope reference database before creating these drafts.')
    for source in sources:
        # The new draft fingerprints the annotation products it actually consumes.
        check_run_files(source, full=False)
    drafts = []
    try:
        for source in sources:
            sid = source['sample']['id']
            sample = micp_handoff.source_sample(source, annotated=tool == 'micpscope')
            sample['output_source'] = {'id': source['id'], 'label': source['label'], 'created': source.get('created'),
                                       'description': description(source, parse_config(source['config']))}
            label = source['label'] + (' · GeneScope' if tool == 'micpscope' else ' · BaSIS')
            drafts.append(create_run(store, tool, sample, config, cores, memory,
                                     parent=source['id'] if tool == 'basis' else None,
                                     label=label, delivery_folder=destinations.get(sid), register=False))
        store.register_runs(drafts, sources=sources, **({"receipt": receipt} if receipt else {}),
                            **({"review_check": review_check} if review_check else {}))
    except BaseException:
        for draft in drafts:
            shutil.rmtree(Path(draft['folder']))
        raise
    return drafts
