"""Automatic ship sizes from the ship list, overrides, and 'no ground alerts' cases."""
import logging
import unittest

from helpers import frame, hold, settings

from betty.engine import Engine
from betty.ships import ShipClasses, ShipMatcher, tokens
from betty.sound import FakePlayer
from betty.state import GameState

# A tiny made-up ship list in the same shape as data/ships.json (sizes as RSI writes them)
DB = [
    {"name": "F8C Lightning", "manufacturer_code": "ANVL", "size": "Small", "type": "Combat"},
    {"name": "F8C Lightning Executive Edition", "manufacturer_code": "ANVL", "size": "Small", "type": "Combat"},
    {"name": "Cutlass Black", "manufacturer_code": "DRAK", "size": "Medium", "type": "Multi-Role"},
    {"name": "Cutlass Red", "manufacturer_code": "DRAK", "size": "Medium", "type": "Support"},
    {"name": "Hull C", "manufacturer_code": "MISC", "size": "Large", "type": "Transporter"},
    {"name": "Idris-P", "manufacturer_code": "AEGS", "size": "Capital", "type": "Combat"},
    {"name": "Merlin", "manufacturer_code": "CNOU", "size": "snub", "type": "combat"},
    {"name": "Asgard", "manufacturer_code": "ANVL", "size": "Large", "type": "Combat"},
    {"name": "C2 Hercules", "manufacturer_code": "CRUS", "size": "Large", "type": "Transporter"},
    {"name": "F7C Hornet Mk II", "manufacturer_code": "ANVL", "size": "Small", "type": "Combat"},
    {"name": "Ursa", "manufacturer_code": "RSI", "size": None, "type": "Exploration"},
    {"name": "Ranger CV", "manufacturer_code": "TMBL", "size": "vehicle", "type": "ground"},
    {"name": "X1 Velocity", "manufacturer_code": "ORIG", "size": "Small", "type": "Competition"},
]
OVERRIDES = {"ships": {"ANVL_Asgard": "medium"},
             "no_ground_alerts": {"names": ["ORIG_X1", "XNAA_Nox"]}}


def ships():
    return ShipClasses(OVERRIDES, settings()["ship_classes"], DB)


def run_with(frames_and_times):
    st = settings()
    state = GameState(__import__("helpers").field_map(), spike_filter=st["spike_filter"])
    player = FakePlayer()
    engine = Engine(st, player, ships())
    for t, f in frames_and_times:
        state.update(f, t)
        engine.tick(state, t)
    return engine, player


def seated(f, role="PILOT", loc="SEATED"):
    f["actor"] = {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_" + loc,
                            "crew_role": "ACTOR_CREW_ROLE_" + role}}
    return f


class TestMatching(unittest.TestCase):
    def test_feed_names_find_the_right_ship(self):
        m = ShipMatcher(DB)
        cases = {"ANVL_Lightning_F8C": "F8C Lightning",        # word order differs
                 "ANVL_Lightning_F8C_PU_AI": "F8C Lightning",  # extra feed words ignored
                 "DRAK_Cutlass_Red": "Cutlass Red",            # the right variant
                 "MISC_Hull_C": "Hull C",
                 "CRUS_Starlifter_C2": "C2 Hercules",          # feed and list use different words
                 "ANVL_Hornet_F7C_Mk2": "F7C Hornet Mk II",    # Mk2 = Mk II
                 "AEGS_Idris_P": "Idris-P"}
        for feed, name in cases.items():
            with self.subTest(feed=feed):
                self.assertEqual(m.match(feed)["name"], name)

    def test_nonsense_does_not_match(self):
        self.assertIsNone(ShipMatcher(DB).match("RSI_Zeus_ES"))

    def test_tokens(self):
        self.assertEqual(tokens("F7C Hornet Mk II"), tokens("Hornet_F7C_MkII"))


class TestSizeClasses(unittest.TestCase):
    def test_each_official_size(self):
        s = ships()
        expected = {"CNOU_Merlin": "small",            # snub
                    "ANVL_Lightning_F8C": "small",     # Small
                    "DRAK_Cutlass_Black": "medium",    # Medium
                    "MISC_Hull_C": "heavy",            # Large
                    "AEGS_Idris_P": "heavy"}           # Capital
        for model, cls in expected.items():
            with self.subTest(model=model):
                self.assertEqual(s.info(model)["cls"], cls)
                self.assertEqual(s.info(model)["source"], "ship list")

    def test_each_class_gets_its_numbers_in_flight(self):
        # 9 s to impact at -20 m/s: only medium (10 s) and heavy (15 s) call SINK RATE.
        # 4.5 s: small (4 s) no PULL UP, medium (5 s) and heavy (8 s) yes.
        for model, sink9, pull45 in (("ANVL_Lightning_F8C", False, False),
                                     ("DRAK_Cutlass_Black", True, True),
                                     ("MISC_Hull_C", True, True)):
            with self.subTest(model=model):
                e, _ = run_with(hold(seated(frame(radar=180, vs=-20, model=model)), 0, 2.5))
                self.assertEqual("sink_rate" in e.active_alerts(), sink9)
                e, _ = run_with(hold(seated(frame(radar=90, vs=-20, model=model)), 0, 2.5))
                self.assertEqual("pull_up" in e.active_alerts(), pull45)

    def test_override_beats_the_ship_list(self):
        i = ships().info("ANVL_Asgard")                 # official Large = heavy
        self.assertEqual((i["cls"], i["source"]), ("medium", "override"))

    def test_unmatched_is_medium_and_logged_once(self):
        s = ships()
        with self.assertLogs("betty", level=logging.WARNING) as logs:
            for _ in range(4):
                self.assertEqual(s.info("RSI_Zeus_ES")["cls"], "medium")
        self.assertEqual(len(logs.output), 1)
        self.assertIn("'RSI_Zeus_ES'", logs.output[0])


