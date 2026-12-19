# Changelog

## 0.1.2-alpha (urgency and escalation)

- Escalate from terrain caution to PULL UP when a valid radar altitude and a sustained descent at flight speed indicate three seconds or less to impact, including moderate descents under 50 m/s. Preserve ship-class stopping-distance and landing/recovery gates.
- Increase PULL UP cadence as time to impact decreases; interrupt lower-priority speech, suppress redundant ground callouts, cancel cleared urgent warnings, and re-arm for a new episode.
- Add faster, pitch-preserved variants of five licensed voice recordings, keeping the originals unchanged.
- Repeat missile action reminders and confirmed critical-drive warnings while the condition persists.
- Update the simulation to demonstrate a moderate descent, escalation and recovery; add real-default regression tests and keep the packaged Windows startup gate.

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
