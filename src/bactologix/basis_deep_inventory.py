"""Read a DeepSafe setup inventory on demand from small local metadata files."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat

from .basis_catalog_builder import RESULTS
from .databases import DEEP_PATHS
from .local import local_path
from .run_config import defaults
from .runs import parse_config

LIMIT = 4 * 1024 * 1024
DISPLAY_LIMIT = 100
RESOURCE_PATH = Path('workflow/vendor/basis/resources')


def _read(path):
    if path is None:
        raise ValueError('No metadata path is configured.')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0))
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
        os.close(fd)
        raise ValueError('Metadata must be a regular file of 4 MiB or less for preview.')
    with os.fdopen(fd, 'rb') as stream:
        data = stream.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError('Metadata exceeds the 4 MiB preview limit.')
        return data


def _entries(doc, key):
    values = doc.get(key) if isinstance(doc, dict) else None
    if not isinstance(values, list) or not all(isinstance(x, dict) for x in values):
        raise ValueError('The metadata has an unrecognized ' + key + ' list.')
    return values


def _row(label, items=(), *, count=None, detail='', status='Recorded'):
    items = list(items)
    if len(items) > DISPLAY_LIMIT:
        detail += f' Showing the first {DISPLAY_LIMIT} entries.'
    return dict(label=label, count=count, items=items[:DISPLAY_LIMIT], detail=detail, status=status)


def package_manifest(store, build_id):
    if not isinstance(build_id, str) or not re.fullmatch(r'[a-zA-Z0-9._-]+', build_id) or build_id in {'.', '..'}:
        raise ValueError('Choose a completed catalog build.')
    build = store.get(RESULTS, build_id)
    root = store.home / 'resources/basis-catalogs' / build_id
    path = root / 'catalog.json'
    if not build or build.get('action') != 'build' or build.get('output') != str(root) or path.resolve() != path:
        raise ValueError('The selected saved catalog is unavailable in this workspace.')
    raw = _read(path)
    if hashlib.sha256(raw).hexdigest() != build.get('catalog_sha256'):
        raise ValueError('The saved catalog manifest differs from its recorded build.')
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or manifest.get('schema') != 'basis-reference-catalog-v1':
        raise ValueError('The selected build has an unrecognized catalog format.')
    _entries(manifest, 'records')
    return root, build, manifest


def _registry(raw, origin):
    doc = json.loads(raw)
    panels = _entries(doc, 'panels')
    items = []
    for panel in panels:
        references = _entries(panel, 'references')
        groups = _entries(panel, 'groups')
        name = panel.get('display_name') or panel['panel_id']
        items.append(f"{name} · {len(references)} references · {len(groups)} groups")
    details = [str(doc.get('registry_id') or ''), str(doc.get('review_date') or ''), origin]
    return _row('Family placement panels', items, count=len(items), detail=' · '.join(x for x in details if x))


def _package(store, build_id):
    root, build, doc = package_manifest(store, build_id)
    rows = []
    for status in ('approved', 'pending', 'excluded'):
        records = [entry for entry in doc['records'] if entry['status'] == status]
        items = []
        for record in records:
            fields = [record['id'], record['kind'].replace('_', ' '), record.get('source_version'), record.get('reviewer'), record.get('reviewed_on')]
            items.append(' · '.join(str(value) for value in fields if value))
        rows.append(_row(status.capitalize() + ' records', items, count=len(records)))
    for record in doc['records']:
        if record['kind'] != 'placement_registry' or record['status'] != 'approved':
            continue
        path = root / record['path']
        if path.parent != root / 'files' or path.resolve() != path or str(path) != build.get('placement_registry'):
            raise ValueError('The saved placement registry is outside its recorded catalog.')
        raw = _read(path)
        if hashlib.sha256(raw).hexdigest() != record.get('sha256'):
            raise ValueError('The placement registry differs from its reviewed file.')
        rows.append(_registry(raw, record.get('source_version', '')))
    notes = (['Choose this catalog in a follow-up draft to use its placement registry. Other approved files are supporting references.']
             if build.get('placement_registry') else
             ['This catalog archives supporting references. A follow-up needs a catalog with an approved placement registry.'])
    parent = build.get('parent_catalog') or {}
    if parent.get('name') and parent.get('version'):
        notes.append(f"Extended from {parent['name']} · {parent['version']}.")
        change = parent.get('registry_change')
        if change:
            notes.append(f"Placement registry changed from {change['previous']['id']} to {change['selected']['id']}.")
    return dict(title=doc['name'], source='Saved catalog · ' + build['catalog_sha256'][:12], version=doc['version'],
                rows=rows, notes=notes,
                extendable=True, extension_id=build_id, base_identity=build['catalog_sha256'])


def _profiles(path):
    with os.scandir(path) as entries:
        filenames = []
        for n, entry in enumerate(entries):
            if n >= 4096:
                raise ValueError('The profile directory exceeds the preview limit.')
            if entry.name.endswith(('.yaml', '.yml')) and entry.is_file():
                filenames.append(Path(entry.name).stem)
    return _row('Family profile files', sorted(filenames, key=str.casefold), count=len(filenames),
                detail='Profile files in the selected directory. The pipeline checks and loads them during execution.')


def _motifs(path):
    doc = json.loads(_read(path))
    rules = _entries(doc, 'rules')
    return _row('Motif rules', [x.get('name') or x['rule_id'] for x in rules], count=len(rules), detail=str(doc.get('registry_id') or ''))


def _references(path, provenance):
    n = provenance.get('reference_count')
    if type(n) is int and n >= 0:
        if not path.is_file():
            raise ValueError('Recorded reference metadata is missing.')
        items = []
        for src in provenance.get('source_files') or []:
            if not isinstance(src, dict):
                continue
            name = src.get('source') or src.get('name') or src.get('provider') or src.get('module')
            if name:
                items.append(str(name))
        return _row('Protein reference records', items, count=n, detail='Total recorded at preparation, including screening-source references where supplied.')
    reader = csv.DictReader(io.StringIO(_read(path).decode('utf-8-sig')), delimiter='\t')
    if 'reference_id' not in (reader.fieldnames or ()):
        raise ValueError('Reference metadata has no reference_id column.')
    return _row('Protein reference records', count=sum(1 for record in reader if record.get('reference_id')),
                detail='Counted from the selected reference metadata table.')


def _seed_coverage(path):
    groups = json.loads(_read(path))
    if not isinstance(groups, list) or any(not isinstance(group, dict) or not isinstance(group.get('tree_ready'), bool) for group in groups):
        raise ValueError('The bundled coverage file has an unrecognized format.')
    ready = sum(g['tree_ready'] for g in groups)
    detail = f'The seed coverage record marks {ready} of {len(groups)} families tree-ready.'
    if all(isinstance(group.get('missing_comparison_groups'), list) for group in groups):
        gaps = sum(bool(group['missing_comparison_groups']) for group in groups)
        detail += f' {gaps} families have a recorded gap in their comparison groups.'
    return _row('Seed family coverage', [f"{g['profile_id']} · {g['reference_count']} references" for g in groups],
                count=len(groups), detail=detail)


def _inspect(label, path, reader, *args):
    if path is None:
        return _row(label, detail='No resource path is recorded.', status='Unspecified')
    try:
        return reader(path, *args)
    except FileNotFoundError:
        return _row(label, detail=f'{path.name} could not be found. Check the selected resource location.', status='Unavailable')
    except PermissionError:
        return _row(label, detail=f'Check read access to {path.name}.', status='Unavailable')
    except OSError:
        return _row(label, detail=f'{path.name} could not be opened. Check that its drive is connected.', status='Unavailable')
    except (ValueError, TypeError, KeyError, csv.Error, RecursionError) as exc:
        return _row(label, detail=f'{path.name} · {exc}', status='Unavailable')


def _placement_file(path):
    return _registry(_read(path), path.name)


def _receipt(raw):
    doc = json.loads(raw)
    if not isinstance(doc, dict) or doc.get('schema') != 'basis-snakemake-resource-v1' or doc.get('status') != 'completed':
        raise ValueError('Expected a completed BaSIS resource receipt.')
    result = doc.get('result')
    if not isinstance(result, dict) or not isinstance(result.get('deep_updates', {}), dict):
        raise ValueError('The receipt has no recognizable resource settings.')
    return doc


def _automatic_receipt(store, directory, deep):
    path = store.home / 'resources/basis' if not directory or directory == 'resources' else local_path(directory)
    path = path / 'deep_catalogue/provenance.json'
    saved = store.get('database_locations', 'basis', {}).get('deep_catalogue', {})
    fields = {'deep.' + key: deep[key] for key in DEEP_PATHS if deep.get(key) is not None}
    if fields and saved.get('fields') == fields and saved.get('path'):
        location = local_path(saved['path'])
        if location.is_dir():
            for name in ('provenance.json', 'completed.json'):
                if (location / name).is_file():
                    return location / name
        elif location.name in ('provenance.json', 'completed.json'):
            return location
    return path


def _workspace_base(path, raw, doc, selected):
    if doc.get('resource') != 'deep_catalogue' or doc.get('provider') != 'deep_catalogue':
        return None
    updates = doc['result'].get('deep_updates', {})
    if not updates.get('placement_registry'):
        return None
    if any(not updates.get(key) or local_path(value) != local_path(updates[key])
           for key in DEEP_PATHS if (value := selected.get(key))):
        return None
    registry = local_path(updates['placement_registry'])
    artifacts = doc.get('artifacts')
    recorded = artifacts.get(str(registry)) if isinstance(artifacts, dict) else None
    if not isinstance(recorded, dict) or not isinstance(recorded.get('sha256'), str):
        return None
    expected = recorded['sha256']
    try:
        registry_digest = hashlib.sha256(_read(registry)).hexdigest()
    except (OSError, ValueError):
        return None
    if registry_digest != expected:
        return None
    return dict(receipt=path, registry=registry, registry_sha256=expected,
                receipt_sha256=hashlib.sha256(raw).hexdigest(),
                version=str(doc.get('created_at_utc') or (doc.get('cache_key') or '')[:12] or expected[:12]))


def workspace_extension_source(store):
    """Resolve an extension against the registry identified in the current saved receipt."""
    cfg = parse_config(defaults(store, 'basis'))
    selected = cfg.get('deep', {})
    if isinstance(selected, bool):
        selected = {'enabled': selected}
    if not isinstance(selected, dict):
        return None
    directory = (cfg.get('resources') or {}).get('directory')
    try:
        path = _automatic_receipt(store, directory, selected)
        if not path.is_file():
            return None
        raw = _read(path)
        return _workspace_base(path, raw, _receipt(raw), selected)
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def inspect_inventory(store, *, catalog_id=None, installation=None, deep=None, resources_directory=None,
                      scope=None, resource_receipts=None):
    if catalog_id and catalog_id != 'bundled':
        return _package(store, catalog_id)
    if resource_receipts is not None and (not isinstance(resource_receipts, list) or len(resource_receipts) > 50):
        raise ValueError('Supply up to 50 selected resource receipts.')
    item = store.get('installs', installation or store.get('settings', 'active-basis'))
    if item and item.get('tool') != 'basis':
        raise ValueError('Choose a BaSIS installation.')
    version = (item or {}).get('version', {})
    version_label = ' · '.join(filter(None, [version.get('ref'), (version.get('commit') or '')[:12]]))
    version_label = ('BaSIS ' + version_label) if version_label else ''
    base = Path(item['source']) / RESOURCE_PATH if item and item.get('source') else None
    bundled = catalog_id == 'bundled'
    followup = scope == 'followup'
    cfg = {} if bundled or followup else parse_config(defaults(store, 'basis'))
    selected = {} if bundled else (deep if deep is not None else cfg.get('deep', {}))
    if isinstance(selected, bool):
        selected = {'enabled': selected}
    if not isinstance(selected, dict):
        raise ValueError('DeepSafe settings must be a mapping or an enable switch.')
    paths = {key: local_path(selected[key]) for key in (*DEEP_PATHS, 'prosite_snapshot') if selected.get(key)}
    notes = []
    source = 'Installed BaSIS starter'
    provenance = {}
    workspace_base = None
    receipt_version = ''
    receipts = []
    if not bundled:
        if followup or resource_receipts:
            receipts = [local_path(value) for value in (resource_receipts or [])]
        else:
            directory = resources_directory if resources_directory is not None else (cfg.get('resources') or {}).get('directory')
            receipt = _automatic_receipt(store, directory, selected)
            if receipt.is_file():
                receipts = [receipt]
    if receipts:
        source = 'Selected resource receipts'
    for path in receipts:
        try:
            raw = _read(path)
            doc = _receipt(raw)
            if deep is None and not followup and not resources_directory and not resource_receipts:
                workspace_base = _workspace_base(path, raw, doc, selected)
            result = doc['result']
            updates = result.get('deep_updates', {})
            if not updates:
                continue
            for key in (*DEEP_PATHS, 'prosite_snapshot'):
                if key not in paths and updates.get(key):
                    paths[key] = local_path(updates[key])
            if updates.get('reference_metadata') and paths.get('reference_metadata') == local_path(updates['reference_metadata']):
                provenance = result.get('provenance') or {}
            source = 'Recorded resource receipt'
            if doc.get('resource') == 'deep_catalogue':
                fingerprint = (doc.get('cache_key') or hashlib.sha256(raw).hexdigest())[:12]
                receipt_version = 'Bundle ' + fingerprint
                if doc.get('created_at_utc'):
                    receipt_version += ' · ' + str(doc['created_at_utc'])
            notes.append('Resource receipt · ' + str(path) + (' · ' + doc['created_at_utc'] if doc.get('created_at_utc') else ''))
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            notes.append(f'Resource receipt unavailable · {path}: {exc}')
    if not isinstance(provenance, dict):
        provenance = {}
    if paths and any(selected.get(key) for key in (*DEEP_PATHS, 'prosite_snapshot')):
        source = 'Configured resource paths' + (' and recorded receipt' if source == 'Recorded resource receipt' else '')
    starter = base / 'comparators/reviewed-v1' if base else None
    # Show the prepared set as recorded. Do not fill gaps in a stored bundle with
    # unrelated files from a newer installation or infer which references it used.
    preview_starter = not paths and not receipts and not followup
    use_starter = base is not None and preview_starter
    if use_starter:
        paths.update(reference_metadata=starter / 'references.tsv', profiles_dir=starter / 'profiles',
                     motif_rules=base / 'motifs/rules-v1.json')
        try:
            recipe = _read(base.parent / 'bootstrap_deep.py').decode()
            for name in ('registry-v2.json', 'registry-v1.json'):
                if f'"placement", "{name}"' in recipe:
                    paths['placement_registry'] = base / 'placement' / name
                    break
        except (OSError, ValueError):
            notes.append('The installed resource preparation recipe is unavailable. Its placement registry could not be identified.')
    if followup and base:
        paths.setdefault('motif_rules', base / 'motifs/rules-v1.json')
        paths.setdefault('placement_registry', base / 'placement/registry-v1.json')
    if followup and source == 'Installed BaSIS starter':
        source = 'Follow-up configuration and built-in fallbacks'
    if preview_starter:
        notes.append('This is the starter shipped with the installation. A prepared bundle can also include references from the selected screening databases.')
        if not base:
            notes.append('Install or select a BaSIS version to inspect its starter files.')
    elif not followup:
        notes.append('This inventory describes saved metadata and configured paths. A future run can prepare a different snapshot.')
    if not bundled and selected.get('enabled') is False:
        notes.append('DeepSafe is off in these settings.')
    rows = [_inspect('Protein reference records', paths.get('reference_metadata'), _references, provenance),
            _inspect('Family profile files', paths.get('profiles_dir'), _profiles)]
    if use_starter or paths.get('profiles_dir'):
        coverage = paths['profiles_dir'].parent / 'coverage.json'
        if coverage.is_file():
            rows.append(_inspect('Seed family coverage', coverage, _seed_coverage))
    if type(provenance.get('reviewed_seed_count')) is int:
        used = provenance['reviewed_seed_count']
        available = provenance.get('available_bundled_seed_count')
        detail = 'Recorded during preparation.'
        if type(available) is int:
            detail += f' The installed seed panel offered {available} records.'
        if provenance.get('external_catalogue_preserved'):
            detail += ' The researcher-supplied reference catalog was preserved.'
        rows.append(_row('Bundled seeds incorporated', count=used, detail=detail))
    profiles_row = _inspect('Family placement panels', paths.get('placement_registry'), _placement_file)
    rows.extend([profiles_row, _inspect('Motif rules', paths.get('motif_rules'), _motifs)])
    for key, label in [('domain_database', 'Domain database'), ('prosite_snapshot', 'PROSITE snapshot')]:
        if key in paths:
            present = paths[key].is_file() if key == 'domain_database' else paths[key].is_dir()
            rows.append(_row(label, [str(paths[key])], detail='Configured resource location.', status='Located' if present else 'Unavailable'))
    if not bundled and selected.get('family_placement') is False:
        notes.append('Family placement is off in these settings. The panels shown describe available resources.')
    if not bundled and selected.get('motifs') is False:
        notes.append('Motif matching is off in these settings.')
    extension_id = None
    if bundled and profiles_row['status'] == 'Recorded':
        from .basis_catalog_extension import supports_starter
        if supports_starter(store, item) and item.get('id') == store.get('settings', 'active-basis'):
            extension_id = 'bundled'
        else:
            notes.append('This installation can display its references. Extending the starter requires a compatible active BaSIS catalog builder.')
    elif workspace_base:
        extension_id = 'workspace'
    if receipt_version:
        version_label = ' · '.join(filter(None, [receipt_version, version_label]))
    return dict(title='DeepSafe reference inventory', source=source, version=version_label or 'Version unavailable',
                rows=rows, notes=notes, extendable=bool(extension_id), extension_id=extension_id,
                base_identity=workspace_base['receipt_sha256'] if workspace_base else version.get('commit') if extension_id == 'bundled' else None)
