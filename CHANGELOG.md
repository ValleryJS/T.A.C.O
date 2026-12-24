# Changelog

## 0.1.28-alpha (Distinct SENTINEL ALERT cues)

- Replace the three supplemental electronic cues with pilot-approved original recordings: an alternating high-register master warning, lower rough master-caution buzzer and short smooth advisory ping. No changes to Betty voice, volume settings, alert rules or threat-specific sounds.

## 0.1.27-alpha (Electronic cue hotfix, standard updater compatibility)

- Republish the identical 0.1.26.1-alpha cue hotfix with a normal three-component version so 0.1.26-alpha and earlier compatible clients discover it through their built-in updater. No sound, settings, telemetry or warning-rule changes compared with 0.1.26.1-alpha. The hotfix parser still supports four-component versions. No standalone repair is needed for normal upgrades.

## 0.1.26.1-alpha (Electronic cue hotfix)

- Replace only the three optional SENTINEL ALERT supplemental sounds with new original electronic recordings: three rapid fixed-pitch master-warning pulses, two slower master-caution pulses, and one short advisory beep. Trim, filter, retime and normalize existing generated material; no voice or radar-lock/missile audio changes, no warning engine or volume setting changes.
- Accept an optional nonzero fourth version component in the updater and release workflow, ordered numerically against ordinary alpha versions. Existing 0.1.26-alpha and earlier builds could not discover that four-part release; superseded by 0.1.27-alpha for normal in-app upgrades. Settings remain intact.

## 0.1.26-alpha (Personalization & Refinement)

- Organize Settings into General, Audio mixer, Vehicle profiles and Overlay layout. Independent six-channel mixer multiplies existing master/per-warning gains; preserves installed voice, individual mutes, existing playback device selection and offline previews.
- Optional exact vehicle-class and reported role profiles, with a default fallback and editable copy/save workflow. Pilot/driver, gunner, crew and unknown-seat classes; no unsupported copilot distinction or threshold changes. Only audio levels change; visual confirmed alerts remain independent.
- Drag normalized overlay placements in the editor, choose an enumerated Windows display (falls back to game window if missing), scale and opacity. Original anchors remain available. Native display is still click-through, foreground-game-only, and warning priority is unchanged.
- Optional current-location risk polling on the existing public keyless API; default off. Visual advisory on confirmed fresh aggregate risk increase for the same scope, only if alert advisories are enabled. Bounded in-memory scoped cache up to two minutes, explicitly labelled cached on failure or after 30 seconds; incident freshness includes response age. Nothing is written to disk.
- Optional Windows sign-in launch for registered installations; startup entry follows relocation and is removed on uninstall. Existing tray controls retained. Reopen a telemetry stream after 20 seconds without a frame, using the existing retry worker; authentication and incompatible-profile stops unchanged. No hotkeys, backend migration, added voice files, game actions, new warning thresholds or forced dashboard change.

## 0.1.25-alpha (SENTINEL ALERT)

- Add an opt-in, independent warning popup configuration and 30-second preview. Reuse the click-through, foreground-game-only native Intel window; critical/caution alerts temporarily replace destination intelligence and restore it automatically on clear. Optional three-second advisories never replace active Intel. Stack up to three confirmed alerts and count additional alerts; prioritize severity and preserve engine order within each category.
- Red master warnings, amber cautions and cyan advisories, configurable six placements, scale, opacity and individual popup filters. No new warning rules, telemetry access, game actions, network data or backend changes. Existing Betty voice and all existing warning sounds are unchanged.
- Add three original generated nonmusical electronic cue assets (master warning, master caution, advisory), individually opt-in with shared volume and offline audio preview. Play a supplemental cue only on escalation/fresh episode if the original voice and loop are idle; suppress cues on existing loops, mutes, zero gain, stale state, and expiry. The warning engine may preempt them. No extra audio layer. G-force warning thresholds remain deferred until validated from live telemetry.
- Expand source tests, native overlay bitmap/focus/hit-test acceptance and packaged settings startup smoke checks. Live game/audio validation remains required.

