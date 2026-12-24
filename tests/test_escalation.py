"""Exercise the shipped urgency policy, not the legacy placeholder thresholds."""
import tempfile
import unittest
from pathlib import Path

from helpers import field_map, frame, hold, make_engine
from betty import config
from betty.sound import FakePlayer, MixerPlayer, wav_seconds
from betty.state import GameState


class TestUrgency(unittest.TestCase):
    def setUp(self):
        self.st = config.load_settings()
        self.state = GameState(field_map(), spike_filter=self.st['spike_filter'])
        self.player = FakePlayer(seconds=.60)
        self.engine = make_engine(self.st, self.player)

    def feed(self, seq):
        for t, f in seq:
            self.state.update(f, t)
            self.engine.tick(self.state, t)

    def plays(self, name=None):
        return [(t, n) for t, action, n in self.player.calls
                if action == 'play' and (name is None or n == name)]

    def test_terrain_escalates_to_pull_up_and_stays_urgent(self):
        # 30 m/s descent used to never say PULL UP, even on the way to impact.
        # Maintain a plausible smooth radar descent to exercise the spike filter.
        for i in range(120):
            t = i / 20
            self.feed([(t, frame(radar=max(10, 175 - 30*t), vs=-30,
                                  speed=130, prox='MAJOR_ON'))])
        ground = [n for _, n in self.plays() if n in ('terrain', 'pull_up', 'sink_rate')]
        self.assertEqual(ground[0], 'terrain')
        self.assertIn('pull_up', ground)
        self.assertTrue(all(n == 'pull_up' for n in ground[ground.index('pull_up'):]))
        times = [t for t, _ in self.plays('pull_up')]
        self.assertLess(times[0], 3.4)  # 3 s TTI + 0.3 s confirmation
        self.assertGreaterEqual(len(times), 3)
        self.assertLessEqual(times[-1] - times[-2], 1.2)
        self.assertIn('sentinel/urgent/pull_up.wav', self.player.files)

    def test_new_pull_up_preempts_an_in_progress_terrain_clip(self):
        self.player.seconds = 8  # long fake terrain callout to force interruption
        self.feed(hold(frame(radar=150, vs=-30, speed=130, prox='MAJOR_ON'), 0, 1))
        self.feed(hold(frame(radar=40, vs=-30, speed=130, prox='MAJOR_ON'), 1, 2))
        names = [name for _, name in self.plays()]
        self.assertEqual(names[:2], ['terrain', 'pull_up'])
        self.assertLess(self.plays('pull_up')[0][0], 2.2)

    def test_brisk_critical_descent_with_no_proximity_light(self):
        self.feed(hold(frame(radar=50, vs=-25, speed=110), 0, 2))
        self.assertTrue(self.plays('pull_up'))

    def test_recovery_and_new_episode(self):
        dangers = frame(radar=50, vs=-25, speed=130, prox='MAJOR_ON')
        self.player.seconds = 4
        self.feed(hold(dangers, 0, 1))
        self.feed(hold(frame(radar=50, vs=20, speed=130, prox='MAJOR_ON'), 1, 1))
        self.assertIsNone(self.player.voice_name)
        self.assertNotIn('pull_up', self.engine.active_alerts())
        self.feed(hold(dangers, 2, 1))
        self.assertEqual(len(self.plays('pull_up')), 2)
        self.assertLess(self.plays('pull_up')[-1][0], 2.5)

    def test_hover_landing_and_unknown_radar_do_not_command_pull_up(self):
        self.feed(hold(frame(radar=40, vs=0, speed=130, prox='MAJOR_ON'), 0, 2))
        self.feed(hold(frame(radar=15, vs=-12, speed=30, gear='DEPLOYED', prox='MAJOR_ON'), 2, 2))
        self.feed(hold(frame(radar=3.4e38, vs=-40, speed=130, prox='MAJOR_ON'), 4, 2))
        self.assertEqual(self.plays('pull_up'), [])
        self.assertIn('terrain', self.engine.active_alerts())

    def test_mute_pull_up_keeps_terrain_audible(self):
        self.player.set_mute('pull_up', True)
        self.feed(hold(frame(radar=40, vs=-30, speed=130, prox='MAJOR_ON'), 0, 3))
        self.assertEqual(self.plays('pull_up'), [])
        self.assertTrue(self.plays('terrain'))

    def test_missile_reminders_continue_then_stop(self):
        self.feed(hold(frame(misl='MAJOR_FLASHING'), 0, 12))
        self.assertGreaterEqual(len(self.plays('chaff')), 4)
        self.feed(hold(frame(), 12, 4))
        self.assertIsNone(self.player.loop_name)
        self.assertTrue(all(t < 12 for t, _ in self.plays('chaff')))

    def test_actual_urgent_audio_shorter_and_stop_voice_keeps_loop(self):
        sounds = Path(config.app_path('sounds'))
        for name in ('pull_up', 'terrain', 'sink_rate', 'chaff_flares', 'primary_drives_critical'):
            self.assertLess(wav_seconds(str(sounds/'sentinel'/'urgent'/f'{name}.wav')),
                            wav_seconds(str(sounds/f'{name}.wav')))
        with tempfile.TemporaryDirectory() as cache:
            m = MixerPlayer(str(sounds), cache, start_stream=False)
            m.loop('missile', 'missile.wav', 0)
            m.play_once('pull_up', self.st['alerts']['pull_up']['sound'], 0)
            self.assertTrue(m.voice_busy(.2))
            m.stop_voice()
            self.assertIsNone(m.voice_clip)
            self.assertFalse(m.voice_busy(.2))
            self.assertIsNotNone(m.loop_clip)
            self.assertEqual(m.loop_name, 'missile')


if __name__ == '__main__':
    unittest.main()
