"""The alert rules. Each rule is one small function that looks at the current game state.

A rule returns a Result:
    active       - is the warning condition true right now?
    approximate  - True when a fall-back was used (less trustworthy)
Unknown values (None) never make a rule fire.

Rules only use logical field names (see field_map.toml) and numbers from settings.toml.
The global stuff - confirm delay, cooldown, priority, landing mute - lives in engine.py.
"""
import math
from dataclasses import dataclass


@dataclass
class Result:
    active: bool
    approximate: bool = False
    sounds: list = None        # optional: play these clips (one sentence) instead of the alert's sound
    on_played: object = None   # optional: called after the engine has played it
    repeat_seconds: float = None  # optional shorter cadence as a hazard worsens


OFF = Result(False)


def _lt(value, limit):
    """value < limit, but False when the value is unknown."""
    return value is not None and value < limit


def _gt(value, limit):
    return value is not None and value > limit


def _in(value, states):
    return value is not None and value in states


# --------------------------------------------------------------------------- rules

def proximity(s, cfg, states):
    """PROX light on and the GROUND is not the reason - something else is close (another
    ship, a station, an asteroid). Quiet when:
      - low (radar altitude under not_below_m): terrain / landing territory
      - heading into the ground (under ground_impact_seconds to impact): the game lights
        PROX for the ground ahead in a dive - terrain / sink rate / pull up handle that
    Seen 2026-11-28: in space PROX blinks 0.0-0.4 s on close passes; confirm_seconds
    (1 s) ignores those and keeps the sustained ones."""
    radar = s.get_filtered("radar_altitude")
    low = _lt(radar, cfg["not_below_m"])
    tti = time_to_impact(s, cfg.get("min_descent_mps", 5))
    into_ground = tti is not None and tti < cfg.get("ground_impact_seconds", 20)
    return Result(_in(s.get("prox_light"), states["light_on"]) and not low and not into_ground)


def missile(s, cfg, states):
    """Flashing MISL: active missile warning (MAJOR_FLASHING observed in flight)."""
    return Result(_in(s.get("missile_light"), states["missile_inbound"]))


def chaff(s, cfg, states):
    """'Chaff, flares' callout - same trigger as the missile warning, spoken on top of it."""
    return Result(_in(s.get("missile_light"), states["missile_inbound"]))


def lock(s, cfg, states):
    """Steady MISL: inferred lock (MAJOR_ON observed in user flight testing)."""
    active = _in(s.get("missile_light"), states["missile_lock"])
    return Result(active, approximate=active)


def hit(s, cfg, states):
    """HIT light on."""
    return Result(_in(s.get("hit_light"), states["light_on"]))


def time_to_impact(s, min_descent_mps):
    """Seconds until the ground at the current descent speed - or None.

    None when: no valid radar altitude (unknown, stale, or the 3.4e38 'no reading'),
    or not descending faster than min_descent_mps (hovering / climbing / drifting down).
    Uses the spike-filtered radar altitude.
    """
    radar = s.get_filtered("radar_altitude")
    vs = s.get("vertical_speed")
    if radar is None or vs is None or -vs <= min_descent_mps:
        return None
    return max(radar, 0.0) / -vs


def too_close(s, cfg):
    """Is the ground closer than the warning height?
        warning height = descent x seconds  (+ descent^2 / (2 x braking) when the ship class
                                             has braking_mps2 - the height needed to STOP)
    The stopping part grows with the SQUARE of the descent speed, so a fast dive warns much
    higher than a slow one (2026-11-28: F8C bottomed out at 100-170 m in four dives; the
    fast one started its pull-out at only 399 m doing 192 m/s)."""
    radar, vs = s.get_filtered("radar_altitude"), s.get("vertical_speed")
    if radar is None or vs is None:
        return False
    descent = -vs
    if descent <= cfg["min_descent_mps"]:
        return False
    height = descent * cfg["seconds"]
    braking = cfg.get("braking_mps2")
    if braking:
        height += descent * descent / (2.0 * braking)
    return max(radar, 0.0) < height


