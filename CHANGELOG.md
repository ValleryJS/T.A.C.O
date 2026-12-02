# Changelog

## 0.5.0 (beta candidate, unreleased)
- Consolidated several planned milestones: native live rules, contextual monitoring and queue arbitration, native local Windows SAPI fallback, native demonstration, vessel profiles, first-flight setup, expanded telemetry and release validation.
- 27 events and 54 voice scripts; both native and frontend catalogues are checked for parity.
- Expose VTOL, boost and generic cooling/proximity indications and raw environmental measurements. Record RADR/MISL/HIT for verification only; automatic inbound threat detection stays disabled.
- Correct vessel continuity across unrelated stream envelopes, seat exit and stale data. Native demo automatically returns to live after two minutes.
- Local-only fonts and WebView production CSP; version/signature-manifest checks and signed draft validation before publication.
- CI no longer builds every intermediate feature-branch commit. Live Windows/audio/telemetry and signed updates still need acceptance testing.


## 0.2.2 (unreleased)
- Recording limits now enforce exact UTF-8 size, monotonic elapsed time and expiry even during silence.
- Native JSON save dialog for telemetry and aggregate coverage; explicit save/cancel feedback, saved status and confirmed discard.
- Prevent replacing an existing unsaved recording or installing an update while recording/replaying or holding unsaved data.
- Distinguish unsigned CI previews from signed update-capable builds, check every six hours when appropriate, and ignore stale download callbacks.
- Additional capture, export and update-manager regression tests.
- v0.2.1 Windows CI verified: 67 frontend + 3 Node + 7 Rust tests passed, zero npm audit findings, installer artifact generated.


## 0.2.1 (unreleased)
- Fixed unused PreviewStatus import blocking the v0.2.0 production build.
- Added contextual monitor with sustained critical shield/hull reminders, measured hull deterioration and partial shield recovery (22 events / 44 scripts).
- Context resets on telemetry gaps, missing relevant fields, vessel changes and simulation boundaries; replay uses recorded elapsed time.
- Reconcile pending state warnings against fresh telemetry before playback, without interrupting an already spoken line or manual preview.
- Added contextual and queue reconciliation regression tests. No new protobuf fields or live incoming-threat detection.


## 0.2.0 (unreleased)
- Added single-shot and repeating manual radar-lock and incoming-missile simulations, explicit clear control and 30-second repeat limit.
- Tests stop on mute, panel exit, visibility changes, playback errors or interruption by a real announcement. Repetition never queues missed warnings.
- Added live decoded field coverage with reset and local aggregate-only JSON export; zero/false are distinguished from absent values.
- Preserved simulation repetition preference and added regression tests.
- No automatic incoming-threat mapping added: published community documentation does not establish a reliable inbound signal.


## 0.1.9 (unreleased)
- Native Rodio/CPAL audio worker for bundled MP3 voice recordings and synthesized cockpit sounds.
- Persistent output-device selection and separate warning-tone volume.
- Two original fighter-inspired manual test tones: radar lock and incoming missile. No unverified live threat detection.
- Manual audio previews never interrupt live announcements or consume event cooldowns.
- Native cancellation, bounded playback, session tray mute and explicit output errors.
- Added regression tests for tone sample bounds, preview priority and audio settings.


## 0.1.8 (unreleased)
- Fixed CI test discovery: Vitest runs frontend tests separately from the Node voice tooling suite.
- Native tray with open, temporary mute, resume and explicit quit controls.
- Opt-in close-to-tray and Windows login startup; single-instance protection.
- Temporary mute respects the saved master voice preference and resets on restart.
- Native close-policy regression tests; tray initialization failure leaves normal window closing available.
- Hidden WebView2 audio remains experimental and requires Windows runtime testing.


## 0.1.7 (unreleased)
- Developer-only ElevenLabs generation with dry-run default, selective generation and separate staging.
- Explicit approval after listening and confirming redistribution rights; no credentials included in the application.
- Audio header/size and script/audio SHA-256 checks, generated build manifest and optional completeness gate.
- Voice Library shows per-personality recording counts and per-event bundled/fallback status.
- Added asset tooling and manifest regression tests. No paid recordings generated yet.
- Verified v0.1.6 npm audit artifact: zero reported vulnerabilities.


## 0.1.6 (unreleased)
- Adopted Vitest 5.1.2 and the registry-generated candidate lockfile; candidate installation reported zero vulnerabilities and 39 tests passed.
- Fixed unused EventId import that prevented v0.1.5 production compilation.
- Added searchable voice library, priority filters and independent personality previews.
- Live announcements interrupt previews; previews never consume cooldowns or enter history.
- Preserved offline previews during telemetry reconnection; six preview regression tests added.
- Removed temporary dependency migration job and added audit, frontend and native verification to the release workflow.


## 0.1.5 (unreleased)
- Centralized event labels, priorities, and voice scripts in one catalogue (18 events).
- Critical hydrogen, low/critical quantum fuel, stealth mode, and talkative-only shield recharge announcements.
- Reject out-of-range percentage values and preserve per-event mute preferences.
- Supersede queued low fuel warnings with critical warnings.
- Add regression tests and an isolated Vitest dependency migration candidate in CI. The installed dependency tree is unchanged until the generated lockfile passes review.

## 0.1.4 (unreleased)
- Cancellation-safe voice playback; stale callbacks cannot advance a newer warning.
- Priority-ordered, bounded queue with duplicate and stale warning suppression.
- Cooldowns start on actual playback, using a monotonic clock.
- Immediate mute and personality changes; best-effort active volume changes.
- Local-only English speech fallback, with one attempt and a 20-second watchdog.
- Replay waits for final queued audio to finish.
- Windows CI retains npm security audit reports and cancels superseded builds.
- Added voice engine regression tests.

## 0.1.3 (unreleased)
- Diagnostics tab with connection reasons, frame counts and timestamps.
- Opt-in bounded local JSON recording and timed replay.
- Regression tests for capture validation and limits.

## 0.1.2 (unreleased)
- Preserve missing telemetry fields and reject invalid speed values.
- Reconnect stalled streams; clear stale vessel state.
- Isolate simulation from live data and reset on named vessel changes.
- Add native tests to Windows CI and regression tests for missing values.
- Remove internal project expansion from user-facing header.

## 0.1.1
- Signed updater and manual GitHub release workflow.

## 0.1.0
- Initial telemetry, simulation and announcement engine.
