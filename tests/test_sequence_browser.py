"""Browser acceptance for composing and revising pipeline sequences."""
import os
from pathlib import Path

import pytest

from bactologix.catalog import PIPELINES
from bactologix.runs import create_run, register_sample
from bactologix.ui_backend import dispatch, snapshot
from test_browser import assert_workspace_fits_viewport, render_component
from test_native import installation, sample, workspace

pytestmark = pytest.mark.skipif(os.environ.get('BACTOLOGIX_BROWSER_TESTS') != '1',
                                reason='Enable the browser acceptance job to run Chromium')


@pytest.fixture
def sequence_runs(workspace, installation, sample, tmp_path, monkeypatch):
    for tool in ('basis', 'micpscope'):
        item = dict(installation, id='installed-' + tool, tool=tool)
        monkeypatch.setitem(PIPELINES[tool], 'commit', item['version']['commit'])
        workspace.put('installs', item['id'], item)
        workspace.put('settings', 'active-' + tool, item['id'])
    other = tmp_path / 'second isolate'
    other.mkdir()
    register_sample(workspace, 'second', str(other), 'illumina_only')
    parents = []
    for label in ('First assembly', 'Revised assembly'):
        config = ('run_kraken: false\npolish_mode: none' if not parents
                  else 'kraken_decision_mode: aware\npolish_mode: tripolish\nracon_rounds: 2')
        parent = create_run(workspace, 'hybas', sample, config, 1, 1024, label=label)
        annotation = Path(parent['output'], 'annotation')
        annotation.mkdir(exist_ok=True)
        for extension in ('fna', 'faa', 'gff'):
            (annotation / ('sample.' + extension)).write_text('fixture\n')
        final = Path(parent['output'], 'work/final')
        final.mkdir(parents=True)
        (final / 'assembly.final.fasta').write_text('>fixture\nACGT\n')
        parent['completed'] = parent['created']
        workspace.put('runs', parent['id'], parent)
        parents.append(parent)
    first, revised = parents
    child = create_run(workspace, 'basis', dict(sample, path=first['output']), '{}',
                       1, 1024, parent=first['id'], label='First assembly screening')
    safety = Path(child['output'], 'safety')
    safety.mkdir(exist_ok=True)
    (safety / 'evidence.json').write_text('{}')
    (safety / 'report.html').write_text('<p>Fixture results</p>')
    child['completed'] = child['created']
    workspace.put('runs', child['id'], child)
    return first['id'], revised['id'], child['id']


@pytest.fixture
def sequence_page(workspace, sequence_runs):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as manager:
        browser = manager.chromium.launch(executable_path=os.environ.get('BACTOLOGIX_BROWSER_EXECUTABLE'))
        page = browser.new_page(viewport={'width': 1440, 'height': 960})
        page.set_default_timeout(3500)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        render_component(page, workspace)
        yield page
        browser.close()
        assert not errors


def control(page, action, identifier=None):
    selector = f'[data-action="{action}"]'
    if identifier is not None:
        selector += f'[data-id="{identifier}"]'
    return page.locator(selector)


def add_isolate(page, sample):
    page.locator('[data-seq-add-isolate]').select_option(sample)
    control(page, 'sequence-add-isolate').click()


def save(page, store):
    control(page, 'save-sequence').click()
    request = page.evaluate('window.acceptanceEvents.at(-1).value')
    assert request['kind'] == 'save_sequence'
    result = dispatch(store, request['kind'], request['payload'])
    page.evaluate('''({workspace,response}) => {
        Object.assign(window.acceptanceWorkspace, workspace);
        window.acceptanceRender(response);
    }''', {'response': {'id': request['id'], 'ok': True, **result}, 'workspace': snapshot(store)})
    return request['payload']


