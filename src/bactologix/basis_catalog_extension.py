"""Create a new native BaSIS catalog specification from local, versioned inputs."""
import hashlib
import json
import os
import sqlite3
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import basis_catalog_builder, basis_item_reviews
from .basis_deep_inventory import _read, package_manifest, workspace_extension_source
from .channels import owned
from .local import git_read, host_path, local_path

SPEC = 'basis-reference-catalog-spec-v1'
DRAFTS = 'basis_catalog_extensions'
RESOURCE_DIR = Path('workflow/vendor/basis/resources')
# These are the resource editions selected by the reviewed DeepSafe bootstrap.
STARTER_BOOTSTRAP = '147ebe82b63adfa301d603c9596258644481b2bd9c5b9588da73f5227fa71d44'
STARTER_FILES = (
    ('basis-placement-registry', 'placement_registry', 'placement/registry-v2.json'),
    ('basis-comparator-coverage', 'reference', 'comparators/reviewed-v1/coverage.json'),
    ('basis-comparator-checksums', 'reference', 'comparators/reviewed-v1/checksums.json'),
    ('basis-motif-rules', 'reference', 'motifs/rules-v1.json'),
)


def supports_starter(store, item):
    if store.channel != 'dev' or not item or not item.get('source'):
        return False
    contract = basis_catalog_builder.approval(store, 'basis', item['version']['commit']) or {}
    files = contract.get('files_sha256', {})
    base = Path(item['source']) / RESOURCE_DIR
    return (files.get('workflow/vendor/basis/bootstrap_deep.py') == STARTER_BOOTSTRAP
            and basis_catalog_builder.SCRIPT in files and basis_catalog_builder.TEMPLATE in files
            and all((base / filename).is_file() for _, _, filename in STARTER_FILES))


def _reviewer(reviewer):
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer.strip()) > 200:
        raise ValueError('Enter the name of the person reviewing the included release files.')
    return reviewer.strip()


def _bundled(store, item, reviewer):
    reviewer = _reviewer(reviewer)
    source = basis_catalog_builder._source(store, item)
    commit = item['version']['commit']
    bootstrap = source / 'workflow/vendor/basis/bootstrap_deep.py'
    if hashlib.sha256(bootstrap.read_bytes()).hexdigest() != STARTER_BOOTSTRAP:
        raise ValueError('This BaSIS release has a different bundled resource layout.')
    repository = 'https://github.com/crackberryq/Bactomics_BaSIS/blob/' + commit + '/'
    rows = []
    for key, kind, relative in STARTER_FILES:
        member = RESOURCE_DIR / relative
        path = source / member
        if path.resolve() != path or not path.is_file():
            raise ValueError('The installed starter file is unavailable: ' + str(member))
        data = _read(path)
        expected = git_read(source, 'rev-parse', commit + ':' + member.as_posix())
        # Git identities include the object type and byte length before the file contents.
        git_blob = f'blob {len(data)}\x00'.encode() + data
        if hashlib.new('sha256' if len(expected) == 64 else 'sha1', git_blob).hexdigest() != expected:
            raise ValueError('The installed starter differs from its pinned Git revision: ' + str(member))
        rows.append(dict(id=key, status='approved', kind=kind, path=str(path),
                         sha256=hashlib.sha256(data).hexdigest(), source=repository + member.as_posix(),
                         source_version=commit, citation=repository + 'CITATION.cff',
                         license='BaSIS distribution: ' + repository + 'LICENSE; retain embedded source attributions.',
                         reviewer=reviewer, reviewed_on=date.today().isoformat(),
                         notes='Included from the installed release. Review applies to inclusion in this catalog.'))
    return 'BaSIS DeepSafe', item['version'].get('ref') or commit[:12], rows, {'source': 'bundled', 'commit': commit}


