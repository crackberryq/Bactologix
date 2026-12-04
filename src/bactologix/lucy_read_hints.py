"""Ground a model's read-only topic in the researcher's wording and selected records."""
import re

from .lucy_dialogue import _isolate_matches


REPORT_ROUTES = {'assembly_metrics', 'basis_amr_report', 'basis_pf2_report'}
RESOURCE_ROUTES = {'host_capacity', 'job_resource_usage'}
READ_WORDS = frozenset('''a an the our my its it is are was were has have had did give does get they that this these how what which much many
any me us you we i can could would do does did show tell give get find look up see read check want know
of in on at for by as to from with about and recorded saved selected last current previous report results result
assembly assembled genome isolate sample organism run draft measurements measure measured percentage percent
fraction proportion content amount value values numbers number come back say says show shows found consist consists
made make composed part output reads observed final right now here there again'''.split())
REPORT_WORDS = {
    'assembly_metrics': frozenset('''gc rich g c plus guanine cytosine bases nucleotides gcat cg n50 l50 length
        contig contigs count total largest longest quast completeness busco coverage ont nanopore statistics metrics'''.split()),
    'basis_amr_report': frozenset('''basis antibiotic antibiotics antimicrobial resistance resistant resistances drug drugs
        amr calls markers hits genes screens screen screening returned detected identifies identify findings called'''.split()),
    'basis_pf2_report': frozenset('''basis pf2 pathogenfinder pathogenfinder2 pathogen finder pathogenicity predictor
        prediction predictions model models score scores scoring mean scored give label uncertainty screen screening returned'''.split()),
}
CAPACITY_WORDS = READ_WORDS | frozenset('''capacity headroom breathing room spare left available free remaining
    workstation machine computer host system workspace box resources resource compute computational hardware
    cpu processor cores threads memory ram swap disk storage space horsepower load busy idle currently running
    using used use consuming consumption footprint job jobs process processes task tasks workload working
    memorywise usage utilization far still today got head have'''.split())


def report_target(store, message, context, snapshot, route):
    """Return only literal workspace identifiers, a numbered isolate, or an existing reference."""
    runs = store.all('runs')
    names = {r['id'] for r in store.all('samples')} | {
        r['sample']['id'] for r in runs if isinstance(r.get('sample', {}).get('id'), str)}
    explicit = set(re.findall(r'\brun-[a-z0-9_-]+\b', message, re.I))
    rest = re.sub(r'\brun-[a-z0-9_-]+\b', ' ', message, flags=re.I)
    named = []
    for name in sorted(names, key=len, reverse=True):
        pattern = r'(?<![\w.-])' + re.escape(name) + r'(?![\w.-])'
        rest, count = re.subn(pattern, ' ', rest, flags=re.I)
        if count:
            named.append(name)
    numbered = re.findall(r'\b(?:sample|isolate)\s*#?\s*(\d+)\b', rest, re.I)
    rest = re.sub(r'\b(?:sample|isolate)\s*#?\s*\d+\b', ' ', rest, flags=re.I)
    if len(explicit) > 1 or len(named) + len(numbered) > 1:
        return None
    if set(re.findall(r'[a-z0-9]+', rest.casefold())) - READ_WORDS - REPORT_WORDS[route]:
        return None
    if numbered:
        named = _isolate_matches(sorted(names), 'isolate ' + numbered[0], False)
        if not named:
            return None
        # Let the regular resolver produce its numbered shortlist.
        named = ['isolate ' + numbered[0]]
    if explicit or named:
        return ' '.join([*explicit, *named])
    rid = (snapshot or {}).get('run_id') or context.get('last_run')
    if rid:
        run = store.get('runs', rid)
        if run and run.get('tool') == ('hybas' if route == 'assembly_metrics' else 'basis'):
            return rid
        if run:
            return run.get('sample', {}).get('id')
        return None
    sid = context.get('sample')
    return sid if sid in names else None


def resource_scope(message):
    """Unknown qualifiers cannot silently switch a request to the host filesystem or all jobs."""
    without_ids = re.sub(r'\b(?:job|run)-[a-z0-9_-]+\b', ' ', message, flags=re.I)
    return not (set(re.findall(r'[a-z0-9]+', without_ids.casefold())) - CAPACITY_WORDS)
