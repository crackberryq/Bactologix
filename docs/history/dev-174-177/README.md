# Bactologix Dev174–177

These four Windows packages document Lucy’s development after [Dev173](https://github.com/crackberryq/Bactologix/releases/tag/dev-v0.1.0a173.dev1). Each version has its own commit, archive manifest and citation. The records preserve the order of the offline work. The commit dates describe when we documented it.

| Version | What changed | Application files | Entries checked inside the wheel |
| --- | --- | ---: | ---: |
| [Dev174](174/) | Lucy summarizes reports and keeps track of pending reviews | 206 | 212 |
| [Dev175](175/) | Lucy reads more of the current screen and workspace | 210 | 216 |
| [Dev176](176/) | A screen map links controls to recorded interface scenarios | 213 | 219 |
| [Dev177](177/) | Lucy shows more workspace and job information | 221 | 227 |

## What we verified

On 3 December 2026 we compared all four supplied ZIPs with the saved manifests. Each archive matched its SHA-256. We checked all 52 outer entries, all 874 entries inside the four wheels, and every wheel’s internal RECORD. The package version, application version and offline help version agreed in each build.

These checks establish which files were present. They do not establish a Windows installation result, a public release date or a complete test history. The version pages distinguish original source evidence from later reconstructions. This directory contains selected source excerpts and metadata. It has no installers and creates no entry in the desktop updater.

## Citing a version

Use the citation beside that version’s manifest and include the archive SHA-256. The original citation files are preserved under `as-delivered/` because some of their release links could not be verified. The original ZIPs remain unchanged.

## Checking a local copy

From this directory, use Python 3 to check the record, compare an archive by content even if its filename changed, and run the verifier tests.

```text
python verify.py --check-index
python verify.py "path/to/original.zip"
python -B test_verify.py
```

The verifier reads the archives without installing or running the application.
