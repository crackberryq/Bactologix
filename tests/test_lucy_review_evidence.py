from bactologix.lucy_review_evidence import settings_evidence


def test_mixed_input_reviews_preserve_ownership_of_each_value():
    def draft(sample, rows):
        return {'action': 'save_assembly_draft', 'args': {'sample_id': sample}, 'settings': rows}

    row = {'name': 'racon_rounds', 'source': 'installed default', 'after': 2, 'active': True, 'available': True}
    pending = [
        draft('sample-a', [row, {**row, 'name': 'run_multiqc', 'after': 'auto'}]),
        draft('sample-b', [{**row, 'active': False, 'reason': 'This stage needs Nanopore reads.'}]),
        draft('sample-c', [{**row, 'source': 'user override', 'after': 1}]),
        {'action': 'check_resources', 'args': {}},
    ]
    evidence = settings_evidence(pending)
    assert [entry['sample_id'] for entry in evidence] == ['sample-a', 'sample-b', 'sample-c']
    assert evidence[0]['settings'] == {
        'racon_rounds': {'value': 2, 'source': 'installed default', 'applicable': True}}
    assert evidence[1]['settings']['racon_rounds'] == {
        'source': 'installed default', 'applicable': False, 'reason': 'This stage needs Nanopore reads.'}
    assert evidence[2]['settings']['racon_rounds']['source'] == 'user override'
    assert 'run_multiqc' in settings_evidence(pending, 'MultiQC')[0]['settings']
