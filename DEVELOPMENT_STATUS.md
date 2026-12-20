# Rebuild status

0.1.4-alpha: replaces the legacy Tauri prototype on a feature branch with the Python/SC Betty base, licensed local WAV voice pack, official 5.0 schema/authentication, compatibility profile, REDLINE dashboard, simulation and privacy-filtered recorder. Existing source revision d02b715 from TurboSock retained with modifications and license notices.

Urgency update: moderate-descent terrain escalation, persistent missile reminders, faster licensed voice adaptations, recovery cancellation and real-default regression tests. Simulation now demonstrates caution → PULL UP → recovery. Thresholds and voice delivery require player flight-test feedback.

Missile routing update: player flight testing confirmed MAJOR_ON during lock-only and MAJOR_FLASHING during active missiles. The default steady/flashing split is applied to both profiles and the exact prior default migrates in memory. Minor states remain provisional; 4.10 live behavior remains unverified. Raw MISL dashboard and enum-only local diagnostics remain available; combined mode is available. The protocol does not document independent lock/launch events.

Preview gates: local Linux tests including loopback gRPC, audio buffer tests, and a Tk graphical smoke test passed; 0.1.0-alpha Windows packaging passed but the delivered executable crashed at startup. The 0.1.1-alpha hotfix adds static logging import and a mandatory startup/simulation test on the actual extracted executable; this new Windows gate must pass before artifact upload. physical playback, game telemetry, signed installer/update and actual flight semantics require acceptance testing. Major-state meaning was validated by the player in their live test, not independently by this environment. No signed release is published.
