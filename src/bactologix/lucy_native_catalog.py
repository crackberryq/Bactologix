"""Describe native Bactologix controls using the packaged source inventory.

These records help a person or model find an operation. The live control bridge
retains ownership of target binding, input validation, confirmation and execution.
"""
from collections import defaultdict
import re


PREFIXES = {'backend_commands': 'backend', 'ui_actions': 'ui', 'ui_fields': 'field',
            'navigation': 'page', 'dialogs': 'dialog', 'ui_action_families': 'family',
            'dynamic_sites': 'site'}

_PAGE_DOMAINS = {'overview': 'Home', 'jobs': 'Activity', 'install': 'Pipelines & databases',
                 'resources': 'Databases & models', 'draft': 'Run editor', 'run': 'Run details',
                 'configure': 'Settings', 'samples': 'Samples', 'runs': 'Runs', 'storage': 'Storage',
                 'reports': 'Results & reports', 'comparisons': 'Comparisons', 'sequences': 'Pipeline sequences'}
_SITE_NAMES = {'btn': 'Runtime button', 'quiet': 'Runtime secondary button', 'field': 'Runtime input field',
               'select': 'Runtime option list', 'modal': 'Runtime dialog selection',
               'navigate': 'Runtime page selection', 'request': 'Runtime application request'}