def _workspace(store, reviewer, base_identity, terms):
    reviewer = _reviewer(reviewer)
    parent = workspace_extension_source(store)
    if not parent or parent['receipt_sha256'] != base_identity:
        raise ValueError('The saved DeepSafe source has changed. Inspect the current bundle again.')
    if not isinstance(terms, str) or not terms.strip() or len(terms.strip()) > 1200:
        raise ValueError('Record the license or terms for the local source files.')
    rows = []
    for key, file_key, kind in (('basis-placement-registry', 'registry', 'placement_registry'),
                                ('basis-workspace-receipt', 'receipt', 'reference')):
        path, expected = parent[file_key], parent[file_key + '_sha256']
        if not path.is_file() or path.resolve() != path or hashlib.sha256(_read(path)).hexdigest() != expected:
            raise ValueError('The saved DeepSafe source file has changed. Inspect the current bundle again.')
        rows.append(dict(id=key, kind=kind, status='approved', path=str(path), sha256=expected,
                         source=str(path), source_version=parent['version'], citation=str(parent['receipt']),
                         license=terms.strip(), reviewer=reviewer, reviewed_on=date.today().isoformat(),
                         notes='Imported from a completed local DeepSafe resource snapshot.'))
    identity = {'source': 'workspace', 'receipt': str(parent['receipt']), 'sha256': parent['receipt_sha256'],
                'registry_sha256': parent['registry_sha256']}
    return 'BaSIS DeepSafe', parent['version'], rows, identity


def _saved(store, build_id):
    root, build, package = package_manifest(store, build_id)
    rows = []
    for member in package['records']:
        row = dict(member)
        if row.get('status') == 'approved':
            path = root / row['path']
            if path.parent != root / 'files' or path.resolve() != path or not path.is_file():
                raise ValueError('A base catalog file is missing or changed location. Verify the base package.')
            row['path'] = str(path)
        rows.append(row)
    parent = {'source': 'catalog', 'id': build_id, 'sha256': build['catalog_sha256']}
    return package['name'], package['version'], rows, parent


def _unique_fields(items):
    row = dict(items)
    if len(row) != len(items):
        raise ValueError('Duplicate JSON field in the additions manifest.')
    return row


def _read_additions(value):
    if isinstance(value, dict):
        return value, None
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Choose a local additions manifest.')
    path = local_path(value)
    if not path.is_file():
        raise ValueError('The additions manifest file is missing.')
    with path.open('rb') as handle:
        # Only the small JSON manifest is read here. Payloads are checked by the native builder.
        raw = handle.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('Choose an additions manifest smaller than 8 MiB.')
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique_fields), path.parent


def _additional_records(value):
    document, directory = _read_additions(value)
    if (not isinstance(document, dict) or document.get('schema') != SPEC
            or set(document) != {'name', 'version', 'schema', 'records'}
            or not isinstance(document['records'], list) or not document['records']):
        raise ValueError('Use a BaSIS reference catalog JSON template with at least one new record.')
    rows = []
    for member in document['records']:
        if not isinstance(member, dict):
            raise ValueError('Each new record must be a JSON object.')
        row = dict(member)
        if not isinstance(row.get('id'), str) or not row['id'].strip():
            raise ValueError('Each new record needs a unique text ID.')
        rows.append(row)
        # Citation drafts exported by BaSIS include an empty path pending review.
        if row.get('status') in {'pending', 'excluded'} and row.get('path') == '':
            row.pop('path')
        if 'path' in row:
            if not isinstance(row['path'], str) or not row['path'].strip():
                raise ValueError('A reference path must be a local filename.')
            local = host_path(row['path'])
            if directory is None and not local.is_absolute():
                raise ValueError('Use absolute file paths in an uploaded manifest, or enter its location on disk.')
            row['path'] = str(local_path(directory / local if directory else local))
    return rows


