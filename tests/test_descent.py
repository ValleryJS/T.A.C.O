"""2026-11-28 free-flight feedback: sink rate / pull up need a real descent, terrain needs
a descent, and 'Control surface retracted' waits 2 s. Numbers from the Corsair recording."""
import unittest

from helpers import field_map, frame, hold, make_engine, settings

from betty.sound import FakePlayer
from betty.state import GameState


def run(seq, real=True):
    st = settings()
    if real:
        st["alerts"]["sink_rate"]["min_descent_mps"] = 25   # these tests are about the descent
        st["alerts"]["sink_rate"]["min_dive_angle_deg"] = 0  # minimum only
        st["alerts"]["pull_up"]["min_descent_mps"] = 30
        st["alerts"]["terrain"]["vs_below_mps"] = -10
    state = GameState(field_map(), wing_guns={"DRAK_Corsair": "_S5"})
    engine = make_engine(st, FakePlayer())
    for t, f in seq:
        state.update(f, t)
        engine.tick(state, t)
    return engine


class TestSinkAndPull(unittest.TestCase):
    def test_low_level_gentle_dip_is_quiet(self):
        # Corsair (heavy) at 150 m dipping 18 m/s = 8.3 s to impact - used to call both
        e = run(hold(frame(model="MISC_Hull_C", radar=150, vs=-18, speed=130), 0, 3))   # heavy
        self.assertNotIn("sink_rate", e.active_alerts())
        self.assertNotIn("pull_up", e.active_alerts())

    def test_real_dive_still_calls(self):
        # 23:16 crash dive: -200 m/s at 2,000 m = 10 s to impact (heavy: sink 15 s, pull 8 s)
        e = run(hold(frame(model="MISC_Hull_C", radar=1500, vs=-200, speed=220), 0, 3))  # heavy
        self.assertIn("sink_rate", e.active_alerts())
        self.assertIn("pull_up", e.active_alerts())

    def test_sink_but_not_yet_pull(self):
        # dropping 27 m/s: fast enough for sink rate (25) but not pull up (30)
        e = run(hold(frame(model="MISC_Hull_C", radar=100, vs=-27, speed=90), 0, 3))
        self.assertIn("sink_rate", e.active_alerts())
        self.assertNotIn("pull_up", e.active_alerts())


class TestSteepDive(unittest.TestCase):
    """Sink rate needs a STEEP and FAST dive (shipped values: 60 m/s, 30 deg)."""

    def calls(self, radar, vs, speed):
        st = settings()
        st["alerts"]["sink_rate"].update(min_descent_mps=60, min_dive_angle_deg=30)
        state = GameState(field_map())
        engine = make_engine(st, FakePlayer())
        for t, f in hold(frame(model="MISC_Hull_C", radar=radar, vs=vs, speed=speed), 0, 3):
            state.update(f, t)
            engine.tick(state, t)
        return "sink_rate" in engine.active_alerts()

    def test_real_dive_calls(self):
        self.assertTrue(self.calls(radar=1300, vs=-215, speed=222))      # 23:16 crash dive, 76 deg

    def test_shallow_fast_approach_is_quiet(self):
        self.assertFalse(self.calls(radar=250, vs=-43, speed=144))       # PU approach, 17 deg

    def test_fast_but_shallow_is_quiet(self):
        self.assertFalse(self.calls(radar=500, vs=-65, speed=200))       # 19 deg

    def test_slow_steep_letdown_is_quiet(self):
        self.assertFalse(self.calls(radar=300, vs=-30, speed=36))        # your 23:32 descent


class TestBrakingOut(unittest.TestCase):
    """Already pulling out of a dive -> no sink rate / pull up (real 23:26 Corsair dive)."""

    def fly(self, profile):
        st = settings()
        st["alerts"]["sink_rate"].update(min_descent_mps=60, min_dive_angle_deg=30)
        st["alerts"]["pull_up"].update(min_descent_mps=50)
        state = GameState(field_map())
        player = FakePlayer()
        engine = make_engine(st, player)
        for t, radar, vs in profile:
            f = frame(model="MISC_Hull_C", radar=radar, vs=vs, speed=abs(vs) * 1.15)   # ~60 deg dive
            state.update(f, t)
            engine.tick(state, t)
        return [c[2] for c in player.calls if c[1] == "play"]

    def test_braking_recovery_is_quiet(self):
        # from 23:26:16: descent 140 -> 20 m/s, slowing ~19 m/s each second, ends at ~165 m
        profile, radar, vs, t = [], 900.0, -140.0, 0.0
        while vs < -15:
            profile.append((t, radar, vs))
            t += 0.06; radar += vs * 0.06; vs += 19 * 0.06
        self.assertNotIn("pull_up", self.fly(profile))

    def test_dive_still_speeding_up_warns(self):
        # crash-style: descent growing toward the ground
        profile, radar, vs, t = [], 2400.0, -150.0, 0.0
        while radar > 50:
            profile.append((t, radar, vs))
            t += 0.06; radar += vs * 0.06; vs -= 5 * 0.06
        said = self.fly(profile)
        self.assertIn("sink_rate", said)
        self.assertIn("pull_up", said)


