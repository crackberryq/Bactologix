# Maintaining Lucy’s command catalogue

Use the catalogue to answer three different questions about Bactologix. What can a researcher ask Lucy to do? Which of those requests may a model propose? Which native controls and backend actions exist in this revision of the application? The last question includes operations that require a particular page, selection, installed pipeline, or workspace state.

## Explore the installed version

```console
bactologix-dev catalogue
bactologix-dev catalogue --search "draft"
bactologix-dev catalogue --detail ui:hold-job
bactologix-dev catalogue --type controls --area Storage
bactologix-dev catalogue --type fields --search "path"
bactologix-dev catalogue --coverage
bactologix-dev catalogue --json > lucy-catalogue.json
bactologix-dev catalogue --tools > lucy-tools.json
```

Start with the summary. Use a search result’s exact ID for a detail lookup. The complete JSON export carries `schema_version`, `app_version`, `commands`, `features`, `native_inventory`, `native_catalogue` and `coverage_summary`. Keep both version fields when sharing an export. One identifies the data format, the other the Bactologix build whose capabilities are described.

Native detail IDs carry prefixes. For example, `ui:` addresses a UI action and `backend:` addresses a backend request. Other lookup groups use `page:`, `dialog:`, `field:`, `family:` and `site:`. Copy the full identifier from search to distinguish rows with similar labels. Where the generator can infer them, the native detail view includes labels, observed request fields, related backend requests, and source locations. Observed request fields describe fields seen in source. Consult the handler for the full parameter validation.

In Lucy, try **“Show the command catalogue”**, **“Search the catalogue for drafts”**, **“More commands”**, or **“Explain command catalogue_help”**. These requests inspect metadata. Asking **“Which drafts do I have?”** queries records in the active workspace.

Ask **“What can I do in Storage?”** or **“How do I check my environments?”** to get the feature guide in chat. Each guide identifies the page, selection, native controls, scope of the change, applicable confirmation and where to verify the outcome. **“List feature guides”** shows the available topics. **“Explain command feature:environments”** also lists inventory IDs for the installation dialog and the separate run-specific check. The inspector and how-to answers work offline. A request to perform a change still needs an eligible action and a current target.

## Use the screen or report as context

Open **Lucy AWARE** from the screen you are working on. The context label identifies that screen and its selection. This gives a question such as “which run is this?” a specific subject. Open Lucy from a different screen to change the context.

In a saved HTML report, choose **Read this report**. Ask for a summary or name the row or measurement you are interested in. Lucy reads the report locally and cites its visible text and tables. If OpenAI is selected, a question can send relevant excerpts to OpenAI. A local log you choose to export includes the questions and replies you saw, which can quote the report. A quantity found only in a figure or an external file may be unavailable. Open the relevant report and select **Read this report** again to ask about a different one.

On a draft preview, **Save and edit options** saves the reviewed draft and opens its native settings editor. This is useful when the pipeline has more settings than fit in the chat. You can return to a saved draft from Lucy’s actions panel.

## Use a Lucy log to investigate a conversation

Open **Lucy → Actions → Export log** in the conversation you want to review. On a wide screen the actions panel is already visible. The download is JSON Lines. Each line is a record you can read in a text editor or load individually with a JSON parser.

For a misunderstood request, find the user’s wording, then follow that turn’s routing, model calls, proposed actions and visible reply. If the plan used the wrong tool, compare the tool ID and its arguments with the catalogue for the app version in the log header. If the plan looked right, check approval and the individual tool outcomes. A queued job has its own ID. Open Activity for its later progress.

The export covers recent activity from the current Lucy session. It can contain conversation text, sample names, run IDs and selected settings. Lucy excludes the key field, model prompts, and raw input files, and masks recognizable credentials in text. Review the download before sharing it for catalogue or model evaluation.

## Browse by area, control type and coverage

Ask **“List native controls in Storage”**, **“Show fields”**, **“List backend commands”**, or **“Which areas can I browse?”**. Lucy shows a page of entries and keeps the selected sample or draft while you look around. **“More entries”** continues the same search or type and area filter. **“What does Hold job do?”** looks up a control by its label or alias. For a specific entry, use its qualified ID. A question about the controls visible **here** still refers to the active workspace.

