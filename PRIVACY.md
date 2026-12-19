# Privacy and diagnostics

SENTINEL reads local Star Citizen telemetry for audio/visual warnings. The desktop app does not upload data or use advertising/tracking. The passphrase is held in memory while connected; it is not saved, printed or included in recordings. All sessions are read only. The local protocol is gRPC and traffic is restricted to loopback; do not expose the port to other machines.

Local data: per-warning mute and volume (`ui_state.json`), warning/connection diagnostics (`logs/sentinel.log`, rotated to at most three ~2 MB files), optional diagnostic recordings (`Recorder/`). Recordings contain game-state, flight, vehicle, weapon, power and relevant player vital readings but omit player name, economy, contracts, named locations and quantum destination. Vehicle class and timing can still reveal gameplay context. Recording is off by default, never uploads automatically, and is stopped on disconnect or closing the app. You may manually delete these files after exiting. Review diagnostics before sharing.

Support: https://github.com/ValleryJS/T.A.C.O/issues. For sensitive matters contact the repository owner privately. Never post live credentials or personal telemetry in a public issue. Report game-interface security issues through RSI Support. This project is independent, not supported by RSI/CIG.
