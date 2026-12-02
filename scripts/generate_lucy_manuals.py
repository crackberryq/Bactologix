#!/usr/bin/env python3
"""Build the packaged, offline Bactologix operator manual index."""
import argparse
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
    rows = [section for p in paths for section in sections(p.relative_to(ROOT).as_posix(),p.read_text(encoding='utf-8'))]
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
