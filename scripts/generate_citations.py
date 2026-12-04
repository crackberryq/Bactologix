#!/usr/bin/env python3
"""Synchronize Bactologix's release citations using project metadata and the root CFF."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import tomllib
from zipfile import ZipFile

from packaging.version import Version
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = Path('src/bactologix/data')


def release_citations(root, release_date=None):
    project = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    version = Version(project['version'])
    citation = yaml.safe_load((root / 'CITATION.cff').read_text(encoding='utf-8'))
    if release_date is None:
        if citation.get('version') == str(version):
            release_date = date.fromisoformat(str(citation['date-released']))
        else:
            release_date = datetime.now(timezone.utc).date()
    repo = project['urls']['Repository']
    tag = ('dev-v' if version.is_devrelease else 'v') + str(version)
    # Private previews have no public release tag. Keep their project link
    # resolvable and retain the exact build number in every citation format.
    private_previews = {'0.1.0a178.dev1'}
    url = repo if str(version) in private_previews else f'{repo}/releases/tag/{tag}'
    citation.update(version=str(version), url=url)
    citation['repository-code'] = repo
    citation['date-released'] = release_date
    authors = [f"{author['family-names']}, {author['given-names']}" for author in citation['authors']]
    title = citation['title']
    year = release_date.year
    cff = yaml.safe_dump(citation, sort_keys=False, allow_unicode=True)
    bib = (
        f"@software{{{citation['authors'][0]['family-names'].lower()}_{project['name']}_{year},\n"
        f"  author = {{{' and '.join(authors)}}},\n"
        f"  title = {{{title}}},\n"
        f"  year = {{{year}}},\n"
        f"  date = {{{release_date.isoformat()}}},\n"
        f"  version = {{{version}}},\n"
        f"  url = {{{url}}}\n"
        "}\n"
    )
    ris = '\n'.join([
        'TY  - COMP', *[f'AU  - {author}' for author in authors],
        f'TI  - {title}', f'PY  - {year}', f'DA  - {release_date:%Y/%m/%d}',
        f'ET  - {version}', f'UR  - {url}', 'ER  -', '',
    ])
    text = f"{' and '.join(authors)} ({year}). {title} (Version {version}) [Computer software]. {url}\n"
    return {Path('CITATION.cff'): cff, DATA / 'CITATION.cff': cff, DATA / 'CITATION.bib': bib,
            DATA / 'CITATION.ris': ris, DATA / 'CITATION.txt': text}


def pipeline_citations(root, version):
    """Stamp each project’s own release ref and commit from the bundled channel catalogue."""
    folder = root / DATA
    if Version(version).is_devrelease:
        rows = json.loads((folder / 'development-v1.json').read_text(encoding='utf-8'))['builds']
        pins = {row['tool']: (row['tag'], row['commit']) for row in rows if row.get('preferred')}
    else:
        catalog = json.loads((folder / 'versions.json').read_text(encoding='utf-8'))['pipelines']
        pins = {}
        for tool, info in catalog.items():
            rows = info['versions']
            preferred = next(row for row in rows if row.get('preferred'))
            release = next((r for r in rows if r['kind'] == 'release' and r['commit'] == preferred['commit']), preferred)
            pins[tool] = (release['ref'], release['commit'])
    result = {}
    for tool, name in [('hybas', 'HybAs'), ('basis', 'BaSIS'), ('micpscope', 'GeneScope')]:
        path = DATA / f'CITATION.{name}.cff'
        record = yaml.safe_load((root / path).read_text(encoding='utf-8'))
        ref, commit = pins[tool]
        if record.get('commit') != commit:
            record.pop('date-released', None)
            record.pop('doi', None)
        record.update(version=ref, commit=commit, url=f"{record['repository-code']}/tree/{commit}")
        result[path] = yaml.safe_dump(record, sort_keys=False, allow_unicode=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', type=date.fromisoformat, help='Release date in YYYY-MM-DD format')
    parser.add_argument('--check', action='store_true', help='Check tracked files without modifying them')
    parser.add_argument('--wheel', type=Path, help='Also verify the citations in a built wheel')
    args = parser.parse_args(argv)
    if args.wheel and not args.check:
        parser.error('--wheel requires --check')
    expected = release_citations(ROOT, args.date)
    version = yaml.safe_load(expected[Path('CITATION.cff')])['version']
    expected.update(pipeline_citations(ROOT, version))
    errors = []
    for path, content in expected.items():
        target = ROOT / path
        if not args.check:
            target.write_text(content, encoding='utf-8')
        elif not target.is_file() or target.read_text(encoding='utf-8') != content:
            errors.append(str(path))
    if args.wheel:
        with ZipFile(args.wheel) as wheel:
            for path, content in expected.items():
                if path.parent != DATA:
                    continue
                member = path.relative_to('src').as_posix()
                if member not in wheel.namelist() or wheel.read(member).decode('utf-8').splitlines() != content.splitlines():
                    errors.append(f'{args.wheel.name}/{member}')
    if errors:
        parser.exit(1, 'Stale or missing Bactologix citations:\n' + '\n'.join(errors) +
                    '\nRun python scripts/generate_citations.py --date YYYY-MM-DD and rebuild.\n')


if __name__ == '__main__':
    main()