**“Show catalogue coverage”** and `catalogue --coverage` separate test-linked conversational commands from the native entries found in this build. The latter include controls tied to the active view, internal backend references, page and dialog definitions, runtime families, dynamic source sites, manual inputs and unavailable implementations. A command's test reference identifies a concrete scenario that a maintainer can reproduce. A native entry's source location identifies an implementation or rendering site. The current workspace determines whether its control is present and enabled.

The machine-readable `native_catalogue` maps qualified IDs to control descriptions and source evidence. Each record gives its type, area, natural-language aliases and examples, target, effect, eligibility, confirmation behavior and verification. Related IDs lead to other catalogue entries. The original `native_inventory` retains the discovered identifiers, source digests and source locations. A larger model can retrieve a small set of these descriptions by task or area. Its executable options still come from the registered tools or current native capture.

## Where each fact comes from

| Question | Source to inspect or change |
| --- | --- |
| What request does a named command handle? What phrasing should retrieve it? | Edit the curated command record in `src/bactologix/data/lucy_commands.json`. |
| Which pages and controls belong to an application feature? How should a researcher review the result? | Edit the feature record in `src/bactologix/data/lucy_features.json`. Its `native_refs` point to searchable controls with source locations. |
| Which native controls and backend requests can be found in this source tree? | Change the native application first. Regenerate `src/bactologix/data/lucy_native_inventory.json` with `scripts/generate_lucy_inventory.py`. |
| What does a native entry mean and what evidence supports it? | `lucy_native_catalog.py` combines native evidence with the command and feature records. Inspect its classification when adding an action family or changing whether a control confirms, writes, queues or only previews. |
| Which candidates may the current planner consider? | The retrieval and eligibility logic in `src/bactologix/lucy_catalog.py`, followed by the proposal checks in `lucy_control_planner.py`. |
| Which object, configuration, or result is real in this workspace? | Consult the responsible domain handler and the workspace records it reads. For example, `lucy_run_lookup.py` enumerates saved runs and `lucy_results.py` checks for HybAs products. |
| Can this UI action run **now**, against this target? | `ui/lucy_controls.js` captures the active page or dialog and rechecks the individual control. The normal backend action implements the final eligibility checks. |
| What happened after the action? | `ui/lucy_flow.js` observes the resulting control state or native response. Draft and job handlers can also return a stored run or job ID. |

The generated inventory gives maintainers a way to find native functionality that needs better conversational coverage. An action ID found in source may describe a dialog opener, an internal bridge request, or a control rendered once per sample. Count the ID once in a source inventory. Count a successful user workflow separately, with an observed outcome and the state in which it was tested.

## Read a conversational record

| Fields | How to use them |
| --- | --- |
| `id`, `title`, `description`, `domain`, `operation` | Use the stable ID in tests, documentation and detail lookups. Use the description and examples when evaluating whether requests are distinguishable. |
| `route` | A non-null name identifies a capability candidate. A null value leaves the command documented for a deterministic conversation or a visible-control interaction. Runtime eligibility and the executable dispatch path still apply. |
| `inputs`, `context` | Inputs describe the information the researcher or workspace provides, including its type, whether it is required, and any enumerated choices. Context describes dependencies such as an open form, a saved run or a preceding selection. |
| `effects`, `confirmation` | State the user-visible change and the point at which it can take effect. Carry this distinction through clarification, preview and save turns. |
| `source`, `verification`, `tests` | Find the responsible function, the evidence that establishes the result, and the tests that exercise it. A listed test reference lets a maintainer reproduce a check against a particular revision. |
| `native_refs` (when present) | Relate a conversation command to the relevant source inventory entries. Verify the reference again after renaming a control. |
| `examples` | Provide natural wording researchers might use. Test nearby requests with different meanings before broadening a route. |

For example, the `count_samples` record identifies a read in the Samples domain. Its `inputs` list is empty because the current workspace supplies the register. Its source is `lucy_sample_inventory.py:answer`, and its verification points to the same SQLite register used on the Samples page. To change what counts as a registered sample, review that handler and its test before editing the description.

