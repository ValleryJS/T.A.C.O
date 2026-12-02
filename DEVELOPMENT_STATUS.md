# Development status

0.1.2 passed Windows CI (46769700495), including native tests and installer generation. 0.1.3 extends the same draft PR with diagnostics and recording/replay; new CI pending. No signed release or live gameplay verified. Prior release failed at missing signing credentials. Dependency audit findings remain open. Recordings contain normalized data, not raw protobuf, so cannot prove wire schema compatibility. Next: verify replay/export in Windows, inspect game schema, audit dependencies, improve voice queue and add verified events.
