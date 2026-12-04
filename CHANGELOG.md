## 0.1.0a178.dev1 — Lucy context and accessibility

Lucy keeps recent choices and screen controls when older dialogue needs to be shortened. The default local context is 8,192 tokens. Spelling suggestions help find catalogue entries. A suggestion alone cannot execute an action.

Choose Basic, Local or Assisted in Lucy settings. Local checks workspace jobs and resource pressure. Assisted offers an editable, single-question handoff. Existing Direct OpenAI settings retain their separate behavior.

This preview adds keyboard focus handling, reply announcements, a return to the latest message, resource interval readings, disabled-control explanations where supplied, and local notification, version and citation lookups. The detailed source map retains the date and version of the earlier audit.

## 0.1.0a177.dev1 — Lucy workspace coverage and job visibility

Changes span workspace navigation, job visibility, output listings, queue handling, chat diagnostics and the command catalogue. See the [Dev177 reconstruction record](docs/history/dev-174-177/177/).

## 0.1.0a176.dev1 — Screen map and recorded interface scenarios

The package added a screen map and scenario records. It also changed the command catalogue, command-line interface and review display code. See the [Dev176 reconstruction record](docs/history/dev-174-177/176/).

## 0.1.0a175.dev1 — Screen readings and workspace management

The file comparison shows changes in screen readings, sample registration, storage management, database records and the Lucy catalogue. See the [Dev175 reconstruction record](docs/history/dev-174-177/175/).

## 0.1.0a174.dev1 — Lucy report summaries and conversational review

Changes covered report summaries, links between answers and displayed evidence, and how Lucy interprets replies to a pending review. See the [Dev174 reconstruction record](docs/history/dev-174-177/174/).

## 0.1.0a173.dev1 — Lucy AWARE, report questions and current citations

Lucy AWARE opens with the current screen and selection. In a report, choose **Read this report** to ask questions about its contents. The larger chat window follows the latest reply and keeps workflow buttons in their own panel. **Save and edit options** opens the draft in the native editor after saving it.

The packaged Bactologix citations in CFF, BibTeX, RIS and plain text now match the application release. The release checks verify that those formats stay in sync.

## 0.1.0a172.dev1 — Lucy workflow buttons and conversation diagnostics

Lucy keeps the conversation and message box together, with workflow buttons and review controls in a separate actions panel. Start Assembly, BaSIS, or GeneScope from the same panel. Export the Lucy session to trace how a request was interpreted, what actions were proposed and what Bactologix returned.

## 0.1.0a171.dev1 — Lucy in the Dev workspace

Open Lucy from the top bar to select a provider and save an OpenAI key for the signed-in Linux or WSL account. Guided assembly and chat use the current workspace. Lucy shows the sample and effective draft settings before approval and reports the saved run ID.

## 0.1.0a169.dev1 — Find saved results and build a pipeline sequence in chat

Ask Lucy “Check my results,” “Any assembly results ready?” or simply “Reports.” Lucy checks the workspace for saved outputs even when Ollama is offline. “Isolate 13 results” looks up that isolate’s outputs. If several isolates match, choosing a numbered option completes the lookup. A follow-up such as “reports” keeps the selected isolate.

Ask “Can we build a pipeline?” to begin choosing installed pipeline steps and registered samples. “Pipeline sequence” returns to the current setup step. Lucy shows the draft for review before saving. Say “anyway” to drop a pending chat request while keeping saved workspace records.

## 0.1.0a168.dev1 — Use Lucy across the workspace and ask about saved results

Lucy’s catalogue now explains the native controls, backend requests, pages, dialogs, fields and dynamic actions in this build. Search by task or browse by type or area. Each entry identifies its source and how it can be used.

* Ask Lucy to archive or restore a run, review deletion for one run, or prepare an email with the selected run’s reports. Deletion uses the native cleanup preview and acknowledgement. Email produces an Outlook draft or a downloadable message for review.
* Ask for GC content, N50 and other final HybAs metrics, or read the AMR findings and PathogenFinder2 score recorded by a selected BaSIS run. Lucy identifies the source, asks when several results match and distinguishes missing evidence from a measured zero.
* Ask about read-specific polishing settings and the available evidence for the selected run. “Check resources” reports workstation capacity or job observations with their scope and freshness.
* Set up a sequence from installed pipelines and registered samples in chat. For a single draft, Lucy can guide validation, environment checks and execution, or queue the reviewed steps together. Each dependent step requires success of the preceding step for the confirmed run revision.

## 0.1.0a167.dev1 — Browse Lucy’s command catalogue in a centered chat window

Lucy opens in the center of the Bactologix browser with the workspace’s rounded corners and shadow. Long conversations scroll inside the window and the workspace keeps its size when you open or close chat.

Ask “Show the command catalogue” or “Search the catalogue for drafts.” Conversational entries describe required context, inputs, effects and how to check the outcome. Feature guides answer questions such as “How do I check my environments?” and identify the native controls and results to look for. Draft lookups retain the requested isolate through numbered selections and follow-up questions. The native inventory identifies the controls, pages and backend actions in this build. Developers can export the catalogue and model-callable schemas with `bactologix-dev catalogue --json` and `--tools`. The local planner can use a different installed Ollama model and a configurable context window.

## 0.1.0a166.dev1 — Find saved drafts and current runs in Lucy

Ask about waiting drafts from any page. Choosing an isolate from a numbered shortlist completes the original current-runs lookup.

## 0.1.0a165.dev1 — Keep Lucy grounded in the selected isolate, saved draft, and results

Numbered replies select from the displayed shortlist. Lucy explains settings using the draft’s recorded inputs and workflow version, previews supported HybAs edits, and saves them to the same draft. Run checks and launches use the selected run and its native readiness checks. Ask which isolates have HybAs results to find recorded outputs.

## 0.1.0a164.dev1 — Ask Lucy about samples and start an assembly in chat

Lucy answers registered-sample counts from the current workspace, opens sample registration on request, and recognizes assembly requests such as “run an assmble on isolate 1.” These requests work with Ollama offline. Assembly setup resolves the isolate and lets you review the draft before launching.

## 0.1.0a163.dev1 — Operate Bactologix from Lucy chat

Lucy can navigate workspace pages, use available controls, enter form values, read the active view and carry a request through multiple steps. The conversation stays open while the workspace responds. Actions use the same controls and validation as the desktop interface.

## 0.1.0a162.dev1 — Create a run draft in Lucy chat

Ask Lucy to create a HybAs draft for an isolate or a BaSIS draft from a saved HybAs output. Lucy asks for missing details in the conversation and shows the saved run ID when creation finishes. You can discuss the read mode and set CPU cores and memory before saving. You can keep typing or close Lucy while she works. Find the saved draft in Runs.

## 0.1.0a161.dev1 — Lucy workspace assistant

- Open Lucy beside Notifications from any workspace page. The assistant keeps the last selected isolate during the session and includes the saved HybAs assembly chooser for BaSIS.

## 0.1.0a160.dev1 — Select a saved HybAs assembly for BaSIS

In Samples → Isolate assistant, choose saved assemblies by isolate, AWARE configuration, polishing and date. Review the source before opening the normal BaSIS draft editor.

## 0.1.0a159.dev1 — Select a HybAs draft isolate by chat

In Samples, open Isolate assistant, scan your input folder, and select a folder for the standard HybAs draft editor. Windows Ollama with gemma4:e2b can suggest matches for free-text requests. Review the exact folder and read mode before opening the draft.

## 0.1.0a158.dev1 — Reclaim Windows space after Ubuntu cleanup

After deleting eligible files from the Ubuntu workspace, cleanup asks Ubuntu to release unused disk blocks and reports the measured change on the Windows drive when available. The Windows desktop offers offline reclamation for the registered Ubuntu virtual disk when additional space is needed.

## 0.1.0a157.dev1 — Track live workflow processes and recover the desktop

Long runs can start thousands of short-lived helper processes. The execution monitor and its independent watchdog release identities after confirming those processes exited. The 8,192-process limit continues to guard the concurrently tracked live workload.

When Job recovery has verified that the known processes exited and recorded the need for a restart, closing the desktop can return control to the user. The attempt stays available for a fresh ownership check after restart. The Windows launcher shows the remaining job count during ordinary cleanup and tells the user when a manual recovery step is needed.

## 0.1.0a156.dev1 — Share reviews of individual BaSIS catalog entries

Collect references before review and record which revision or named part a colleague checked. Share the collection with its unreviewed entries, or return the reviews of a selected part.

## 0.1.0a155.dev2 — Track comparator gaps by family

Family coverage and its TSV export include each profile’s recorded comparator gaps. The follow-up dialog keeps advanced settings attached to the review in which they were edited. Includes the guided follow-up and sequence settings introduced in dev1.

## 0.1.0a155.dev1 — Guided pipeline sequences and DeepSafe follow-up

Review each pipeline’s settings within a sequence. Completed BaSIS screenings have a guided DeepSafe follow-up that shows the reference selection before creating the draft. The reference inventory distinguishes comparison coverage from the placement panels declared by the selected registry.

## 0.1.0a154.dev2 — Keep DeepSafe settings and reference coverage in view

Includes the BaSIS reference inventory and versioned catalog extensions. DeepSafe activation controls appear above the inventory. The database save bar stays pinned only while a location has unsaved changes.

## 0.1.0a154.dev1 — Inspect and extend BaSIS reference catalogs

BaSIS setup shows the comparison references and placement panels supplied by the selected source. Researchers can start a new catalog version from bundled resources or a saved catalog and retain the earlier version for existing work.

## 0.1.0a153.dev1 — Choose saved HybAs outputs in a regular run

The BaSIS and GeneScope run wizard can create drafts from completed HybAs runs. Sources are grouped by isolate, with their saved polishing and AWARE settings visible when choosing between assemblies. You can reuse different source assemblies in the same batch.

## 0.1.0a152.dev1 — Sequence controls and job recovery

Pipeline sequences can cancel their outstanding jobs and remaining steps. Drafts and finished sequences can be removed while retaining their runs and outputs. Activity and the updater guide users through checking an interrupted job and resuming an empty queue. Report actions now align beneath each title, with equal-width buttons that adapt to the available space.

## 0.1.0a151.dev1 — Recover jobs that block an update

The updater identifies each blocking job. Activity and Run show controls for the active attempt and can recheck process ownership. An incomplete process record can be resolved after a verified kernel restart. Older Dev installations can use the standalone job check before updating.

## 0.1.0a150.dev1 — Pipeline sequence builder and browser support

Pipeline sequences now have their own sidebar workspace. Choose the order, add or remove isolates, and select compatible saved results for each isolate. The review shows which steps will run. GeneScope can use completed HybAs outputs from isolates originally imported with a read manifest.

Support opens in the browser from the sidebar. A reviewed log can be copied for pasting in ChatGPT or downloaded as a text attachment.

## 0.1.0a149.dev1 — Pipeline sequences

Runs can sequence saved HybAs drafts or assemblies with BaSIS and GeneScope. Pilot review holds remaining isolates until release. Combined results can be copied per isolate.

## 0.1.0a148.dev1 — Consistent action alignment

Report rows and repeated workspace controls align their actions to the left, including when secondary actions are unavailable.

## 0.1.0a147.dev1 — Variant availability in Comparisons

Completed runs show whether their specific pipeline release supports checkpoint reuse. Other releases offer a new independent draft from the saved settings.

## 0.1.0a146.dev1 — Optional unattended delivery

Run setup can save a verified results copy per isolate after successful completion. The sidebar credits Jimi Goldstein.

## 0.1.0a145.dev1 — Reviewed results delivery

Completed runs can copy final results and Methods to a local synced isolate folder on request. The workspace retains all original outputs.

## 0.1.0a144.dev1 — Pipeline-specific report listing

The Safety report appears only on BaSIS runs. Existing HybAs runs use the corrected listing when reopened.

## 0.1.0a143.dev1 — Report viewing and sharing

MultiQC plots render inside the sandboxed viewer. Results can open an Outlook draft with the native reports and recorded Methods. Sidebar support actions open ChatGPT in the browser and allow a reviewed log handoff.

## 0.1.0a142.dev1 — Storage alerts during workflows

Missing and stale storage readings show manual-check advice. Running workflows pause only on a fresh protected Ubuntu reading strictly below 5 GiB.

## 0.1.0a141.dev1 — Desktop reconnection

An established desktop session stays open during prolonged SQLite contention and a delayed launcher heartbeat. Other storage appears alongside protected storage in the resource monitor.

## 0.1.0a140.dev1 — Role-based storage protection

Only Linux root and its WSL backing volume control the storage guard. Dedicated swap, temporary and output mounts are monitored independently.

## 0.1.0a139.dev1 — Report regeneration and curated references

