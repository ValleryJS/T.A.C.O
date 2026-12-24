# Roadmap

1. Verify Windows workflow, portable binary startup, settings, physical audio playback and the simulation.
2. Live flight acceptance on 5.0 and legacy 4.10; confirm actual missile annunciator behavior and quantum/ship status transitions. Tune alert thresholds from observed authorized telemetry.
3. Preserve the current Betty identity and voice pack. Validate existing telemetry warning semantics and introduce user-facing threshold controls only after live validation; expand optional original electronic cues and visual warnings without regenerating the voice.
4. Signed installer and updater migration only after Windows and signing acceptance; no signature bypass or production release before then.

5. Private Intel Network: deploy to a dedicated loopback service behind HTTPS, issue limited pilot keys, verify gate display and same-shard aggregation on real clients, validate incident semantics and moderation/rate limits. Extend route registry from verified current-version data; no unsupported tunnel states. Consider MariaDB and scaling only after pilot usage is measured.
