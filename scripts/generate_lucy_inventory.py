"""Regenerate Lucy's discovery inventory from the native workspace sources.

Run with Python 3.11+ and Node.js 18+ (bundled Acorn, or separately installed Acorn 8).
Use --check to verify the packaged inventory without rewriting it.
"""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PKG = Path('src/bactologix')
UI = PKG / 'ui'
DESTINATION = PKG / 'data/lucy_native_inventory.json'
BACKEND = ('ui_backend', 'isolate_actions', 'async_tasks')
GROUPS = ('backend_commands', 'ui_actions', 'ui_action_families', 'ui_fields', 'navigation', 'dialogs', 'dynamic_sites')


def location(path, node):
    return f'{path.as_posix()}:{node.lineno}'


def strings(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
        return {value for item in node.elts for value in strings(item)}
    return set()


def command_test(test, groups):
    """Match positive routing comparisons, never exclusion/permissions checks."""
    if isinstance(test, ast.BoolOp):
        return set().union(*(command_test(item, groups) for item in test.values))
    if not (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == 'kind'
            and len(test.ops) == 1 and isinstance(test.ops[0], (ast.In, ast.Eq))):
        return set()
    cmp = test.comparators[0]
    if isinstance(cmp, ast.Attribute) and isinstance(cmp.value, ast.Name) and cmp.attr == 'ACTIONS':
        return groups[cmp.value.id]
    result = strings(cmp)
    if not result:
        raise ValueError(f'Unrecognized request-routing condition at line {test.lineno}; update the extractor.')
    return result


def local_fields(node):
    is_payload = lambda n: isinstance(n, ast.Name) and n.id in {'p', 'payload'}
    if isinstance(node, ast.Subscript) and is_payload(node.value):
        return strings(node.slice)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and is_payload(node.func.value) and node.func.attr == 'get' and node.args):
        return strings(node.args[0])
    if isinstance(node, ast.Compare) and any(is_payload(c) for c in node.comparators):
        return strings(node.left)
    return set()


def python_rows(root):
    trees = {name: ast.parse((root / PKG / f'{name}.py').read_text(encoding='utf-8')) for name in BACKEND}
    groups = {}
    rows = []
    for name in ('async_tasks', 'isolate_actions'):
        path = PKG / f'{name}.py'
        assignment = next(n for n in trees[name].body if isinstance(n, ast.Assign)
                          and any(isinstance(t, ast.Name) and t.id == 'ACTIONS' for t in n.targets))
        values = strings(assignment.value.args[0])
        if not values:
            raise ValueError(f'Cannot read {name}.ACTIONS')
        groups[name] = values
        rows.extend({'kind':'backend_commands','id':v,'source':location(path, assignment)} for v in values)
    for name, tree in trees.items():
        path = PKG / f'{name}.py'
        functions = {fn.name: fn for fn in tree.body if isinstance(fn, ast.FunctionDef)}

        def visit(node, owners, active):
            if isinstance(node, ast.If):
                ids = command_test(node.test, groups)
                if ids:
                    rows.extend({'kind':'backend_commands','id':v,'source':location(path, node)} for v in ids)
                visit(node.test, ids or owners, active)
                for child in node.body:
                    visit(child, ids or owners, active)
                for child in node.orelse:
                    visit(child, owners, active)
                return
            fields = local_fields(node)
            if fields:
                rows.extend({'kind':'backend_commands','id':v,'source':location(path, node),
                             'payload_fields':sorted(fields)} for v in owners)
            if (owners and isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id.startswith('_') and node.func.id in functions and node.func.id not in active
                    and any(isinstance(arg, ast.Name) and arg.id in {'p','payload'} for arg in node.args)):
                helper = functions[node.func.id]
                for statement in helper.body:
                    visit(statement, owners, active | {node.func.id})
            for child in ast.iter_child_nodes(node):
                visit(child, owners, active)

        for fn_name in ('dispatch', 'handle_request'):
            if fn_name in functions:
                visit(functions[fn_name], set(), {fn_name})
    return rows