Refresh a completed run to review the HybAs polishing trajectory and the BaSIS follow-up outcomes from retained evidence. Open **Databases & models → BaSIS** to check, build or verify a researcher-curated catalog. The optional DOI lookup prepares a citation for review. In a new follow-up, researchers can select a catalog containing an approved local placement registry.

Resource Monitor shows the most recent Windows heartbeat observed for the running job’s own launcher. When a current observation is unavailable, it labels the last pulse recorded with the job.

The PDF export helper can retry missing reports from an earlier export and preserve completed PDFs.

## 0.1.0a138.dev3 — Research report evidence downloads

When a research report uses measurements from an earlier report edition, its validation page can open the six original measurement tables from the same run alongside the newly rendered tables. The edition verifies the source of each downloadable table.

This Dev update includes the compact monitor, in-app report regeneration, HybAs 10.0.0a12 and the BaSIS handoff checks.

## 0.1.0a138.dev2 — HybAs polishing reports

The recommended HybAs 10.0.0a12 build combines the polishing density atlas and saved-report regeneration with a visible Experimental label on AWARE reports. This build includes the compact resource monitor and BaSIS annotation handoff checks from dev1.

## 0.1.0a138.dev1 — Resource monitor and research reports

The resource monitor fits progress, observed Kraken2 output growth, memory, swap, free space and trend charts into the desktop overview. Open Measurement details for timestamps, paths and provenance.

Use **Regenerate report** from the run results, Reports list or report viewer to save a new report edition. For HybAs, regenerating the research report also rebuilds its trajectory and validation pages from saved measurements when available. If validation is missing, choose **Polishing validation** first and review the measurements it needs. Original outputs remain available.

The Dev catalog recommends HybAs 10.0.0a11 and recognizes its polishing-validation environment during setup. Creating a BaSIS draft checks that the required annotation files contain data.

## 0.1.0a137.dev2 — Desktop trajectory preview

Embed the saved polishing plot and measurements in the isolated report viewer, including completed runs with retrospective measurements.

## 0.1.0a137.dev1 — HybAs polishing trajectories

Adds the HybAs 10.0.0a8 development source for stage-specific research measurements.

## 0.1.0a136.dev1 — Uniform storage reserve

- Every monitored volume uses a 5 GiB stop floor. Fresh readings above 5 GiB permit recovery and qualify for the existing bounded active-command stale-reading retry. No early capacity warning above the floor.

## 0.1.0a135.dev1 — Storage pause and resume history

- New job attempts record each storage pause, resume request and outcome in an append-only job journal. Resource JSON and ZIP include event timestamps, sequence numbers and elapsed intervals.

## 0.1.0a134.dev1 — Monitoring cycles and storage timing

- Resource detail records observed desktop pulses, source times, current phase and observed Kraken2 Nanopore output records. Storage measurements distinguish probe time from status-write retries. Dedicated swap readings above their stop floor qualify for the bounded active-command recheck when data drives have headroom.

## 0.1.0a133.dev1 — 2026-11-21 · Compact drive warnings

- Resource use shows a compact orange indicator for each drive below the warning threshold. Storage protection and resume controls retain their existing behavior.

## 0.1.0a132.dev1 — 2026-11-21 · Windows heartbeat file contention

- A Windows reader blocking heartbeat replacement leaves the previous heartbeat intact. The launcher retries on the next poll and records the delay and recovery in launcher-events.log. Install the updated Windows Dev launcher to apply this change.

## 0.1.0a131.dev1 — 2026-11-21 · Windows launcher shutdown

- The Windows launcher asks before stopping jobs after the browser disappears. Choose No to reopen. Launcher cleanup no longer submits a quit request after an error. Install the updated Windows launcher with the Dev setup executable.

## 0.1.0a130.dev1 — 2026-11-21 · Dedicated swap volume reserve

- Dedicated Windows swap drives stop at 5 GiB free and can clear a previous storage stop above 5 GiB. Data and shared drives stop at 10 GiB and recover at 15 GiB.

## 0.1.0a129.dev1 — 2026-11-21 · Desktop heartbeat recovery

- Jobs continue when desktop heartbeat measurements lapse. The session status records the disconnect and recovers on a fresh heartbeat. Explicit close and stop requests still stop owned work.

## 0.1.0a128.dev1 — 2026-11-21 · Alpha · Draft creation and input progress

- **Create drafts** acknowledges the click immediately. During longer input reads, the app shows the current filename and how much of that file it has read. The save button stays disabled while the request is in progress.
- The first Overview uses the workflow fingerprint recorded during the save. Automatic swap sizing and the first Overview read current CPU and memory capacity without repeating a full hardware inventory.
- Separate run revisions and drafts from imported AWARE manifests reuse input hashes calculated during the same save. Subsequent launches still verify the saved inputs.

## 0.1.0a127.dev1 — 2026-11-21 · Alpha · Faster run controls, job history and workflow locks

- **Jobs & progress → Clear job history** hides finished attempts across all filters. Saved runs retain their logs and outputs. Queued and running jobs appear in history when they finish.
- **Workflow locks to review** shows saved runs with leftover scheduler locks even after their history has been cleared. Choose **Review lock** to check ownership before requesting a native unlock.
- **Run / resume** checks input metadata when queueing. The worker verifies saved input fingerprints before native execution. Live RAM and swap checks read available capacity directly.
- A lock check on a workflow with no lock returns before inspecting inputs. Background progress refreshes reuse unchanged history and configuration data.
- On Windows, **Workspace tools → Close Bactologix** shows closing progress and sends the stop request directly. The updated Windows launcher also recognizes a confirmed exit of its dedicated browser sooner.

## 0.1.0a126.dev1 — 2026-11-20 · Alpha · Workspace stop controls and resource monitoring

- Closing the last Bactologix desktop window stops its work. The worker can receive a Stop request while the workspace database is busy.
- During an active command, the worker can keep monitoring disk space, the desktop session and Stop requests while it retries a busy database. Starting another command requires fresh controls.
- A measured 10 GiB or less on a monitored drive stops active work and blocks the workspace queue. Use **Jobs & progress** to check recovery after every required drive reaches 15 GiB free, then choose the work to resume.
- The **Resource use** window fits the screen and shows system RAM, swap and remaining disk space separately. A high percentage of swap use alone does not trigger a stop.

## 0.1.0a125.dev1 — 2026-11-20 · Alpha · Reconnecting after a delayed WSL heartbeat check

- When WSL resumes after a long gap in desktop monitoring, Bactologix can check whether the same Windows launcher is responding before interrupting its job. The worker can recover even when it checks the session before the main launcher does.
- A confirmed close or Stop still ends the job. Existing storage checks apply when a suspended command resumes. Install this update through **Update Bactologix** in the Dev app.

## 0.1.0a124.dev1 — 2026-11-20 · Alpha · Desktop monitoring during a delayed workspace check

- Bactologix Dev watches the Windows launcher's heartbeat independently while it checks the workspace. A delayed check can continue the session when those observations confirm that the same launcher stayed connected throughout the delay.
- If the supervisor declares a disconnect, the launcher log records how old the last observed heartbeat was and whether a newer matching heartbeat was present. The fix works with the existing Windows launcher.

## 0.1.0a123.dev1 — 2026-11-20 · Alpha · Storage checks during active runs

- During a running command, **Rechecking storage** appears if a reading is delayed and every monitored volume last had at least 20 GiB free. Bactologix requests another reading and allows the same command to continue if fresh measurements arrive within 15 seconds of the last sample.
- A reading of 10 GiB or less still triggers an immediate pause. A new command and a manual resume each require a fresh storage check. The job log retains the reason for a pause even if the tools take too long to suspend.

## 0.1.0a122.dev1 — 2026-11-20 · Alpha · Windows desktop connection

- Bactologix rechecks the Windows launcher's heartbeat when a read briefly fails or the Windows and WSL clocks differ slightly. The worker can continue the current job when it confirms the same desktop session is still open.
- The job log records whether Bactologix received a stop request or lost contact with the desktop session that launched the job.
- If a workspace database lock delays the next screen update, the app labels the last available view and retries automatically.

## 0.1.0a121.dev1 — 2026-11-20 · Alpha · Workflow monitoring and task progress

- During a workflow or setup command, the worker keeps a workspace database connection open. If the database stays locked after 30 seconds of retries, the worker can suspend the tools it owns and wait up to five more minutes for access to return. The same command can continue after the worker checks for a stop request and verifies the required storage. An existing storage pause still requires **Resume run**.
- **Jobs & progress** shows completed tasks, the current plan total and the names of active tasks beside CPU and memory usage when the workflow reports them. A retry shows the tasks in its own plan.
- When the worker regains access to a locked workspace database, the attempt’s activity records **Workspace connection restored**. The workflow log records which tasks completed.

## 0.1.0a120.dev1 — 2026-11-20 · Alpha · Kraken swap calculation

- **Calculate and fill swap allowance** fills the form with the smallest whole-MB allowance that covers the selected Kraken requirement with the RAM HybAs can use. The calculation checks usable swap after reserves and the combined memory limit.
- Save the draft or pipeline defaults to keep the calculated allowance. Use **Validate run** to check the saved settings against current capacity before launch.
- Select **Calculate swap for each new HybAs draft** in pipeline compute defaults to size future drafts against their selected database and available memory automatically. Each saved run records its own numeric allowance.

## 0.1.0a119.dev1 — 2026-11-20 · Alpha · WSL storage monitoring

- During brief gaps in Windows storage updates, Bactologix can measure free space through the same drives in Ubuntu when their identities have been verified. The Windows launcher also retries brief file-sharing conflicts when publishing its readings.
- The run page shows **Paused — ready to resume** when all required drives pass their checks. It retains the original reason for the pause, and **View log** records the specific error or low-space measurement.

## 0.1.0a118.dev1 — 2026-11-20 · Alpha · Windows storage checks

- The Windows Dev launcher can measure free space on the drives holding the WSL distribution and its swap file when Ubuntu cannot start Windows PowerShell. Install the Windows Dev setup package to update the launcher.
- The run page distinguishes a failed storage check from a measured shortage. It explains when the check will retry and when you can choose **Resume run**.

## 0.1.0a117.dev1 — 2026-11-20 · Alpha · Match HybAs 10 memory validation

- The Kraken swap calculator uses the same physical RAM ceiling as the selected HybAs 10 build. It accounts for Auto, an explicit `total_mem_mb`, and Linux or WSL container limits.
- The calculator shows requested RAM, the RAM HybAs can use, and the effective scheduling budget after adding swap. Applying a recommendation changes only the swap allowance in the draft.
- Run and revision reviews show the usable swap at the last hardware check and the exact shortfall when the requested allowance exceeds it.
- **Edit settings** can save changes to an unexecuted draft under its existing run ID, including after a failed validation. Activity keeps the earlier logs. Validate the updated settings before starting the run.
- Workflow monitoring retries brief SQLite locks while it supervises the running processes and continues to check disk capacity. Jobs & progress explains how to retry the same run after a persistent monitoring lock.
- Refreshing the notification window takes a database write lock only when there are changes to save. If Bactologix encounters a lock while saving a command's final status, its diagnostics retain the original error and any exit code observed before cleanup.

## 0.1.0a116.dev1 — 2026-11-19 · Alpha · Job network activity

- **Jobs & progress** shows live download and upload rates for each monitored job. **Resource use** shows observed totals, transfer history and when data last moved. Setup downloads by child processes such as Conda and MOB-suite are included.
- Unavailable readings and gaps in observation are marked. A quiet connection can accompany local work such as unpacking or indexing. Historic jobs keep their original records.

## 0.1.0a115.dev1 — 2026-11-19 · Alpha · Clear notifications and clean up failed work

- Open the notification bell and choose **Clear all notifications** to clear the current alerts. New alerts continue to appear.
- In **Jobs & progress**, choose **Clean up failed items** to review failed runs and files left by failed database or pipeline installations. Confirm the listed items to reclaim space. Shared databases, original inputs and files required by retained work are protected.

## 0.1.0a114.dev1 — 2026-11-19 · Alpha · Share an existing Kraken2 database

- Connect an existing Kraken2 index from a Windows drive or another local folder to HybAs in Bactologix Dev. **Save for future runs** records its location and **Calculate swap recommendation** reads the index files there.
- Dev reads the external index in place. Dev-managed downloads, builds and run outputs stay in the workspace.

## 0.1.0a113.dev1 — 2026-11-19 · Alpha · BUSCO lineage preparation in HybAs 10

- Add HybAs AWARE v10.0.0a7 to the Dev pipeline catalog. It verifies datasets extracted under BUSCO’s `lineages` folder and installs them in the location expected by HybAs. The controller and tool environment versions match v10.0.0a6.
- Select v10.0.0a7 in **Install & update**. Under **Databases & models**, open the HybAs BUSCO card and select **Download and prepare**. Once preparation succeeds, choose **Select downloaded location**, then **Save for future runs**.

