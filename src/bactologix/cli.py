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
    args = parser.parse_args()
    if args.command == 'catalogue':
        from . import lucy_catalog as catalogue
        if args.json or args.tools:
            print(json.dumps(catalogue.export() if args.json else catalogue.tool_schemas(), indent=2, ensure_ascii=False))
        elif args.search is not None:
            ids = catalogue.search(args.search)
            if not ids:
                parser.exit(1, f'No catalogue entries match “{args.search}”.\n')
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
    if args.json or args.tools or args.search is not None or args.detail is not None:
        parser.error('Use catalogue with --json, --tools, --search or --detail.')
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
