# Roadmap

The former incremental 0.2.x–0.5.x engineering milestones are consolidated into v0.5.0, a beta candidate. The remaining work is driven by actual release acceptance rather than arbitrary version bumps.

- v0.5.x: CI fixes and real Windows/game verification; complete and approve voice packs; establish signed installation and upgrade.
- v0.9.x: regression and release candidate testing; any corrections demonstrated by live telemetry. Enable automatic radar/missile warnings only if actual game telemetry supports reliable inbound events.
- v1.0.0: stable public release after RELEASE_READINESS.md gates pass.

Do not invent unsupported telemetry fields, bypass update signatures, or claim runtime verification from CI alone.
