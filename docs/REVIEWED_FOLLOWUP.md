# Follow-up with a reviewed BaSIS release

A completed screening run keeps its original source and results. In its run
page, choose **Review follow-up**, select the installed workflow version, select
**AMRFinder reported review cues**, and turn on **Enable DeepSafe**. Check the
inherited reference sources and any catalog selected for placement. Advanced
settings are available for reviewing the underlying configuration. Confirm that
you reviewed the screening report, then create the draft. Use **Validate run** to
preview the work before checking environments and running the follow-up.

The default five-candidate ceiling applies per isolate. Selection does not imply
resolution: deferred, unassessed and completed-but-unresolved findings remain for
review. AMRFinder review considers reported evidence; it cannot recover alignments
that AMRFinder did not report. Strict/medium/loose are AWARE selection presets,
not native AMRFinder reporting modes.

## Working with DeepSafe references

During BaSIS run setup, open **Settings → DeepSafe** to inspect coverage. The comparison set provides references for the listed families. The placement registry separately defines the panels available to the tree workflow. A run must also enable placement and produce an eligible query before a panel can be used.

In Dev release `v0.4.0a10`, the shipped comparison set contains 33 reference entries across 12 family profiles. Four profiles record gaps in their comparison groups. One of the 12 family labels matches a declared panel in the prepared registry, Cfr/RlmN. Its recorded validation status is “research development source audited” and its calibration status is “uncalibrated”. Open the family coverage table to see each profile’s comparator count, the number of documented gaps in its comparison groups, its matching panel declarations, and their review and calibration status. Download the table to keep a record of this catalog version. Coverage is unknown when the metadata needed to compare the two sources is unavailable. A saved bundle or a registry chosen for a follow-up can have different contents. The setup view describes the selected resources. The run report records what actually ran.

Open **Pipelines & databases → Databases & models → BaSIS** to choose the installed starter, a prepared workspace bundle with a recorded registry, or an earlier catalog build. Choose **Extend this catalog** and give the extension a new version. Enter a citation for review or import local reference records from a catalog manifest. Choose **Check manifest**, then **Build catalog**. The prior version remains available to reproduce earlier work.

A catalog records sources, citations, licensing and review decisions. Approved supporting files are archived with the package. An approved placement registry can be selected for a new follow-up. To change placement coverage, supply the complete researcher-reviewed registry, including each panel you intend to keep, and select the replacement option. The new version keeps the former registry as supporting evidence. Select the new catalog when reviewing a follow-up draft. To change the complete comparison bundle used by ordinary runs, choose the prepared BaSIS resource folder with its receipt in **Databases & models** and save the selection for future runs.

### Collaborate on individual catalog entries

You can collect and share references before anyone reviews them. In **Pipelines & databases → Databases & models → BaSIS**, open the item reviews for a reference revision. Choose the whole entry or give the part you checked a precise name, such as “Table 2, rows 4–6”. A named-part review leaves the rest of the entry open for review. Other entries keep their own status.

If a colleague emails you a decision, select the matching revision, record your colleague as the reviewer and yourself as the person entering the review. Include the date, the exact part and the colleague’s finding. Different researchers can record independent reviews. A changed revision starts its own review history.

The collection exchange includes unreviewed references and can travel by email. To return reviews of a named part, find it in **Review history** and choose **Export this part’s reviews**. The recipient imports the file to merge those reviews. Repeat imports keep a single copy of each review. These JSON exchanges contain the reference metadata and review records. Share source documents separately when colleagues need the underlying files. A review records what someone examined. The analysis configuration determines which resources DeepSafe uses.

## Source and release compatibility

Refresh the BaSIS release catalogue and install `v0.4.0a4`. This release is
approved for its own screenings and for saved `v0.4.0a2` screening bundles.
Other historical source versions need their own compatibility checks. A new
follow-up can use that installation only when the official registry approves its
follow-up entry point, screening parent version and scope. General release
approval alone does not authorize a source transition. Existing follow-up drafts
retain their recorded version. The original-workflow choice retains the parent's
implementation and policy; unsupported scopes are rejected.

Optional `followup` capability in `compatibility/releases-v1.json`:

- `interface: 1`, `entry_point: Followup.smk` and its `files_sha256` checksum;
- `screening_schema: basis-snakemake-run-v1`;
- `parent_commits`: exact earlier screening commits exercised by adapter checks;
- `scopes`: supported values from `amrfinder-review` and `all-supported`.

A release is compatible with its own screening commit. Future matching releases
can be registered after their adapter checks without a new hard-coded client
allowlist. Discovery never automatically executes unreviewed code. Approval rows
for an existing immutable commit cannot be rewritten.

The draft snapshots the selected source and binds its runner/cache installation.
`followup-transition.json`, the run Overview and Methods record the screening and
follow-up commits, source checksums, selected scope and reviewed contract. Validation
and resume reject modified snapshots, inputs, screening prerequisites or transition
records. Installing a new release does not rewrite existing runs. Later follow-up
attempts share the isolate's follow-up output folder; only the latest executing
attempt owns that displayed report, and original screening outputs stay separate.

Follow-up drafts share scheduler metadata under the screening run's
`followup-state` directory, while keeping separate frozen workflow/configuration
copies. This lets Snakemake see changes between requests, including a return to
an older request, instead of treating existing outputs as up to date. When these
scheduler records are absent (including migration from an older adapter), the
first validation/execution explicitly recaptures the reviewed request. The dry-run
shows the follow-up work required. After capture finishes, ordinary provenance
tracking supports interruption/resume and unchanged no-op reruns.

## Acceptance

Unit checks cover unsupported versions/scopes, incompatible parents, unfinished
setup, modified sources and preserved screening hashes/timestamps. Pinned workflow
checks use an older synthetic screening bundle and the newer actual `Followup.smk`
through a nonempty selection, explicit unassessed result, report/export and no-op
rerun. Browser checks cover version/scope selection, review reset, draft creation
and mobile layout. These do not run biological tools or validate candidate function.
A real AFB01/isolate1 follow-up, runtime and independent interpretation remain beta
acceptance work.
