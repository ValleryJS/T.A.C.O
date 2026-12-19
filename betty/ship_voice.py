"""Replacing the game's ship-computer voice: quantum drive and ship systems.

QUANTUM (measured 2026-11-29, F8C Everus Harbor -> microTech -> New Babbage):
  quantum mode on   QDRV light OFF -> lit; the game also drops the shields by itself
  jump starts       the game forces G-safe AND ESP off (your settings stay on) while quantum mode is on
  jump ends         G-safe and ESP come back on (= the moment you drop out)
  2026-12-08 Corsair: THR MAJOR lasted only 6 s of a 4-minute jump -> "Quantum travel complete" 6 s in
  and nothing on arrival. G-safe+ESP covered start to drop-out to the second in every jump on file.
  THR MAJOR is only the fallback when you have switched both G-safe and ESP off yourself.
  quantum mode off  QDRV light lit -> OFF; the game brings the shields back by itself
  Not in the feed: spooling / calibration / "ready", destination, distance, quantum fuel.

SYSTEMS (measured 2026-11-29, Valkyrie power cycle): every power switch shows in the feed.
  Several systems switching together (0.7 s apart or less, 3 or more, same way) = ONE line:
  "All systems online" / "All systems offline". Otherwise each one as a full phrase:
  "Engines online", "Cooling systems offline" ... (sounds\systems\<system>_online.wav).
  Shield changes caused by quantum mode on/off are not announced (the game does those).
"""

SYSTEMS = {                      # feed power switch -> clip name (sounds\systems\<name>.wav)
    "powerplants": "power_plant",
    "engines": "engines",
    "shield_generators": "shields",          # (shield_emitters always switch with them)
    "weapons": "weapons",
    "life_support": "life_support",
    "sensors": "sensors",
    "coolers": "coolers",
}
GROUP_GAP_S = 0.7                # switches closer together than this belong to one group
GROUP_MIN = 3                    # this many in one group (same direction) = "Systems online/offline"
QUANTUM_SHIELD_QUIET_S = 3.0     # ignore shield switches this long around a quantum mode change
JUMP_MIN_S = 1.0                 # a jump must last this long before "complete" is said

LIT = ("NOMINAL", "MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING")
MAJOR = ("MAJOR_ON", "MAJOR_FLASHING")


def jumping(state):
    """In a quantum jump (quantum mode already known to be on): the game has forced every one of
    G-safe / ESP that YOU have on to off. Neither on by you -> fall back to the THR light."""
    if state.get("quantum_state") is not None or state.full_frame:
        return state.get("quantum_state") == "TRAVELING"
    forced = [state.get(en) is not False and state.get(act) is False
              for en, act in (("gsafe_on", "gsafe_active"), ("esp_on", "esp_active"))
              if state.get(en) is not False]
    if forced:
        return all(forced)
    return state.get("thr_light") in MAJOR


class ShipVoice:
    def __init__(self):
        self.reset()

    def reset(self):
        self.power = None          # last power switches seen
        self.pending = []          # (t, clip, on) waiting to be grouped
        self.queue = []            # clip lists waiting to be spoken
        self.qdrv = None           # quantum mode on?
        self.qdrv_changed = None   # when quantum mode last switched
        self.jump_since = None     # when the current jump started
        self.events = {}           # quantum events -> until

    def event(self, name, now):
        return now < self.events.get(name, 0.0)

    def update(self, state, t, settled, pulse_s, systems_settled=None):
        systems_settled = settled if systems_settled is None else systems_settled
        # ---------------- quantum
        q = state.get("qdrv_light")
        direct = state.get("quantum_state")
        if direct is not None or (q is not None and not state.full_frame):
            on = direct not in ("OFF", "UNSPECIFIED") if direct is not None else q in LIT
            if self.qdrv is not None and on != self.qdrv:
                self.qdrv_changed = t
                if settled:
                    self.events["quantum_on" if on else "quantum_off"] = t + pulse_s
            self.qdrv = on
        if self.qdrv and jumping(state):
            if self.jump_since is None:
                self.jump_since = t
                if settled:
                    self.events["jump_start"] = t + pulse_s
        elif self.jump_since is not None and not (state.full_frame and direct is None):
            if settled and t - self.jump_since >= JUMP_MIN_S:
                self.events["jump_end"] = t + pulse_s
            self.jump_since = None

        # ---------------- systems
        power = state.get("power_state")
        if isinstance(power, dict):
            now = {k: bool(power.get(k, False)) for k in SYSTEMS}
            if self.power is not None and systems_settled:
                for key, clip in SYSTEMS.items():
                    if now[key] == self.power[key]:
                        continue
                    if key == "shield_generators" and (
                            self.qdrv or (self.qdrv_changed is not None and t - self.qdrv_changed <= QUANTUM_SHIELD_QUIET_S)):
                        continue                    # the game did that for quantum mode
                    self.pending.append((t, clip, now[key]))
            self.power = now
        if self.pending and t - self.pending[-1][0] > GROUP_GAP_S:
            self._flush()

    def _flush(self):
        group, self.pending = self.pending, []
        ons = {on for _, _, on in group}
        if len(group) >= GROUP_MIN and len(ons) == 1:
            self.queue.append(["systems/systems_online.wav" if ons.pop() else "systems/systems_offline.wav"])
            return
        for _, clip, on in group:
            # one full phrase per system: sounds\systems\engines_online.wav / engines_offline.wav
            self.queue.append([f"systems/{clip}_{'online' if on else 'offline'}.wav"])