## 0.1.24-alpha (smooth hologram motion)

- Cache the antialiased depth-tested top-down ship projection; reuse it during yaw changes instead of rasterizing every triangle again. Preserve the stationary grid, shield alignment, exact model selection and unavailable banners. Stable lighting is now ship-relative, with a bounded 768-pixel rotating tile. No new model pack or GPU requirement.
- Interpolate fractional compass headings over a short 100 ms interval along the shortest angular path, with an independent animation targeting up to 60 FPS. No prediction, autonomous rotation or added telemetry access. Stop drawing when settled or hidden. Both dashboard layouts benefit; warning/audio heartbeat unchanged.
- Add cache reuse, orientation, shortest-path and packaged animation acceptance tests. Local seven-model 450-by-283 benchmark found cached composition substantially faster; actual Windows/in-game FPS remains hardware-dependent.

## 0.1.23-alpha (experimental cockpit layout)

- Add an optional instrument-style dashboard with selectable FLIGHT, SYSTEMS, TACTICAL, INTEL and BIOMETRICS displays. The classic dashboard remains the default; switch layouts in the dashboard header without restarting telemetry, simulation or audio. The explicit local layout choice survives restarts and updates. Existing support pages, settings and warning rules remain unchanged.
- Use moving speed/altitude/heading tapes, the existing top-down hologram and shield sectors, segmented fuel/hull gauges, illuminated reported power states, countermeasure counts, destination risk and circular biometric gauges. Common master warning/caution strip reflects confirmed warnings from the existing engine; no new alert triggers or enemy contact tracking. Missing data stays unknown.
- Lazily construct the alternate dashboard and redraw only the visible page when its displayed values change, with bounded critical-warning highlighting. Extend unit and packaged Windows smoke tests for layout switching, persistence and simulation. Live game and display-size acceptance remains required.

## 0.1.22-alpha (vehicle systems and heading holograms)

- Lock the hologram to a true top-down view. Follow reported 5.0 compass heading clockwise with one-degree resolution; no autonomous rotation or manual tilt. Fixed nose-up view with an explicit unknown heading when absent. CIG does not expose pitch, roll or full attitude. Retain the single latest-request mesh worker and static rendering when heading is unchanged.
- Visualize bubble, front/rear and four-face shields in their documented CIG order. Face arcs rotate with the hologram and update color independently of mesh rendering; missing readings remain unknown.
- Add the Systems page (also accessible on the vehicle card): hull, shields, hydrogen/quantum fuel, boost, nine reported power toggles, door/lock states, decoy/noise counts and individual weapon readiness/preset membership. Ground vehicles and ships show only available readings. No new warning rules, game actions, telemetry uploads, mesh pack or backend changes.
- Expand the isolated simulation and real-schema, geometry and native packaged dashboard acceptance tests. Live heading/field availability and actual model alignment still require player validation.

## 0.1.21-alpha (updater recovery)

- Publish a standalone Windows repair updater for installations whose older helper fails. Discover the registered custom installation path, request confirmation, download and verify the official newer preview, then preserve settings and retain the previous installation as a recovery backup. Explicit portable-path repair is supported.
- Report the failed stage, bounded Windows file-lock retries, disk-space checks and local diagnostic logs. Preserve UTF-8 BOM custom TOML settings and keep rollback folders if recovery cannot complete.
- Exercise the managed installation update path with an isolated Windows registry entry and shell links. The original reported update failure has not yet been reproduced; this release adds recovery and diagnostic coverage. No backend or hologram pack changes.

## 0.1.20-alpha (hologram performance and ground vehicles)

