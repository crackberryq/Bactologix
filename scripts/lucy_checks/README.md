# Lucy interface checks

Run these from the project root in a development test environment with the project, Streamlit, pytest, Playwright and Chromium installed. Use matching application metadata. Set BACTOLOGIX_BROWSER_EXECUTABLE if Chromium is installed outside Playwright.

```sh
PYTHONPATH=src python scripts/lucy_checks/verify.py --reads
PYTHONPATH=src python scripts/lucy_checks/verify.py
```

Both checks use a temporary empty workspace. They substitute model transports. The second simulates resource pressure and uses a one-second recovery delay. The scripts print the temporary evidence directory. No real cloud key is needed. These tests cannot assess model quality, real hardware contention or screen-reader speech.
