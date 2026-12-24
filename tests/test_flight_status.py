"""Primary drives damaged / critical, landing gear up / down, entering / leaving atmosphere,
and 'Warning, control surfaces deployed'."""
import unittest

from helpers import field_map, frame, hold, make_engine, settings

from betty.sound import FakePlayer
from betty.state import GameState


def f(thr="NOMINAL", gear="RETRACTED", air=0.0, prox="NOMINAL", wings_out=False, model="DRAK_Corsair"):
    fr = frame(model=model, gear=gear, prox=prox)
    st = fr["vehicle"]["state"]
    st["annunciators"]["thr"] = "ANNUNCIATOR_STATE_" + thr
    st["flight"]["instruments"]["atmospheric_density"] = air
    guns = [{"name": "BEHR_LaserCannon_S4_1", "is_powered": True, "ready_to_fire": True}]
    if wings_out:
        guns.append({"name": "BEHR_LaserCannon_S5_1", "is_powered": True, "ready_to_fire": True})
    fr["weapons"] = {"weapons": guns, "countermeasures": []}
    return fr


def run(seq):
    st = settings()
    for name in ("drives_damaged", "drives_critical"):
        st["alerts"][name]["confirm_seconds"] = 1.5
    st["alerts"]["drives_critical"]["major_alone_seconds"] = 8
    state = GameState(field_map(), wing_guns={"DRAK_Corsair": "_S5"})
    player = FakePlayer()
    engine = make_engine(st, player)
    for t, fr in seq:
        state.update(fr, t)
        engine.tick(state, t)
    return [c[2] for c in player.calls if c[1] == "play"]


class TestDrives(unittest.TestCase):
    def test_quantum_jump_blinks_are_ignored(self):
        # PU 2026-11-25: THR blinked MAJOR for 0.2-5.1 s after jumps, no damage
        seq = hold(f(), 0, 4)
        for start in (4, 20, 40):
            seq += hold(f(thr="MAJOR_ON"), start, 5.1) + hold(f(), start + 5.1, 10)
        said = run(seq)
        self.assertNotIn("drives_critical", said)
        self.assertNotIn("drives_damaged", said)

    def test_damaged_then_critical(self):
        # Corsair crash: MINOR for 45 s, then MAJOR
        said = run(hold(f(), 0, 4) + hold(f(thr="MINOR_ON"), 4, 10) + hold(f(thr="MAJOR_ON"), 14, 5))
        self.assertEqual([x for x in said if x.startswith("drives")], ["drives_damaged", "drives_critical"])

    def test_straight_to_major_for_long(self):
        said = run(hold(f(), 0, 4) + hold(f(thr="MAJOR_ON"), 4, 10))
        self.assertIn("drives_critical", said)


class TestGear(unittest.TestCase):
    def test_up_and_down_on_change_only(self):
        seq = hold(f(gear="DEPLOYED"), 0, 4)                       # boarding: gear down, say nothing
        seq += hold(f(gear="RETRACTING"), 4, 2) + hold(f(gear="RETRACTED"), 6, 4)
        seq += hold(f(gear="DEPLOYING"), 10, 2) + hold(f(gear="DEPLOYED"), 12, 4)
        said = run(seq)
        self.assertEqual([x for x in said if x.startswith("gear")], ["gear_up", "gear_down"])


class TestQuantumTravel(unittest.TestCase):
    def test_no_drive_warnings_during_a_jump(self):
        # real 00:24:36-00:28:14: QDRV light on, THR MAJOR for the whole 3.5-minute jump
        def qt(thr):
            fr = f(thr=thr)
            fr["vehicle"]["state"]["annunciators"]["qdrv"] = "ANNUNCIATOR_STATE_NOMINAL"
            return fr
        said = run(hold(qt("NOMINAL"), 0, 5) + hold(qt("MAJOR_ON"), 5, 60) + hold(f(), 65, 5))
        self.assertNotIn("drives_critical", said)
        self.assertNotIn("drives_damaged", said)