Full command descriptions, search indexing, capability selection, tool export and chat catalogue pagination share one loader. The conversational JSON and native inventory remain packaged data that you can inspect independently. [Catalogue loader](../src/bactologix/lucy_catalog.py) · [Conversational records](../src/bactologix/data/lucy_commands.json) · [Generated native inventory](../src/bactologix/data/lucy_native_inventory.json)

### Add a feature guide

Use a `feature:` ID and specify the domain, title, description, context, effects, confirmation and verification for the workflow. Keep stable, qualified native references for the entry page and the controls that perform each step. Inspect their handlers to establish precisely when a preview changes into a write, when a job is merely queued and where its final result appears. Give the guide distinctive `topics` for explicit how-to questions and natural `examples` for search. If a question matches multiple topics, the normal context-aware conversation handles it.

For example, **“How do I check my environments?”** describes both the installation-level selection and the check for a specific saved run. **“Check environments for this draft”** asks the run handler to resolve the current draft. Adding a feature guide makes its references and workflow available to a catalogue reader or a larger model. Executable tools still come from registered routes and the current native control capture. [Feature guide records](../src/bactologix/data/lucy_features.json)

## Follow one request through the system

Consider **“How many registered samples do I have?”** An explicit phrasing can reach the sample-inventory handler directly. If free phrasing goes through model selection, Lucy presents eligible candidates, validates the resulting proposal and routes it to Bactologix. The handler obtains the answer from the current workspace’s sample register. A folder containing three isolates can coexist with two registered samples, so a count based on visible folder names would answer a different question.

**“Add samples”** exercises a different path. Lucy opens the native registration form. The researcher can supply an ID, a full input path, and a read mode in chat. Each field edit binds to the current form. Filling those fields advances the conversation to a registration decision. Saving goes through the existing registration action and its confirmation.

**“Create a HybAs draft for isolate 8”** exercises identity and persistence. If two names match, Lucy asks for a choice. Once the inputs are resolved, the draft writer stores the run and its receipt. A successful reply carries the actual run ID. **“Validate this run”** is a separate request. The run-lifecycle handler checks the selected run and its native controls. If a validation job is accepted, distinguish its job ID and current status from its eventual validation result.

### Examples that use saved records and native actions

| Ask Lucy | What establishes the answer or outcome |
| --- | --- |
| “What is the GC content of isolate 1?” followed by “What about its N50?” | Lucy matches a saved HybAs result to the isolate, asks which result to use if several match, and reads the recorded fields and units from that result. |
| “What AMR results were recorded for this isolate?” followed by “What did PathogenFinder2 report?” | Lucy reads the saved BaSIS output for the selected isolate and identifies its source. Missing sections remain missing. |
| “How much RAM is available?” or “Check resource usage for this run” | Host capacity comes from the local machine. Per-job CPU and process memory come from timestamped telemetry, with stale, historical and missing observations identified. |
| “What settings can I change for this draft?” | Lucy checks the selected pipeline, its stored configuration and input declarations. HybAs, BaSIS and GeneScope expose different settings. |
| “Archive this run” or “Restore this run” | The researcher approves the individual run action. Lucy checks the matching receipt and saved visibility state. |
| “Permanently delete this run” followed later by “Check cleanup status” | The native Storage preview identifies the exact paths and required acknowledgments. The receipt distinguishes a queued cleanup from a completed deletion. |
| “Email results for this run” | The native response identifies the run and the Outlook or .eml draft it produced. The researcher sends the draft. |
| “Validate this draft, check environments, then run it” | The native preflight chain records jobs against one saved revision. “Show preflight status” reads the recorded progression. |
| “Create a pipeline sequence with HybAs then BaSIS for S02 and S01-A, then run it” | Lucy reviews the registered sample IDs, step order and pilot behavior. Confirmation of the saved draft and approval of its native Start action occur separately. |

For example, a researcher can read a run measurement, ask about the relevant settings, inspect the potential effects of an edit, and approve the next native action in the same chat. A general question about a control or its effects stays read-only. A live value or a successful operation requires evidence from the current workspace.

## Add or extend a command

