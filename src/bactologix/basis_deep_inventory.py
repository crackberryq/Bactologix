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


def _registry(raw, origin, declarations=None):
    doc = json.loads(raw)
    panels = _entries(doc, 'panels')
    items = []
    for panel in panels:
        references = _entries(panel, 'references')
        groups = _entries(panel, 'groups')
        identifier = panel.get('panel_id')
        name = panel.get('display_name')
        if not isinstance(name, str) or not name.strip():
            name = identifier
        if not isinstance(name, str) or not name.strip():
            raise ValueError('A placement panel has no recorded name or identifier.')
        validation = panel.get('validation_status')
        calibration = panel.get('calibration_status')
        validation = validation if isinstance(validation, str) and validation.strip() else 'unknown'
        calibration = calibration if isinstance(calibration, str) and calibration.strip() else 'unknown'
        items.append(f"{name} · {len(references)} references · {len(groups)} groups"
                     f" · Validation {validation.replace('_', ' ')} · Calibration {calibration.replace('_', ' ')}")
        if declarations is not None:
            aliases = panel.get('candidate_aliases') if isinstance(identifier, str) and identifier.strip() else None
            declarations.append((aliases, dict(panel_id=identifier, display_name=name,
                                validation_status=validation, calibration_status=calibration)))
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


def _seed_coverage(path, declarations):
    groups = json.loads(_read(path))
    if not isinstance(groups, list):
        raise ValueError('The bundled coverage file has an unrecognized format.')
    panel_labels = {}
    incomplete = declarations is None
    for labels, panel in declarations or ():
        if not isinstance(labels, list) or not labels or any(not isinstance(x, str) or not x.strip() for x in labels):
            incomplete = True
            continue
        for label in {' '.join(x.casefold().split()) for x in labels}:
            panel_labels.setdefault(label, []).append(panel)
    families, items, seen = [], [], set()
    counts = dict(declared=0, unmatched=0, unknown=0)
    for group in groups:
        if (not isinstance(group, dict) or not isinstance(group.get('profile_id'), str) or not group['profile_id'].strip()
                or type(group.get('reference_count')) is not int or group['reference_count'] < 0
                or not isinstance(group.get('tree_ready'), bool)):
            raise ValueError('The bundled coverage file has an unrecognized family record.')
        family = group['profile_id']
        label = ' '.join(family.casefold().split())
        if label in seen:
            raise ValueError('The coverage file contains a duplicate family label.')
        seen.add(label)
        panels = panel_labels.get(label, [])
        names = [p['display_name'] for p in panels]
        if panels:
            status = 'declared'
            placement = 'Placement panel · ' + ', '.join(names)
        elif incomplete:
            status = 'unknown'
            placement = 'Placement unknown'
        else:
            status = 'unmatched'
            placement = 'No panel declares this label'
        counts[status] += 1
        n = group['reference_count']
        missing_groups = group.get('missing_comparison_groups')
        gap_count = len(missing_groups) if isinstance(missing_groups, list) else None
        families.append(dict(profile_id=family, comparator_reference_count=n, seed_tree_ready=group['tree_ready'],
                             comparator_gap_count=gap_count, placement_status=status, placement_panels=names,
                             panel_statuses=panels))
        items.append(f'{family} · {n} seed comparators · {placement}')
    ready = sum(g['tree_ready'] for g in groups)
    detail = (f"{sum(g['reference_count'] for g in groups)} seed comparator references. "
              f"Exact family label matches to placement panels · {counts['declared']} matched, "
              f"{counts['unmatched']} unmatched, {counts['unknown']} unknown. "
              f'The seed coverage record marks {ready} of {len(groups)} families tree-ready.')
    if all(isinstance(group.get('missing_comparison_groups'), list) for group in groups):
        gaps = sum(bool(group['missing_comparison_groups']) for group in groups)
        detail += f' {gaps} families have a recorded gap in their comparison groups.'
    row = _row('Seed family coverage', items, count=len(groups), detail=detail)
    row.update(families=families, placement_counts=counts)
    return row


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


def _placement_file(path, declarations):
    return _registry(_read(path), path.name, declarations)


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