class TestFasterWarnsHigher(unittest.TestCase):
    """Warning height = descent x seconds + stopping height (descent^2 / 2 x braking)."""

    def pull_up_height(self, descent):
        from betty import rules
        from betty.state import GameState as GS
        st = GS(field_map())
        cfg = {"min_descent_mps": 50, "seconds": 1.5, "braking_mps2": 35}
        lo, hi = 0.0, 5000.0                 # find the radar altitude where it starts to fire
        while hi - lo > 1:
            mid = (lo + hi) / 2
            st2 = GS(field_map())
            st2.update(frame(radar=mid, vs=-descent, speed=descent * 1.2), 0)
            if rules.too_close(st2, cfg):
                lo = mid
            else:
                hi = mid
        return lo

    def test_twice_as_fast_warns_much_higher(self):
        h100, h200 = self.pull_up_height(100), self.pull_up_height(200)
        self.assertAlmostEqual(h100, 100 * 1.5 + 100 ** 2 / 70, delta=2)    # 293 m
        self.assertAlmostEqual(h200, 200 * 1.5 + 200 ** 2 / 70, delta=2)    # 871 m
        self.assertGreater(h200, 2.5 * h100)

    def test_without_braking_value_it_is_plain_time_to_impact(self):
        from betty import rules
        from betty.state import GameState as GS
        st2 = GS(field_map())
        st2.update(frame(radar=290, vs=-100, speed=120), 0)
        self.assertTrue(rules.too_close(st2, {"min_descent_mps": 50, "seconds": 3}))
        self.assertFalse(rules.too_close(st2, {"min_descent_mps": 50, "seconds": 2.8}))


class TestTerrain(unittest.TestCase):
    def test_climbing_with_prox_is_quiet(self):
        # 23:08:12 / 23:09:22: PROX on, 100-120 m, 80-95 m/s, CLIMBING 10-20 m/s
        e = run(hold(frame(radar=110, vs=15, speed=90, prox="MAJOR_ON"), 0, 3))
        self.assertNotIn("terrain", e.active_alerts())

    def test_level_fast_with_prox_is_quiet(self):
        e = run(hold(frame(radar=110, vs=0, speed=130, prox="MAJOR_ON"), 0, 3))
        self.assertNotIn("terrain", e.active_alerts())

    def test_descending_fast_with_prox_calls(self):
        # 23:09:42: 172 m, -21.7 m/s, 131 m/s, PROX on
        e = run(hold(frame(radar=170, vs=-21, speed=131, prox="MINOR_ON"), 0, 3))
        self.assertIn("terrain", e.active_alerts())


class TestWingsRetractedDelay(unittest.TestCase):
    def corsair(self, wings_out):
        f = frame(model="DRAK_Corsair")
        guns = [{"name": "BEHR_LaserCannon_S4_1", "is_powered": True, "ready_to_fire": True}]
        if wings_out:
            guns.append({"name": "BEHR_LaserCannon_S5_1", "is_powered": True, "ready_to_fire": True})
        f["weapons"] = {"weapons": guns, "countermeasures": []}
        return f

    def test_retracted_waits_2_s(self):
        st = settings()
        st["alerts"]["wings_in"]["confirm_seconds"] = 2.0
        st["alerts"]["wings_out"]["confirm_seconds"] = 0.3
        state = GameState(field_map(), wing_guns={"DRAK_Corsair": "_S5"})
        player = FakePlayer()
        engine = make_engine(st, player)
        seq = hold(self.corsair(True), 0, 5) + hold(self.corsair(False), 5, 5)
        for t, f in seq:
            state.update(f, t)
            engine.tick(state, t)
        t_in = [c[0] for c in player.calls if c[1:] == ("play", "wings_in")]
        self.assertEqual(len(t_in), 1)
        self.assertAlmostEqual(t_in[0], 7.0, delta=0.15)        # guns gone at 5.0 s + 2 s


