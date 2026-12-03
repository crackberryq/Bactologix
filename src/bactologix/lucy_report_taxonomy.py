"""Answer taxonomic questions from explicitly labelled observations in a saved report."""
from collections import defaultdict
from dataclasses import replace
import re


TAXON = re.compile(r'\b(?:kraken2?|krasken|krakken|taxa|taxon|taxonomy|taxonomic|taxid|species|organisms?)\b', re.I)
DOMINANCE = re.compile(r'\b(?:species|mostly|top|dominant|prevalent|abundant|majority)\b', re.I)
OTHER = re.compile(r'\b(?:version|installed|runtime|assemble|software|citation)\b', re.I)
COHORT = re.compile(r'percentage of reads that were the top (?:\w+) (?:over|across) all samples', re.I)
PLATFORM_ROWS = {'illumina', 'nanopore', 'ont', 'pacbio'}
# Quote a complete reported observation when a simple report uses prose instead of a table.
NARRATIVE = re.compile(
    r'(?:kraken2? (?:classified|assigned) [\d.]+% of (?:the )?reads (?:as|to) [\w ()-]+'
    r'|(?:kraken2? (?:reported|identified) |the (?:reported )?)(?:top|dominant|most abundant) '
    r'(?:species|taxon) (?:as|was|is) [\w ()-]+)[.]?', re.I)
RUNNER_UP = re.compile(r'runner[ _-]*up|\bsecond\b', re.I)
FIELDS = {
    'selected target name': 'name', 'selected target taxid': 'taxid',
    'selected target rank': 'rank', 'selected target source': 'source', 'selected target': 'name',
    'selected target percent': 'support', 'target support percent': 'support',
    'illumina selected target percent': 'illumina_support', 'ont selected target percent': 'ont_support',
    'pacbio selected target percent': 'pacbio_support', 'decision confidence': 'confidence',
    'runner up': 'runner_up', 'runner up name': 'runner_up', 'runner up percent': 'runner_up_percent',
    'top species': 'top', 'dominant species': 'top', 'most abundant species': 'top',
    'top taxon': 'top', 'dominant taxon': 'top', 'top species percent': 'top_percent',
    'platform': 'platform', 'kraken decision': 'decision',
}
TARGET_PANEL = {'name': 'name', 'taxid': 'taxid', 'rank': 'rank', 'selection source': 'source'}


def _normal(text):
    return ' '.join(re.findall(r'[^\W_]+', text.casefold()))


def _usable(value):
    return _normal(value) not in ('', 'not recorded', 'unknown', 'na', 'n a', 'none', 'not used', 'not available')


def _name(value):
    name = _normal(value)
    return (_usable(value) and not name.startswith(('manual target', 'manual override'))
            and name not in ('automatic target', 'unclassified', 'unassigned') and any(c.isalpha() for c in name))


def _percent(value):
    if re.fullmatch(r'\d+(?:\.\d+)?\s*%?', value):
        number = value.rstrip('%').strip()
        if 0 <= float(number) <= 100:
            return number + '%'
    return ''


def _legend(passage):
    """A MultiQC settings row defines a column across all samples."""
    cols = {_normal(k): v for k, v in passage.columns}
    if _normal(cols.get('group', '')) != 'kraken' or 'description' not in cols or 'column' not in cols:
        return None
    return cols


def _fields(passage):
    columns = passage.columns
    if not columns:
        # Some report writers use a single labelled line in place of a table.
        label = re.fullmatch(r'([^:]{1,80}):\s*(.{1,300})', passage.text)
        columns = (label.groups(),) if label else ()
    target_panel = 'selected target' in _normal(passage.heading)
    for key, value in columns:
        normal = _normal(key)
        kind = FIELDS.get(normal) or FIELDS.get(normal.removeprefix('kraken '))
        if not kind and target_panel:
            kind = TARGET_PANEL.get(normal)
        if kind and _usable(value):
            yield kind, value, key


