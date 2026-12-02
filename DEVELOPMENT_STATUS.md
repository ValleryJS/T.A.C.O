# Development status

**Baseline:** v0.2.2 merged in PR #12; Windows run 46792059338 completed successfully, including frontend tests/build, Rust tests and installer generation.

**Current:** v0.5.0 beta candidate on feat/sentinel-v0.5.0. Consolidated native live event scheduler, offline SAPI fallback, queue arbitration, native test scenario, five additional events (27 total, 54 scripts), expanded experimental instruments, raw radar/missile/hit indicators, per-vessel-class mute profiles, first-flight guide and signed release asset validation. Native and frontend event catalogues are checked for parity. The native engine now takes live frames directly from the Rust telemetry worker; preview/replay remain explicitly isolated. Diagnostic capture and coverage are still collected on the frontend and may be affected by WebView throttling. No paid audio generated.

**Verification:** new Windows CI pending. Actual native Windows speech/audio/device playback, hidden-window timing, live game compatibility and field semantics, signed updater installation, final ElevenLabs voice packs and actual inbound-threat detection remain unverified. No new release published during this cycle. Signing configuration was previously missing and its current status is unknown.

**Next gates:** inspect current CI, fix any failures, test a real Windows installer and native demo, capture live field coverage with the game, confirm the signed release workflow, then verify an upgrade from one signed version to another. Generate and approve the authorized final voices. Do not invent radar/missile trigger semantics from RADR/MISL/HIT. See RELEASE_READINESS.md.

This is a larger engineering milestone, not a claim that runtime testing or external production prerequisites are complete.
