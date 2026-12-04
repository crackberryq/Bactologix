LUCY CONVERSATION TESTER
Windows + Bactologix Dev in WSL

Quick start
1. Extract the entire ZIP to a local folder. Keep the files together.
2. For a comparison, start Ollama with your local model available. Double-click
   Compare-Both.cmd. The Bactologix window can stay closed.
3. A results folder opens. The tester runs in the background. Refresh
   report.html to see progress. Wait until progress.txt says Complete.
4. Review share.json and attach that single file to your Lucy development chat.
   You do not need to send the whole folder. Nothing is uploaded automatically.

This tests the installed version. It does not install or update Bactologix or
train a model. A Dev177 installation will be tested as Dev177. See the build
number in the report. The Windows launchers look for installation.json under
%LOCALAPPDATA%\Bactologix-Dev and use the recorded WSL distribution and Python.

Which button?
  Compare-Both.cmd         Recommended. Same 24 questions in Basic and Local.
  Run-Basic.cmd            24 questions. No model needed.
  Run-Local.cmd            24 questions. Built-in replies and local Ollama.
  Extended-Comparison.cmd  144 turns across three paired rounds. Changes
                           example data and some wording. Use when idle.

Results stay under %LOCALAPPDATA%\Lucy-Test-Results in a new folder per run.
Stop-Test.cmd in that folder requests cancellation. Partial results are kept.
If no report appears, check Launcher-status.txt and runner-errors.log locally.

How to interpret the results
- Each round starts with a fresh disposable workspace, made-up register names
  and three test notifications. Both modes receive identical facts. Questions
  exercise counts, follow-ups, spelling, version, citations, scope, paraphrases,
  explanation, recall and correction. No approval responses are submitted.
- The standard path uses the application's actual chat worker and a simple
  simulated Activity screen. It does not type into your live window. It cannot
  validate layout, accessibility or other live screens. The optional browser
  path exercises a separate temporary Streamlit window in headless Chromium.
- Pass means the answer matched the expected evidence. Miss means the evidence
  was absent, contradictory or phrased differently. Review covers subjective
  wording and decisions the tester will not make. Error includes failed model
  calls. Blocked means Lucy yielded. This is a diagnostic sample, not an overall
  accuracy estimate. Follow-ups depend on the preceding reply.
- Local can legitimately answer using Basic. Check the number of returned model
  calls before comparing models. A returned call may still contain a bad answer.
  Multiple calls can contribute to one reply. Timing excludes application startup.
- No OpenAI handoff or API key is used. The local option assumes a genuinely
  local Ollama installation. Use installed local models only. The tester does
  not download models. Run when idle. During Local tests it checks for queued
  or running jobs in the default Dev workspace using a read-only query. It
  stops when it sees one. Other workspaces are not monitored. Stopping a test
  cannot guarantee immediate release of model memory.
- share.json includes the test transcript, expected answers, scores, model name,
  timings, available routing events and build. Reply text is filtered and bounded.
  Review it before sharing. Do not send private launcher logs or credentials.

Optional Python use
Run from the extracted folder using the Bactologix Dev Python inside WSL.

  python run.py --mode both
  python run.py --mode both --rounds 3 --seed 7123
  python run.py --mode local --model gemma4:e2b --seed 7123
  python run.py --mode basic --browser
  python run.py --help

Reuse a seed (1000 to 9999) for matched comparisons across builds or models.
Use --guard-workspace /path/to/dev-workspace for a custom workspace location.
Use --timeout 240 for a slower machine. The default is 150 seconds per turn.
A timeout stops the batch without resending the question. Start a new batch
to try again. Use --output with a fresh directory to choose a results location.

The optional --browser path requires Playwright and a compatible Chromium
already available to that Python. BACTOLOGIX_BROWSER_EXECUTABLE can point to
a Chromium executable inside Linux. The normal launchers require neither.