## 0.1.0a112.dev1 — 2026-11-19 · Alpha · Keep environment setup running during brief workspace database locks

- During pipeline setup, keep the installer and its child processes under supervision while retrying a temporary workspace database lock for up to 30 seconds. Read pending stop requests as soon as access returns. If control remains unavailable, stop the owned processes and pause the queue for review.
- Keep the Windows desktop session open through brief heartbeat contention. Reuse the initialized workspace on progress refreshes while reading fresh job data.
- For a previously interrupted installation, open **Install & update**, select the pipeline version, and choose **Retry setup**. Bactologix reuses completed environments and verifies the installation.

## 0.1.0a111.dev1 — 2026-11-18 · Alpha · Unlock maintenance without analysis memory requirements

- Allow guarded native workflow unlock when the saved analysis RAM/swap budget exceeds current free capacity. Unlock performs maintenance only and no longer applies analysis memory admission checks.
- Keep queue/worker ownership, active-process inspection, frozen run/source checks, lock identity verification and writable-folder checks at review, submission and execution. Native unlock preserves the saved resource arguments and leaves the queue paused.
- Continue enforcing current memory capacity for analysis validation, run and resume. Preserve saved settings, inputs, outputs, database selections and reset deletion protections.
- Reproduce the reported 98,160 MB swap allowance / 72,704 MB usable swap case in regression tests, including native unlock and unchanged analysis rejection.

## 0.1.0a110.dev1 — 2026-11-18 · Alpha · Large workspace reset review

- Give full workspace reset and interrupted-reset recovery a dedicated large-workspace scan budget, instead of sharing the ordinary 300,000-entry / 30-second cleanup limits.
- Show live scan stage, entry counts and elapsed time. Cancellation stops the traversal between filesystem operations; partial totals are labelled incomplete and cannot authorize deletion.
- Preserve full file identity inventories, fresh verification before deletion, native process/lock checks, original inputs, linked databases and separate managed-database confirmation.
- Bound inventory metadata and scan duration, identify the specific limit when a review cannot finish, and prune obsolete reset previews while retaining pending work and recovery receipts.

## 0.1.0a109.dev1 — 2026-11-18 · Alpha · Responsive Storage and workspace reset access

- Move Reset workspace into the top-right Workspace tools menu, available without loading Storage first.
- Separate registered-location loading, size measurements and cleanup discovery. Long observations use bounded background tasks with local progress, cancellation and retry; late or stale results are discarded.
- Keep cleanup discovery explicit and avoid duplicate source Git scans within one display request. Deletion previews and execution retain fresh ownership and dependency checks.
- Run database scans/checks and saved-run editor loading in the background. Opening the editor reads saved settings; saving revisions and launching still verify original inputs and workflow identities.
- Preserve pipeline versions, scientific parameters, database selections and generated data. This is an application responsiveness update, including the regular channel used with frozen HybAs 9.

## 0.1.0a108.dev1 — 2026-11-17 · Alpha · Reviewed reset and responsive setup

- Add a developer workspace reset with an exact deletion preview, typed confirmation, separate managed-database opt-in, process checks and recoverable deletion receipts. Original inputs, manually linked databases and application/bootstrap files are protected.
- Add Download again for a separate database snapshot. Existing selections and saved runs remain unchanged; a new provider snapshot may differ from the old database.
- Open saved-run settings without rehashing raw reads. Run database scans/checks, reset previews and compute recommendations in bounded background tasks; stale results do not override newer selections.
- Calculate Kraken swap guidance from database size, the selected RAM budget, usable active swap and required storage volumes. Use recommendation fills editable controls; it does not alter Linux/WSL or start a run.
- Support the checked HybAs documented-default Medaka selection policy, preserve strict semantics for older saved runs, and disclose recorded fallback in Methods.

## 0.1.0a107.dev1 — 2026-11-17 · Alpha · Preserve run ownership during monitoring failures

- Retry brief SQLite control-read contention with bounded delays. Record monitoring interruptions separately from native tool failures, preserve process identities and block recovery while native exit is unconfirmed.
- Retry explicit Stop and desktop lease transactions after transient contention; preserve confirmed stop intent and complete launcher cleanup when control storage remains unavailable.
- Offer a reviewed VFDB reference repair that creates an independent draft for native preparation; retain frozen runs, outputs and scientific thresholds.
- Determine database preparation support from the installed source's reviewed capability, with an actionable unavailable reason, rather than one global default commit.
- Reject the conflicting NanoPlot 1.46.2 / MultiQC 1.32 dependency repair instead of silently forcing an unsupported Kaleido downgrade. Keep complete environments and report the required separation.
- New reviewed HybAs sources expose bound Medaka model-review controls and retain their review status/reason in Methods; old frozen sources cannot silently acquire those semantics.
- Warn when the selected Kraken database exceeds physical RAM while keeping the user’s explicit swap allowance available.
- Prepare a missing NanoPlot browser only during explicit Install/Repair for a reviewed split environment. Read-only checks and ordinary runs never silently download it.
- These are software reliability changes. Existing frozen workflows are not rewritten, and no historical run or model choice gains validation by updating Bactologix.

## 0.1.0a106.dev1 — 2026-11-11 · Alpha · Pause local runs when storage is low

- Monitor required run, workspace, workflow and temporary storage, including the Windows volume behind WSL and its enabled swap location. Report unavailable required measurements explicitly.
- Warn below 20 GiB and hold or suspend owned local analysis processes at or below 10 GiB. Require fresh measurements of at least 15 GiB on every required volume and manual resume; retain Stop while paused.
- Guard prelaunch output preservation as well as native workflow execution, retain existing busy locks, and clean up owned processes after worker loss. Never automatically delete data or alter pipeline settings.
- Show affected storage, pause reason and recovery controls in run views, lists and notifications without a page fade or moving progress while paused.
- Add capacity, real-process, worker-loss and browser regressions. The sampled guard does not control external writers or standalone workflows; full WSL workload validation remains a host acceptance check.
- Synchronize bundled application citation versions with this release.

## 0.1.0a105.dev1 — 2026-11-11 · Alpha · Steady workspace and localized run progress

- Keep the workspace readable during connected background refreshes. Scope the change to the Bactologix workspace so native disconnection and error feedback remains available.
- Show activity beneath the isolate/run heading and in run lists. Use recorded tasks in the current workflow plan when available; otherwise show an indeterminate striped indicator without an estimated percentage or completion time.
- Distinguish queued, delayed, disconnected and finished states, and respect reduced-motion preferences. Preserve user controls and reading position during background updates.
- Make Stop run, log access and queue controls available beside the run heading. Queue pause lets the current job finish; stopping an attempt retains its outputs and logs, and saved-run resume remains a separate action.
- Add browser regressions for slow real refreshes, progress states and accessibility. Pipeline settings, execution and generated data are unchanged.

## 0.1.0a104.dev1 — 2026-11-11 · Alpha · Branded Windows setup executable

- Offer a single Windows setup executable with the existing installer, branding and channel-specific files embedded. Verify the embedded payload before starting setup under the current Windows user.
- Refresh setup with a clear welcome screen, named steps, honest progress, restart guidance, visible errors and log access, and completion actions. Preserve the existing WSL, Ubuntu account, environment and desktop ownership behavior.
- Build and test the native executable on Windows, bind the package to its checked source and payload, and require matching build receipts before publishing. Keep a ZIP fallback for manual setup.
- The executable is an online setup package: required Windows/Linux components and dependencies can still need downloads. Regular setup selects a verified current application release; Dev retains its exact bundled application wheel. Existing workspaces and results are retained.

## 0.1.0a103.dev1 — 2026-11-11 · Alpha · Pipeline compute defaults and archived-run recovery

- Save an independent disk-swap allowance in each pipeline's compute setup. New drafts inherit that default; per-run edits can change or disable it. Saved runs and revisions retain their own policy, and physical RAM remains separate from swap.
- Preserve swap, GPU policy and other compute settings when applying CPU/RAM power presets. Keep YAML defaults and displayed compute settings consistent, with atomic saves and existing cleanup protections.
- Add direct restoration from archived Storage entries and cleanup previews. Restoration cancels the cleanup preview, returns the run to its Activity page, and preserves every file and native lock. Archived failed-job recovery guides users to restore before checking the workflow lock.
- Cover default inheritance, per-run overrides, locked-run restoration and desktop/mobile controls with regression tests. These application changes do not alter pipeline source versions or analytical parameters.

## 0.1.0a102.dev1 — 2026-11-11 · Alpha · Preserve memory settings during workflow unlock

- Keep the saved scheduler memory budget, including an explicit disk-swap allowance, when invoking native workflow unlock. This prevents a lower workflow-profile default from rejecting maintenance before the lock can be released.
- Preserve the existing ownership checks, frozen source/configuration checks and paused queue. Unlock remains a separate maintenance operation; it does not execute analysis steps or change their settings.
- Cover the profile-default failure with native Snakemake regression tests that verify output preservation and no automatic analysis or resume.

## 0.1.0a101.dev1 — 2026-11-10 · Alpha · Explicit disk-swap scheduling

- Add a per-run disk-swap allowance separate from physical RAM. A revision preserves the original run, and physical-RAM presets and individual tool memory settings retain their existing behavior.
- Check currently available Linux/WSL swap and reported container limits before validation and execution, with system headroom and clear capacity errors. Keep the native workflow reservation guard and single concurrent Kraken job limit.
- Record the allowance and combined scheduler budget in frozen settings, launch logs and Methods. These are configured limits, not measurements of actual RAM or swap use.
- Recognize the reviewed HybAs 10.0.0a4 swap interface. Its native Auto resolver keeps physical-RAM limits separate from the additional scheduler allowance; older Dev sources require a new run with the updated pipeline for swap support.
- Keep reference databases, scientific thresholds and retained outputs unchanged. Disk paging can substantially slow execution; available capacity is not a completion guarantee.

## 0.1.0a100.dev1 — 2026-11-10 · Alpha · Native output retention and validation baseline

- Recognize the reviewed HybAs 10.0.0a3 native-retention source while preserving earlier approvals, saved runs, Methods settings and processing diagrams.
- Preserve reviewed Flye/BUSCO Python-managed analysis artifacts and logs before deletion or replacement. BUSCO per-job stdout/stderr is retained for successful and failed attempts; native compiled-program spill files and in-memory states remain outside this capture.
- Document an exact source baseline and the separate requirement to freeze actual validation-run environments, inputs and database/model identities. Software acceptance does not establish analytical validation.
- Install the updated pipeline and create a new run to use its native retention. Existing frozen workflows and previously deleted files are unchanged.

## 0.1.0a99.dev1 — 2026-11-10 · Alpha · Run-specific Methods narratives

- Lead Methods with a continuous, run-specific account of input preparation, tools, processing and outputs across HybAs, BaSIS and GeneScope. Place saved settings and reviewed source arguments beside their corresponding tool steps.
- Distinguish configured steps, controller-reported rules, native execution, skipped stages and reused results. Report recorded Racon stages separately from requested rounds; preserve incomplete and historical evidence qualifications.
- Add a Methods-only text download and include it in the reproducibility ZIP. Keep the run diagram, complete settings and detailed evidence as supporting material.
- Do not infer unrecorded tool defaults, historical versions or scientific validation. Refreshing Methods does not rerun analyses or change pipeline algorithms, thresholds or retained outputs.

## 0.1.0a98.dev1 — 2026-11-10 · Alpha · Preserve engineering research outputs

- Retain native results, intermediate files, failed products and earlier attempts across HybAs, BaSIS and GeneScope.
- Include the corrected Conda-compatible runtime guards and HybAs Snakemake version evidence, verified through native Conda controller tests.
- Use reviewed per-job archive adapters in current pipeline versions. Older frozen workflows receive verified independent output snapshots before execution; preservation failure stops launch. Registered original inputs remain references.
- Keep incomplete and temporary-marked workflow products. Preserve replaced checkpoint contents and failed staging copies.
- Add All tool outputs, analysis folders, run files, native retained histories and prior snapshots. Isolate exports include these histories. Storage removal remains an explicit reviewed action.
- Preservation cannot reconstruct previously deleted files, calculate missing stage measurements or establish scientific validation.


## 0.1.0a96.dev1 — 2026-11-10 · Alpha · Run-specific Methods and data-flow evidence

