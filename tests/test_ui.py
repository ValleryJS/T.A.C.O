"""The window's parts: per-alert volume / mute, the on/off recorder, saved settings, and the
window itself (built hidden, with a fake engine - no game, no sound)."""
import json
import os
import tempfile
import time
import unittest

from helpers import frame, hold, run

from betty import config
from betty.recorder import Recorder
from betty.sound import FakePlayer, MixerPlayer


class TestMuteAndVolume(unittest.TestCase):
    def test_muted_alert_is_silent_and_does_not_block_others(self):
        # sink rate muted: PULL UP must still speak straight away
        e, p, _ = run([])
        p.set_mute("sink_rate", True)
        from helpers import field_map, settings
        from betty.state import GameState
        state = GameState(field_map())
        for t, f in hold(frame(radar=120, vs=-60), 0, 3):
            state.update(f, t)
            e.tick(state, t)
        said = [c[2] for c in p.calls if c[1] == "play"]
        self.assertIn("pull_up", said)
        self.assertNotIn("sink_rate", said)

    def test_mixer_volume_and_mute_per_alert(self):
        d = tempfile.mkdtemp()
        import struct
        import wave
        with wave.open(os.path.join(d, "a.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(struct.pack("<4h", *[8192] * 4))          # level 0.25
        m = MixerPlayer(d, os.path.join(d, "cache"), start_stream=False, rate=8000)
        m.loop("missile", "a.wav", 0)
        m.set_volume("missile", 2.0)
        self.assertAlmostEqual(float(m.render(1)[0, 0]), 0.5, places=3)
        m.set_mute("missile", True)
        self.assertEqual(float(m.render(1)[0, 0]), 0.0)               # muted at once...
        m.set_mute("missile", False)
        self.assertAlmostEqual(float(m.render(1)[0, 0]), 0.5, places=3)  # ...and back at once
        m.set_master(0.5)                                            # master scales it
        self.assertAlmostEqual(float(m.render(1)[0, 0]), 0.25, places=3)
        m.set_master(1.0)
        m.set_mute("chaff", True)
        m.play_once("chaff", "a.wav", 0)
        self.assertIsNone(m.voice_name)                              # muted callout never starts


class TestRecorder(unittest.TestCase):
    def test_start_add_stop(self):
        d = tempfile.mkdtemp()
        rec = Recorder(os.path.join(d, "Recorder"), "test.desc")
        rec.add(1.0, frame())                       # not recording yet: ignored
        self.assertFalse(rec.active)
        path = rec.start()
        for t, f in hold(frame(radar=500), 10, 1):
            rec.add(t, f)
        out, summary = rec.stop()
        self.assertEqual(out, path)
        lines = open(path, encoding="utf-8").read().splitlines()
        self.assertIn("_meta", json.loads(lines[0]))
        self.assertEqual(len(lines), 1 + 20)
        fields = json.load(open(summary, encoding="utf-8"))
        self.assertEqual(fields["frames"], 20)
        self.assertIn("vehicle.state.flight.instruments.radar_altitude", fields["fields"])
        self.assertEqual(rec.stop(), (None, None))  # stopping twice is harmless

    def test_recording_replays(self):
        from betty.replay import read_frames
        d = tempfile.mkdtemp()
        rec = Recorder(d)
        rec.start()
        for t, f in hold(frame(), 0, 1):
            rec.add(t, f)
        path, _ = rec.stop()
        self.assertEqual(len(list(read_frames(path))), 20)

    def test_recorder_folder_setting(self):
        self.assertEqual(config.load_settings()["recorder"]["folder"], "Recorder")


class TestSavedUiState(unittest.TestCase):
    def test_round_trip(self):
        real = config.ui_state_path
        d = tempfile.mkdtemp()
        config.ui_state_path = lambda: os.path.join(d, "ui_state.json")
        try:
            self.assertEqual(config.load_ui_state(), {"volumes": {}, "mutes": [], "master": 100})
            config.save_ui_state({"volumes": {"missile": 180}, "mutes": ["chaff"], "master": 70})
            self.assertEqual(config.load_ui_state(), {"volumes": {"missile": 180}, "mutes": ["chaff"], "master": 70})
        finally:
            config.ui_state_path = real


class TestWindow(unittest.TestCase):
    def test_dashboard_and_simulation(self):
        import tkinter as tk
        from betty.ui import SentinelWindow
        from betty.controller import Controller
        try:
            root=tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"No graphical display: {exc}")
        root.withdraw()
        c=Controller(player=FakePlayer())
        try:
            win=SentinelWindow(root,c);root.update_idletasks()
            self.assertEqual(win.status.cget('text'),'●  OFFLINE')
            win.demo();win.refresh();root.update_idletasks()
            self.assertIn('SIMULATION',win.status.cget('text'))
            self.assertIn('MISL: NOMINAL',win.misl_status.cget('text'))
            self.assertIn('Severity split (inferred)',win.misl_status.cget('text'))
            win.show('Warning library');root.update_idletasks()
            self.assertGreater(len(win.preview_buttons),20)
            win.stop();win.show('Connection');win.refresh()
            self.assertEqual(win.status.cget('text'),'●  OFFLINE')
        finally:
            c.close();root.destroy()

if __name__ == '__main__':unittest.main()
