"""Things some alerts need to REMEMBER, worked out from frame to frame.

The alert rules look at "now". A few callouts need a little memory:
  - boost ready      : say it when the game's "boost critical" flag switches OFF again while
                       recharging (the same 25 % mark where boost low came on - you can boost
                       again from there). It must stay off READY_AFTER_OFF_S, because the
                       flag can blink off for 0.1 s.
  - bingo fuel / QT  : only once this ship has reported a real (non-zero) fuel level -
                       LIVE 4.10 always sends quantum fuel = 0, which must not mean "empty"
  - countermeasures  : "low" means low compared with what THIS ship started with
                       (the F8C carried 48 decoys but only 5 noise)
  - coupled/decoupled: your SETTING (not the flight computer, which quantum travel overrides);
                       a new setting must hold COUPLED_HOLD_S, so flicks say nothing.
  - VTOL / wings     : speak on a CHANGE only. The first SETTLE_S seconds in a ship just
                       learn the starting state (the Corsair's wing guns flickered at spawn).
                       Wings come from the feed's "transformation" field, or - for ships that
                       don't send it, like the Corsair - from wing guns appearing in the weapons
                       list (ship_classes.toml [wing_guns]).
Everything resets when you change ship.
"""

from .ship_voice import ShipVoice
from .weapons import GunWatch

READY_AFTER_OFF_S = 1.0  # "boost critical" must stay off this long before "boost ready"
READY_PULSE_S = 3.0    # "boost ready" stays true this long, so the alert can confirm it
COUPLED_HOLD_S = 1.0    # a new coupled / decoupled setting must hold this long to count
SETTLE_S = 3.0          # after getting into a ship, learn VTOL / wing state this long before speaking
SYSTEMS_SETTLE_S = 1.0  # power switches don't flicker at spawn - a quick power-up should still count
PULSE_S = 3.0           # a VTOL / wing change "event" stays true this long so the alert can confirm it

ATM_STEADY_S = 2.0      # air / no air must hold this long before entering / leaving atmosphere
ATM_MIN_DENSITY = 0.0005  # above this = in an atmosphere (space reads exactly 0)
PLANET_RECENT_S = 60.0  # "near a planet": a real altitude was reported within this many seconds
MINOR = ("MINOR_ON", "MINOR_FLASHING")
MAJOR = ("MAJOR_ON", "MAJOR_FLASHING")

ON_STATES = ("DEPLOYING", "DEPLOYED")
OFF_STATES = ("RETRACTING", "RETRACTED")