- State explicitly that the assembled scientific pipelines are experimental and have not established application-level scientific validation. Explain configured tools, their inputs, outputs and purpose; keep execution evidence separate.
- Preserve recorded Snakemake controller versions after later environment checks. Display attributable versions for failed or interrupted attempts with their actual outcome; never substitute current installed versions into historical runs.
- Capture bounded scheduler rule events during new executions and export their declared file dependencies and outcomes as a run-specific diagram. Preserve explicit partial coverage and no-op runs. Older runs receive a clearly labelled source-matched configuration diagram when supported.
- Add diagram SVG/JSON downloads, embed the figure in printable Methods HTML, and include the figure and structured graph in the reproducibility ZIP. Keep regular and Dev installations independent.

## 0.1.0a95.dev1 — 2026-11-10 · Alpha · Notifications and update availability

- Add a persistent notification center for job outcomes, identification review and available application/pipeline updates. Distinguish validation, execution and paused-for-review outcomes; keep failed-job details in the log.
- Offer opt-in desktop alerts with browser permission and an in-app fallback. Prevent repeat delivery attempts across tabs and restarts, with separate preferences and history for each workspace.
- Check update availability in the background while the application is open, with offline status, bounded requests and regular/Dev channel separation. Installation remains an explicit choice.

## 0.1.0a94.dev1 — 2026-11-10 · Alpha · Sample-aware setup review

- Add a Setup adviser in new-run Settings and Review. Check registered input availability and explain polishing routes for exact reviewed HybAs versions; show pipeline-specific annotation and evidence guidance for BaSIS and GeneScope.
- Read starting values from the selected clean source commit. Distinguish these template values from saved settings and unknown native fallbacks. Do not infer optimal polishing rounds, a Medaka model or biological suitability from input names or file size.
- Apply individual source values explicitly to the unsaved draft, with freshness checks for samples, source, settings and compute limits. Keep manual edits, saved defaults and previous runs intact.

## 0.1.0a93.dev1 — 2026-11-09 · Alpha · Open isolate analysis folders

- Point the Samples page’s Open isolate folder action at saved Bactologix analysis outputs. Open a single available output directly; offer a folder chooser for multiple linked analyses. Shared follow-up output paths appear once.
- Keep original inputs accessible through the explicitly labelled Open input folder action in isolate details. Missing analyses show an explanation and never fall back to source inputs.
- Keep existing files and run locations unchanged; regular and Dev workspaces remain independent.

## 0.1.0a92.dev1 — 2026-11-09 · Alpha · Methods across all pipelines

- Validate HybAs and BaSIS publication metadata against the selected sample and available source, configuration and input identities. Stream large BaSIS reports and preserve original completion snapshots during explicitly labelled metadata recovery.
- Keep configured settings, environment inventories, actual controller versions, reused results and incomplete native scope distinct. Report requested and effective Medaka models separately; preserve recorded versions even when a source has no reviewed prose template.
- Capture Snakemake and controller Python from future actual workflow invocations in immutable attempt records. This does not reconstruct missing historical versions or individual rule execution.
- Include database fingerprints in readable Methods exports and isolate packages. Add reviewed defaults for current regular sources and a saved-settings-only template for experimental HybAs 10.
- Clarify the existing per-run output layout. No scientific pipeline algorithm, analysis setting or result location changes.


## 0.1.0a91.dev1 — 2026-11-09 · Alpha · GeneScope Methods recovery

- Stream and hash complete GeneScope results while retaining only publication metadata, removing the former 8 MB Methods limit for these outputs. Reject malformed, changing, linked and identity-conflicting evidence; keep missing results distinct from read failures and sample mismatches.
- Recover metadata from surviving outputs for historical GeneScope completion snapshots affected by that limit. Preserve original snapshots and distinguish output matched to a recorded successful attempt from retrospectively read metadata with unverified attribution.
- Add Methods templates for the reviewed GeneScope a13/a14/a16 source commits, including the configured optional reference-search scope. Report runtime versions from output evidence; do not infer missing Snakemake versions or executed steps.
- Refresh Methods on an existing completed run to obtain the corrected export. No analysis rerun or pipeline algorithm change is required for metadata recovery when its output is still available.


## 0.1.0a90.dev1 — 2026-11-09 · Alpha · Isolate export and history

- Add sample location and linked-analysis dossiers, including archived analyses and explicit downstream handoffs.
- Copy an isolate's available inputs, outputs, reports, logs, frozen settings and relevant records to a new folder; preview scope and verify destination contents with SHA256.
- Preserve original files, deduplicate repeated staged input links, retain failed-copy receipts and distinguish local verification from SharePoint cloud synchronization.
- Export the recorded sample-history graph as SVG, PDF, JSON and HTML, with explicit planned, observed and unknown evidence.
- Retain completion evidence per execution attempt and keep legacy evidence gaps visible.
- Keep scientific pipeline algorithms and settings unchanged; sample-specific settings advice is not part of this release.

## 0.1.0a89.dev1 — 2026-11-09 · Ubuntu account readiness

- Carry the regular installer's account readiness fix into the independent Dev installer.
- Skip an unnecessary account terminal for a working non-root user; recheck readiness after the window closes, including interruption exits.
- Preserve root-only and startup-failure checks, continuation, and separate Dev installation paths.

## 0.1.0a88.dev1 — 2026-11-09 · Experimental development · Beta interface preparation

- Apply the approved teal workspace design with readable typography, stronger status contrast, responsive controls, clear workspace identity and a visible release-channel badge.
- Simplify navigation into Home, Samples, Runs, Results, Comparisons and three management areas; keep global Activity and existing deep links accessible.
- Start new runs with Purpose → Inputs → Settings → Review, keep advanced configuration available, and explain tab-only editor recovery accurately.
- Keep sample deselection separate from workspace unregistration; give the next eligible run action priority while retaining secondary controls.
- Confirm removal from the sample list and close the confirmation after a successful response; original files remain on disk.
- Retry a cancelled Windows browser-close request within a bounded window, using only the original session endpoint.
- Present execution and evidence coverage together, lead results with reports, and group technical exports and attempt history into expandable sections.
- Put measured storage capacity first, add category/search/sort controls and visible-item selection, preserve exact deletion previews and receipts, and route interrupted cleanup to its own recovery record.
- Preserve pipeline algorithms, scientific defaults, installation consent and independent regular/Dev workspaces. This remains an alpha release preparing for beta testing.


This is the independent Dev application; development-only workflows and experimental HybAs 10 controls are retained.

## 0.1.0a87.dev1 — 2026-11-09 · Experimental development · Storage management

- Add Storage cleanup controls for saved run results, sample registrations, explicitly selected known input files, and unused managed pipeline sources and environments.
- Preview exact removal paths and measured file sizes, show dependency blocks, and require transfer/discard acknowledgment plus typed confirmation before queuing permanent deletion.
- Recheck ownership and references before removal; protect active work, retained runs, shared resources, external environments and source files reached through links.
- Keep cleanup receipts and expose incomplete cleanup for review and retry. Removing a registration or archiving a run remains distinct from freeing file space.
- Retain explicit read-only storage measurement and report file-byte estimates separately from actual filesystem availability.

This adds the shared storage controls to the independent Dev application. HybAs 10 remains experimental; pipeline algorithms and the Dev update channel are unchanged.

## 0.1.0a86.dev7 — 2026-11-09 · Independent Dev release delivery

Publish checked Dev builds from the development branch with separate Dev release tags, download asset names and the bundled Dev installer. Older regular updaters and installers cannot select these Dev downloads. Dev updates restore the canonical wheel filename locally and retain checksum and package-identity checks.

Includes the evidence-integrity corrections, the reviewed HybAs 10 snapshot, and the shared BaSIS 0.4.0a6 and GeneScope 0.1.0a16 fixes. This remains an experimental HybAs 10 development installation; the near-beta HybAs 9 line is maintained separately. No analytical validation or beta promotion is claimed.

Older Dev builds that cannot discover the new release format need the new Dev setup bundle once. Windows setup updates the separate application environment and preserves its Dev workspace. For Linux/WSL, run the bundled installer with `--dev --install-conda --upgrade-app`.

## 0.1.0a86.dev6 — Pre-beta evidence integrity fixes

Bind refreshed evidence to sample identity and recorded execution observations; reject conflicting available provenance. Preserve failed/cancelled analysis status, evidence attribution, assessment coverage and report rendering status separately. Legacy evidence and absent native versions remain explicitly unverified.

New drafts record streaming input SHA-256 fingerprints, rechecked before launch/reuse. Quick readiness checks stay lightweight and disclose their scope. Methods exports retain recorded identity without claiming a new verification.

Includes corrected development pipeline snapshots after their exact-commit checks. See [fix status and remaining qualification](docs/PREBETA_FIXES.md). This development update does not promote a beta or establish analytical accuracy.

## 0.1.0a86.dev3 — AWARE reporting and testing package (unreleased)

- Export evidence-verified, stage-specific Methods for identification and AWARE completion, including optional preservation/statistics and derived-input provenance.
- Show parent sample and child IDs alongside actual retained routes in the output picker.
- Build paired development source archives and an app wheel from immutable commits, with checksums and an explicit test matrix. Managed execution remains subject to exact-commit prerelease review.

## 0.1.0a86.dev2 — Unified AWARE outputs (unreleased)

- Add one AWARE configuration group for the run endpoint, optional read preservation, statistical evidence and explicit reclassification of derived inputs.
- Distinguish AWARE completion from assembly completion. Continue the same frozen run using a checksummed AWARE receipt and a fresh native dry-run/environment check.
- Inspect and select primary/provisional species groups, or import a portable AWARE bundle from another folder. Keep actual library types, read groups, pairing and PacBio chemistry; derive the child input mode from retained data.
- Verify bundle content before registration and derived inputs before execution. Prevent repeated filtering by default, retain parent provenance, and keep ambiguous/unclassified groups available for inspection/export.
- Preserve all a85 branding, citation, workspace and navigation changes. Development integration only; no stable release activation.

## 0.1.0a86.dev1 — HybAs 10 integration (unreleased)

- Integrate the v10 manifest/Auto controls with the current app, including identification review and recent installer/recovery updates.
- Preserve boolean pause controls alongside Auto module settings and show PacBio evidence and filtering actions explicitly.
- Preserve the a85 GenoMix Human Link branding, navigation order, visible citation downloads and personalized workspace labels.
- Keep exact-commit compatibility gating; no new pipeline release is activated.

## 0.1.0a85 — Workspace branding and citations

- Show Powered by GenoMix Human Link below the Bactologix brand.
- Move Comparisons after Results & reports.
- Add a visible Citations button and a GeneScope (formerly MICP Scope) software citation.
- Name the workspace after the local app account, with a generic fallback when unavailable.
- Synchronize Bactologix citation downloads with this application version.

## 0.1.0a84 — Alpha · HybAs identification review

- Add optional HybAs identification review, with deferred target selection.
- Show a persistent Awaiting researcher review state, searchable reported TaxIDs and per-platform filtering previews.
- Save choices without launching work; finalize a checksummed decision and continue the same saved run.
- Revalidate the continuation and its environments while preserving frozen YAML, existing outputs and phase-specific computational records.

## 0.1.0a83 — Fresh Windows prerequisites and restart handling

- Check and enable both required Windows features before a new Ubuntu installation, even when wsl.exe exists and distribution listing succeeds.
- Pause for a restart after feature changes or pending servicing, and prevent continuation on the same Windows boot.
- Preserve Ubuntu installation diagnostics in the error dialog and capture a WSL probe when the first-launch window fails.
- Verify Ubuntu can execute a command before proceeding with application installation. Existing distributions are preserved.
- Download and extract the new Windows ZIP to replace an older failed installer; an application-only update does not replace that ZIP.

## 0.1.0a82 — First-time Windows and Ubuntu setup

- Treat an unavailable WSL command or first-list failure with no registered distributions as a first-install path. Preserve errors when existing registrations or unreadable registration data are present.
- Separate elevated Windows-component setup from Ubuntu registration under the original Windows account.
- Check installation exit codes, retain Windows diagnostics, and create a Continue Bactologix Setup shortcut before reboot or initialization steps. Never restart Windows automatically.
- Guide Ubuntu user initialization and verify registration before proceeding to Conda/application setup.
- Add Windows CI fixtures for virgin PCs, failed detection, consent, reboot, current-user installation and existing Ubuntu reuse. Physical fresh-PC validation remains necessary.

## 0.1.0a81 — Branded HybAs reports

- Discover the branded HybAs AWARE report before detailed tool reports.
- Regenerate HybAs reports from a versioned evidence bundle or a legacy run summary, preserving original outputs and showing missing legacy detail explicitly.

## 0.1.0a80 — Regenerate reports from saved evidence