def _screening_receipt(path, expected, directory):
    # BaSIS copies the original receipts into the screening metadata. A shared
    # installation may have since replaced its live receipt with another build.
    candidates = [path]
    if directory is not None:
        candidates.insert(0, directory / (path.parent.name + '.json'))
    for candidate in candidates:
        try:
            raw = _read(candidate)
        except (OSError, ValueError):
            continue
        if hashlib.sha256(raw).hexdigest() == expected:
            return candidate, raw
    raise ValueError('The receipt captured at screening is unavailable or changed.')


def saved_followup_inventory(store, request):
    """Describe saved paths plus the same reviewed overrides used at creation."""
    from . import followup
    parent = store.get('runs', request.get('id'))
    choice = next((row for row in followup.source_options(store, parent)
                   if row['id'] == request.get('source_id', 'screening')), None) if parent else None
    if not choice:
        raise ValueError('Choose a compatible workflow for this saved BaSIS screening.')
    path = Path(parent['output']) / 'safety/metadata/config.json'
    if path.is_symlink():
        raise ValueError('The saved screening configuration is linked.')
    saved = json.loads(_read(path))
    if not isinstance(saved, dict) or not isinstance(saved.get('deep', {}), dict):
        raise ValueError('The saved screening has no readable DeepSafe configuration.')
    catalog_id = request.get('catalog_id')
    cfg, _ = followup.review_config(store, request.get('text', '{}'), choice, request.get('aware_scope'),
                                     catalog_id, request.get('enabled'))
    # Inventory fields are all scalar settings. The AWARE policy has no reference paths.
    selected = {**saved.get('deep', {}), **cfg['deep']}
    inventory = inspect_inventory(store, scope='saved-followup', deep=selected,
                                  resource_receipts=cfg['resource_receipts'],
                                  saved_receipts=saved.get('resource_receipts', []),
                                  archived_receipts=path.parent / 'resources')
    inventory['source'] = 'Saved screening resources'
    inventory['notes'].insert(0, 'Workflow · ' + choice['label'] + ' · ' + choice['commit'][:12])
    if cfg['resource_receipts']:
        inventory['notes'].append('Additional receipts supply unconfigured paths for this draft.')
    if any(key in cfg['deep'] for key in (*DEEP_PATHS, 'prosite_snapshot')):
        inventory['source'] += ' with reviewed overrides'
    if catalog_id:
        _, build, manifest = package_manifest(store, catalog_id)
        inventory['notes'].append('Selected placement registry · ' + manifest['name'] + ' ' + manifest['version']
                                  + ' · ' + build['catalog_sha256'][:12])
    return inventory


