# Sentinel v0.1.1 Release and Update Design

## Intent

Allow REDLINE members to install Sentinel once using a Windows NSIS `.exe` and upgrade in-app when a newer public GitHub Release is published.

## Decision

The previously private T.A.C.O. repository is now public, so use its public GitHub Releases rather than a second releases repository or a REDLINE web server.

## Requirements

- Tauri 2 updater with mandatory signature verification; never bypass signatures.
- Check automatically when the app launches; show update availability and release notes; install only when the user clicks Install.
- Manual Check for Updates under Configuration, with progress and actionable error text. Prevent duplicate overlapping update operations.
- A manually triggered GitHub Actions workflow on `main` builds an NSIS installer and signed update files, then publishes `latest.json` to a public release.
- Signing private key and optional password are GitHub Secrets, never committed. The public verification key is a repository Variable, injected into the release build.
- Preview builds remain usable before signing keys have been configured but do not claim auto-update functionality.
- All four version strings (`package.json`, lockfile, Cargo and Tauri config) must be updated for a release.

## Tradeoffs

- A public release endpoint is simple and free, but requires users to reach GitHub.
- The updater signing key must be securely retained for the lifetime of the app.
- Updater signatures do not eliminate Windows SmartScreen prompts for unsigned first-run `.exe` installers.
- No production release can be published until the repository owner configures the signing credentials and the work is merged to `main`.