1. Write the researcher’s request and an observable success condition. For a lookup, specify the source and inclusion rules. For a write, identify the specific record that should change.
2. Search the conversational catalogue and native inventory. If an existing command already implements the same behavior, extend that record’s examples and tests. If only a native action exists, decide whether the visible-control path or a domain handler fits the request.
3. Bind the new record to a real implementation. A workspace-wide count belongs with the store query. A command to use a visible option belongs with the native control. A draft operation needs the exact run, isolate, or assembly and the native save or job path. Keep durable command identity distinct from a control ID such as `c3`, which is meaningful only inside its capture.
4. Define the conversational boundary with concrete pairs. A request to **plan** an assembly can collect choices. A request to **save** can create a draft after identity and inputs are resolved. A question about **how** validation works should return an explanation. Specify the question Lucy asks if several targets match.
5. For model-routable additions, link the record’s `route` to an implemented capability in `lucy_catalog.ROUTES` and its handler in `lucy_actions.py`. Update `dispatchable` for any required conversation context, then test the model-proposal validator and dispatch path. Restrict proposals to supported operations and eligibility conditions. Carry researcher-supplied arguments through the same validation as the native feature. Confirm against the live form, selection or saved revision where the app requires it.
6. Add a routing test and a test of the observed result. If the operation changes the browser or performs a native action, exercise the chat-to-workspace path. Regenerate the native inventory when its inputs change and verify the release package from outside the source checkout.

## Model integration

The catalogue can serve more than one model size. Retrieval should fit the active model’s context and the task. Permissions, target identity, and completion evidence remain properties of Bactologix. A larger context can help interpret a longer request or compare more candidates. Configure any additional provider and its data handling separately.

### Review a local model’s plan

Enable **Review LLM plans** in Lucy. Try “Show me the registered samples,” approve the lookup, and follow with “prepare an assembly draft for the second one.” The preview should identify that sample by its exact ID and describe the intended save. Give a correction in ordinary language to review a replacement before approving. After execution, compare the displayed result with the record in Runs.

The plan reviewer supplies recent turns and workspace identifiers along with the actions available to it. Each proposed step names a Bactologix function and its arguments. Bactologix resolves the targets and settings before review, checks the approved plan, and reports the observed outcome of each executed step. To evaluate another installed model, use the same initial workspace and try fresh wording, ambiguous references and mid-conversation corrections. Record the plan and the actual outcome separately.

For reviewed plans, `lucy_plan_tools.catalogue()` supplies typed action schemas at runtime. The draft settings offered to the model are resolved for the selected HybAs revision and inputs. The command-line `--tools` export describes the classic planner’s capability-selection schemas. For explanatory questions, Lucy can retrieve manual sections and include their file paths and versions beneath the answer.

The reviewed tools can list registered samples, drafts and runs, find saved results, inspect resources, save or edit a HybAs draft, save a pipeline sequence and queue checked work. The available HybAs settings come from the installed revision and the sample’s read type. For example, you can request “Turn off AWARE for this draft” or specify Racon where the current inputs and configuration support it. Read the resolved setting in the preview. For a single run, a launch request can propose validation, an environment check and execution in order. The receipt identifies queued jobs, whose progress appears in Activity.

With a local model configured, new Lucy chats start with **Review LLM plans** enabled. Turn it off to use the existing Lucy controls described below.

### Compact local planner

Supply the current request, a short list of eligible capability descriptions, and the relevant live control labels and choices. For example, a shortlist for “how many samples have I already added?” can include a registered-sample count and an option to open sample registration. The model can distinguish the request for a number from a request to open a form.

An instruction for a capability-selection evaluation could read as follows.

```text
Choose at most one capability from the supplied candidates. Prefer an exact
match to the user's requested outcome. Return the provided capability name
in the planner’s JSON envelope. If the target or goal is ambiguous, ask one
short question. Get workspace counts and run status from the application.
```

You can inspect retrieval without starting Ollama or executing a command.

```python
from bactologix.lucy_catalog import dispatchable, retrieve

context = {"has_draft": False}
candidates = retrieve("How many samples have I registered?", context, byte_budget=600)
assert "count_samples" in candidates
assert not dispatchable("draft_settings", context)
```

Here `byte_budget` limits the serialized capability descriptions and examples in this retrieval call. The model’s context setting covers the entire prompt and model response. The planner checks that a returned name was actually offered for that turn as well as being eligible.

For the existing capability-proposal protocol, a matching response may be `{"op":"capability","name":"count_samples"}`. The model selects a capability. The handler supplies the count.

### Larger model or tool-calling adapter

