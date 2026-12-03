"""Concise, cited overviews of the per-sample assembly summary exported in MultiQC."""
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
import re


# Each unit comes from the corresponding exported field; never infer it from the value.
MEASUREMENTS = {
    'assembly_bp': ('an assembly length of {}', ' bp'),
    'assembly_contig_count_fasta': ('{} contigs', ''),
    'quast_n50': ('an N50 of {}', ' bp'),
    'quast_gc_percent': ('GC content of {}', '%'),
    'busco_complete_percent': ('BUSCO completeness of {}', '%'),
}
NUMBER = re.compile(r'(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?')
MAX_SUMMARY_ROWS = 4


def _phrase(key, raw):
    phrase, unit = MEASUREMENTS[key]
    number = raw.strip()
    if unit:
        number = number.removesuffix(unit.strip()).strip()
    if len(number) > 40 or not NUMBER.fullmatch(number):
        return None
    value = Decimal(number.replace(',', ''))
    if (unit == '%' and value > 100) or (unit != '%' and value != int(value)):
        return None
    formatted = format(value, ',f')
    if '.' in formatted:
        formatted = formatted.rstrip('0').rstrip('.')
    if key == 'assembly_contig_count_fasta' and value == 1:
        return '1 contig'
    return phrase.format(formatted + unit)


def _join(facts):
    if len(facts) == 1:
        return facts[0]
    return ', '.join(facts[:-1]) + ' and ' + facts[-1]


def measurement_summary(doc):
    """Return answer lines with excerpts from the same indexed row as each fact.

    The caller has established that the question asks for an unqualified overview.
    A row may span several evidence IDs. Keep each answer's values with their
    own passage and never combine different samples or different source rows.
    """
    rows = defaultdict(list)
    unavailable = {}
    for passage in doc.passages:
        if not passage.sample or not passage.columns:
            continue
        facts = []
        cited = []
        for label, raw in passage.columns:
            key = label.strip().casefold()
            if key not in MEASUREMENTS:
                continue
            fact = _phrase(key, raw)
            cited.append((label, raw))
            if fact:
                facts.append(fact)
        row_id = (passage.group, passage.sample)
        if cited:
            excerpt = ' · '.join(f'{label}: {raw}' for label, raw in cited)
            evidence = replace(passage, text=excerpt, columns=tuple(cited))
            if facts:
                sentence = f'For {passage.sample}, the report lists {_join(facts)}.'
                rows[row_id].append((sentence, evidence))
            elif row_id not in unavailable:
                unavailable[row_id] = (f'The summary row for {passage.sample} has no readable numeric measurements.', evidence)
    for row_id, line in unavailable.items():
        if not rows[row_id]:
            rows[row_id].append(line)
    answer = []
    for index, lines in enumerate(rows.values()):
        if index == MAX_SUMMARY_ROWS:
            break
        answer.extend(lines)
    if len(rows) > MAX_SUMMARY_ROWS:
        first, evidence = answer[0]
        answer[0] = (f'Showing {MAX_SUMMARY_ROWS} of {len(rows)} sample rows. ' + first, evidence)
    return answer
