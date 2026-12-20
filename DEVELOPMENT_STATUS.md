# Rebuild status

0.1.3-alpha: replaces the legacy Tauri prototype on a feature branch with the Python/SC Betty base, licensed local WAV voice pack, official 5.0 schema/authentication, compatibility profile, REDLINE dashboard, simulation and privacy-filtered recorder. Existing source revision d02b715 from TurboSock retained with modifications and license notices.

Urgency update: moderate-descent terrain escalation, persistent missile reminders, faster licensed voice adaptations, recovery cancellation and real-default regression tests. Simulation now demonstrates caution → PULL UP → recovery. Thresholds and voice delivery require player flight-test feedback.

Missile routing update: both live profiles now use the provisional MISL severity split by default, based on the existing SC Betty hypothesis and player feedback that the combined tone fires on radar lock. Raw MISL dashboard and enum-only local diagnostics support validation; combined mode remains available. No verified independent external targeting or launch event exists in the bundled schema.

Preview gates: local Linux tests including loopback gRPC, audio buffer tests, and a Tk graphical smoke test passed; 0.1.0-alpha Windows packaging passed but the delivered executable crashed at startup. The 0.1.1-alpha hotfix adds static logging import and a mandatory startup/simulation test on the actual extracted executable; this new Windows gate must pass before artifact upload. physical playback, game telemetry, signed installer/update and actual flight semantics require acceptance testing. Radar-lock inference is enabled for flight testing, not verified as a separate live signal. No signed release is published.
