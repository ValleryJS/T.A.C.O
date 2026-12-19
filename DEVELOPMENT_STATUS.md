# Rebuild status

0.1.1-alpha: replaces the legacy Tauri prototype on a feature branch with the Python/SC Betty base, licensed local WAV voice pack, official 5.0 schema/authentication, compatibility profile, REDLINE dashboard, simulation and privacy-filtered recorder. Existing source revision d02b715 from TurboSock retained with modifications and license notices.

Preview gates: local Linux tests including loopback gRPC, audio buffer tests, and a Tk graphical smoke test passed; 0.1.0-alpha Windows packaging passed but the delivered executable crashed at startup. The 0.1.1-alpha hotfix adds static logging import and a mandatory startup/simulation test on the actual extracted executable; this new Windows gate must pass before artifact upload. physical playback, game telemetry, signed installer/update and actual flight semantics require acceptance testing. Radar lock remains preview-only, not claimed as a live signal. No signed release is published.