GROUND = ["sink_rate", "pull_up", "too_low_gear", "terrain"]
# low, diving, slow, gear up, prox on, AND a missile: everything wants to fire
DANGER = dict(radar=40, vs=-30, speed=90, gear="RETRACTED", prox="MAJOR_ON", misl="MAJOR_FLASHING")


class TestNoGroundAlerts(unittest.TestCase):
    def check_off(self, f, reason):
        e, p = run_with(hold(f, 0, 3))
        self.assertIn(reason, e.ground_off)
        for name in GROUND:
            self.assertNotIn(name, e.active_alerts())
        self.assertIn("missile", e.active_alerts())         # missile / lock still work
        self.assertEqual(p.loop_name, "missile")
        return e

    def test_pilot_of_a_ship_gets_them(self):
        e, _ = run_with(hold(seated(frame(model="ANVL_Lightning_F8C", **DANGER)), 0, 3))
        self.assertIsNone(e.ground_off)
        self.assertIn("pull_up", e.active_alerts())

    def test_feed_says_ground_vehicle(self):
        f = seated(frame(model="GRIN_ROC", **DANGER))
        f["vehicle"]["state"]["type"] = "VEHICLE_TYPE_GROUND"
        self.check_off(f, "ground vehicle")

    def test_ship_list_says_ground_vehicle(self):
        self.check_off(seated(frame(model="RSI_Ursa_Rover", **DANGER)), "ship list: Ursa")
        self.check_off(seated(frame(model="TMBL_Ranger_CV", **DANGER)), "ship list: Ranger CV")

    def test_hover_bike_list(self):
        self.check_off(seated(frame(model="ORIG_X1_Velocity", **DANGER)), "hover bike")

    def test_feed_says_gravlev(self):
        f = seated(frame(model="XYZ_Unknown_Bike", **DANGER))
        f["vehicle"]["state"]["type"] = "VEHICLE_TYPE_GRAVLEV"
        self.check_off(f, "hover vehicle")

    def test_no_flight_frame(self):
        f = seated(frame(model="DRAK_Cutlass_Black", **DANGER))
        del f["vehicle"]["state"]["flight"]
        self.check_off(f, "no flight frame")

    def test_on_foot(self):
        self.check_off(seated(frame(model="ANVL_Lightning_F8C", **DANGER), loc="ON_FOOT", role="UNSPECIFIED"),
                       "on foot")

    def test_idris_pilot_seat_keeps_ground_alerts(self):
        # Real AC 2026-11-28: flying the Idris-P from its pilot seat, the game said
        # seat 'Seat_CoPilot' and crew role UNSPECIFIED - ground alerts must stay ON.
        f = seated(frame(model="AEGS_Idris_P", **DANGER), role="UNSPECIFIED")
        e, _ = run_with(hold(f, 0, 3))
        self.assertIsNone(e.ground_off)
        self.assertIn("pull_up", e.active_alerts())

    def test_gunner_seat(self):
        self.check_off(seated(frame(model="MISC_Hull_C", **DANGER), role="GUNNER"), "not the pilot")

    def test_lock_also_stays_on(self):
        f = seated(frame(model="GRIN_ROC", **{**DANGER, "misl": "MINOR_ON"}))
        f["vehicle"]["state"]["type"] = "VEHICLE_TYPE_GROUND"
        e, p = run_with(hold(f, 0, 3))
        self.assertIn("lock", e.active_alerts())

    def test_status_line_shows_the_reason(self):
        from betty.__main__ import status_line

        class Conn:
            status, target = "CONNECTED", "127.0.0.1:2942"

            def fps(self, now):
                return 17.0
        f = seated(frame(model="ORIG_X1_Velocity", **DANGER))
        st = settings()
        state = GameState(__import__("helpers").field_map(), spike_filter=st["spike_filter"])
        e = Engine(st, FakePlayer(), ships())
        for t, fr in hold(f, 0, 2):
            state.update(fr, t)
            e.tick(state, t)
        self.assertIn("ground alerts OFF (hover bike (ship_classes.toml))", status_line(Conn(), state, e, 2))


