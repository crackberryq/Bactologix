"""Read catalogue evidence for plan discovery. Search never grants execution rights."""
from functools import cache

from . import __version__, lucy_catalog


# These entries describe the same operation as the corresponding reviewed tool.
# Other commands may be implemented by the classic conversation, or by a live
# form. Never promote a backend name or an example into a callable plan action.
SEMANTIC = {
    'count_samples': 'list_samples', 'list_samples': 'list_samples',
    'save_hybas_draft': 'save_assembly_draft', 'save_basis_draft': 'save_downstream_draft',
    'save_genescope_draft': 'save_downstream_draft', 'list_saved_drafts': 'list_drafts',
    'list_isolate_runs': 'list_runs', 'workspace_results': 'find_results',
    'draft_settings': 'inspect_assembly_settings', 'apply_draft_changes': 'edit_assembly_draft',
    'host_capacity': 'check_resources', 'job_resource_usage': 'check_resources',
    'assembly_metrics': 'read_assembly_metrics', 'save_pipeline_sequence': 'save_sequence',
    'start_pipeline_sequence': 'start_sequence', 'checked_run': 'run_checked',
    'catalogue_help': 'search_catalogue', 'list_jobs': 'list_jobs', 'hold_job': 'hold_job',
    'release_job': 'release_job', 'list_reference_builds': 'list_reference_builds',
    'delete_reference_build': 'delete_reference_build', 'archive_run': 'archive_run', 'restore_run': 'restore_run',
}
QUALIFIED = {'ui','page','field'}
FILLER = {'show','could','would','please','existing','already','about','does','help','available','use',
          'get','give','want','look','up','all','some','our','us','ability','option','capability'}
ALIASES = {'remove':'delete','erase':'delete','discard':'delete','emailing':'email',
           'mail':'email','assemblies':'assembly','environements':'environment',
           'drafted':'draft'}


def suggested_reads(topics, offered):
    """Give the planner names only. Suggestions cannot supply evidence, arguments or permission."""
    names = []
    for topic in topics:
        name = 'find_results' if topic == 'hybas_results' else SEMANTIC.get(topic)
        if name and offered.get(name, {}).get('effect') == 'read' and name not in names:
            names.append(name)
    return names


def _catalogue_file(kind):
    return {'Lucy command':'lucy_commands.json','Feature guide':'lucy_features.json',
            'Screen reading':'lucy_screen_readings.json'}.get(kind,'lucy_native_inventory.json')


@cache
def _index():
    return lucy_catalog._index()


def _summary(identifier):
    from .lucy_plan_tools import catalogue

    kind, row = _index()[identifier]
    source = _catalogue_file(kind)
    scope = row.get('scope') or ', '.join(lucy_catalog._domains(row))
    item = {'id':identifier, 'title':row['title'], 'action_kind':row.get('effect_type') or row.get('operation') or kind,
            'scope':scope, 'description':(row.get('intent') or row.get('description') or '')[:420],
            'path':'src/bactologix/data/'+source, 'version':__version__, 'source_id':'catalogue:'+identifier}
    semantic = SEMANTIC.get(identifier)
    if semantic and semantic in catalogue():
        item.update(execution='semantic_tool',tool=semantic)
    elif kind == 'Screen reading':
        item.update(execution='catalogue_reference_only', read_access=row['access'])
        if identifier == 'reading:visible-table-cells':
            item['conversation_route'] = 'Ask Lucy about the rows and labelled columns of the visible table.'
    elif kind == 'Feature guide':
        item['execution'] = 'feature_guide'
    elif kind == 'Lucy command':
        item['execution'] = 'conversation_command'
    else:
        prefix = identifier.partition(':')[0]
        if row['coverage'] == 'unavailable':
            item['execution'] = 'unavailable'
        elif prefix == 'backend':
            item['execution'] = 'backend_reference_only'
        elif prefix in QUALIFIED:
            access = row['native_access']
            item.update(execution=access['execution'], native_access=access)
            if item['execution'] in {'manual_in_workspace','live_native_control'} and 'use_native_control' in catalogue():
                item['tool'] = 'use_native_control'
        else:
            item['execution'] = 'catalogue_reference_only'
    if row.get('reviewed_view_effect'):
        item['reviewed_view_effect'] = row['reviewed_view_effect']
    if row.get('dedicated_routes'):
        item['dedicated_routes'] = row['dedicated_routes']
    if kind in ('Feature guide','Lucy command'):
        native_ids = [key for key in row.get('native_refs',[]) if key.partition(':')[0] in QUALIFIED]
        if native_ids:
            item['native_ids'] = native_ids[:3]
    return item


def search(query, *, limit=5, area=None):
    """Return ranked, versioned catalogue summaries. Live controls still require a fresh snapshot."""
    if not isinstance(query,str) or len(query)>2000 or type(limit) is not int or limit < 1:
        return []
    area = area.strip() if isinstance(area,str) else ''
    query = query.strip()
    if ':' in query and not any(letter.isspace() for letter in query):
        key = query.casefold()
        return [_summary(key)] if key in lucy_catalog.browse(area=area) else []
    ids = lucy_catalog.literal_search(query, area=area) if query else lucy_catalog.browse(area=area)
    if not ids and query:
        # Native catalogue search ranks complete word matches. Retry only
        # equivalent wording and conversational filler, never invent an action.
        terms = lucy_catalog._keywords(query) - FILLER
        normalized = ' '.join(ALIASES.get(term,term) for term in sorted(terms))
        list_query = query.casefold().startswith(('show ', 'list ')) and set(normalized.split()) & {'draft','sample','run','report'}
        ids = lucy_catalog.literal_search('list '+normalized,area=area) if list_query else []
        if not ids:
            ids = lucy_catalog.literal_search(normalized,area=area)
        if not ids and terms:
            roots = set(normalized.split()) - {'saved','recorded','current'}
            if roots:
                ids = lucy_catalog.literal_search(' '.join(sorted(roots)),area=area)
    ids = lucy_catalog.with_suggestions(query, ids, area=area)
    return [_summary(identifier) for identifier in ids[:min(limit,25)]]
