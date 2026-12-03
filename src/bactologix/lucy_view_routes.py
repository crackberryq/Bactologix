"""Native controls reviewed for navigation, local selections and inspection.

Keys are the exact data-action or field ID used by the workspace component.
The descriptions describe the native handler's effect when the control is active.
The live binding still checks the target, enabled state and any native review.
"""

import re

from .lucy_control_planner import _controls


NAVIGATION = {
    'go-install': 'install',
    'go-jobs': 'jobs',
    'go-reports': 'reports',
    'go-runs': 'runs',
    'go-samples': 'samples',
    'go-sequences': 'sequences',
    'go-storage': 'storage',
}

ACTIONS = {
    **{key: f'Navigate to the {page} workspace page.' for key, page in NAVIGATION.items()},
    'all-reports': 'Remove the selected-run restriction from the reports list.',
    'clear-run-filters': 'Reset the sample, status, pipeline and search filters for displayed runs.',
    'clear-sample-filter': 'Remove the sample restriction from the runs list.',
    'clear-history': 'Reset the history search, sort order and filters on Activity.',
    'clear-selection': 'Deselect runs in the current Runs or Comparisons view.',
    'comparison-page': 'Display the requested page of the comparison table.',
    'comparison-tab': 'Display the chosen comparison tab.',
    'config-tool': 'Display the selected pipeline’s settings.',
    'database-tool': 'Display the selected pipeline’s database resources.',
    'guided-run-tab': 'Display the chosen category in the settings editor.',
    'history-page': 'Display the requested page of the job history.',
    'home-run-activity': 'Open the selected saved run’s results or activity.',
    'import': 'Open an empty sample-table import preview form.',
    'import-page': 'Display the requested page of the sample-table preview.',
    'isolate-node': 'Inspect the selected node in the isolate history diagram.',
    'isolate-tab': 'Display the chosen isolate tab.',
    'new-run': 'Open the new draft editor or resume the existing unfinished editor.',
    'output-page': 'Read the requested page of files in the current output directory.',
    'resume-conflicting-editor': 'Return to the existing unfinished run editor.',
    'resume-wizard': 'Reopen the unfinished run editor.',
    'run-config-tab': 'Display the selected run editor step or its settings preview.',
    'run-detail': 'Open the selected saved run.',
    'run-list': 'Display the current or archived runs list.',
    'run-setting-group': 'Display the chosen editor group and clear the settings search.',
    'sample-draft': 'Open the new draft editor with the selected sample, or resume existing edits.',
    'saved-run-tab': 'Display the chosen tab of the currently selected run.',
    'setup-step': 'Display the selected step of the setup guide.',
    'setup-tab': 'Display the chosen setup tab.',
    'storage-review': 'Navigate to the requested workspace page from storage.',
    'close-navigation': 'Close the workspace navigation menu.',
    'toggle-navigation': 'Change the visibility of the workspace navigation menu.',
    'usage-section': 'Display the requested section of the open job resource monitor.',
    'view-results': 'Open the selected run’s Results tab.',
    'sequence-back': 'Display the previous step of the open sequence editor.',
    'sequence-next': 'Display the next step of the open sequence editor.',
    'sequence-isolate-prev': 'Display the previous page of sequence isolates.',
    'sequence-isolate-next': 'Display the next page of sequence isolates.',
    'sequence-check-input': 'Display the page containing the specified sequence isolate.',
    'sequence-return-editor': 'Reopen the existing in-memory sequence editor.',
    'sequence-settings': 'Inspect the current settings for the specified sequence step.',
    'basis-view-starter': 'Display the release starter in the reference inventory.',
    'basis-review-search': 'Read the review items matching the reference search.',
    'basis-review-next': 'Read the next page of reference review items.',
    'basis-review-prev': 'Read the previous page of reference review items.',
    'check-workflow-lock': 'Inspect lock evidence for the specified run.',
    'folder-open': 'Browse the selected directory.',
    'folder-go': 'Browse the path shown in the folder chooser.',
    'folder-filter': 'List directories matching the chooser’s current search.',
    'folder-page': 'Read the requested page from the current directory listing.',
    'open-methods': 'Display the methods recorded for the specified run.',
    'refresh-methods': 'Read the current methods information for the specified run.',
    'refresh-output-files': 'Read the current page of saved output files.',
    'refresh-run-checks': 'Read the saved run and its current checks.',
    'refresh-results': 'Read the results recorded for the specified run.',
    'refresh-compatibility': 'Read the current compatibility inventory.',
    'refresh-isolate': 'Read details for the isolate currently open.',
    'refresh-isolate-export-receipt': 'Inspect the receipt for a completed isolate export.',
    'refresh-storage': 'Read the workspace storage summary.',
    'refresh-storage-cleanup': 'Read the available cleanup candidates and protections.',
    'refresh-usage': 'Read resource measurements for the specified job.',
    'cleanup-category': 'Display candidates in the selected cleanup category.',
    'cleanup-clear': 'Deselect the current cleanup candidates.',
    'cleanup-failed-items': 'Open the cleanup preview for failed items.',
    'cleanup-review-protected': 'Preview the selected protected candidate and its dependencies.',
    'retry-cleanup-preview': 'Recompute the current cleanup preview.',
    'review-reference-build-delete': 'Preview removal of the exact selected reference build and inspect its protections.',
}

