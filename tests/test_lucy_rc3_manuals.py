import json

from bactologix import lucy_manuals as manuals


def test_multitopic_typo_retrieval_preserves_distinct_grounded_passages_within_budget():
    query = 'How about NEDAka olipoolish and aware and what do we do with the swap?'
    topics, refs = manuals.advice_sources(None, query, context={'tool': 'hybas'}, byte_budget=2400)
    assert topics == ['medaka', 'polypolish', 'aware', 'swap']
    assert len(refs) == 4
    assert len(json.dumps(refs, ensure_ascii=False, separators=(',', ':')).encode()) <= 2400
    for topic, ref in zip(topics, refs):
        assert ref['topics'] == [topic]
        assert topic in ref['title'].casefold()
        original = next(row for row in manuals._packaged()
                        if row['line'] == ref['line'] and row['path'] == ref['path'])
        assert ref['excerpt'].rstrip('…') in original['text']
        assert len(ref['excerpt']) > 80
    assert 'calculate' in refs[3]['excerpt'].lower()
    assert 'kraken' in refs[3]['excerpt'].lower()
    # A saved conversational referent may not yet have a pipeline ID.
    _, unscoped = manuals.advice_sources(None, query, byte_budget=2400)
    aware = next(ref for ref in unscoped if 'aware' in ref['topics'])
    assert 'AWARE' in aware['title'] and 'AWARE' in aware['excerpt']
    assert 'stage-aware' not in aware['title'].casefold()


def test_general_polishing_advice_uses_pipeline_specific_documentation():
    query = 'I wanna run assmbkly for both whats the best polish strategy for each'
    topics, refs = manuals.advice_sources(None, query, context={'pipeline': 'hybas'})
    assert 'polish' in topics
    ref = next(row for row in refs if 'polish' in row['topics'])
    assert {'racon', 'medaka', 'polypolish'} <= manuals._words(ref['excerpt'])
    assert 'starting choice' in ref['excerpt']
    assert ref['path'] == 'docs/lucy-scientific-rationale.md'


def test_no_cross_release_substitutes_or_fuzzy_guesses_for_unknown_terms():
    topics, refs = manuals.advice_sources(None, 'HybAs 99 Medaka and Polypolish?')
    assert topics == ['medaka', 'polypolish'] and refs == []
    assert manuals.topics_for('zyxqfrxv and qdksnpp') == []
    assert manuals.advice_sources(None, 'Medaka', byte_budget=4) == (['medaka'], [])
