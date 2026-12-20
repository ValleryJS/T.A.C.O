"""One small test group per alert rule, using made-up frames."""
import unittest

from helpers import frame, settings, state_with

from betty import rules

S = settings()
STATES = S["states"]


def check(rule, f, seconds=None):
    cfg = dict(S["alerts"][rule])
    if seconds is not None:            # seconds-to-impact rules get these from the engine
        cfg.update(seconds=seconds, min_descent_mps=5)
    return getattr(rules, rule)(state_with(f), cfg, STATES)


class TestProximity(unittest.TestCase):
    def test_fires_when_prox_on_and_high(self):
        self.assertTrue(check("proximity", frame(prox="MINOR_ON", radar=800)).active)

    def test_quiet_when_low(self):
        self.assertFalse(check("proximity", frame(prox="MAJOR_ON", radar=100)).active)

    def test_quiet_when_light_nominal(self):
        self.assertFalse(check("proximity", frame(prox="NOMINAL", radar=800)).active)

    def test_fires_in_space(self):
        # 3.4e38 = no ground at all
        self.assertTrue(check("proximity", frame(prox="MAJOR_ON", radar=3.4e38)).active)

    def test_quiet_when_diving_at_the_ground(self):
        # real AC: PROX lit at 1228 m in a 300 m/s dive (4 s to impact) - terrain's job
        self.assertFalse(check("proximity", frame(prox="MAJOR_ON", radar=1228, vs=-300)).active)


class TestMissileAndLock(unittest.TestCase):
    def test_major_is_missile(self):
        self.assertTrue(check("missile", frame(misl="MAJOR_FLASHING")).active)
        self.assertFalse(check("lock", frame(misl="MAJOR_FLASHING")).active)

    def test_minor_is_lock(self):
        self.assertTrue(check("lock", frame(misl="MINOR_ON")).active)
        self.assertFalse(check("missile", frame(misl="MINOR_ON")).active)

    def test_nominal_is_nothing(self):
        self.assertFalse(check("missile", frame()).active)
        self.assertFalse(check("lock", frame()).active)


class TestHit(unittest.TestCase):
    def test_hit_light(self):
        self.assertTrue(check("hit", frame(hit="MAJOR_FLASHING")).active)
        self.assertFalse(check("hit", frame(hit="OFF")).active)


class TestSinkRate(unittest.TestCase):          # seconds to impact (10 s here)
    def test_close_to_impact(self):
        self.assertTrue(check("sink_rate", frame(radar=250, vs=-35), seconds=10).active)   # 7.1 s

    def test_plenty_of_time(self):
        self.assertFalse(check("sink_rate", frame(radar=400, vs=-35), seconds=10).active)  # 11.4 s


class TestPullUp(unittest.TestCase):            # seconds to impact (5 s here)
    def test_close_to_impact(self):
        self.assertTrue(check("pull_up", frame(radar=120, vs=-60), seconds=5).active)      # 2 s

    def test_plenty_of_time(self):
        self.assertFalse(check("pull_up", frame(radar=400, vs=-60), seconds=5).active)     # 6.7 s


class TestTooLowGear(unittest.TestCase):
    def test_low_slow_gear_up(self):
        self.assertTrue(check("too_low_gear", frame(radar=30, speed=40, vs=-3, gear="RETRACTED")).active)

    def test_gear_down_is_fine(self):
        self.assertFalse(check("too_low_gear", frame(radar=30, speed=40, vs=-3, gear="DEPLOYED")).active)

    def test_fast_is_fine(self):
        self.assertFalse(check("too_low_gear", frame(radar=30, speed=90, vs=-3, gear="RETRACTED")).active)


class TestTerrain(unittest.TestCase):
    def test_prox_low_fast(self):
        r = check("terrain", frame(prox="MINOR_ON", radar=150, speed=120))
        self.assertTrue(r.active)
        self.assertFalse(r.approximate)

    def test_slow_is_fine(self):
        self.assertFalse(check("terrain", frame(prox="MINOR_ON", radar=150, speed=50)).active)

    def test_fallback_without_radar_altitude(self):
        # 3.4e38 = the game's "no reading" -> radar altitude unknown -> fall back
        r = check("terrain", frame(prox="MAJOR_ON", radar=3.4e38, alt=1500, vs=-20, speed=120))
        self.assertTrue(r.active)
        self.assertTrue(r.approximate)

    def test_fallback_needs_descent(self):
        r = check("terrain", frame(prox="MAJOR_ON", radar=3.4e38, alt=1500, vs=5, speed=120))
        self.assertFalse(r.active)


class TestUnknownValues(unittest.TestCase):
    def test_no_data_never_fires(self):
        from betty.state import GameState
        from betty.profiles import prepare
        cfgs, fields, schema = prepare(S, "5.0", experimental=True)
        empty = GameState(fields, schema=schema)
        for name, (func, _) in rules.RULES.items():
            cfg = dict(cfgs["alerts"][name], seconds=10, min_descent_mps=5)
            self.assertFalse(func(empty, cfg, STATES).active, name)

    def test_left_out_zero_means_zero(self):
        # The game leaves vertical speed out when it's 0 -> must read as 0, not "unknown"
        s = state_with(frame(drop=["vertical_speed_indicator"]))
        self.assertEqual(s.get("vertical_speed"), 0.0)


if __name__ == "__main__":
    unittest.main()