def inspect_inventory(store, *, catalog_id=None, installation=None, deep=None, resources_directory=None,
                      scope=None, resource_receipts=None, saved_receipts=(), archived_receipts=None):
    if catalog_id and catalog_id != 'bundled':
        return _package(store, catalog_id)
    if resource_receipts is not None and (not isinstance(resource_receipts, list) or len(resource_receipts) > 50):
        raise ValueError('Supply up to 50 selected resource receipts.')
    item = None if scope == 'saved-followup' else store.get('installs', installation or store.get('settings', 'active-basis'))
    if item and item.get('tool') != 'basis':
        raise ValueError('Choose a BaSIS installation.')
    version = (item or {}).get('version', {})
    version_label = ' · '.join(filter(None, [version.get('ref'), (version.get('commit') or '')[:12]]))
    version_label = ('BaSIS ' + version_label) if version_label else ''
    base = Path(item['source']) / RESOURCE_PATH if item and item.get('source') else None
    bundled = catalog_id == 'bundled'
    saved_followup = scope == 'saved-followup'
    followup = saved_followup or scope == 'followup'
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
    receipt_versions = []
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
    records = []
    if saved_followup:
        if not isinstance(saved_receipts, (list, tuple)) or len(saved_receipts) > 100:
            raise ValueError('Cannot read the saved screening receipt list.')
        for record in saved_receipts:
            if isinstance(record, dict) and record.get('path') and record.get('sha256'):
                records.append((local_path(record['path']), record['sha256']))
    records.extend((value, None) for value in receipts)
    for path, saved_hash in records:
        try:
            if saved_hash:
                path, raw = _screening_receipt(path, saved_hash, archived_receipts)
            else:
                raw = _read(path)
            doc = _receipt(raw)
            if deep is None and not followup and not resources_directory and not resource_receipts:
                workspace_base = _workspace_base(path, raw, doc, selected)
            result = doc['result']
            updates = result.get('deep_updates', {})
            if not updates:
                continue
            # Only newly supplied receipts may fill paths. Original receipts
            # describe the already resolved screening settings.
            applies = False
            for key in (*DEEP_PATHS, 'prosite_snapshot'):
                if not updates.get(key):
                    continue
                value = local_path(updates[key])
                if key not in paths and not saved_hash and (not saved_followup or selected.get(key) is None):
                    paths[key] = value
                if paths.get(key) == value:
                    applies = True
            if saved_followup and not applies:
                continue
            if updates.get('reference_metadata') and paths.get('reference_metadata') == local_path(updates['reference_metadata']):
                provenance = result.get('provenance') or {}
            source = 'Recorded resource receipt'
            if doc.get('resource') == 'deep_catalogue':
                fingerprint = (doc.get('cache_key') or hashlib.sha256(raw).hexdigest())[:12]
                receipt_version = 'Bundle ' + fingerprint
                if doc.get('created_at_utc'):
                    receipt_version += ' · ' + str(doc['created_at_utc'])
                if receipt_version not in receipt_versions:
                    receipt_versions.append(receipt_version)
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
    if followup and not saved_followup and base:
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
    declarations = []
    placement = _inspect('Family placement panels', paths.get('placement_registry'), _placement_file, declarations)
    if use_starter or paths.get('profiles_dir'):
        coverage = paths['profiles_dir'].parent / 'coverage.json'
        coverage_row = _inspect('Seed family coverage', coverage, _seed_coverage,
                                declarations if placement['status'] == 'Recorded' else None)
        if provenance.get('external_catalogue_preserved') and coverage_row['status'] == 'Recorded':
            coverage_row['detail'] += ' These counts describe the seed set. Preparation used a researcher-supplied reference catalog.'
        rows.append(coverage_row)
    if type(provenance.get('reviewed_seed_count')) is int:
        used = provenance['reviewed_seed_count']
        available = provenance.get('available_bundled_seed_count')
        detail = 'Recorded during preparation.'
        if type(available) is int:
            detail += f' The installed seed panel offered {available} records.'
        if provenance.get('external_catalogue_preserved'):
            detail += ' The researcher-supplied reference catalog was preserved.'
        rows.append(_row('Bundled seeds incorporated', count=used, detail=detail))
    rows.extend([placement, _inspect('Motif rules', paths.get('motif_rules'), _motifs)])
    for key, label in [('domain_database', 'Domain database'), ('prosite_snapshot', 'PROSITE snapshot')]:
        if key in paths:
            present = paths[key].is_file() if key == 'domain_database' else paths[key].is_dir()
            rows.append(_row(label, [str(paths[key])], detail='Configured resource location.', status='Located' if present else 'Unavailable'))
    if not bundled and selected.get('family_placement') is False:
        notes.append('Family placement is off in these settings. The panels shown describe available resources.')
    if not bundled and selected.get('motifs') is False:
        notes.append('Motif matching is off in these settings.')
    extension_id = None
    if bundled and placement['status'] == 'Recorded':
        from .basis_catalog_extension import supports_starter
        if supports_starter(store, item) and item.get('id') == store.get('settings', 'active-basis'):
            extension_id = 'bundled'
        else:
            notes.append('This installation can display its references. Extending the starter requires a compatible active BaSIS catalog builder.')
    elif workspace_base:
        extension_id = 'workspace'
    if saved_followup:
        version_label = ' / '.join(receipt_versions) or 'Reference bundle version unrecorded'
    elif receipt_versions:
        version_label = ' · '.join(filter(None, [receipt_versions[-1], version_label]))
    return dict(title='DeepSafe reference inventory', source=source, version=version_label or 'Version unavailable',
                rows=rows, notes=notes, extendable=bool(extension_id), extension_id=extension_id,
                base_identity=workspace_base['receipt_sha256'] if workspace_base else version.get('commit') if extension_id == 'bundled' else None)