_FAMILIES = {
    'go-': 'Navigate to the workspace page identified by the rendered shortcut.',
    'batch-': 'Submit the selected workflow operation for the runs in the current selection.',
    'methods-download-': 'Download a methods artifact in the format named by the rendered control.',
    'usage-download-': 'Export a job resource-usage artifact in the selected format.',
    'support-download-': 'Export the reviewed support snapshot in the selected format.',
}
# These are task-language glosses for terse, overloaded or misleading native IDs.
# Each gloss applies to one qualified record in the source inventory.
_GLOSSES = {
    'ui:apply-power-preset': ('Apply the selected resource preset to the pipelines chosen in the hardware panel.', 'apply a hardware preset'),
    'ui:archive-run': ('Move this saved run to Archived. Its files and reports are preserved.', 'archive this run'),
    'ui:archive-selected': ('Move the selected runs to Archived and preserve their files and reports.', 'archive my selected runs'),
    'ui:restore-run': ('Return the selected archived run to the current run list.', 'unarchive this run'),
    'ui:choose-input-source': ('Switch the run editor between registered samples and compatible saved pipeline outputs.', 'choose from Bactologix outputs'),
    'ui:confirm-delete-sequence': ('Submit deletion of the selected sequence at the revision reviewed in its dialog.', 'confirm deleting the reviewed sequence'),
    'ui:confirm-stop-sequence': ('Request cancellation of the selected sequence at the revision reviewed in its dialog.', 'confirm stopping the sequence'),
    'ui:continue-reviewed': ('Submit continuation of the saved run after its review step.', 'continue the reviewed run'),
    'ui:database-tool': ('Choose the pipeline whose database locations and preparation controls to display.', 'switch pipelines in database settings'),
    'ui:download-comparison': ('Refresh the comparison of the selected saved runs and download its complete JSON, including rows hidden by display filters.', 'export a comparison'),
    'ui:download-isolate-history': ('Export the open isolate’s recorded history in the format selected in its dialog.', 'download this isolate’s history'),
    'ui:edit-run-settings': ('Open the selected saved run in the settings editor.', 'edit the settings for this run'),
    'ui:guided-run-tab': ('Switch sections of the guided run editor.', 'show another section of run setup'),
    'ui:import-samples': ('Use the reviewed sample table and its preview token to register the selected inputs.', 'import my reviewed sample table'),
    'ui:import-manifest': ('Register sample inputs from the reviewed manifest.', 'register the reviewed input manifest'),
    'ui:install-environments': ('Queue installation of the environments selected for this pipeline installation.', 'install the selected environments'),
    'ui:repair-environments': ('Queue repair of the selected environments for this installation.', 'repair my selected environments'),
    'ui:check-environments': ('Queue a check for the installation and environments selected in this dialog.', 'check installed environments'),
    'ui:isolate-node': ('Inspect the selected node in the isolate’s history graph.', 'inspect this point in the isolate history'),
    'ui:isolate-tab': ('Switch the isolate dialog between files, history and export.', 'show the isolate history tab'),
    'ui:notifications': ('Open the notification center to inspect alerts, update checks and notification preferences.', 'show my notifications'),
    'ui:output-files': ('Browse the target run’s live files and preserved output snapshots.', 'show all tool outputs for this run'),
    'ui:pipeline-power-preset': ('Apply a resource preset for the selected pipeline and current hardware snapshot.', 'change this pipeline’s power preset'),
    'ui:preview-cleanup': ('Build a cleanup preview for the selected storage targets so the researcher can check their scope and protection.', 'show what the selected cleanup would remove'),
    'ui:preview-isolate-export': ('Review the selected isolate, export destination and available contents before copying.', 'preview an isolate export'),
    'ui:preview-report-refresh': ('Inspect the saved evidence and renderer for the chosen report before requesting regeneration.', 'preview regenerating this report'),
    'ui:refresh-results': ('Read the latest results for this saved run.', 'refresh results for this run'),
    'ui:refresh-run-checks': ('Read the current run record and readiness checks for the selected saved run.', 'refresh this run’s checks'),
    'ui:replace-conflicting-editor': ('Discard the open wizard session and open the selected saved run in the editor.', 'replace the conflicting run editor'),
    'ui:resume-disk-job': ('Request resume of the job at its current storage-pause generation when the disk safety state permits it.', 'resume this disk-paused job'),
    'ui:run-choice': ('Set the selected guided option in the run configuration editor.', 'choose this run setting'),
    'ui:run-list': ('Display the selected run list, such as current or archived runs.', 'show the archived runs list'),
    'ui:run-purpose': ('Choose the pipeline for the new run draft.', 'choose a pipeline for this run'),
    'ui:run-setting-group': ('Switch the settings group displayed for the active pipeline in the editor.', 'show a different settings group'),
    'ui:save-config': ('Save the current pipeline configuration as its default using the editor revision.', 'save the pipeline configuration defaults'),
    'ui:save-current-draft': ('Save the reviewed configuration and compute values into this existing draft.', 'save changes to this same draft'),
    'ui:save-run-revision': ('Create a revised draft or result variant from the selected run and its reviewed changes.', 'save a revised run draft'),
    'ui:scan-databases': ('Scan known locations and the chosen root for installed database candidates for this pipeline.', 'find installed databases'),
    'ui:scan-local': ('Discover existing installations of the selected pipeline under the chosen folder.', 'scan for local pipeline installations'),
    'ui:scan-storage': ('Measure storage for workspace roots, including external locations when selected.', 'measure workspace disk usage'),
    'ui:sequence-add-all': ('Add the eligible isolates displayed by the sequence editor.', 'add all eligible isolates to this sequence'),
    'ui:sequence-add-step': ('Add the chosen pipeline step to the sequence being edited.', 'add a pipeline step to this sequence'),
    'ui:sequence-hold': ('Request hold for the selected saved sequence under its current state.', 'put this sequence on hold'),
    'ui:sequence-release': ('Release the hold on the selected sequence when its current state allows it.', 'release this held sequence'),
    'ui:sequence-resume': ('Request continuation of the selected sequence through its native resume operation.', 'resume this sequence'),
    'ui:sequence-retry': ('Retry eligible work in the selected sequence through its native retry action.', 'retry this sequence'),
    'ui:sequence-settings': ('Open the settings editor for the chosen pipeline step in this sequence.', 'edit the settings for a sequence step'),
    'ui:sequence-start': ('Submit the start action for the saved sequence that is currently selected.', 'start this saved sequence'),
    'ui:setup-tab': ('Switch among guided setup, software, databases, compute, workstation and compatibility sections.', 'open a pipeline setup tab'),
    'ui:use-install': ('Select the ready, supported pipeline installation for future drafts.', 'activate this installed pipeline version'),
    'ui:view-results': ('Display the results associated with the selected run.', 'show this run’s results'),
    'backend:archive_runs': ('Move the supplied run IDs to the archive while preserving saved files and reports.', 'archive selected run records'),
    'backend:restore_runs': ('Restore the supplied archived run IDs to the current run list.', 'restore archived run records'),
    'backend:download_comparison': ('Refresh the comparison of the selected run configurations and return the export.', 'configuration comparison export'),
    'backend:compare_saved_runs': ('Read and compare the saved configuration snapshots of the supplied runs.', 'compare saved settings'),
    'ui:about': ('Open the Bactologix credits and citation dialog.', 'show application credits'),
    'ui:app-updates': ('Review application releases and refresh the catalogue if needed.', 'check for a Bactologix update'),
    'ui:ask-support': ('Open Bactologix Support in a separate browser tab.', 'open the support chat'),
    'ui:aware-outputs': ('Open the AWARE outputs dialog to inspect or import a saved bundle.', 'review the saved AWARE outputs'),
    'ui:batch-dry-run': ('Request workflow validation for the selected saved runs.', 'validate the selected drafts'),
    'ui:batch-prepare': ('Request workflow preparation for the selected saved runs.', 'prepare all selected runs'),
    'ui:batch-run': ('Submit execution for the selected saved runs.', 'launch the selected workflows'),
    'ui:bootstrap': ('Queue installation of the local Conda runner.', 'install local Conda'),
    'ui:cancel-ui-task': ('Cancel the workspace observation associated with this background task.', 'cancel the background check'),
    'ui:check-run-environments': ('Request a check of the environments for the selected saved run.', 'check the environments for this draft'),
    'ui:check-workflow-lock': ('Inspect the selected run’s workflow lock before considering an unlock.', 'see whether this workflow is locked'),
    'ui:choose-local': ('Inspect the selected local pipeline installation.', 'inspect this pipeline folder'),
    'ui:clear-history': ('Reset the job history filters in the current view.', 'clear the history filters'),
    'ui:clear-job-history': ('Open a review dialog for removing finished job history.', 'review clearing the job history'),
    'ui:close': ('Dismiss the current native dialog.', 'close this dialog'),
    'ui:compare-configurations': ('Compare the saved settings and provenance of the selected runs.', 'compare the settings of my selected runs'),
    'ui:confirm-clear-job-history': ('Remove finished job attempts through the reviewed history action.', 'confirm clearing finished job history'),
    'ui:confirm-remove-sample': ('Remove the sample registration identified in the review dialog.', 'confirm removing this registered sample'),
    'ui:config-tool': ('Select the pipeline whose settings the editor displays.', 'switch the pipeline settings view'),
    'ui:copy-results': ('Preview a results package for delivery to the selected isolate folder.', 'review copying this run’s results'),
    'ui:create-runs': ('Save run drafts for the inputs and pipeline selected in the run editor.', 'save drafts for the selected inputs'),
    'ui:create-variant': ('Open the editor to base a variant on the selected parent run.', 'use this run as the parent of a variant'),
    'ui:dry-run': ('Queue validation of the selected saved run using its current configuration.', 'validate this run'),
    'ui:execute-cleanup': ('Submit the reviewed storage cleanup plan with its signature, acknowledgement and confirmation text.', 'execute the reviewed cleanup'),
    'ui:execute-factory-reset': ('Submit the reviewed workspace reset with its requested acknowledgements.', 'execute the reviewed workspace reset'),
    'ui:get-support': ('Open the support snapshot form so the researcher can choose what to include.', 'prepare a diagnostic snapshot'),
    'ui:go-jobs': ('Open Activity to see queued work, active jobs and history.', 'show my activity queue'),
    'ui:handoff': ('Create a BaSIS draft from the selected completed HybAs AWARE run.', 'create a BaSIS draft from these saved outputs'),
    'ui:hold-job': ('Hold this waiting job while other eligible jobs can continue.', 'put this waiting job on hold'),
    'ui:install-app-release': ('Queue the available application release chosen in the update dialog.', 'install the selected Bactologix update'),
    'ui:job-log': ('Open or refresh the log for the selected job or attempt.', 'show me the log for this job'),
    'ui:lucy-close': ('Close Lucy and return focus to the workspace.', 'close the Lucy window'),
    'ui:micp-handoff': ('Create a GeneScope draft using the selected run’s saved inputs and reference.', 'create the GeneScope follow-on draft'),
    'ui:new-run': ('Open the editor to choose pipeline inputs and settings for new drafts.', 'start a new run draft'),
    'ui:new-sample': ('Open the registration form for a sample and its input folder.', 'add a sample'),
    'ui:open-original': ('Open the original report using the native browser action.', 'view the original report in the browser'),
    'ui:pause-queue': ('Pause the dispatch of waiting jobs. Any current job continues.', 'pause the queue after the current job'),
    'ui:prepare': ('Request workflow preparation for the selected saved run.', 'prepare this saved run'),
    'ui:queue-up': ('Move the selected waiting job earlier in the queue.', 'move this job up'),
    'ui:queue-down': ('Move the selected waiting job later in the queue.', 'move this job down'),
    'ui:release-job': ('Release the waiting job from hold. The global queue pause still applies.', 'take this job off hold'),
    'ui:release-storage-stop': ('Recheck storage and clear an eligible storage stop. Queue resume is separate.', 'recheck the disk space stop'),
    'ui:reset-database': ('Select the pipeline default for this resource in the editor, ready to save.', 'use the default database location'),
    'ui:resume-queue': ('Resume queue dispatch while respecting individual job holds.', 'start dispatching waiting jobs again'),
    'ui:review-run-databases': ('Preview saved database path changes for the selected drafts.', 'review database changes for my drafts'),
    'ui:run': ('Submit execution of the selected saved run.', 'run this draft'),
    'ui:run-detail': ('Open the saved run record identified by the selected row or draft link.', 'open this saved run'),
    'ui:sample-draft': ('Open the run editor with the selected sample as an input.', 'prepare a draft for this sample'),
    'ui:sample-runs': ('Open Runs filtered to the selected registered sample.', 'show the runs for this isolate'),
    'ui:save-databases': ('Save selected database paths as defaults for future runs of this pipeline.', 'save these database locations'),
    'ui:save-sample': ('Register the sample ID, folder and read mode from the native form.', 'register this sample'),
    'ui:smoke': ('Queue the software check for the selected pipeline installation.', 'run the software check'),
    'ui:start-isolate-export': ('Start the copy and verification described by the current isolate export plan.', 'copy and verify the reviewed isolate export'),
    'ui:unlock-workflow': ('Request the native unlock for the selected workflow after checking its lock.', 'unlock the selected workflow'),
    'ui:versions': ('Review source versions and release choices for the selected pipeline.', 'show available pipeline versions'),
    'backend:lucy_chat': ('Process a workspace chat turn using the supplied conversation context.', 'Lucy message handler'),
    'backend:lucy_poll': ('Read the progress or reply of an existing Lucy task.', 'Lucy task status'),
    'backend:workflow': ('Submit native workflow jobs for selected run IDs and the requested operation.', 'workflow submission'),
    'backend:queue_control': ('Apply the requested queue or waiting-job operation against the current queue revision.', 'job queue control'),
}
# Common vocabulary in Bactologix. Substitutions apply to an entire term inside
# the entry's own name, so a broad word such as “folder” cannot alias every action.
_VOCABULARY = {
    'sample': ('registered sample', 'isolate'), 'samples': ('registered samples', 'isolates'),
    'isolate': ('sample',), 'isolates': ('samples',), 'job': ('queued job', 'task'),
    'jobs': ('jobs in Activity',), 'queue': ('job queue',), 'report': ('saved report',),
    'logs': ('job logs',), 'usage': ('resource usage',), 'environment': ('software environment',),
    'environments': ('software environments',), 'folder': ('directory',), 'path': ('location',),
    'database': ('reference database',), 'draft': ('saved draft',), 'configuration': ('settings',),
    'settings': ('configuration',), 'comparison': ('run comparison',), 'hardware': ('workstation hardware',),
    'installation': ('pipeline installation',), 'method': ('methods',), 'alert': ('notification',),
    'export': ('export package',), 'memory': ('RAM',), 'cores': ('CPU cores',),
}
# ID prefixes supply a secondary search domain for rows without a linked guide.
_AREAS = [
    ('Support', {'support','diagnostic'}), ('Installation & environments', {'install','installation','environment','environments','conda','bootstrap','versions','runner'}),
    ('Database management', {'database','databases','reference','references','redownload','lineage'}),
    ('Isolate records', {'sample','samples','isolate','isolates'}), ('Workflow settings', {'draft','wizard','config','configuration','setting','settings','yaml'}),
    ('Activity & monitoring', {'queue','job','jobs','metrics','usage','history','monitoring','telemetry'}),
    ('Storage', {'storage','cleanup','disk','reset'}), ('Pipeline sequences', {'sequence','seq'}),
    ('Application updates', {'release','updates','update'}), ('Notifications', {'notification','notifications','alert'}),
    ('Hardware & resources', {'hardware','compute','swap','cores','memory','workstation'}),
    ('Reports & exports', {'report','reports','outputs','results','methods','delivery'}),
    ('Comparisons', {'comparison','compare'}), ('Reference review', {'basis','catalog','reviewer','citation'}),
    ('Run operations', {'run','runs','workflow','workflows','aware','identification'}),
]
_ACRONYMS = {'cpu':'CPU','gpu':'GPU','ram':'RAM','wsl':'WSL','yaml':'YAML','html':'HTML','json':'JSON',
             'csv':'CSV','zip':'ZIP','svg':'SVG','md':'Markdown','txt':'text','doi':'DOI','cuda':'CUDA',
             'hybas':'HybAs','basis':'BaSIS','micp':'MICP','aware':'AWARE','vfdb':'VFDB','lucy':'Lucy','id':'ID'}