- Add Regenerate report to run results for GeneScope and BaSIS, using the selected ready installed renderer.
- Preview saved-data availability, analysis and renderer versions, and known missing inputs before queuing a report-only job. HybAs/MultiQC refresh is explicitly unsupported for now.
- Save each edition separately with the original evidence snapshot, source and renderer hashes, and provenance displayed in the HTML. Preserve original reports, run settings and analysis outputs.
- Reject stale previews, shared follow-up evidence owned by another run, unsupported schemas and unsafe file reads. No database search, native analysis, tree construction or environment installation is launched.

## 0.1.0a79 — Restore separate application and pipeline updates

- Restore Update Bactologix to application-only release selection and installation.
- Remove the global update button and reject new global-update requests from older browser tabs.
- Keep individual pipeline updates in Install & update. Preserve compute defaults, database selection, maintenance fixes, and restart recovery for previous update jobs.

## 0.1.0a78 — Isolate environment workspaces during coordinated updates

- Give every environment-maintenance invocation a unique retained subfolder beneath its update job, avoiding FileExistsError across pipelines and repeated first-install checks.
- Preserve earlier maintenance files and shared environment caches. Log each invocation’s workspace for troubleshooting.
- Add regression coverage for repeated environment deployment and three pipelines sharing one coordinated update job.

## 0.1.0a77 — Pipeline-only update completion

- Start restart monitoring only when a coordinated update actually replaces the application package; pipeline-only updates finish without a false restart timeout.
- Include coordinated updates, the GeneScope database picker, and per-pipeline Low/Moderate/Full power and custom compute defaults.

## 0.1.0a76 — Compute preset feedback and update restart continuity

- Refresh editable CPU/RAM fields after saving a preset and preserve unfinished configuration edits.
- Keep browser restart monitoring active after a verified application update when a pipeline reports partial failure.
- Include the GeneScope database selector and per-pipeline compute defaults introduced in 0.1.0a75.

## 0.1.0a75 — Database selection and per-pipeline compute defaults

- Replace the raw reference_database YAML box with a named database selector in new drafts, revised drafts and saved defaults.
- List completed builds and registered/discovered packages with application name, version, description and path; show unavailable packages explicitly and preserve an existing custom path.
- Provide an explicit descriptor-only choice, refresh control and empty-state guidance. Verify full database checksums when creating the draft.
- Expose Low, Moderate and Full power presets and custom CPU/RAM defaults directly on each pipeline Configuration page, with CPU-only/native GPU policy frozen into new runs. GeneScope explicitly remains CPU-only.
- Keep reviewed newer HybAs AWARE snapshots ahead of historical release tags during coordinated updates.

## 0.1.0a74 — Coordinated application and pipeline updates

- Make Update Bactologix offer Update everything as its primary action: application, HybAs AWARE, BaSIS AWARE and GeneScope, including missing installations and changed environments.
- Resolve published releases using fresh application adapters under the existing exclusive update locks. Report incompatible newest releases explicitly; never install moving branches automatically.
- Preserve previous pipeline sources, active versions on failed setup, saved runs, outputs and databases. Show per-component results and permit pipeline retries when the app is already current.
- Retain application-only version selection under Advanced; restart a verified application even when a pipeline update reports partial failure.

## 0.1.0a73 — GeneScope genome explorer and report sidebar

- Recommend GeneScope 0.1.0a13 through normal pipeline updates while preserving earlier run snapshots.
- Add an offline genome explorer with contig and interval selection, exact gene lookup, CDS strand arrows and links to protein evidence.
- Display supplied GFF3 operon annotations separately from gene neighborhoods; this release does not predict operons.
- Add collapsible annotation-group counts, a protein descriptor scatter plot and responsive report navigation.

## 0.1.0a72 — Tree controls and application report coverage

- Expose exploratory phylogeny, automatic routing, reference-panel placement and candidate limits in the DeepSafe settings tab.
- Integrate BaSIS AWARE 0.4.0a5 with producer-recorded placement checksums and inline verified tree previews; preserve earlier run sources.
- Recommend GeneScope 0.1.0a11 with explicit descriptor-only status, assessment coverage and application-database selection guidance.
- Extend follow-up compatibility for the previous BaSIS AWARE release without changing frozen configurations.

## 0.1.0a70 — Protected PAM helper lock recovery

- Recognize inaccessible systemd PAM helpers only after verifying the user-manager parent, trusted OS executable, user identities and manager control groups.
- Retain active-workflow, private-directory, queue, worker-lease and execution-time checks; never terminate helpers or remove analysis outputs.
- Show verified helper exclusions in lock review and maintenance logs, and identify the inaccessible process field when verification fails.
- Add regression, native Snakemake unlock and browser coverage for protected helpers and unverified lookalikes.

## 0.1.0a69 — GeneScope repository rename compatibility

- Use crackberryq/Bactomics_GeneScope for new installations, release discovery, source links and CI checkouts; recommend genescope-v0.1.0a10.
- Normalize cached release URLs without rewriting saved catalogues or frozen run records.
- Accept the explicitly known old repository name in historical release approvals. Allow repository-name-only refreshes while retaining immutable checksum and contract checks.
- Update setup and migration documentation; retain existing pipeline IDs, workflow aliases, databases and historical releases.

## 0.1.0a68 — GeneScope and application databases

- Rename the displayed pipeline to GeneScope and integrate the tested genescope-v0.1.0a9 release.
- Derive database labels, descriptions, versions and build locations from user-supplied application metadata. Bundle MICP as the initial editable application specification.
- Support schema 2.0 alongside existing schema 1.0 packages; require the new engine for new-format packages.
- Preserve existing installation IDs, selected databases, frozen runs and historical filesystem paths. New reports receive application-specific interpretation from the selected package.

## 0.1.0a67 — HybAs handoff and MICP reference searches

- Add Create MICP Scope draft to completed HybAs runs, carrying Prokka proteins, GFF coordinates and the final assembly into independent analysis outputs.
- Pin source run/commit, source file hashes and the selected reference database identity; reject changed inputs or databases before execution.
- Integrate MICP Scope 0.1.0a8 with its dedicated DIAMOND search environment, candidate scores, ambiguity and collapsible literature evidence.
- Preserve existing frozen runs and completed database packages. Select a completed database in MICP Scope resources before creating a handoff draft.

## 0.1.0a66 — Ready-to-build MICP literature starter

- Automatically load the reference specification bundled with MICP Scope 0.1.0a7, with 164 reviewed protein sequences and 207 literature-table entries from the processes and regulation reviews.
- Resolve bundled FASTA locations from the installed pipeline, so users can build as supplied without downloading or choosing a separate input file.
- Add a collapsible specification editor and Restore bundled starter. Preserve customized input across refreshes; snapshot edits for each build without changing shipped files.
- Display reference coverage and retain regulatory observations as evidence where absolute coordinates are unresolved.

## 0.1.0a65 — MICP Scope Database Builder

- Add Database Builder to MICP Scope guided setup and Databases & models, with YAML/JSON input, validation, resource limits, build logs and completed database selection.
- Run MICP Scope's native DatabaseBuilder.smk through the managed worker. Snapshot supplied inputs and workflow, build a DIAMOND index, and verify the package before registering it.
- Prepare the dedicated builder environment during pipeline setup and pin MICP Scope micpscope-v0.1.0a6.
- Preserve reference evidence and supplied regulatory coordinates. This release builds reference databases; MICP report searches against them are not yet implemented.

## 0.1.0a64 — Scope protected-process unlock checks

- Read real/effective/saved process UIDs before inspecting protected process details.
- Protected foreign services no longer block private user-owned workflow directories merely because their command line is unreadable.
- Keep blocking unknown UIDs, uninspectable same-user/mixed-UID processes, known Snakemake processes and uncertain shared/ACL-enabled directories. Worker and inherited-child lock checks remain unchanged.

## 0.1.0a63 — Guarded workflow unlock

- Recognize native workflow lock errors and expose Check workflow lock / Unlock workflow inside run activity and job logs.
- Block unlock while workers, surviving children, other queued work or external Snakemake processes are present; block when process ownership cannot be inspected.
- Recheck the reviewed run and lock at execution. Use only the recorded runner's native --unlock operation, retaining an audited maintenance job.
- Leave the queue paused and preserve run configuration, source, outputs and prior execution status. Resume remains explicit.

## 0.1.0a62 — Recover jobs after workstation restarts

- Workspace refresh and Stop now reconcile abandoned running attempts under the existing worker OS lock, including protection for surviving child processes.
- Mark abandoned attempts interrupted and pause the queue for review without starting jobs, removing scheduler locks or changing outputs, configuration, source or telemetry.
- Keep stop-request history while removing the misleading pending-stop label from finished attempts.

# Changelog

## Bactologix 0.1.0a55 — Alpha (unreleased)

- Import reviewed HybAs input manifests with platform, chemistry, library preparation, orientation and read-group identity. Check file availability and reject changes between preview and registration.
- Freeze the selected sample's manifest in each run; retain original declarations and input size/mtime identity. Verify frozen bytes and inputs before resume. Do not modify source reads or existing runs.
- Require a reviewed `hybas-v2` exact-commit contract for manifest inputs and Auto settings. Old application adapters reject this schema. New v2 workspaces default supported controls to Auto; saved explicit defaults remain unchanged.
- Discover pinned Flye, SPAdes and NxTrim environments for setup and show the integrated HybAs research report in results. Controller requirements remain derived from the approved source.
- Add a separate Snakemake 9.27.1 native DAG check for frozen HiFi, CLR/Illumina and ONT/Illumina inputs. No new HybAs release is activated by this application change.

## 0.1.0a61 — Keep saved-run editing on the requested run

- Fix Edit settings unexpectedly resuming an unrelated unfinished draft, such as MICP Scope when a saved BaSIS run was selected. Show a choice naming the requested run and unfinished pipeline before switching editors.
- Preserve unfinished edits when cancelling or explicitly resuming them. Discard only with the named action to open the requested run. Reopening the same revision resumes its unsaved settings directly; different runs and revision/variant modes remain distinct.
- Name the pipeline in the unfinished-draft banner. Add real browser checks for current/recovered tabs, cross-pipeline drafts, different saved runs, retained edits, mobile layout and unchanged original run records/files.

## 0.1.0a60 — Put the recommended pipeline release first

- Show the recommended compatible release at the top of the pipeline version picker, followed by other releases and legacy snapshots. Mark the installed source separately and remove the misleading recommendation text from legacy snapshot names.
- After a successful catalogue refresh, update the automatic default selection to the newly recommended release. Preserve explicit user choices, failed-refresh selections and release/source filters. Refreshing does not install a pipeline or change any saved run.
- Add browser regression coverage for the stale-catalogue refresh, manual legacy selection, unavailable releases, stable-only filtering and the exact selected installation request.

## 0.1.0a59 — Reviewed BaSIS follow-up versions

- Fix stale follow-up reuse across separate drafts: share Snakemake provenance for their shared outputs, bootstrap missing capture metadata once, and preserve normal changed-request and unchanged-resume decisions.

- Register BaSIS v0.4.0a4 after cross-version adapter checks. Refresh the BaSIS catalogue to select it for new runs or reviewed follow-up from v0.4.0a2 screening.

- Select a compatible installed workflow for follow-up while retaining the original screening source and evidence. Record both commits, workflow checksums, scope and reviewed compatibility contract. Validate source, input and transition integrity before execution or resume.
- Expose AMRFinder reported review cues as an explicit scope with a default ceiling of five unique candidates per isolate. Clarify that AWARE presets do not change native AMRFinder thresholds. Unassessed and deferred evidence retains review obligations.
- Extend release contracts with tested follow-up entry points, parent versions and scopes so future compatible releases can be registered without another hard-coded client allowlist. Existing runs remain frozen.
- Add source-transition, unchanged-screening, native workflow/report and browser coverage. Real AFB01/isolate1 follow-up and scientific validation remain beta acceptance work.

## 0.1.0a58 — Tolerate desktop control-file contention

- Retry brief Windows sharing/access conflicts when atomically replacing desktop control files. Use unique temporary names, preserve the last complete JSON on failure, clean temporary files and include the path/Windows error in persistent failures.
- Read control files with delete sharing so the Windows supervisor does not block WSL status-file replacement.
- Require ten seconds of sustained browser absence before requesting session shutdown; a single missed or empty browser response no longer closes the session. Heartbeats continue during this grace period.
- Add Windows tests with real conflicting file handles, bounded failure/preservation checks and transient browser-response recovery. Physical maximize/minimize interaction and full WSL workstation acceptance remain outstanding. No user analyses are run.

## 0.1.0a57 — Pass WSL options correctly