- Slowly rotate visible holograms clockwise at six degrees per second (one revolution per minute). Stable framing avoids zoom changes, manual dragging pauses rotation, and animation resumes after a short delay. Hidden/minimized dashboards and unavailable models do no animation work.
- Compile a bounded native CPU triangle-depth rasterizer for Windows, releasing the GIL during pixel traversal. Cache model normals, backgrounds and color ramps, reuse the Tk photo, keep a single render job and adapt frame cadence up to 20 FPS. Preserve antialiasing and the existing verified v2 mesh pack; no GPU or additional user runtime required.
- Add exact display-name aliases for Anvil HM6 Auxilia, Greycat MFC and MISC R.A.P.T.O.R. and ground-vehicle classification, using their existing verified hologram meshes. When CIG reports a seat but omits vehicle identity, explicitly show Vehicle not reported rather than On foot. Add a local Copy vehicle diagnostics action to investigate these missing-identity frames. No automatic guesses from generic seat names.

## 0.1.19-alpha (hologram quality and reporting key)

- Replace point clouds with antialiased, depth-tested, shaded connected 3D meshes derived from the verified original RSI models. Keep drag rotation, exact variant matching and red unavailable banners. Render on demand in a bounded worker instead of blocking the warning heartbeat.
- Save valid Reporting Keys automatically with Windows current-user DPAPI, scoped to the configured API origin. Restore the masked field after restart; retain it when reporting or lookup is disabled. Clear the field or use Forget key to remove it. Consent remains session-only; no automatic reporting.
- Bundle the verified v2 mesh pack instead of v1 samples. No full-size original CTM downloads at runtime. No backend migration.

## 0.1.18-alpha (vehicle holograms)

- Official RSI HoloViewer geometry for 251 of 258 catalogue vehicles (226 unique source meshes). Convert verified CTM geometry to compact offline surface samples; drag to rotate, double-click to reset. Render only on vehicle, size or user-input changes.
- Strict catalogue identity/class-name resolution; missing or unsupported vehicles display a red HOLOGRAM UNAVAILABLE banner instead of an unrelated generic mesh. No vehicle remains a neutral state.
- Publish the original model pack and sampled assets as a separate versioned GitHub prerelease (not an updater target). CIG assets remain their owners’ property; included with project-owner-confirmed permission. Windows packaging requires the matching validated sample pack. No gameplay data or model requests are sent at runtime.

## 0.1.17-alpha (dashboard and manual Intel)

- Vehicle-class 3D schematic, reported vehicle/player identity and health/food/water/oxygen/heart rate on the dashboard. Unknown readings remain unknown; stamina is not exposed. No new player fields recorded or uploaded.
- Manual reports from the dashboard: radar lock, missile, hostile activity, gate camping and piracy, with issued key, explicit confirmation, a current live scope and rate/expiry controls. Manual evidence is separate from auto-inferred incidents and cannot establish CRITICAL on its own. Update the VPS backend.
- Handle missing/placeholder and intermittent destination labels, keep verified current hierarchy, include public orbits in the catalogue, and fall back to system risk when exact destination ID is absent. Live Nyx capture still required if CIG omits targets throughout the jump.

## 0.1.16-alpha (custom installation paths)

- Choose a new dedicated folder on a local fixed drive in first-run setup, with Browse, default location, estimated required space and free space.
- Existing installed users can move the app from Updates while disconnected. Preserve the full local installation including custom files, use the existing registry identity, retarget shortcuts and uninstall registration, and restart from the new location. Remove the old tree after dashboard startup acknowledgement; restore or retain recovery copies on failure.
- Discover the actual registered location for future updates and uninstall, including legacy 0.1.15 installations. Add regression tests and a native packaged relocation gate.

## 0.1.15-alpha (Windows installation)

- First-launch setup installs the existing extracted build per Windows user with Start menu and optional desktop shortcuts, native executable icon, and Installed apps registration. Portable operation remains available; existing portable users can install after updating.
- Copy existing settings, recordings and local assets into the installed folder without deleting the portable copy. Uninstall with retained user-data backup and encrypted passphrase. The existing updater preserves the install identity and refreshes the registered version.
- Add isolated native Windows installation, executable startup, shortcut, registry and uninstall acceptance tests to the packaging pipeline. Unsigned alpha; real player-PC testing remains required.

