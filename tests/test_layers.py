"""Two sound layers: 'Chaff, flares' over the missile warning, and the mixer itself."""
import os
import tempfile
import unittest
import wave

from helpers import frame, hold, run

MISSILE = frame(misl="MAJOR_FLASHING")
CALM = frame()


def chaff_times(player):
    return [round(c[0], 2) for c in player.calls if c[1:] == ("play", "chaff")]


class TestChaffFlares(unittest.TestCase):
    def test_plays_twice_two_seconds_apart_over_the_missile_loop(self):
        e, p, _ = run(hold(MISSILE, 0, 10))
        times = chaff_times(p)
        self.assertEqual(len(times), 2)                         # max_plays = 2
        self.assertAlmostEqual(times[0], 0.3, delta=0.06)       # with the missile warning (0.3 s)
        self.assertAlmostEqual(times[1] - times[0], 2.0, delta=0.06)
        self.assertEqual(p.loop_name, "missile")               # the loop is still going

    def test_count_starts_again_for_the_next_missile(self):
        seq = hold(MISSILE, 0, 6) + hold(CALM, 6, 2) + hold(MISSILE, 8, 6)
        e, p, _ = run(seq)
        times = chaff_times(p)
        self.assertEqual(len(times), 4)                         # 2 for each missile warning
        self.assertGreater(times[2], 8)

    def test_not_for_a_lock(self):
        e, p, _ = run(hold(frame(misl="MINOR_ON"), 0, 5))
        self.assertEqual(chaff_times(p), [])
        self.assertEqual(p.loop_name, "lock")

    def test_pull_up_outranks_chaff_on_the_voice_layer(self):
        # missile + diving at the same time: PULL UP speaks first, chaff waits for a gap
        e, p, _ = run(hold(frame(misl="MAJOR_FLASHING", radar=120, vs=-60), 0, 4))
        voices = [c[2] for c in p.calls if c[1] == "play"]
        self.assertEqual(voices[0], "pull_up")
        self.assertIn("chaff", voices)

    def test_max_plays_setting_is_respected(self):
        from helpers import field_map, make_engine, settings
        from betty.sound import FakePlayer
        from betty.state import GameState
        st = settings()
        st["alerts"]["chaff"]["max_plays"] = 0               # 0 = no limit
        state, player = GameState(field_map()), FakePlayer()
        engine = make_engine(st, player)
        for t, f in hold(MISSILE, 0, 9):
            state.update(f, t)
            engine.tick(state, t)
        self.assertEqual(len(chaff_times(player)), 5)        # 0.3, 2.3, 4.3, 6.3, 8.3


def write_wav(path, samples, rate=8000, channels=1):
    import struct
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", s) for s in samples))


class TestMixer(unittest.TestCase):
    """The real mixing code, without an audio device (render() is called directly)."""

    def setUp(self):
        from betty.sound import MixerPlayer
        self.dir = tempfile.mkdtemp()
        write_wav(os.path.join(self.dir, "loop.wav"), [8192] * 4, rate=8000)      # 0.25 level, 4 frames
        write_wav(os.path.join(self.dir, "voice.wav"), [16384] * 3, rate=8000)    # 0.5 level, 3 frames
        self.m = MixerPlayer(self.dir, os.path.join(self.dir, "cache"), start_stream=False, rate=8000)

    def test_voice_plays_on_top_of_the_loop(self):
        self.m.loop("missile", "loop.wav", 0)
        self.m.play_once("chaff", "voice.wav", 0)
        out = self.m.render(6)
        self.assertAlmostEqual(float(out[0, 0]), 0.75, places=3)     # loop + voice together
        self.assertAlmostEqual(float(out[0, 1]), 0.75, places=3)     # mono -> both ears
        self.assertAlmostEqual(float(out[3, 0]), 0.25, places=3)     # voice finished, loop goes on
        self.assertIsNone(self.m.voice_clip)

    def test_loop_wraps_around(self):
        self.m.loop("missile", "loop.wav", 0)
        out = self.m.render(10)                                      # longer than the 4-frame clip
        self.assertTrue(all(abs(float(v) - 0.25) < 1e-3 for v in out[:, 0]))

    def test_stop_loop_and_volume(self):
        self.m.loop_volume = 2.0
        self.m.loop("missile", "loop.wav", 0)
        self.assertAlmostEqual(float(self.m.render(1)[0, 0]), 0.5, places=3)
        self.m.stop_loop()
        self.assertEqual(float(self.m.render(1)[0, 0]), 0.0)

    def test_never_overloads(self):
        self.m.loop_volume = self.m.voice_volume = 4.0
        self.m.loop("missile", "loop.wav", 0)
        self.m.play_once("chaff", "voice.wav", 0)
        self.assertLessEqual(float(self.m.render(3).max()), 1.0)

    def test_resamples_to_the_device_rate(self):
        from betty.sound import load_clip
        clip = load_clip(os.path.join(self.dir, "loop.wav"), 16000)  # 8 kHz -> 16 kHz
        self.assertEqual(clip.shape, (8, 2))

    def test_voice_busy_uses_clip_length(self):
        self.m.play_once("chaff", "voice.wav", 10.0)                 # 3 frames at 8 kHz
        self.assertTrue(self.m.voice_busy(10.0001))
        self.assertFalse(self.m.voice_busy(10.001))

    def test_real_sound_files_load(self):
        from betty import config
        from betty.sound import load_clip
        folder = config.app_path("sounds")
        st = config.load_settings()
        for name, a in st["alerts"].items():
            path = os.path.join(folder, a["sound"])
            if a.get("enabled", True) and os.path.isfile(path):
                with self.subTest(sound=a["sound"]):
                    clip = load_clip(path, 44100)
                    self.assertGreater(len(clip), 1000)
                    self.assertEqual(clip.shape[1], 2)


if __name__ == "__main__":
    unittest.main()
