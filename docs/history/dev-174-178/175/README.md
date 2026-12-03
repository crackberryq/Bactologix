# Dev175 · Screen readings and workspace management

**Historical Windows package · `0.1.0a175.dev1` · MIT · Jimi Goldstein**

The file comparison shows changes in screen readings, sample registration, storage management, database records and the Lucy catalogue.

## What the evidence establishes

The package preserves the application files. The original repository commit, full test tree and CI run have not been established.

No original commit ID is asserted for this version.

The original citation gives 2026-12-03. This date does not establish a GitHub publication date. [Original citations](as-delivered/) preserve the delivered text, including any obsolete links. Use the corrected record in [CFF](CITATION.cff), [BibTeX](CITATION.bib), [RIS](CITATION.ris) or [plain text](CITATION.txt).

## File identity

| Item | Value |
| --- | --- |
| Original file | `Bactologix-Dev-175-Windows.zip` |
| Bytes | 1,360,467 |
| Archive SHA-256 | `961f2e7bd423cc93dfe1bde77d16c579f552b02fcff432aee57369df51177e4e` |
| Embedded application SHA-256 | `d6039158e14a5012c000f0c58fdc2c2bb90a783e8444e52d6de4871caf3fa501` |
| Application files | 210 |
| Git tree ID for the application directory | `06eaa9600a6ea089bf02672e6814dd0e459e80e3` |

The [manifest](manifest.json) lists the hashes and sizes of the original members. The embedded package matches the Windows bundle manifest. Its internal file list, hashes and sizes were checked against the wheel RECORD.

## Selected source files

Unchanged files link to their first archived copy. The manifest records their original paths and hashes. This selection covers general interface, reporting and assistant infrastructure.

- [bactologix/__init__.py](../175/source/__init__.py.txt)
- [bactologix/lucy_diagnostics.py](../174/source/lucy_diagnostics.py.txt)
- [bactologix/lucy_screen_read.py](../175/source/lucy_screen_read.py.txt)
- [bactologix/lucy_resource_status.py](../174/source/lucy_resource_status.py.txt)
- [bactologix/lucy_report_summary.py](../174/source/lucy_report_summary.py.txt)
- [bactologix/lucy_provider.py](../174/source/lucy_provider.py.txt)
- [bactologix/ui/styles.css](../175/source/ui/styles.css.txt)

## Changes from Dev174

The comparison uses previous packaged application files. Counts cover the application directory only. Generated metadata and citation edits count as file changes.

### Added (4)

- `bactologix/data/lucy_screen_readings.json`
- `bactologix/lucy_sample_registration.py`
- `bactologix/lucy_sample_scan.py`
- `bactologix/lucy_screen_read.py`

### Changed (22)

- `bactologix/__init__.py`
- `bactologix/data/CITATION.bib`
- `bactologix/data/CITATION.cff`
- `bactologix/data/CITATION.ris`
- `bactologix/data/CITATION.txt`
- `bactologix/data/lucy_commands.json`
- `bactologix/data/lucy_features.json`
- `bactologix/data/lucy_manuals.json`
- `bactologix/data/lucy_native_inventory.json`
- `bactologix/database_builder.py`
- `bactologix/factory_reset.py`
- `bactologix/lucy_actions.py`
- `bactologix/lucy_catalog.py`
- `bactologix/lucy_knowledge.py`
- `bactologix/lucy_plan_catalogue.py`
- `bactologix/reference_catalog.py`
- `bactologix/sequences.py`
- `bactologix/storage_cleanup.py`
- `bactologix/ui/lucy_controls.js`
- `bactologix/ui/lucy_flow.js`
- `bactologix/ui/styles.css`
- `bactologix/ui/workspace.js`

### Removed (0)

None.

[Return to the audit index](../README.md)