def _handle_registry(rows, additions, replace_registry):
    if not isinstance(replace_registry, bool):
        raise ValueError('Choose whether to replace the inherited placement registry.')
    inherited = [r for r in rows if r.get('kind') == 'placement_registry' and r.get('status') == 'approved']
    supplied = [r for r in additions if r.get('kind') == 'placement_registry' and r.get('status') == 'approved']
    if replace_registry:
        if len(inherited) != 1 or len(supplied) != 1:
            raise ValueError('Replacement requires one inherited and one new approved placement registry.')
        prior, selected = inherited[0], supplied[0]
        if not isinstance(selected.get('sha256'), str) or not selected['sha256'].strip():
            raise ValueError('Record the SHA256 of your reviewed replacement registry.')
        prior['kind'] = 'reference'
        prior['notes'] = (prior.get('notes', '') + ' Previous placement registry preserved as a supporting reference.').strip()
        return {'previous': {'id': prior['id'], 'sha256': prior['sha256']},
                'selected': {'id': selected['id'], 'sha256': selected['sha256']}}
    if len(inherited) + len(supplied) > 1:
        raise ValueError('BaSIS accepts one approved placement registry. Select replacement to use your new reviewed registry.')
    return None


def create(store, build_id, version, additions, reviewer='', replace_registry=False, base_identity=None, license_terms=None):
    item = basis_catalog_builder._installation(store)
    if not isinstance(version, str) or not version.strip() or len(version.strip()) > 160:
        raise ValueError('Enter a new catalog version of up to 160 characters.')
    if build_id == 'bundled':
        name, old_version, rows, parent = _bundled(store, item, reviewer)
        if base_identity is not None and base_identity != parent['commit']:
            raise ValueError('The active BaSIS release changed. Inspect its starter again.')
    elif build_id == 'workspace':
        name, old_version, rows, parent = _workspace(store, reviewer, base_identity, license_terms)
    else:
        name, old_version, rows, parent = _saved(store, build_id)
        if base_identity is not None and base_identity != parent['sha256']:
            raise ValueError('The selected catalog changed. Inspect its inventory again.')
    version = version.strip()
    if version.casefold() == old_version.casefold():
        raise ValueError('Use a different version from the base catalog.')
    additions = _additional_records(additions)
    replacement = _handle_registry(rows, additions, replace_registry)
    if replacement:
        parent['registry_change'] = replacement
    rows += additions
    ids = set()
    for row in rows:
        record_id = row['id'].casefold()
        if record_id in ids:
            raise ValueError(f'Duplicate record ID: {row["id"]}. Choose a new ID for each addition.')
        ids.add(record_id)
    spec = {'name': name, 'version': version, 'schema': SPEC, 'records': rows}
    data = (json.dumps(spec, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    digest = hashlib.sha256(data).hexdigest()
    # Include the parent identity to distinguish separately built bases with identical record sets.
    identity = hashlib.sha256(digest.encode() + json.dumps(parent, sort_keys=True).encode()).hexdigest()
    directory = owned(store, store.home / 'resources' / 'basis-catalog-drafts', 'Catalog drafts')
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / (identity + '.json')
    with NamedTemporaryFile(dir=directory) as draft:
        draft.write(data)
        draft.flush()
        try:
            os.link(draft.name, output)
        except FileExistsError:
            if output.is_symlink() or not output.is_file() or output.read_bytes() != data:
                raise ValueError('A saved extension draft has changed. Restore it or choose another version.')
    lineage = {**parent, 'name': name, 'version': old_version}
    draft = {'path': str(output), 'spec_sha256': digest, 'parent': lineage}
    try:
        basis_item_reviews.collect(store, spec)
    except (OSError, ValueError, sqlite3.OperationalError) as exc:
        draft['review_intake_error'] = str(exc)
    store.put(DRAFTS, identity, draft)
    return str(output)


def bind_parent(store, payload):
    """Carry the exact source into the native check/build receipt."""
    if payload.get('spec'):
        path = Path(payload['spec'])
        draft = store.get(DRAFTS, path.stem)
        if draft and draft['path'] == str(path):
            if draft['spec_sha256'] != payload['spec_sha256']:
                raise ValueError('The generated extension manifest has changed. Create a new draft.')
            payload['parent_catalog'] = draft['parent']