The `--tools` export contains no-argument function schemas for model-routable capabilities. Read-only selections include saved assembly measurements, BaSIS AMR and PathogenFinder2 summaries, host capacity and job resource usage. For “How much of that assembly is guanine and cytosine?”, the model may select `assembly_metrics`. Bactologix resolves the source from the original question and the selected run or isolate. A question about unrecognized qualifiers or an unknown sample asks for clarification. The handler reads and cites the saved field. Conversational inputs such as an isolate name, a read mode or a selected draft still matter. The app holds the researcher’s original message and the workspace context, and its own handlers resolve those inputs. An adapter can expose the eligible schemas for the current turn and map the chosen tool name back through Lucy’s validator. Allowing a provider to supply an arbitrary backend action and payload would bypass this contract.

Set `BACTOLOGIX_LUCY_MODEL` to an installed Ollama model tag to evaluate it. The default is `gemma4:e2b`. Set it to `off` to exercise deterministic behavior. `BACTOLOGIX_LUCY_CONTEXT_TOKENS` selects the model context limit from 4,096 to 131,072 tokens, with 4,096 as the default. Check the model’s supported window and the host’s available resources before running a larger context. Record the window used in the evaluation.

An instruction for a multi-step planning evaluation could read as follows.

```text
Use the supplied tools and the current workspace observations. Distinguish
a question, a proposed edit, a request to save, and a request to launch.
If a visible action is needed, propose a single step against the current
capture. Wait for Bactologix's result before choosing the next step.
Report a run or job ID only when Bactologix returns it. Ask which isolate
or run the researcher means if more than one remains eligible.
```

When testing a different model, record the exact model tag, context limit, shortlist actually supplied, proposed capability or control, clarification, observed workspace outcome, and any unexpected mutation. Keep model routing accuracy separate from native task success.

## Evaluate coverage before release

| Evidence | What to record |
| --- | --- |
| Curated declaration | Stable ID, implementation source, representative requests, and review of the expected effect. |
| Native source discovery | The generated record and its provenance. Dynamic control families and labels can require a runtime check. |
| Routing evaluation | Correct command, clarification, or decline for direct requests, paraphrases, misspellings and questions. Record whether the model was actually used. |
| Native integration | Before/after sample or run records, unchanged unrelated records, emitted job IDs, and behavior on missing or ineligible targets. |
| Browser acceptance | The page and dialog used, control selected, confirmation behavior, observed result, and chat continuity after closing and reopening Lucy. |
| Installed release | The release/version, successful catalogue lookup and export from the installed package, and relevant desktop smoke checks. |

Use a disposable workspace for mutation tests. Give it two isolates with the same number, an unregistered folder, and a saved draft. That fixture can expose selection errors, folder counts mistaken for registration counts, and claims that a run started after only a draft was created. Add a second saved run when testing “this draft” so a test can detect a write against the wrong run.

```console
python scripts/generate_lucy_inventory.py --check
python -m pytest -q tests/test_lucy_capabilities.py tests/test_lucy_run_lifecycle.py
BACTOLOGIX_BROWSER_TESTS=1 python -m pytest -q tests/test_browser_lucy_controls.py::test_lucy_catalogue_in_chat
```

For a paraphrase evaluation, build a small table of `utterance`, `workspace fixture`, `expected capability or clarification`, and `expected state change`. Include “how many samples have I registered?”, “what folders could I add?”, “add samples”, and “how do I add samples?” in the same test group. The wording overlaps, but only one request asks Lucy to start registration. For multi-turn cases, record the previous selection and the result to which the follow-up refers.

The browser check requires the repository’s Chromium test environment. For a live plan-review check, start Ollama with an installed local model and run the opt-in tests against disposable workspace fixtures. Provide the pinned HybAs test source for the settings cases.

```console
BACTOLOGIX_LUCY_LIVE_TESTS=1 BACTOLOGIX_HYBAS_V2_SOURCE=/path/to/pinned-hybas python -m pytest -q tests/test_lucy_plan_review.py -k installed_model
```

A model-stubbed test can establish that a correctly shaped proposal routes to the right handler. To report live model accuracy, run the same requests through the selected model, include ambiguous and negative cases in the denominator, and report the measured result for that configuration.
