# One installer and complete application releases

**Proposed design, 3 December 2026.** The historical packages still use their bundled application on a fresh Windows Dev installation. This document changes no installed software.

## Two catalogues serve different purposes

| Catalogue | Purpose | Where it belongs |
| --- | --- | --- |
| Release catalogue | Identifies available versions, compatibility, package sizes, trusted checksums and release notes | Online, checked when setup starts and when the app checks for updates |
| Lucy command catalogue | Describes the controls, readings and help supported by a particular application | In the complete versioned application package |

Keep both catalogues out of the installer. A new command that needs application code ships with that code. Changes to release listings alone can take effect without replacing the installer.

## What the user should experience

The installer first retrieves the current release catalogue for the chosen channel. It shows the latest compatible version and its download size. A fresh installation and an existing app upgrading to that version receive the same complete application package. Neither path depends on intermediate releases. Stable and Dev stay separate.

The Windows installer can keep its own version number. Replace it when setup itself changes, such as when platform support, trust verification, prerequisite handling or recovery changes. An application or Lucy update alone should leave the installer unchanged.

If the catalogue is unreachable, show a clear retry message. If the installer is too old, explain which installer version is required. Never silently select a stale bundled version. On a failed update, preserve the last working application and the user's workspace. Check compatibility before changing persistent data. An application rollback alone cannot undo a data migration.

## How to make each release auditable

1. Record the source commit, version, release notes, license, versioned citations and test results in GitHub. Identify skipped versions and historical packages separately.
2. Publish a complete application with its matching Lucy catalogue. Record the package byte length, SHA-256, supported platforms, minimum installer version, catalogue version and source revision.
3. Authenticate the catalogue and verify the application bytes before installation. A checksum served beside an untrusted download cannot establish who published it.
4. Test a clean install using the previously published installer and an upgrade that skips at least one version. Compare the resulting application and Lucy catalogue versions. Check retry, rollback, citations and workspace preservation.
5. Verify the public listing independently. Confirm that the installer and in-app updater select the same package. Report the release URL and test limits. Preserve historical records when a release is withdrawn.

The release catalogue can be generated from GitHub release metadata. Keep one authoritative publication record. If a separate signed index is introduced, identify its source revision and verify it against the published assets.

## Transition

Existing Windows bundles can contain a fixed application version. Changing the online list alone cannot change that behavior. The transition needs one updated installer and a clearly labelled permanent download location. Keep the prior installation path documented as historical behavior.

The current in-app update checks for a complete application wheel. It can update required Python dependencies. A normal application update leaves the separately installed components and the Windows launcher in place. A coordinated update is a separate choice.

The [proposed release visibility check](https://github.com/crackberryq/Bactologix/commit/4d49014a69f6f048d43a927e07ea24c376b066f8) still expects version-specific Windows assets. Before adopting a persistent installer, change that check to validate the independent installer reference and compatibility range. Otherwise it would incorrectly reject releases that reuse the installer.