_ARGUMENTS = {
    'action': 'Operation selected by the owning workflow or control.',
    'id': 'Identifier of the target record or resource in this request.',
    'ids': 'Identifiers selected together for the operation.',
    'run_id': 'Identifier of the saved run.', 'job_id': 'Identifier of the job or attempt.',
    'tool': 'Pipeline selected for the operation.', 'release_id': 'Identifier of the selected application release.',
    'version': 'Version selected in the current request.', 'commit': 'Exact source revision for the installation.',
    'installation': 'Selected installation identifier.', 'hardware_id': 'Identity of the detected hardware snapshot.',
    'path': 'Location supplied by the owning form.', 'root': 'Starting folder for discovery.',
    'parent': 'Parent record or destination selected for this operation.', 'folder': 'Folder chosen for the operation.',
    'destination': 'Chosen export or delivery location.', 'destination_kind': 'Type of destination in the export form.',
    'revision': 'Revision associated with the current saved state.', 'revisions': 'Saved revisions used by this operation.',
    'draft_generation': 'Generation of the saved draft to which the action applies.',
    'signature': 'Identity of the reviewed state supplied by Bactologix.',
    'plan_id': 'Identifier of the existing review or execution plan.',
    'token': 'Opaque value obtained from a preceding native preview or task.',
    'acknowledged': 'Explicit acknowledgement supplied for the reviewed action.',
    'reviewed': 'Researcher review recorded by the form.', 'confirmation': 'Literal confirmation for this action.',
    'selected': 'Items picked in the current workspace form.', 'changes': 'Changes relative to the saved form values.',
    'source_run_ids': 'Identifiers of existing run outputs selected as inputs.',
    'cores': 'CPU core allocation.', 'memory_mb': 'Memory allocation in MB.', 'swap_mb': 'Swap allowance in MB.',
    'auto_swap': 'Whether to use the native automatic swap policy.', 'format': 'Requested export format.',
    'query': 'Search text for this operation.', 'offset': 'Position from which to continue the current listing.',
}


