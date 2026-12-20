"""The global rules: confirm delay, landing mute, cooldown/repeat, priority, loops, missing fields."""
import unittest

from helpers import frame, hold, run

# unknown ship -> medium: sink_rate under 10 s to impact, pull_up under 5 s
SINK = frame(radar=250, vs=-35)          # 7.1 s to impact
PULL = frame(radar=120, vs=-60)          # 2 s to impact - also counts as sink rate
CALM = frame()


def plays(player, action=None):
    return [c for c in player.calls if action is None or c[1] == action]


class TestConfirmation(unittest.TestCase):
    def test_short_blip_is_ignored(self):
        e, p, _ = run(hold(SINK, 0, 1.0) + hold(CALM, 1.0, 2))
        self.assertEqual(plays(p), [])

    def test_held_condition_fires_after_delay(self):
        e, p, _ = run(hold(SINK, 0, 2.0))
        self.assertEqual(plays(p)[0][1:], ("play", "sink_rate"))
        self.assertGreaterEqual(plays(p)[0][0], 1.5)


class TestLandingMute(unittest.TestCase):
    def test_gear_down_and_slow_mutes_ground_alerts(self):
        landing = frame(radar=30, vs=-35, speed=20, gear="DEPLOYED")
        e, p, _ = run(hold(landing, 0, 3))
        self.assertTrue(e.muted)
        self.assertEqual(plays(p), [])

    def test_mute_does_not_silence_missiles(self):
        landing = frame(radar=30, speed=20, gear="DEPLOYED", misl="MAJOR_FLASHING")
        e, p, _ = run(hold(landing, 0, 3))
        self.assertEqual(plays(p, "loop"), [plays(p, "loop")[0]])
        self.assertEqual(plays(p, "loop")[0][2], "missile")


class TestCooldownAndRepeat(unittest.TestCase):
    def test_sink_rate_repeats_every_3s(self):
        e, p, _ = run(hold(SINK, 0, 8))
        times = [c[0] for c in plays(p, "play")]
        self.assertEqual(len(times), 3)          # ~1.5 s, ~4.5 s, ~7.5 s
        self.assertAlmostEqual(times[1] - times[0], 3.0, delta=0.1)

    def test_hit_once_per_episode_with_cooldown(self):
        hit = frame(hit="MAJOR_FLASHING")
        seq = hold(hit, 0, 5)                       # long hit: one call
        seq += hold(CALM, 5, 1)                     # clears
        seq += hold(hit, 6, 2)                      # 2nd hit inside 4 s cooldown? played at 1.5 -> ok at 7.5
        e, p, _ = run(seq)
        self.assertEqual([c[2] for c in plays(p, "play")], ["hit", "hit"])


class TestPriority(unittest.TestCase):
    def test_pull_up_beats_sink_rate(self):
        e, p, _ = run(hold(PULL, 0, 2))
        self.assertEqual(plays(p)[0][2], "pull_up")
        self.assertEqual(e.active_alerts()[:2], ["pull_up", "sink_rate"])

    def test_pull_up_talks_over_the_missile_loop(self):
        # two layers: the missile loop keeps going underneath while PULL UP speaks
        seq = hold(frame(misl="MAJOR_FLASHING"), 0, 2)
        seq += hold(frame(misl="MAJOR_FLASHING", radar=120, vs=-60), 2, 4)
        e, p, _ = run(seq)
        names = [(c[1], c[2]) for c in p.calls]
        self.assertEqual(names[0], ("loop", "missile"))
        self.assertIn(("play", "pull_up"), names)
        self.assertEqual(names.count(("loop", "missile")), 1)       # started once...
        self.assertNotIn("stop", [c[1] for c in p.calls])           # ...and never cut off
        self.assertEqual(p.loop_name, "missile")


class TestLoops(unittest.TestCase):
    def test_loop_stops_when_condition_clears(self):
        seq = hold(frame(misl="MINOR_ON"), 0, 2) + hold(CALM, 2, 2)
        e, p, _ = run(seq)
        self.assertEqual([(c[1], c[2]) for c in p.calls], [("loop", "lock"), ("stop", "lock")])

    def test_loop_stops_when_game_goes_quiet(self):
        # frames stop (game closed / left seat) -> data goes stale -> loop stops
        seq = hold(frame(misl="MAJOR_FLASHING"), 0, 2) + [(2 + i / 10, None) for i in range(40)]
        e, p, _ = run(seq)
        self.assertEqual(p.calls[-1][1], "stop")


class TestSwitchedOff(unittest.TestCase):
    def test_enabled_false_is_silent(self):
        from betty.engine import Engine
        from betty.sound import FakePlayer
        from helpers import settings
        st = settings()
        st["alerts"]["hit"]["enabled"] = False
        st["alerts"]["proximity"]["enabled"] = False
        from betty.state import GameState
        from helpers import field_map
        state, player = GameState(field_map()), FakePlayer()
        engine = Engine(st, player)
        for t, f in hold(frame(hit="MAJOR_FLASHING", prox="MAJOR_ON", radar=800), 0, 3):
            state.update(f, t)
            engine.tick(state, t)
        self.assertEqual(player.calls, [])
        self.assertEqual(engine.active_alerts(), [])
        self.assertNotIn("hit", engine.tracks)

    def test_shipped_settings_proximity_on_hit_is_under_attack(self):
        from betty import config
        alerts = config.load_settings()["alerts"]
        self.assertTrue(alerts["proximity"]["enabled"])
        self.assertTrue(alerts["hit"]["enabled"])
        self.assertEqual(alerts["hit"]["sound"], "under_attack.wav")
        self.assertEqual(alerts["hit"]["quiet_seconds"], 180)
        from betty.sound import check_sounds
        self.assertEqual(alerts["proximity"]["confirm_seconds"], 1.0)


class TestMissingField(unittest.TestCase):
    def test_missing_field_disables_its_alerts_without_crashing(self):
        f = frame()
        del f["vehicle"]["state"]["annunciators"]["misl"]     # game never sends the missile light
        e, p, s = run(hold(f, 0, 35, hz=4))
        self.assertIn("missile_light", s.disabled)
        self.assertFalse(e.tracks["missile"].available)
        self.assertFalse(e.tracks["lock"].available)
        self.assertTrue(e.tracks["sink_rate"].available)


if __name__ == "__main__":
    unittest.main()