def test_sequence_builder_reuses_matching_outputs_and_reopens_saved_draft(workspace, sequence_page, sequence_runs):
    page = sequence_page
    first, revised, screening = sequence_runs
    page.get_by_role('link', name='Runs', exact=True).click()
    assert not control(page, 'new-sequence').count()
    page.get_by_role('link', name='Pipeline sequences', exact=True).click()
    control(page, 'new-sequence').click()
    assert control(page, 'sequence-next').is_disabled()
    control(page, 'sequence-add-step', 'basis').click()
    control(page, 'sequence-add-step', 'micpscope').click()
    control(page, 'sequence-step-up', 'micpscope').click()
    control(page, 'sequence-remove-step', 'basis').click()
    control(page, 'sequence-add-step', 'basis').click()
    control(page, 'sequence-next').click()
    add_isolate(page, 'sample')
    assert control(page, 'sequence-next').is_disabled()  # Two prior assemblies need an explicit choice.
    page.locator('[data-seq-source]').select_option(first)
    page.locator('[data-seq-reuse="basis"]').select_option(screening)
    page.locator('[data-seq-source]').select_option(revised)
    assert not page.locator('[data-seq-reuse="basis"] option[value="' + screening + '"]').count()
    page.locator('[data-seq-source]').select_option(first)
    assert page.locator('[data-seq-reuse="basis"]').input_value() != screening
    page.locator('[data-seq-reuse="basis"]').select_option(screening)
    add_isolate(page, 'second')
    control(page, 'sequence-remove-isolate').last.click()
    control(page, 'sequence-next').click()
    page.get_by_text('Step configurations (YAML)', exact=True).click()
    assert control(page, 'sequence-settings', 'basis').count() == 0  # This isolate reuses its saved screening.
    assert page.get_by_text('Uses saved runs and their settings').is_visible()
    yaml_box = page.locator('[data-seq-config="micpscope"]')
    custom_config = '# Reviewed sequence draft settings\n' + yaml_box.input_value()
    yaml_box.fill(custom_config)
    control(page, 'sequence-back').click()
    control(page, 'sequence-next').click()

    payload = save(page, workspace)
    assert payload['configs']['micpscope'] == custom_config
    assert payload['steps'] == ['micpscope', 'basis']
    assert payload['isolates'] == [{'sample': 'sample', 'source': first, 'reuse': {'basis': screening}}]
    plan, = workspace.all('sequences')
    assert plan['rows'][0]['source'] == first and not workspace.jobs()

    control(page, 'edit-sequence', plan['id']).click()
    control(page, 'sequence-next').click()
    assert page.locator('[data-seq-source]').input_value() == first
    assert page.locator('[data-seq-reuse="basis"]').input_value() == screening
    control(page, 'sequence-next').click()
    page.get_by_text('Step configurations (YAML)', exact=True).click()
    assert page.locator('[data-seq-config="micpscope"]').input_value() == custom_config
    edited = save(page, workspace)
    assert edited['id'] == plan['id'] and edited['revision'] == plan['revision']
    assert len(workspace.all('sequences')) == 1


def resolve_step_editor(page, store):
    request = page.evaluate('window.acceptanceEvents.at(-1).value')
    assert request['kind'] == 'run_config_editor'
    result = dispatch(store, request['kind'], request['payload'])
    page.evaluate('response => window.acceptanceRender(response)',
                  {'id': request['id'], 'ok': True, **result})