def dive_angle(s):
    """Nose-down angle of the flight path in degrees (0 = level, 90 = straight down), or None."""
    vs, speed = s.get("vertical_speed"), s.get("speed")
    if vs is None or speed is None or speed < 1:
        return None
    return math.degrees(math.asin(max(-1.0, min(1.0, -vs / speed))))


def braking_out(s, cfg):
    """True when the pilot is already braking the descent hard enough to stop before the
    ground: stopping distance (descent^2 / 2*braking) < radar altitude x braking_margin."""
    radar, vs = s.get_filtered("radar_altitude"), s.get("vertical_speed")
    brake = s.signals.descent_braking
    if radar is None or vs is None or vs >= 0 or brake < cfg.get("min_braking_mps2", 2.0):
        return False
    return (vs * vs) / (2 * brake) < radar * cfg.get("braking_margin", 0.8)


def sink_rate(s, cfg, states):
    """A STEEP, FAST dive toward the ground: seconds to impact below the ship's
    sink_rate_seconds AND falling at least min_descent_mps AND at least min_dive_angle_deg
    nose-down. 2026-11-28 data: real dives 70-80 deg at 215-330 m/s; a shallow fast approach
    (17 deg) and a slow steep let-down (18-30 m/s) are NOT sink rate.
    cfg["seconds"] is filled in by the engine for the current ship."""
    angle = dive_angle(s)
    steep = angle is not None and angle >= cfg.get("min_dive_angle_deg", 0)
    return Result(too_close(s, cfg) and steep and not braking_out(s, cfg))


def pull_up(s, cfg, states):
    """Fast dives use the ship stopping envelope. Slower, fast-moving approaches
    can also be critical when actual radar altitude gives little time to impact.
    Never escalate on the approximate terrain fallback alone or while safely braking.
    """
    if braking_out(s, cfg):
        return OFF
    tti = time_to_impact(s, cfg.get("imminent_min_descent_mps", 10))
    imminent = (tti is not None and tti <= cfg.get("imminent_seconds", 0)
                and _gt(s.get("speed"), cfg.get("imminent_min_speed_mps", 60)))
    if not (too_close(s, cfg) or imminent):
        return OFF
    # The single urgent clip is already short. As the ground gets closer, repeat
    # it sooner (but never interrupt itself mid-word).
    critical = tti is not None and tti <= cfg.get("critical_seconds", 0)
    return Result(True, repeat_seconds=cfg.get("critical_repeat_seconds") if critical else None)


def too_low_gear(s, cfg, states):
    """Low AND slow AND gear up - near a planet or moon only (a real altitude is reported).
    2026-11-29: hovering gear-up inside a station hangar (no planet, floor 19 m below) warned."""
    if s.get("altitude") is None:
        return OFF
    # ...and only while coming DOWN: hovering or climbing gear-up is a choice (2026-11-29:
    # taking off from the New Babbage hangar and hovering at 39 m with the gear up warned)
    if not _lt(s.get("vertical_speed"), -cfg.get("descending_mps", 1.0)):
        return OFF
    return Result(_lt(s.get("radar_altitude"), cfg["below_m"])
                  and _lt(s.get("speed"), cfg["speed_below_mps"])
                  and _in(s.get("gear"), states["gear_up"]))


def terrain(s, cfg, states):
    """PROX light on AND low AND fast AND descending (2026-11-28: fast level / climbing flight
    over terrain lit PROX too - descending is what makes it dangerous).

    Uses spike-filtered radar altitude. No radar altitude? Fall back to 'near a planet and descending' - flagged approximate.
    """
    prox = _in(s.get("prox_light"), states["light_on"])
    fast = _gt(s.get("speed"), cfg["speed_above_mps"])
    descending = _lt(s.get("vertical_speed"), cfg.get("vs_below_mps", -10))
    radar = s.get_filtered("radar_altitude")     # spike-filtered (fast alert)
    if radar is not None:
        return Result(prox and fast and descending and radar < cfg["below_m"]
                      and not braking_out(s, cfg))
    if not cfg.get("fallback_enabled", True):
        return OFF
    near_planet = _lt(s.get("altitude"), cfg["fallback_near_planet_below_m"])
    descending = _lt(s.get("vertical_speed"), cfg["fallback_vs_below_mps"])
    active = prox and fast and near_planet and descending
    return Result(active, approximate=active)


