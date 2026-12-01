# REDLINE Sentinel

**Internal project:** T.A.C.O. (Tactical Assistance & Combat Operations)  
**Version:** 0.1.0 alpha  
**Platform:** Windows 10/11

Sentinel is a local shipboard voice companion for Star Citizen. It watches the game's experimental telemetry feed and reacts to observable system-state changes. It never modifies Star Citizen, reads its process memory, or uploads telemetry to REDLINE servers.

## Current alpha scope

- Native local read-only gRPC telemetry bridge (`127.0.0.1:2942`), with reconnect attempts every three seconds.
- Shield, hull, low hydrogen, landing gear, flight mode, power and takeoff/landing announcements.
- REDLINE Personality and Advanced Military AI voice scripts. No player names, callsigns or ranks.
- Critical warnings can interrupt routine audio; threshold crossings and cooldowns prevent spam.
- Local persistent preferences for personality, volume, chatter frequency and per-event toggles.
- Live diagnostics, announcement history and a manual simulation sequence to exercise warnings without a game connection.

**Audio status:** ElevenLabs recordings are **not included yet**. For now, the audio engine looks for `/voices/redline/<event>.mp3` or `/voices/military/<event>.mp3` and falls back to Windows/WebView system speech if absent. This is a temporary validation mechanism, not the final voice pack. The placeholders are not intended to represent either final ElevenLabs voice.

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
