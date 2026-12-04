"""Read-only lookup of existing HybAs products in saved and registered locations."""
from collections import defaultdict
from functools import cache
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile

from . import results
from .runs import run_status


# Both layouts were used by native HybAs releases. Generic files such as
# MultiQC and Prokka annotations need the additional provenance of a saved run.
ASSEMBLIES = ('work/final/assembly.final.fasta', 'work/assembly.final.fasta')
PRODUCTS = (
    *(('final assembly', p, 'assembly') for p in ASSEMBLIES),
    ('HybAs report', 'reports/hybas/report.html', 'report'),
    ('HybAs research report', 'reports/hybas_research/hybas_report.html', 'report'),
    ('HybAs results', 'reports/hybas/results.json', 'data'),
    ('AWARE report', 'reports/aware/report.html', 'report'),
    ('AWARE manifest', 'reports/aware/manifest.json', 'data'),
    ('polishing trajectory report', 'reports/polishing_trajectory/index.html', 'report'),
    ('polishing validation report', 'reports/polishing_validation/index.html', 'report'),
)
RUN_PRODUCTS = (
    ('run summary', 'metadata/run_summary.json', 'data'),
    ('run summary', 'metadata/run_summary.tsv', 'data'),
    ('identification review', 'reports/identification/report.html', 'report'),
    ('MultiQC report', 'reports/multiqc/multiqc_report.html', 'report'),
)
RESULT_WORD = re.compile(r'\b(?:resu(?:lt?|tl)s?|outputs?|reports?|assembl(?:y|ies))\b', re.I)
LOOKUP = re.compile(r'\b(?:list|which|what|show|display|who|how many|find|any|where)\b', re.I)
OTHER_ACTION = re.compile(r'\b(?:create|launch|delete|discard|queue|draft|scan|select|start|register|open)\b', re.I)
LOCATION = re.compile(
    r'(?:and )?(?:where (?:are|can i find) (?:those|these|the|their|they)(?: results| files| outputs)?'
    r'(?: stored| saved)?|show (?:me )?(?:the |their )?(?:paths|folders)|list them|which ones)[.!? ]*', re.I)
UNSUPPORTED = re.compile(
    r"\b(?:without|missing|no|not|except|only (?:hybrid|illumina|ont)|hybrid|illumina|nanopore|"
    r"before|after|yesterday|today|week|month|best|quality)\b|n['’]t\b", re.I)
ARCHIVE_LIMIT = 128
ZIP_INDEX_LIMIT = 1024 * 1024


def is_request(message):
    return bool(LOOKUP.search(message) and re.search(r'\bhybas\b', message, re.I)
                and RESULT_WORD.search(message) and re.search(r'\b(?:samples?|isolates?)\b', message, re.I)
                and not OTHER_ACTION.search(message))


def _path(value):
    if isinstance(value, str) and value and '\x00' not in value:
        path = Path(value)
        if path.is_absolute() and '..' not in path.parts:
            return path
    return None


class _ZipIndex:
    """Give zipfile a bounded read budget for the central directory only."""
    def __init__(self, handle):
        self.handle = handle
        self.seek = handle.seek
        self.tell = handle.tell
        self.remaining = ZIP_INDEX_LIMIT

    def read(self, size=-1):
        if size < 0:
            size = os.fstat(self.handle.fileno()).st_size - self.tell()
        if size > self.remaining:
            raise ValueError('ZIP index exceeds the inspection budget.')
        data = self.handle.read(size)
        self.remaining -= len(data)
        return data


def _archive_files(path):
    try:
        with results._file(path) as handle, ZipFile(_ZipIndex(handle)) as archive:
            return {entry.filename for entry in archive.infolist() if entry.file_size > 0 and not entry.is_dir()
                    and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG) and not entry.flag_bits & 1}
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, BadZipFile, EOFError, NotImplementedError):
        return None


def _archive_matches(path, sequence=False):
    prefix = 'hybas/' if sequence else ''
    names = _archive_files(path)
    return None if names is None else any(prefix + rel in names for rel in ASSEMBLIES)


