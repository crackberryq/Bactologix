"""Inspect existing workspace results without running a workflow or reading sequence data."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from . import lucy_results as saved
from .runs import report_candidates


TOOLS = {'hybas': 'HybAs', 'basis': 'BaSIS', 'micpscope': 'GeneScope'}
KINDS = {'results': '', 'reports': 'report', 'assemblies': 'assembly'}
NAMES = {'results': ('result', 'results'), 'reports': ('report', 'reports'),
         'assemblies': ('final assembly', 'final assemblies')}
BASIS = (
    ('Safety report', 'safety/report.html', 'report'),
    ('BaSIS evidence', 'safety/evidence.json', 'data'),
)
FOLLOWUP = (
    ('Follow-up report', 'safety/deepsafe-report/report.html', 'report'),
    ('follow-up evidence', 'safety/deepsafe-report/evidence.json', 'data'),
)
GENESCOPE = (
    ('GeneScope report', 'micpscope/report.html', 'report'),
    ('GeneScope results', 'micpscope/results.json', 'data'),
)
DISPLAY_LIMIT = 80


def _products(store, tool, sid, run=None, followup_owners=None):
    if tool == 'hybas':
        if run is None:
            return saved.PRODUCTS
        extra = ()
        if sid == Path(sid).name and sid not in ('.', '..'):
            extra = tuple(('annotation ' + ext, f'annotation/{sid}.{ext}', 'data')
                          for ext in ('faa', 'gff', 'gbk', 'ffn', 'fna'))
        return saved.PRODUCTS + saved.RUN_PRODUCTS + extra
    if tool == 'micpscope':
        return GENESCOPE
    if run is None:
        return BASIS + FOLLOWUP
    # Follow-ups share an output directory with their parent. Native report
    # ownership determines which run may claim the corresponding evidence too.
    pages = report_candidates(store, run, followup_owners=followup_owners)
    candidates = [(name, rel, 'report') for name, rel in pages]
    page_paths = {rel for _, rel in pages}
    for report, evidence in (BASIS, FOLLOWUP):
        if report[1] in page_paths:
            candidates.append(evidence)
    return candidates


def _edition_path(store, row, path):
    job = row.get('producing_job')
    if isinstance(job, str) and job and job not in ('.', '..') and job == Path(job).name:
        base = store.home / 'report-refreshes' / job
        if path.is_relative_to(base / 'edition'):
            return 'editions/' + job + '/' + path.relative_to(base).as_posix()
    return None


def lookup(store, *, kind, sample=None, tool=None, run_id=None, show_paths=False, by_sample=False):
    """Return read-only inventory text for exact, previously resolved scope IDs."""
    category = KINDS[kind]
    if tool is not None and tool not in TOOLS:
        raise ValueError('Choose a supported pipeline.')
    tools = (tool,) if tool else tuple(TOOLS)
    if kind == 'assemblies':
        tools = tuple(t for t in tools if t == 'hybas')
    if run_id is None:
        runs = {r['id']: r for r in store.all('runs') if r.get('id')}
    else:
        run = store.get('runs', run_id)
        runs = {run_id: run} if run else {}
    directory, file = saved._inspect()
    archive_files = lru_cache(maxsize=8)(saved._archive_files)
    deliveries = None
    followup_owners = None
    entries, seen, products, incomplete = [], set(), set(), set()
    editions = defaultdict(list)
    checked_roots = set()
    checked_runs = checked_samples = 0

    def include(sid, pipeline, rid):
        return (sample is None or sample == sid) and (tool is None or tool == pipeline) and (run_id is None or run_id == rid)

    def record(source, name, path, member='', relative=None):
        identity = (source[0] if by_sample else None, path, member)
        if identity in seen:
            return
        seen.add(identity)
        # The same output can be present in its original folder and a delivery ZIP.
        if relative is not None:
            key = (source, relative)
            if key in products:
                return
            products.add(key)
        entries.append((source, name, path, member))

    def inspect_file(source, name, path, *, registered=False, relative=None):
        state = file(path)
        if state in {'available', 'too_large'}:
            record(source, name, path, relative=relative)
        elif state == 'unavailable' or registered and state == 'missing':
            incomplete.add(path)

    def inspect_root(source, root, candidates):
        if directory(root) != 'available':
            incomplete.add(root or source)
            return
        for name, rel, product in candidates:
            if not category or category == product:
                inspect_file(source, name, root / rel, relative=rel)

    def inspect_copy(source, path, candidates, prefix=''):
        names = archive_files(path)
        if names is None or not names and file(path) == 'missing':
            incomplete.add(path)
            return
        for label, rel, product in candidates:
            if (not category or category == product) and prefix + rel in names:
                record(source, label, path, prefix + rel, rel)

    reports = store.all('reports') if kind != 'assemblies' else []
    for row in reports:
        path = saved._path(row.get('path'))
        if not path or not row.get('refresh'):
            continue
        member = _edition_path(store, row, path)
        if member:
            editions[row.get('run')].append((row.get('name') or 'refreshed report', member, 'report', path))

    for rid, run in runs.items():
        sid = (run.get('sample') or {}).get('id')
        pipeline = run.get('tool')
        if not sid or pipeline not in tools or not include(sid, pipeline, rid):
            continue
        source = (sid, TOOLS[pipeline], rid)
        checked_runs += 1
        root = saved._path(run.get('output'))
        checked_roots.add((sid, pipeline, root))
        if pipeline == 'basis' and followup_owners is None:
            # Read ownership once when inspecting multiple BaSIS runs.
            with store.connect() as db:
                followup_owners = dict(db.execute(
                    "SELECT id, json_extract(body, '$') FROM items WHERE kind='followup_output_owner'"))
        candidates = _products(store, pipeline, sid, run, followup_owners)
        inspect_root(source, root, candidates)
        for name, member, _, path in editions[rid]:
            inspect_file(source, name, path, registered=True, relative=member)
        # A saved delivery remains associated with its run after another BaSIS
        # follow-up takes ownership of the shared live output directory.
        if pipeline == 'basis':
            candidates = FOLLOWUP if run.get('run_type') == 'followup' else (*candidates, *FOLLOWUP)
        packaged = (*candidates, *((name, member, product) for name, member, product, _ in editions[rid]))
        if deliveries is None:
            deliveries = saved._deliveries(store, run_id)
        for path, sequence in deliveries[rid]:
            inspect_copy(source, path, packaged, pipeline + '/' if sequence else '')

    for row in reports:
        rid = row.get('run')
        run = runs.get(rid, {})
        sid = (run.get('sample') or {}).get('id') or row.get('sample')
        pipeline = run.get('tool')
        if not include(sid, pipeline, rid) or run and row.get('refresh'):
            continue
        # Manual report registrations have no isolate binding. Their placeholder
        # can even coincide with the name of an actual sample.
        if by_sample and not (run.get('sample') or {}).get('id'):
            continue
        path = saved._path(row.get('path'))
        if not path or row.get('refresh') and not _edition_path(store, row, path):
            continue
        source = (sid or '', TOOLS.get(pipeline, ''), rid or 'registered report')
        inspect_file(source, row.get('name') or path.name, path, registered=True)

    if run_id is None:
        for row in store.all('samples'):
            sid = row.get('id')
            if not sid or sample is not None and sid != sample or not tools:
                continue
            root = saved._path(row.get('path'))
            checked_samples += 1
            if directory(root) != 'available':
                incomplete.add(root or ('sample folder', sid))
                continue
            for pipeline in tools:
                if (sid, pipeline, root) in checked_roots:
                    continue
                source = (sid, TOOLS[pipeline], 'registered folder')
                inspect_root(source, root, _products(store, pipeline, sid))
                if pipeline == 'hybas' and kind == 'results':
                    summary, unavailable = saved._legacy_summary(root, sid, file)
                    if summary:
                        record(source, *summary)
                    if unavailable:
                        incomplete.add(root / 'metadata/run_summary.json')
            paths, limited = saved._folder_copies(root, sid, directory, tools)
            if limited:
                incomplete.add(root / 'Bactologix Results')
            for path in paths:
                pipeline = path.name[len(sid) + 1:].split('-', 1)[0]
                rid = path.name[len(sid) + len(pipeline) + 2:].rsplit('-', 1)[0]
                original = runs.get(rid, {})
                known = original.get('tool') == pipeline and (original.get('sample') or {}).get('id') == sid
                source = (sid, TOOLS[pipeline], rid if known else 'registered copy ' + rid)
                inspect_copy(source, path, _products(store, pipeline, sid))

    if kind == 'reports' and not (sample or tool or run_id or by_sample):
        for smoke in store.all('smoke'):
            path = saved._path(smoke.get('report'))
            if path:
                inspect_file(('Software smoke test', '', smoke.get('id', '')), 'Live test report', path, registered=True)

    singular, plural = NAMES[kind]
    noun = singular if len(entries) == 1 else plural
    filters = ' · '.join(filter(None, (sample, TOOLS.get(tool), run_id)))
    scope = ' for ' + filters if filters else ''
    if entries:
        if by_sample:
            isolates = sorted({source[0] for source, *_ in entries}, key=str.casefold)
            subject = '1 isolate has' if len(isolates) == 1 else f'{len(isolates)} isolates have'
            lines = [f'{subject} saved {plural}{scope}.']
            if not show_paths:
                lines.extend(isolates[:DISPLAY_LIMIT])
                if len(isolates) > DISPLAY_LIMIT:
                    lines.append(f'Showing the first {DISPLAY_LIMIT} isolates.')
        else:
            lines = [f'I found {len(entries)} saved {noun}{scope}.']
    if entries and (not by_sample or show_paths):
        ordered = sorted(entries, key=lambda e: (tuple(t.casefold() for t in e[0]), e[1].casefold(), str(e[2]), e[3]))
        groups = defaultdict(list)
        for source, name, path, member in ordered[:DISPLAY_LIMIT]:
            detail = name + (' (results ZIP)' if member else '')
            if show_paths:
                detail += f' · {path}' + (f' [{member}]' if member else '')
            groups[source].append(detail)
        for source, details in groups.items():
            lines.append(' · '.join(filter(None, source)) + ' — ' + ', '.join(details))
        if len(ordered) > DISPLAY_LIMIT:
            lines.append(f'Showing the first {DISPLAY_LIMIT}. Ask for a single isolate or pipeline to narrow the list.')
    if not entries:
        missing = f'isolates with saved {plural}' if by_sample else f'saved {noun}'
        lines = [f'I found no {missing}{scope} in the locations I could check.']
        if checked_runs or checked_samples:
            lines.append(f'I checked {checked_runs} saved run' + ('s' if checked_runs != 1 else '') +
                         f' and {checked_samples} registered sample folder' + ('s.' if checked_samples != 1 else '.'))
    if incomplete:
        lines.append(f'I couldn’t fully check {len(incomplete)} location' + ('s.' if len(incomplete) != 1 else '.'))
    return '\n'.join(lines)
