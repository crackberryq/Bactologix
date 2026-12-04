# Bactologix 0.1.0a178.dev1 — Experimental development

This development branch restores the application files from the [verified Windows packages](docs/history/dev-174-177/). Each reconstruction retains the Dev173 repository tooling and tests unless separately updated. See the [change log](CHANGELOG.md) for the sequence. The desktop updater may offer an earlier release.

Open **Lucy AWARE** beside **Notifications** and choose a mode in **Lucy settings**. **Basic** uses built-in commands and screen readings. **Local** adds Ollama when resources permit. **Assisted** adds the option to review, edit and send one question to OpenAI. Declining leaves it local. A previous **Direct OpenAI** selection remains available and can share workspace context with the provider. Choose Basic, Local or Assisted for local handling of ordinary messages.

If you use cloud help, save your project key in Lucy settings. You can test, replace or remove it there. The key is stored as plain text in an owner-only file in your Linux or WSL account at `~/.config/bactologix-dev/lucy-openai.key`. Review any question before sending and review exported logs before sharing them.

Local inference yields to running or eligible queued work in this workspace and to observed resource pressure. Basic lookups remain available. After the last observed pressure, allow a minute before trying again. Interrupted questions stay in chat. Lucy never automatically resends them to the cloud. Ask “How many unread notifications do I have?”, “Read alerts 1 to 3”, “What version of Bactologix am I using?” or “How do I cite Bactologix?” without a model.

The context shown in **Lucy AWARE** identifies the screen and selection it opened from. In a saved HTML report, open Lucy and choose **Read this report**. Ask about a value, a table, or the report summary. Lucy uses the selected report for these questions and identifies the supporting text.

Use the actions beside the conversation to start **Assembly**, **BaSIS**, or **GeneScope**. Lucy shows the inputs available in the current workspace and asks you to review a draft before saving it. For Assembly, BaSIS and GeneScope, choose **Save and edit options** on the draft preview to open the run editor with that draft selected. Choose **Export log** to download a diagnostic record of the conversation and the actions Lucy handled.

The chat opens in the center of the Bactologix window with the same rounded corners and shadow as the workspace. Close it and reopen it to return to the conversation. Ask “How many registered samples do I have?” for the current workspace total, or say “Add samples” to open registration. To plan a run, try “I want to assemble isolate 1.” Lucy checks the available isolates and asks which one you mean if several match. Lucy can enter field values, choose options, open dialogs and read back the resulting workspace state. Free-form planning can use the selected provider. Direct control labels also work offline. You can enter a required Bactologix acknowledgement yourself in chat. File pickers, passwords and verification codes use the native interface.

Lucy can also save a run directly from the conversation. For example, ask “Create a HybAs draft for isolate 8.” If several isolates match, reply with the one you want. Lucy confirms with the saved run ID. Reply with a number to choose from the list Lucy just showed. Ask “What settings do you recommend for this draft?” to review its saved configuration. After previewing an edit, “save draft” updates the same run. “List the isolates with HybAs results” looks up result files associated with saved runs and registered isolate folders.

From any page, ask “Check my results” to see which saved outputs Lucy can find. Ask “Any assembly results ready?” for final assemblies, or “Isolate 13 results” to look up one isolate. Follow with “reports” to see the saved reports for that isolate. These lookups work with Ollama offline.

To use several installed pipelines on the same samples, ask “Can we build a pipeline?” Give Lucy the steps in order and the registered samples to include. Review the sequence in chat before saving its draft.

For a saved result, try “What is the GC content of isolate 1?” or “Which AMR gene names did BaSIS report for isolate 1?” A follow-up such as “What did PathogenFinder score it?” uses the selected run. “Email the results for this run” prepares a message with the run’s reports. “Check resources” reads current capacity and job observations. For run management, try “Archive this run” or “Delete this run.” Lucy uses the workspace’s review and confirmation controls.

Ask Lucy “Show the command catalogue” or “Search the catalogue for drafts” to find supported requests and the controls behind them. Ask “How do I check my environments?” or “What can I do in Storage?” for a guide to the relevant page and controls. For local model development, `bactologix-dev catalogue --json` exports command descriptions, feature guides and the native inventory. Use `--tools` for model-callable function definitions. To take the versioned guidance, examples, native inventory and action mappings to another model, run `python -m bactologix.lucy_knowledge lucy-knowledge.json` from the Bactologix Python environment. The catalogue guide explains how to add examples, test a command and configure another installed Ollama model. [Lucy command catalogue](docs/lucy-command-catalogue.md)

Ask Lucy **“Show the screen map”** to trace the workspace screen by screen. The map includes control and display locations, conditions, native editor fields and browser-tested scenarios. **“Search the screen map for swap”** narrows the list. From the command line, **bactologix-dev catalogue --screen-map --json** exports the versioned map. The detailed source map and its historical browser observations refer to Dev177. The control inventory and visible readings are separate.

Ask **“Show the columns in table 1”** to inspect the current filtered view, **“list jobs”** to find a waiting job by ID, or **“list GeneScope database builds”** to distinguish copies built from the same specification. Lucy can review a hold, release or single-build removal in chat. To remove a build, confirm the exact identifier shown in the preview.

For the November 24 Dev update, select **Regenerate report** on a completed HybAs or BaSIS run. Bactologix saves a new report edition using the selected renderer. See [report regeneration](docs/report-refresh.md).

