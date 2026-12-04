#!/usr/bin/env python3
"""Build the packaged, offline Bactologix operator manual index."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from bactologix import __version__
from bactologix.lucy_manuals import DOC_ROOTS, INDEX, ROOT_MANUALS, _manual, sections


def render():
    paths = [ROOT / name for name in (*ROOT_MANUALS,'compatibility/README.md') if (ROOT/name).is_file()]
    paths += [p for folder in DOC_ROOTS for p in sorted((ROOT/folder).rglob('*'))
              if p.is_file() and not p.is_symlink() and _manual(p.relative_to(ROOT).as_posix())]
    # The recovered checkout has two older documentation files. Retain the
    # shipped sections only while those exact older files are present. An
    # updated canonical document immediately supersedes the fallback.
    backup = json.loads((ROOT/'scripts/lucy_recovered_manuals.json').read_text(encoding='utf-8'))
    rows = []
    for path in paths:
        name = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding='utf-8')
        saved = backup['files'].get(name)
        if saved and hashlib.sha256(text.encode()).hexdigest() == saved['older_checkout_sha256']:
            rows.extend(dict(row, source_version=backup['version']) for row in saved['sections'])
        else:
            rows.extend(sections(name, text))
    return json.dumps({'version':__version__, 'sections':rows},ensure_ascii=False,indent=1)+'\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    content = render()
    if args.check:
        if not INDEX.is_file() or content != INDEX.read_text(encoding='utf-8'):
            sys.exit('Lucy manual index is stale. Run scripts/generate_lucy_manuals.py.')
    else:
        INDEX.write_text(content,encoding='utf-8')