- Leave simple command-line options and distribution names unquoted. WSL can treat a quoted `--list` as a Linux command, causing `/bin/bash: --list: command not found` despite Ubuntu being installed. Keep escaping for spaces, quotes and other complex values.
- Apply the fix to discovery, prerequisite checks, path conversion, setup and desktop startup through their shared process launcher.
- Add native Windows `wsl.exe --help` coverage, exact WSL option routing assertions and expanded argument round-trip tests. Physical Windows/Ubuntu installation and native pipeline acceptance remain workstation checks.

## 0.1.0a56 — Recognize existing Ubuntu installations

- Decode WSL distribution listings as UTF-8 or UTF-16, with or without a byte-order mark, instead of assuming one Windows output format. Preserve versioned Ubuntu names.
- Stop with actionable diagnostics when WSL discovery fails; never interpret a failed command as proof that Ubuntu is absent.
- Add Windows subprocess encoding fixtures and regression coverage for discovery failures. Existing environments and analyses remain unchanged. Physical workstation acceptance remains required.

## 0.1.0a54 — Windows desktop setup and owned-session shutdown

- Add a downloadable Windows setup bundle with visible stage progress, setup logs, prerequisite guidance and a branded desktop shortcut. Reuse the existing Linux installer and Conda environment rather than introducing a separate installation layout.
- Launch WSL invisibly through the shortcut and open a dedicated Edge/Chrome profile. Closing its last window requests shutdown, asks before stopping active jobs, and waits visibly for cleanup. App updates finish safely before exit.
- Tag jobs by desktop session, gate submissions while closing, and reuse native cancellation. Lost supervisor/launcher leases cancel owned work. Independent Ubuntu work and other sessions remain untouched; no WSL distribution shutdown is used.
- Share the b-dot logo across the application, favicon, installer and shortcut. Preserve the traditional terminal launcher and its documented lifetime.
- Add Windows PowerShell/argument/shortcut/rendering/browser-isolation CI, Linux owned-process shutdown tests and deterministic release-bundle checks. Physical Windows/WSL first-install, reboot/UAC, browser policies and native-analysis interruption/resume remain workstation acceptance checks. No user sample analyses are run.

## 0.1.0a53 — DeepSafe follow-up from completed variants

- Fix reviewed follow-up requests created from completed BaSIS result variants. Verify the parent variant's content before creating the request, then use `Followup.smk` with the follow-up's own saved-evidence fingerprints. Screening variant manifests and restore commands remain with the parent.
- Preserve parent results, configuration and provenance. Existing ordinary screening runs retain their follow-up route; previously broken follow-up drafts can be replaced by a new reviewed request from the completed parent.
- Cover native-cache and completed-result variants, unchanged parent files, changed input content and changed screening evidence with software regression tests. Native DeepSafe execution on a workstation remains a separate acceptance check.

## 0.1.0a52 — preserve completed PathogenFinder2 results in variants

- Reuse completed PathogenFinder2 result bundles from the reviewed BaSIS v0.4.0a2 release when recorded inputs, settings, artifacts, resources and environment provenance still agree. Rebind copied artifact paths to the child; retain original evidence and checksums.
- Keep changed or unverified results out of reuse and explain why. Unticking the module excludes it; original runs remain unchanged. DeepSafe reuse remains outside the reviewed interfaces.
- Fix native BaSIS cache imports to locate the nested workflow libraries in actual managed run folders. Regression fixtures now reproduce that layout.
- Test opaque artifact restoration without invoking original stages, changed-input/resource rejection, repeated branching, the native normalization interface and the real BaSIS DAG. Native scientific-tool and physical Windows/WSL acceptance remain outstanding; no user analyses are run.

## 0.1.0a51 — isolated result variants

- Add Create variant for completed managed HybAs, BaSIS and MICP Scope runs, preserving the parent and recording inherited results separately from new execution.
- Reuse verified intermediate checkpoints on reviewed pipeline commits. HybAs Racon 1→2 retains eligible upstream results and computes the added round and affected downstream work. Changed dependencies require recomputation.
- Import selected BaSIS native result-cache candidates with full native identity validation. Unticked modules are excluded; PathogenFinder2 and DeepSafe outputs without native cache support still recompute.
- Verify copied artifacts, retain immutable provenance, protect parent runs during snapshots, and roll back failed variant creation.
- Validation passed on Python 3.11 and 3.12 (623 tests each), Chromium (18 tests), and sample-free environment deployment (2 tests). Synthetic workflows verify incremental reuse; native scientific-tool and physical Windows/WSL acceptance remain outstanding. No existing user sample analyses were launched.

## 0.1.0a50 — compact MICP Scope reports

- Recommend `micpscope-v0.1.0a5`: collapsible categories, filtered exports, composition and recorded genomic/protein context.
- Automatically stage optional sample GFF3 and InterProScan TSV inputs and track their identity with the frozen run.
- Preserve older supported sources and the shared pipeline flow.

## 0.1.0a49 — named MICP Scope release and categorized reports

- Recommend `micpscope-v0.1.0a4` with a cited JSON catalog and categorized gene/function reports.
- Keep previous compatible snapshots, preserve the reviewed-release contract system, and label development sources explicitly.


## 0.1.0a48 — reviewed releases and consistent pipeline flow

- Order all shared pipeline controls as HybAs AWARE, BaSIS AWARE, then MICP Scope. Keep the database heading, tabs and resource-card layout for pipelines without external databases.
- Refresh a versioned, maintainer-reviewed release contract registry alongside GitHub releases. Compatible tested releases can be approved without changing the application package; unreviewed commits stay source-only.
- Validate adapter interface, configuration schema, entry points, exact commit, pinned runner and source checksums. Persist immutable approvals for older runs and retain dated cached catalogues when refresh fails. Add stable/prerelease filters and installed/latest/recommended version information.
- Bring validation notes up to date for a44–a47 and document the new registry and workstation limits.

## 0.1.0a47 — MICP Scope display name

- Display **MICP Scope** consistently in pipeline selectors, setup, input guidance, reports and documentation.
- Pin the matching report-name update while retaining support for existing Snakemake MICPscope runs. Repository names, workflow filenames and commands remain unchanged.

## 0.1.0a46 — retain installation history after updates

- Includes MICPscope integration and first-time setup from a45.
- Keep completed updates classified as existing installations when older source versions have been removed.
- Distinguish incomplete updates from incomplete first installations in setup status.

## 0.1.0a45 — MICPscope and first-time setup

- Add the native Snakemake MICPscope pipeline to setup, run drafts, configuration and reports.
- Detect first-time installations across all three pipelines and prepare tool environments after runner setup.
- Persist incomplete first setup for retries; retain existing environments, databases and outputs.


## 0.1.0a44 — BaSIS readable-report release

- Support BaSIS AWARE v0.4.0a2 at its exact release commit, including the readable screening report and ISEScan zero-result parser fix. New runs generate the report automatically.
- Update the recommended installation, bundled source metadata and adapter CI to the released commit. Earlier BaSIS installations and existing run bindings remain supported.
- Retain Methods defaults for v0.4.0a1 through an explicit equivalence entry; the relevant analysis defaults are unchanged. Follow-up remains available for both reviewed releases.
- Update Bactologix first, restart it, then refresh the BaSIS catalogue under Install & update and install/select v0.4.0a2. Complete its existing setup/check flow and create a new test draft; earlier drafts stay bound to their recorded version.

## 0.1.0a43 — report viewer space and folder access

- Fill the report dialog with the report, removing the fixed-height blank area and redundant helper text.
- Add Open report folder and replace the embedded BaSIS metadata/files.html Run files shortcut without rewriting saved HTML.
- Request Windows Explorer under WSL or the host desktop file manager using the recorded report location.

## 0.1.0a42 — saved report navigation

- Keep report section links inside the embedded report instead of navigating to an empty application page. Open enclosing details when jumping to a section.
- Allow native report printing and Save PDF while retaining origin isolation. Existing saved HTML files are unchanged.
- Add a Chromium regression for Run files, Screening calls, Cite BaSIS and native printing.

## 0.1.0a41 — installer preflight and lock fixes

- Fail read-only preflight on insufficient disk even when Conda is present.
- Release the setup lock before launching Bactologix, including reused installations.
- Expand installer coverage to 16 tests; physical Windows/WSL acceptance remains outstanding.

## 0.1.0a40 — beginner installation

- Add Windows/WSL/Ubuntu preparation instructions and a copy-paste installer. Discover Conda, optionally install verified Miniforge, and create bactomics or reuse legacy bactomix.
- Verify release downloads, preserve existing application installations and analysis data, and launch the existing guided setup. Include local preflight, installation lock and setup log.
- Clean-machine Windows/WSL and native Miniforge installation remain user acceptance checks. Interrupted downloads restart from scratch; incomplete Conda locations require inspection.

## 0.1.0a39 — aligned statuses and default app mode

- Align job statuses in a consistent column regardless of action count.
- Launch in app mode by default; provide `--browser` for explicit regular-browser launch.
- Add Workspace tools → Restart as browser, opening the current server address without stopping jobs. The existing app window can then be closed.
- Close workspace tools when clicking elsewhere in the interface.
- Exclude hidden and disabled controls from dialog keyboard focus cycling.

## 0.1.0a38 — dialog keyboard navigation

- Restore keyboard focus after closing dialogs, including the workspace tools menu and mobile navigation. If the original control is no longer available, focus the workspace.
- Preserve the original return destination across nested folder dialogs.

## 0.1.0a37 — interface cleanup and optional app window

- Align shared cards, forms, tabs, action rows and dialogs; fix phone-width overflow across all five Install & update views. Simplify the header and group workspace tools.
- Add a labeled mobile navigation drawer with keyboard focus handling. Keep saved-run result/activity tabs prominent and group configuration and maintenance controls. Collapse lengthy supporting explanations while retaining status and primary actions.
- Add `bactologix --app-window` for installed Chromium-family browsers, including Windows/WSL detection and ordinary-browser fallback after the server is ready. Keep normal launch behavior as the default.

## 0.1.0a36 — reviewed sample-table import

- Preview CSV/TSV sample tables with resolved folders, effective read modes, row-level errors, paging and a problems-only filter. Bound input to 500 rows / 2 MB and reject malformed tables, duplicate/unknown columns and case-insensitive ID conflicts.
- Require a matching error-free review before importing through the UI. Recheck table text, resolved folders and registrations at commit; invalidate stale previews and register the entire table atomically.
- Check duplicate IDs inside the same SQLite write transaction for both bulk and single-sample registration, preventing concurrent case-only collisions. Preserve existing registrations and original files.
- No input-content scan, run creation, workflow launch or scientific setting changes.

## 0.1.0a35 — full saved configuration comparison

- Compare 2–4 saved runs against an explicit reference using stored YAML values and recorded provenance. Preserve custom keys, separate literal dotted keys, and distinguish missing/null/empty values, scalar types and list ordering without importing runtime defaults.
- Add differences-only, setting-path and section filters, 50-row pages, exact-YAML/typed-value hashes and explicit long-cell shortening. Hide stale tables after selection/reference changes.
- Refresh and export all comparison rows as JSON, including full values hidden by filters. Bound comparison size/depth; report missing or invalid saved configurations instead of inventing values.
- Keep saved records, pipeline execution, environments and scientific settings unchanged. Cross-pipeline keys are not assumed semantically equivalent.

## 0.1.0a34 — searchable job history

- Separate always-visible active jobs and queue controls from past attempts. Add job/run/sample/action search, status/pipeline/type filters, submission ordering and 25-attempt pages, including archived-run history.
- Link successful and unsuccessful attempts to their saved runs; retain missing-run IDs and distinguish app/unassigned jobs. Preserve filters across navigation and refreshed snapshots.
- Download all matching pages as an explicit JSON snapshot containing selected job metadata only. Exclude logs, full payloads and configurations; preserve missing timestamps and stored jobs.
- Keep worker execution, queue order, saved settings, environments and scientific processing unchanged.

## 0.1.0a33 — version compatibility overview

- Add Install & update → Compatibility with app/runtime versions, exact supported commits, dated catalogue origin and installed runner records. Familiar branch/release names never grant support to an unreviewed commit.
- Distinguish active versions for new drafts from each saved run’s recorded installation. Flag missing/mismatched bindings, missing setup and validation tied to a different runner path; retain earlier supported and archived runs.
- Keep recorded requirements/check dates, latest check-job status and execution outcomes separate from fresh verification. Add search, pipeline/review/archive filters, existing setup/run navigation and a persistent tab route.
- Export the same refreshed overview as JSON. No automatic network lookup, environment probe, job submission, run migration or active-version change.

## 0.1.0a32 — storage overview

