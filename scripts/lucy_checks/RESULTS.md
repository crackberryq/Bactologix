# Lucy Dev178 | Engineering review

**3 December 2026 · Private source preview · Bactologix 0.1.0a178.dev1**

The four changes are available for interface testing. Keep Basic as the baseline. Try Local on the same questions when resources are available. Use Assisted when you want to review a question for OpenAI. No model weights were changed. Hardware impact, independent accessibility and model quality still need measurement before a general release.

## What changes for the user

1. **Conversation and search.** Catalogue search tolerates common spelling variations. Exact IDs and approvals still require independent checks. When space runs short, Lucy keeps the active view and recent choice context ahead of older prose. If the protected material cannot fit, Lucy can ask for a narrower request. Local defaults to 8,192 tokens. Existing explicit limits stay in effect. Slow replies show progress. Edit and retry lets the user check the text before sending again.
2. **Job priority.** Local inference checks this workspace for running and eligible queued work, available memory and supported pressure signals. Only one inference request can hold the local user lock. Lucy attempts to disconnect her own request if capacity changes and rejects a late result. After observed pressure she waits about 60 seconds and checks again on demand. Basic remains available. No interrupted question is automatically reissued. Pausing inference does not pause a job.
3. **Access.** The dialog contains keyboard focus and returns it to the launcher on close. New replies have a live announcement. Jump to latest preserves the option to read older replies. CPU, memory, upload and download charts have keyboard-readable interval tables. Questions can reference elapsed intervals, gaps and partial readings. Disabled controls can be explained when the interface provides a reason. Saved notifications, the installed version and the citation are local reads. Reading notifications leaves their unread flags unchanged.
4. **Choice of provider.** Basic handles built-in requests without inference. Local adds Ollama. Assisted adds an editable, one-question OpenAI review. The outgoing user content is the approved text. The request also includes fixed guidance and a small list of allowed lookup suggestions. There is no automatic escalation. A suggestion requires a separate local choice. Previous Direct OpenAI settings remain a separate legacy option that can share workspace context. Check the selected mode before testing. Existing saved keys remain in the local credentials file.

## Observed evidence

| Check | Dev177 | Dev178 |
| --- | --- | --- |
| Intended catalogue family within five results on eight historical questions | 4 of 8 | 8 of 8, all ranked first |
| Visible controls retained at 4K | 0 of 9 | 9 of 9 |
| Tool descriptions retained at 4K | 0 of 288 | 264 of 288 |
| Dialogue messages retained at 4K | 106 of 144 | 24 of 144 |
| Controls, descriptions and messages retained at 8K | All | All |

The comparison replayed the same twelve prepared views with 24 tool descriptions and twelve synthetic messages of 400 characters per view. At 4K the new policy deliberately sacrifices older prose. At 8K both versions fit this fixture. This experiment measures what reaches the prompt builder. It cannot establish that a model gave a correct answer.

All six historical conversation scenarios passed, covering eight parameterized checks for numbered choices, disambiguation, changed lists and cancelled approval. Basic also answered all eight historical lookup prompts in an empty browser workspace. These familiar examples were used during development. Fresh phrasing and populated workspaces remain important.

A separate Streamlit and Chromium pass verified 17 interface behaviors including keyboard containment, focus restoration, preserved scroll position, narrow layouts, editing and declining cloud review, and recovery without replay. Only the deliberately approved question reached a simulated cloud endpoint. A browser-enabled pytest selection passed 20 checks, including resource readings. These groups overlap and should not be added together.

The broader focused pytest selection had 168 passes, one skip and one failure. The skipped browser case passed in the separate browser-enabled run. The remaining failure, `test_command_records_link_to_their_implementation_and_tests`, also failed on the recovered Dev177 baseline. Several historical catalogue entries reference tests missing from this checkout. Their original references are retained. The complete historical test suite could not be run.

The current inventory includes 60 conversational entries, 382 named interface actions, 109 fields and 167 backend commands. Of the actions, 145 have generic live handling, 207 require manual use and 30 are references. Of the fields, 39 have live handling, 64 require manual use and six are references. Dedicated conversational handlers can overlap these counts. No new scientific execution permissions were added. Universal interface coverage remains open. Chart images without readable report data remain a gap.

## Evidence still needed

- **Real hardware.** On Windows and WSL, compare matched idle and busy sessions. Record peak memory, GPU residency, elapsed time, slowest case and unexpected pauses. Aim for at most 5% median overhead and zero induced failures. The host check is best effort. Job visibility is workspace-specific. A cancellation can leave a model resident on a shared Ollama server. Lucy records a bounded observation where possible. GPU release and a CPU reservation are not guaranteed.
- **Accessibility.** Repeat the keyboard journey with NVDA or Narrator. Check spoken order, announcement frequency, names, missing chart values, cancellation, sleep and return focus. Browser checks alone cannot establish independent screen-reader use.
- **Model comparison.** Use the supplied offline scorecard on the same non-sensitive workspace in each mode. Note which route actually answered. Include fresh wording, ambiguities, timeouts and corrections. Count exact successes separately from partial answers. Treat an unintended send, wrong target or repeated change as a release blocker. There are no live Gemma or OpenAI quality scores in this review.
- **Provenance.** The application runtime was recovered from the verified Dev177 Windows wheel. Older repository tooling came from Dev174. The detailed source map and its 53 recorded browser scenarios remain explicitly labelled Dev177. The current control inventory was regenerated independently. The recovered checkout retains two earlier manuals from the Dev177 packaged index. CFF, BibTeX, RIS and text application citations identify Dev178 and link to the project because there is no public Dev178 tag. Component citations retain their own versions.