In a BaSIS draft, open **Settings → DeepSafe** to inspect the comparison references, documented gaps and available placement panels. To manage your own version, open **Pipelines & databases → Databases & models → BaSIS**. [Working with DeepSafe references](docs/REVIEWED_FOLLOWUP.md#working-with-deepsafe-references) · [Collaborating on item reviews](docs/REVIEWED_FOLLOWUP.md#collaborate-on-individual-catalog-entries)

[HybAs manifest inputs](docs/hybas-manifests.md)

HybAs can reuse an existing Kraken2 database on your Windows drive or another
local volume. Dev reads the index in place for classification and swap estimates.
See [Connect an existing Kraken2 database](docs/DEVELOPMENT.md#connect-an-existing-kraken2-database).

HybAs AWARE v10.0.0a7 fixes BUSCO database preparation. The pipeline now
checks the lineage folder that BUSCO extracts before making the dataset ready
for use. Existing HybAs v10.0.0a6 tool environments can be reused.
In **Jobs & progress**, choose **Clean up failed items** to review the disk space
used by failed runs and failed database or pipeline installations. See
[cleaning up failed work](docs/storage-management.md#clean-up-failed-items).
The Dev workspace also supports [verified isolate export and analysis history](docs/isolate-export.md).

For the private Windows Dev test build, extract the supplied ZIP and open `Bactologix-Dev-Setup.cmd`. The installer includes the pinned Dev application wheel and reuses your Dev workspace. Internet access is required for dependencies. See [parallel testing](docs/DEVELOPMENT.md).

Closing the last dedicated app/browser window stops only that desktop session's jobs and server. Completed outputs remain available. Reopen the app and choose the saved run to resume it. Independent Ubuntu terminals, pipelines and other desktop sessions stay running. If WSL installation requires a Windows restart or an initial Linux username/password, setup explains that step and can be rerun. [Windows details and limitations](docs/windows-desktop.txt).


### Preparing the beta interface

Home highlights work needing attention and recent runs. New runs follow **Purpose → Inputs → Settings → Review**, with advanced settings and compute limits available under Settings. **Activity** in the header opens the job queue; **Pipelines & databases** combines software setup and database management. Existing saved links remain usable.

Results show execution and evidence coverage separately. Storage starts with measured filesystem capacity, category filters and a review of selected deletion paths. **Leave editor** retains edits in the current browser tab; use the final save action to create a durable run draft. Removing a sample registration asks for confirmation and keeps its files.

### Use a completed assembly in a new run

In **New run**, choose **BaSIS** or **GeneScope** and open **Inputs** to select saved Bactologix outputs. Pick the isolate, then the HybAs assembly to use. The choices show the original run label, date and saved configuration. For isolates with several assemblies, compare their AWARE and polishing settings before selecting. Review the sources and save the drafts. In **Runs**, select the new drafts and choose **Validate run**, then **Run / resume** after validation succeeds.

### Pipeline sequences

Open **Pipeline sequences → New sequence** in the sidebar. Choose the pipelines in execution order, then add the isolates. Include HybAs first to generate an assembly. To continue from a completed assembly, add BaSIS, GeneScope or both and select the saved HybAs output for each isolate. Both analyses use the assembly and annotation from that isolate. You can also select a compatible completed analysis to reuse its results.

Choose **Configure** for a pipeline step to edit its settings using the same controls as a regular run. Apply the settings to use them for the new runs of that step. When you select a completed run for reuse, the sequence uses its saved settings. The review shows which steps will run and which will reuse outputs. Save the draft and choose **Start sequence** when ready. Edit a draft to change its steps or isolates. To change the isolates still waiting after starting, hold the sequence or use the first-isolate review. Started isolates keep their run history.

Stop a sequence to cancel its queued jobs, request cancellation of its running jobs and skip the remaining steps. Once the jobs have finished stopping, you can remove the sequence from this list. Removing a sequence preserves individual runs, logs and results. Drafts and completed sequences can also be removed directly.

### Notifications and available updates

Use the **Notifications** bell for saved job outcomes, runs waiting for review and
available updates. Choose **Clear all notifications** inside the window to clear
current alerts. **Enable desktop alerts** requests browser permission on this
computer. Desktop pop-ups require a supported browser and an open or minimized
Bactologix window; the notification center retains missed alerts.

Automatic update checks run in the background while the app is open. They check
the application and installed pipelines in the appropriate regular/Dev channel.
You choose whether to install an update. Notification categories and automatic
checks can be switched off in the notification center.
See [notifications](docs/notifications.md) for permissions and delivery limits.

### Sample-aware setup review

In **New run → Settings → Setup adviser**, select **Review setup** to check the
registered inputs and review source-specific starting settings. HybAs guidance
explains applicable polishing stages and rounds; BaSIS and GeneScope guidance
covers annotation inputs and evidence scope. **Use source value** changes one
setting in the unsaved draft. It preserves saved defaults and existing runs.

Source template values are starting points, not sample-specific optima. The
adviser does not measure read quality or coverage, select a Medaka model, or
certify biological suitability. Every draft still needs native validation.
See [setup adviser](docs/setup-adviser.md) for scope and limitations.

### Isolate export and analysis history

Open **Samples → Analysis & history** for the original input location, linked
analysis folders and the recorded workflow diagram. **Export isolate** previews
and copies the available isolate files, linked analyses, reports, logs, Methods
and history into a new folder with SHA256 verification. Original files remain in
place. USB and locally synced SharePoint folders are supported destinations;
cloud upload is not verified. Missing historical evidence is shown explicitly.
See [isolate export and history](docs/isolate-export.md) for package contents,
verification, history downloads and limitations.

### Where isolate results are stored

On **Samples**, **Open isolate folder** opens the saved Bactologix analysis output.
If several analyses are linked, choose their folder from the list. Shared follow-up
locations appear once. Original files are available separately under **Analysis &
history → Open input folder**. Missing outputs never redirect to the input folder.

The registered isolate folder supplies the original inputs. Normal pipeline runs
write separately under `~/.local/share/bactologix/runs/<run-id>/outputs/<isolate-id>/`:
HybAs uses `work/`, `annotation/` and `reports/`; BaSIS uses `safety/`; GeneScope
uses `micpscope/` for compatibility with earlier versions. Frozen `config.yaml`,
`samples.tsv` and `workflow/` sit beside `outputs/` in the run folder. BaSIS
follow-ups have separate records but share the parent analysis output.

Bactologix Dev has its independent `~/.local/share/bactologix-dev` workspace.
Custom workspace locations are possible; **Samples → Analysis & history → Files
& analyses** shows the actual paths. **Export isolate** gathers available originals
and explicitly linked analyses across run folders into a verified copy.

New real workflow invocations record their Snakemake and controller Python
versions at execution time. Methods retain missing historical evidence as unknown,
identify reused results and incomplete assessment scope, and distinguish native
package inventories from demonstrated execution. Controller receipts do not
establish individual rule execution.

### Workspace identity and citations

The sidebar shows **Powered by GenoMix Human Link**. The header names the workspace
after the local account running Bactologix (for example, **Jimi's workspace**).
Unavailable or generic administrator accounts retain **Local workspace**.
This is a display label; workspace folders and saved runs are unchanged.
Under WSL, the detected account is the Linux account running the application.

**Comparisons** follows **Results & reports**. The top-bar **Citations** button
opens Bactologix citation downloads plus HybAs, BaSIS, and GeneScope (formerly
MICP Scope) software citations. Pipeline downloads identify the active installation
or the recommended version for this workspace. The Methods ZIP cites the commit
recorded for an individual run.

### Reviewed sample-table import

Open **Samples → Import table**, upload or paste a CSV/TSV file, then choose
**Preview table**. Required columns are `sample_id` and `input_folder`;
`read_mode` is optional. Blank or omitted read modes use `hybrid`. The other
accepted modes are `ont_only` and `illumina_only`. Use absolute Linux paths or
`~/...`; quote CSV folders containing commas. A UTF-8 BOM and CRLF lines are accepted.

The preview shows line numbers, sample IDs, resolved folders, effective read modes
and row errors. Both occurrences of duplicate IDs are flagged without regard to
letter case. Existing IDs, invalid IDs/modes, inaccessible folders, wrong field
counts, duplicate/unknown headers and malformed CSV are reported before saving.
Review up to 500 rows / 2 MB, with 25-row pages and **Show problem rows only**.
Blank rows are ignored. The check examines folder existence, not input contents.

**Import N reviewed samples** becomes available only for a matching, error-free
preview. Edits or uploads require a matching preview; closing/reopening clears it.
Import rechecks the current table, resolved folders and sample registrations inside
a database transaction. Changes since preview require review again. Either all
rows are registered or none are; existing registrations are never overwritten.
Single-sample registration also checks case-insensitive IDs under the same database
write lock. Registration does not create runs, start jobs, or move original files.

### Full saved configuration comparison

In **Comparisons → Compare saved runs**, choose 2–4 current runs and a
**Reference run**, then select **Compare configurations**. The reference defines
the comparison order; it does not recommend a pipeline or settings. The table
compares the stored YAML values plus recorded source commit, installation/runner,
input references, output destination, parent, run type and resource budgets.

Missing keys are distinct from null, empty containers, false and zero. Scalar
types and list order matter; mapping order, comments and YAML formatting do not.
Custom keys are included. Paths show separate key segments, preserving a literal
`a.b` key separately from nested `a: {b: ...}`. Missing values are never filled
from current defaults. A matching key across different pipelines may have a
different meaning. The view does not compare results or verify referenced files.

Use **Differences only**, path search and section filters to narrow the table.
Rows are paged in groups of 50; long displayed values are explicitly shortened.
Changing the selected runs or reference hides the previous table until you compare
again. Configuration hashes distinguish exact saved YAML from its typed values.

**Refresh & download comparison** rereads those saved records, updates the
comparison and exports every row as JSON, including unchanged/filtered rows and
full YAML cell values. The file contains local paths, labels and custom settings;
review it before sharing. No workflows, environment checks, automatic defaults or
settings changes are performed. At most 5,000 rows, 64 nested levels and 16 MB of
exported comparison data are supported; larger records require individual YAML
exports. The comparison reads saved workspace records, not files on disk.

### Searchable job history

Open **Jobs & progress** to see active jobs separately from past attempts.
Queue controls and all running/waiting jobs remain visible while you filter history.
Search by job ID, run label, sample ID or action; combine status, pipeline and job
type filters, and choose newest or oldest submission order. History includes
attempts for archived runs. Each page shows up to 25 attempts; filters remain in
this open workspace across navigation and status refreshes, but reset on browser reload.

**Clear job history** hides all finished attempts in this workspace, including
those outside the current filters. Saved runs retain their activity, logs and
outputs. Jobs that finish after you clear history appear in the list.

**Workflow locks to review** lists saved runs with leftover scheduler locks.
Choose **Review lock** beside a run to check ownership. When Bactologix confirms
that it can unlock the workflow, choose **Unlock workflow**. You can then review
the run and decide when to resume it.

**Review run** opens the saved run for successful and unsuccessful attempts.
Missing run records remain searchable by their recorded ID. Pipeline attribution
uses the recorded job tool or its currently registered run/installation; jobs
without one are listed under **App / unassigned**. It is not a version check.

**Download matching history** exports all matching pages as JSON from the displayed
workspace snapshot. It includes job IDs, labels, actions, recorded timestamps and
statuses, not logs, full payloads or configurations. Missing timestamps remain
null. Refresh first if needed; the export is not a live status check or a backup.
Review run labels and identifiers before sharing. Filtering and exporting never
change queue order, retry attempts, or modify stored jobs and saved runs.
Pagination limits browser rendering; the workspace still loads all job records.

### Version compatibility overview

Open **Install & update → Compatibility** to review the running and installed
Bactologix versions, application Python requirement, exact supported pipeline
commits, registered runner records and saved-run bindings. The Compatibility tab
has a persistent browser route and can be refreshed or exported as JSON.

Support is matched by exact commit. A moving branch or familiar release label
does not make a new commit supported. The catalogue's origin and fetch date are
shown; **Refresh overview** rereads local records and does not fetch GitHub.
Use **Review available versions** for the existing version-selection controls.

The active installation applies to new drafts. Existing runs retain their own
installation and source commit, including earlier supported snapshots. The
run list distinguishes an unregistered installation, source mismatch, missing
runner setup and validation tied to a different runner path. A replacement runner
that has subsequently been validated is shown separately from the original draft
runner. Search/filter these records and optionally include archived runs.

Runner Python/Snakemake requirements and last successful setup/check dates are
stored evidence, not current installed-version probes. Latest explicit check-job
status and latest execution status remain separate. A matching binding or a
validation record for the same runner path does not certify source/configuration
integrity, inputs, database availability or tool health. Use **Review setup** and
**Review saved run** to reach the existing explicit checks and native validation.
Opening this overview does not launch checks, migrate runs or change active versions.

**Download overview** refreshes the displayed records and exports that same JSON
snapshot. It includes local interpreter/runner/source paths and run labels and is
not redacted; review it before sharing.

### Storage management

A running workflow pauses when a fresh reading shows less than 5 GiB free on the Linux root filesystem or the Windows volume holding its WSL distribution. Missing or stale readings show manual-check advice while the workflow continues. Dedicated swap and other volumes are monitored for information.
**Resource use** shows sampled system RAM and swap separately from free disk
space. See [low-disk protection](docs/low-disk-protection.md).

Open **Storage → Reclaim disk space** to select old run results, known sample input
files, or unused managed pipeline sources and environments. The preview lists the
exact paths, estimated file sizes and any dependencies that prevent deletion.
Confirm that you have verified transferred copies or intentionally discard the
files, then type **DELETE** to queue permanent cleanup. Review its outcome in
**Cleanup history**. For files deleted from the Ubuntu root filesystem, Bactologix
also attempts to return unused blocks to Windows. When available, the receipt
shows the Windows drive's free space before and after deletion. If the virtual
disk still occupies too much space, the Windows desktop can open an offline
reclamation tool after you finish your work.

Removing a sample registration or archiving a run keeps its files and frees no
data space. Sample-file cleanup selects known input files; it does not recursively
erase the sample's original folder. Shared or unverified resources remain protected.
See [Storage cleanup and recovery](docs/storage-management.md) for the complete flow.

#### Storage measurement

Open **Storage** to review registered paths, then choose **Measure storage**.
Opening the page does not scan directories. Workspace locations are included;
**Include registered external locations** explicitly adds known external run,
runner, cache, database and source paths. Measurement performs no arbitrary drive
search and never deletes files. **Refresh locations** updates references without
replacing the saved measurement; changed registration is flagged until the next measurement.

The saved overview separates runs/outputs, environments/runners, databases/models,
retained repair folders, sources, logs and other workspace files. Review references
to navigate to runs, installations or database settings. Archived runs and shared
follow-up output paths remain visible. A path or backup-folder name does not
establish exclusive ownership or permission to delete it.

Logical file bytes and allocated file blocks are shown separately. Nested paths
and hard links are counted once per scan, with specific locations visited before
parents; bytes shared by hard links belong to the first encountered location.
Directory/filesystem overhead is excluded. Reflinks, compression and snapshots
can share physical space that this scan cannot identify. Filesystem capacity is
shown once per device and must not be added to the measured file totals.

The scan uses file metadata only and never reads dataset contents. It refuses
linked roots/parents, skips symbolic links and special files, and does not cross
device boundaries unless a location is separately registered. Same-device bind
mounts are not distinguished. Bounds are 500 registered locations, 100,000
directory entries, 64 directory levels and an 8-second traversal budget; slow
filesystem calls can take longer. Limits, unavailable paths and skipped device
boundaries produce explicit partial measurements. Files can change during a scan,
especially while jobs are active; totals are not reclaimable-space estimates.

Use **Download overview** for the saved JSON measurement. It includes registered
local paths and references; review before sharing. Measurements survive app
refresh/restart. Measurement retains existing files, settings, jobs and repair backups;
permanent cleanup requires the separate reviewed action above.

### Results and download centre

Open **Results & reports**, find a saved run and choose **Results & downloads**.
Filter by pipeline or include archived runs. Each run brings together its native
HTML reports, exact frozen YAML, a JSON results manifest, Methods exports, and
separate logs and resource-use records for every execution, validation and
environment attempt. The same centre is available on a saved run's Results tab.

Report presence does not prove completed scope. Missing optional reports may be
disabled or not applicable. The latest execution stays distinct from later
validation jobs, and failed, cancelled and interrupted attempts retain their
status. Missing logs or resource records are shown explicitly.

For new execution attempts, Bactologix records bounded before/after metadata
observations of the recognized report paths. A matching observation identifies
the attempt after which that file was seen and whether its metadata changed;
it does not establish the producing process or hash the report content. Older,
externally changed and actively written reports have no verified producer.
Historical HTML copies are not retained. Follow-up report ownership remains
scoped to the run that currently owns the shared output.

Use **Refresh results** to recheck files. HTML downloads/viewing are limited to
50 MB and logs to 20 MB; larger files remain on disk at the displayed path.
Native-report and log downloads from the centre refuse linked or non-regular files
and recheck file state while reading.
The manifest is an index, not a backup or a bundle of result contents. Downloads
contain local paths and identifiers and are not redacted; use **Get support**
for a reviewed support snapshot.

### Persistent queue controls

Open **Jobs & progress** to **Hold** or **Release** a waiting job and move it up
or down. Held jobs stay queued and keep the existing run, installation and update
guards. Eligible jobs run in the displayed order; new jobs join at the end.

**Stop after current job** lets the current job finish and prevents the next one
from starting. When idle, the same control is **Pause queue**. **Resume queue**
starts eligible waiting jobs; it does not release held jobs or retry interrupted
attempts. Holds, order and global pause survive application and worker restarts.
Stale controls from another browser tab are rejected with a refresh message.

After an unexpected worker exit, **Start / recover queue** marks abandoned work
interrupted only after obtaining the worker lock, then pauses the queue for review.
Inspect the interrupted job and outputs before resuming. Surviving child processes
retain the lock. Finish or cancel all queued jobs (including held jobs), and resume
the queue before installing an application update.

When a job still shows **Running**, open **Activity → Job recovery** and choose
**Check job status** for that attempt. You can also check a blocking job from the updater. The check verifies the worker lock and recorded process identities. If
an older version lost track of part of the process tree, the first check can
record the current boot. If the check specifically requests a WSL restart, finish
or save work in every WSL distribution and request **Close Bactologix**. You can
run `wsl.exe --shutdown` in Windows PowerShell while an older closing window is
still visible. This stops every WSL distribution. Reopen Bactologix and repeat
**Check job status**. On native Linux, restart the computer between checks when
prompted. Bactologix marks the attempt interrupted once it verifies the restart
and process exit. The job log and results remain available. If an interrupted job
was the last one, **Resume empty queue** clears the pause without starting a worker.
If a sequence can still schedule work, hold or stop it first.

If a job prevents installing this update, download **Bactologix-Dev-Job-Check.pyz**
from the Dev release to a folder that survives restarts. Run it with the existing
Dev installation's Python, passing the job ID from Activity. Use the same command
after restarting if the first check says **This boot is recorded**. For a custom
Dev workspace, pass its Linux path with `--home`.

### Guided failure recovery and workstation checks

Failed or interrupted jobs now offer **Why did this fail?** in Jobs, Run activity
and the job log. The panel shows a recognized failed step when present, a bounded
supporting error excerpt, a possible cause and a relevant review action. It covers
storage/quota failures, permissions/read-only filesystems, missing environments,
recognized plotting dependency errors, missing database locations, changed inputs
and worker interruptions. Unknown causes remain unknown. Log hints can miss the
first error or a separate tool log; the displayed local excerpt is not redacted.
Opening guidance never repairs an environment, changes a run or retries a job.

Open **Install & update → Workstation check** and choose **App-only checks** or
one configured supported runner, then **Start workstation check**. This explicit
queued job tests temporary workspace file creation/read/rename/removal, worker
execution and durable recording, child-process logging and cancellation of its
own disposable process. With a runner selected, it also checks the release's
pinned runner imports/versions and executes a tiny sample-free Snakemake workflow.
Runner selection is frozen and rechecked when executed. No analysis tools,
databases or runner environments are installed or repaired. Checks run through
the existing serialized queue; duplicate pending workstation checks are refused.

Each attempt retains a dated result, including partial evidence after cancellation
or interruption. Use **Review check**, **Open check report** and **Download check
JSON**. Serving an artifact does not prove that the browser displayed or saved it:
confirm browser launch, report readability and download opening only after you
actually observe them. Those confirmations are explicitly user-reported and can
be cleared. JSON includes local runner paths and error details; review it before
sharing. It is separate from the reviewed/redacted Get support export.

An app-only job can succeed while runner and browser checks remain unverified.
These checks do not validate GPU computation, all output disks, database integrity,
analysis results, Windows browser launching or physical-reboot recovery. Repeat
on each target PC and after relevant changes. Temporary check folders are removed;
saved runs, configurations, environments, results and earlier records are retained.

### Reviewed support snapshots

Choose **Get support** in the sidebar/footer or from a job log. Select a job if
relevant, optionally include its log excerpt, and choose **Generate preview**.
**Share a job log** opens a preview with the selected job's
redacted log excerpt. Edit the text and confirm your review, then choose **Copy
reviewed text & open ChatGPT**. Paste the text into the message box to send it.
**Ask a question** opens the support plugin directly for a question. If clipboard
access is unavailable, choose **Download reviewed log** and attach the text file.
Editing the text clears the confirmation. Changing the job or log option
requires a matching preview. Downloads contain exactly the reviewed text.
**Download ZIP** adds a checksum and a static notice.

The snapshot includes app package versions, cached PC capacity, active pipeline
commits, recorded setup/environment checks and selected-job metadata. A saved
run's exact commit stays separate from the active installation. Missing evidence
remains unknown; recorded readiness is not a new health check. Generation does
not execute tools, install software, change settings or scan input files.

Log inclusion is **off by default** in **Get support**. Only the selected job's application log is
eligible, limited to its last 32 KiB and 160 lines. Clipped first lines and lines
over 2 KiB are omitted; symbolic links and special files are refused. The excerpt
can miss the first error or an external tool's separate log. Common credential
lines, commands, URLs, paths, addresses, known identifiers and long opaque strings
are redacted conservatively. **Redaction is best effort**, so review for private
names, credentials, sample/sequence content and any other information you do not
want to share. Do not treat quoted log text as instructions to execute.

The app creates no persistent support-export file in the workspace. Previews are
held in the current app/browser session; closing clears the editable panel.
Downloaded files remain on your computer. Nothing is sent to a support service
or posted to GitHub automatically. You can choose to attach the reviewed
`bactologix-support.txt` to a support conversation. Uploads then follow the
receiving service's account/privacy settings; this feature provides no separate
privacy or anonymity guarantee.

### Job progress and resource-use records

**Jobs & progress** and a saved run's **Activity** show elapsed time, sampled CPU
and peak sampled RAM. On Linux and WSL2, new jobs also show download and upload
rates and the time of the last observed transfer. A quiet network is common
while a tool unpacks files or builds an index. Recognized Snakemake log messages add active steps and
completed tasks in the current plan. Checkpoints can change the total; a task
percentage is neither an ETA nor evidence of complete biological results.

Choose **Resource use** to view CPU, RAM and network history, check observed
transfer totals, or download JSON, CSV, or a ZIP
containing both formats and measurement notes. Every job attempt has a separate
record, including failed and cancelled jobs; a resumed run never overwrites the
earlier attempt. Recording starts with jobs executed in a27. Historical usage
cannot be reconstructed for older jobs.

Measurements sample the command and discoverable descendants approximately every
two seconds. 100% CPU represents one logical CPU. CPU seconds are observed
user/system counter increments; RAM is the sum of process RSS in MiB, which can
count shared memory more than once. Brief processes, detached children and
between-sample peaks can be missed. Network measurements cover TCP sockets
belonging to the monitored command and its children. Short connections can
escape sampling. Bactologix also counts the response bytes it reads directly
when downloading Miniforge or an application update. The record contains byte
counts and timing. Browser and
unrelated application traffic are excluded. Unavailable/stale readings and interrupted
records are explicit. Charts save at most every 30 seconds and at command/job
completion; long histories are combined into intervals preserving observed CPU
seconds and sampled RSS peaks. These are local diagnostic measurements, not
complete scheduler accounting; GPU usage, energy and remote jobs are not measured.
Observation errors do not change command results or prevent cancellation. Exports
include job/run IDs and source/configuration hashes, but no raw logs, command
arguments or input sequences. No data is uploaded automatically.

### Guided setup and protected run editing

Start in **Install & update → Guided setup**. Choose a pipeline, review PC
capacity, connect or install its runner, check/install/repair environments,
select database locations, then review setup before creating a draft. Steps
remain accessible in any order. Installation and download actions still require
their explicit buttons. Setup status does not replace validation of a saved run.

**Create run drafts** and **Edit settings** now open full pages: Samples → Run
settings → Review. Unfinished run edits are retained in this browser tab, scoped
to the workspace, and recovered after a refresh. **Save & exit** leaves the editor
without creating a run; use **Resume editing** to return. **Discard edits** asks
before clearing the unfinished editor. Browser storage may be unavailable or
cleared when a tab closes; the editor reports recovery failures. Creating a draft
stores it durably in the workspace and clears its browser recovery copy. This
recovery feature applies to the run editor, not unsaved global defaults.

When you choose **Create drafts**, Bactologix reads each raw input to record its
SHA-256 fingerprint and links it into the draft. During longer reads the app
shows the filename and the amount read so far. Large FASTQ files can take time
even when there is plenty of disk space.

**Edit settings** stays bound to the selected saved run. If another draft or revision is unfinished, a dialog names both pipelines/runs: resume those edits, close the dialog to keep them, or explicitly discard them and open the requested run. Reopening the same revision resumes its unsaved settings directly. The unfinished-draft banner identifies its pipeline.

Saved-run checks now show destination permissions, free space for results and
working folders, and CPU/RAM budget warnings. Checks read directory permissions
without creating files. Missing parents are checked at the closest existing
directory. Unusable destinations and less than 1 MB free space block the relevant
job, both at submission and worker start. Less than 5 GB is an advisory warning,
not an output-size estimate. CPU/RAM oversubscription and explicit tool-memory
limits above the run budget are advisory; no settings are silently adjusted.
These checks cannot predict analysis storage/memory requirements, disk quotas,
future disk growth, or every checkpoint-dependent environment. Native validation
and runtime checks remain required. GPU detection now explicitly treats absent
NVIDIA results as unknown availability, including on WSL.


### Run-specific Methods exports

Open a saved run and choose **Methods**, or use **Results → Methods & downloads**.
The view explicitly identifies the combined pipeline as experimental and scientifically unvalidated. It leads with a run-specific Methods narrative including tools and recorded or source-defined settings, followed by its diagram and evidence. Use **Methods only** to download the narrative or the full exports for supporting material. See [Run Methods and data-flow diagrams](docs/run-methods.md).

Review the generated prose, then download plain text, Markdown, printable HTML,
or a reproducibility ZIP. The ZIP includes the frozen run YAML, settings with
their origin, source/configuration hashes, retained execution metadata and
available software citation files. Text and HTML can be copied into a manuscript;
HTML can also be printed to PDF from a browser.

Drafts describe planned methods. Completed runs incorporate available native
execution records, tool versions and automatic decisions; workflow completion
does not imply that every requested module completed. New executions retain a
completion-time metadata snapshot. Older completed runs can use their available
output metadata, clearly labelled as read at export. Unknown versions remain
unknown, and older/unreviewed source versions receive a configuration-only
export instead of borrowing current defaults. HybAs read modes, Kraken/AWARE,
polishing, quality and annotation switches, and BaSIS module exclusions, AWARE
and follow-up settings drive the prose. Follow-up exports distinguish inherited
screening from new execution.

For GeneScope runs affected by the former **8 MB Methods evidence** error,
update Bactologix, reopen the completed run, and choose **Methods → Refresh Methods**.
The exporter streams the existing results and preserves the original completion
snapshot. Recovered versions are separately labelled, with a full-file checksum
and the time of the new read in the export. Where no recorded attempt checksum
exists, their execution attribution remains unverified. Missing historical tool
versions, step records and original input hashes are not reconstructed. This
recovery does not rerun the analysis. Missing or conflicting outputs remain
unavailable and are explained in the review notes.

Review the Methods text, database/model identities and tool/database citations
before submission. Exports contain sample identifiers and local paths. Exporting
does not run tools, change settings, install environments or download databases.

Created by **Jimi Goldstein · Human Link**. ORCID: https://orcid.org/0000-0002-7829-0090.

Bactologix is a Python/Streamlit application for local HybAs AWARE and standalone BaSIS AWARE setup, version selection, configuration, sample registration, isolated run drafts, durable jobs, and HTML reports. This version executes real operations. Published wheels and source archives are listed in [GitHub Releases](https://github.com/crackberryq/Bactologix/releases). Bactologix is not published to PyPI.

**Alpha release:** the approved HTML interface now runs inside Streamlit with working Python controls. Software checks, real Chromium-to-Streamlit checks and native workflow dry-runs passed; full biological analyses and target-workstation browser testing remain outstanding. Read [VALIDATION.md](VALIDATION.md) and the alpha boundaries below before running samples.

Use **Update Bactologix → Refresh releases** to see published updates, including alpha versions. Development commits and pull requests are not releases and do not appear in that list. Check [GitHub Releases](https://github.com/crackberryq/Bactologix/releases) for available installable versions.

## Beginner setup: Windows → Ubuntu → Bactologix

On Windows, open **PowerShell as administrator** and run:

```powershell
wsl --install -d Ubuntu
```

Restart Windows if requested. Open **Ubuntu** from the Start menu and create your Linux username and password. Password entry is invisible while typing; this is normal. Run the remaining commands in Ubuntu, not PowerShell. Existing Ubuntu/WSL2 users can skip this step. See [Microsoft's WSL guide](https://learn.microsoft.com/windows/wsl/install).

In Ubuntu, install the small download prerequisites if missing:

```bash
sudo apt-get update && sudo apt-get install -y python3 curl ca-certificates
```

Then download and run the Bactologix installer:

```bash
curl --fail --location --proto '=https' --tlsv1.2 \
  https://raw.githubusercontent.com/crackberryq/Bactologix/main/scripts/install_bactologix.py \
  --output /tmp/install_bactologix.py &&
python3 /tmp/install_bactologix.py --install-conda
```

The installer detects existing Conda, or installs checksum-verified Miniforge when explicitly allowed by `--install-conda`. It reuses `bactomics`, then legacy `bactomix`, or creates `bactomics` with Python 3.11. Existing Bactologix installations are preserved; update those through the application. For a fresh installation it selects the most recently published installable release in the selected channel and verifies the wheel's GitHub SHA-256 digest and size. Alpha/prerelease is the default channel until a stable release is available; `--channel stable` explicitly selects stable releases.

For a read-only local prerequisite check, use `python3 /tmp/install_bactologix.py --check`. This checks Linux, supported architecture, free home storage and Conda discovery; it does not certify network access, GPU readiness or pipeline compatibility. Missing Conda returns a nonzero result. Download or installation errors stop setup with a message; rerun after correcting the issue. Interrupted downloads restart from the beginning. An incomplete Conda directory requires inspection, and is never deleted automatically.

Run as your regular Ubuntu user, without sudo. The installer keeps a log at `~/.local/share/bactomics/setup.log`. It does not edit shell startup files, move results, install databases or launch analyses. Pipeline environments remain separate. After launch, use **Install & update → Guided setup** for hardware detection, pipeline/environment setup, database locations and readiness checks. Keep the launching terminal open.

## Install on Linux or WSL2

Install Python 3.11+ and Git. Download the wheel, then use its actual path:

```bash
pipx install ./bactologix-0.1.0a52-py3-none-any.whl
bactologix
```

Your base Python can be any supported Python 3.11+ (including 3.13). The separate pipeline runners install their own Python 3.11. If pipx is missing in your Conda base, install it first:

```bash
python -m pip install pipx
python -m pipx ensurepath
python -m pipx install --force "https://github.com/crackberryq/Bactologix/releases/download/v0.1.0a52/bactologix-0.1.0a52-py3-none-any.whl"
"$HOME/.local/bin/bactologix"
```

To use a Conda environment named `bactomix`, create it once if it does not already exist:

```bash
conda create -n bactomix python=3.11 pip -y
conda activate bactomix
python -m pip install --upgrade "https://github.com/crackberryq/Bactologix/releases/download/v0.1.0a52/bactologix-0.1.0a52-py3-none-any.whl"
bactologix
```

For an alternative dedicated Python environment:

```bash
python3 -m venv ~/.venvs/bactologix
~/.venvs/bactologix/bin/python -m pip install ./bactologix-0.1.0a52-py3-none-any.whl
~/.venvs/bactologix/bin/bactologix
```

After installation, activate the environment containing Bactologix and run:

```bash
conda activate bactomix
bactologix
```

The installed `bactologix` command starts the application, waits for the server to report readiness and pass its health check, then opens the browser. Keep the terminal open; **Ctrl+C** stops the web UI. On WSL it opens the Windows default browser and detects the current private address, avoiding stale IP addresses and broken localhost forwarding. Mirrored WSL networking uses loopback. On a Linux desktop or macOS it uses the default browser. If automatic opening is unavailable, the terminal prints the address and the server remains available.

The standard launch opens a desktop-style window without the usual tabs and address bar:

```bash
bactologix
```

This uses an already installed Chrome, Edge or Chromium browser. Under WSL it looks for Windows Edge or Chrome; on macOS it checks the standard application folders. If application mode cannot be launched, Bactologix falls back to the ordinary browser. Keep the terminal open: closing the window does not stop the server or queued work; Ctrl+C stops the UI server. Browser policies and platform support can affect window appearance. Windows/WSL launch construction is software-tested; physical Windows window behavior still needs workstation verification. `--browser` explicitly opens a regular browser; `--app-window` remains an explicit alias for the default. These launch flags and `--no-browser` are mutually exclusive. Use **Workspace tools → Restart as browser** to open the current workspace in a regular browser without stopping the server or jobs. The existing app window can then be closed.

The header's **Workspace tools** menu groups citation, export, desktop-window help and credits. Phone-size screens use a labeled navigation drawer. Saved runs keep **Overview**, **Activity**, **Results** and **Methods** visible, with settings grouped under **Saved configuration**. Pipeline repair and uninstall actions are under **Maintenance & installation details**.

The default port is 8501, with automatic selection through 8520 if occupied. `bactologix --no-browser` starts without opening a browser. `--host` and `--port` override the detected address and port; an occupied explicit port produces an error. The launcher does not kill other processes or modify Windows network/browser settings. Starting the command again starts another UI server on a free port; close the previous one with Ctrl+C when manually starting a replacement session.

Automatic source watching is disabled for the packaged app, preventing pip from triggering a rerun halfway through an update. `python -m bactologix.cli` remains available as an equivalent entry point. On Windows, run the command inside WSL2; use Linux paths such as `/home/jimi/...` or `/mnt/c/...` in the app. Native Windows pipeline execution is not supported. Windows browser opening requires WSL interoperability; if it is unavailable, open the printed URL manually.

This is a local, single-user tool, not a public server. Ordinary Linux/macOS launches bind to `127.0.0.1`; WSL NAT launches bind to the detected private interface rather than all interfaces. `--home /absolute/workspace` selects a workspace; the default is the platform user data directory. `BACTOLOGIX_HOME` also selects it. Jobs persist in SQLite and logs remain on disk. Closing the browser or stopping the UI does not cancel a background job; use Jobs & progress to cancel it.

## Update Bactologix

Use **Update Bactologix** in the top bar or **Install & update**. Click **Refresh releases** when checking for a new update. The dialog retrieves published GitHub releases, including prereleases, and shows the running version, release notes and application environment. Select the version you want, then click **Install v…**. Older releases are labelled. A release needs the expected wheel and GitHub SHA-256 digest to be installable.

Finish or cancel queued/running jobs first. The updater checks the asset again, verifies its size, checksum, package identity and Python requirement, then runs pip through the exact Python interpreter serving Bactologix. The job log records installation progress. Once installation starts it cannot be cancelled from the app. An environment lock also prevents an update from overlapping another Bactologix worker using that Python environment. These locks do not coordinate unrelated external pip/Conda commands.

After a successful, verified update, the `bactologix` launcher restarts the application on the **same address and port**. Keep the terminal and browser tab open: the tab refreshes automatically after the new server identifies itself and passes its health check. The launcher waits for the update job to succeed and the queue to become idle. Failed installation or fresh-import verification keeps the old server available with the log and manual restart guidance. A restart does not open a duplicate browser tab.

**One-time transition from a18 or earlier:** the already-running launcher cannot gain this feature until restarted. After installing a19 or later, press **Ctrl+C**, then run **`bactologix`** once (retain custom `--home`, `--host` or `--port` options). Later updates use automatic restart and refresh. Manually launched Streamlit sessions still show manual restart instructions. Downgrading to a release without the new server identity requires a manual browser refresh.

Pipeline runners, databases, settings, cached tool environments and run folders are separate from the application package. Pip may update application dependencies when required by the selected release.

For **v0.1.0a5 and earlier**, install this release once using the wheel command above; the update button becomes available after restarting. If BaSIS `f66dfedd` was already downloaded, open **Install & update → BaSIS → Finish setup**. This uses the downloaded source and creates or reuses its runner. The runner environment definition is unchanged from the earlier supported BaSIS revision. Read **Setup log** if setup fails; **Retry setup** reuses an existing runner, whereas **Repair runner** creates a separate replacement.

Compatible snapshots remain selectable even after a branch moves. Unsupported downloads say **Version not supported** and link to the app updater; failed setup says **Setup incomplete** with its job log. Downloading a supported version normally completes runner setup in the same job.

## PC capacity and power presets

Open **Pipelines & databases → Compute & CUDA**, or **Guided setup → PC capacity**. Detection reports resources visible to the Linux process, including WSL/container limits, logical/physical CPU counts where available, RAM and available memory, swap, workspace disk space, NVIDIA GPUs/VRAM and driver/toolkit details. **Detect again** refreshes the snapshot. NVIDIA's driver CUDA capability is separate from the `nvcc` toolkit version; neither guarantees compatibility with a tool environment. PCI graphics information is included when `lspci` is available. Probes time out and unavailable information is labelled.

Choose one pipeline or **All pipelines**, then **Use Full power**, **Use Moderate**, or **Use Low**. These buttons save resource values in the default YAML and in the CPU/RAM budgets used by future run drafts. Full power uses all available CPU threads (up to 512). RAM starts from the lower of total capacity and currently available RAM, reserves at least 1 GB or 5% of capacity, and rounds down to whole GB within the app limit of 2,000,000 MB. Moderate uses half the threads and 60% of that RAM budget; Low uses a quarter of the threads and 30%, with a 1 GB minimum when available. The UI shows the exact budget before applying it.

Presets set execution budgets; they do not guarantee full utilization or that every database/tool will fit. HybAs assembly, SPAdes and polishing budgets are aligned with the selected RAM. Existing database-derived requirements, GPU settings, enabled tools and scientific thresholds are preserved. GPU details are informational: there is no generic CUDA toggle that makes every tool GPU-capable. Use **Edit settings** to correct an unexecuted draft under its existing run ID. Runs with analysis history use a separate revision. Ordinary Configuration edits made in another window are protected by revision checks.

## Check and repair tool environments

Each supported pipeline in **Install & update → Pipelines & environments** has **Install environments**, **Check environments**, and **Repair environments**. No sample or run draft is required. Checking is read-only and includes the native executable checks plus actual NanoPlot scatter/density HTML and PNG rendering when NanoPlot is part of the recipe.

Repair checks each selected environment first. Healthy environments are retained. Missing environments are deployed using the reviewed native recipe. Incomplete environments are retained under `<cache>/.bactologix-repair-backups/<job>/<recipe>` before native deployment; a failed or cancelled rebuild restores the previous incomplete environment. Backups are not automatically removed. Unknown failures in complete environments are reported for diagnosis without deleting those environments.

For the known shared QC conflict, repair recognizes **NanoPlot 1.46.2 + MultiQC 1.32** and runs a constrained Conda transaction for **Plotly 6.1.2 + python-kaleido 0.2.1**, then repeats the native and rendering checks. Package versions before and after the attempt are saved in `<workspace>/maintenance/<job>/<recipe>-repair.json`. This locally tested rendering workaround retains MultiQC's required Kaleido version; NanoPlot's upstream declared Kaleido requirement still differs, so the native QC recipe needs a future upstream dependency split. Other tool versions are not silently upgraded or patched.

Repairs run through the serialized job worker. Shared runs using the repaired cache see those package changes; frozen source and YAML files are preserved. Do not run external workflows or Conda mutations against that cache while repair is active. Normal **Run / resume** still never installs or repairs environments automatically.

## First use

1. **Install & update:** use **Connect existing** for a local checkout, or choose a version to download and set up. Bactologix reads the selected release's pinned Python and Snakemake requirements from its environment file, creates or reuses a separate runner, and verifies it before activation. If Conda is missing, managed setup first installs workspace-local Miniforge automatically. Streamlit is isolated from these environments.
2. **Samples:** choose **Add sample → Browse folders**, navigate to the sample folder and select it, or import CSV/TSV columns `sample_id,input_folder,read_mode`. HybAs uses `raw/illumina` and `raw/nanopore`. BaSIS needs `annotation/<sample_id>.fna`, `.faa`, `.gff`, plus `.gbk` when enabled modules require it.
   **Remove sample** is available in Registered samples and in the run-draft sample picker. It unregisters the folder and moves its inactive saved runs from **Current runs** to **Archived**. Queued/running runs remain visible. Files, frozen configuration, jobs and reports are preserved. Use **Restore** to bring a run back, or **Add sample** to register the folder again. Individual runs also have **Remove from list**.
3. **Configuration:** use the same category tabs, mode cards and switches as the draft editor. **Advanced** provides searchable sections and **Full YAML** for custom keys; YAML import/export and **Check settings** remain available. Each pipeline retains its own unsaved edits while switching tabs. **Save defaults** applies the configuration to future drafts and preserves existing runs. **Reload saved defaults** discards local edits. A stale editor cannot overwrite newer saved settings or database selections; download your edits before reloading if you need to keep them. Choose database/model locations in **Databases & models**.
4. **Runs → Create run drafts:** select samples, open **Run settings**, and customize the new drafts before creating them. Use category tabs and mode cards for Kraken/AWARE, Assembly, Quality and Databases; BaSIS has Modules, AWARE, DeepSafe and Resources. **Advanced** holds the searchable full field editor and **Full YAML** for custom keys. Finish in **Review** to check the selected samples and key settings; **Check settings** validates the editor input. Switching pipelines retains independent edits. **Reload saved defaults** resets this dialog to the currently saved configuration. Selected samples receive the same settings; create separate requests for different configurations. Saved defaults and existing runs are preserved. Each **saved run page** has the same category tabs for reading its saved values. Choose **Edit settings** to correct a draft, including one whose validation failed. Review the changes, save them to the same draft and choose **Validate run** again. If analysis has already started, the editor creates a separate revision so its results keep their original settings. Raw commands and YAML are under **Advanced**. Each draft copies workflow source, references only input files, writes a frozen resolved config, and has independent outputs and scheduler state. CPU/memory budgets are set above the editor; generated input/output paths are shown as managed settings. Native defaults shown for omitted settings are only added when edited, so opening the editor does not enable extra modules. Run **Validate run** first. Read its actual log, then prepare analysis tool environments or **Run / resume**.
5. **Results & reports:** native MultiQC/Safety reports are discovered by expected path, or register any existing local HTML. Embedded reports run in an isolated inner frame. Self-contained reports work best; use Open original for relative assets.
6. **Overview → Run live smoke test:** executes a real tiny Snakemake workflow using an installed controller and creates an HTML software-test report. It performs no biological analysis.

Diagnostic commands: `bactologix doctor`, `bactologix jobs`, and `bactologix smoke-test`.

## Browse samples and connect existing tools

**Add sample → Browse folders** opens a folder explorer on the machine running Bactologix. Use Home, Workspace, Computer, or a mounted Windows drive shortcut; navigate into the sample folder and click **Select this folder**. Folder name and read subfolders suggest the sample ID and read mode, which remain editable. No reads are uploaded or copied by this picker. It is an in-app explorer and requires no desktop GUI toolkit. Windows drive paths (`C:\Users\...`) and paths to the active WSL distribution can also be pasted into the picker.

Under **Install & update → HybAs/BaSIS → Connect existing**:

1. Browse to the pipeline Git checkout and **Inspect folder**, or expand **Search this machine** and scan. The default scan covers Home, the launch directory and `/opt` to depth four, with time/directory limits. It skips data/cache directories and symlinks. Choose a search root for other locations, including `/mnt/c` or another mounted disk. A quick scan is not a full-disk inventory.
2. Choose a detected Conda environment, browse to one, or leave **Create / reuse a Bactologix runner** selected. Environment discovery reads Conda metadata; connecting an existing runner executes the native Python/Snakemake/import checks before marking it ready. An incompatible runner is not activated or modified.
3. Optionally choose an existing writable Snakemake Conda cache, typically `<checkout>/.snakemake/conda`. An available cache at that location is suggested after inspection. Snakemake decides which environments match and may create missing ones during preparation; reuse of every old environment is not guaranteed.
4. Click **Connect installation** and inspect the job log. Bactologix copies the selected committed source locally and uses independent run outputs. It does not alter the original checkout or its local settings. Import other native settings in **Configuration**, then connect existing resources in **Databases & models**.

Only the reviewed source commits below can be connected for managed runs. Modified working-tree files are excluded from the source snapshot; the dialog flags tracked edits. ZIP-only copies without Git metadata need a Git checkout. Existing results can be registered as HTML reports; existing external runs are not adopted for in-place resume. Repair creates a managed runner and leaves a selected external environment intact.

## Find your work

- **Overview** shows active jobs, recent failures, recent runs and pipeline setup. It suggests a first setup/sample/draft action when needed.
- **Samples** contains registered input folders. Search by sample or path, create a draft for one sample, or open that sample's runs. Removing a sample retains its files and archives inactive saved runs.
- **Runs** contains current and archived drafts/history. Search by name, sample or run ID and filter by pipeline/status. Batch actions use the selected runs; selections outside the current filter are explicitly counted. Reset filters does not clear your selection.
- **Comparisons** combines saved-setting comparisons and variant creation. Select runs to compare their configuration and provenance, or choose a HybAs parent for independent variant drafts. Native reports remain the source of scientific results.

Open a run to use its dedicated page. Settings categories, **Activity** and **Results** stay with that run, and the URL records the selected run and section. Browser Back, Forward and refresh restore that location; unknown run links show a recovery action. Single-run validation/preparation/execution opened from this page switches to its Activity section. Batch jobs open Jobs & progress. When you save an edit to the same draft, **Activity** keeps the earlier attempts and their logs. The updated draft requires fresh validation.

URLs contain only the page, run ID and section, not configuration or input paths. Search filters, unsaved editor changes and comparison selections are session state, not saved in the URL. A run link works only in a workspace that contains that run. **Run software check** is available in Install & update.

## Run checks and environment availability

New runs inherit the swap allowance saved in the pipeline's **Default compute
resources**. For HybAs, **Calculate and fill swap allowance** uses the selected
Kraken index and the RAM HybAs can use. To change one draft, use **Edit
settings → Customize compute resources**, calculate the allowance, save the
draft and choose **Validate run**. See
[swap memory](docs/swap-memory.md) for capacity, performance and provenance details.

Saved-run **Overview → Run checks** separates inputs/saved files, pipeline/runner setup, native validation, frozen database paths and tool environment availability. The panel reports the scope and time of each check. **Runner set up** on an installation card refers to the runner only; it does not mean every analysis tool or database is ready. **Validate run** performs the native dry-run. Saved database paths remain visible under **Databases**, independently of later default changes.

After validation, **Check environments** asks the native workflow for its current environment inventory and checks completed folders in this run's own cache. This action never installs, deletes or repairs tool environments. The receipt is specific to the frozen configuration, source, runner and cache; completion markers are rechecked when the panel refreshes. It does not run executable probes or guarantee environments that later checkpoints may discover. Use the installation-level checker below for executable probes. Known missing/incomplete environments direct you to **Install environments**; normal execution retains its existing-environments-only guard.

Jobs show focused recovery guidance for recognized missing database, input-change and missing-environment failures, with the original full log still available. Active job counts refresh across workspace pages without interrupting focused fields or editing dialogs.

## Check and install tool environments

Each ready pipeline card in **Install & update** has two direct actions:

- **Install environments** opens the software selection. Choose the tools, then click **Install selected**. No sample or run draft is required. Existing matching environments are reused automatically; missing or changed requirements are prepared using the native recipes.
- **Check environments** opens a read-only check. Choose the tools, then click **Check selected**. Snakemake identifies the exact paths, checks deployment completion and runs the installed tools' executable/version probes. Missing, incomplete and failed environments remain distinct from verified ones.

**Reuse is automatic.** New pipeline installations inherit the previous active version's environment folder; retries retain their existing folder. Snakemake determines whether the environments match. There is no separate reuse button and no broad scan of unrelated Conda installations. The selected location remains visible on the setup card. Use **Check environments** for fresh evidence of which tools work.

**Normal runs never create, repair or replace Snakemake tool environments.** They use matching completed environments in the saved cache. If an updated recipe has no matching environment, the run stops with its missing path and an explicit installation choice. Use **Install environments** on a saved run or **Install selected** in the environment panel to authorize deployment. Dry-runs remain available before installation. Snakemake's native environment hashes still determine compatibility; a different recipe is not forced into an old environment. This policy also applies to environments discovered by checkpoints and Snakemake subprocesses.

**Advanced: environment storage → Environment cache folder → Browse → Save folder** changes storage or selects an external Snakemake cache. This section is collapsed by default. Save any folder change before checking or installing; unsaved changes disable those actions. Existing run drafts retain their original cache. Snakemake 9.6.2 invokes deployment scripts with an unquoted cache path, so choose a cache path without spaces or shell characters; Bactologix checks this before requesting installation. Source, workspace and database destination folders may contain spaces.

**Install selected** deploys only the selected environment recipes, then checks them. No samples, analyses or database download targets are scheduled. Optional environments remain optional for analysis. Compatible environments are reused from the installation's configured cache. A completed environment whose tools fail checks is retained for diagnosis; this control does not delete it. Follow progress in **Jobs & progress**, then reopen the environment panel for status and check time.

## Uninstall an older pipeline version

In **Install & update**, click **Uninstall version** and review the exact source folder and retained content before confirming. Only an inactive, unused managed source snapshot and its installation entry are removed. Shared runners, tool caches, databases, saved runs, results, logs and original connected checkouts remain on disk. This action does not reclaim their storage. For eligible managed environments and
runners, use **Storage → Reclaim disk space**. Its preview checks dependencies and
can retire an unused current selection without selecting a replacement.

Versions referenced by any saved run (including archived runs) or unfinished database download cannot be removed. Queued/running jobs also block uninstall. Modified, untracked or ignored source files and sources containing retained caches or checkouts must be preserved first. The app rechecks these conditions at confirmation; stale previews cannot remove a changed installation.

## Manage databases without editing YAML

Discovery includes registered Conda prefixes, pipeline resource folders, hidden Snakemake caches and bounded directory symlink traversal. The scan lists recognizable but incomplete locations with the missing files. Broad scans still have time, folder and depth limits; supply a specific folder if needed.

Open **Databases & models**, choose **HybAs** or **BaSIS**, and click **Auto scan**. Every selectable resource has its own name, location, **Browse**, and **Check location** controls. Detected installations appear in a dropdown. Add a specific scan folder to include another disk or a deeper directory; Windows Explorer paths work in WSL.

The scan preselects a preferred candidate for each unchanged field. It keeps a valid saved location first, then prefers a matching configured BUSCO lineage or a completed BaSIS resource receipt. Remaining ties use a stable path order, not a claim that a particular release is scientifically best or newest. A choice you edited yourself is retained. Review the selected release and lineage, then click **Save for future runs**. The server rechecks every changed selection before saving; stale configuration revisions and incomplete locations are rejected. **Reload locations** discards unsaved resource choices. **Use pipeline default** resets only that resource's owned path/metadata fields when saved.

- **HybAs:** Kraken2 and BUSCO may live on different disks. Bactologix creates a separate local link layout for each selection, writes the native shared-root configuration, and preserves earlier layouts for frozen run drafts. Database contents are neither copied nor downloaded.
- **BaSIS:** named entries cover AMRFinderPlus, CARD/RGI, VFDB, BacMet, antiSMASH, geNomad, MOB-suite, MLST/PubMLST, CRISPRCasFinder/CASFinder, PROSITE, ProtT5/classifier models, and the deep reference bundle. Folder selection resolves native file-backed resources such as CARD JSON and DIAMOND indices. Completed resource receipts retain allowlisted companion paths and recorded identities; executable overrides and analysis switches are not imported. Model/reference bundles require their companion files; a filename alone does not establish their identity.
- **Tool-managed resources:** Prokka, IntegronFinder, ISEScan and ICEscreen use resources inside their tool environments in the pinned adapters. They are labelled separately because a custom folder would not redirect those tools. MinCED needs no external database.

Discovery is a quick structural check, not a full checksum verification or compatibility guarantee. It scans configured locations, registered pipeline sources/caches, workspace resources and common folders, with limits of 5,000 directories, 3,000 entries per folder, seven levels and an eight-second traversal budget. The result reports reached limits and inaccessible folders. Directory symlinks are inspected without recursive traversal; hidden directories are skipped unless included as explicit roots. This is not an exhaustive inventory of every disk. The native workflow still performs its resource checks during preparation.

Saving affects future run drafts and preserves other analysis settings. To update an existing draft, open its details and click **Use saved databases**, or click **Update saved drafts** on this page to choose several runs. Review current/saved paths, select the valid changes, and confirm. A revised draft keeps the original inputs, pipeline version, environment cache, resource budgets and other settings; the selected paths are written into the configuration used by its command. A single revised draft opens immediately: click **Validate run** before preparing tools or running it. Active runs and reviewed follow-up requests cannot use this action.

Original drafts keep their frozen paths; independently changing database contents at those paths is outside this selection mechanism. Missing BaSIS resources continue to follow the saved `auto`/`manual` policy. Scanning and saving do not install environments or download databases. Use the separate download/preparation control to request preparation.

## Download databases to a chosen location

Each selectable database card has **Download and prepare**, or **Download and build** for Kraken2. Choose a writable parent folder with **Browse**, set threads/memory, and select the lineage for BUSCO. Bactologix creates a fresh subfolder, freezes a separate administrative configuration and invokes only the pinned pipeline's native database preparation target. Kraken2 uses the native standard database build, which can require substantial memory, storage and time. BaSIS uses its resource provider and required dependencies. Tool-managed resources are prepared through their tool environment instead.

The review dialog explains that native preparation may first install required tool environments. Downloads require the current recommended supported source snapshot and a ready runner. They do not use sample inputs or change saved analysis defaults. Native commands, receipts and provider logs remain available on disk; **Download log** includes recent provider output. A stopped or failed download offers **Resume download**, preserving its original destination, configuration and source identity. The native provider determines which partial work can be reused.

When preparation succeeds, click **Select downloaded location**, then **Save for future runs**. Paths are checked again at selection and saving. Earlier run drafts keep their frozen paths.

## Version and environment policy

The UI refreshes GitHub release/branch lists, resolves release tags to exact commits, and installs immutable source checkouts. The bundled catalogue is explicitly date-labelled when offline. Compatible immutable snapshots from this app release are always included, separately from moving branch entries. The alpha's reviewed execution adapters accept these source commits:

| Pipeline | Branch | Commit |
|---|---|---|
| HybAs | HybAs_v9.0.0-AWARE (recommended) | 780ee7086c15c49f2825800ec463327f009f14a6 |
| HybAs | Earlier compatible snapshot | 9477fd3b6578e23a84d6524e1c89e65e01590f03 |
| BaSIS AWARE | basis-aware / v0.4.0a2 (recommended) | 14f161a1f252a712053892961edf2275469c8dab |
| BaSIS AWARE | v0.4.0a1 (earlier compatible snapshot) | 1d2d96b266e98d956254d1a518ff5b437ab7a10a |
| BaSIS | snakemake-standalone (earlier compatible snapshot) | f66dfedd46da05ae79bf769e7e6fada91270d4d1 |
| BaSIS | snakemake-standalone (earlier compatible snapshot) | d2d2e7806df4d2f586dc4a11d5c1f980deb06857 |

Other listed versions can be downloaded; managed execution is withheld until their adapter contract is reviewed. Branch updates to a new commit therefore require a Bactologix adapter update before execution. Choosing a different installed version affects future drafts only.

BaSIS AWARE v0.4.0a2 generates the readable screening report automatically,
including **Results by tool**, full saved finding descriptions and qualified
**Tools finished** wording. After updating Bactologix, restart it, refresh BaSIS
under **Install & update**, and select v0.4.0a2 (or its recommended exact snapshot).
Complete setup/checks and create a new test draft using that installation.
Existing drafts keep their recorded version; saved reports require an explicit
report refresh to change their presentation.

Controller environments are keyed by pipeline, environment-file bytes and platform. Each reviewed release must explicitly pin Python (minor series or patch) and a complete Snakemake version in its Conda environment file. Setup installs those requirements, rather than whatever happens to be the newest Snakemake. The verified versions appear on the installation card and in the setup log. A changed definition creates a separate runner; a failed installation/check never activates the new version. Existing controllers are health-checked against the selected release before reuse. Repair prepares a fresh controller and retains the old one. Existing drafts use the repaired controller for the same source commit, and require a fresh native dry-run before preparation or execution. Their original controller path remains recorded as creation provenance. Snakemake uses a stable absolute `--conda-prefix` per pipeline outside version-specific source folders; its native content/pin/deploy-script hashing governs rule environment reuse. No environment or old run is routinely deleted. Database/model storage is separate. BaSIS's configured `resources.policy: auto` can download missing resources during an actual run. HybAs database provisioning remains the upstream explicit workflow/configuration responsibility.

One OS lock serializes jobs in each Bactologix workspace, including environment preparation. Child processes inherit the lock. The worker marks abandoned running jobs interrupted on recovery and pauses the queue for review. Run/resume uses normal Snakemake metadata and `--rerun-incomplete`; Bactologix never fabricates completion records, deletes scheduler locks, or weakens rerun triggers. The generated sample sheet and exact staged input-link mapping are verified before every launch. New drafts record streaming SHA-256 input fingerprints. Launch and reuse verify recorded content hashes as well as size/mtime; quick UI readiness checks use metadata without rereading large input files. Older drafts remain explicitly metadata-only and are not retroactively declared content-verified. Hashing can detect changed contents even when size and timestamp are preserved; it does not lock externally writable files throughout execution. Older drafts reconstruct their expected link mapping from recorded source identities, never from the current staged links; unverifiable drafts are rejected. Comparison clones must retain the parent’s exact input snapshot, including its file inventory. A failed execution remains failed after later successful dry-runs, and discovered reports show their source run status. Native workflow provenance may provide additional content checksums.

## Reviewed BaSIS AWARE follow-up

New BaSIS defaults leave DeepSafe disabled. Existing saved defaults and run configurations are preserved, so review them before creating new drafts after upgrading. Choose the supported BaSIS AWARE source under Install & update for new screening runs; older standalone snapshots remain available for their existing runs.

After a managed BaSIS AWARE screening run completes, open its results, then **Run details → Review follow-up**. Turn on **Enable DeepSafe**, review the references inherited from the screening and any selected placement catalog, then confirm that you reviewed the screening report. This creates a separate frozen follow-up request with its own source copy, configuration, job history and native dry-run. It invokes upstream `Followup.smk`, which verifies saved screening evidence and requires prepared resources; it has no screening or resource-download rules. Resource paths must be absolute. Bactologix fingerprints the saved screening prerequisite files and rejects changed evidence before launch.

Completed BaSIS result variants also support **Review follow-up** starting with a53. Their inherited content is verified before the request is created. The follow-up retains its parent link and uses its own entry point and evidence checks; the screening variant's restore commands are not part of follow-up execution. If an earlier application version created a follow-up that fails because its `variant.json` is missing, update and restart Bactologix, then create a new reviewed follow-up from that completed screening variant. Existing requests and their logs are preserved.

In the new follow-up request, choose **Validate run** and inspect its log, then **Check environments**. Use **Install environments** if required before **Run / resume**. The follow-up configuration overrides the saved screening's DeepSafe settings; an empty `resource_receipts` list does not supply missing databases or references. If validation reports a missing resource, provide its already prepared absolute path in the reviewed follow-up configuration. Do not edit the completed screening configuration to enable follow-up.

The native follow-up entry point writes into the screening run’s `safety/deepsafe` and `safety/deepsafe-report` folders. Multiple follow-up requests therefore share those outputs; they are not independent output variants. The latest executed follow-up request owns the displayed follow-up report. Earlier requests retain their configurations and job logs. A failed latest attempt is labelled failed even if a report from an earlier attempt remains on disk. Screening reports remain separate.

## Alpha boundaries

- HybAs and BaSIS run in separate controller environments; no analysis tools or databases are installed by pip.
- Batch drafts are supported; jobs execute sequentially. Parallel analysis and remote/HPC execution are not implemented.
- **Create variant** now branches from eligible completed intermediate results. HybAs checkpoint reuse, BaSIS native cache import and MICP property checkpoints have distinct reviewed boundaries. New drafts remain independent. See [Result variants](docs/result-variants.md) for coverage, integrity checks and outstanding native acceptance; unreviewed configuration changes require recomputation.
- Existing reports can be opened; existing runs are not adopted for in-place resume. A managed run can resume its own native outputs.
- A version switch never rewrites prior run configuration. Changed YAML requires a new draft.
- Automatic report discovery indicates an existing file, not scientific validity. User-registered reports are explicitly user-selected.
- Repair checks the controller; damaged rule environments require diagnosis using their native logs. The app does not automatically delete failed environments.
- Actual analysis requires valid input data and relevant resource databases. A software smoke test does not validate biological outputs or every external tool.

## Development

```bash
python -m pip install -e . pytest build
python -m pytest
python -m build
```

`src/bactologix`: HTML/JS/CSS component, Streamlit action bridge, CLI, SQLite store, GitHub catalogue, version-specific adapters, detached worker. `tests`: subprocess/queue, immutable source/config and input contracts, report containment, and Streamlit component trigger checks. The packaged HTML component preserves the original prototype’s design; its production data and actions come from Python, with no seeded examples or simulated workflow completion. `VALIDATION.md` records the checks performed for the supplied build. GitHub Actions runs Python 3.11/3.12 tests, pinned upstream dry-runs, an empty saved-screening follow-up, package checks, and a separate real Chromium-to-Streamlit test. No native biological analysis is performed by CI.

Credits and RIS/BibTeX/CFF/plain-text citations are in the UI and package data. GitHub's **Cite this repository** entry uses the root [CITATION.cff](CITATION.cff). Cite the pipelines, tools and databases used as well as Bactologix.

## License

Bactologix is released under the [MIT License](LICENSE), copyright (c) 2026 Jimi Goldstein. The license is included in the wheel and source distributions. Upstream templates, pipelines, tools and databases retain their respective licenses; bundled upstream notices are in `src/bactologix/data/LICENSE.*`.

## Publishing application updates

After a version bump and changelog entry reach `main`, the software workflow publishes the wheel and source archive only after both Python matrices, Chromium and environment deployment succeed. The publication job uses the tested Python 3.11 artifact, uploads to a draft, verifies GitHub asset digests using the application updater’s acceptance rules, and publishes it with alpha/beta/RC versions marked as prereleases. Existing published assets are never replaced; a new update needs a new package version. Workflow dispatch on the matching branch can retry a failed publication. Checked `.devN` versions publish from `development` using `dev-v` tags, separate Dev download assets and the Dev installer bundle; regular versions publish only from `main`. Existing regular installers do not recognize the Dev download assets.


## GeneScope and first-time setup

See [GeneScope setup](docs/micpscope.md). New pipeline installations prepare their pinned Snakemake runner and tool environments; updates preserve compatible caches.

### Reviewed pipeline releases

The version picker separates stable releases from prereleases, displays installed/latest/recommended versions and dates its cached catalogue. Refresh checks GitHub releases and the official [compatibility registry](compatibility/README.md). Newly reviewed compatible releases can be enabled without an app rebuild. Unreviewed commits remain source-only; changed interfaces require an adapter update. Existing saved runs keep their source/configuration and retained approval.

The recommended compatible release appears first. **Refresh from GitHub** updates the default selection when a newer reviewed release is found; a version you explicitly select stays selected. Installed snapshots are labelled separately. Select the desired release and click **Download and set up** to install it; refreshing alone does not update the installed pipeline. Use **Source type → Releases** to hide legacy snapshots and branches.

Reviewed BaSIS follow-up can use an explicitly selected compatible installed version. See [the source and scope workflow](docs/REVIEWED_FOLLOWUP.md).


### HybAs identification review

With a compatible HybAs AWARE 9.0.2 pipeline, open **Run settings → Kraken & AWARE**
and enable **Pause after identification**. The default remains automatic
end-to-end execution. The target TaxID can be blank while identifying an unknown
sample. Start with native validation and environment setup as usual, then choose
**Start identification**.

When Kraken finishes, the saved run shows **Awaiting researcher review** and
releases the worker for other jobs. Choose **Review identification**, search the
reported taxa by name/TaxID, and either accept AWARE or choose a manual target.
**Preview filtering** shows the name, rank, and independent platform actions.
Changing the choice invalidates that preview. **Save for later** persists the
choice without starting work; **Confirm target & continue** freezes a decision
and queues continuation. The choice survives closing/reopening the app.

Continuation validates the new plan and checks its environments. If more tools
are needed, use **Install environments**, then **Continue run**; the application
does not silently install them. Matching merged reads and Kraken results are
reused with the same native scheduler state. The original YAML, earlier reports,
immutable decision and each phase's computational job records remain retained.

This is a dedicated continuation, not **Edit settings** (which creates a separate
draft). Finalized targets cannot be silently replaced. Older saved runs retain
their original source and behavior; select the updated pipeline for new drafts.
Manual TaxIDs must be resolvable from this run's Kraken report. Database/input
identity follows the native pipeline's recorded resource checks. New app drafts
also record and recheck input SHA-256 fingerprints before launch or reuse; legacy
drafts retain their original metadata-only identity. Saved classification evidence
uses SHA-256 checksums.

## Independent development installation

For side-by-side experimental testing of Bactologix, HybAs, BaSIS and GeneScope, see [Bactologix Dev](docs/DEVELOPMENT.md) and the [Dev installation instructions](docs/development-install.txt). Dev owns separate environments, workspaces, caches and resources, and installs only explicitly catalogued development pipeline builds.

### Generated output preservation

Open **Results & downloads → All tool outputs** to browse native products, intermediate files and retained histories. See [Output preservation](docs/output-preservation.md). Research records are retained until explicitly removed through reviewed storage controls.

Before testing a fixed release combination, follow the [validation baseline procedure](docs/validation-baseline.md). Record the actual environments, input identities and database/model identities used by each run.
