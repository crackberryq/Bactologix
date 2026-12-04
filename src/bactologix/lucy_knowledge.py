"""Export the installed Lucy catalogue and guidance as portable JSON."""
import argparse
from copy import deepcopy
from importlib.resources import files
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import __version__, lucy_catalog
from .lucy_plan_catalogue import SEMANTIC
from .lucy_plan_tools import catalogue
from .lucy_plan_routes import NATIVE_GOAL_ROUTES, native_view_effects


# This explicit list keeps the export independent of workspace files,
# environment variables, conversation history and the selected provider.
SOURCES = (
    'lucy_commands.json',
    'lucy_features.json',
    'lucy_screen_readings.json',
    'lucy_screen_map.json',
    'lucy_manuals.json',
    'lucy_native_inventory.json',
    'lucy_assembly_guidance.json',
)


def pack():
    """Build a provider-independent snapshot from the packaged resources."""
    data = files(__package__).joinpath('data')
    return {
        'format': 'bactologix-lucy-knowledge',
        'schema_version': 1,
        'bactologix_version': __version__,
        'description': (
            'Command examples and native controls describe Bactologix capabilities. '
            'command_to_adapter maps catalogue IDs to reviewed plan actions. '
            'adapters defines their parameters and effects. Lucy checks availability '
            'and validates each proposed action against the live workspace. '
            'Manual sections carry source paths and release-specific guidance. The screen map includes static display '
            'and control sites and a separate set of observed browser scenarios. Use the nested map app_version for historical source and browser evidence.'
        ),
        'resources': {
            name: json.loads(data.joinpath(name).read_text(encoding='utf-8'))
            for name in SOURCES
        },
        'command_to_adapter': dict(SEMANTIC),
        'native_goal_routes': deepcopy(NATIVE_GOAL_ROUTES),
        'native_view_effects': native_view_effects(),
        'native_action_access': {key: dict(row['native_access']) for key, row in lucy_catalog.native_catalogue().items()
                                 if key.startswith('ui:')},
        'adapters': deepcopy(catalogue()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Destination JSON file')
    target = parser.parse_args(argv).output
    content = json.dumps(pack(), ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        temporary = Path(temp.name)
    try:
        temporary.write_text(content, encoding='utf-8')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
