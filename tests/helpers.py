"""Small made-up frames for the tests, shaped like real LIVE 4.10 frames."""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from betty import config                       # noqa: E402
from betty.engine import Engine                # noqa: E402
from betty.ships import ShipClasses            # noqa: E402
from betty.sound import FakePlayer             # noqa: E402
from betty.state import GameState              # noqa: E402

# The thresholds the tests expect (= the starting placeholders), so tuning
# settings.toml later doesn't break the tests.
TEST_THRESHOLDS = {
    "too_low_gear": {"below_m": 50, "speed_below_mps": 60},
    "terrain":      {"below_m": 200, "speed_above_mps": 80, "vs_below_mps": 0.01, "fallback_enabled": True,
                     "fallback_near_planet_below_m": 3000, "fallback_vs_below_mps": -10},
    "proximity":    {"not_below_m": 300},
}


def settings():
    s = copy.deepcopy(config.load_settings())
    for name, values in TEST_THRESHOLDS.items():
        s["alerts"][name].update(values)
    s["engine"]["confirm_seconds"] = 1.5
    s["engine"]["clear_seconds"] = 0.5
    for a in s["alerts"].values():
        a["enabled"] = True                  # test every alert, whatever settings.toml switches off
        a.pop("confirm_seconds", None)       # 1.5 s everywhere in tests...
    s["alerts"]["pull_up"]["confirm_seconds"] = 0.3    # ...except the two fast, spike-filtered alerts
    s["alerts"]["terrain"]["confirm_seconds"] = 0.3
    s["alerts"]["missile"]["confirm_seconds"] = 0.3    # missile + its 'Chaff, flares' callout
    s["alerts"]["chaff"]["confirm_seconds"] = 0.3
    s["alerts"]["chaff"].update(repeat_seconds=2, max_plays=2, cooldown_seconds=0)
    s["spike_filter"].update({"enabled": True, "fields": ["radar_altitude"], "window_frames": 5,
                              "max_jump_percent": 50, "min_jump_m": 20, "accept_after_seconds": 0.5})
    s["alerts"]["hit"].update(enabled=True, cooldown_seconds=4, quiet_seconds=0)   # generic one-shot tests
    s["alerts"]["sink_rate"]["min_descent_mps"] = 5     # older tests; real values tested in test_descent.py
    s["alerts"]["sink_rate"]["min_dive_angle_deg"] = 0  # (steep-dive rule tested in test_descent.py)
    s["alerts"]["pull_up"]["min_descent_mps"] = 5
    s["landing_mute"]["speed_below_mps"] = 40
    s["time_to_impact"]["min_descent_mps"] = 5
    s["ship_classes"].update({"default": "medium",
                              "small": {"sink_rate_seconds": 8, "pull_up_seconds": 4},
                              "medium": {"sink_rate_seconds": 10, "pull_up_seconds": 5},
                              "heavy": {"sink_rate_seconds": 15, "pull_up_seconds": 8}})
    return s


# A fixed ship table for the tests (the real ship_classes.toml may grow).
TEST_SHIPS = {"ships": {"ANVL_Lightning_F8C": "small", "DRAK_Cutlass_Black": "medium",
                        "MISC_Hull_C": "heavy"},
              "families": {"DRAK_Cutlass_": "medium"}}


def make_engine(st, player):
    return Engine(st, player, ShipClasses(TEST_SHIPS, st["ship_classes"]))


def field_map():
    return config.load_field_map()


def frame(radar=1000.0, alt=2000.0, vs=0.0, speed=100.0, gear="RETRACTED",
          prox="NOMINAL", misl="NOMINAL", hit="NOMINAL", landed=False, drop=(), model=""):
    """One vehicle frame. `drop` = field names to leave out (like protobuf does for zeros)."""
    instruments = {"speed": speed, "altitude": alt, "radar_altitude": radar,
                   "vertical_speed_indicator": vs}
    for name in drop:
        instruments.pop(name, None)
    return {"vehicle": {"state": {
        "name": "Test Ship", "class_name": model,
        "annunciators": {"prox": "ANNUNCIATOR_STATE_" + prox, "misl": "ANNUNCIATOR_STATE_" + misl,
                         "hit": "ANNUNCIATOR_STATE_" + hit, "pwr": "ANNUNCIATOR_STATE_NOMINAL"},
        "flight": {"state": {"is_landed": landed, "gear": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_" + gear},
                   "instruments": instruments}}}}


def new_state(spike=True):
    st = settings()
    return GameState(field_map(), stale_after_s=st["connection"]["stale_after_seconds"],
                     missing_after_s=st["engine"]["missing_field_after_seconds"],
                     spike_filter=st["spike_filter"] if spike else None)


def state_with(f, t=100.0):
    s = new_state()
    s.update(f, t)
    return s


def run(frames_and_times, spike=True):
    """Feed [(t, frame), ...] through a fresh state + engine. Returns (engine, player, state)."""
    st = settings()
    state = new_state(spike)
    player = FakePlayer(seconds=1.0)
    engine = make_engine(st, player)
    for t, f in frames_and_times:
        if f is None:
            state.tick(t)
        else:
            state.update(f, t)
        engine.tick(state, t)
    return engine, player, state


def hold(f, start, seconds, hz=20):
    """The same frame repeated for `seconds` at `hz` frames per second."""
    n = int(seconds * hz)
    return [(start + i / hz, f) for i in range(n)]