def test_sequence_guided_settings_use_sequence_yaml_and_leave_defaults_intact(workspace, sequence_page):
    import yaml

    page = sequence_page
    defaults = snapshot(workspace)['configs']['hybas']
    page.get_by_role('link', name='Pipeline sequences', exact=True).click()
    control(page, 'new-sequence').click()
    control(page, 'sequence-add-step', 'hybas').click()
    control(page, 'sequence-add-step', 'basis').click()
    control(page, 'sequence-next').click()
    add_isolate(page, 'second')
    control(page, 'sequence-next').click()
    page.get_by_text('Step configurations (YAML)', exact=True).click()
    config = yaml.safe_load(defaults)
    config.update({'polish_mode': 'none', 'custom_sequence_setting': {'retain': 123}})
    original = yaml.safe_dump(config)
    page.locator('[data-seq-config="hybas"]').fill(original)
    control(page, 'sequence-settings', 'hybas').click()
    resolve_step_editor(page, workspace)
    control(page, 'guided-run-tab', 'assembly').click()
    assert page.locator('[data-choice-name="polish_mode"][data-value="none"]').get_attribute('aria-pressed') == 'true'
    page.locator('[data-choice-name="polish_mode"][data-value="racon"]').click()
    control(page, 'sequence-cancel-settings').click()
    page.get_by_text('Step configurations (YAML)', exact=True).click()
    assert page.locator('[data-seq-config="hybas"]').input_value() == original

    control(page, 'sequence-settings', 'hybas').click()
    resolve_step_editor(page, workspace)
    control(page, 'guided-run-tab', 'assembly').click()
    page.locator('[data-choice-name="polish_mode"][data-value="racon"]').click()
    page.get_by_label('Racon rounds', exact=True).fill('3')
    control(page, 'guided-run-tab', 'advanced').click()
    control(page, 'run-config-tab', 'yaml').click()
    resolve_step_editor(page, workspace)
    yaml_box = page.get_by_label('HybAs AWARE step YAML', exact=True)
    edited = yaml.safe_load(yaml_box.input_value())
    assert (edited['polish_mode'], edited['racon_rounds']) == ('racon', 3)
    assert edited['custom_sequence_setting'] == {'retain': 123}
    yaml_box.fill(yaml_box.input_value() + 'custom_from_yaml: kept\n')
    control(page, 'run-config-tab', 'settings').click()
    resolve_step_editor(page, workspace)
    control(page, 'sequence-apply-settings').click()
    resolve_step_editor(page, workspace)
    assert page.get_by_text('Custom step settings · 1 new run').count() == 1
    payload = save(page, workspace)
    assert yaml.safe_load(payload['configs']['hybas']) == {**edited, 'custom_from_yaml': 'kept'}
    assert payload['configs']['basis'] == snapshot(workspace)['configs']['basis']
    assert snapshot(workspace)['configs']['hybas'] == defaults
    plan, = workspace.all('sequences')
    control(page, 'edit-sequence', plan['id']).click()
    control(page, 'sequence-settings', 'hybas').click()
    resolve_step_editor(page, workspace)
    control(page, 'guided-run-tab', 'assembly').click()
    assert page.get_by_label('Racon rounds', exact=True).input_value() == '3'


def test_mobile_sequence_builder_starts_from_registered_isolates(workspace, sequence_page):
    page = sequence_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.locator('#nav-toggle').click()
    page.get_by_role('link', name='Pipeline sequences', exact=True).click()
    assert_workspace_fits_viewport(page, 'sequence list on mobile')
    control(page, 'new-sequence').click()
    control(page, 'sequence-add-step', 'hybas').click()
    control(page, 'sequence-add-step', 'basis').click()
    assert_workspace_fits_viewport(page, 'ordered pipelines on mobile')
    control(page, 'sequence-settings', 'basis').click()
    resolve_step_editor(page, workspace)
    assert control(page, 'guided-run-tab', 'modules').is_visible()
    assert_workspace_fits_viewport(page, 'guided sequence settings on mobile')
    control(page, 'sequence-cancel-settings').click()
    control(page, 'sequence-next').click()
    add_isolate(page, 'second')
    assert_workspace_fits_viewport(page, 'isolate sources on mobile')
    control(page, 'sequence-next').click()
    assert_workspace_fits_viewport(page, 'draft review on mobile')
    payload = save(page, workspace)
    assert payload['steps'] == ['hybas', 'basis']
    assert payload['isolates'][0]['sample'] == 'second' and not payload['isolates'][0].get('source')
    assert workspace.all('sequences')[0]['rows'][0]['runs'] == [] and not workspace.jobs()


