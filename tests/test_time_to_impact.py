"""sink_rate / pull_up by seconds to impact, scaled by ship size class.

Test numbers (fixed in helpers.py, same as the starting settings):
    small  (F8C):      sink_rate < 8 s,  pull_up < 4 s
    medium (Cutlass):  sink_rate < 10 s, pull_up < 5 s   <- also unknown ships
    heavy  (Hull C):   sink_rate < 15 s, pull_up < 8 s
"""
import logging
import unittest

from helpers import TEST_SHIPS, frame, hold, run, settings

from betty.rules import time_to_impact
from betty.ships import ShipClasses

SHIPS = {"small": "ANVL_Lightning_F8C", "medium": "DRAK_Cutlass_Black", "heavy": "MISC_Hull_C"}
LIMITS = {"small": (8, 4), "medium": (10, 5), "heavy": (15, 8)}   # (sink_rate, pull_up) seconds
VS = -20.0                                                         # m/s for the edge tests


def fly(seconds_to_impact, ship, vs=VS, **kw):
    """Hold a frame whose seconds-to-impact is exactly `seconds_to_impact` for 2.5 s."""
    f = frame(radar=seconds_to_impact * -vs, vs=vs, model=ship, **kw)
    return run(hold(f, 0, 2.5))


class TestClassEdges(unittest.TestCase):
    def test_every_class_at_its_edges(self):
        for cls, ship in SHIPS.items():
            sink_s, pull_s = LIMITS[cls]
            with self.subTest(cls=cls, alert="sink_rate just inside"):
                e, _, _ = fly(sink_s - 0.1, ship)
                self.assertEqual(e.ship_class, cls)
                self.assertIn("sink_rate", e.active_alerts())
                self.assertNotIn("pull_up", e.active_alerts())
            with self.subTest(cls=cls, alert="sink_rate just outside"):
                e, _, _ = fly(sink_s + 0.1, ship)
                self.assertEqual(e.active_alerts(), [])
            with self.subTest(cls=cls, alert="pull_up just inside"):
                e, p, _ = fly(pull_s - 0.1, ship)
                self.assertIn("pull_up", e.active_alerts())
                self.assertEqual(p.calls[0][2], "pull_up")      # pull_up outranks sink_rate
            with self.subTest(cls=cls, alert="pull_up just outside"):
                e, _, _ = fly(pull_s + 0.1, ship)
                self.assertNotIn("pull_up", e.active_alerts())
                self.assertIn("sink_rate", e.active_alerts())

    def test_same_situation_different_ship(self):
        # 9 s to impact: medium (10 s) and heavy (15 s) say SINK RATE, the small F8C (8 s) doesn't yet.
        results = {cls: "sink_rate" in fly(9, ship)[0].active_alerts() for cls, ship in SHIPS.items()}
        self.assertEqual(results, {"small": False, "medium": True, "heavy": True})


class TestWhenNotComputed(unittest.TestCase):
    def test_descent_must_beat_5_mps(self):
        # 10 m up drifting down at 4.9 m/s = 2 s to impact, but too slow to count
        e, _, _ = fly(2, SHIPS["small"], vs=-4.9)
        self.assertEqual(e.active_alerts(), [])
        e, _, _ = fly(2, SHIPS["small"], vs=-5.1)
        self.assertIn("pull_up", e.active_alerts())

    def test_no_reading_altitude(self):
        e, _, _ = run(hold(frame(radar=3.4e38, vs=-80, model=SHIPS["small"]), 0, 2.5))
        self.assertEqual(e.active_alerts(), [])

    def test_climbing(self):
        e, _, _ = run(hold(frame(radar=20, vs=30, model=SHIPS["small"]), 0, 2.5))
        self.assertEqual(e.active_alerts(), [])

    def test_formula(self):
        # the F8C approach: 220 m at 43 m/s
        from helpers import state_with
        s = state_with(frame(radar=220, vs=-43))
        self.assertAlmostEqual(time_to_impact(s, 5), 220 / 43, places=3)


class TestLandingMuteStillApplies(unittest.TestCase):
    def test_gear_down_and_slow(self):
        f = frame(radar=20, vs=-10, speed=20, gear="DEPLOYED", model=SHIPS["heavy"])   # 2 s
        e, p, _ = run(hold(f, 0, 2.5))
        self.assertTrue(e.muted)
        self.assertEqual(p.calls, [])


class TestShipClasses(unittest.TestCase):
    def setUp(self):
        self.ships = ShipClasses(TEST_SHIPS, settings()["ship_classes"])

    def test_known_and_case_insensitive(self):
        self.assertEqual(self.ships.classify("anvl_lightning_f8c"), ("small", True))

    def test_family_prefix(self):
        self.assertEqual(self.ships.classify("DRAK_Cutlass_Red"), ("medium", True))

    def test_unknown_is_medium_and_logged_once(self):
        with self.assertLogs("betty", level=logging.WARNING) as logs:
            for _ in range(5):
                self.assertEqual(self.ships.classify("RSI_Zeus_ES"), ("medium", False))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("RSI_Zeus_ES", logs.output[0])

    def test_no_ship_is_not_logged(self):
        logger = logging.getLogger("betty")
        with self.assertNoLogs(logger, level=logging.WARNING):
            self.assertEqual(self.ships.classify(""), ("medium", False))

    def test_real_files_load(self):
        from betty import config
        st = config.load_settings()
        from betty.ships import load_ship_db
        real = ShipClasses(config.load_ship_classes(), st["ship_classes"], load_ship_db(config.ship_db_path()))
        self.assertEqual(real.classify("ANVL_Lightning_F8C")[0], "small")


class TestStatusLine(unittest.TestCase):
    def test_shows_ship_and_class(self):
        from betty.__main__ import status_line

        class Conn:
            status, target = "CONNECTED", "127.0.0.1:2942"

            def fps(self, now):
                return 17.0
        e, _, s = run(hold(frame(radar=220, vs=-43, model=SHIPS["small"]), 0, 2.5))
        line = status_line(Conn(), s, e, 2.5)
        self.assertIn("ANVL_Lightning_F8C (small)", line)
        self.assertIn("impact 5.1s", line)


if __name__ == "__main__":
    unittest.main()