- Add explicit Storage measurements across runs, environments/runners, databases/models, retained repair folders, sources and logs. Show registered paths/references, category filters, review navigation, saved timestamps and JSON downloads.
- Keep external registered locations opt-in. Flag changed registrations, active work, missing/unavailable paths, scan limits and partial accounting; no implicit scans or cleanup.
- Count regular-file logical bytes and allocated blocks separately, deduplicating overlapping roots and hard links. Show filesystem capacity once per device, without claiming reclaimable bytes or exclusive ownership.
- Bound metadata traversal, refuse linked roots/parents, skip links/special files and unregistered cross-device entries. Preserve original data, environments, run settings and repair backups.

## 0.1.0a31 — results and download centre

- Add searchable per-run results navigation with pipeline and archived-run filters. Bring native reports, frozen YAML, a JSON results manifest, Methods, logs and resource records together on the saved-run Results tab.
- Separate the latest execution from validation/environment attempts. Keep failed/cancelled/interrupted status, unavailable files and missing resource records explicit; report presence never proves complete scope.
- Record best-effort before/after report-file metadata for new execution attempts. Show matching attempt observations and changed/unchanged metadata without asserting a producing process or reconstructing historical report copies. Preserve shared follow-up ownership.
- Recheck bounded downloads, refusing linked/non-regular files. Keep original outputs, frozen settings, existing records and scientific execution unchanged.

## 0.1.0a30 — persistent queue controls

- Hold/release and reorder waiting jobs in Jobs & progress. Held jobs remain queued, retaining duplicate-run, installation and update protections; existing queues retain FIFO order.
- Pause the queue after the current job, or while idle, and explicitly resume eligible work. Persist holds, order and pause across restarts; reject stale browser changes transactionally.
- After acquiring the worker lock, mark abandoned running jobs interrupted and pause for review. Never automatically retry interrupted attempts or overlap surviving child processes.
- Keep cancellation available, block queue changes during application updates, and require an unpaused empty queue before updating. Preserve job payloads, frozen settings and outputs.

## 0.1.0a29 — guided recovery and workstation checks

- Add an evidence-backed **Why did this fail?** panel with a reported failed step, bounded error excerpt, possible cause and targeted review navigation. Recognize storage/quota, permissions, interrupted jobs and plotting dependency failures alongside existing guidance; unknown causes remain explicit. No automatic repair, retry or scheduler-lock removal.
- Add explicit **Install & update → Workstation check** jobs for workspace file access, durable worker execution, child-process logging, controlled cancellation and an optional existing-runner software workflow. Preserve frozen runner selection, use bounded probe timeouts and install no software or databases.
- Retain dated per-attempt results and partial evidence, with an HTML viewer and JSON download. Keep artifact delivery separate from user-confirmed browser/report/download observations. Preserve previous records and all sample/run settings and outputs.
- Add software and real-browser acceptance coverage. GPU computation, Windows browser launching and physical-workstation reboot recovery remain unverified until checked on target machines.

## 0.1.0a28 — reviewed local support snapshots

- Add **Get support** in the sidebar, footer and job logs: choose a job, optionally include its log excerpt, generate an editable preview, confirm review, then download text or ZIP. Edits clear review confirmation and changed choices require a matching preview.
- Export allowlisted application versions, cached capacity, recorded setup/environment checks and selected-job provenance. Keep a saved run's exact source commit separate from the active installation; do not run new probes or include full configurations, input files, sample lists or environment-variable dumps.
- Keep logs off by default. Bound selected-log reads, reject symbolic links and special files, omit clipped/oversized lines, and conservatively redact common credentials, paths, commands and identifiers. Explicitly require user review because redaction cannot guarantee anonymity.
- Download exactly the reviewed text. ZIP contains that same text, a checksum and a static notice; no fresh/hidden diagnostics, automatic upload, external posting or persistent workspace export. Support remains available during app updates.

## 0.1.0a27 — live job progress and resource-use records

- Show elapsed time, sampled CPU, peak sampled RAM, active workflow steps and recognized current-plan task counts in Jobs, Run activity and job logs. Checkpoint changes, unavailable readings, stale updates and partial records remain explicit.
- Add per-attempt CPU/RAM charts and JSON, CSV and ZIP downloads. Preserve failed/cancelled attempts separately from resumed jobs; retain run/source/configuration provenance without raw logs, command arguments or input sequences.
- Sample only the launched command and discoverable descendants. Bound process counters, log reads and history storage; compact histories while retaining CPU integrals, observed RSS peaks and missing-reading counts. Document shared-memory accounting, brief/detached process gaps and excluded GPU/remote-job measurements.
- Keep observation best-effort and independent of job results, cancellation, output redirection and environment handling. Older jobs have no synthesized usage records.

## 0.1.0a26 — guided setup and recoverable run drafts

- Add a five-step setup guide for PC capacity, a selected pipeline, environments, databases and review. Reuse the existing explicit installation/download/repair controls, with scoped status and next actions.
- Move new drafts and run revisions onto full pages. Retain unfinished selections, per-pipeline controls, raw YAML and budgets in this browser tab across navigation and refresh; require confirmation before discarding. Saved runs remain immutable and revisions stay separate.
- Add read-only destination-permission, free-disk-space and CPU/RAM budget checks to saved runs. Recheck blocking destination failures when jobs are queued and when workers start; keep resource warnings advisory and never change frozen settings.
- Clarify that an undetected NVIDIA GPU means availability is unknown, especially under WSL. Setup and hardware detection do not certify a complete run or working GPU environment.
- Preserve explicit environment installation, automatic matching-cache reuse, database selection, Methods exports and application restart/update behavior.

## 0.1.0a25 — run-specific publication Methods

- Add a Methods tab to every saved HybAs AWARE and BaSIS run, with a Results shortcut, reviewable prose and text, Markdown, printable HTML and reproducibility ZIP downloads.
- Generate descriptions from frozen settings and exact reviewed source defaults. Distinguish requested scope from recorded execution, account for read-mode-specific polishing and per-sample module exclusions, and retain unsupported versions as configuration-only exports.
- Capture bounded execution metadata at workflow completion. Preserve historical follow-up records independently of shared outputs; identify legacy metadata read at export and leave missing tool/database versions explicit.
- Include the exact YAML, settings origins, source/configuration hashes and available citation files. Record the app version for new drafts and update the bundled Bactologix citations. Export failures cannot fail an otherwise successful workflow.
- No scientific algorithms, run configurations, environment policies or database preparation behavior changed.

## 0.1.0a24 — workstation presets and environment repair

- Add **Install & update → PC capacity** with automatic Linux/WSL CPU, RAM, swap, workspace disk, NVIDIA GPU/VRAM, driver CUDA capability and CUDA toolkit detection. Honor CPU affinity and cgroup v1/v2 limits; report unavailable probes without inventing capacity.
- Add **High power**, **Medium** and **Low** presets for either pipeline or both. Save CPU and RAM defaults alongside the YAML resource settings used by future run drafts. High uses available CPU threads within app limits and reserves at least 1 GB or 5% of RAM for the system. GPU detection is informational; presets do not enable GPU tools.
- Add **Repair environments** directly to pipeline setup. Reuse healthy environments, install missing ones, retain incomplete copies before rebuilding, and restore them on a failed/cancelled rebuild. Unsupported failures remain visible without deleting complete environments.
- Check actual NanoPlot scatter/density HTML and PNG rendering. Explicit repair recognizes NanoPlot 1.46.2 with MultiQC 1.32 and applies the locally tested Plotly 6.1.2 / Kaleido 0.2.1 workaround, recording package versions before and after. This is a compatibility workaround for the shared QC recipe, not a replacement for upstream environment separation.
- Preserve frozen run configurations and scientific settings. Repaired shared environments affect subsequent executions using that cache; the package repair receipt is retained in the maintenance job folder.

## 0.1.0a23 — consistent pipeline display names

- Display **HybAs AWARE** consistently on pipeline cards, configuration/database tabs, run lists, selectors, help text and credits. Align the workspace header and footer with **HybAs AWARE + BaSIS AWARE**.
- Use the shared pipeline names in run selectors so labels remain consistent. Native identifiers, repository/version names, workflow filenames, stored runs and environment locations are unchanged.

## 0.1.0a22 — simpler environment setup

- Put distinct **Install environments** and **Check environments** actions directly on supported pipeline setup cards. Software preparation works without a sample or run draft; each dialog has a single explicit confirmation action.
- Remove the separate **Reuse existing environments** control. Updates already inherit the previous active version's environment folder, and Snakemake automatically reuses matching environments. Show this behavior directly in setup.
- Move manual storage changes into collapsed **Advanced: environment storage**, with selection counts and Select all / Clear selection controls. Require folder changes to be saved before checking or installing.
- Preserve frozen run caches and explicit installation policy. Verify automatic cache inheritance with the real Conda reuse fixture; scientific configuration and workflow execution are unchanged.

## 0.1.0a21 — navigation and dedicated run pages

- Separate registered input folders in **Samples** from saved drafts/history in **Runs**, with sample links, search and pipeline/status filters. Make hidden selections explicit before batch actions.
- Replace saved-run overlays with full pages for configuration, checks, Activity and Results. Support direct run links, browser Back/Forward and refresh, plus recovery for unknown run IDs. Single-run launches stay in the run’s Activity view.
- Make Overview focus on active work, recent failures and recent runs. Move the software smoke check into Install & update.
- Combine comparison navigation into **Comparisons**, with saved-run selection and independent variant creation. Display the actual saved Off/Manual/Auto/AWARE Kraken mode in lists and comparisons.
- Preserve existing registration, archive/restore, guided draft/revision dialogs, frozen configurations, environment policy and automatic update restart. Scientific algorithms and pipeline execution semantics are unchanged.

## 0.1.0a20 — clearer run checks and database actions

- Replace broad readiness claims with **Runner set up** on installation cards and five scoped checks on each saved run. Distinguish saved database paths, earlier native validation and current file integrity.
- Add an explicit read-only **Check environments** action for a validated run's current native plan and selected cache. Keep installation deliberate; show missing/incomplete folders separately from available folders, and invalidate inventory receipts after runner/configuration/source/cache changes.
- Clarify database selection versus saving for future runs versus revising existing drafts. Label Kraken preparation **Download and build** and disclose required tool-environment preparation before starting any database download.
- Add recovery guidance for recognized job failures, live queue counts across pages, truthful unsaved-draft labels, clearer report/action wording, stronger text contrast, accessible mobile navigation names and toast placement above save controls.
- Preserve frozen run settings, scientific algorithms, cache reuse and automatic application restart. This first UX pass focuses on clarity; dedicated run pages and the broader navigation redesign remain later work.

## 0.1.0a19 — automatic update restart and explicit environment installation

- Successful app updates restart the supervised application on its existing address after fresh-version verification and job completion. Open tabs wait for the new server identity and health check, then refresh automatically; failed updates preserve the running server.
- Upgrading from a18 or an older launcher needs one final manual restart with `bactologix`. Subsequent updates use the supervisor. Existing manual Streamlit sessions retain clear fallback instructions.
- Normal runs reuse matching, completed Snakemake Conda environments only. Missing or incomplete environments stop the run with an explicit installation choice; no automatic creation, deletion or repair occurs, including checkpoint/subprocess deployment.
- Pipeline updates retain the selected environment cache. The saved-run preparation action is now labelled **Install environments**; **Install selected** remains available for deliberate deployment. Changed requirements still require a matching environment.
- Add real launcher restart, Chromium tab-refresh and sample-free Conda reuse/refusal checks. Scientific settings and workflow algorithms are unchanged.

## 0.1.0a18 — one-command launch with browser opening

- The installed `bactologix` command now opens the browser after its own Streamlit server binds and passes a local health check. Keep the existing `python -m bactologix.cli` entry point.
- Detect the current WSL private address, prefer the default network interface, and open the Windows default browser through WSL interoperability. Mirrored networking and ordinary desktops use loopback. Browser failure leaves the server running with a printable URL.
- Choose an available default port from 8501–8520; preserve explicit host/port overrides and add `--no-browser`. Keep source watching disabled, use the activated environment’s Python, and preserve foreground logs.
- Forward shutdown to the web server without cancelling detached workflow workers. Add real console-command startup, readiness/browser-handoff, proxy bypass, opt-out and Ctrl+C/termination tests, alongside WSL routing and browser-command regression tests.

## 0.1.0a17 — automatic release-specific runners

- Read the required Python and exact Snakemake versions from each reviewed pipeline release's environment file instead of enforcing one global runner version.
- Install workspace-local Conda automatically when managed setup needs it, then create or check the release's isolated runner before activation. Preserve older runners, external environments, tool caches and saved runs.
- Show verified requirements in the installation status and setup log. Reject unpinned/conflicting requirements, keep failed setup unready and preserve the previous active version when a new installation fails.

## 0.1.0a16 — reuse environments and uninstall unused versions