class TestBackupGroundList(unittest.TestCase):
    """The real ship_classes.toml list, against the real downloaded ship list."""

    def setUp(self):
        from betty import config
        from betty.ships import load_ship_db
        self.s = ShipClasses(config.load_ship_classes(), config.load_settings()["ship_classes"],
                             load_ship_db(config.ship_db_path()))

    def test_ground_vehicles_the_matrix_calls_ships(self):
        # ROC, Cyclone, Mule, PTV... are "Medium" SHIPS in the matrix - the list must catch them
        for model in ("GRIN_ROC", "GRIN_ROC_DS", "TMBL_Cyclone_AA", "DRAK_Mule", "GRIN_PTV",
                      "GRIN_STV", "GRIN_MTC", "RSI_Ursa_Medivac", "TMBL_Ranger_TR", "ORIG_G12a"):
            with self.subTest(model=model):
                self.assertTrue(self.s.info(model)["no_ground_alerts"])

    def test_flying_ships_are_not_caught(self):
        for model in ("RSI_Apollo_Medivac", "ANVL_Lightning_F8C", "DRAK_Cutlass_Black",
                      "MISC_Hull_C", "AEGS_Idris_P", "RSI_Polaris"):
            with self.subTest(model=model):
                self.assertFalse(self.s.info(model)["no_ground_alerts"])

    def test_no_flying_ship_in_the_whole_list_is_caught(self):
        from betty.ships import ship_kind
        for e in self.s.matcher.ships:
            if self.s.no_ground_for("", e):
                self.assertIn(e["name"].split()[0].upper(), {
                    "ANVIL", "BALLISTA", "CENTURION", "SPARTAN", "ATLS", "MULE", "MDC", "MTC", "PTV",
                    "ROC", "ROC-DS", "STV", "G12", "G12A", "G12R", "LYNX", "URSA", "CYCLONE", "NOVA",
                    "RANGER", "STORM"}, e["name"])

    def test_override_works_even_if_the_feed_name_differs(self):
        # ship_classes.toml says ANVL_Asgard; the real feed might add words
        self.assertEqual(self.s.info("ANVL_Asgard_PU")["cls"], "medium")
        self.assertEqual(self.s.info("ANVL_Asgard_PU")["source"], "override")


class TestShowMyFleet(unittest.TestCase):
    def test_explain(self):
        s = ships()
        r = s.explain_name("F8C Lightning")
        self.assertEqual((r["cls"], r["how"], r["why"]), ("small", "exact", "official size Small"))
        r = s.explain_name("Asgard")
        self.assertEqual(r["cls"], "medium")
        self.assertIn("OVERRIDE", r["why"])
        r = s.explain_name("Captured Vanduul Scythe")       # not in DB -> no match at all
        self.assertIsNone(r["match"])
        self.assertEqual(r["cls"], "medium")
        r = s.explain_name("Cutlass")                        # partial: closest + alternatives
        self.assertEqual(r["how"], "closest")
        self.assertTrue(r["others"])

    def test_command_runs_on_a_fleet_file(self):
        # a sample fleet in a temp folder - my_fleet.txt itself is personal and not in the repo
        import contextlib
        import io
        import os
        import tempfile
        from unittest import mock
        from betty import __main__ as m, config
        with tempfile.TemporaryDirectory() as tmp:
            fleet = os.path.join(tmp, "my_fleet.txt")
            with open(fleet, "w", encoding="utf-8") as f:
                f.write("# sample fleet\nF8C Lightning\nGolem\nCorsair\ngolem\n")
            real_app_path = config.app_path
            fake = lambda *parts: fleet if parts == ("my_fleet.txt",) else real_app_path(*parts)
            out = io.StringIO()
            with mock.patch.object(config, "app_path", fake), contextlib.redirect_stdout(out):
                m.cmd_show_fleet(None, config.load_settings(), config.load_field_map())
        text = out.getvalue()
        self.assertIn("F8C Lightning", text)
        self.assertIn("listed twice", text)                  # Golem is in the list twice

    def test_command_without_a_fleet_file(self):
        import contextlib
        import io
        import os
        import tempfile
        from unittest import mock
        from betty import __main__ as m, config
        real_app_path = config.app_path
        missing = os.path.join(tempfile.gettempdir(), "no-such-folder-sc-betty", "my_fleet.txt")
        fake = lambda *parts: missing if parts == ("my_fleet.txt",) else real_app_path(*parts)
        out = io.StringIO()
        with mock.patch.object(config, "app_path", fake), contextlib.redirect_stdout(out):
            self.assertEqual(m.cmd_show_fleet(None, config.load_settings(), config.load_field_map()), 1)
        self.assertIn("my_fleet.txt", out.getvalue())


class TestRealFiles(unittest.TestCase):
    def test_downloaded_list_and_overrides(self):
        from betty import config
        from betty.ships import load_ship_db
        db = load_ship_db(config.ship_db_path())
        self.assertGreater(len(db), 100)
        s = ShipClasses(config.load_ship_classes(), config.load_settings()["ship_classes"], db)
        self.assertEqual(s.info("ANVL_Lightning_F8C")["cls"], "small")       # the one name seen in the feed
        self.assertEqual(s.info("ANVL_Asgard")["cls"], "medium")             # your override
        self.assertEqual(s.info("DRAK_Vulture")["cls"], "medium")            # your override


if __name__ == "__main__":
    unittest.main()
