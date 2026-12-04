from concurrent.futures import ThreadPoolExecutor
import copy
import json

import pytest

from bactologix import basis_item_reviews as reviews
from bactologix.store import Store


def manifest(*rows):
    return {'schema': 'basis-reference-catalog-spec-v1', 'name': 'Reading list', 'version': '2026', 'records': list(rows)}


def source(ref, **fields):
    return {'id': ref, 'kind': 'reference', 'status': 'pending', 'citation': ref + ', example edition', **fields}


def observe(store, key, person='A. Reader', part='', notes='Reviewed source tables'):
    return reviews.record_review(store, key, part=part, reviewer=person, recorded_by='Project assistant',
                                 reviewed_on='2026-11-28', notes=notes)


def keyed(store):
    return {row['id']: row for row in reviews.page(store)['items']}


def test_import_citations_before_review_and_keep_native_approval_independent(tmp_path):
    s = Store(tmp_path / 'team')
    doc = manifest(source('paper-1', source='https://doi.org/10.1234/example', notes='Retrieved on Monday'),
                   source('file-2', status='approved', sha256='f' * 64, reviewer='Catalog curator',
                          path='/not/here', citation='/home/local/private.pdf', source='D:\\private\\file-2'))
    assert reviews.collect(s, doc) == {'added_items': 2, 'added_reviews': 0}
    doc['version'] = 'Next release'
    doc['records'][0]['notes'] = 'Retrieved on Tuesday'
    doc['records'][1]['path'] = '/different/root'
    assert reviews.merge(s, doc) == {'added_items': 0, 'added_reviews': 0}
    rows = keyed(s)
    assert all(row['review_status'] == 'Unreviewed' for row in rows.values())
    assert rows['file-2']['source'] == rows['file-2']['citation'] == ''
    exported = json.dumps(reviews.exchange(s))
    assert '/private' not in exported and '/not/here' not in exported and 'Catalog curator' not in exported
    assert reviews.merge(Store(tmp_path / 'other'), json.loads(exported)) == {'added_items': 2, 'added_reviews': 0}


def test_part_exchange_affects_only_named_part_and_exact_revision(tmp_path):
    local, colleague = Store(tmp_path / 'local'), Store(tmp_path / 'colleague')
    doc = manifest(source('paper-a', sha256='a' * 64), source('paper-b'))
    reviews.collect(local, doc)
    reviews.merge(colleague, reviews.exchange(local))
    a = keyed(local)['paper-a']['key']
    observe(colleague, a, person='R. Colleague', part='Table 1', notes='Discrepancy in row two')
    observe(colleague, a, person='R. Colleague', part='Appendix', notes='Checked separately')
    assert reviews.get_item(colleague, a)['review_status'] == 'Partially reviewed'
    returned = reviews.exchange(colleague, key=a, part='Table 1')
    assert [(entry['id'], [r['part'] for r in entry['reviews']]) for entry in returned['items']] == [('paper-a', ['Table 1'])]
    assert reviews.merge(local, returned) == {'added_items': 0, 'added_reviews': 1}
    assert reviews.merge(local, returned) == {'added_items': 0, 'added_reviews': 0}
    rows = keyed(local)
    assert rows['paper-b']['review_status'] == 'Unreviewed'
    record = rows['paper-a']['reviews'][0]
    assert (record['reviewer'], record['recorded_by'], record['notes']) == (
        'R. Colleague', 'Project assistant', 'Discrepancy in row two')
    assert rows['paper-a']['review_status'] == 'Partially reviewed'
    observe(local, a, part='Table 1', notes='Confirmed original value')
    assert len(reviews.get_item(local, a)['reviews']) == 2
    observe(local, a, part='', notes='Checked entire item independently')
    assert reviews.get_item(local, a)['review_status'] == 'Reviewed'
    doc['records'][0]['sha256'] = 'b' * 64
    doc['records'][0]['source_version'] = 'v2'
    reviews.collect(local, doc)
    assert reviews.page(local, query='v2')['items'][0]['review_status'] == 'Unreviewed'
    assert reviews.get_item(local, a)['review_status'] == 'Reviewed'
    with pytest.raises(ValueError, match='No review'):
        reviews.exchange(local, a, 'Table 2')
    with pytest.raises(ValueError, match='Select an item'):
        reviews.exchange(local, part='Appendix')


def test_invalid_or_mismatched_exchange_rolls_back_and_rejects_blank_attribution(tmp_path):
    s, receiver = Store(tmp_path / 's'), Store(tmp_path / 'receiver')
    doc = manifest(source('a'), source('b'))
    reviews.collect(s, doc)
    a = keyed(s)['a']['key']
    with pytest.raises(ValueError, match='recorded by'):
        reviews.record_review(s, a, reviewer='R.', recorded_by=' ', reviewed_on='2026-01-03')
    with pytest.raises(ValueError, match='YYYY-MM-DD'):
        reviews.record_review(s, a, reviewer='R.', recorded_by='R.', reviewed_on='2026-16-03')
    observe(s, a, part='Appendix')
    exchange = reviews.exchange(s)
    [reviewed] = [item for item in exchange['items'] if item['reviews']]
    damaged = copy.deepcopy(exchange)
    wrong_item = next(i for i in damaged['items'] if not i['reviews'])
    wrong_item['reviews'] = reviewed['reviews']
    with pytest.raises(ValueError, match='attribution'):
        reviews.merge(receiver, damaged)
    damaged = copy.deepcopy(exchange)
    damaged['items'][-1]['citation'] += ' revised'
    with pytest.raises(ValueError, match='fingerprint'):
        reviews.merge(receiver, damaged)
    assert reviews.page(receiver)['total'] == 0
    assert reviews.merge(receiver, exchange) == {'added_items': 2, 'added_reviews': 1}
    with pytest.raises(ValueError, match='specific item'):
        observe(receiver, '')
    with pytest.raises(ValueError, match='unavailable'):
        observe(receiver, '1' * 64)


def test_search_pagination_and_unidentified_entries(tmp_path):
    s = Store(tmp_path / 'test')
    records = [source('item-' + str(i)) for i in range(36)]
    records.append({'id': 'pending', 'kind': 'reference', 'status': 'pending', 'notes': 'Under consideration'})
    doc = manifest(*records)
    reviews.collect(s, doc)
    first = reviews.page(s, query='example', limit=25)
    second = reviews.page(s, query='EXAMPLE', limit=25, offset=25)
    assert first['total'] == second['total'] == 36
    assert len(second['items']) == 11
    assert not ({r['key'] for r in first['items']} & {r['key'] for r in second['items']})
    pending = reviews.page(s, query='pending')['items'][0]
    with pytest.raises(ValueError, match='citation'):
        observe(s, pending['key'])
    with pytest.raises(ValueError):
        reviews.page(s, limit=-1)
    assert reviews.page(s, query='%')['total'] == 0


def test_concurrent_review_imports_preserve_both_attestations(tmp_path):
    s = Store(tmp_path / 'workspace')
    docs = [manifest(source('one')) for _ in range(4)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        counts = list(pool.map(lambda doc: reviews.collect(s, doc), docs))
    assert sum(c['added_items'] for c in counts) == 1
    key = keyed(s)['one']['key']
    with ThreadPoolExecutor(max_workers=4) as pool:
        counts = list(pool.map(lambda who: observe(s, key, who, part='Figure'), ['Alice', 'Ben', 'Alice', 'Ben']))
    assert sum(c['added_reviews'] for c in counts) == 2
    assert {r['reviewer'] for r in reviews.get_item(s, key)['reviews']} == {'Alice', 'Ben'}