class Signals:
    def __init__(self, wing_guns=None):
        self.ship = None
        self.wing_guns = {k.lower(): v for k, v in (wing_guns or {}).items()}
        self.guns = GunWatch()
        self.voice = ShipVoice()
        self.reset()

    def reset(self):
        self.h2_armed = False
        self.qt_armed = False
        self.boost_was_low = False
        self.boost_ready_until = 0.0
        self.crit_off_since = None
        self.cm = {}            # "DECOY" / "NOISE" -> {"amount": n, "max": most seen in this ship}
        self.coupled_last = None    # your last SETTLED coupled setting
        self.coupled_cand = None    # (new setting, since) while it proves it holds
        self.decoupled_switch = False  # True from a real coupled -> decoupled switch until coupled again
        self.recoupled = False         # True from coupled-again-after-a-real-decoupled-switch until decoupled
        self.ship_since = None         # when we got into this ship (for SETTLE_S)
        self.vtol = None               # "on" / "off" / None (ship has no VTOL)
        self.wings = None              # "out" / "in" / None (unknown)
        self.events = {}               # "vtol_on" / "vtol_off" / "wings_out" / "wings_in" -> until
        self.vs_hist = []              # recent (t, vertical speed) for descent braking
        self.descent_braking = 0.0     # how fast the DESCENT is slowing, m/s per s (+ = braking)
        self.gear = None               # "up" / "down" (only when fully retracted / deployed)
        self.landed = None             # True / False - for "Touchdown" / "Takeoff"
        self.in_atmo = None            # True / False
        self.atmo_candidate = None     # (value, since) while waiting for it to hold
        self.thr_minor_seen = False    # drives reported damaged (MINOR) in this ship
        self.last_planet_t = None      # last time the game reported a real altitude (near a planet/moon)
        self.thr_major_since = None    # when THR went MAJOR
        if hasattr(self, "guns"):
            self.guns.reset()
        if hasattr(self, "voice"):
            self.voice.reset()

    def update(self, state, t):
        # "No ship data" (dead, on foot, or a vehicle like the Spartan that sends no vehicle
        # section) counts as a ship change too - otherwise the last ship's memories leak into
        # the next vehicle (2026-11-28: Spartan spawn said "Bingo flares/chaff" and "Control
        # surface retracted" using the crashed Corsair's countermeasures and wing guns).
        ship = state.get("ship_model") or None
        if ship != self.ship or self.ship_since is None:
            if ship != self.ship:
                self.reset()
            self.ship = ship
            self.ship_since = t
        settled = self.ship_since is not None and t - self.ship_since >= SETTLE_S
        self._vtol_and_wings(state, t, settled)
        self._descent_braking(state, t)
        self.guns.update(state.get("weapon_list"), t, settled)
        systems_settled = self.ship_since is not None and t - self.ship_since >= SYSTEMS_SETTLE_S
        self.voice.update(state, t, settled, PULSE_S, systems_settled)
        self._gear_atmo_drives(state, t, settled)
        # Coupled / decoupled: any change of YOUR setting (ifcs_coupled.enabled), once settled in
        # the ship. The quantum-travel override only touches the flight computer's "active"
        # value, so it can't trigger this (2026-11-29). The alerts' confirm time (1 s) skips flicks.
        # A switch only counts once the NEW setting has held COUPLED_HOLD_S, measured against your
        # last settled setting - so a split-second flick and its return say nothing.
        coupled = state.get("coupled")
        if coupled is not None:
            if self.coupled_last is None:
                self.coupled_last = coupled                    # first sight: just learn it
            elif coupled == self.coupled_last:
                self.coupled_cand = None
            elif self.coupled_cand is None or self.coupled_cand[0] != coupled:
                self.coupled_cand = (coupled, t)
            elif t - self.coupled_cand[1] >= COUPLED_HOLD_S:
                if settled:
                    self.events["coupled" if coupled else "decoupled"] = t + PULSE_S
                self.coupled_last = coupled
                self.coupled_cand = None
        h2, qt = state.get("hydrogen_fuel"), state.get("quantum_fuel")
        if h2 is not None and h2 > 0.001:
            self.h2_armed = True
        if qt is not None and qt > 0.001:
            self.qt_armed = True
        critical = state.get("boost_critical")
        if critical is True:
            self.boost_was_low = True
            self.crit_off_since = None
        elif critical is False:
            if self.crit_off_since is None:
                self.crit_off_since = t
            if self.boost_was_low and t - self.crit_off_since >= READY_AFTER_OFF_S:
                self.boost_was_low = False
                self.boost_ready_until = t + READY_PULSE_S
        cms = state.get("countermeasures")
        if isinstance(cms, list):
            for c in cms:
                kind = str(c.get("type", "")).replace("COUNTERMEASURE_TYPE_", "")
                amount = int(c.get("amount", 0) or 0)
                e = self.cm.setdefault(kind, {"amount": amount, "max": 0})
                e["amount"] = amount
                e["max"] = max(e["max"], amount)

    # ------------------------------------------------------------------ VTOL / wings
    def _vtol_and_wings(self, state, t, settled):
        v = state.get("vtol")
        vtol = "on" if v in ON_STATES else "off" if v in OFF_STATES else None
        if vtol is not None:
            if settled and self.vtol is not None and vtol != self.vtol:
                self.events["vtol_" + vtol] = t + PULSE_S
            self.vtol = vtol

        wings = None
        tr = state.get("transformation")
        if tr in ON_STATES:
            wings = "out"
        elif tr in OFF_STATES:
            wings = "in"
        else:
            marker = self.wing_guns.get((self.ship or "").lower())
            guns = state.get("weapon_list")
            if marker and isinstance(guns, list):
                wings = "out" if any(marker.lower() in str(g.get("name", "")).lower() for g in guns) else "in"
        if wings is not None:
            if settled and self.wings is not None and wings != self.wings:
                self.events["wings_" + wings] = t + PULSE_S
            self.wings = wings

    def event(self, name, now):
        """True while a VTOL / wing change event is fresh."""
        return now < self.events.get(name, 0.0)

    # ------------------------------------------------------------------ gear / atmosphere / drives
    def _gear_atmo_drives(self, state, t, settled):
        g = state.get("gear")
        gear = "down" if g == "DEPLOYED" else "up" if g == "RETRACTED" else None
        if gear is not None:
            if settled and self.gear is not None and gear != self.gear:
                self.events["gear_" + gear] = t + PULSE_S
            self.gear = gear

        landed = state.get("is_landed")
        if landed is not None:
            if settled and self.landed is not None and landed != self.landed:
                self.events["touchdown" if landed else "takeoff"] = t + PULSE_S
            self.landed = landed

        if state.get("altitude") is not None:
            self.last_planet_t = t
        # Atmosphere callouts only around planets / moons: a station hangar has air too
        # (2026-11-29: leaving an Ironclad hangar said "Leaving atmosphere").
        near_planet = self.last_planet_t is not None and t - self.last_planet_t <= PLANET_RECENT_S
        d = state.get("atmospheric_density")
        if d is not None:
            air = d > ATM_MIN_DENSITY
            if self.in_atmo is None:
                self.in_atmo = air
            elif air != self.in_atmo:
                if self.atmo_candidate is None or self.atmo_candidate[0] != air:
                    self.atmo_candidate = (air, t)
                elif t - self.atmo_candidate[1] >= ATM_STEADY_S:
                    self.in_atmo = air
                    self.atmo_candidate = None
                    if settled and near_planet:
                        self.events["atmo_enter" if air else "atmo_leave"] = t + PULSE_S
            else:
                self.atmo_candidate = None

        thr = state.get("thr_light")
        if thr in MINOR:
            self.thr_minor_seen = True
        if thr in MAJOR:
            if self.thr_major_since is None:
                self.thr_major_since = t
        else:
            self.thr_major_since = None

    # ------------------------------------------------------------------ descent braking
    BRAKE_WINDOW_S = 0.7

    def _descent_braking(self, state, t):
        """How hard the descent is being braked (2026-11-28: 'Pull up' came while the pilot was
        already pulling out of a 61 deg dive). + = descent slowing down, - = speeding up."""
        vs = state.get("vertical_speed")
        if vs is None:
            self.vs_hist.clear()
            self.descent_braking = 0.0
            return
        if self.vs_hist and self.vs_hist[-1][0] == t:
            return
        self.vs_hist.append((t, vs))
        while self.vs_hist and t - self.vs_hist[0][0] > self.BRAKE_WINDOW_S:
            self.vs_hist.pop(0)
        t0, vs0 = self.vs_hist[0]
        self.descent_braking = (vs - vs0) / (t - t0) if t - t0 >= 0.3 else 0.0