## 0.1.14-alpha (gateway re-entry and coverage)

- Re-arm the exit-gateway latch on a valid system-only hierarchy or explicit new gateway approach; detect verified gate ancestors even when a nested location is reported. Preserve the existing reverse-route suppression while still at the exit gate.
- Optional separate session-only system coverage sharing using an issued reporting key. One coarse current system/shard-digest heartbeat per minute, in-memory 150-second presence expiry. Display aggregate active credentials and coverage strength, not a safety guarantee.
- Configure persistent system and exact-location fixed risk minima from the existing admin portal. Live severity can raise a minimum, never lower it; fixed minima are marked separately from incident counts and apply on every shard. Existing keys and incidents remain intact. Update both backend files.

## Intel backend: administrator portal

- Optional separate loopback admin listener with administrator sign-in, one-time key generation, labels, credential fingerprints and revocation. Reuses existing SQLite data with additive key metadata; public reads and desktop 0.1.13-alpha remain unchanged.
- Bounded expiring sessions, login throttling, exact Host/Origin checks, no-store responses and separate Cloudflare Access deployment instructions.

## 0.1.13-alpha (public risk lookup)

- Retrieve aggregate destination and gateway risk automatically without an access key, using the configured HTTPS API; persist the lookup opt-out and explicitly applied API origin. Lookups never carry a reporting key.
- Keep incident contribution separately key-authenticated, explicit and session-only; disabling lookup or changing the origin clears reporting. Public read API has an independent bounded service-wide budget. Existing deployments must update the backend before unauthenticated lookup works.

## 0.1.12-alpha (gateway intelligence / private pilot API)

- Map the two verified Stanton ↔ Nyx gate records exactly; show potential destination-system and exit-gate risk from a known gate area, and suppress the reverse route after an observed system transition. No tunnel activity or completion is inferred.
- Add separately consented live risk lookup and inferred sustained major MISL incident contributions, off every launch; use scoped cache, digest-only shard identity, memory-only access key and bounded worker.
- Include deployable Node 24/SQLite pilot API with operator-issued access keys, strict validation, rate and duplicate limits, 15-minute incident expiry and aggregate system/location risk. No reports means UNKNOWN. No hosted service or public enrollment yet.

## 0.1.11-alpha (Phase 0: jump-point diagnostics)

- Add a separate, opt-in 5.0 jump-point capture on the Intel page, recording raw documented location/quantum field values even during loading; record connection and freshness changes across temporary stream loss.
- Bounded in-memory transition timeline and five-second progress samples, with explicit JSON export; preserve actual location names/IDs to identify gates, replace raw shard IDs with per-capture aliases, omit shard names, player details and wall-clock timestamps. No network upload, no simulated or legacy capture, no inferred jump destination or danger rating.

## 0.1.10-alpha (Intel overlay recovery)

- Show the overlay during confirmed quantum alignment/travel even if CIG omits the optional destination. Clearly label unknown or last-reported targets, use documented travel-only fields when the state enum is unavailable, and clear on ended travel or stale/disconnected telemetry.
- Reassert topmost without activation when the focused game changes z-order; narrow caption fallback if process-name inspection is blocked. Extend preview to 30 seconds; retain last quantum and preview diagnostics without logging destination/shard identifiers.
- Add persisted Mid-Right and Mid-Left placements.

## 0.1.9-alpha (SENTINEL INTEL)