def test_edit_remaining_isolates_after_pilot_from_registered_reads(
        workspace, sequence_page, sequence_runs, tmp_path):
    from bactologix import sequences

    page = sequence_page
    third = tmp_path / 'third isolate'
    third.mkdir()
    register_sample(workspace, 'third', str(third), 'illumina_only')
    plan = sequences.save_inputs(workspace, [{'sample': 'sample'}, {'sample': 'second'}],
                                 ['hybas'], True)
    # A finished pilot has a generated run, while its chosen input is still the
    # original registered reads. Resume must preserve this distinction.
    plan['state'] = 'review'
    pilot = plan['rows'][0]
    pilot.update(started=True, state='done', index=1, runs=[sequence_runs[0]])
    workspace.put('sequences', plan['id'], plan)
    page.evaluate('''workspace => {
        Object.assign(window.acceptanceWorkspace, workspace);
        window.acceptanceRender(null);
    }''', snapshot(workspace))

    page.get_by_role('link', name='Pipeline sequences', exact=True).click()
    control(page, 'edit-sequence', plan['id']).click()
    control(page, 'sequence-remove-isolate', 'second').click()
    add_isolate(page, 'third')
    control(page, 'sequence-next').click()
    control(page, 'save-sequence').click()
    request = page.evaluate('window.acceptanceEvents.at(-1).value')
    assert request['kind'] == 'edit_sequence_isolates'
    assert request['payload']['revision'] == plan['revision']
    dispatch(workspace, request['kind'], request['payload'])
    updated = workspace.get('sequences', plan['id'])
    assert updated['rows'][0] == pilot
    assert [r['sample'] for r in updated['rows']] == ['sample', 'third']


def test_add_batch_and_remove_isolate_on_later_page(workspace, sequence_page, tmp_path):
    page = sequence_page
    for index in range(12):
        folder = tmp_path / f'batch-sample-{index:02d}'
        folder.mkdir()
        register_sample(workspace, folder.name, str(folder), 'illumina_only')
    page.evaluate('''workspace => {
        Object.assign(window.acceptanceWorkspace, workspace);
        window.acceptanceRender(null);
    }''', snapshot(workspace))
    page.get_by_role('link', name='Pipeline sequences', exact=True).click()
    control(page, 'new-sequence').click()
    control(page, 'sequence-add-step', 'hybas').click()
    control(page, 'sequence-next').click()
    control(page, 'sequence-add-all').click()
    assert control(page, 'sequence-remove-isolate').count() == 10
    control(page, 'sequence-isolate-next').click()
    control(page, 'sequence-remove-isolate', 'batch-sample-11').click()
    control(page, 'sequence-next').click()
    payload = save(page, workspace)
    selected = [row['sample'] for row in payload['isolates']]
    assert len(selected) == 13 and 'batch-sample-11' not in selected
    assert set(selected) == {s['id'] for s in workspace.all('samples')} - {'batch-sample-11'}