def _inspect():
    # Per-turn metadata caches. Do not enumerate read folders or hash assemblies.
    # Checking an absent parent once skips every known product beneath it.
    @cache
    def directory(path):
        if path is None:
            return 'unavailable'
        if path.parent != path:
            parent = directory(path.parent)
            if parent != 'available':
                return parent
        try:
            return 'available' if stat.S_ISDIR(path.lstat().st_mode) else 'unavailable'
        except FileNotFoundError:
            return 'missing'
        except OSError:
            return 'unavailable'

    @cache
    def file(path):
        parent = directory(path.parent)
        return results.file_info(path, results.REPORT_LIMIT)['state'] if parent == 'available' else parent

    return directory, file


def _legacy_summary(root, sample, file):
    # v8.8+ wrote these fields to metadata/run_summary.json. Other tools
    # also write files named run_summary.json in sample input directories.
    path = root / 'metadata/run_summary.json'
    state = file(path)
    if state not in {'available', 'too_large'}:
        return None, state == 'unavailable'
    try:
        data = json.loads(results.read_file(path, 128 * 1024))
    except (ValueError, OSError, RecursionError):
        return None, True
    expected = {'workflow_version', 'run_mode', 'polish_mode_requested', 'kraken_decision_mode'}
    if isinstance(data, dict) and data.get('isolate') == sample and expected <= data.keys():
        return ('HybAs run summary', path), False
    return None, False


def _folder_copies(root, sample, directory, tools=('hybas',)):
    folder = root / 'Bactologix Results'
    state = directory(folder)
    if state != 'available':
        return [], state == 'unavailable'
    tools_pattern = '|'.join(map(re.escape, tools))
    pattern = re.compile(re.escape(sample) + rf'-(?:{tools_pattern})' + r'-run-[0-9a-f]{12}-[0-9a-f]{12}\.zip')
    paths = []
    try:
        with os.scandir(folder) as entries:
            for index, item in enumerate(entries):
                if index >= ARCHIVE_LIMIT:
                    return paths, True
                if pattern.fullmatch(item.name):
                    paths.append(Path(item.path))
    except OSError:
        return paths, True
    return paths, False


def _deliveries(store, run_id=None):
    # Select only the delivery fields. Sequence records can also contain every
    # stage's configuration, which is unnecessary for a read-only lookup.
    receipts = """SELECT id, json_extract(body, '$.path') AS path FROM items
                  WHERE kind='result_deliveries' AND json_extract(body, '$.state')='saved'"""
    sequences = """SELECT member.value AS id, json_extract(row.value, '$.delivery') AS path
                   FROM items AS plan, json_each(plan.body, '$.rows') AS row,
                        json_each(row.value, '$.runs') AS member
                   WHERE plan.kind='sequences' AND json_type(row.value, '$.delivery')='text'"""
    args = ()
    if run_id is not None:
        receipts += ' AND id=?'
        sequences += ' AND member.value=?'
        args = (run_id,)
    deliveries = defaultdict(list)
    with store.connect() as db:
        for query, sequence in ((receipts, False), (sequences, True)):
            for row in db.execute(query, args):
                path = _path(row['path'])
                if path:
                    deliveries[row['id']].append((path, sequence))
    return deliveries


