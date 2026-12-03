"""Check historical files against a trusted copy of this GitHub record.

Run python verify.py --check-index to verify the files listed in SHA256SUMS.
Pass one or more ZIP paths to verify those archives, even if they were renamed.
No archive files are extracted or executed. A match establishes byte identity
with the record. It cannot establish authorship or a public release date.
"""
import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_name(name):
    require(name and not any(c in name for c in ("\\", ":", "\0", "\n", "\r"))
            and all(p not in ("", ".", "..") for p in name.split("/")),
            f"Unsafe or ambiguous path {name!r}")
    return name


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_index(root):
    listed = set()
    for row in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", row)
        require(match, f"Invalid checksum entry {row!r}")
        expected, name = match.groups()
        path = root / safe_name(name)
        require(name != "SHA256SUMS" and name not in listed, f"Unexpected index entry {name}")
        require(path.resolve() == path and path.is_file(), f"Missing or linked record {name}")
        require(digest(path.read_bytes()) == expected, f"Checksum mismatch for {name}")
        listed.add(name)
    require(listed, "Empty checksum index")
    for path in root.glob("[0-9]*/manifest.json"):
        require(path.relative_to(root).as_posix() in listed, f"Unlisted manifest {path}")
    return len(listed)


def match_bytes(data, expected, name):
    require(len(data) == expected["size_bytes"], f"Wrong size for {name}")
    require(digest(data) == expected["sha256"], f"Wrong SHA-256 for {name}")


def check_members(data, expected):
    files = {}
    with ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            name = safe_name(entry.orig_filename)
            require(not stat.S_ISLNK(entry.external_attr >> 16), f"Linked ZIP member {name}")
            require(name not in files, f"Duplicate ZIP member {name}")
            require(name in expected, f"Unexpected ZIP member {name}")
            require(entry.file_size == expected[name]["size_bytes"], f"Wrong size for {name}")
            files[name] = archive.read(entry)
            match_bytes(files[name], expected[name], name)
    require(files.keys() == expected.keys(), f"Missing ZIP members {sorted(expected.keys() - files.keys())}")
    return files


def check_record(files):
    records = [p for p in files if p.endswith(".dist-info/RECORD")]
    require(len(records) == 1, "Expected one wheel RECORD")
    record = records[0]
    seen = set()
    for row in csv.reader(io.StringIO(files[record].decode("utf-8"), newline=""), strict=True):
        require(len(row) == 3, "Malformed wheel RECORD row")
        name, checksum, size = row
        require(name in files and name not in seen, f"Unknown or duplicate RECORD member {name}")
        seen.add(name)
        expected = length = ""
        if name != record:
            data = files[name]
            raw = hashlib.sha256(data).digest()
            expected = "sha256=" + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
            length = str(len(data))
        require((checksum, size) == (expected, length), f"RECORD mismatch for {name}")
    require(seen == files.keys(), "Wheel RECORD omits one or more members")


def verify(path, root):
    data = path.read_bytes()
    actual = digest(data)
    matches = []
    for item in sorted(root.glob("[0-9]*/manifest.json")):
        manifest = json.loads(item.read_text(encoding="utf-8"))
        if manifest["archive"]["sha256"] == actual:
            matches.append(manifest)
    require(len(matches) == 1, f"Expected one manifest matching SHA-256 {actual}, found {len(matches)}")
    manifest = matches[0]
    match_bytes(data, manifest["archive"], path.name)
    files = check_members(data, manifest["members"])
    wheel = manifest["wheel"]
    names = [name for name in files if name.endswith(".whl")]
    require(names == ([wheel["name"]] if wheel else []), "Unexpected wheel inventory")
    detail = f"{len(files)} ZIP members"
    if wheel:
        payload = files[wheel["name"]]
        match_bytes(payload, wheel, wheel["name"])
        contents = check_members(payload, wheel["members"])
        check_record(contents)
        detail += f", {len(contents)} wheel members and RECORD"
    return f"{manifest['archive']['name']} ({detail})"


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-index", action="store_true", help="Check the published SHA256SUMS entries")
    parser.add_argument("archives", nargs="*", type=Path)
    args = parser.parse_args(argv)
    if not args.archives and not args.check_index:
        parser.error("Supply ZIP paths, --check-index, or both")
    failed = False
    if args.check_index:
        try:
            print(f"PASS  {check_index(root)} listed record files")
        except (OSError, ValueError) as exc:
            print(f"FAIL  SHA256SUMS  {exc}", file=sys.stderr)
            return 1
    for path in args.archives:
        try:
            print(f"PASS  {path} matches {verify(path, root)}")
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, BadZipFile, csv.Error, EOFError) as exc:
            print(f"FAIL  {path}  {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
