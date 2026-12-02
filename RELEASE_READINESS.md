# Release readiness

## Build-verified baseline

- [x] v0.2.2 Windows CI run 46792059338 succeeded, including tests and installer.
- [x] Local gRPC client, simulation, coverage, recording/replay, native save and updater infrastructure implemented.

## v0.5.0 candidate code

- [x] Rust live scheduler and native audio arbitration.
- [x] Native Windows SAPI fallback; bundled MP3 support.
- [x] 27 events / 54 scripts, contextual rules and vessel-specific preferences.
- [x] Native demo, first-flight setup, tray, startup and output controls.
- [x] Additional experimental instrument fields and observational RADR/MISL/HIT diagnostics.
- [x] Original radar/missile tones, manual repeat and clear.
- [x] Signed release draft validation and version consistency checks.
- [ ] v0.5.0 CI tests and Windows installer pass.

## Physical acceptance gates

- [ ] Install the candidate on Windows; exercise both script personalities, native demo, tones, selected output, mute and tray.
- [ ] Verify native and fallback playback minimized and hidden. Check that simulation exit and reconnection work.
- [ ] Start the actual Star Citizen build and confirm telemetry availability; compare field values and transitions to the cockpit. Record field coverage and optionally a local recording.
- [ ] Verify vessel transitions, missing values, fuel units, boost, VTOL and generic annunciator semantics. No claim of live compatibility until confirmed.
- [ ] Verify signed release keys and publish a reviewed signed test version. Install it once, publish a newer version and test in-app signed upgrade and settings preservation.
- [ ] Generate, listen to and approve all 54 final ElevenLabs clips with authorized voices; validate complete packs.
- [ ] Verify install/uninstall, startup, device changes, and security checks before stable publication.

## Optional incoming-threat integration

- [ ] Confirm an explicit reliable inbound signal through the actual game build and its documented schema. RADR/MISL/HIT fields are observational only, not a verified lock or launch signal.
- [ ] Implement automatic threat lifecycle and cancellation only when verified.

The user-facing application is not complete simply because its code compiles. Testing releases below v1.0 use the same signed update channel, and must be clearly labeled. Production release remains gated on actual validation.