def test_stop_sequence_wait_for_exit_then_delete_record(workspace, sequence_page, sequence_runs):
    import fcntl
    from bactologix import sequences

    page = sequence_page
    first, _, child = sequence_runs
    plan = sequences.save(workspace, [first], ['basis'], False)
    plan.update(state='active')
    row = plan['rows'][0]
    row.pop('source')  # Original HybAs-first sequences stored the source in runs.
    row.update(index=1, runs=[first, child], state='active')
    workspace.put('sequences', plan['id'], plan)
    job = workspace.submit('workflow', {'run_id': child, 'action': 'run',
                                        'sequence_step': [plan['id'], first, 1]})
    workspace.update_job(job, status='running')

    def refresh(response=None):
        page.evaluate("""({data,response})=>{
            Object.assign(window.acceptanceWorkspace,data);
            window.acceptanceRender(response);
        }""", {'data': snapshot(workspace), 'response': response})

    def confirm(action):
        control(page, 'confirm-' + action, plan['id']).click()
        req = page.evaluate('window.acceptanceEvents.at(-1).value')
        assert req['kind'] == 'control_sequence'
        assert req['payload']['action'] == ('cancel' if action == 'stop-sequence' else 'delete')
        assert req['payload']['revision'] == workspace.get('sequences', plan['id'])['revision']
        result = dispatch(workspace, req['kind'], req['payload'])
        refresh({'id': req['id'], 'ok': True, **result})

    with (workspace.home / 'worker.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        refresh()
        page.get_by_role('link', name='Pipeline sequences', exact=True).click()
        control(page, 'stop-sequence', plan['id']).click()
        page.get_by_role('dialog').get_by_role('button', name='Close', exact=True).click()
        assert workspace.job(job)['cancel'] == 0
        control(page, 'stop-sequence', plan['id']).click()
        confirm('stop-sequence')
        assert workspace.job(job)['cancel'] == 1
        assert page.get_by_text('Stopping', exact=True).is_visible()
        assert control(page, 'job-recovery', job).is_visible()
        assert not control(page, 'delete-sequence').count()
        workspace.update_job(job, status='cancelled')
    refresh()
    assert page.get_by_text('Cancelled', exact=True).first.is_visible()
    control(page, 'delete-sequence', plan['id']).click()
    assert page.get_by_role('dialog').get_by_text('Individual runs', exact=False).is_visible()
    confirm('delete-sequence')
    assert page.get_by_text('Create your first pipeline sequence').is_visible()
    assert workspace.job(job)['status'] == 'cancelled'
    assert Path(workspace.get('runs', child)['output'], 'safety/report.html').is_file()


def test_regular_run_connects_saved_outputs_by_isolate_and_strategy(workspace, sequence_page, sequence_runs):
    page = sequence_page
    first, revised, _ = sequence_runs
    second = workspace.get('samples', 'second')
    reads = Path(second['path'], 'raw', 'illumina')
    reads.mkdir(parents=True)
    for mate in ('R1', 'R2'):
        (reads / f'second_{mate}.fastq').write_text('@test\nACGT\n+\nIIII\n')
    single = create_run(workspace, 'hybas', second, '{}', 1, 1024, label='Original assembly')
    annotation = Path(single['output'], 'annotation')
    annotation.mkdir()
    for ext in ('fna', 'gff', 'faa'):
        (annotation / f'second.{ext}').write_text('fixture\n')
    single['completed'] = single['created']
    workspace.put('runs', single['id'], single)

    def respond(kind):
        event = page.evaluate('window.acceptanceEvents.at(-1).value')
        assert event['kind'] == kind
        response = dispatch(workspace, kind, event['payload'])
        page.evaluate("""({workspace,response}) => {
            Object.assign(acceptanceWorkspace,workspace); acceptanceRender(response);
        }""", {'workspace': snapshot(workspace), 'response': dict(id=event['id'], ok=True, **response)})
        return event['payload']

    page.evaluate('(workspace)=>{Object.assign(acceptanceWorkspace,workspace);acceptanceRender(null);}', snapshot(workspace))
    page.get_by_role('link', name='Runs', exact=True).click()
    page.get_by_role('button', name='Create run drafts', exact=True).first.click()
    control(page, 'run-purpose', 'basis').click()
    page.get_by_role('button', name='Continue to inputs').click()
    respond('run_config_editor')
    control(page, 'choose-input-source', 'outputs').click()
    pick = page.get_by_label('Saved output for sample', exact=True)
    assert 'Tri-polish' in pick.inner_text()
    assert first not in pick.inner_text() and revised not in pick.inner_text()
    page.set_viewport_size({'width': 390, 'height': 900})
    assert_workspace_fits_viewport(page, 'saved outputs, phone')
    page.set_viewport_size({'width': 1440, 'height': 960})
    control(page, 'select-single-outputs').click()
    assert pick.input_value() == ''
    assert page.locator('input[data-output-pick="second"]').is_checked()
    search = page.get_by_label('Find an isolate, run label or strategy')
    search.fill('tri-polish')
    control(page, 'select-single-outputs').click()
    search.fill('')
    assert pick.input_value() == revised
    page.get_by_role('button', name='Continue to settings').click()
    page.get_by_role('button', name='Review drafts').click()
    respond('run_config_editor')
    assert 'Tri-polish' in page.locator('.review-samples').inner_text()
    control(page, 'review-setup').click()
    reviewed = respond('inspect_setup_advice')
    assert set(reviewed['source_run_ids']) == {revised, single['id']}
    assert 'ids' not in reviewed
    control(page, 'create-runs').click()
    saved = respond('create_runs')
    assert set(saved['source_run_ids']) == {revised, single['id']}
    assert not saved.get('ids') and not workspace.jobs()
    assert '2 selected' in page.locator('.selection-bar').inner_text()
