"""Spike filter + short confirm for pull_up / terrain, tested on a radar glitch.

tests/data/radar_glitch_synthetic.jsonl is a MADE-UP flight (tests/make_glitch_fixture.py) with
the glitch shape and timing seen in a real LIVE 4.10 flight (1105-1113 s):
    1108.31 s  2179 m
    1108.36 s   338, 346, 355, 364, 373   <- 5-frame glitch (0.25 s first to last)
    1108.66 s  2163 m                     <- back to normal
    1109.15 s   291 m and stays           <- REAL: the ground rose up (cliff edge), not a glitch
In the flight it was modelled on, the glitch was at 338 m, too high for pull_up anyway. Some tests move it
down to a dangerous height (keeping the real timing) to show the filter is what stops it.
"""
import copy
import json
import os
import unittest

from helpers import frame, hold, new_state, run, settings

from betty.filters import SpikeFilter

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "radar_glitch_synthetic.jsonl")
T0 = 1800000000.0            # the made-up clock's start, for readable times
GLITCH = (1108.35, 1108.62)  # recording seconds holding the glitch frames
DROP = 1109.14               # the real cliff-edge drop starts after this
FRAME = 0.07                 # one frame (~59 ms at 17 frames/s) of slack for timing checks


def real_frames():
    """[(recording_seconds, frame)] from the made-up glitch flight."""
    out = []
    with open(DATA, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            if "t" in rec:
                t = rec.pop("t")
                out.append((t - T0, rec))
    return out


def instruments(fr):
    return fr["vehicle"]["state"]["flight"]["instruments"]


def make_dangerous(frames, glitch_to=None, vs=-60.0, prox=None, stretch_glitch=0):
    """Keep the real timing, but put the glitch at `glitch_to` metres, set vertical speed,
    and optionally repeat the glitch frames to make it longer."""
    out = []
    for t, fr in frames:
        fr = copy.deepcopy(fr)
        ins = instruments(fr)
        ins["vertical_speed_indicator"] = vs
        if prox:
            fr["vehicle"]["state"]["annunciators"]["prox"] = "ANNUNCIATOR_STATE_" + prox
        in_glitch = GLITCH[0] <= t <= GLITCH[1]
        if in_glitch and glitch_to is not None:
            ins["radar_altitude"] = glitch_to + (ins["radar_altitude"] - 338)   # keep its real shape
        if t > DROP:
            break                 # stop before the real cliff-edge drop for these tests
        out.append((t, fr))
    if stretch_glitch:
        # insert extra copies of the last glitch frame, ~1/17 s apart, shifting later frames
        idx = max(i for i, (t, _) in enumerate(out) if GLITCH[0] <= t <= GLITCH[1])
        extra = [(out[idx][0] + (k + 1) / 17, copy.deepcopy(out[idx][1])) for k in range(stretch_glitch)]
        shift = stretch_glitch / 17
        out = out[:idx + 1] + extra + [(t + shift, f) for t, f in out[idx + 1:]]
    return out


class TestFilterOnRealGlitch(unittest.TestCase):
    def test_real_glitch_is_ignored(self):
        s = new_state()
        for t, fr in real_frames():
            if t > DROP:
                break
            s.update(fr, t)
            raw, filtered = s.get("radar_altitude"), s.get_filtered("radar_altitude")
            if GLITCH[0] <= t <= GLITCH[1]:
                self.assertLess(raw, 400)                 # the raw glitch value...
                self.assertGreater(filtered, 2100)        # ...is replaced by the last good one
            else:
                self.assertAlmostEqual(raw, filtered, places=3)
        self.assertEqual(s.filters["radar_altitude"].rejected, 5)

    def test_real_cliff_edge_drop_is_accepted(self):
        s = new_state()
        accepted_at = None
        for t, fr in real_frames():
            s.update(fr, t)
            if t > DROP and s.get_filtered("radar_altitude") < 400 and accepted_at is None:
                accepted_at = t
        self.assertIsNotNone(accepted_at, "the real drop to ~290 m was never accepted")
        drop_t = next(t for t, _ in real_frames() if t > DROP)
        self.assertLessEqual(accepted_at - drop_t, 0.5 + FRAME)   # accept_after_seconds + 1 frame
        self.assertLess(s.get_filtered("radar_altitude"), 300)


class TestFastAlertsOnRealGlitch(unittest.TestCase):
    def test_real_glitch_fires_nothing(self):
        # The REAL excerpt, untouched, as the F8C (small). At the glitch, 338 m at -47 m/s
        # would be 7.2 s to impact - under the F8C's 8 s sink_rate line. It must NOT fire.
        seq = [(t, fr) for t, fr in real_frames() if t <= DROP]
        for _, fr in seq:
            fr["vehicle"]["state"]["class_name"] = "ANVL_Lightning_F8C"
        e, p, s = run(seq)
        self.assertEqual(e.ship_class, "small")
        self.assertEqual(p.calls, [])
        self.assertEqual(e.active_alerts(), [])
        self.assertEqual(s.filters["radar_altitude"].rejected, 5)

    def test_glitch_at_dangerous_height_does_not_trigger_pull_up(self):
        seq = make_dangerous(real_frames(), glitch_to=100, vs=-60)
        e, p, _ = run(seq)
        self.assertEqual([c for c in p.calls if c[2] == "pull_up"], [])

    def test_glitch_does_not_trigger_terrain(self):
        seq = make_dangerous(real_frames(), glitch_to=100, vs=-60, prox="MINOR_ON")
        e, p, _ = run(seq)
        self.assertEqual([c for c in p.calls if c[2] == "terrain"], [])

    def test_longer_glitch_needs_the_filter(self):
        # Stretch the real glitch to 8 frames (~0.43 s). Without the filter the 0.3 s confirm
        # is not enough and pull_up fires falsely; with the filter it stays quiet.
        seq = make_dangerous(real_frames(), glitch_to=100, vs=-60, stretch_glitch=3)
        _, p_off, _ = run(seq, spike=False)
        _, p_on, _ = run(seq, spike=True)
        self.assertIn("pull_up", [c[2] for c in p_off.calls])
        self.assertNotIn("pull_up", [c[2] for c in p_on.calls])

    def test_real_drop_to_danger_fires_quickly(self):
        # The real cliff-edge timing, but the new ground is at 100 m instead of 291 m
        # (100 m at 60 m/s = 1.7 s to impact).
        seq = []
        for t, fr in real_frames():
            fr = copy.deepcopy(fr)
            instruments(fr)["vertical_speed_indicator"] = -60.0
            if t > DROP:
                instruments(fr)["radar_altitude"] -= 191
            seq.append((t, fr))
        e, p, _ = run(seq)
        plays = [c for c in p.calls if c[2] == "pull_up"]
        self.assertTrue(plays, "pull_up never fired")
        # accept (0.5 s) + confirm (0.3 s), each can land up to one frame late
        drop_t = next(t for t, _ in seq if t > DROP)
        self.assertLessEqual(plays[0][0] - drop_t, 0.5 + 0.3 + 2 * FRAME)


class TestConfirmTimes(unittest.TestCase):
    def test_smooth_dive_pull_up_in_0_3_s(self):
        # no jump at all: radar altitude glides from 400 m down at 60 m/s (unknown ship = medium,
        # pull_up at 5 s to impact = below 300 m)
        seq = [(i / 17, frame(radar=400 - i * 60 / 17, vs=-60)) for i in range(60)]
        e, p, _ = run(seq)
        first_true = next(t for t, f in seq if f["vehicle"]["state"]["flight"]["instruments"]["radar_altitude"] < 300)
        play = next(c for c in p.calls if c[2] == "pull_up")
        self.assertAlmostEqual(play[0] - first_true, 0.3, delta=0.07)

    def test_less_urgent_alerts_keep_1_5_s(self):
        e, p, _ = run(hold(frame(radar=250, vs=-35), 0, 2.5))
        self.assertAlmostEqual(next(c for c in p.calls if c[2] == "sink_rate")[0], 1.5, delta=0.06)

    def test_shipped_settings(self):
        from betty import config
        s = config.load_settings()
        self.assertLessEqual(s["alerts"]["pull_up"]["confirm_seconds"], 0.5)
        self.assertLessEqual(s["alerts"]["terrain"]["confirm_seconds"], 0.5)
        self.assertNotIn("confirm_seconds", s["alerts"]["sink_rate"])      # uses the 1.5 s default
        self.assertTrue(s["spike_filter"]["enabled"])


class TestFilterBasics(unittest.TestCase):
    def test_small_changes_near_the_ground_pass(self):
        f = SpikeFilter()
        for i, v in enumerate([3, 3, 4, 8, 12]):      # big %, but only a few metres
            self.assertEqual(f.update(v, i / 17), v)

    def test_no_reading_resets(self):
        f = SpikeFilter()
        f.update(2000, 0)
        self.assertIsNone(f.update(None, 0.1))
        self.assertEqual(f.update(150, 0.2), 150)     # fresh start: first reading accepted


if __name__ == "__main__":
    unittest.main()
