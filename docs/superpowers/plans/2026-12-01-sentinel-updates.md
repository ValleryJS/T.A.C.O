# Sentinel Updates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add signed GitHub Releases and a Windows in-app updater to Sentinel v0.1.1.

**Architecture:** A React update manager wraps Tauri's updater plugin. Production builds inject a public signing key from GitHub Actions variables, sign bundles using a private key secret, and use the GitHub `latest.json` release endpoint.

**Tech Stack:** React, TypeScript, Vitest, Tauri 2 updater, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-01-sentinel-updates-design.md`

## Global Constraints

- Do not commit update signing private keys or passwords.
- Release is manual, from `main`, and signed; preview builds have updater disabled.
- Public updater endpoint is `https://github.com/ValleryJS/T.A.C.O/releases/latest/download/latest.json`.
- App version is `0.1.1` across manifests.

## Review Focus

- No release exists yet: updater displays an error, never claims up to date.
- Signature mismatch: installation fails visibly, never claims success.
- Repeated update clicks cannot start overlapping install operations.
- Private signing key cannot enter commit or workflow logs.
- Source branch builds must never publish a release.

---

### Task 1: Update state management

**Files:** `src/lib/update-manager.test.ts`, `src/lib/update-manager.ts`.

**Interface:** `new UpdateManager(fetcher)` with `check`, `install` and observable status.

- [ ] Write test for no update, network error, available metadata, install failure and overlapping checks.
- [ ] Observe missing implementation errors.
- [ ] Implement pure manager with exclusive operations and download progress.
- [ ] Run Vitest and verify green.
- [ ] Commit.

### Task 2: Desktop updater and interface

**Files:** `src/App.tsx`, `src/UpdatePanel.tsx`, `src/updater.css`, `src-tauri/src/lib.rs`, `src-tauri/Cargo.toml`, `src-tauri/capabilities/default.json`, `src-tauri/tauri.conf.json`.

**Interface:** check on startup and manual trigger; one-click signed update install.

- [ ] Integrate plugin and UI; make preview mode explicit.
- [ ] Test typecheck and production frontend build.
- [ ] Commit.

### Task 3: GitHub release workflow and setup

**Files:** `.github/workflows/release.yml`, `.gitignore`, `README.md`, version manifests.

**Interface:** manual main-branch release builds with `TAURI_SIGNING_PRIVATE_KEY` secret and `TAURI_SIGNING_PUBLIC_KEY` variable.

- [ ] Configure signed NSIS release generation and latest.json via tauri-action.
- [ ] Document key generation, GitHub settings and release sequence.
- [ ] Verify tests, frontend build and workflow/static configuration.
- [ ] Publish feature branch and update PR; await GitHub CI and signing credentials before production release.