def _words(identifier):
    return ' '.join(_ACRONYMS.get(word.lower(), word.lower())
                    for word in re.findall(r'[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|[0-9]+', identifier))


def _unique(values):
    return list(dict.fromkeys(value for value in values if value))


def _aliases(identifier, title, row, gloss):
    words = _words(identifier)
    labels = _unique([*(gloss[1:] if gloss else ()), title, *row.get('labels', ()), words])
    primary = (gloss[1] if gloss else words).lower()
    for word, synonyms in _VOCABULARY.items():
        if re.search(r'\b' + word + r'\b', primary):
            for synonym in synonyms:
                labels.append(re.sub(r'\b' + word + r'\b', synonym, primary, count=1))
    distinct = {}
    for label in labels:
        distinct.setdefault(label.casefold(), label)
    return list(distinct.values())


def _named(items):
    return ', '.join(items)


def _title(prefix, identifier, row):
    labels = row.get('labels', [])
    if prefix == 'family':
        return _words(identifier).capitalize() + ' action family'
    if prefix == 'site':
        return _SITE_NAMES.get(identifier, 'Runtime ' + _words(identifier))
    fallback = _words(identifier)
    if labels:
        return labels[0]
    if prefix=='page':
        return _PAGE_DOMAINS.get(identifier, fallback)
    return fallback[:1].upper() + fallback[1:]


