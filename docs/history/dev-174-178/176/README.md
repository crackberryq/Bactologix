# Dev176 · Screen map and recorded interface scenarios

**Historical Windows package · `0.1.0a176.dev1` · MIT · Jimi Goldstein**

The package added a screen map and scenario records. It also changed the command catalogue, command-line interface and review display code.

## What the evidence establishes

The package preserves the application files. The original repository commit, full test tree and CI run have not been established. A packaged scenario list alone cannot establish that a browser test passed.

No original commit ID is asserted for this version.

The original citation gives 2026-12-03. This date does not establish a GitHub publication date. [Original citations](as-delivered/) preserve the delivered text, including any obsolete links. Use the corrected record in [CFF](CITATION.cff), [BibTeX](CITATION.bib), [RIS](CITATION.ris) or [plain text](CITATION.txt).

## File identity

| Item | Value |
| --- | --- |
| Original file | `Bactologix-Dev-176-Windows.zip` |
| Bytes | 1,846,523 |
| Archive SHA-256 | `7e980a760c86b673bfb9d192ee513ffdb579a2cee8ae032e9e4582aac4e45d39` |
| Embedded application SHA-256 | `52b6b522114630e5557ab4777a3ff1b8f440c14d04a67ce2832e7ecc6a91661d` |
| Application files | 213 |
| Git tree ID for the application directory | `8e81325bfedebd0070bf40809d435641d61d13da` |

The [manifest](manifest.json) lists the hashes and sizes of the original members. The embedded package matches the Windows bundle manifest. Its internal file list, hashes and sizes were checked against the wheel RECORD.

## Selected source files

Unchanged files link to their first archived copy. The manifest records their original paths and hashes. This selection covers general interface, reporting and assistant infrastructure.

- [bactologix/__init__.py](../176/source/__init__.py.txt)
- [bactologix/lucy_diagnostics.py](../174/source/lucy_diagnostics.py.txt)
- [bactologix/lucy_screen_read.py](../175/source/lucy_screen_read.py.txt)
- [bactologix/lucy_screen_map.py](../176/source/lucy_screen_map.py.txt)
- [bactologix/lucy_resource_status.py](../174/source/lucy_resource_status.py.txt)
- [bactologix/lucy_report_summary.py](../174/source/lucy_report_summary.py.txt)
- [bactologix/lucy_provider.py](../174/source/lucy_provider.py.txt)
- [bactologix/ui/styles.css](../175/source/ui/styles.css.txt)

## Changes from Dev175

The comparison uses previous packaged application files. Counts cover the application directory only. Generated metadata and citation edits count as file changes.

### Added (3)

- `bactologix/data/lucy_screen_map.json`
- `bactologix/data/lucy_screen_scenarios.json`
- `bactologix/lucy_screen_map.py`

### Changed (10)

- `bactologix/__init__.py`
- `bactologix/cli.py`
- `bactologix/data/CITATION.bib`
- `bactologix/data/CITATION.cff`
- `bactologix/data/CITATION.ris`
- `bactologix/data/CITATION.txt`
- `bactologix/data/lucy_manuals.json`
- `bactologix/lucy_catalog.py`
- `bactologix/lucy_knowledge.py`
- `bactologix/medaka_review.py`

### Removed (0)

None.

[Return to the audit index](../README.md)