def _extract(doc, question, sample):
    named_samples = {p.sample for p in doc.passages if p.sample}
    known = named_samples | ({sample} if sample else set())
    requested = {name for name in known
                 if re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', question, re.I)}
    # Explicit identifiers take precedence over an attachment's default sample.
    identifiers = re.findall(r'\b(sample|isolate)([-_\w]+|\s+\d+[\w-]*|\s+[a-z]\b)', question, re.I)
    for prefix, suffix in identifiers:
        if suffix.casefold() in ('s', 'd'):
            continue
        label = (prefix + suffix).casefold()
        aliases = {label, prefix.casefold() + suffix.strip().casefold()}
        if suffix[0].isspace():
            aliases.add(suffix.strip().casefold())
        matches = {name for name in known if name.casefold() in aliases}
        if known and not matches:
            return None
        requested.update(matches)
    explicit_for = re.findall(r'\bfor\s+(?:sample\s+|isolate\s+)?([\w.-]+)', question, re.I)
    if known and not requested and any(re.search(r'[-_0-9]', v) for v in explicit_for):
        return None
    scope = requested
    if not scope and sample and named_samples:
        scope = {sample} | {s for s in named_samples if s.casefold() in PLATFORM_ROWS}
    groups = defaultdict(dict)
    legends = []
    skipped = []
    narratives = []
    shares = []
    # The column label and ID occur in General Statistics and its separate settings table.
    definitions = defaultdict(list)
    for p in doc.passages:
        definition = _legend(p)
        if definition:
            legends.append(p)
            if (_normal(definition.get('id', '')) == 'kraken pct top one' and
                    COHORT.search(definition['description']) and _name(definition['column'])):
                for key in {_normal(definition['column']), 'kraken pct top one'}:
                    definitions[key].append((definition['column'], p))
    legend_ids = {p.id for p in legends}
    for p in doc.passages:
        if p.id in legend_ids or (p.sample and scope and p.sample not in scope):
            continue
        if not p.sample and (len(scope) > 1 or (requested and requested != {sample} and len(named_samples) > 1)):
            continue
        if not p.columns and NARRATIVE.fullmatch(p.text) and (p.sample or len(named_samples) <= 1):
            narratives.append(p)
        if re.search(r'\bkraken (?:was )?(?:skipped|disabled)\b', p.text, re.I):
            skipped.append(p)
        for kind, value, key in _fields(p):
            group = groups[(p.sample, p.group or p.heading)]
            group.setdefault(kind, (value, p, key))
        if p.sample:
            for index, (key, value) in enumerate(p.columns):
                share = _percent(value)
                if not share:
                    continue
                # MultiQC links a displayed taxon label to a stable ID and hover
                # definition even if its column settings dialog is not indexed.
                headers = [(anchor, title) for i, anchor, title in p.headers if i == index]
                if any(anchor == 'kraken-pct_top_one' and title.casefold().startswith('kraken:') and COHORT.search(title)
                       for anchor, title in headers):
                    shares.append((p.sample, key, share, p, index, None))
                    continue
                # A taxon name alone is not a unique column ID across a report.
                # In older exports the only visible join is the General Statistics heading plus its column legend.
                if headers or ('general statistics' not in _normal(p.heading) and _normal(key) != 'kraken pct top one'):
                    continue
                defs = definitions.get(_normal(key))
                if defs and len({label for label, _ in defs}) == 1:
                    label, legend = defs[0]
                    shares.append((p.sample, label, share, p, index, legend))
    return groups, shares, legends, skipped, narratives


def _observations(fields, question):
    """Return each claim together with the specific cells that support it."""
    def get(key):
        return fields[key][0] if key in fields else ''

    def claim(text, *keys):
        return text, [(fields[k][1], fields[k][2]) for k in keys if k in fields]

    claims = []
    top, name, taxid, source = (get(k) for k in ('top', 'name', 'taxid', 'source'))
    manual = 'manual' in _normal(source).split() or _normal(name).startswith('manual target')
    if _name(top):
        share = _percent(get('top_percent'))
        claims.append(claim('The reported top taxon is ' + top + (f' ({share}).' if share else '.'), 'top', 'top_percent'))
    if _name(name) or taxid:
        identity = name if _name(name) else ''
        if taxid:
            identity += f' (TaxID {taxid})' if identity else 'TaxID ' + taxid
        label = 'The manually selected target is ' if manual else 'The selected target is '
        note = ' The report gives no taxon name for this manual target.' if manual and not _name(name) else ''
        claims.append(claim(label + identity + '.' + note, 'name', 'taxid', 'source'))
    elif manual:
        claims.append(claim('The report records a manual target without a taxon name.', 'name', 'source'))
    for key, label in [('illumina_support', 'Illumina target support'), ('ont_support', 'ONT target support'),
                       ('pacbio_support', 'PacBio target support'), ('support', 'Target support')]:
        share = _percent(get(key))
        if share:
            platform = get('platform') if key == 'support' else ''
            label = platform + ' target support' if platform else label
            claims.append(claim(f'{label} is {share}.', key, 'platform'))
    if get('decision'):
        claims.append(claim('The recorded Kraken decision is ' + get('decision') + '.', 'decision'))
    if get('confidence') and 'confidence' in question.casefold():
        claims.append(claim('Reported decision confidence is ' + get('confidence') + '.', 'confidence'))
    if get('rank') and 'rank' in question.casefold():
        claims.append(claim('The selected target rank is ' + get('rank') + '.', 'rank'))
    if _name(get('runner_up')) and RUNNER_UP.search(question):
        share = _percent(get('runner_up_percent'))
        claims.append(claim('The runner-up is ' + get('runner_up') + (f' ({share}).' if share else '.'),
                            'runner_up', 'runner_up_percent'))
    return claims, bool(_name(top))


def _project(p, keys):
    """Quote only the labels and cells used to compose the answer."""
    columns = tuple((k, v) for i, (k, v) in enumerate(p.columns) if i in keys or k in keys)
    if not columns:
        return p
    excerpt = ' · '.join(f'{k}: {v}' for k, v in columns)
    for index, anchor, title in p.headers:
        if index in keys and anchor == 'kraken-pct_top_one':
            excerpt += ' · ' + title
    return replace(p, text=excerpt, columns=columns)


def answer(doc, question, sample=''):
    """Return a grounded answer, its cited rows, and a bounded diagnostics reason."""
    if not TAXON.search(question) or OTHER.search(question):
        return None
    evidence = _extract(doc, question, sample)
    if evidence is None:
        return 'I found no sample-specific result for the requested sample in this report.', [], 'sample_not_found'
    groups, shares, legends, skipped, narratives = evidence
    claims = []
    top_subjects = set()
    for (subject, _), fields in groups.items():
        observations, top = _observations(fields, question)
        if top:
            top_subjects.add(subject)
        for text, evidence in observations:
            claims.append((subject, text, evidence))
    for subject, taxon, share, p, key, legend in shares:
        evidence = [(p, key)]
        if legend:
            evidence.extend((legend, k) for k, _ in legend.columns if _normal(k) in ('column', 'description'))
        claims.append((subject, f'{share} of reads are assigned to {taxon}. '
                       'MultiQC selected this taxon for the column across all samples.', evidence))
    if claims:
        lines = []
        seen = set()
        cited = defaultdict(set)
        subjects = set()
        for subject, text, evidence in claims:
            if (subject, text) in seen:
                continue
            seen.add((subject, text))
            if len(lines) == 10:
                break
            subjects.add(subject)
            for p, key in evidence:
                cited[p].add(key)
            refs = ' '.join(f'[{ref}]' for ref in dict.fromkeys(p.id for p, _ in evidence))
            lines.append((f'{subject} — ' if subject else '') + text + ' ' + refs)
        if DOMINANCE.search(question) and not subjects.issubset(top_subjects):
            lines.append('The readable evidence does not establish a most abundant species for '
                         + ('every sample shown.' if len(subjects) > 1 else 'this sample.'))
        return '\n'.join(lines), [_project(p, keys) for p, keys in cited.items()], 'recorded_fields'
    if skipped:
        p = skipped[0]
        return f'{p.text} [{p.id}]', [p], 'classifier_skipped'
    if narratives:
        refs = narratives[:4]
        return '\n'.join(f'{p.text} [{p.id}]' for p in refs), refs, 'recorded_narrative'
    if legends:
        p = legends[0]
        return ('The report describes Kraken columns, but I found no sample-specific result that establishes '
                f'the top species. [{p.id}]'), [p], 'column_definitions_only'
    return 'I found no sample-specific result that answers this question in the readable report.', [], 'no_matching_measurement'