class TestNoShipLeak(unittest.TestCase):
    def test_spartan_after_corsair_says_nothing(self):
        """Real 2026-11-28: crash the Corsair, spawn in a Spartan (sends NO vehicle section,
        only weapons with 0 decoys / 0 noise) -> no Bingo flares/chaff, no Control surface."""
        st = settings()
        state = GameState(field_map(), wing_guns={"DRAK_Corsair": "_S5"})
        player = FakePlayer()
        engine = make_engine(st, player)

        def corsair():
            f = frame(model="DRAK_Corsair")
            f["weapons"] = {"weapons": [{"name": "BEHR_LaserCannon_S5_1", "is_powered": True, "ready_to_fire": True},
                                        {"name": "BEHR_LaserCannon_S4_1", "is_powered": True, "ready_to_fire": True}],
                            "countermeasures": [{"type": "COUNTERMEASURE_TYPE_DECOY", "amount": 8},
                                                {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": 4}]}
            return f
        spartan = {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED",
                                       "crew_role": "ACTOR_CREW_ROLE_PILOT"}},
                   "weapons": {"weapons": [{"name": "GATS_BallisticGatling_S2_1", "is_powered": True, "ready_to_fire": True}],
                               "countermeasures": [{"type": "COUNTERMEASURE_TYPE_DECOY", "amount": 0},
                                                   {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": 0}]}}
        on_foot = {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"}}}
        seq = hold(corsair(), 0, 10) + hold(on_foot, 10, 20) + hold(spartan, 30, 10)
        for t, f in seq:
            state.update(f, t)
            engine.tick(state, t)
        said = [c[2] for c in player.calls if c[1] == "play"]
        for name in ("flares_out", "chaff_out", "wings_in", "wings_out", "weapon_inop"):
            self.assertNotIn(name, said)


class TestRespawnSameShip(unittest.TestCase):
    def test_no_coupled_when_spawning_in_another_corsair(self):
        """Decoupled in a Corsair, out of it (on foot, actor frames only), then into a NEW
        Corsair that starts coupled -> must NOT say "Coupled"."""
        from test_callouts import ship
        st = settings()
        state = GameState(field_map())
        player = FakePlayer()
        engine = make_engine(st, player)
        on_foot = {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"}}}
        seq = hold(ship(model="DRAK_Corsair"), 0, 10) + hold(ship(model="DRAK_Corsair", coupled=False), 10, 10)
        seq += hold(on_foot, 20, 15) + hold(ship(model="DRAK_Corsair"), 35, 10)
        for t, f in seq:
            state.update(f, t)
            engine.tick(state, t)
        said = [c[2] for c in player.calls if c[1] == "play"]
        self.assertEqual(said.count("decoupled"), 1)
        self.assertNotIn("coupled", said)


class TestDeployGearOnce(unittest.TestCase):
    def test_hovering_low_says_it_once(self):
        st = settings()
        st["alerts"]["too_low_gear"].update(repeat_seconds=0, cooldown_seconds=30)
        state = GameState(field_map())
        player = FakePlayer()
        engine = make_engine(st, player)
        for t, f in hold(frame(radar=20, speed=5, vs=-2, gear="RETRACTED"), 0, 40):   # sinking slowly 40 s
            state.update(f, t)
            engine.tick(state, t)
        self.assertEqual([c[2] for c in player.calls if c[1] == "play"].count("too_low_gear"), 1)


class TestDeployGearOnlyDescending(unittest.TestCase):
    def test_hovering_or_climbing_gear_up_is_quiet(self):
        # real 00:38:50 Valkyrie: took off in the New Babbage hangar, hovered at 39 m gear-up
        st = settings()
        state = GameState(field_map())
        player = FakePlayer()
        engine = make_engine(st, player)
        seq = hold(frame(radar=39, speed=0, vs=0, gear="RETRACTED"), 0, 10)
        seq += hold(frame(radar=39, speed=3, vs=+2, gear="RETRACTED"), 10, 10)
        for t, f in seq:
            state.update(f, t)
            engine.tick(state, t)
        self.assertNotIn("too_low_gear", [c[2] for c in player.calls])


class TestShippedValues(unittest.TestCase):
    def test_settings(self):
        from betty import config
        a = config.load_settings()["alerts"]
        self.assertEqual(a["sink_rate"]["min_descent_mps"], 60)
        self.assertEqual(a["sink_rate"]["min_dive_angle_deg"], 30)
        self.assertEqual(config.load_settings()["time_to_impact"]["braking_margin"], 0.8)
        self.assertEqual(a["pull_up"]["min_descent_mps"], 50)
        self.assertEqual(a["too_low_gear"]["repeat_seconds"], 0)
        self.assertEqual(a["too_low_gear"]["cooldown_seconds"], 30)
        c = config.load_settings()["ship_classes"]
        self.assertEqual((c["heavy"]["sink_rate_seconds"], c["heavy"]["pull_up_seconds"], c["heavy"]["braking_mps2"]), (5, 2.5, 18))
        self.assertEqual((c["small"]["sink_rate_seconds"], c["small"]["pull_up_seconds"], c["small"]["braking_mps2"]), (3, 1.5, 35))
        self.assertEqual(a["terrain"]["vs_below_mps"], -10)
        self.assertEqual(a["wings_in"]["confirm_seconds"], 2.0)


if __name__ == "__main__":
    unittest.main()
