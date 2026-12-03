"""Publish verified CI packages as a release; never replace a published asset."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tomllib
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from packaging.version import Version
from bactologix.updates import MAX_WHEEL_BYTES, REPO, release_record, validate_wheel


def publication_tag(version):
    parsed = Version(version)
    return ('dev-v' if parsed.is_devrelease else 'v') + str(parsed)


def validate_publication_context(root, repository, ref):
    if repository != REPO:
        raise ValueError('Release publication is limited to the Bactologix repository.')
    version = Version(tomllib.loads((root / 'pyproject.toml').read_text())['project']['version'])
    expected = 'refs/heads/development' if version.is_devrelease else 'refs/heads/main'
    if ref != expected:
        raise ValueError(f'Package {version} must be published from {expected}.')
    return version


def github(path, method='GET', payload=None, content=None):
    host = 'https://uploads.github.com/' if content is not None else 'https://api.github.com/'
    headers = {'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
               'Accept': 'application/vnd.github+json', 'User-Agent': 'Bactologix-release',
               'Content-Type': 'application/octet-stream' if content is not None else 'application/json'}
    body = content if content is not None else json.dumps(payload).encode() if payload is not None else None
    try:
        with urlopen(Request(host + path, data=body, headers=headers, method=method), timeout=120) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404 and method == 'GET':
            return None
        raise RuntimeError(f'GitHub {method} {path}: HTTP {error.code}') from None


def receipts(files):
    return [{'name': file.name, 'digest': 'sha256:' + hashlib.sha256(file.read_bytes()).hexdigest(),
             'size': file.stat().st_size} for file in files]


def verify_receipts(release, expected, version):
    # GitHub draft assets use temporary untagged URLs until publication.
    candidate = {**release, 'draft': False, 'assets': [dict(a) for a in release.get('assets', [])]}
    if release.get('draft'):
        for asset in candidate['assets']:
            temporary = rf'https://github\.com/{re.escape(REPO)}/releases/download/untagged-[0-9a-f]+/{re.escape(asset["name"])}'
            if re.fullmatch(temporary, asset.get('browser_download_url', '')):
                asset['browser_download_url'] = f'https://github.com/{REPO}/releases/download/{release["tag_name"]}/{asset["name"]}'
    record = release_record(candidate)
    if not record or not record['available'] or record['version'] != version:
        raise ValueError('The app updater would reject this release wheel.')
    for receipt in expected:
        matches = [asset for asset in release.get('assets', []) if asset['name'] == receipt['name']]
        if len(matches) != 1 or any(matches[0].get(k) != receipt[k] for k in ('digest', 'size')):
            raise ValueError('Uploaded asset checksum/size mismatch: ' + receipt['name'])
    return record


def verify_assets(release, files, version):
    return verify_receipts(release, receipts(files), version)


def check_tag(tag, commit):
    ref = github(f'repos/{REPO}/git/ref/tags/{tag}')
    if ref:
        obj = ref['object']
        for _ in range(5):
            if obj['type'] != 'tag':
                break
            obj = github(f'repos/{REPO}/git/tags/{obj["sha"]}')['object']
        if obj['type'] != 'commit' or obj['sha'] != commit:
            raise ValueError('Existing tag targets a different commit; refusing to publish.')


def finish_draft(release, expected, version):
    verify_receipts(release, expected, version)
    release = github(f'repos/{REPO}/releases/{release["id"]}', 'PATCH', {'draft': False, 'make_latest': 'false'})
    if release.get('draft'):
        raise ValueError('Release is still a draft.')
    record = verify_receipts(release, expected, version)
    print('GitHub accepted the release: ' + record['url'])
    return record


def build_dev_job_check(root, dist):
    import zipfile
    archive = dist / 'Bactologix-Dev-Job-Check.pyz'
    entries = {'__main__.py': root / 'scripts/dev_job_check.py',
               'recovery/queue.py': root / 'src/bactologix/queue.py',
               'recovery/supervision.py': root / 'src/bactologix/supervision.py'}
    with zipfile.ZipFile(archive, 'w') as bundle:
        for name, path in entries.items():
            # Stable metadata keeps the checksum identical when CI retries publication.
            bundle.writestr(zipfile.ZipInfo(name), path.read_bytes())
    return archive


def publish(root, dist, commit):
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Publish from an exact checked commit.')
    project = tomllib.loads((root / 'pyproject.toml').read_text())['project']
    if project['name'] != 'bactologix':
        raise ValueError('Unexpected package identity.')
    version = str(Version(project['version']))
    tag = publication_tag(version)
    wheel = dist / f'bactologix-{version}-py3-none-any.whl'
    source = dist / f'bactologix-{version}.tar.gz'
    validate_wheel(wheel, version)
    if not 0 < wheel.stat().st_size <= MAX_WHEEL_BYTES or not source.is_file():
        raise ValueError('Expected CI wheel and source archive are required.')
    base = f'repos/{REPO}/releases'
    release = github(base + '/tags/' + tag)
    if release and not release['draft']:
        record = release_record(release)
        if not record or not record['available']:
            raise ValueError('Existing published release is not installable; manual review is required.')
        print(f'{tag} is already published. Bump the package version to publish another update.')
        return record
    if release and release.get('target_commitish') != commit:
        path = root / 'scripts/release-recovery.json'
        recovery = json.loads(path.read_text()) if path.is_file() else {}
        if (recovery.get('release_id') != release.get('id') or recovery.get('version') != version
                or recovery.get('commit') != release.get('target_commitish') or not recovery.get('assets')):
            raise ValueError('Existing draft targets a different commit; refusing to replace it.')
        # Explicit receipts from the original successful CI build permit recovery
        # without replacing its assets or retargeting its frozen source commit.
        check_tag(tag, recovery['commit'])
        return finish_draft(release, recovery['assets'], version)
    check_tag(tag, commit)
    development = Version(version).is_devrelease
    published_wheel = wheel
    if development:
        # Old regular installers identify canonical wheel asset names. Keep the
        # Dev download invisible to them; the Dev updater restores the local name.
        published_wheel = dist / f'Bactologix-Dev-{version}.whl'
        shutil.copyfile(wheel, published_wheel)
    packages = [published_wheel, source]
    desktop = dist / ('Bactologix-Dev-Windows.zip' if development else 'Bactologix-Windows.zip')
    if (root / 'scripts/windows').is_dir():
        if not desktop.is_file():
            raise ValueError('The checked Windows desktop bundle is required.')
        packages.append(desktop)
        spec = importlib.util.spec_from_file_location('windows_executable', root / 'scripts/build_windows_executable.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        packages.extend(builder.verify_build(root, dist, commit, version,
                                             channel='dev' if development else 'stable',
                                             wheel=wheel if development else None))
    if development:
        packages.append(build_dev_job_check(root, dist))
    checksum = dist / 'SHA256SUMS'
    checksum.write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n'
                               for p in packages))
    files = [*packages, checksum]
    heading = '## ' + version + ' '
    canonical_heading = '## Bactologix ' + version + ' '
    changelog = (root / 'CHANGELOG.md').read_text()
    sections = changelog.split(canonical_heading if canonical_heading in changelog else heading, 1)
    if len(sections) != 2:
        raise ValueError('Add release notes to CHANGELOG.md before publishing.')
    notes = sections[1].split('\n', 1)[1].split('\n## ', 1)[0].strip()
    application = 'Bactologix Dev' if development else 'Bactologix'
    notes += f'\n\nTested source: `{commit}`. Install through **Update {application} → Refresh releases → {tag}**. Restart {application} after installation.\n'
    if (root / 'scripts/windows').is_dir():
        executable = 'Bactologix-Dev-Setup.exe' if development else 'Bactologix-Setup.exe'
        notes += f'\nFor a new Windows installation, download **{executable}**. It contains the setup interface and reviewed bootstrap files; Internet access is still required for WSL, Ubuntu and application dependencies. ZIP remains available as a fallback.\n'
    if development:
        notes += '\nUse the Dev setup executable if an older Dev build does not list this release; it preserves the separate Dev workspace.\n'
    parsed = Version(version)
    stage = {'a': 'Alpha', 'b': 'Beta', 'rc': 'Release candidate'}.get(parsed.pre[0]) if parsed.pre else None
    release_name = application + ' ' + version + (' — Development' if development else (' — ' + stage if stage else ''))
    if not release:
        release = github(base, 'POST', {'tag_name': tag, 'target_commitish': commit, 'name': release_name,
                                      'body': notes, 'draft': True, 'prerelease': Version(version).is_prerelease})
    # Draft retries reuse identical uploads; conflicting uploads require review.
    for file in files:
        existing = [a for a in release.get('assets', []) if a['name'] == file.name]
        if existing:
            expected = 'sha256:' + hashlib.sha256(file.read_bytes()).hexdigest()
            if len(existing) != 1 or existing[0].get('digest') != expected:
                raise ValueError('Existing draft asset differs: ' + file.name)
            continue
        github(base + f'/{release["id"]}/assets?name=' + quote(file.name), 'POST', content=file.read_bytes())
    release = github(base + '/' + str(release['id']))
    return finish_draft(release, receipts(files), version)



if __name__ == '__main__':
    version = validate_publication_context(Path.cwd(), os.environ.get('GITHUB_REPOSITORY'), os.environ.get('GITHUB_REF'))
    receipt = publish(Path.cwd(), Path('dist'), os.environ['GITHUB_SHA'])
    if version.is_devrelease:
        from verify_public_dev import confirm_publication
        confirm_publication(str(version), receipt)
