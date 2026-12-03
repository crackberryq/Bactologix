"""Reviewed goal adapters associated with native controls for the same area.

A relation describes what a goal adapter actually does. It does not change what
happens when a plan asks for the native button or reads a catalogue entry.
"""


def native_view_effects():
    from .lucy_view_routes import ACTIONS, FIELDS
    return {**{'ui:' + key: description for key, description in ACTIONS.items()},
            **{'field:' + key: description for key, description in FIELDS.items()}}


def route(tool, relation, scope):
    return {'tool': tool, 'relation': relation, 'scope': scope}


NATIVE_GOAL_ROUTES = {
    'ui:start-checked-run': [
        route('run_checked', 'same_operation', 'Queue the validation, environment checks and conditional launch for the exact eligible run revision.')],
    'ui:sequence-start': [
        route('start_sequence', 'same_operation', 'Start the selected saved draft sequence using its recorded settings and revision.')],
    'ui:create-runs': [
        route('save_assembly_draft', 'limited_scope', 'Create one new HybAs draft from registered reads and supported reviewed settings.'),
        route('save_downstream_draft', 'limited_scope', 'Create one new BaSIS or GeneScope draft from a compatible input and required reference.')],
    'ui:save-current-draft': [
        route('edit_assembly_draft', 'limited_scope', 'Update supported HybAs settings on one saved editable draft.')],
    'ui:save-sequence': [
        route('save_sequence', 'limited_scope', 'Create a new sequence draft using registered samples, installed defaults, stage order and pilot choice. Existing sequence edits and custom per-step settings use the editor.')],
    'ui:archive-run': [
        route('archive_run', 'same_operation', 'Move this exact saved run from Current to Archived while preserving its files and reports.')],
    'ui:restore-run': [
        route('restore_run', 'same_operation', 'Move this exact archived run back to Current while preserving its files and reports.')],
    'ui:hold-job': [
        route('hold_job', 'same_operation', 'Hold the exact eligible waiting job after review.')],
    'ui:release-job': [
        route('release_job', 'same_operation', 'Release the exact held waiting job after review.')],
    'ui:review-reference-build-delete': [
        route('delete_reference_build', 'related_goal', 'The button opens a preview. For an explicit deletion request Lucy reviews one exact GeneScope build and requires its named deletion acknowledgement.')],
}
