"""SENTINEL ALERT stays downstream of the existing authoritative engine."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

from betty import alerting as a, overlay, preferences, intel, config
from betty.sound import FakePlayer, load_clip


class ConfirmedEngine:
    def __init__(self,names=()):
        self.names=names
        self.tracks={name:SimpleNamespace(approximate=name in ('missile','lock')) for name in a.CATALOGUE}
    def active_alerts(self):return self.names


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.prefs=preferences.DEFAULTS.copy()
        self.player=FakePlayer(seconds=.5);self.engine=ConfirmedEngine();self.monitor=a.AlertMonitor()
    def update(self,now,names,receiving=True):
        self.engine.names=names
        return self.monitor.update(self.engine,now,self.prefs,self.player,receiving)

    def test_existing_preferences_opt_in_and_filter_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'preferences.json'
            p.write_text('{"intel_overlay":true,"dashboard_layout":"cockpit"}')
            prefs=preferences.load(p)
            self.assertFalse(prefs['alert_overlay']);self.assertEqual(prefs['alert_cues'],())
            prefs.update(alert_overlay=True,alert_info=True,alert_disabled=['lock','invalid'],
                         alert_cues=['critical','invalid'],alert_corner='Mid-Left',alert_opacity=80,alert_volume=45)
            preferences.save(prefs,p);saved=preferences.load(p)
            self.assertTrue(saved['alert_overlay']);self.assertTrue(saved['alert_info'])
            self.assertEqual(saved['alert_disabled'],('lock',));self.assertEqual(saved['alert_cues'],('critical',))
            self.assertEqual(saved['alert_corner'],'Mid-Left');self.assertEqual(saved['alert_volume'],45)
            self.assertTrue(saved['intel_overlay']);self.assertEqual(saved['dashboard_layout'],'cockpit')

    def test_priority_stack_confirmed_only_and_clear(self):
        view=self.update(1,['lock','shield_critical','pull_up','terrain','sink_rate','missile','bingo_fuel','hit','chaff','systems'])
        self.assertEqual([r.name for r in view.rows],['shield_critical','pull_up','missile'])
        self.assertEqual(view.extra,2);self.assertEqual(view.severity,a.CRITICAL)
        self.assertTrue(view.rows[2].approximate)
        view=self.update(2,['lock','bingo_fuel'])
        self.assertEqual(view.severity,a.CAUTION);self.assertEqual(view.rows[0].name,'lock')
        self.prefs['alert_disabled']=('lock',)
        self.assertEqual(self.update(3,['lock','bingo_fuel']).rows[0].name,'bingo_fuel')
        self.assertIsNone(self.update(4,['lock']))
        self.assertIsNone(self.update(5,['pull_up'],False))
        self.assertFalse(self.player.calls)

    def test_advisory_optional_and_expires_even_if_confirmed(self):
        self.assertIsNone(self.update(1,['gear_down']))
        self.prefs['alert_info']=True
        self.assertEqual(self.update(2,['gear_down']).severity,a.ADVISORY)
        self.assertIsNone(self.update(4.1,['gear_down']))
        self.update(5,[])
        self.assertIsNotNone(self.update(6,['gear_down']))

    def test_supplemental_cues_never_interrupt_original_voice_or_loop(self):
        self.prefs['alert_cues']=(a.CRITICAL,a.CAUTION)
        self.player.play_once('hull_critical','old.wav',1)
        self.update(1,['hull_critical'])
        self.assertEqual(self.player.voice_name,'hull_critical')
        self.update(1.2,['hull_critical'])
        self.assertEqual(len(self.player.calls),1)
        self.update(1.6,['hull_critical'])
        self.assertEqual(self.player.voice_name,a.CUE_PREFIX+a.CRITICAL)
        self.assertEqual(self.player.files[-1],a.CUE_FILES[a.CRITICAL])
        self.assertAlmostEqual(self.player.gain(a.CUE_PREFIX+a.CRITICAL),.35)
        self.update(2.2,['hull_critical'])
        self.assertEqual(len(self.player.calls),2)
        self.update(3,[])
        self.player.loop('lock','lock.wav',5)
        self.update(5,['lock'])
        self.player.stop_loop()
        self.update(5.2,['lock'])
        self.assertNotEqual(self.player.voice_name,a.CUE_PREFIX+a.CAUTION)
        self.update(6,[])
        # Engine can preempt a cue with its next due callout, as before.
        self.update(7,['bingo_fuel'])
        self.assertEqual(self.player.voice_name,a.CUE_PREFIX+a.CAUTION)
        self.player.play_once('pull_up','original.wav',7.1)
        self.update(7.1,['pull_up'])
        self.assertEqual(self.player.voice_name,'pull_up')

    def test_pending_expiration_muted_alert_stale_and_previews(self):
        self.prefs['alert_cues']=(a.CRITICAL,)
        self.player.seconds=5
        self.player.play_once('pull_up','original.wav',1)
        self.update(1,['pull_up'])
        self.update(3.6,['pull_up'])
        self.update(7,['pull_up'])
        self.assertEqual(len(self.player.calls),1)
        self.update(8,[])
        self.player.set_mute('hull_critical',True)
        view=self.update(9,['hull_critical'])
        self.assertEqual(view.severity,a.CRITICAL) # audio mute does not hide overlay
        self.player.set_mute('hull_critical',False)
        self.update(9.2,['hull_critical'])
        self.assertEqual(len(self.player.calls),1) # no late cue when unmuted
        self.update(10,[])
        self.update(11,['hull_critical'])
        self.assertEqual(self.player.voice_name,a.CUE_PREFIX+a.CRITICAL)
        self.update(11.1,['hull_critical'],False)
        self.assertIsNone(self.player.voice_name)

    def test_cue_assets_valid_pcm_bounded_and_distinct(self):
        assets=[]
        for filename in a.CUE_FILES.values():
            path=Path(config.app_path('sounds',filename))
            with wave.open(str(path),'rb') as w:
                self.assertEqual(w.getsampwidth(),2)
                self.assertGreater(w.getnframes()/w.getframerate(),.15)
                self.assertLess(w.getnframes()/w.getframerate(),2)
            clip=load_clip(str(path),48000)
            self.assertGreater(abs(clip).max(),.1);self.assertLess(abs(clip).max(),.5)
            assets.append(path.read_bytes())
        self.assertEqual(len(set(assets)),3)

    def test_supplemental_cues_have_distinct_spectral_signatures_and_short_tails(self):
        import numpy as np
        stats={}
        for level in a.LEVELS:
            path=config.app_path('sounds',a.CUE_FILES[level])
            with wave.open(path,'rb') as w:
                self.assertEqual((w.getnchannels(),w.getframerate()),(1,24000))
                data=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(float)/32768
            self.assertLessEqual(len(data)/24000,1.)
            self.assertGreater(np.sqrt(np.mean(data**2)),.04)
            self.assertEqual(np.max(abs(data[-960:])),0)
            power=np.abs(np.fft.rfft(data*np.hanning(len(data))))**2
            freq=np.fft.rfftfreq(len(data),1/24000)
            stats[level]=(len(data)/24000,freq[power.argmax()],
                          power[freq>1000].sum()/power.sum())
        warning,caution,advisory=(stats[l] for l in (a.CRITICAL,a.CAUTION,a.ADVISORY))
        # High alternating alarm, lower harmonic-rich buzzer and short smooth ping.
        self.assertGreater(warning[0],caution[0]);self.assertGreater(caution[0],advisory[0])
        self.assertGreater(warning[1],1200)
        self.assertLess(caution[1],450)
        self.assertTrue(450<advisory[1]<1000)
        self.assertGreater(warning[2],.80)
        self.assertTrue(.20<caution[2]<.75)
        self.assertLess(advisory[2],.05)

    def test_live_warning_priority_intel_resume_preview_and_focus(self):
        m=overlay.OverlayManager();fake=Mock();m.native=fake
        # An independently supplied jump destination; no real game connection.
        dest=intel.Destination('example','Example destination','TRAVELING')
        self.prefs['alert_overlay']=True
        rect=(-1920,0,0,1080)
        live=a.AlertView((a.make_row('missile'),))
        advisory=a.AlertView((a.make_row('gear_down'),))
        with patch.object(overlay,'AVAILABLE',True),patch.object(m.foreground,'target',return_value=rect) as target:
            m.tick(dest,intel.Catalogue(),self.prefs,warning=live)
            self.assertEqual(fake.show.call_args.args[0],live)
            self.assertFalse(target.call_args.args[0]);self.assertIn('paused',m.status)
            m.tick(dest,intel.Catalogue(),self.prefs,warning=advisory)
            self.assertNotIsInstance(fake.show.call_args.args[0],a.AlertView)
            m.tick(dest,intel.Catalogue(),self.prefs)
            self.assertEqual(fake.show.call_args.args[0].name,'Example destination')
            m.tick(None,intel.Catalogue(),self.prefs,warning=advisory)
            self.assertEqual(fake.show.call_args.args[0],advisory)
            target.return_value=None
            m.tick(None,intel.Catalogue(),self.prefs,warning=live)
            fake.hide.assert_called()
            target.return_value=rect
            m.preview_alert(a.CAUTION)
            m.tick(None,intel.Catalogue(),self.prefs,alert_preview_allowed=False)
            before=fake.show.call_count
            m.tick(None,intel.Catalogue(),self.prefs,alert_preview_allowed=False)
            self.assertEqual(fake.show.call_count,before)
            m.tick(None,intel.Catalogue(),self.prefs)
            self.assertTrue(fake.show.call_args.args[0].preview)
            self.assertTrue(target.call_args.args[0])
            m.stop_alert_preview()
        for level in a.LEVELS:
            v=a.example_view(level)
            x,y,w,h=overlay.placement(rect,'Mid-Left',160,v.height)
            self.assertLessEqual(x+w,rect[2]);self.assertLessEqual(y+h,rect[3])
            self.assertGreater(w,0);self.assertGreater(h,0)

    def test_actual_simulation_confirmed_missile_and_stale(self):
        from betty.controller import Controller
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=self.player,preferences_path=Path(d)/'prefs.json')
            try:
                c.start_demo(100)
                for i in range(220):c.poll(100+i*.05)
                self.assertEqual(c.alert_view.rows[0].name,'missile')
                self.assertEqual(c.alert_view.severity,a.CRITICAL)
                c.stop();self.assertIsNone(c.alert_view)
                c.preview_alert_cue(a.ADVISORY)
                self.assertEqual(self.player.files[-1],a.CUE_FILES[a.ADVISORY])
            finally:c.close()

    def test_alert_settings_tk_filter_preview_and_saved_choice(self):
        import tkinter as tk
        from betty.controller import Controller
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=self.player,preferences_path=Path(d)/'prefs.json')
            win=None
            try:
                win=SentinelWindow(root,c,enable_updates=False);root.update()
                win.show('SENTINEL ALERT');root.update()
                self.assertEqual(win.alert_list.size(),len(a.CATALOGUE))
                self.assertFalse(win.alert_enabled.get())
                win.alert_enabled.set(True);win.alert_corner.set('Mid-Left')
                win.alert_cues[a.CRITICAL].set(True)
                win.alert_list.selection_clear(win.alert_names.index('lock'))
                win.save_alert_settings()
                prefs=preferences.load(c.preferences_path)
                self.assertTrue(prefs['alert_overlay']);self.assertIn('lock',prefs['alert_disabled'])
                self.assertEqual(prefs['alert_corner'],'Mid-Left');self.assertEqual(prefs['alert_cues'],(a.CRITICAL,))
                win.alert_preview_level.set('MASTER CAUTION')
                with patch.object(win.overlay,'preview_alert') as preview:
                    win.preview_alert_overlay();preview.assert_called_once_with(a.CAUTION)
                win.preview_alert_sound()
                self.assertEqual(self.player.files[-1],a.CUE_FILES[a.CAUTION])
                win.demo();win.show('SENTINEL ALERT');root.update()
                self.assertEqual(win.alert_preview_button.cget('state'),'disabled')
                self.assertEqual(win.alert_sound_button.cget('state'),'disabled')
            finally:
                if win:win.close()
                else:c.close();root.destroy()
