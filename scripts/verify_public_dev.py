"""Check public Dev release metadata without downloading assets or changing a workspace."""
import argparse
from http.client import HTTPException
from pathlib import Path
import re
import sys
import time

from packaging.version import Version

# Use this checkout's updater rules, even on a machine with an older installation.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bactologix import __version__, catalog, updates

WINDOWS = ("Bactologix-Dev-Windows.zip", "Bactologix-Dev-Setup.exe")


def check(version, windows=True):
    parsed = Version(version)
    if not parsed.is_devrelease or str(parsed) != version:
        raise ValueError("Supply the full canonical development version, such as 0.1.0a173.dev1.")
    tag = "dev-v" + version
    # A direct tag URL can exist even when the public list does not offer an update.
    releases = catalog.pages(f"repos/{updates.REPO}/releases")
    matches = [r for r in releases if r.get("tag_name") == tag]
    if len(matches) != 1:
        raise ValueError(f"Expected one {tag} in the public updater listing. Found {len(matches)}.")
    release = matches[0]
    if release.get("draft") or not release.get("published_at"):
        raise ValueError(f"{tag} has no confirmed public publication date or is still a draft.")
    record = updates.release_record(release)
    if not record or not record["available"] or not record["asset_id"]:
        raise ValueError(f"The updater cannot use Bactologix-Dev-{version}.whl. "
                         "Check its name, ID, upload status, URL, size and SHA-256 metadata.")
    if windows:
        for name in WINDOWS:
            assets = [a for a in release.get("assets", []) if a.get("name") == name]
            item = assets[0] if len(assets) == 1 else {}
            url = f"https://github.com/{updates.REPO}/releases/download/{tag}/{name}"
            if (item.get("state") != "uploaded" or item.get("browser_download_url") != url
                    or item.get("size", 0) <= 0
                    or not re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("digest") or "")):
                raise ValueError(f"Windows asset metadata is missing, duplicated or invalid for {name}.")
    return record


def confirm_publication(version, expected, delays=(3, 7, 15, 30)):
    """Allow GitHub time to refresh its public listing. Never publish or retry an upload."""
    for attempt in range(len(delays) + 1):
        try:
            found = check(version)
            if any(found[key] != expected[key] for key in ("id", "asset_id", "sha256", "size")):
                raise ValueError("The listed update differs from the publisher receipt.")
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as exc:
            if attempt == len(delays):
                raise RuntimeError(
                    f"GitHub may already have the release. Public visibility is unverified. {exc}"
                ) from exc
            time.sleep(delays[attempt])
        else:
            print(f"Verified in the public Bactologix Dev update list: {found['url']}")
            return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", default=__version__, help="Defaults to this checkout's version")
    parser.add_argument("--app-only", action="store_true", help="Skip the Windows ZIP and Setup EXE checks")
    args = parser.parse_args(argv)
    try:
        record = check(args.version, windows=not args.app_only)
    except (OSError, HTTPException) as exc:
        print(f"Could not reach the public release listing. Publication is unverified. {exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Release check failed. {exc}", file=sys.stderr)
        return 1
    print(f"{record['tag']} was listed publicly on {record['published_at']}.")
    print(record["url"])
    print("The Dev updater accepts the published wheel metadata.")
    if not args.app_only:
        print("The Windows ZIP and Setup EXE are listed with SHA-256 metadata.")
    print("No asset contents or installations were tested.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