# --------------------------------------------------------------------------- status callouts
# These speak ONCE when something changes (once per "episode"), not continuously.


def pilot_online(s, cfg, states):
    """A confirmed piloting seat in a spacecraft, even if its power is off.

    CIG's PILOT role also includes drivers; reject known non-spacecraft, and
    require flight data if the vehicle type is not reported. Never guess a role.
    """
    vtype = s.get("vehicle_type")
    spacecraft = (vtype == "SPACESHIP" or
                  (vtype in (None, "UNSPECIFIED") and s.has("vehicle.state.flight")))
    return Result(s.get("locomotion") == "SEATED" and s.get("crew_role") == "PILOT" and spacecraft)

def decoupled(s, cfg, states):
    """You switched to decoupled: coupled was steadily on (see signals.py), now it's off,
    and the ship is flying (engines on, not landed)."""
    flying = s.get("engines_on") is not False and s.get("is_landed") is not True
    return Result(s.signals.event("decoupled", s.now) and s.get("coupled") is False and flying)


def coupled(s, cfg, states):
    """You switched back to coupled - only after Betty heard a real switch to decoupled,
    so it doesn't speak when you board or spawn."""
    flying = s.get("engines_on") is not False and s.get("is_landed") is not True
    return Result(s.signals.event("coupled", s.now) and s.get("coupled") is True and flying)


def in_quantum(s):
    """Quantum (NAV) mode engaged: QDRV light lit. During a jump the THR light sits on MAJOR
    for the whole trip (2026-11-29: 'Primary drives critical' fired in two jumps)."""
    direct = s.get("quantum_state")
    if direct is not None or s.full_frame:
        return direct == "TRAVELING"
    return s.get("qdrv_light") in ("NOMINAL", "MINOR_ON", "MINOR_FLASHING", "MAJOR_ON", "MAJOR_FLASHING")


def drives_damaged(s, cfg, states):
    """'Primary drives damaged': THR light MINOR (seen after hits). Not in quantum mode."""
    return Result(s.get("thr_light") in ("MINOR_ON", "MINOR_FLASHING") and not in_quantum(s))


def drives_critical(s, cfg, states):
    """'Primary drives critical': THR light MAJOR - but THR also blinks MAJOR for up to ~5 s
    after quantum jumps (no damage). So: MAJOR after the drives were already damaged (MINOR)
    in this ship, or MAJOR for major_alone_seconds straight."""
    if s.get("thr_light") not in ("MAJOR_ON", "MAJOR_FLASHING") or in_quantum(s):
        return OFF
    since = s.signals.thr_major_since
    long_enough = since is not None and s.now - since >= cfg.get("major_alone_seconds", 8)
    return Result(s.signals.thr_minor_seen or long_enough)


def gear_up(s, cfg, states):
    return Result(s.signals.event("gear_up", s.now))


def gear_down(s, cfg, states):
    return Result(s.signals.event("gear_down", s.now))


def touchdown(s, cfg, states):
    """Landed (the game's landed flag came on and stays on - confirm_seconds)."""
    return Result(s.signals.event("touchdown", s.now) and s.get("is_landed") is True)


def takeoff(s, cfg, states):
    """Lifted off (landed flag went off and stays off)."""
    return Result(s.signals.event("takeoff", s.now) and s.get("is_landed") is False)


def atmo_enter(s, cfg, states):
    return Result(s.signals.event("atmo_enter", s.now))


def atmo_leave(s, cfg, states):
    return Result(s.signals.event("atmo_leave", s.now))


def surfaces_warning(s, cfg, states):
    """'Warning, control surfaces deployed': wings out + gear down + PROX light on
    (about to land with the wings still extended)."""
    return Result(s.signals.wings == "out"
                  and s.get("gear") in ("DEPLOYED", "DEPLOYING")
                  and _in(s.get("prox_light"), states["light_on"]))


def vtol_on(s, cfg, states):
    return Result(s.signals.event("vtol_on", s.now))


def vtol_off(s, cfg, states):
    return Result(s.signals.event("vtol_off", s.now))


