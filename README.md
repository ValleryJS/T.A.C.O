# REDLINE Sentinel

**Internal project:** T.A.C.O. (Tactical Assistance & Combat Operations)  
**Version:** 0.2.2 alpha  
**Platform:** Windows 10/11

Sentinel is a local shipboard voice companion for Star Citizen. It watches the game's experimental telemetry feed and reacts to observable system-state changes. It never modifies Star Citizen, reads its process memory, or uploads telemetry to REDLINE servers.

## Current alpha scope

- Native local read-only gRPC telemetry bridge (`127.0.0.1:2942`), with reconnect attempts every three seconds.
- Shield, hull, low hydrogen, landing gear, flight mode, power and takeoff/landing announcements.
- REDLINE Personality and Advanced Military AI voice scripts. No player names, callsigns or ranks.
- Critical warnings can interrupt routine audio; threshold crossings and cooldowns prevent spam.
- Local persistent preferences for personality, volume, chatter frequency and per-event toggles.
- Live diagnostics, announcement history and a manual simulation sequence to exercise warnings without a game connection.

**Audio status:** ElevenLabs recordings are **not included yet**. For now, the audio engine looks for `/voices/redline/<event>.mp3` or `/voices/military/<event>.mp3` and falls back to a local English Windows/WebView system voice if available. This is a temporary validation mechanism, not the final voice pack. The placeholders are not intended to represent either final ElevenLabs voice.

**Telemetry status:** The schema is a minimal, experimental subset extracted from community-documented 5.0 PTU descriptors. Star Citizen 4.10.3 LIVE and 5.0 PTU may differ. The app has not yet been validated against a running game client; fields that cannot be interpreted safely are not announced. The app does not currently detect missiles, enemies, weapons fire, location or arbitrary alerts.

## Getting started

