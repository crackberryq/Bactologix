from bactologix import isolate_assistant as assistant
from bactologix.store import Store


def test_scan_match_and_open(tmp_path, monkeypatch):
    store = Store(tmp_path / 'store')
    root = tmp_path / 'inputs'
    names = ['isolate008QC', 'isolate008TB', 'isolate013TB']
    for name in names:
        (root / name).mkdir(parents=True)
    params = {'root': str(root)}
    assert assistant.handle(store, 'assistant_scan', params)['assistant_list']['names'] == names
    def match(q, **kw):
        return assistant.handle(store, 'assistant_match', dict(params, question=q, **kw))['assistant_list']['matches']
    assert match('use number 8') == names[:2]
    assert match('use number 18') == []
    def suggest(candidates, question):
        assert candidates == names[:2]
        return [names[0]]
    monkeypatch.setattr(assistant, 'ask_model', suggest)
    assert match('the QC one', previous=names[:2]) == [names[0]]
    row = assistant.handle(store, 'assistant_open_draft', dict(params, name=names[0], mode='illumina_only'))
    assert row['assistant_selected'] == names[0]
    assert store.get('samples', names[0])['path'] == str(root / names[0])
    assert not store.all('runs')


def test_saved_output_selection_preserves_versions(monkeypatch):
    def row(key, sample, description):
        return dict(id=key, sample=sample, description=description, label=description)
    rows = [row('a','isolate008TB','AWARE+ auto · Medaka'),
            row('b','isolate008TB','AWARE on (legacy) · Racon'),
            row('c','isolate008TB','AWARE off · Racon'),
            row('d','isolate018TB','AWARE+ split · Medaka'),
            row('e','isolate008TB','AWARE setting unrecorded')]
    assert assistant.saved_matches(rows, 'Use the AWARE assembly for isolate 8') == ['a','b']
    assert assistant.saved_matches(rows, 'isolate008TB without AWARE') == ['c']
    assert assistant.saved_matches(rows, 'isolate 7') == []
    def suggest(labels, question, subject):
        assert len(labels) == 2
        return [s for s in labels if 'Medaka' in s]
    monkeypatch.setattr(assistant, 'ask_model', suggest)
    assert assistant.saved_matches(rows, 'isolate 8 with AWARE and Medaka') == ['a']