def _locations(prefix, identifier, row):
    pages = [_PAGE_DOMAINS.get(name, _words(name)) for name in row.get('in_pages', ())]
    dialogs = [_words(name) for name in row.get('in_dialogs', ())]
    parts = (['Pages: ' + _named(pages)] if pages else []) + (['Dialogs: ' + _named(dialogs)] if dialogs else [])
    if 'workspaceShell' in row.get('renderers', ()):
        parts.append('Workspace navigation or toolbar')
    if prefix == 'backend':
        return 'Internal request handled by Bactologix.'
    if prefix == 'page':
        return _PAGE_DOMAINS.get(identifier, _words(identifier)) + ' workspace view.'
    if prefix == 'dialog':
        return 'The native ' + _words(identifier) + ' dialog when it is open.'
    return '. '.join(parts) + '.' if parts else 'The applicable native page, dialog or workspace state.'


def _coverage(prefix, identifier, row, command_ids):
    if row.get('unavailable_reasons'):
        return 'unavailable'
    if prefix=='backend':
        return 'internal_reference'
    if identifier.startswith('lucy-') or identifier=='assistant-open':
        return 'assistant_interface'
    if prefix=='field' and ('file' in row.get('field_types', ()) or 'password' in row.get('field_types', ())
                            or re.search(r'confirm|acknowledg|reviewed', identifier)):
        return 'human_input'
    if prefix in {'field','ui'} and command_ids:
        return 'conversation_linked'
    return {'ui':'live_control', 'field':'live_control', 'page':'live_page', 'dialog':'live_dialog',
            'site':'dynamic_source_site', 'family':'runtime_family'}[prefix]


