# REDLINE Sentinel v0.1.0 Design

## Intent

T.A.C.O. is the internal project; REDLINE Sentinel is the public name. A local Windows shipboard voice companion replaces Star Citizen's disabled ship computer voice with telemetry-driven announcements.

## Scope

- Tauri 2 desktop application, React/TypeScript interface, Rust native telemetry bridge.
- Read-only local gRPC connection to `127.0.0.1:2942` for Star Citizen 4.10.3 LIVE; experimental 5.0 compatibility.
- Explicit connection status and simulation mode for testing without a running game.
- Event-driven, cooldown-controlled announcements for ship power, flight, landing gear, low fuel, shields and hull damage.
- Critical warnings pre-empt routine voice playback; repeated telemetry frames must not spam speech.
- Two selectable offline voice packs: `redline` and `military`. No ElevenLabs API key is needed by end users.
- Voice lines will not address the pilot personally. No forced jokes or banter. Warnings are terse.
- Casual / balanced / quiet chatter setting, output volume, independent warning toggles.
- Windows GitHub Actions build and user-readable setup instructions.

## Boundaries

- The game voice is silenced manually in Star Citizen settings; Sentinel does not modify game files or memory.
- Only announce events inferred from fields actually present in the telemetry stream. No fictional missile detection or enemy awareness.
- Since no ElevenLabs recordings have been supplied, included placeholder voice output is speech synthesis, with asset slots for approved recordings. It must be labelled clearly.
- The PTU telemetry endpoint can disappear between builds; disconnection is an expected state, not a crash.
- Runtime should remain local. No telemetry leaves the machine.

## Approaches

- Electron and Node gRPC: simpler integration, bigger background footprint.
- **Chosen: Tauri/React/Rust with tonic gRPC**: small Windows application, native bridge, more upfront work.

## Acceptance

- UI starts without a game connection; state honestly reports disconnected/simulation.
- An observable transition, not every repeated frame, causes an announcement.
- Critical audio interrupts lower priority while new routine messages cannot interrupt warnings.
- Selected personality and per-event settings persist across application restarts.
- README explains prerequisites, 4.10.3 telemetry opt-in, PTU caveat and unverified native build status.