class Shell(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.path = path.as_posix()
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for kind, key in [('ui_actions','data-action'), ('navigation','data-nav'), ('ui_fields','id')]:
            if kind == 'ui_fields' and tag not in ('input','select','textarea'):
                continue
            if name := attrs.get(key):
                self.rows.append({'kind':kind, 'id':name, 'source':f'{self.path}:{self.getpos()[0]}',
                                  'label':attrs.get('aria-label') or attrs.get('title')})


def generate(root=ROOT):
    js_paths = sorted((root / UI).glob('*.js'))
    paths = [path.relative_to(root) for path in js_paths]
    js = subprocess.run(['node', '--expose-internals', 'scripts/lucy_ui_inventory.cjs', *(p.as_posix() for p in paths)],
                        cwd=root, check=True, capture_output=True, encoding='utf-8')
    rows = json.loads(js.stdout)
    shell_path = UI / 'shell.html'
    shell = Shell(shell_path)
    shell.feed((root / shell_path).read_text(encoding='utf-8'))
    rows.extend(shell.rows)
    rows.extend(python_rows(root))
    by_kind = {kind: defaultdict(lambda: defaultdict(set)) for kind in GROUPS}
    for row in rows:
        record = by_kind[row['kind']][row['id']]
        record['sources'].add(row['source'])
        if row.get('label'):
            record['labels'].add(row['label'])
        if row.get('backend_request'):
            record['backend_requests'].add(row['backend_request'])
        record['payload_fields'].update(row.get('payload_fields', []))
    paths += [shell_path, *(PKG / f'{name}.py' for name in BACKEND)]
    output = {
        'schema_version': 1,
        # Preserve fingerprints when Git checks out these UTF-8 source files with CRLF on Windows.
        'source_digests': {p.as_posix(): hashlib.sha256((root / p).read_text(encoding='utf-8').encode('utf-8')).hexdigest()
                           for p in sorted(paths)},
        'coverage': [
            'Build-time discovery only. A listed entry does not authorize an operation or assert availability in this workspace.',
            'Backend commands are positive native dispatch comparisons and delegated action sets. Payload fields are observed literal reads in branches/shared handlers, not required fields or an exhaustive validation schema.',
            'UI actions include named handler branches and literal rendered buttons or data-action attributes. Labels come from native source. Backend requests are possible direct calls in the native branch; indirect callbacks and runtime-only expressions have no verified target here.',
            'Runtime-matched action prefixes are separate families. Dynamic sites identify expressions that need the current rendered UI. Data-bound fields, modal variants, and native form state require live inspection.',
            'Paths and line numbers refer to UTF-8 source files identified by SHA-256 with LF line endings. Runtime permissions, validation, confirmation and execution stay with the native app.',
        ],
    }
    for group in GROUPS:
        output[group] = []
        for key, record in sorted(by_kind[group].items()):
            row = {'prefix':key.removesuffix('*')} if group == 'ui_action_families' else {'id':key}
            for field, values in sorted(record.items()):
                if values:
                    row[field] = sorted(values)
            if group == 'ui_actions':
                families = [f.removesuffix('*') for f in by_kind['ui_action_families'] if key.startswith(f.removesuffix('*'))]
                if families:
                    row['matching_prefixes'] = sorted(families)
            if group == 'navigation' and row.get('labels'):
                row['label'] = row['labels'][0]
            output[group].append(row)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Report inventory drift without writing.')
    args = parser.parse_args()
    result = generate()
    rendered = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    path = ROOT / DESTINATION
    if args.check:
        if not path.exists() or path.read_text(encoding='utf-8') != rendered:
            sys.exit('Native inventory changed. Run python scripts/generate_lucy_inventory.py and review the result.')
    else:
        path.write_text(rendered, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
