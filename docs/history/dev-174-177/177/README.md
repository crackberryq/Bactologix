# Dev177 · Lucy workspace coverage and job visibility

**Historical Windows package · `0.1.0a177.dev1` · MIT · Jimi Goldstein**

Changes span workspace navigation, job visibility, output listings, queue handling, chat diagnostics and the command catalogue.

## What the evidence establishes

A later reconstruction matches every packaged application file. It uses older repository tooling. Its commit ID identifies the reconstruction. The original development commit and corresponding CI history remain unknown.

The later reconstruction from the package has local commit ID `04060eb262d901f10ad7acd60f0ced06de53fd33`. This identifier is recorded for comparison and may be absent from public GitHub history.

The original citation gives 2026-12-03. This date does not establish a GitHub publication date. [Original citations](as-delivered/) preserve the delivered text, including any obsolete links. Use the corrected record in [CFF](CITATION.cff), [BibTeX](CITATION.bib), [RIS](CITATION.ris) or [plain text](CITATION.txt).

## File identity

| Item | Value |
| --- | --- |
| Original file | `Bactologix-Dev-177-Windows.zip` |
| Bytes | 1,873,830 |
| Archive SHA-256 | `d89cc8d96bb53f6574c3d2b2a282e382dbe7a5633035d11a827dae202473577a` |
| Embedded application SHA-256 | `a96fbd66717d442ccfcb3564140b55163a8c964115d78e115bdf83b4e100fa9c` |
| Application files | 221 |
| Git tree ID for the application directory | `89922104c37845bd4511f7227d472cd796af93a0` |

The [manifest](manifest.json) lists the hashes and sizes of the original members. The embedded package matches the Windows bundle manifest. Its internal file list, hashes and sizes were checked against the wheel RECORD.

## Selected source files

Unchanged files link to their first archived copy. The manifest records their original paths and hashes. This selection covers general interface, reporting and assistant infrastructure.

- [bactologix/__init__.py](../177/source/__init__.py.txt)
- [bactologix/lucy_diagnostics.py](../177/source/lucy_diagnostics.py.txt)
- [bactologix/lucy_screen_read.py](../177/source/lucy_screen_read.py.txt)
- [bactologix/lucy_screen_map.py](../176/source/lucy_screen_map.py.txt)
- [bactologix/lucy_resource_status.py](../174/source/lucy_resource_status.py.txt)
- [bactologix/lucy_report_summary.py](../174/source/lucy_report_summary.py.txt)
- [bactologix/lucy_provider.py](../174/source/lucy_provider.py.txt)
- [bactologix/ui/styles.css](../175/source/ui/styles.css.txt)

## Changes from Dev176

The comparison uses previous packaged application files. Counts cover the application directory only. Generated metadata and citation edits count as file changes.

### Added (8)

- `bactologix/lucy_job_outputs.py`
- `bactologix/lucy_management_intent.py`
- `bactologix/lucy_plan_builds.py`
- `bactologix/lucy_plan_jobs.py`
- `bactologix/lucy_plan_routes.py`
- `bactologix/lucy_plan_visibility.py`
- `bactologix/lucy_view_routes.py`
- `bactologix/lucy_workspace_commands.py`

### Changed (28)

- `bactologix/__init__.py`
- `bactologix/data/CITATION.bib`
- `bactologix/data/CITATION.cff`
- `bactologix/data/CITATION.ris`
- `bactologix/data/CITATION.txt`
- `bactologix/data/lucy_commands.json`
- `bactologix/data/lucy_manuals.json`
- `bactologix/data/lucy_native_inventory.json`
- `bactologix/data/lucy_screen_map.json`
- `bactologix/data/lucy_screen_readings.json`
- `bactologix/data/lucy_screen_scenarios.json`
- `bactologix/lucy_actions.py`
- `bactologix/lucy_catalog.py`
- `bactologix/lucy_diagnostics.py`
- `bactologix/lucy_knowledge.py`
- `bactologix/lucy_plan_catalogue.py`
- `bactologix/lucy_plan_model.py`
- `bactologix/lucy_plan_native.py`
- `bactologix/lucy_plan_review.py`
- `bactologix/lucy_plan_settings.py`
- `bactologix/lucy_plan_tools.py`
- `bactologix/lucy_screen_read.py`
- `bactologix/queue.py`
- `bactologix/runs.py`
- `bactologix/storage_cleanup.py`
- `bactologix/ui/lucy_controls.js`
- `bactologix/ui/lucy_flow.js`
- `bactologix/ui/workspace.js`

### Removed (0)

None.

[Return to the audit index](../README.md)
