from __future__ import annotations
import argparse
import json
import os
from . import __version__
from .store import Store, workspace


def main():
    parser = argparse.ArgumentParser(description="Bactologix — local HybAs AWARE and BaSIS AWARE workspace")
    parser.add_argument("command", nargs="?", choices=["serve", "doctor", "smoke-test", "jobs", "catalogue"], default="serve")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--home", help="Workspace directory (default: platform user data directory)")
    parser.add_argument("--port", type=int, help="Listen port (default: first available port from 8501)")
    parser.add_argument("--host", help="Listen address (default: local loopback, or the current WSL address)")
    parser.add_argument('--desktop-control', help=argparse.SUPPRESS)
    parser.add_argument('--desktop-session', help=argparse.SUPPRESS)
    launch = parser.add_mutually_exclusive_group()
    launch.add_argument("--app-window", action="store_true", help="Open an installed Chrome/Edge/Chromium app-style window; fall back to the regular browser")
    launch.add_argument("--browser", action="store_true", help="Open in the regular browser instead of the default app window")
    launch.add_argument("--no-browser", action="store_true", help="Start the app without opening a browser")
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--json', action='store_true', help='Export the complete versioned command catalogue')
    options.add_argument('--tools', action='store_true', help='Export function schemas for Lucy’s bound model routes')
    options.add_argument('--search', metavar='WORDS', help='Find matching catalogue entries')
    options.add_argument('--detail', metavar='ID', help='Show one catalogue entry')
    options.add_argument('--coverage', action='store_true', help='Show inventory counts grouped by type and coverage evidence')
    parser.add_argument('--type', dest='entry_type', metavar='TYPE', help='Limit catalogue browsing or search to one entry type')
    parser.add_argument('--area', metavar='AREA', help='Limit catalogue browsing or search to one application area')
    parser.add_argument('--screen-map', action='store_true', help='Browse the detailed source map and browser evidence')
    parser.add_argument('--offset', type=int, default=0, help='Offset into a screen-map result list')
    args = parser.parse_args()
    if args.command == 'catalogue':
        from . import lucy_catalog as catalogue
        if args.screen_map:
            from . import lucy_screen_map
            group = lucy_screen_map.group_name(args.entry_type or '')
            if args.tools or (group and group not in lucy_screen_map.GROUPS):
                parser.error('Screen map types are ' + ', '.join(lucy_screen_map.GROUPS) + '.')
            if args.offset < 0 or ((group or args.area or args.offset) and (args.coverage or args.detail is not None or args.json)):
                parser.error('Use a nonnegative offset and screen-map filters only with browsing or search.')
            if args.json:
                print(json.dumps(lucy_screen_map.data(), ensure_ascii=False))
            elif args.detail is not None:
                detail = lucy_screen_map.describe(args.detail)
                if detail is None:
                    parser.exit(1, 'No screen map entry matches that ID.\n')
                print(detail)
            elif args.coverage or (args.search is None and not (args.area or group or args.offset)):
                print(lucy_screen_map.summary())
            else:
                result, following = lucy_screen_map.page(args.search or '', args.area or '', group, args.offset, 25)
                print(result)
                if following is not None:
                    print(f'Continue with --offset {following}.')
            return
        if args.offset:
            parser.error('Use --screen-map to page through source-map results.')
        group = catalogue.group_for(args.entry_type) if args.entry_type else ''
        if args.entry_type and group is None:
            parser.error('Unknown catalogue type. Choose ' + ', '.join(catalogue.TYPE_NAMES) + '.')
        if args.area and not any(area.casefold() == args.area.casefold() for area in catalogue.areas()):
            parser.error('Unknown catalogue area. Choose ' + ', '.join(catalogue.areas()) + '.')
        if (group or args.area) and (args.json or args.tools or args.detail is not None or args.coverage):
            parser.error('Use --type and --area when browsing the catalogue or with --search.')
        if args.json or args.tools:
            print(json.dumps(catalogue.export() if args.json else catalogue.tool_schemas(), indent=2, ensure_ascii=False))
        elif args.coverage:
            print(catalogue.coverage_text())
        elif args.search is not None or group or args.area:
            filters = {'group': group, 'area': args.area or ''}
            ids = catalogue.search(args.search, **filters) if args.search is not None else catalogue.browse(**filters)
            if not ids:
                parser.exit(1, 'No catalogue entries match the requested search or filters.\n')
            for entry in ids:
                print(catalogue.entry_heading(entry))
        elif args.detail is not None:
            entry = args.detail.casefold()
            if not catalogue.has_entry(entry):
                parser.exit(1, catalogue.describe(entry) + '\n')
            print(catalogue.describe(entry))
        else:
            print(catalogue.overview())
        return
    if args.json or args.tools or args.search is not None or args.detail is not None or args.entry_type or args.area or args.coverage or args.screen_map or args.offset:
        parser.error('Use the catalogue command for inventory, coverage and tool options.')
    if bool(args.desktop_control) != bool(args.desktop_session):
        parser.error('Desktop control directory and session identity must be supplied together.')
    from .channels import application_guard, current, environment
    application_guard()
    home = workspace(args.home)
    os.environ["BACTOLOGIX_HOME"] = str(home)
    store = Store(home)
    os.environ.update(environment(home))
    if current() == "dev":
        os.environ["BACTOLOGIX_DEV_HOME"] = str(home)
    from .engine import doctor, enqueue
    if args.command == "doctor":
        print(json.dumps(doctor(store), indent=2))
    elif args.command == "jobs":
        print(json.dumps(store.jobs(), indent=2))
    elif args.command == "smoke-test":
        print(enqueue(store, "smoke", {}))
    else:
        from .launcher import serve
        try:
            desktop = {'desktop_control': args.desktop_control, 'desktop_session': args.desktop_session} if args.desktop_control else {}
            code = serve(home, args.host, args.port, browser=not args.no_browser, **desktop, **({"app_window": False} if args.browser else {"app_window": True} if args.app_window else {}))
        except (OSError, ValueError) as exc:
            parser.exit(1, f"Bactologix could not start: {exc}\n")
        raise SystemExit(code)


if __name__ == "__main__":
    main()