def _effect_type(prefix, identifier, row, linked_jobs):
    if row.get('unavailable_reasons'):
        return 'unavailable'
    if prefix in {'page','dialog','field','site','family'}:
        return {'page':'navigation','dialog':'dialog','field':'field_input','site':'runtime_binding','family':'runtime_binding'}[prefix]
    if linked_jobs:
        return 'job_request'
    if any('download-' in name for name in row.get('matching_prefixes', ())):
        return 'export'
    if row.get('review_policies')==['review_opener'] or row.get('opens_dialogs'):
        return 'open_dialog'
    if row.get('opens_pages'):
        return 'navigation'
    verb = re.split('[-_]',identifier)[0]
    if verb=='preview':
        return 'preview'
    if verb in {'download','export'} or 'download' in row.get('response_fields', ()):
        return 'export'
    if verb in {'save','register','apply','remove','execute','clear','import','update','install','archive','restore',
                'resume','pause','cancel','revoke','hold','release','continue','repair','uninstall','unlock','confirm'}:
        return 'native_request' if prefix=='backend' or row.get('backend_requests') else 'native_control'
    if verb in {'inspect','read','load','compare','get','browse','list'}:
        return 'inspection'
    return 'native_request' if prefix=='backend' or row.get('backend_requests') else 'native_control'


def _review(prefix, row, coverage):
    if coverage=='human_input':
        if 'file' in row.get('field_types', ()):
            return 'The researcher selects the file using the native file picker.'
        return 'Use the exact acknowledgement or literal value requested by the active form.'
    if prefix=='backend' or coverage=='unavailable':
        return 'Internal implementation reference. The initiating workflow owns its review and validation.'
    policies = row.get('review_policies', ())
    if 'action_confirmation' in policies:
        return 'Lucy requests confirmation for this action and rechecks the captured control and target.'
    if 'review_opener' in policies:
        return 'This control opens a native review. The committing control is a separate step.'
    if 'label_dependent' in policies:
        return 'Lucy determines confirmation from the rendered sequence action label.'
    if prefix in {'page','dialog','site','family'}:
        return 'Inspect the concrete control for its current review requirements.'
    return 'Lucy reads confirmation and manual-input requirements from the captured element.'


