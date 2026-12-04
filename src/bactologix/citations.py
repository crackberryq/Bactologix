"""Citations for the installed application and the selected or recorded pipeline."""
from functools import cache, lru_cache
import re

import yaml

from .catalog import DATA

PIPELINE_FILES = {'hybas': 'CITATION.HybAs.cff', 'basis': 'CITATION.BaSIS.cff',
                  'micpscope': 'CITATION.GeneScope.cff'}


@cache
def _bundled(name):
    return (DATA / name).read_text(encoding='utf-8')


@lru_cache(maxsize=64)
def pipeline_text(tool, commit, ref=None):
    citation = yaml.safe_load(_bundled(PIPELINE_FILES[tool]))
    if citation.get('commit') != commit:
        for field in ('version', 'commit', 'url', 'date-released', 'doi'):
            citation.pop(field, None)
    if isinstance(commit, str) and re.fullmatch(r'[0-9a-f]{40}', commit):
        citation['commit'] = commit
        citation['url'] = f"{citation['repository-code']}/tree/{commit}"
        if ref:
            citation['version'] = ref
    return yaml.safe_dump(citation, sort_keys=False, allow_unicode=True)


def workspace(catalogs, installs, active):
    values = {name: _bundled(name) for name in ('CITATION.cff', 'CITATION.txt', 'CITATION.bib', 'CITATION.ris')}
    installations = {row['id']: row for row in installs}
    for tool, name in PIPELINE_FILES.items():
        installed = installations.get(active.get(tool))
        if installed and installed['tool'] == tool:
            version = installed['version']
        else:
            catalog = catalogs[tool]
            versions = catalog['versions']
            version = (next((v for v in versions if v.get('ref') and v['ref'] == catalog.get('recommended_release')), None)
                       or next((v for v in versions if v.get('preferred')), {}))
        values[name] = pipeline_text(tool, version.get('commit'), version.get('ref'))
    return values


def application_for_run(recorded_version):
    citation = yaml.safe_load(_bundled('CITATION.cff'))
    if recorded_version != citation['version']:
        # The current release date and URL cannot be attributed to a different build.
        for field in ('version', 'date-released', 'url', 'doi'):
            citation.pop(field, None)
        if recorded_version:
            citation['version'] = recorded_version
    return yaml.safe_dump(citation, sort_keys=False, allow_unicode=True)
