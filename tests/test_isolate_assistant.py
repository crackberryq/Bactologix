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
