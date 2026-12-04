"""Version and provenance of the citation downloads shipped to researchers."""
from datetime import date
import importlib.util
from pathlib import Path
import subprocess
import sys
import tomllib
import zipfile

import yaml

from bactologix import __version__, citations

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/generate_citations.py'


def test_citation_formats_match_release_sources_and_packaged_runtime(tmp_path):
    wheel = tmp_path / 'package.whl'
    version = tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version']
    assert version == __version__
    cff = (ROOT / 'CITATION.cff').read_text(encoding='utf-8')
    assert yaml.safe_load(cff)['version'] == version
    downloads = citations.workspace({tool: {'versions': []} for tool in citations.PIPELINE_FILES}, [], {})
    assert downloads['CITATION.cff'] == cff
    with zipfile.ZipFile(wheel, 'w') as archive:
        for kind in ['txt', 'bib', 'cff', 'ris']:
            name = 'CITATION.' + kind
            assert version in downloads[name] and yaml.safe_load(cff)['url'] in downloads[name]
            archive.writestr('bactologix/data/' + name, downloads[name])
        for name in citations.PIPELINE_FILES.values():
            path = ROOT / 'src/bactologix/data' / name
            archive.write(path, 'bactologix/data/' + name)
            packaged = yaml.safe_load(path.read_text(encoding='utf-8'))
            assert packaged['version'] != version and packaged['url'].endswith('/tree/' + packaged['commit'])
    command = [sys.executable, str(SCRIPT), '--check', '--wheel', str(wheel)]
    subprocess.run(command, cwd=ROOT, check=True)
    with zipfile.ZipFile(wheel, 'w') as archive:
        archive.writestr('bactologix/data/CITATION.txt', 'Previous release')
    failed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert failed.returncode and 'package.whl/bactologix/data/CITATION.txt' in failed.stderr


def test_version_bump_regenerates_every_application_citation(tmp_path):
    spec = importlib.util.spec_from_file_location('citation_generator', SCRIPT)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    (tmp_path / 'CITATION.cff').write_bytes((ROOT / 'CITATION.cff').read_bytes())
    project = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    for version, tag in (('1.1.0', 'v1.1.0'), ('1.2.0a1.dev1', 'dev-v1.2.0a1.dev1')):
        (tmp_path / 'pyproject.toml').write_text(project.replace(__version__, version))
        generated = generator.release_citations(tmp_path, date(2028, 2, 13))
        assert len(generated) == 5
        for text in generated.values():
            assert version in text and '/releases/tag/' + tag in text and '2028' in text
            assert __version__ not in text


def test_downloads_cite_active_pipeline_or_recommended_channel_commit():
    recommended, installed = '1' * 40, '2' * 40
    catalogs = {t: {'versions': [{'commit': recommended, 'ref': 'release-1'}],
                    'recommended_release': 'release-1'} for t in citations.PIPELINE_FILES}
    installs = [{'id': 'selected', 'tool': 'hybas', 'version': {'ref': 'release-2', 'commit': installed}}]
    downloads = citations.workspace(catalogs, installs, {'hybas': 'selected'})
    for tool, name in citations.PIPELINE_FILES.items():
        expected = installed if tool == 'hybas' else recommended
        cff = yaml.safe_load(downloads[name])
        assert cff['commit'] == expected and cff['url'].endswith('/tree/' + expected)
        assert cff['version'] == ('release-2' if tool == 'hybas' else 'release-1')
        assert 'date-released' not in cff and __version__ not in downloads[name]
