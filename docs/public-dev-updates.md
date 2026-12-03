# How to tell whether a Dev update is available

A development version can skip numbers. The updater checks the published assets for each version independently. A successful test, source commit or private package cannot establish that users can see an update.

For a Dev release, the final reporting step checks the same public GitHub listing and wheel selection rules as the desktop updater. It compares the public release ID, asset ID, size and SHA-256 with the receipt. It also checks that both Windows downloads have the expected names, URLs, sizes and digest metadata.

If GitHub is still refreshing the list, the check repeats the read for up to four more attempts. It never retries an upload. A failed check means publication remains unverified. The release may already exist.

Record the exact version and public release link when reporting an available update. Identify any testing limits separately. Listing checks cannot establish that a particular computer has installed the update.

To recheck an existing version without changing anything, use the read-only command below in the project environment.

```
python scripts/verify_public_dev.py 0.1.0a173.dev1
```