def wings_out(s, cfg, states):
    """Control surfaces (wings) extended."""
    return Result(s.signals.event("wings_out", s.now))


def wings_in(s, cfg, states):
    """Control surfaces (wings) retracted."""
    return Result(s.signals.event("wings_in", s.now))


def weapon_inop(s, cfg, states):
    """A gun was lost: "Size 2, Tarantula, INOP" (see weapons.py). One gun per call, in order."""
    queue = s.signals.guns.queue
    if not queue:
        return OFF
    gun = queue[0]

    def done():
        if queue and queue[0] == gun:
            queue.pop(0)
    return Result(True, sounds=s.weapon_voice.clips(gun), on_played=done)


def quantum_on(s, cfg, states):
    return Result(s.signals.voice.event("quantum_on", s.now))


def quantum_jump(s, cfg, states):
    return Result(s.signals.voice.event("jump_start", s.now))


def quantum_complete(s, cfg, states):
    return Result(s.signals.voice.event("jump_end", s.now))


def quantum_off(s, cfg, states):
    return Result(s.signals.voice.event("quantum_off", s.now))


def systems(s, cfg, states):
    """Ship systems switching: 'Systems online/offline', or '<system> online/offline'
    one after another (see ship_voice.py)."""
    queue = s.signals.voice.queue
    if not queue:
        return OFF
    clips = queue[0]

    def done():
        if queue and queue[0] is clips:
            queue.pop(0)
    return Result(True, sounds=clips, on_played=done)


def bingo_fuel(s, cfg, states):
    """Hydrogen below the bingo level (only once the ship has reported real fuel)."""
    h2 = s.get("hydrogen_fuel")
    # exactly 0 = no reading (seen when the ship is destroyed or its engines are off), not empty
    if s.full_frame:
        return Result(s.get("engines_on") is True and h2 is not None and 0 <= h2 * 100 < cfg["below_percent"])
    return Result(s.signals.h2_armed and h2 is not None and 0 < h2 * 100 < cfg["below_percent"])


def bingo_quantum(s, cfg, states):
    """Quantum fuel below the bingo level. LIVE 4.10 always sends 0, so this only arms once a
    ship reports a real value."""
    qt = s.get("quantum_fuel")
    if s.full_frame:
        return Result(qt is not None and 0 <= qt * 100 < cfg["below_percent"])
    return Result(s.signals.qt_armed and qt is not None and 0 < qt * 100 < cfg["below_percent"])


def boost_low(s, cfg, states):
    """The game's own 'boost critical' flag (it switches on at 25 % reserve)."""
    return Result(s.get("boost_critical") is True)


def boost_ready(s, cfg, states):
    """Boost usable again: the game's 'boost critical' flag switched off while recharging
    (the same 25 % mark where 'boost low' came on). See signals.py."""
    return Result(s.now < s.signals.boost_ready_until)


def _cm(s, which, states):
    """(amount, most seen in this ship) for chaff or flares, or (None, 0)."""
    kind = states["countermeasure_types"][which]
    e = s.signals.cm.get(kind)
    if e is None or s.get("countermeasures") is None:
        return None, 0
    return e["amount"], e["max"]


def _cm_low(s, cfg, states, which):
    amount, full = _cm(s, which, states)
    return Result(amount is not None and full >= 2 and 0 < amount <= full * cfg["low_percent"] / 100)


def _cm_out(s, cfg, states, which):
    amount, full = _cm(s, which, states)
    return Result(amount is not None and full > 0 and amount == 0)


def chaff_low(s, cfg, states):
    return _cm_low(s, cfg, states, "chaff")


def chaff_out(s, cfg, states):
    return _cm_out(s, cfg, states, "chaff")


def flares_low(s, cfg, states):
    return _cm_low(s, cfg, states, "flares")


def flares_out(s, cfg, states):
    return _cm_out(s, cfg, states, "flares")