def answer(store, message, context, *, inferred=False):
    followup = context.get('last_lookup') == 'hybas_results' and LOCATION.fullmatch(message.strip())
    if not (followup or inferred or is_request(message)):
        return None
    query = str(context.get('hybas_lookup_query', '')) if followup else message
    ctx = {k: v for k, v in context.items() if k != 'workspace_question'}
    ctx.update(last_lookup='hybas_results', hybas_lookup_query=query[:2000])
    if UNSUPPORTED.search(query):
        return {'text': 'I can list existing HybAs results, final assemblies, or reports, and narrow the list '
                        'to registered isolates or to completed, archived, or current runs. Which list would you like?',
                'context': ctx}

    query = query.casefold()
    registered = bool(re.search(r'\bregistered\b', query))
    visibility = ('current' if re.search(r'\b(?:current|active|unarchived)\b', query)
                  else 'archived' if re.search(r'\barchived\b', query) else '')
    status = next((s for s in ('completed', 'running', 'queued', 'failed') if re.search(r'\b' + s + r'\b', query)), '')
    category = ('assembly' if re.search(r'\bassembl(?:y|ies)\b', query)
                else 'report' if re.search(r'\breports?\b', query) else '')
    show_paths = bool(re.search(r'\b(?:where|paths?|folders?)\b', message, re.I))
    directory, file = _inspect()
    archive_matches = cache(_archive_matches)
    found, unresolved = defaultdict(list), set()
    records = {s['id']: s for s in store.all('samples') if s.get('id')}
    archived = {v.get('id') for v in store.all('run_visibility') if v.get('archived')}
    jobs = defaultdict(list)
    if status:
        for job in store.jobs():
            if job['kind'] == 'workflow':
                jobs[job['payload'].get('run_id')].append(job)
    editions = defaultdict(list)
    if category != 'assembly':
        for row in store.all('reports'):
            path, job = _path(row.get('path')), row.get('producing_job')
            if (row.get('refresh') and path and isinstance(job, str) and Path(job).name == job
                    and path.is_relative_to(store.home / 'report-refreshes' / job)):
                editions[row.get('run')].append(path)

    def first(root, candidates, source):
        if directory(root) != 'available':
            unresolved.add(source)
            return None
        for label, relative, kind in candidates:
            if category and category != kind:
                continue
            path = root / relative
            state = file(path)
            if state in {'available', 'too_large'}:
                return label, path
            if state == 'unavailable':
                unresolved.add(source)
        return None

    def copies(paths, source):
        for path, sequence in paths:
            match = archive_matches(path, sequence)
            if match:
                return 'final assembly in results ZIP', path
            if match is None:
                unresolved.add(source)
        return None

    deliveries = _deliveries(store) if category != 'report' else defaultdict(list)

    checked = 0
    for run in store.all('runs'):
        rid, sample = run.get('id'), (run.get('sample') or {}).get('id')
        if (not rid or run.get('tool') != 'hybas' or not sample or registered and sample not in records
                or visibility and (rid in archived) != (visibility == 'archived')
                or status and run_status(run, jobs[rid], False) != status):
            continue
        if registered and run['sample'].get('path') and records[sample].get('path') != run['sample']['path']:
            continue
        checked += 1
        candidates = PRODUCTS + RUN_PRODUCTS
        if Path(sample).name == sample:
            candidates += tuple(('annotation', 'annotation/' + sample + ext, 'data') for ext in ('.fna', '.gff', '.faa', '.ffn', '.gbk'))
        match = first(_path(run.get('output')), candidates, rid)
        if not match:
            for path in editions[rid]:
                state = file(path)
                if state in {'available', 'too_large'}:
                    match = 'refreshed report', path
                    break
                if state == 'unavailable':
                    unresolved.add(rid)
        if not match:
            match = copies(deliveries[rid], rid)
        if match:
            unresolved.discard(rid)
            label = rid + (' (archived)' if rid in archived else '')
            found[sample].append((label, *match))

    checked_folders = 0
    if not visibility and not status:
        for sample, record in records.items():
            root = _path(record.get('path'))
            source = ('folder', sample)
            checked_folders += 1
            match = first(root, PRODUCTS, source)
            if not match and not category and directory(root) == 'available':
                match, unavailable = _legacy_summary(root, sample, file)
                if unavailable:
                    unresolved.add(source)
            if not match and category != 'report' and directory(root) == 'available':
                paths, limited = _folder_copies(root, sample, directory)
                if limited:
                    unresolved.add(source)
                match = copies(((p, False) for p in paths), source)
            if match:
                unresolved.discard(source)
                if all(row[2] != match[1] for row in found[sample]):
                    found[sample].append(('registered folder', *match))

    plural = 'final assemblies' if category == 'assembly' else 'reports' if category == 'report' else 'results'
    noun = 'isolate has' if len(found) == 1 else 'isolates have'
    scope = ' from ' + ' '.join(filter(None, (visibility, status, 'runs'))) if visibility or status else ''
    if found:
        lines = [f'{len(found)} {noun} saved HybAs {plural}{scope}.']
        for sample in sorted(found, key=str.casefold):
            items = [f'{label} ({source})' + (f' at {path}' if show_paths else '') for source, label, path in found[sample]]
            lines.append(sample + ' — ' + ', '.join(items))
    else:
        scope_text = f'{checked} saved HybAs run' + ('s' if checked != 1 else '')
        if not visibility and not status:
            scope_text += f' and {checked_folders} registered sample folder' + ('s' if checked_folders != 1 else '')
        lines = [f'I found no matching HybAs {plural} in the locations I could check. I checked {scope_text}.']
    if unresolved:
        n = len(unresolved)
        lines.append(f'I couldn’t fully check {n} location' + ('s.' if n != 1 else '.'))
    return {'text': '\n'.join(lines), 'context': ctx}