- Add **Reuse existing environments** and the selected cache path directly to each ready installation. List known same-pipeline caches, allow browsing to another cache, and open the native environment checker after selection.
- New pipeline installations inherit the previous active version’s custom tool cache; retries and existing saved runs keep their own cache. Native recipe matching determines which tools can be reused.
- Add a reviewed **Uninstall version** action for unused managed source snapshots. Preserve runners, tool caches, databases, results, logs and original checkouts; block active versions, saved-run dependencies, unfinished downloads, pending jobs and modified or unowned sources.
- Revalidate source identity and dependencies during removal. Coordinate activation, maintenance requests, cache changes and new-draft registration with uninstall; restore the source if registry removal fails.
- Add lifecycle regression checks, Chromium reuse/uninstall coverage and real sample-free cross-version environment reuse verification.

## 0.1.0a15 — guided workspace configuration

- Configuration now uses the draft editor's category tabs, mode cards, switches and searchable Advanced sections. Full YAML, import/export and validation are retained.
- Pipeline tabs keep independent unsaved edits. Save defaults changes future drafts only; existing runs keep their frozen configuration.
- Defaults saves are revision-checked in a transaction so another window or newer database selection cannot be silently overwritten. A clean editor refreshes changed saved settings, and Reload saved defaults discards local edits.

## 0.1.0a14 — guided settings for saved runs

- Redesign the saved-run details dialog with Overview and pipeline-specific setting tabs, readable saved values, resolved database paths and a compact execution summary. Keep raw commands and frozen YAML under Advanced.
- Add Edit settings to saved runs, using the same guided controls as new drafts. Start from the run’s frozen configuration, retain custom keys and database paths, and review CPU/memory settings before creating a separate revised draft.
- Preserve the original run, input identity, pipeline installation, tool cache and saved global defaults. Block edits to archived, active, follow-up or changed-input/source runs; require a new native dry-run for each revision.
- Extend backend and real-browser checks through saved-value viewing, cancel/discard, guided revision, YAML round trips and final configuration persistence.

## 0.1.0a13 — clear run lists and a guided draft builder

- Publish checked application wheels and SHA-256 sums to GitHub Releases so the in-app updater can discover them. This release includes the database, environment, sample and draft-configuration improvements from the a8–a12 development candidates.
- Remove sample now also archives its inactive saved runs, matching both sample ID and input folder. Queued/running jobs stay visible. Frozen configuration, files, reports and job history are retained.
- Label the upper panel Run drafts & history with Current runs and Archived tabs, individual/batch Remove from list and Restore. Block stale launch requests for archived runs under the job queue transaction.
- Replace the generic draft configuration landing page with a Samples → Run settings → Review flow. Add category tabs, Kraken/polishing mode cards, quality switches and BaSIS module cards. Keep every native setting and custom YAML under Advanced.
- Preserve independent pipeline edits, saved defaults and native algorithms. Extend browser coverage through archive/restore, guided controls, mobile layout, YAML round trips and final draft settings.

## 0.1.0a12 — configure each run before creating drafts (candidate)

- Add Samples, Run settings and Full YAML tabs to Create run drafts, with searchable configuration sections, switches, dropdowns, numeric controls and structured-value editors for both pipelines.
- Start from a snapshot of saved defaults and apply edits only to this request's drafts. Keep independent edits while switching pipelines; preserve custom keys and existing database paths.
- Keep Kraken on/off and its Off/Manual/Auto/AWARE decision mode consistent. Expose polishing, quality/annotation, resource limits, BaSIS modules, AWARE and DeepSafe settings without changing native decision algorithms or presets.
- Check input types and common invalid combinations before draft creation. Keep output/input locations and top-level CPU/memory assignment under the existing run adapter. Open a single created draft for review and a native dry-run.
- Add application, pinned native dry-run and Chromium acceptance coverage for run-local configuration propagation and unchanged saved defaults.

## 0.1.0a11 — remove samples from selection (candidate)

- Add **Remove sample** to Registered samples and the Create run drafts picker. Removal unregisters the sample, clears its selection and keeps the picker open.
- Preserve original files, frozen runs, jobs and reports; allow re-registering the folder. Reject stale removal requests when the registration has changed.

## 0.1.0a10 — apply saved databases to existing runs (candidate)

- Add **Use saved databases** in run details and **Use saved databases for runs** on the database page, with current/saved paths and per-resource selection.
- Create independent revised drafts with the chosen saved paths in the actual native command configuration; retain input identity, pipeline version, cache, resource budgets and other run settings. Open a single revised draft immediately for its required fresh dry-run.
- Recheck saved locations and original run integrity before applying; reject stale previews, incomplete resources and active runs. Preserve historical runs and unselected database paths.
- Add regression coverage for the reported missing-BUSCO failure, BaSIS setting preservation, batch revisions, and the real browser save/apply flow.

## 0.1.0a9 — database downloads and tool environments (candidate)

- Discover registered Conda prefixes, hidden Snakemake caches and linked database folders; list incomplete matches with actionable reasons.
- Add native database preparation with a destination picker, resource budgets, BUSCO lineage selection, provider log tails and resumable jobs. Preserve existing resources and require explicit selection/save after completion.
- Add per-installation environment selection, real executable/version checks and Snakemake-managed installation without sample runs. Keep missing, incomplete and failed states separate.
- Add a configurable launcher listen address for WSL private-IP access.
- Add native preparation-plan tests, browser coverage and a real Conda deployment acceptance job.

## 0.1.0a8 — run integrity, repair recovery and BaSIS AWARE

- Verify generated sample sheets and staged input links before execution, including older drafts reconstructed from their recorded source identities.
- Reject comparison variants when original input contents or file inventories differ from their parent.
- Route existing drafts through repaired controllers for the same source commit; require a fresh dry-run and retain original controller provenance.
- Preserve failed execution status across subsequent checks and label reports with their source run status. Require completed HybAs runs before managed handoff.
- Add reviewed BaSIS AWARE 0.4.0a1 compatibility and current HybAs source compatibility while retaining previously supported snapshots.
- Use screening-first defaults for new BaSIS configurations. Preserve existing saved preferences. Add an explicit reviewed saved-screening follow-up request and separate follow-up report discovery.
- Track shared follow-up output ownership so older requests do not claim a later request's report.
- Prevent editing form controls while a server request is pending, including the folder picker’s initial load, so late responses cannot overwrite newly entered paths.
- Add regression, pinned-source integration and real-browser tests, with GitHub Actions on Python 3.11/3.12 and package builds.

## 0.1.0a7 — database folders and automatic discovery

- Replace the resource-configuration shortcut with named HybAs and BaSIS database/model cards, folder browsing, checks, detected-installation selectors and saved locations.
- Add bounded, read-only discovery with visible scan scope/limits and explained preferred choices. Keep valid configured locations and manually edited choices; prefer the configured BUSCO lineage when available.
- Map independent HybAs Kraken2/BUSCO folders through separate managed link layouts, keeping earlier run paths intact.
- Resolve BaSIS file-backed databases and complete resource bundles using native layouts and allowlisted receipt fields. Label environment-bundled resources accurately instead of offering ineffective overrides.
- Revalidate paths on save, reject stale configuration revisions, preserve unrelated settings and existing frozen drafts, and support explicit per-resource resets.
- Reuse the WSL-compatible folder explorer, including return-to-page behavior and an existing-parent fallback for absent database locations.

## 0.1.0a6 — BaSIS setup and Bactologix updates

- Support BaSIS `f66dfedd46da05ae79bf769e7e6fada91270d4d1`; retain support for `d2d2e7806df4d2f586dc4a11d5c1f980deb06857` and existing frozen runs.
- Keep compatible source snapshots in the version picker after a GitHub refresh. Prefer the reviewed current snapshot and distinguish source-only downloads.
- Add visible Finish setup / Retry setup actions, informative installation states and setup logs. Already downloaded compatible source can finish setup without another download or forced runner replacement.
- Add Update Bactologix with release selection, current/older-version labels, release notes, SHA-256 and wheel/Python checks, an actual pip installation job in the current app environment, and restart guidance.
- Serialize app updates against queued work and other Bactologix workers sharing the Python environment. Keep the rendered workspace available while pip replaces package files; require restart before further work.
- Refresh bundled BaSIS configuration references from the reviewed source; preserve existing saved defaults. Bind optional native-result storage to an explicit absolute path.
- Launch Streamlit headlessly to avoid WSL's failed automatic `gio` browser-opening attempt; disable source watching so package replacement does not trigger an automatic rerun.

## 0.1.0a5 — browse samples and connect existing installations

- Add a local folder explorer with Home, workspace and mounted Windows drive shortcuts, folder filtering, hidden folders and pagination. Select a sample folder without uploading reads; suggest its sample ID and read mode.
- Add Connect existing to HybAs and BaSIS, with direct folder selection and a bounded local checkout scan. Show exact commit and adapter compatibility before connecting.
- Discover Conda environments and offer an existing runner or a separately managed runner. Existing runners must pass the native health check; no package installation or update is performed in a selected existing runner.
- Copy committed source from local Git without downloading it again or touching the original checkout, configs or outputs. Flag local edits for configuration import.
- Allow an existing Snakemake Conda cache and freeze its path into new run drafts. Native matching determines reuse; missing environments may be added during preparation.
- Keep compatibility checks and independent-output behavior from a4. Existing external runs are not adopted for in-place resume.
- 27 automated tests pass; browser component checks cover folder navigation, selection, detection results and runner selection. Full Streamlit browser testing on the target WSL workstation remains a user-side check.

## 0.1.0a4 — original HTML interface, connected

- Restore the approved HTML design as the default Streamlit interface: sidebar, dashboard cards, comparison views, version picker, configuration editor and dialogs.
- Connect HTML controls to the existing Python/SQLite worker through Streamlit’s bidirectional component API, with duplicate-request protection and visible errors.
- Preserve full YAML editing, sample import, run drafts, batch actions, clones, native execution gates, jobs/logs, reports and citations.
- Embed original HTML reports in sandboxed viewers; retain original-file opening and downloads.
- Bundle all UI assets in the wheel and source distributions; no separate web build or Node installation is needed.
- Keep the existing execution adapters and independent-workflow clone limitations.

Validation: 18 automated tests, browser checks of the HTML component, and a real Snakemake smoke job submitted through the Streamlit component trigger. Full Streamlit browser integration on the target WSL2 workstation remains to be checked.

## 0.1.0a3 — MIT license packaging

- Add the MIT license, copyright (c) 2026 Jimi Goldstein, at the repository root.
- Declare MIT in package and citation metadata and include the license in installable/source distributions.
- Refresh the version in the launcher, citations and installation instructions.
- Preserve the execution behavior and alpha limitations of 0.1.0a2.

## 0.1.0a2 — first native alpha

Created by **Jimi Goldstein · Human Link**.

- Native Streamlit application and `bactologix` launcher for Linux/WSL2.
- GitHub version selection, immutable source downloads, workspace-local Miniforge setup and separate HybAs/BaSIS controllers.
- Environment identity checks and reuse, complete YAML configuration, sample registration/import and frozen per-run configuration.
- Independent run and polishing variants, sequential durable jobs, cancellation, logs and managed run/resume.
- Native HTML report discovery/viewing/downloads and clear credits with downloadable citations.

### Verified

14 automated tests, live source and controller installation, native HybAs/BaSIS dry-runs, controller reuse and a real Snakemake software smoke workflow. See [VALIDATION.md](VALIDATION.md) for the scope and details.

### Alpha limitations

- Efficient post-AWARE checkpoint reuse and polishing-only execution are not implemented. Clones start independent workflows from original inputs.
- Execution adapters are pinned to the two reviewed commits documented in the README; other catalogue versions are source-download only.
- Existing external runs are not adopted for in-place resume. Jobs run sequentially; remote/HPC execution is not implemented.
- Full biological analyses, analysis environments/databases/GPU tools, target-browser behavior and WSL2/aarch64-specific installation have not been validated in this development session.
- This release is distributed through GitHub, not PyPI.

## 0.1.0a86.dev4 — experimental AWARE+ modes

Unified Off / Taxonomy / Auto / Split controls with source capability checks, automatic ambiguity review, unchanged legacy configurations, and experimental status in run details and Methods. Reconstruct remains unavailable. Full analytical validation of HybAs 10 inputs, polishing and AWARE+ is pending.

## 0.1.0a86.dev5 — independent development platform

Adds Bactologix Dev with dedicated installers/launchers, workspace ownership, separate Conda/application/pipeline environments, caches and model/database storage. Development catalog and app updates are isolated from the regular channel. Initial exact builds cover HybAs 10 and reviewed BaSIS/GeneScope baselines. Adds isolation and installer regression checks; fixes the AWARE+ component test's missing backend response. No analytical validation or beta access-control features are claimed.

