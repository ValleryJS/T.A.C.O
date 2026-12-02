# Release readiness

## Build-verified baseline

- [x] v0.2.1 Windows installer CI: run 46791018493 (77 automated tests passed; npm audit zero findings).
- [x] Local gRPC client, simulation, diagnostics and decoded recording implemented.
- [x] 22-event announcement catalogue, both personality scripts, priority/cooldown engine, native MP3 playback and warning tone previews implemented.
- [x] Tray, opt-in login startup, audio output selection and signed updater code implemented.

## First usable in-game alpha gates

- [ ] Install the latest verified preview on Windows; exercise simulation, voice preview, audio routing, mute, tray open/quit and recording export/replay.
- [ ] Start Star Citizen and confirm the actual game build and local telemetry service; verify live frames while entering/leaving a vessel, taking off/landing and switching modes.
- [ ] Compare decoded percentages and state transitions with the game UI; use Diagnostics field coverage and optional local recording to identify missing fields. Do not treat unknown or absent values as false/zero.
- [ ] Verify native and fallback audio with the window visible, minimized and hidden. Native playback alone does not guarantee background event scheduling.
- [ ] Test disconnect, reconnect, ship switching and warning queue cancellation with real data.

## Distribution gates

- [ ] Confirm signing configuration in GitHub Actions (never share private signing keys). Produce signed Windows release with matching installer, signature and latest.json.
- [ ] Install one signed version, publish a newer signed version, verify in-app discovery, signature verification, upgrade and preserved settings. Unsigned preview installers are not auto-updating.
- [ ] Select authorized ElevenLabs voices; generate and listen to all 44 scripts; approve assets and pass `npm run voices:check -- --require-complete`.
- [ ] Verify native sound output, device changes, startup and uninstall behavior on Windows.
- [ ] Confirm dependency/security checks and all current CI tests pass before public stable release.

## Optional threat integration

- [ ] Find a build-specific, explicit incoming-lock and/or incoming-missile telemetry signal; validate actual semantics against the game. Do not infer this from damage or targeting readiness.
- [ ] Only after verification, wire automatic warnings and cancellation to the proven signal. Until then, warning sounds are simulation-only.

These are acceptance gates, not a numerical completion estimate. Code implementation, CI compilation and actual gameplay verification are distinct.