def _effect(prefix, title, row, related_jobs):
    if row.get('unavailable_reasons'):
        return ' '.join(row['unavailable_reasons'])
    evidence = []
    if row.get('opens_pages'):
        evidence.append('Native page destination: ' + _named(row['opens_pages']) + '.')
    if row.get('opens_dialogs'):
        evidence.append('Native dialog destination: ' + _named(row['opens_dialogs']) + '.')
    if row.get('backend_requests'):
        evidence.append('Observed requests: ' + _named(row['backend_requests']) + '.')
    if related_jobs:
        evidence.append('Observed job types: ' + _named(related_jobs) + '. Check the returned job in Activity.')
    fields = [key for key in row.get('response_fields', ()) if key not in ('keep_modal','message','navigate')]
    if fields:
        evidence.append('Observed response fields: ' + _named(fields) + '.')
    if row.get('response_notes'):
        evidence.append('The native response may report: ' + ' '.join(row['response_notes']))
    if row.get('implementation_calls') and not evidence:
        evidence.append('The application handler calls ' + _named(row['implementation_calls']) + '.')
    if evidence:
        return ' '.join(evidence)
    if prefix=='field':
        return 'Supplies the ' + title + ' value or selection to the displayed form. Its native handler determines when edits take effect.'
    if prefix=='page':
        return 'Displays the ' + title + ' workspace view.'
    if prefix=='dialog':
        return 'Shows the ' + title + ' form or detail view and its state-dependent controls.'
    if prefix=='site' or prefix=='family':
        return 'The runtime instance determines the specific destination, selected value or application result.'
    if prefix=='backend':
        return 'The native handler supplies the result of ' + _words(title) + ' to its caller.'
    return 'Activates the rendered ' + title + ' control for its current target.'