1. Install Node.js 22+, Rust stable and the [Tauri 2 Windows prerequisites](https://v2.tauri.app/start/prerequisites/), including Microsoft C++ Build Tools and WebView2.
2. Run `npm ci`.
3. Run `npm run tauri dev` to start the desktop app.
4. Open **Overview** and use **Simulate next event** to test voice triggers without launching Star Citizen.

### Enable Star Citizen telemetry

The 4.10.3 LIVE community-documented opt-in is:

```powershell
setx GRPC_CLIENT_SERVER_ENABLED true
```

Close the RSI launcher completely, run the command, and then reopen the launcher and game. The gRPC server normally listens on `127.0.0.1:2942` after spawning into the game.

For 5.0 PTU, the earlier documented opt-in was `server.game.telemetry.enabled=1` in the PTU `user.cfg`. **Some late-November PTU builds stopped exposing the server even when configured.** This is a game-side compatibility limitation. Do not expect every 5.0 build to work.

Disable the **Ship Computer Voice** in Star Citizen's audio settings if you want to hear only Sentinel's announcements.

### Build

```bash
npm test
npm run build
npm run tauri build
```

Windows installers are produced by the GitHub Actions `Windows build` workflow, and attached to the run as an artifact if the native build succeeds. These installers are not code signed.

## Signed releases and automatic updates (v0.1.1)

Development builds and their workflow artifacts are for testing. **Only installers from the `Publish Windows release` workflow contain an enabled updater.** Those installers check GitHub Releases when Sentinel starts and offer a one-click install if a newer version is published. A manual check and release notes are available under Configuration → Software. Tauri verifies the cryptographic update signature before installing.

The source repository is public, so the signed update manifest is available without a GitHub login at:

`https://github.com/ValleryJS/T.A.C.O/releases/latest/download/latest.json`

### One-time release signing setup

1. On a trusted Windows computer with the project checked out, generate a signing key pair with `npx tauri signer generate -w sentinel-updater.key`. Follow the password prompt. **Do not commit either the private key or its password.** Back it up securely; losing it prevents existing installations from accepting future updates signed by a replacement key.
2. In GitHub, open **T.A.C.O. → Settings → Secrets and variables → Actions**.
3. Add a repository **variable** named `TAURI_SIGNING_PUBLIC_KEY` containing the generated public key text.
4. Add a repository **secret** named `TAURI_SIGNING_PRIVATE_KEY` containing the full private key text (not the local file path).
5. If the key has a password, add repository **secret** `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. If not, leave it unset.
6. Merge the reviewed project changes into `main`. Open **Actions → Publish Windows release → Run workflow**, selecting `main`.

The publish workflow checks the signing credentials, runs automated tests, sets the public verification key in the release build, generates a Windows NSIS `.exe` and signed updater artifacts, and uploads them together with `latest.json` to a public GitHub Release. It deliberately refuses to publish from feature branches. Tag names are generated from the Tauri version (`v0.1.1`, `v0.1.2`, etc.).

**For each later release:** increment and synchronise versions in `package.json`, `package-lock.json`, `src-tauri/Cargo.toml` and `src-tauri/tauri.conf.json`; merge to `main`; run the workflow. Do not rotate the signing key without a migration strategy.

Tauri update signing is different from Windows Authenticode signing. Without a trusted Windows code-signing certificate, Windows SmartScreen may still warn when a downloaded installer is first launched.

## Voice pack structure

Place approved ElevenLabs files under `public/voices/redline/` and `public/voices/military/` named with the event ID, such as `shields_critical.mp3`, `gear_down.mp3`, or `fuel_low.mp3`. Ship warning events are in `src/lib/types.ts`, and their scripts in `src/lib/rules.ts`.

Only use recordings you have permission to reproduce and distribute. No API credentials or ElevenLabs service are needed by players.

## Known gaps

- Voice pack recordings, per-device audio routing and background system tray are not implemented yet.
- Native Rust bridge has not yet been compiled in the development environment; the Windows workflow is the authoritative integration check.
- The telemetry format has no guaranteed stable API contract and may change with each Star Citizen update.
- Chatter frequency currently distinguishes quiet from balanced/talkative; more granular proactive commentary is planned after real game tests establish reliable event data.

## Development

Frontend: React + TypeScript + Vite; backend: Tauri 2 + Rust + tonic/prost. Pure rule engine tests run with Vitest.

Community research reference: [sc_make_proto](https://github.com/Purzifal/sc_make_proto), [telemetry schema research](https://gist.github.com/zolij/5191b9c4ca28c6b476bb679dca34e2a9), and [sc-telemetry-deck](https://github.com/Sokren/sc-telemetry-deck). Not affiliated with or endorsed by CIG.

## Telemetry reliability (v0.1.2)

Absent scalar fields remain unknown rather than being treated as zero. A silent stream is reconnected after 10 seconds. Simulation is isolated from live telemetry. Vessel changes reset announcement state when the vessel name changes. This is defensive decoding, not verification of the live game schema. Proto3 senders may omit default-valued scalars; such values remain unknown until the schema is verified.

## Diagnostics and recording

Open Diagnostics to see connection attempts, frame counts and connection reasons. Start recording explicitly, then stop and export JSON. Import a recording to replay normalized vessel states at recorded intervals with simulated announcements. No automatic upload or persistent recording. Limits: 30 minutes or 18,000 samples; import maximum 8 MiB. This captures decoded states, not raw protobuf data; it cannot verify unknown schema fields. Export and playback in Windows still need manual verification.

## Voice playback reliability (v0.1.4)

Higher-priority warnings interrupt lower-priority playback. Pending warnings are priority ordered, limited to four, deduplicated and discarded when stale. Cooldowns start when playback actually begins; mute and personality changes cancel affected playback. A missing recording falls back once to an available local English system voice (no remote speech services). If no suitable voice exists, audio is skipped; playback is bounded by a 20-second watchdog. Volume changes apply to media immediately and to speech synthesis on a best-effort basis. Windows CI retains an npm-security-audit JSON artifact; findings are not automatically repaired.

## Expanded event catalogue (v0.1.5)

The 18-event catalogue is defined in `src/lib/events.ts`. Hydrogen and quantum fuel warnings trigger at 25% and 10% crossings when both decoded values are present and valid. Stealth is announced on a known flight-mode transition. Talkative mode adds a shield recharge announcement at 99%; balanced omits that event, and quiet omits all routine events. The live game may omit quantum fuel or other fields; the decoder cannot invent values or guarantee compatibility. No new protobuf tags were introduced.

Vitest 5.1.2 and the CI-generated lockfile were adopted in 0.1.6; the candidate reported zero vulnerabilities. The release workflow checks for high and critical npm advisories before publishing.

## Voice library (v0.1.6)

Open Voice library to search or filter all event scripts and preview either personality without changing the configured live pack. Explicit previews can play individually muted events, but respect the master voice switch. Live announcements take priority; previews do not affect cooldowns or history. Offline previews survive game disconnects. Audio requires bundled recordings or a local English system voice. The library does not generate or download ElevenLabs assets.

## Developer voice pack workflow (v0.1.7)

Requires Node.js 22.12+ and installed npm dependencies. Only developers need ElevenLabs credentials; the installed application never calls ElevenLabs. Choose voices you have permission to use and confirm that your plan/license allows redistribution before approving recordings. The default model is `eleven_multilingual_v2`; optionally set `ELEVENLABS_MODEL_ID`.

1. Run `npm run voices:generate` for a dry run listing all scripts and character count. No API requests are made.
2. In your local developer shell, set `ELEVENLABS_API_KEY`, `ELEVENLABS_REDLINE_VOICE_ID`, and `ELEVENLABS_MILITARY_VOICE_ID` securely. Do not commit credentials or paste them into issues or chat.
3. Generate one sample with `npm run voices:generate -- --pack=redline --event=flight --execute`. To generate all missing staged clips, use `npm run voices:generate -- --execute`. API use can incur charges. Existing matching staged clips are skipped. The script does not automatically retry failed requests; review errors before restarting. Use `--force` only to deliberately regenerate an existing clip.
4. Listen to the MP3 files in `.voice-staging/voices/`. Confirm pronunciation, delivery, volume, and redistribution rights. Approve a selected clip with `npm run voices:approve -- --pack=redline --event=flight --confirm`, or approve all staged clips with `npm run voices:approve -- --confirm`. Replacing an existing approved clip also requires `--force`.
5. Commit approved MP3 and `.mp3.json` files under `public/voices/`. Never commit the staging folder or credentials. `npm run voices:check` validates approved assets; `npm run voices:check -- --require-complete` additionally requires every script in both packs. `npm run build` automatically generates the local runtime manifest. Missing assets are allowed during alpha development; malformed, stale, or unapproved expected assets fail validation.

The tool checks MP3 structure and SHA-256 hashes, not subjective delivery or complete audio decoding. The Voice Library shows bundled recording availability; a local English system voice remains the fallback. See the [ElevenLabs text-to-speech API](https://elevenlabs.io/docs/api-reference/text-to-speech/convert/) for request details.

## Desktop integration (v0.1.8)

The native notification-area icon supports Open Sentinel, Mute announcements, Resume announcements and Quit Sentinel. Left-click restores the window. Opening another instance restores the existing one instead of starting another telemetry worker. Configuration > Desktop offers opt-in close-to-tray and Windows login startup; both default off for a fresh installation. The startup control reads the OS setting and only changes it after explicit user action. The temporary tray mute is separate from the persistent master voice setting and resets on app restart; resuming cannot override a disabled master voice setting. Closing with background mode disabled exits the process. Tray initialization failure leaves normal close behavior available.

Windows WebView2 background throttling is not controlled by Tauri's backgroundThrottling configuration on Windows; the native telemetry worker remains active while hidden, but uninterrupted frontend audio/timers require manual Windows testing. Do not rely on hidden-window voice alerts until verified. The startup option must be tested with an installed executable and after updates/uninstall. The developer test command now runs Vitest only against src, followed by the Node voice tooling test suite.

## Native audio and warning tones (v0.1.9)

Configuration > Audio output selects the Windows default output or a named output device. Device changes take effect on the next playback. Ambiguous duplicate device names or disconnected selected devices cause an explicit native playback error rather than silently switching devices. Bundled recordings and warning tones use a native playback worker; missing recordings fall back to local English system speech, whose routing is controlled by Windows. Master voice mute and tray mute also stop warning previews. The native worker owns its output stream and bounds playback to 20 seconds; Windows audio, latency and device changes still require runtime testing. Event scheduling remains frontend-driven, so hidden-window alerts remain experimental.

Configuration > Cockpit warning tones contains two manual preview sounds inspired by fictional fighter cockpit warnings: radar lock and incoming missile. The tones are original synthesized cues, not recordings of real military equipment. Warning volume is independently adjustable (default 45%). Preview tests do not enter history or consume cooldowns; live announcements take precedence. There is no confirmed radar-lock or incoming-missile telemetry mapping, so no automatic combat warning is enabled. Do not treat a manual tone as a detected threat. Confirm exact telemetry semantics before integrating automatic warnings.

## Simulated threat lifecycle and field coverage (v0.2.0)

Configuration > Cockpit warning tones now offers Once and Repeat modes. Start a radar lock or incoming missile test and use Clear to stop it. Repeat mode is limited to 30 seconds; nominal intervals are five seconds for radar lock and three seconds for incoming missiles. Tests never queue missed sounds and stop on mute, leaving the panel, hiding the window, or interruption by real announcements. These are explicitly simulated warnings, not detected threats. The repetition preference is saved; the simulated threat itself is never persisted. Live threat detection is still disabled.

Diagnostics > Live decoded field coverage counts how many native vessel frames contain each currently supported normalized field, including explicit zero and false. Reset starts a fresh count. Export coverage writes aggregate counts only, without vessel names, measurements or account identifiers. The report excludes synthetic/replayed frames and cannot reveal unknown wire fields or prove live semantics. The community references in DEVELOPMENT_STATUS.md do not establish incoming lock or missile indicators for the existing decoder.

## Contextual announcements (v0.2.1)

Sentinel now has 22 events with 44 voice scripts. Context monitoring uses only the existing normalized telemetry, not inferred attacker activity. Sustained critical shield/hull reminders require 20 seconds of valid observations at or below 10%, once per observed episode. Hull deterioration requires a measured loss of at least 10 percentage points, multiple downward observations, and a hull level above the low threshold, within a rolling six-second window. Partial shield recovery requires an observed low shield level (25% or below) followed by at least three seconds at or above 50% and below full recharge. Quiet mode suppresses routine recovery commentary; individual event toggles and master mute still apply. Gaps exceeding 2.5 seconds, missing relevant data and observed vessel changes reset continuity. Replay uses recording elapsed time, not replay processing speed. Pending warnings are discarded when fresh measurements no longer support their state; already-started lines and manual previews are not interrupted by reconciliation. These thresholds are initial design defaults, not Star Citizen specifications. No live incoming radar lock or missile detection is added.

## Recording and updater reliability (v0.2.2)

Recordings are limited to 30 minutes, 18,000 samples or 8 MiB of UTF-8 JSON, whichever limit is reached first. Duplicate empty frames are collapsed; elapsed time uses the monotonic clock. The Windows application saves exports through a native JSON save dialog. Cancellation does not mark a recording saved. Discard an in-memory recording before starting another. Recordings remain in memory until explicitly exported and are not crash-persistent. Updates cannot be installed while recording or replaying, or while an unsaved recording remains. New recordings/replay are disabled once installation begins. Manual app exit can still discard unsaved memory.

Preview builds explicitly report that signed updates are unavailable and do not query the updater endpoint. Signed builds check on startup and approximately every six hours while running (subject to frontend scheduling); installation remains user-confirmed. The UI distinguishes handing an update to the installer from a verified installation. See RELEASE_READINESS.md for release gates.
