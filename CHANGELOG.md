# Changelog

## 0.1.1-alpha (startup hotfix)

- Fix PyInstaller startup crash caused by dynamically importing `logging.handlers`. Use a static import and explicit hidden-import packaging guard.
- Require the extracted Windows executable to initialize logging, open its real dashboard, process simulation frames, open the warning library, and close successfully before artifact upload.

## 0.1.0-alpha (rebuild preview)

- Rebase around SC Betty's MIT warning engine and CC BY 4.0 original audio pack.
- Add official 5.0 bearer-authenticated read-only telemetry with explicit legacy 4.10 profile.
- Add original REDLINE dashboard, telemetry meters, history, searchable sound controls, and isolated simulation.
- Add direct 5.0 hull, shield, oxygen and health warnings with original synthesized tones.
- Disable unsupported lock inference, reset on frame loss, and separate missing optional fields from zeros.
- Add privacy-filtered recordings and Windows portable preview build workflow.