# --------------------------------------------------------------------------- registry
# name -> (function, fields it needs). If any needed field goes missing, the alert is off.
# For terrain: needs prox + speed, plus EITHER radar_altitude OR (altitude + vertical_speed).
RULES = {
    "pilot_online": (pilot_online, [["locomotion", "crew_role"]]),
    "pull_up":      (pull_up,      [["radar_altitude", "vertical_speed"]]),
    "terrain":      (terrain,      [["prox_light", "speed", "radar_altitude"],
                                    ["prox_light", "speed", "altitude", "vertical_speed"]]),
    "missile":      (missile,      [["missile_light"]]),
    "chaff":        (chaff,        [["missile_light"]]),
    "lock":         (lock,         [["missile_light"]]),
    "sink_rate":    (sink_rate,    [["radar_altitude", "vertical_speed"]]),
    "too_low_gear": (too_low_gear, [["radar_altitude", "speed", "gear"]]),
    "proximity":    (proximity,    [["prox_light"]]),
    "decoupled":    (decoupled,    [["coupled"]]),
    "coupled":      (coupled,      [["coupled"]]),
    "weapon_inop":  (weapon_inop,  [["weapon_list"]]),
    "drives_damaged": (drives_damaged, [["thr_light"]]),
    "drives_critical": (drives_critical, [["thr_light"]]),
    "gear_up":      (gear_up,      [["gear"]]),
    "gear_down":    (gear_down,    [["gear"]]),
    "touchdown":    (touchdown,    [["is_landed"]]),
    "quantum_on":   (quantum_on,   [["qdrv_light"], ["quantum_state"]]),
    "quantum_jump": (quantum_jump, [["qdrv_light"], ["quantum_state"]]),
    "quantum_complete": (quantum_complete, [["qdrv_light"], ["quantum_state"]]),
    "quantum_off":  (quantum_off,  [["qdrv_light"], ["quantum_state"]]),
    "systems":      (systems,      [["power_state"]]),
    "takeoff":      (takeoff,      [["is_landed"]]),
    "atmo_enter":   (atmo_enter,   [["atmospheric_density"]]),
    "atmo_leave":   (atmo_leave,   [["atmospheric_density"]]),
    "surfaces_warning": (surfaces_warning, [["gear", "prox_light"]]),
    "vtol_on":      (vtol_on,      [["vtol"]]),
    "vtol_off":     (vtol_off,     [["vtol"]]),
    "wings_out":    (wings_out,    [["ship_model"]]),
    "wings_in":     (wings_in,     [["ship_model"]]),
    "bingo_fuel":   (bingo_fuel,   [["hydrogen_fuel"]]),
    "bingo_quantum": (bingo_quantum, [["quantum_fuel"]]),
    "boost_low":    (boost_low,    [["boost_critical"]]),
    "boost_ready":  (boost_ready,  [["boost_critical"]]),
    "chaff_low":    (chaff_low,    [["countermeasures"]]),
    "chaff_out":    (chaff_out,    [["countermeasures"]]),
    "flares_low":   (flares_low,   [["countermeasures"]]),
    "flares_out":   (flares_out,   [["countermeasures"]]),
    "hit":          (hit,          [["hit_light"]]),
}


def rule_available(name, state):
    """True if at least one set of the rule's needed fields is available."""
    return any(all(state.available(f) for f in option) for option in RULES[name][1])

# Official 5.0 ratio-based advisories. Never infer missing data as depleted.
def _ratio(s, cfg, field):
    v = s.get(field)
    return Result(isinstance(v,(float,int)) and not isinstance(v,bool) and 0 <= v < cfg['below_ratio'])

def _gauge(s, cfg, name):
    value, maximum = s.get(name+'_current'), s.get(name+'_max')
    return Result(isinstance(value,(int,float)) and isinstance(maximum,(int,float)) and maximum > 0 and 0 <= value/maximum < cfg['below_ratio'])

RULES.update({
    'hull_critical': (lambda s,c,st: _ratio(s,c,'hull_health'), [['hull_health']]),
    'shield_critical': (lambda s,c,st: _ratio(s,c,'shield_level') if s.get('power_state') and s.get('power_state').get('shield_generators') else OFF, [['shield_level','power_state']]),
    'oxygen_critical': (lambda s,c,st: _gauge(s,c,'oxygen'), [['oxygen_current','oxygen_max']]),
    'health_critical': (lambda s,c,st: _gauge(s,c,'health'), [['health_current','health_max']]),
})
