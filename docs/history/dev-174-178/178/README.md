# Dev178 · Lucy conversation, accessibility and local resource checks

**Source preview · `0.1.0a178.dev1` · MIT · Jimi Goldstein**

The preview covers dialogue context, accessible controls and readings, local resource checks, and optional review of a cloud question.

## What the evidence establishes

The original delivery contained two patches and two text documents. Both patches match the corresponding Git diffs byte for byte. The historical focused test report recorded 168 passes, one skip and one failure. The skipped browser check passed separately. A catalogue reference test also failed on the recovered baseline because historical test files were missing. There is no verified Dev178 installer in this record.

The preview based on the reconstruction has local commit ID `365598c57d158fbf221a302b18005df76d631ce9`. This identifier is recorded for comparison and may be absent from public GitHub history.

The original citation gives 2026-12-03. This date does not establish a GitHub publication date. [Original citations](as-delivered/) preserve the delivered text, including any obsolete links. Use the corrected record in [CFF](CITATION.cff), [BibTeX](CITATION.bib), [RIS](CITATION.ris) or [plain text](CITATION.txt).

## File identity

| Item | Value |
| --- | --- |
| Original file | `Lucy-178-Source-Update.zip` |
| Bytes | 90,630 |
| Archive SHA-256 | `74c3a265555e5d332fef8b42d833432a981f57b57eca17382ee279cc278164ad` |
| Application files | 223 |
| Git tree ID for the application directory | `13b63d1f4a0267d501bb86d2e90e99f04dd5c720` |

The [manifest](manifest.json) lists the hashes and sizes of the original members. The preview file inventory describes the matching checkout. The patches omit `CHANGELOG.md`, `scripts/generate_lucy_manuals.py`, `scripts/lucy_recovered_manuals.json`, `src/bactologix/data/lucy_manuals.json`.

## Selected source files

Unchanged files link to their first archived copy. The manifest records their original paths and hashes. This selection covers general interface, reporting and assistant infrastructure.

- [bactologix/__init__.py](../178/source/__init__.py.txt)
- [bactologix/lucy_diagnostics.py](../178/source/lucy_diagnostics.py.txt)
- [bactologix/lucy_screen_read.py](../178/source/lucy_screen_read.py.txt)
- [bactologix/lucy_screen_map.py](../178/source/lucy_screen_map.py.txt)
- [bactologix/lucy_resource_status.py](../174/source/lucy_resource_status.py.txt)
- [bactologix/lucy_workspace_reads.py](../178/source/lucy_workspace_reads.py.txt)
- [bactologix/lucy_capacity.py](../178/source/lucy_capacity.py.txt)
- [bactologix/lucy_report_summary.py](../174/source/lucy_report_summary.py.txt)
- [bactologix/lucy_provider.py](../178/source/lucy_provider.py.txt)
- [bactologix/ui/styles.css](../178/source/ui/styles.css.txt)

## Changes from Dev177

The comparison uses previous packaged application files. Counts cover the application directory only. Generated metadata and citation edits count as file changes.

### Added (2)

- `bactologix/lucy_capacity.py`
- `bactologix/lucy_workspace_reads.py`

### Changed (32)

- `bactologix/__init__.py`
- `bactologix/data/CITATION.bib`
- `bactologix/data/CITATION.cff`
- `bactologix/data/CITATION.ris`
- `bactologix/data/CITATION.txt`
- `bactologix/data/lucy_commands.json`
- `bactologix/data/lucy_manuals.json`
- `bactologix/data/lucy_native_inventory.json`
- `bactologix/data/lucy_screen_readings.json`
- `bactologix/isolate_assistant.py`
- `bactologix/lucy_actions.py`
- `bactologix/lucy_catalog.py`
- `bactologix/lucy_connection.py`
- `bactologix/lucy_control_planner.py`
- `bactologix/lucy_diagnostics.py`
- `bactologix/lucy_knowledge.py`
- `bactologix/lucy_native_guided.py`
- `bactologix/lucy_plan_catalogue.py`
- `bactologix/lucy_plan_model.py`
- `bactologix/lucy_plan_review.py`
- `bactologix/lucy_provider.py`
- `bactologix/lucy_report_reader.py`
- `bactologix/lucy_sample_inventory.py`
- `bactologix/lucy_screen_map.py`
- `bactologix/lucy_screen_read.py`
- `bactologix/lucy_workspace.py`
- `bactologix/notifications.py`
- `bactologix/ui/lucy_controls.js`
- `bactologix/ui/lucy_flow.js`
- `bactologix/ui/styles.css`
- `bactologix/ui/workspace.js`
- `bactologix/ui_backend.py`

### Removed (0)

None.

[Return to the audit index](../README.md)