def enrich_native(inventory, commands, features):
    """Return read-only descriptions keyed by stable, qualified inventory IDs."""
    records = {prefix+':'+(row.get('id') or row['prefix']): row for group,prefix in PREFIXES.items()
               for row in inventory.get(group, ())}
    # Some format buttons dispatch through a shared prefix with no separate
    # literal branch. Keep the family link so these observations can be traced.
    for uid, row in list(records.items()):
        families = [records['family:'+p] for p in row.get('matching_prefixes', ())]
        if families and not row.get('backend_requests'):
            records[uid] = {**row, **{key:sorted({v for f in families for v in f.get(key, ())})
                                       for key in ('backend_requests', 'request_fields')}}
    command_links, guide_links, links = defaultdict(list), defaultdict(list), defaultdict(set)
    for items, destination in ((commands,command_links),(features,guide_links)):
        for item in items:
            for native in item.get('native_refs', ()):
                destination[native].append(item)
    for uid, row in records.items():
        for attr,prefix in [('backend_requests','backend'),('matching_prefixes','family'),('in_dialogs','dialog'),
                            ('in_pages','page'),('opens_dialogs','dialog'),('opens_pages','page')]:
            for key in row.get(attr, ()):
                other = f'{prefix}:{key}'
                if other in records and other!=uid:
                    links[uid].add(other)
                    links[other].add(uid)

    enriched = {}
    for uid,row in records.items():
        prefix, identifier = uid.split(':',1)
        title = _title(prefix,identifier,row)
        gloss = _GLOSSES.get(uid)
        aliases = _aliases(identifier,title,row,gloss)
        jobs = set(row.get('job_types', ()))
        for backend in row.get('backend_requests', ()):
            jobs.update(records.get('backend:'+backend, {}).get('job_types', ()))
        command_ids = [s['id'] for s in command_links[uid]]
        guides = [s['id'] for s in guide_links[uid]]
        domains = [s['domain'] for s in (*command_links[uid],*guide_links[uid])]
        domains += [_PAGE_DOMAINS.get(k,k) for k in row.get('in_pages', ())]
        tokens = set(re.findall('[a-z]+',identifier.lower()))
        domains += [domain for domain,terms in _AREAS if terms & tokens]
        types = row.get('field_types', ())
        coverage = _coverage(prefix,identifier,row,command_ids)
        intent = ' '.join(row.get('descriptions', ()))
        if gloss:
            intent=gloss[0]
        elif not intent:
            if prefix=='field':
                intent = 'Set or inspect ' + title + (f' ({_named(types)}).' if types else ' in the current form.')
            elif prefix=='backend':
                intent = 'Handle the internal request for ' + _words(identifier) + '.'
            elif prefix=='family':
                intent = _FAMILIES.get(identifier,'Resolve a concrete control in the '+title+'.')
            elif prefix=='site':
                intent = 'Identify the concrete ' + title.lower() + ' from the current workspace state.'
            elif prefix=='page':
                intent = 'Open the ' + title + ' page in the workspace.'
            elif prefix=='dialog':
                intent = 'Inspect the ' + title + ' dialog and its enabled actions.'
            elif row.get('opens_dialogs'):
                intent = 'Open ' + _named([_title('dialog', d, records.get('dialog:'+d, {}))
                                          for d in row['opens_dialogs']]) + ' using the ' + title + ' control.'
            elif row.get('opens_pages'):
                intent = 'Navigate to ' + _named([_PAGE_DOMAINS.get(p,p) for p in row['opens_pages']]) + '.'
            elif row.get('matching_prefixes'):
                intent = 'Use ' + title + '. ' + ' '.join(_FAMILIES.get(p,'') for p in row['matching_prefixes'])
            else:
                intent = 'Use ' + title + ' for the selected item or current view.'
        if coverage=='unavailable':
            intent = ' '.join(row['unavailable_reasons'])
        parameters = _unique([*row.get('payload_fields', ()),*row.get('request_fields', ())])
        if prefix=='field':
            parameters = [*types, *row.get('choices', ())]
        if parameters and prefix in {'ui','backend','family'}:
            target='The native call binds observed fields ' + _named(parameters) + ' from the current request.'
        elif prefix=='field':
            target='The ' + title + ' input in its current form.'
        elif prefix in {'site','family'}:
            target='An actual rendered instance and its bound target are required.'
        else:
            target={'ui':'The capture identifies the live control, owning row or dialog, and selected target.',
                    'backend':'The native caller supplies the target under the handler’s own validation.',
                    'page':'The workspace route '+identifier+'.',
                    'dialog':'The active native dialog '+identifier+'.'}[prefix]
        if coverage=='unavailable':
            examples=['Why is '+identifier+' unavailable?', 'Explain command '+uid]
            eligible='This handler rejects the request.'
        elif prefix=='backend':
            examples=['Which controls use '+identifier+'?', 'What does Bactologix return for '+identifier+'?']
            eligible='This identifier is internal. Use the supported native control or conversation that calls it.'
        elif prefix=='field':
            examples=['What can I enter for '+title+'?', 'Where is the '+title+' field?']
            eligible='The field must be visible in the active form. Its type, options and editability come from the live control.'
        elif prefix in {'site','family'}:
            examples=['Explain command '+uid, 'Where does Bactologix resolve '+title.lower()+'?']
            eligible='This is a source pattern. Resolve the concrete runtime instance before interpreting an operation.'
        else:
            if prefix=='page':
                examples=['Open the '+title+' page', 'What can I do in '+title+'?']
            elif prefix=='dialog':
                examples=['How do I open the '+title+' dialog?', 'Which controls are in '+title+'?']
            elif gloss:
                examples=[gloss[1], 'What does '+title+' do?']
            else:
                examples=['Use the '+title+' control', 'Where can I find '+title+'?', 'What does '+title+' do?']
            eligible='The selected workspace, native surface, enabled state and target determine current availability.'
        verify = ('Follow the returned job ID and terminal status in Activity.' if jobs else
                  'Inspect the current field value and form feedback.' if prefix=='field' else
                  'Read the active workspace page or dialog title and its controls.' if prefix in {'page','dialog'} else
                  'Read the matched runtime control and its current target.' if prefix in {'family','site'} else
                  'Check the native response and current workspace state for the selected target.')
        if coverage=='unavailable':
            verify = 'The native dispatcher returns the recorded rejection.'
        enriched[uid] = dict(title=title,intent=intent,aliases=aliases,examples=examples,
                             domains=_unique(domains) or ['Workspace'],scope=_locations(prefix,identifier,row),
                             target=target,effect_type=_effect_type(prefix,identifier,row,jobs),
                             effect=_effect(prefix,title,row,sorted(jobs)),confirmation=_review(prefix,row,coverage),
                             eligibility=eligible,verification=verify,parameters=parameters,
                             parameter_descriptions={key:_ARGUMENTS[key] for key in parameters if key in _ARGUMENTS}
                             if prefix in {'ui','backend','family'} else {},
                             related=_unique([*command_ids,*guides,*sorted(links[uid])]),coverage=coverage)
    return enriched
