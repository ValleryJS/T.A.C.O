# REDLINE Sentinel

Windows shipboard voice and telemetry companion for Star Citizen. T.A.C.O. is the internal repository name. Sentinel runs locally, reads the game's local gRPC stream, and does not inject code or send game actions.

**Development milestone: v0.5.0 beta candidate.** The previous v0.2.2 Windows installer build passed. The larger native-engine refactor requires its own CI and physical Windows testing; this is not a verified live-game release.

## Install and first flight

Download a Windows installer from [GitHub Releases](https://github.com/ValleryJS/T.A.C.O/releases) when a signed release has been published. CI preview artifacts are available under [Actions](https://github.com/ValleryJS/T.A.C.O/actions); unsigned previews do not contain the updater.

1. For 4.10.3 LIVE, the community documents the opt-in command `setx GRPC_CLIENT_SERVER_ENABLED true` in Windows Command Prompt. Restart the launcher and game. For supported 5.0 PTU builds, the community documents `server.game.telemetry.enabled=1` in the PTU user.cfg. These are build-specific community instructions, not a guarantee of current game support.
2. Open Sentinel's First flight tab. Preview voice lines and the two fictional fighter-style tones. Step through the native demo in Overview. Return to live mode before playing.
3. Enter a ship and compare Sentinel's fields with the game's cockpit. Export coverage or a local recording from Diagnostics to investigate discrepancies. Test minimized and hidden-window operation before disabling the original game voice.
4. Choose a voice personality, frequency, volume, output device, optional vessel-specific mutes, and desktop behavior in Configuration.

Community schema references: [Star Citizen telemetry deck](https://github.com/Sokren/sc-telemetry-deck), [5.0.202.205 wire reference](https://gist.github.com/zolij/5191b9c4ca28c6b476bb679dca34e2a9). This project uses a narrow read-only protobuf subset. No live game session or actual field semantics have been verified by the developer in this environment.

## Features

- Native Rust live event scheduler: threshold transitions, sustained damage reminders, shield recovery, bounded priority queue, cooldowns and stale-state rejection.
- 27 events / 54 scripts in REDLINE Personality and Advanced Military AI. Per-event and per-vessel-class mute overrides. Unknown fields never imply equipment or a zero value.
- Native MP3 playback and offline Windows SAPI fallback. Both scripts are selectable; the default Windows voice is temporary, not the final two ElevenLabs voices. The selected MP3 output device applies to bundled recordings and warning tones; SAPI follows Windows speech output.
- Native tray controls, explicit quit, single instance, optional close-to-tray and Windows startup. Background playback is architecturally independent of WebView timers but still requires physical testing.
- Native demo, recording/replay, field coverage, local JSON export. The demo suppresses live warnings and ends after two minutes. Replay is a separate explicitly simulated mode. Recording is memory-only, UI-side, bounded to 30 minutes, 18,000 samples or 8 MiB.
- Experimental boost, VTOL, cooling and proximity indicators; radar altitude, vertical speed and atmospheric density are displayed as raw values when available. RADR/MISL/HIT annunciator enums are recorded for investigation only.
- Original radar-lock and incoming-missile test tones with independent volume and bounded repeat mode. **Automatic incoming-threat detection is not enabled.** No reliable inbound event has been established.
- Signed update checks on startup and approximately every six hours, one-click installation with recording guards.

## Developer setup

Requires Windows 10/11, Node.js 22.12+, Rust stable and the Tauri Windows build prerequisites (MSVC and WebView2).

```powershell
npm ci
npm test
npm run release:check
npm run build
cargo test --manifest-path src-tauri/Cargo.toml
npm run tauri dev
npm run tauri build
```

The Windows CI workflow builds on pull requests, main and manual dispatch, not every intermediate feature-branch commit. It tests frontend, tooling and Rust, records npm audit, and uploads an unsigned installer. The native catalogue mirrors the frontend catalogue and a test checks that they remain identical.

## Approved voice packs

Only developers need ElevenLabs credentials. Never include API keys in the installed app or repository. Choose voices with appropriate rights for redistribution.

- `npm run voices:generate` lists the scripts and character count without API calls.
- Set `ELEVENLABS_API_KEY`, `ELEVENLABS_REDLINE_VOICE_ID` and `ELEVENLABS_MILITARY_VOICE_ID` in your local developer environment. Optional `ELEVENLABS_MODEL_ID` defaults to `eleven_multilingual_v2`.
- Generate one sample: `npm run voices:generate -- --pack=redline --event=flight --execute`. Generate all: `npm run voices:generate -- --execute`. This can incur charges.
- Listen to the files in `.voice-staging/voices/`. Confirm voice quality and redistribution rights. Approve with `npm run voices:approve -- --confirm` (or use pack/event filters). Replacing existing clips requires `--force`.
- Commit only approved MP3 and matching metadata under `public/voices/`. Run `npm run voices:check -- --require-complete` to validate all 54 recordings. The build prepares the manifest automatically.

The validator checks file structure and content hashes, not subjective delivery or complete decoding. No approved ElevenLabs recordings are bundled yet.

## Signed releases and updates

On a trusted local developer machine after `npm ci`, run `npx tauri signer generate -w sentinel-updater.key`. Preserve the private key and password securely; do not commit them. In repository Settings > Secrets and variables > Actions, configure:

- Repository variable `TAURI_SIGNING_PUBLIC_KEY`: full contents of the public key file.
- Repository secret `TAURI_SIGNING_PRIVATE_KEY`: full contents of the private key file.
- Repository secret `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`: matching password if used.

Use the same signing key for future updates. After review and Windows runtime verification, run **Publish Windows release** from main and confirm publication. The workflow tests, audits, builds a signed draft, checks the installer/signature/manifest consistency, and publishes only after those checks pass. Existing tags/releases are not overwritten. A failed draft must be inspected before retrying. Stable versions require complete approved voice packs. Signed testing versions below 1.0 are published on the same update channel as stable versions (the GitHub latest endpoint); they are explicitly labeled testing releases. A signed updater does not imply Windows Authenticode signing.

The actual signed installation and upgrade still need a Windows acceptance test. CI preview installers are deliberately not auto-updating.

## Verification

See [RELEASE_READINESS.md](RELEASE_READINESS.md) and [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md). Do not describe the application as fully functional in-game until actual telemetry, audio, background operation and signed installation are validated. Never treat a generic annunciator as verified incoming radar lock or missile detection.
