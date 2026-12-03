# Bactologix Dev174–178 history

On 3 December 2026 we compared four historical Windows packages and one Lucy source preview with the available source history. [Dev173](https://github.com/crackberryq/Bactologix/releases/tag/dev-v0.1.0a173.dev1) was the most recent public Dev release we could verify at the time of the audit.

Each row links to the original filename, file hashes, comparison with the preceding version, source evidence and corrected citations. The numbers in the final column count files in the application directory. The Dev173 baseline is [the published source tree](https://github.com/crackberryq/Bactologix/tree/afcdf86bd41d249a1548383241abb6d8625b4705/src/bactologix). The last comparison uses the Dev178 preview checkout.

| Version | Evidence recovered | Main changes | Files | Added / changed / removed |
| --- | --- | --- | ---: | ---: |
| [Dev174](174/) | Historical Windows package | Lucy report summaries and conversational review | 206 | 2 / 14 / 0 |
| [Dev175](175/) | Historical Windows package | Screen readings and workspace management | 210 | 4 / 22 / 0 |
| [Dev176](176/) | Historical Windows package | Screen map and recorded interface scenarios | 213 | 3 / 10 / 0 |
| [Dev177](177/) | Historical Windows package | Lucy workspace coverage and job visibility | 221 | 8 / 28 / 0 |
| [Dev178](178/) | Source preview | Lucy conversation, accessibility and local resource checks | 223 | 2 / 32 / 0 |

## What is public here

The records preserve the identity of every original ZIP member and every embedded application package member. They include selected general Lucy interface, reporting, resource and diagnostic source files under the [MIT license](LICENSE). Names ending in `.txt` identify archival copies. Their contents match the source bytes. A repeated file links to its first copy.

This is a partial source archive. Full workflow automation code, installers and private conversation logs are outside its scope. Hashes let someone who has an original file verify its identity. They cannot reconstruct an absent file, establish authorship or prove that a build was publicly distributed. This archive creates no application release or updater entry.

### Source history

- Dev174 has a matching local source snapshot. Its parent has the same file tree as the published Dev173 commit.
- Dev175 and Dev176 have verified application files inside the Windows packages. Their original development commits and complete test histories remain unverified.
- Dev177 has a matching reconstructed application directory. Its surrounding tooling came from an earlier checkout.
- Dev178 has a matching source preview. The record lists four checkout changes omitted from the supplied patches and documents a known test failure.

The commits adding these records date from the audit. We have kept the local source identifiers where available and have not backdated the history. For a fixed reference, use GitHub's permalink for the relevant record and include its original archive SHA-256.

## How to verify the evidence

The corrected citations point to the [fixed evidence snapshot](https://github.com/crackberryq/Bactologix/tree/1321d714adc4fc25192ddf2b4a6808db068811a2/docs/history/dev-174-178) so that branch changes cannot move the evidence they identify.

Use a trusted checkout of this record. Run these optional checks from this directory with Python 3. The verifier reads bytes without unpacking or running the application. No network access or third-party packages are required.

```text
python verify.py --check-index
python verify.py "path/to/original.zip"
python test_verify.py
```

The first check verifies [the index](SHA256SUMS). The second identifies a supplied archive by content, checks each member, and verifies the embedded wheel's internal RECORD where present. A renamed file still matches. The last command exercises the verifier using synthetic examples.

The application tree ID uses Git's SHA-1 tree format for the files under `src/bactologix`, with regular file mode 100644. For packaged versions we removed the leading `bactologix/` from wheel paths and excluded the separate distribution metadata directory. We compared the resulting tree against the available source snapshots. These tree IDs can be reproduced independently of a commit's author, date or parent.

## Citations and licensing

Every recovered application wheel declares MIT and contains the same license text and Jimi Goldstein copyright notice. The Dev178 checkout has the same license. Separate third-party components retain their own terms.

Each record preserves its original citations unchanged in `as-delivered/`. The original Dev174–177 citations point at release tags we could not verify. Use the corrected CFF, BibTeX, RIS or text records beside the manifest. Those records link here and distinguish the preview from historical packages. The original date is recorded separately from any public release date.

## Future releases

See [the proposed installer and publication policy](publication.md). It explains how a small installer can stay current while each public application release remains complete.