FIELDS = {
    'results-pipeline': 'Filter the displayed results by pipeline.',
    'results-archived': 'Choose whether to display archived results.',
    'history-kind': 'Filter the displayed history by job type.',
    'history-order': 'Sort the displayed history.',
    'history-pipeline': 'Filter the displayed history by pipeline.',
    'history-status': 'Filter the displayed history by job status.',
    'compatibility-archived': 'Choose whether to display archived compatibility rows.',
    'compatibility-pipeline': 'Filter the displayed compatibility rows by pipeline.',
    'compatibility-review': 'Filter compatibility rows to those requiring review.',
    'comparison-differences': 'Choose whether to display only differing settings.',
    'comparison-reference': 'Choose the comparison reference shown in the editor.',
    'comparison-scope': 'Choose the settings shown in the comparison.',
    'storage-category': 'Filter the displayed storage locations by category.',
    'cleanup-sort': 'Sort the displayed cleanup candidates.',
    'sample-import-errors': 'Filter the current sample import preview to errors.',
    'basis-inventory-source': 'Choose the reference collection displayed in the inventory.',
    'basis-review-query': 'Stage the search text for the reference review list.',
    'folder-path': 'Stage a path in the folder chooser for browsing.',
    'folder-query': 'Stage the filter text for the current directory.',
    'folder-hidden': 'Choose whether the folder chooser lists hidden directories.',
    'output-snapshot': 'Read the files in the selected saved snapshot.',
    'compute-default-tool': 'Choose the pipeline whose saved compute defaults are displayed.',
    'version-channel': 'Filter the pipeline versions displayed in the version chooser.',
}


# Small offline shortcuts for exact view requests. Other wording can use the planner.
SHORTCUTS = {
    'all-reports': ({'reports'}, re.compile(r'(?:show|display|view) (?:me )?all (?:the )?reports')),
    'clear-history': ({'jobs'}, re.compile(r'(?:clear|reset) (?:the )?(?:job |activity )?history filters')),
    'clear-selection': ({'runs', 'comparisons'}, re.compile(r'(?:clear|reset) (?:the )?(?:run selection|selected runs|selection)')),
}
HISTORY_DEFAULTS = {
    'history-search': '', 'history-status': 'all', 'history-pipeline': 'all',
    'history-kind': 'all', 'history-order': 'newest',
}


def _shortcut(message):
    if not isinstance(message, str):
        return None
    words = ' '.join(message.casefold().strip(' .!?').split())
    words = re.sub(r'^(?:lucy[, ]+)?(?:please )?', '', words)
    return next((name for name, (_, pattern) in SHORTCUTS.items() if pattern.fullmatch(words)), None)


def _live_button(name, snapshot):
    if (not isinstance(snapshot, dict) or snapshot.get('dialog_kind')
            or snapshot.get('page_id') not in SHORTCUTS[name][0] or not isinstance(snapshot.get('controls'), list)):
        return None
    found = [row for row in _controls(snapshot) if row.get('native_action') == name]
    if len(found) != 1:
        return None
    button = found[0]
    if (button.get('kind') != 'button' or button.get('native_target_id')
            or any(button.get(flag) for flag in ('disabled', 'busy', 'manual', 'acknowledgement', 'requires_confirmation'))):
        return None
    return button


def requested_view(message, snapshot):
    """Return a shortcut's catalogue action only when the exact native button is present."""
    name = _shortcut(message)
    return name if name and _live_button(name, snapshot) else None


def view_error(name, snapshot, target=None):
    """Check the resulting view for actions with an unambiguous native postcondition."""
    dialog = snapshot.get('dialog_kind')
    page = snapshot.get('page_id')
    if name in NAVIGATION and (dialog or page != NAVIGATION[name]):
        return 'The workspace did not open the requested page.'
    if name == 'all-reports':
        if dialog or page != 'reports' or any(c.get('native_action') == name for c in _controls(snapshot)):
            return 'The workspace did not show the reports list with its run filter cleared.'
    elif name == 'clear-history':
        fields = {c['native_field']: c.get('value') for c in _controls(snapshot) if c.get('native_field') in HISTORY_DEFAULTS}
        if dialog or page != 'jobs' or fields != HISTORY_DEFAULTS:
            return 'The job history filters did not return to their displayed defaults.'
    elif name == 'clear-selection':
        controls = _controls(snapshot)
        if page == 'comparisons':
            cleared = any(c.get('kind') == 'disclosure' and c['label'] == 'Choose runs · 0 selected' for c in controls)
        else:
            cleared = page == 'runs' and all(c.get('native_action') != name for c in controls)
        if dialog or not cleared:
            return 'The workspace did not show that the run selection was cleared.'
    elif name == 'usage-section':
        if dialog != 'usage' or not any(c.get('native_action') == name and c.get('native_target_id') == target
                                        and c.get('pressed') is True for c in _controls(snapshot)):
            return 'The resource monitor did not show the requested section.'
    return None


def classic_view(message, snapshot, history, context):
    """Resolve a view-only shortcut, then check the matching browser receipt and screen."""
    name = _shortcut(message)
    if not name or not isinstance(snapshot, dict):
        return None
    if history:
        if not isinstance(history, list) or len(history) != 1 or not isinstance(history[0], dict):
            return None
        receipt = history[0]
        if (receipt.get('native_action') != name or receipt.get('from_page') not in SHORTCUTS[name][0]
                or receipt.get('op') != 'click' or not isinstance(receipt.get('outcome'), str)):
            return None
        if receipt.get('ok') is False:
            return {'text': receipt['outcome'][:500], 'context': context}
        error = view_error(name, snapshot)
        done = {'all-reports': 'The reports list now includes all runs.',
                'clear-history': 'The job history filters are back at their defaults.',
                'clear-selection': 'The run selection is clear.'}
        return {'text': error or done[name], 'context': context}
    button = _live_button(name, snapshot)
    if button:
        return {'text': '', 'context': context, 'control': {'op': 'click', 'id': button['id']}}
    return None
