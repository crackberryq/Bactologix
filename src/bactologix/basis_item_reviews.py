"""Portable, revision-specific review notes for individual BaSIS catalog entries."""
from __future__ import annotations

from datetime import date
import hashlib
import json
import re

from .storage_guard import mutation

EXCHANGE = 'bactologix-item-reviews-v1'
NATIVE_SCHEMAS = ('basis-reference-catalog-spec-v1', 'basis-reference-catalog-v1')
ITEMS = 'basis_review_items'
REVIEWS = 'basis_item_attestations'
FIELDS = ('id', 'kind', 'source', 'source_version', 'citation', 'license', 'sha256')
REVIEW_FIELDS = ('part', 'reviewer', 'recorded_by', 'reviewed_on', 'notes')
DIGEST = re.compile(r'[0-9a-f]{64}')
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,100}')


def _fingerprint(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def _text(value, field, *, required=False, limit=12000):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'Invalid or oversized {field}.')
    value = value.strip()
    if required and not value:
        raise ValueError(f'Enter {field}.')
    return value


def _key(value):
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise ValueError('Select a specific item revision.')
    return value


def _item(row):
    if not isinstance(row, dict):
        raise ValueError('Each catalog entry must be an object.')
    item = {field: _text(row.get(field, ''), field) for field in FIELDS}
    if not IDENTIFIER.fullmatch(item['id']) or item['kind'] not in ('reference', 'placement_registry'):
        raise ValueError('Each item needs a valid reference ID and kind.')
    if item['sha256'] and not DIGEST.fullmatch(item['sha256']):
        raise ValueError(f"Invalid file checksum for {item['id']}.")
    # A native specification can contain machine-specific paths. They are never read,
    # and path-only citations or sources should not appear in portable review metadata.
    for name in ('source', 'citation'):
        value = item[name]
        if re.match(r'(?i)^(?:file:|[/\\]|[a-z]:[/\\]|~[/\\]|\.\.?[/\\])', value):
            item[name] = ''
    return dict(item, key=_fingerprint(item))


def _review(key, values):
    if not isinstance(values, dict):
        raise ValueError('Each review must be an object.')
    result = {name: _text(values.get(name, ''), name.replace('_', ' '),
                          required=name in {'reviewer', 'recorded_by', 'reviewed_on'},
                          limit=5000 if name == 'notes' else 500) for name in REVIEW_FIELDS}
    try:
        reviewed = date.fromisoformat(result['reviewed_on'])
    except ValueError as exc:
        raise ValueError('Use a review date in YYYY-MM-DD format.') from exc
    if reviewed.isoformat() != result['reviewed_on']:
        raise ValueError('Use a review date in YYYY-MM-DD format.')
    return dict(result, review_id=_fingerprint([key, result]))


def _put(db, table, key, value):
    return db.execute('INSERT OR IGNORE INTO items(kind,id,body) VALUES(?,?,?)',
                      (table, key, json.dumps(value, ensure_ascii=False))).rowcount


def _write(store, entries):
    added_items = added_reviews = 0
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for item, reviews in entries:
            key = item['key']
            added_items += _put(db, ITEMS, key, item)
            for entry in reviews:
                added_reviews += _put(db, REVIEWS, key + ':' + entry['review_id'], entry)
    return dict(added_items=added_items, added_reviews=added_reviews)


@mutation
def collect(store, document):
    """Collect citation and resource metadata. Native inclusion is independent of peer review."""
    if not isinstance(document, dict) or document.get('schema') not in NATIVE_SCHEMAS:
        raise ValueError('Choose a BaSIS catalog manifest or specification.')
    records = document.get('records')
    if not isinstance(records, list) or not records:
        raise ValueError('Choose a catalog containing records.')
    return _write(store, [(_item(row), []) for row in records])


def merge(store, document):
    """Merge a peer exchange or collect a native manifest without trusting supplied review statuses."""
    if isinstance(document, dict) and document.get('schema') in NATIVE_SCHEMAS:
        return collect(store, document)
    return _merge_exchange(store, document)


