# Dev174 · Lucy report summaries and conversational review

**Historical Windows package · `0.1.0a174.dev1` · MIT · Jimi Goldstein**

Changes covered report summaries, links between answers and displayed evidence, and how Lucy interprets replies to a pending review.

## What the evidence establishes

The recovered source snapshot matches every installed application file in the wheel. Its parent has the same Git tree as public Dev173. The historical focused test log recorded 434 passes and seven skips. That run was not repeated for this audit.

The matching local source has local commit ID `11f0cf176be62376a2754d70630560cccbe3fe65`. This identifier is recorded for comparison and may be absent from public GitHub history.

The original citation gives 2026-12-02. This date does not establish a GitHub publication date. [Original citations](as-delivered/) preserve the delivered text, including any obsolete links. Use the corrected record in [CFF](CITATION.cff), [BibTeX](CITATION.bib), [RIS](CITATION.ris) or [plain text](CITATION.txt).

## File identity

| Item | Value |
| --- | --- |
| Original file | `Bactologix-Dev-174-Windows.zip` |
| Bytes | 1,338,213 |
| Archive SHA-256 | `b0d5e8c10c45c34841ba9abeb0fec8bed31bfe6eac746e06384b775649bdda0a` |
| Embedded application SHA-256 | `6f1e5bd82620c35eddf706fff47600dfa97d2eb2f02b30976ad30bae6c65f99d` |
| Application files | 206 |
| Git tree ID for the application directory | `66b70156b5c8e6b4774753cdf7c66860e21340ca` |

The [manifest](manifest.json) lists the hashes and sizes of the original members. The embedded package matches the Windows bundle manifest. Its internal file list, hashes and sizes were checked against the wheel RECORD.

## Selected source files

Unchanged files link to their first archived copy. The manifest records their original paths and hashes. This selection covers general interface, reporting and assistant infrastructure.

- [bactologix/__init__.py](../174/source/__init__.py.txt)
- [bactologix/lucy_diagnostics.py](../174/source/lucy_diagnostics.py.txt)
- [bactologix/lucy_resource_status.py](../174/source/lucy_resource_status.py.txt)
- [bactologix/lucy_report_summary.py](../174/source/lucy_report_summary.py.txt)
- [bactologix/lucy_provider.py](../174/source/lucy_provider.py.txt)
- [bactologix/ui/styles.css](../174/source/ui/styles.css.txt)

## Changes from Dev173

The comparison uses public Dev173 source tree. Counts cover the application directory only. Generated metadata and citation edits count as file changes.

### Added (2)

- `bactologix/lucy_report_summary.py`
- `bactologix/lucy_report_taxonomy.py`

### Changed (14)

- `bactologix/__init__.py`
- `bactologix/data/CITATION.bib`
- `bactologix/data/CITATION.cff`
- `bactologix/data/CITATION.ris`
- `bactologix/data/CITATION.txt`
- `bactologix/data/lucy_commands.json`
- `bactologix/data/lucy_manuals.json`
- `bactologix/data/lucy_native_inventory.json`
- `bactologix/lucy_aware.py`
- `bactologix/lucy_diagnostics.py`
- `bactologix/lucy_plan_review.py`
- `bactologix/lucy_report_reader.py`
- `bactologix/ui/lucy_flow.js`
- `bactologix/ui/workspace.js`

### Removed (0)

None.

[Return to the audit index](../README.md)
