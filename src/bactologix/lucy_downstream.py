"""Select native BaSIS and GeneScope inputs and resolve a reviewed downstream draft."""
import hashlib
import json
from pathlib import Path

import yaml

from . import hardware, micp_handoff, output_inputs, reference_catalog, run_config
from .run_revisions import signature
from .runs import basis_annotation_problem, downstream_inputs, matching_inputs, parse_config, run_status
from .sequences import TOOLS


DOWNSTREAM = ('basis', 'micpscope')
NO_REFERENCE = 'descriptors'
PAGE_SIZE = 12


def registered_input(tool, sample):
    if not sample or sample.get('input_manifest') or not sample.get('path'):
        return False
    root, sid = Path(sample['path']), sample['id']
    if tool == 'basis':
        return basis_annotation_problem(root, sid) is None
    return (root / 'annotation' / (sid + '.faa')).is_file()


def input_choices(store, tool):
    jobs = store.jobs()
    archived = {row['id'] for row in store.all('run_visibility') if row.get('archived')}
    choices = []
    for run in store.all('runs'):
        if run.get('tool') != 'hybas' or run['id'] in archived:
            continue
        if tool in output_inputs.targets(run, run_status(run, jobs, False), False):
            choices.append(('source', run['id'], f"{run['sample']['id']} · HybAs output · {run['id']}"))
    for sample in store.all('samples'):
        if registered_input(tool, sample):
            choices.append(('registered', sample['id'], sample['id'] + ' · registered annotation'))
    return sorted(choices, key=lambda row: (row[2].casefold(), row[1]))


def references(store):
    return {hashlib.sha256(row['path'].encode()).hexdigest(): row
            for row in reference_catalog.choices(store) if row['available']}


def ground(store, args):
    tool = args['tool']
    source_id, sample_id = args.get('source_run_id'), args.get('sample_id')
    if bool(source_id) == bool(sample_id):
        raise ValueError('Choose one registered sample or one completed HybAs output for this draft.')
    binding = {}
    if source_id:
        source = store.get('runs', source_id)
        if not source:
            raise ValueError('That saved HybAs output is no longer available.')
        output_inputs.validate_sources(store, tool, [source])
        binding['source'] = signature(source)
        input_sample = {'path': source['output'], 'id': source['sample']['id'], 'micp_handoff': tool == 'micpscope'}
        sample_id = source['sample']['id']
        origin = 'HybAs output ' + source_id
    else:
        input_sample = store.get('samples', sample_id)
        if not registered_input(tool, input_sample):
            raise ValueError(f'The registered sample has no compatible {TOOLS[tool]} annotation inputs.')
        origin = 'registered annotation'
        binding['registered'] = input_sample
    _, paths = downstream_inputs(input_sample, tool)
    preview_inputs = []
    file_identities = []
    for path in sorted({p.resolve() for p in paths}):
        info = path.stat()
        preview_inputs.append({'path': str(path), 'mtime_ns': info.st_mtime_ns, 'size': info.st_size})
        file_identities.append([info.st_dev, info.st_ino, info.st_ctime_ns])
    # Catch replacement with the same size and mtime at the approval read. The native
    # draft writer independently hashes the actual inputs while staging.
    binding.update(input_files=preview_inputs, file_identities=file_identities)
    binding['installation'] = store.get('settings', 'active-' + tool)
    binding['commit'] = store.get('installs', binding['installation'])['version']['commit']
    cfg = run_config.defaults(store, tool)
    reference = args.get('reference_id')
    if tool == 'micpscope':
        if reference == NO_REFERENCE and not source_id:
            reference_path, reference_label = None, 'descriptors only'
        else:
            selected = references(store).get(reference)
            if not selected:
                raise ValueError('Select an available completed GeneScope reference database.')
            reference_path = selected['path']
            reference_label = f"{selected['name']} {selected['version']}"
            binding['reference_sha256'] = micp_handoff.digest(Path(reference_path) / 'checksums.json')
        data = parse_config(cfg)
        if data.get('reference_database') != reference_path:
            data['reference_database'] = reference_path
            cfg = yaml.safe_dump(data, sort_keys=False)
        binding['reference_label'] = reference_label
    elif reference is not None:
        raise ValueError('BaSIS drafts do not accept a GeneScope reference choice.')
    budget = hardware.run_defaults(store, tool)
    binding.update(sample_id=sample_id, config=cfg, cores=budget['cores'], memory_mb=budget['memory_mb'])
    details = f"{origin}, {budget['cores']} CPU cores, {budget['memory_mb']:,} MB RAM"
    if tool == 'micpscope':
        details += ', ' + reference_label
    return binding, f'Save a {TOOLS[tool]} draft for {sample_id} ({details})'


def draft_parameters(step):
    args, binding = step['args'], step['bindings']
    tool = args['tool']
    source = {'source_run_ids': [args['source_run_id']]} if args.get('source_run_id') else {'ids': [args['sample_id']]}
    return {**source, 'tool': tool, 'cores': binding['cores'], 'memory_mb': binding['memory_mb'],
            'config': {'tool': tool, 'text': binding['config']}}


def verify_draft(step, db, run):
    """Compare the staged draft to the preview within the native registration transaction."""
    binding, args = step['bindings'], step['args']
    mismatch = 'The reviewed inputs or settings changed during draft creation. Choose the inputs again.'
    if (run['installation'] != binding['installation'] or run['commit'] != binding['commit'] or
            run['sample']['id'] != binding['sample_id'] or
            not matching_inputs(binding['input_files'], run['inputs'])):
        raise ValueError(mismatch)
    if args.get('source_run_id'):
        original = run['sample'].get('output_source', {})
        row = db.execute("SELECT body FROM items WHERE kind='runs' AND id=?", (original.get('id'),)).fetchone()
        if original.get('id') != args['source_run_id'] or not row or signature(json.loads(row[0])) != binding['source']:
            raise ValueError(mismatch)
    else:
        row = db.execute("SELECT body FROM items WHERE kind='samples' AND id=?", (binding['sample_id'],)).fetchone()
        if not row or json.loads(row[0]) != binding['registered'] or run['sample'] != binding['registered']:
            raise ValueError(mismatch)
    if args['tool'] == 'micpscope' and parse_config(run['config']).get('reference_database_sha256') != binding.get('reference_sha256'):
        raise ValueError(mismatch)