@mutation
def _merge_exchange(store, document):
    if (not isinstance(document, dict) or document.get('schema') != EXCHANGE or
            set(document) != {'schema', 'items'} or not isinstance(document['items'], list)):
        raise ValueError('Choose an exported Bactologix item review file.')
    entries = []
    for row in document['items']:
        if not isinstance(row, dict) or set(row) != {*FIELDS, 'key', 'reviews'} or not isinstance(row['reviews'], list):
            raise ValueError('The exchange contains an invalid item.')
        item = _item(row)
        if item['key'] != row['key']:
            raise ValueError('The exchanged item revision does not match its fingerprint.')
        if row['reviews']:
            _require_identity(item)
        reviews = []
        for data in row['reviews']:
            if not isinstance(data, dict) or set(data) != {*REVIEW_FIELDS, 'review_id'}:
                raise ValueError('The exchange contains an invalid review.')
            review = _review(item['key'], data)
            if review['review_id'] != data['review_id']:
                raise ValueError('The review does not match this item revision, scope, or attribution.')
            reviews.append(review)
        entries.append((item, reviews))
    return _write(store, entries)


def _load(db, key):
    row = db.execute('SELECT body FROM items WHERE kind=? AND id=?', (ITEMS, _key(key))).fetchone()
    if not row:
        raise ValueError('This item revision is unavailable in the working catalog.')
    return json.loads(row['body'])


def _reviews(db, key):
    # IDs use the item SHA followed by a colon and the review SHA. This range
    # uses the workspace primary key and excludes reviews for all other items.
    rows = db.execute('SELECT body FROM items WHERE kind=? AND id>=? AND id<? ORDER BY rowid',
                      (REVIEWS, key + ':', key + ';'))
    return [json.loads(row['body']) for row in rows]


def _with_reviews(db, item):
    rows = _reviews(db, item['key'])
    status = 'Unreviewed'
    if rows:
        status = 'Reviewed' if any(not row['part'] for row in rows) else 'Partially reviewed'
    return dict(item, reviews=rows, review_status=status)


def get_item(store, key):
    with store.connect() as db:
        db.execute('BEGIN')
        return _with_reviews(db, _load(db, key))


def page(store, offset=0, limit=25, query=''):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Use a nonnegative offset and a page size from 1 to 100.')
    query = _text(query, 'search text', limit=400)
    criteria = 'kind=?'
    args = [ITEMS]
    if query:
        criteria += """ AND instr(lower(json_extract(body, '$.id') || ' ' || json_extract(body, '$.source') ||
                        ' ' || json_extract(body, '$.source_version') || ' ' || json_extract(body, '$.citation') ||
                        ' ' || json_extract(body, '$.sha256')), lower(?)) > 0"""
        args.append(query)
    with store.connect() as db:
        db.execute('BEGIN')
        total = db.execute('SELECT count(*) FROM items WHERE ' + criteria, args).fetchone()[0]
        rows = db.execute('SELECT body FROM items WHERE ' + criteria + ' ORDER BY rowid DESC LIMIT ? OFFSET ?',
                          [*args, limit, offset])
        items = [_with_reviews(db, json.loads(row['body'])) for row in rows]
    return dict(total=total, offset=offset, limit=limit, items=items)


def _require_identity(item):
    if not any(item[name] for name in ('source', 'citation', 'sha256')):
        raise ValueError('This entry needs a source, citation, or resource checksum before it can be reviewed.')


@mutation
def record_review(store, key, *, reviewer, reviewed_on, recorded_by, part='', notes=''):
    key = _key(key)
    review = _review(key, dict(part=part, reviewer=reviewer, reviewed_on=reviewed_on,
                               recorded_by=recorded_by, notes=notes))
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        _require_identity(_load(db, key))
        count = _put(db, REVIEWS, key + ':' + review['review_id'], review)
    return dict(added_items=0, added_reviews=count)


def exchange(store, key=None, part=None):
    """With a selected part, include only observations for that exact part on this revision."""
    if part is not None:
        if key is None:
            raise ValueError('Select an item revision to share its part reviews.')
        part = _text(part, 'part', limit=500)
    with store.connect() as db:
        db.execute('BEGIN')
        if key is not None:
            item = _load(db, key)
            item['reviews'] = [row for row in _reviews(db, key) if part is None or row['part'] == part]
            if part is not None and not item['reviews']:
                raise ValueError('No review was recorded for this exact part.')
            items = [item]
        else:
            items = {row['id']: dict(json.loads(row['body']), reviews=[]) for row in
                     db.execute('SELECT id,body FROM items WHERE kind=? ORDER BY id', (ITEMS,))}
            for row in db.execute('SELECT id,body FROM items WHERE kind=? ORDER BY rowid', (REVIEWS,)):
                key = row['id'].partition(':')[0]
                items[key]['reviews'].append(json.loads(row['body']))
            items = list(items.values())
    return dict(schema=EXCHANGE, items=items)
