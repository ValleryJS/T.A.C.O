# REDLINE SENTINEL

**Integrated spacecraft warning and annunciation system for Star Citizen** · v0.1.10-alpha rebuild preview

SENTINEL is a read-only cockpit assistance tool based on TurboSock's SC Betty. The rebuild replaces the original control window with a REDLINE-branded dashboard, a searchable warning sound library, authenticated telemetry configuration, a local recorder and an isolated simulation. It keeps the original fully offline voice clips and two-layer mixer. No ElevenLabs API or Stream Deck is required. Critical calls use tighter, pitch-preserved versions of the existing voice. Terrain can escalate to PULL UP from measured time-to-impact even below the original fast-dive threshold; the cadence accelerates as impact approaches. A confirmed audible PULL UP suppresses redundant terrain/sink-rate/gear callouts, and stops when the danger clears. Landing protection and unknown-altitude checks remain active. Missile action reminders continue until the incoming indication clears.

## Run on Windows

**Source preview:** install [64-bit Python 3.12](https://www.python.org/downloads/), extract the source archive, and run `Install and Launch.bat`. It creates a local virtual environment and installs the pinned dependencies. Then use `Launch SENTINEL.bat`. Alternatively:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe launcher.pyw
```

The Windows GitHub Actions workflow builds an unsigned portable preview ZIP (not a signed installer or a production release), extracts the archive into a temporary directory, launches its executable, and verifies the dashboard and simulated telemetry before upload. Extract an artifact into a writable folder and run `REDLINE SENTINEL.exe`. No Python installation is needed for a successful frozen build.

### Updates (portable Windows preview)

From 0.1.6-alpha onward, SENTINEL checks the public GitHub preview channel in the background on startup. Open **Updates** to check manually. A newer verified preview enables **Download + install** while disconnected; confirm to download, close, replace the installation and restart. The app checks the ZIP size and SHA-256 from the official GitHub release API. The preview is **unsigned** (this is not independent publisher signing). The helper stages the verified archive in the installation's parent directory and keeps the previous directory as `REDLINE SENTINEL.backup-…`, restoring it if replacement fails. It preserves UI volume/mutes, recordings, logs, compatible TOML customizations and the per-user DPAPI passphrase. The old directory retains additional custom files; new packaged defaults take priority for retired or obsolete settings. Keep the installation in a writable dedicated folder; no administrator privileges or execution-policy bypass are required.

Older builds lack the updater and must install 0.1.6-alpha once. GitHub Actions publishes an unsigned **prerelease** after tests and extracted executable/update smoke tests, only from the development branch. Existing released versions are never overwritten by the workflow. Use a new version number in `betty/version.py` for each release. Source/Linux runs do not self-update or store telemetry secrets. Internet failures do not stop the cockpit application.

### Star Citizen 5.0 (default)

1. In your installed game's `user.cfg`, add `server.game.telemetry.enabled = 1`.
2. Fully restart the game and RSI Launcher.
3. In the game, go to **Options > Comms**, copy the telemetry passphrase. Paste it into SENTINEL's **Connection** page, select `5.0`, port `2942`, and choose Connect.
4. Spawn into the game. A green LIVE indicator means real frames are arriving. Authentication errors explicitly ask for a new passphrase. No command-trigger setting is necessary. The **Remember passphrase on this Windows account** option saves it using current-user Windows DPAPI encryption in `%LOCALAPPDATA%\REDLINE\SENTINEL\telemetry.dpapi`; it is restored into the masked input on startup. Uncheck or choose Forget saved passphrase to remove it. No plaintext fallback, no passphrase in settings, logs, recordings, update requests or Git.

5.0 uses the official [StarDeck protocol](https://github.com/cig-oss/sc-stardeck-plugin/tree/main/crates/sc-telemetry-proto/proto/sc/game/telemetry/v1), via only `TelemetryStream`. The client connects exclusively to localhost, disables HTTP proxying for gRPC and does not inject, read game memory or send commands. No game files are modified by SENTINEL.

### Legacy 4.10

Select `4.10`, set the Windows user environment variable `GRPC_CLIENT_SERVER_ENABLED=true`, fully restart the game and launcher, then connect without a passphrase. Includes the 4.10.201.48085 descriptor from the original application. This is a compatibility profile, not a guarantee of continued support on later builds. Do not mix 4.10 and 5.0 descriptors: wire field numbers changed.

## Desktop readiness and settings

- **Settings:** automatic connection on launch (default on when a valid saved passphrase is available, or the last configured legacy profile is selected), optional close-to-tray, explicit minimize and exit. The tray keeps the app and warnings running; Exit actually closes the session. A rejected passphrase stops automatic retries. Disconnect stops the current session.
- **Audio output:** choose a stereo-capable playback endpoint by host API and device name. Refresh and apply while disconnected. Unavailable saved devices fall back to the system default on launch if possible. Verify actual playback with the pre-flight test tone; the app does not claim that a connected stream is audible.
- **Pre-flight:** check actual telemetry status, audio-stream readiness, configured WAV files and an isolated simulated warning-engine run. The offline test tone requires manual confirmation. Simulation is never labeled live.
- **Experimental malfunction warnings (5.0):** opt in from Settings while disconnected. Six distinct original tones indicate sustained MAJOR power, cooling, radar/sensors, shields, weapons and quantum drive annunciators from CIG. Unknown, OFF and MINOR do not trigger them; quantum travel suppresses the quantum caution. Live meanings and timings require player confirmation. The warning library allows preview even when the experiment is disabled. Legacy 4.10 is unchanged.
- Non-secret desktop preferences (`preferences.json`) are stored locally and preserved by the updater. No secret is written there.

## Performance

During live or simulated operation the warning engine keeps its 50 ms heartbeat. The dashboard renders at up to 10 Hz; no periodic dashboard rendering occurs when minimized or hidden in the tray. Unchanged values and event lists are not redrawn. Inactive polling slows down to 150 ms. Logical telemetry fields are cached only for the current frame/tick, and availability checks run again when fields disappear or return. Telemetry processing, confirmation thresholds and warning priority remain unchanged.

Critical clips are warmed before the session and retained within a 24 MiB decoded-clip cache. Silent audio callbacks write directly to the output buffer. If a selected audio stream is unavailable, SENTINEL retries that same endpoint in a background worker, preserving the warning engine and configured volume/mutes. An active warning loop can resume when output returns; past voice callouts are not replayed. Actual device recovery depends on the Windows driver, and you can still select another output while disconnected.

**Performance** displays local process CPU (100% equals one logical core), working-set RAM, live telemetry frequency, received/processed and dropped/stale frames, queue depth, latest frame dispatch delay, estimated audio output latency, output underruns and cache size. These are app metrics, not game FPS or physical acoustic latency; unknown readings remain blank. No metrics are sent anywhere.

Run `python scripts/benchmark_performance.py --seconds 4` on a graphical desktop to compare synthetic performance. The benchmark uses fake live audio, a deterministic simulation and in-memory audio callbacks without a physical output device. See DEVELOPMENT_STATUS.md for the measured comparison; verify in-game performance on player hardware separately.

## SENTINEL INTEL (5.0 / Windows)

The Intel page enables a separate **native Windows click-through overlay**, active while StarCitizen.exe is the foreground window, quantum travel is confirmed by official state/travel-only fields, or the pilot is in a verified gateway location hierarchy. A named destination is not required. Use Star Citizen in **borderless or windowed mode**; exclusive fullscreen can bypass desktop composition. No DLL injection, DirectX hooks, input capture, game commands, or game memory access. The panel follows the game's client rectangle (including secondary monitors), hides on Alt-Tab, end of relevant quantum/gateway context, telemetry timeout, disconnect or exit, and never activates itself. It remains enabled while SENTINEL is in the tray. Choose a top, middle or bottom position on either side, scale, and opacity on the Intel page; **Preview overlay (30s)** shows a clearly labeled synthetic example over SENTINEL or the focused game. The preview does not require game telemetry or modify alerts. During an active jump live intel takes priority. The topmost position is refreshed without activating the panel; a narrowly matched game caption is used only if process-name inspection is blocked.

The CIG 5.0 descriptor exposes `vehicle.state.quantum_travel.destination`, optional remaining distance and ETA while traveling, and `game.debug.shard_id` / `shard_name`. Enable **Game Telemetry Debug Info** in Options > Comms or set `server.game.telemetry.debug.displayinfo = 1` in user.cfg. No game actions need to be enabled. The Intel page displays the exact current shard ID and name when provided (a shard is not an individual dedicated server). If the destination is absent, the panel explicitly says so. A last reported target is retained and labeled only across uninterrupted explicit alignment-to-travel or traveling frames with matching session context. Explicit inactive travel clears the quantum panel, unless the current location is a verified gateway. Loading or disconnected/stale data clears the panel. The Intel tab preserves the last quantum and preview results for troubleshooting. A Windows submission is not proof of actual game visibility; exclusive fullscreen can still obscure independent desktop windows. Legacy 4.10 continues with its existing warning functionality.

### Phase 0: jump-point diagnostic test

Connect with the 5.0 profile and enable **Game Telemetry Debug Info** in Options > Comms. In **Intel > Jump-point diagnostics**, select **Start jump capture** *before selecting a jump point*. Quantum to the gate, approach it, use the jump drive, and wait until the destination system loads. Return to SENTINEL, select **Stop jump capture**, then **Save report…**. The resulting JSON is intended for private review; inspect it before sharing. Capture continues when SENTINEL is minimized or the telemetry stream temporarily stalls/reconnects; explicitly disconnecting stops it but retains the report until the app exits. It is not available in simulation or legacy 4.10.

The report deliberately records only documented current location hierarchy and target IDs/display names, game/quantum states (including loading), numeric travel progress, quantum annunciator/master mode, discrete event types, and connection/freshness transitions. Relative elapsed times and per-capture shard aliases replace absolute timestamps and raw shard IDs/names; the same alias means the same ID was reported within that capture, not a guarantee of server continuity during missing telemetry. A null means a field was absent or invalid; current location is never treated as destination. The buffer stops at 45 minutes or 2,048 entries (or 64 unique shard IDs). It captures meaningful transitions and samples continuous progress every five seconds; it does not retain raw frames. No automatic upload or storage; export only after stopping. **Save before closing or updating SENTINEL.** A jump tunnel event and interstellar target are not directly documented by CIG, and no dedicated tunnel state was observed in the two player captures. System hierarchy and exact gate IDs were present before the recorded transition; the captures both began at a gate, so target availability during the earlier approach remains unverified.


Select **Download / refresh catalogue** to explicitly request a bulk public [UEX API 2.0](https://uexcorp.space/api/documentation/) location catalogue. It requests all live systems and each system's public stations, cities, outposts, planets and moons, not the current destination or shard. Cached public location details (monitoring, armistice, authority, services, pad sizes when available) are matched locally by exact display name or explicit alias; ambiguous or unmatched names remain unknown. UEX and CIG IDs are not assumed equivalent. Data older than seven days is labeled stale. The cache is kept if downloads fail and preserved during updates. Catalogue download is manual, off the telemetry thread; no API key or player telemetry is submitted. The cache may not cover every game patch or localized destination.

**Phase 1: gateway intelligence and private Intel Network pilot.** SENTINEL recognizes the two 5.0 gate IDs confirmed by the player's tests: Stanton's `RR_JP_StantonMagnus` leads to Nyx and Nyx's `RR_JP_NyxCastra` leads to Stanton. The internal names cannot be interpreted literally. The overlay displays mapped target system and exit gateway while the actor is in the known gate area or the exact gate record is a reported quantum target. A system change suppresses a reverse route until leaving that gate area or reporting a new gate target; gaps/reset remove session context. No claim is made that a tunnel is active, completed, or canceled. Unknown gate IDs and other routes stay unmapped. Gate-target-during-quantum behavior remains provisional.

The pilot service is in [intel-server](intel-server/README.md). From 0.1.13-alpha, aggregate risk lookups are public and enabled by default, using the configured HTTPS API origin (default `https://sentinel-api.redline-arsenal.net`). There is no key requirement for receiving risk, and lookup requests never contain a reporting key. Disable **Retrieve risk automatically** under **Intel > Intel Network** to stop network lookups and contributions; this choice is persisted. An alternate API origin can be explicitly applied and persisted. Changing the origin clears any contribution key. Reporting sustained **major** MISL steady/flashing episodes is separately opt-in and requires an individually issued reporting key. No reports are sent in simulation, legacy profile, stale/disconnected sessions, or without a shard and current system. Reporting keys and consent are session-only; reporting is off at every launch. The operator must update the backend to 0.1.13-alpha before keyless lookups work against an existing 0.1.12-alpha deployment. The app hashes the shard identifier consistently and requests aggregate risk by destination system and exact location/exit-gate ID. Requests are on a bounded worker, no redirects, short timeouts, refreshed at 15 seconds and discarded after 30 seconds; no cached risk reused across scopes. The local overlay and warning engine still work with lookup disabled or the API unavailable. No data equals **UNKNOWN**, not safe. Threat levels are inferred from recent pilot reports, not a CIG enemy radar feed; uncorroborated reports remain elevated and multiple separately issued credentials are required for higher levels. No production service or public enrollment is included. The optional [administrator portal](intel-server/README.md#administrator-key-portal-optional-recommended-for-the-operator) issues, lists and revokes contribution credentials via a separately bound HTTPS admin route; it is disabled by default and does not change public lookups. Native overlay tests use a surrogate desktop window; actual gateway overlay and Internet deployment require acceptance.

## Warning system

- Flight, terrain, descent, gear, VTOL, coupling, takeoff/landing and atmosphere callouts. Existing ship-class-based heuristics are retained and require live flight validation.
- Missile annunciator warning loop with overlapping voice reminder, hit/proximity, countermeasures, propulsion and weapon INOP. **Player flight test confirmed `MAJOR_ON` = radar lock; `MAJOR_FLASHING` = active missile.** The default steady/flashing split also maps `MINOR_ON` → lock and `MINOR_FLASHING` → missile as provisional interpretations, not observed live. CIG does not document independent lock/launch events. Raw `MISL` state remains visible and logged locally. The previous default severity map is migrated in memory on startup; custom valid maps are preserved. Set `[states] missile_mode = "combined"` to restore one missile warning for all active MISL states. Restart after editing.
- A short original rising three-tone avionics confirmation plays once when a spacecraft pilot seat is confirmed (including the first confirmed seat after connection). It re-arms after leaving the seat; no tone for crew, gunners, unknown roles or known ground vehicles. The Idris-P has previously reported an unknown pilot role, so this feature may remain silent in that seat. Critical missile warnings take priority, and queued startup tones expire rather than playing late. The Warning library exposes **Pilot seat online • tone** for preview, mute and volume.
- Fuel/boost levels, system power transitions, quantum travel (official state preferred in 5.0).
- 5.0 shield, hull, oxygen and health critical alerts using distinct original electronic sounds; no mismatched synthesized speech.
- Confirmation, clear delay, cooldowns and independent voice/loop output. Muted alerts do not block other alerts. No-data timeout clears session/audio, optional readings stay unknown rather than being fabricated.
- Warning library includes per-alert mute/volume, master volume and previews. Previews are offline only to avoid interrupting real warnings. Changes persist in `ui_state.json` within this portable build folder.
- Simulation uses deterministic synthetic frames only. Its state is explicitly labeled SIMULATION. It requires no game or network. Run it from Dashboard to hear a test flight cycle.
- Recordings are opt-in, local and limited to warning-related telemetry. See PRIVACY.md. The original CLI/replay modules remain for developer regression tests; use the desktop application for 5.0 live connections.

## Development and verification

Python 3.12, tkinter, protobuf/gRPC dynamic descriptors, NumPy and PortAudio. `betty/` contains the adapted MIT SC Betty rule/mixer code and SENTINEL-specific UI/controller/profiles. `schema/` contains separately selected versioned descriptors. `third_party/cig/` contains the unmodified official protocol sources and required license/notice. The 5.0 generated descriptor is compiled from those sources, not extracted from the game binary.

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -q
python -m grpc_tools.protoc -Ithird_party/cig --include_imports --descriptor_set_out=schema/sc_telemetry_5.0.desc third_party/cig/sc/game/telemetry/v1/api.proto third_party/cig/sc/game/telemetry/v1/types.proto
```

On Windows: `python build_release.py`.

Automated tests cover warning rules, audio mixing (buffers), telemetry frame decoding, real loopback gRPC authorization including invalid credentials, schema mappings, simulation, redaction and missing data. Live game timing/field behavior, physical audio playback, Windows packaging and signed installer/updater still need real acceptance tests. This is a preview, not production flight software.

## Credits and terms

- **TurboSock / SC Betty** ([upstream](https://github.com/TurboSock/sc-betty), source revision `d02b715`): original application/rules, voice and warning sounds. Code MIT, sounds CC BY 4.0. Original voice and synth tones are retained unchanged from the supplied v1.0 Windows distribution; five urgent callouts have separate, faster CC BY 4.0 adaptations. See `LICENSE`, `CREDITS.md`.
- **Cloud Imperium Games / RSI**: official 5.0 protocol definitions and compiled descriptor, used under the Star Citizen Developer Terms and Licence. The descriptor was generated; no changes made to the original proto source. See `third_party/cig/LICENSE` and `NOTICE`. Read those terms before developing or distributing an integration. Free, non-commercial use only under those terms.
- **REDLINE SENTINEL**: original dashboard, protocol profile/controller, new tone generation and supplementary warning rules.

Independent unofficial fan project, not endorsed or supported by RSI or Cloud Imperium Games. Star Citizen and related marks belong to their owners. No game artwork or CIG logos are included. Support: [repository issues](https://github.com/ValleryJS/T.A.C.O/issues). For sensitive or privacy matters, contact the repository owner privately instead of posting secrets or raw diagnostic data publicly.
