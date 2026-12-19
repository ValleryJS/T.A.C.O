"""Replay a made-up recorded flight through the whole engine and check the callouts."""
import os
import unittest

from helpers import field_map, make_engine, settings

from betty.replay import replay
from betty.sound import FakePlayer
from betty.state import GameState

SAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sample_flight.jsonl")


class TestReplay(unittest.TestCase):
    def test_sample_flight(self):
        st = settings()
        state = GameState(field_map(), stale_after_s=2.0, missing_after_s=30.0,
                          spike_filter=st["spike_filter"])
        player = FakePlayer()
        engine = make_engine(st, player)
        changes = replay(SAMPLE, state, engine, fast=True)

        fired = [name for _, name, on, _ in changes if on and name not in ("takeoff", "touchdown")]
        # In this order, and proximity never fires (parked + landing are muted).
        self.assertEqual(fired, ["gear_up", "lock", "missile", "chaff", "pull_up", "sink_rate",
                                 "sink_rate", "gear_down"])
        self.assertNotIn("proximity", fired)
        # Sound: lock loop, missile loop replaces it, 'Chaff, flares' twice on top, then PULL UP
        sounds = [(a, n) for _, a, n in player.calls
                  if a != "stop" and not n.startswith("gear") and n not in ("takeoff", "touchdown")]
        self.assertEqual(sounds[:5], [("loop", "lock"), ("loop", "missile"), ("play", "chaff"),
                                      ("play", "chaff"), ("play", "pull_up")])
        self.assertEqual(player.calls[-1][1], "stop")      # nothing left playing at the end


if __name__ == "__main__":
    unittest.main()