- Native click-through always-on-top quantum destination overlay for focused Star Citizen in borderless/windowed mode; no activation, injection or game commands. Configurable placement, scale, opacity and isolated 15-second preview.
- Display named destination, available ETA/distance and shard name; exact current shard ID on the Intel page. Clear on lost telemetry, unknown target or end of quantum travel.
- Explicit public UEX catalogue refresh in a worker; cached location monitoring, armistice, authority, facilities and pad types. Ambiguous names, absent fields and live threat remain unknown. No destination or shard data is uploaded or persisted.
- Native overlay paint, bounds, extended window style, pointer hit-test, focus and hide acceptance checks in Windows tests and extracted executable smoke test.

## 0.1.8-alpha (performance and stability)

- Separate warning processing from visible rendering: retain the 50-ms live heartbeat, refresh only visible pages at up to 10 Hz, pause periodic rendering while hidden, avoid redundant list/widget writes and slow idle polling.
- Cache decoded logical fields for the current frame/tick, reevaluate rule availability only when it changes, and reuse ship classification data during session resets. No new telemetry frame coalescing or alert timing changes.
- Direct audio-buffer mixing, fast silent callbacks, bounded 24 MiB clip cache, preloaded critical alerts and bounded silent-player history. Retry a disconnected selected audio endpoint in a background worker while retaining active warning state.
- Add local Performance diagnostics: process CPU and RAM, telemetry throughput/queue/drop/stale counts, audio latency estimate, underruns and audio-cache size.

## 0.1.7-alpha (avionics readiness)

- Auto-connect to local telemetry on launch using saved Windows credentials and the last selected protocol/port; Settings can disable it.
- Windows notification-area icon with Open and Exit, manual minimize and optional close-to-tray.
- Select and persist a stereo-capable playback device without restarting; failed selections retain the prior output.
- Pre-flight readiness checks, isolated warning-engine exercise, optional offline audible confirmation and explicit live/simulation status.
- Six opt-in experimental 5.0 major system indicator cautions: power, cooling, sensors, shields, weapons and quantum. Distinct original tones; no fault inferred from missing/off/minor data.

## 0.1.6-alpha (portable updates and boot sequence)

- Add an opt-in Windows updater with automatic preview discovery, SHA-256/size validation, safe staged extraction, filesystem rollback and preserved local user settings/recordings. Publish versioned unsigned GitHub prereleases only after Windows tests, executable startup and updater replacement gates.
- Add animated REDLINE avionics boot screen before the dashboard.
- Remember the telemetry passphrase by default on Windows using current-user DPAPI; restore into the masked field, provide Forget saved passphrase, and never write plaintext or include it in diagnostics.

## 0.1.5-alpha (pilot seat confirmation)

- Add an original short, rising three-tone avionics confirmation on each confirmed spacecraft pilot-seat entry in both protocol profiles; no DCS or real aircraft recordings.
- Debounce seat transitions, re-arm on exit, never infer an unknown role as pilot, and keep the status tone out of the active warnings list. Missile warnings take priority and obsolete confirmations expire.
- Add preview, mute and volume via the existing Warning library, and regression tests through both protobuf decoders.

## 0.1.4-alpha (flight-tested MISL correction)

- Player observed `MAJOR_ON` during lock-only and `MAJOR_FLASHING` during an active incoming missile. Replace the incorrect minor/major split with steady/flashing routing.
- Only flashing MISL triggers the missile tone and countermeasure reminder; steady MISL plays the lock tone. Minor states follow the same policy provisionally.
- Migrate the exact old default mapping in memory, preserve custom valid mappings, update simulation and routing regression tests.

## 0.1.3-alpha (missile / lock routing)

- Restore the existing experimental MISL severity mapping in both live profiles: minor → radar-lock loop, major → incoming-missile loop and countermeasure reminders. No game actions.
- Preserve the single background loop and confirmation/clear delays, and stop missile reminders when the higher-severity episode ends.
- Expose raw MISL state in the dashboard and log enum transitions locally for flight-test feedback; label radar lock as inferred, not a confirmed CIG event.
- Add `missile_mode = "combined"` fallback and reject overlapping/incomplete severity maps. Update the simulation and test both protocol descriptors through the real decoder.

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
