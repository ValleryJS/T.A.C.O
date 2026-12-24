"""Optimization regressions: fewer redundant operations, same timing and data semantics."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from betty import config
from betty.controller import Controller,demo_frame
from betty.profiles import prepare
from betty.state import GameState
from betty.engine import Engine
from betty.sound import MixerPlayer,FakePlayer


class TestStateCache(unittest.TestCase):
    def test_decoded_field_read_once_per_frame_but_staleness_and_new_value_preserved(self):
        _,fields,schema=prepare(config.load_settings(),'5.0')
        s=GameState(fields,schema=schema,stale_after_s=2);s.full_frame=True
        s.update(demo_frame(0),0)
        with patch.object(s,'_raw',wraps=s._raw) as raw:
            self.assertEqual(s.get('speed'),120);self.assertEqual(s.get('speed'),120)
            self.assertLessEqual(raw.call_count,1)
        s.update(demo_frame(27),1);self.assertEqual(s.get('speed'),130)
        s.tick(4);self.assertIsNone(s.get('speed'))
        s.update({'actor':{'state':{'locomotion':'ACTOR_LOCOMOTION_STATE_ON_FOOT'}}},5);self.assertIsNone(s.get('speed'))

    def test_availability_is_rechecked_when_missing_field_returns(self):
        s_cfg,fields,schema=prepare(config.load_settings(),'5.0');s=GameState(fields,schema=schema,missing_after_s=.1);s.full_frame=True
        e=Engine(s_cfg,FakePlayer());e.on_change=lambda *args:None
        f=demo_frame(0);del f['vehicle']['state']['annunciators']['misl']
        s.update(f,0);e.tick(s,0);s.update(f,1);e.tick(s,1)
        self.assertFalse(e.tracks['missile'].available)
        f=demo_frame(9);s.update(f,2);e.tick(s,2);s.update(f,2.4);e.tick(s,2.4)
        self.assertTrue(e.tracks['missile'].available);self.assertIn('missile',e.active_alerts())

    def test_availability_not_recomputed_for_unchanged_frame(self):
        cfg,fields,schema=prepare(config.load_settings(),'5.0');s=GameState(fields,schema=schema);e=Engine(cfg,FakePlayer());e.on_change=lambda *args:None
        s.update(demo_frame(0),0);e.tick(s,0)
        with patch('betty.engine.rule_available',wraps=__import__('betty.rules',fromlist=['rule_available']).rule_available) as check:
            s.update(demo_frame(.1),.1);e.tick(s,.1)
            self.assertEqual(check.call_count,0)


class TestMixerPerformance(unittest.TestCase):
    def test_callback_matches_render_and_silence_reuses_output_buffer(self):
        with tempfile.TemporaryDirectory() as d:
            folder=config.app_path('sounds');m=MixerPlayer(folder,d,start_stream=False,rate=48000)
            output=np.full((256,2),1,dtype=np.float32)
            with patch.object(m,'render',side_effect=AssertionError('callback must not allocate another output buffer')):
                m._callback(output,256,None,None);self.assertFalse(output.any())
                m.loop('missile','missile.wav',0);m._callback(output,256,None,None);self.assertTrue(output.any())
            m.stop();m._callback(output,256,None,None);self.assertFalse(output.any());m.close()

    def test_preloaded_critical_clip_plays_without_disk_decode_and_cache_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            m=MixerPlayer(config.app_path('sounds'),d,start_stream=False,rate=24000,cache_limit_bytes=2*1024*1024)
            m.preload(['missile.wav','lock.wav']);size=m.cache_bytes
            self.assertGreater(size,0);self.assertLessEqual(size,2*1024*1024)
            with patch('betty.sound.load_clip',side_effect=AssertionError('critical clip already warmed')):
                m.loop('missile','missile.wav',0);self.assertTrue(m.render(256).any())
            for path in Path(config.app_path('sounds')).glob('*.wav'):m._clip(path.name)
            self.assertLessEqual(m.cache_bytes,2*1024*1024);m.close()

    def test_callback_underflow_counter(self):
        with tempfile.TemporaryDirectory() as d:
            m=MixerPlayer(config.app_path('sounds'),d,start_stream=False);out=np.empty((128,2),dtype=np.float32)
            class Status:output_underflow=True
            m._callback(out,128,None,Status());self.assertEqual(m.underflows,1);m.close()


class TestWindowPerformance(unittest.TestCase):
    def test_unchanged_and_hidden_views_do_not_rebuild_lists_but_poll_continues(self):
        import tkinter as tk
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'preferences.json');win=SentinelWindow(root,c,enable_updates=False);root.update_idletasks()
            try:
                win.refresh()
                with patch.object(win.active,'delete',wraps=win.active.delete) as active,patch.object(win.history,'delete',wraps=win.history.delete) as history:
                    win.refresh();self.assertEqual(active.call_count,0);self.assertEqual(history.call_count,0)
                    root.withdraw();c.start_demo(time.time()-8);win.refresh(automatic=True)
                    self.assertIsNotNone(c.last_frame);self.assertEqual(active.call_count,0);self.assertEqual(history.call_count,0)
                    root.deiconify();win.refresh();self.assertIn('SIMULATION',win.status.cget('text'))
            finally:win.close()

    def test_diagnostics_reports_unavailable_latency_and_no_fake_live_rate(self):
        from betty.performance import Metrics
        c=Controller(player=FakePlayer())
        try:
            sample=Metrics().sample(c)
            self.assertIsNone(sample['audio_latency_ms']);self.assertIsNone(sample['telemetry_hz']);self.assertEqual(sample['received'],0)
            c.start_demo(1);c.poll(1);sample=Metrics().sample(c);self.assertIsNone(sample['telemetry_hz'])
        finally:c.close()

class TestAudioRecovery(unittest.TestCase):
    def test_recovery_replaces_player_without_resetting_live_warning_state(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        c=Controller(player=FakePlayer(),preferences_path=Path(tmp.name)/'preferences.json')
        old=c.player;new=FakePlayer(.1)
        try:
            c.start_demo(now=100);c.poll(108);c.poll(108.4);engine=c.engine
            self.assertIn('missile',engine.active_alerts());old.set_master(.4);old.set_mute('lock',True)
            c._managed_audio=True;c.audio_error='disconnected';c._audio_check_at=0
            with patch.object(c,'_new_player',return_value=new):
                c._poll_audio();deadline=time.monotonic()+2
                while c.player is old and time.monotonic()<deadline:
                    time.sleep(.01);c._poll_audio()
            self.assertIs(c.player,new);self.assertIs(c.engine,engine);self.assertIs(engine.player,new)
            self.assertEqual(new.master,.4);self.assertIn('lock',new.mutes);self.assertEqual(c.audio_error,'')
            c.poll(108.5);self.assertEqual(new.loop_name,'missile')
        finally:c.close()