class TestTouchdownTakeoff(unittest.TestCase):
    def landed_f(self, landed):
        fr = f(gear="DEPLOYED")
        fr["vehicle"]["state"]["flight"]["state"]["is_landed"] = landed
        return fr

    def test_takeoff_then_touchdown(self):
        seq = hold(self.landed_f(True), 0, 5)            # spawned landed: say nothing
        seq += hold(self.landed_f(False), 5, 10) + hold(self.landed_f(True), 15, 5)
        said = run(seq)
        self.assertEqual([x for x in said if x in ("touchdown", "takeoff")], ["takeoff", "touchdown"])

    def test_bounce_is_not_a_touchdown(self):
        seq = hold(self.landed_f(False), 0, 5)
        seq += hold(self.landed_f(True), 5, 0.4) + hold(self.landed_f(False), 5.4, 5)   # 0.4 s skip
        self.assertNotIn("touchdown", run(seq))


class TestAtmosphere(unittest.TestCase):
    def test_leave_and_enter(self):
        seq = hold(f(air=1.2), 0, 4) + hold(f(air=0.0), 4, 5) + hold(f(air=0.3), 9, 5)
        said = run(seq)
        self.assertEqual([x for x in said if x.startswith("atmo")], ["atmo_leave", "atmo_enter"])

    def test_spawning_in_atmosphere_says_nothing(self):
        self.assertEqual([x for x in run(hold(f(air=0.35), 0, 6)) if x.startswith("atmo")], [])

    def test_a_short_flicker_is_ignored(self):
        seq = hold(f(air=0.0), 0, 4) + hold(f(air=0.001), 4, 1) + hold(f(air=0.0), 5, 4)
        self.assertEqual([x for x in run(seq) if x.startswith("atmo")], [])


class TestStationHangar(unittest.TestCase):
    """2026-11-29 Ironclad: inside a station hangar - no planet (altitude 'none'), floor 19 m
    below, air 1.2. No 'deploy landing gear' while hovering, no 'leaving atmosphere' outside."""

    def hangar(self, air, gear="RETRACTED", speed=0.0):
        fr = f(gear=gear, air=air)
        ins = fr["vehicle"]["state"]["flight"]["instruments"]
        ins.update(altitude=3.4e38, radar_altitude=19.0, speed=speed)
        return fr

    def test_hover_gear_up_in_hangar(self):
        said = run(hold(self.hangar(1.2, gear="DEPLOYED"), 0, 4) + hold(self.hangar(1.2), 4, 6))
        self.assertNotIn("too_low_gear", said)

    def test_leaving_the_hangar(self):
        said = run(hold(self.hangar(1.2), 0, 5) + hold(self.hangar(0.0, speed=20), 5, 6))
        self.assertNotIn("atmo_leave", said)

    def test_planet_still_warns(self):
        fr = f(gear="RETRACTED")
        fr["vehicle"]["state"]["flight"]["instruments"].update(radar_altitude=20.0, speed=5.0, altitude=900.0,
                                                               vertical_speed_indicator=-3.0)
        self.assertIn("too_low_gear", run(hold(fr, 0, 4)))


class TestControlSurfacesWarning(unittest.TestCase):
    def test_wings_out_gear_down_prox(self):
        seq = hold(f(wings_out=True), 0, 4) + hold(f(wings_out=True, gear="DEPLOYED", prox="MINOR_ON"), 4, 3)
        self.assertIn("surfaces_warning", run(seq))

    def test_wings_folded_is_fine(self):
        seq = hold(f(), 0, 4) + hold(f(gear="DEPLOYED", prox="MINOR_ON"), 4, 3)
        self.assertNotIn("surfaces_warning", run(seq))

    def test_gear_up_is_fine(self):
        seq = hold(f(wings_out=True), 0, 4) + hold(f(wings_out=True, prox="MINOR_ON"), 4, 3)
        self.assertNotIn("surfaces_warning", run(seq))


if __name__ == "__main__":
    unittest.main()
