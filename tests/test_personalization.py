"""Regression coverage for opt-in settings, profile switching and cached Intel."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from betty import preferences, personalization as p, overlay, intel_network as wire, intel
from betty.controller import Controller, demo_frame
from betty.sound import FakePlayer
from betty.dashboard import snapshot
from betty.connection import TelemetryConnection
from betty.schema import SERVICE


def profile(model,role,**gains):
    return {'model':model,'role':role,'gains':gains}


class Personalization(unittest.TestCase):
    def test_existing_preferences_keep_full_audio_and_presets(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json'
            path.write_text('{"alert_corner":"Mid-Left","output":"System default","dashboard_layout":"cockpit"}')
            prefs=preferences.load(path)
            self.assertEqual(prefs['audio_buses'],dict.fromkeys(p.BUSES,100))
            self.assertEqual(prefs['vehicle_profiles'],[])
            self.assertEqual(prefs['alert_corner'],'Mid-Left')
            self.assertFalse(prefs['current_intel'])
            self.assertIsNone(prefs['alert_position'])
            preferences.save({**prefs,'alert_position':[250,750],'alert_monitor':'DISPLAY2',
                              'vehicle_profiles':[profile('SHIP','Pilot',voice=45)],'audio_buses':{'lock':25}},path)
            saved=preferences.load(path)
            self.assertEqual(saved['alert_position'],(250,750))
            self.assertEqual(saved['alert_monitor'],'DISPLAY2')
            self.assertEqual(saved['vehicle_profiles'][0]['model'],'ship')
            self.assertEqual(saved['audio_buses']['lock'],25)
            self.assertEqual(saved['audio_buses']['voice'],100)
            self.assertEqual(preferences._clean({'intel_position':[1001,False]})['intel_position'],None)

    def test_profile_precedence_driver_and_missing_identity(self):
        rows=p.clean_profiles([profile('','Pilot',voice=25),profile('ship','Any seat',voice=50),
                               profile('SHIP','Pilot',voice=75)])
        self.assertEqual(p.resolve(rows,'ship','Pilot')['gains']['voice'],75)
        self.assertEqual(p.resolve(rows,'ship','Gunner')['gains']['voice'],50)
        self.assertEqual(p.resolve(rows,'other','Pilot')['gains']['voice'],25)
        self.assertIsNone(p.resolve(rows,'','Any seat'))
        frame=demo_frame(0)
        self.assertEqual(p.context(frame,snapshot(frame)),('anvl_lightning_f8c','Pilot'))
        frame['vehicle']['state']['type']='VEHICLE_TYPE_GROUND'
        self.assertEqual(p.context(frame,snapshot(frame))[1],'Driver')
        frame['actor']['state']['crew_role']='ACTOR_CREW_ROLE_GUNNER'
        self.assertEqual(p.context(frame,snapshot(frame))[1],'Gunner')
        frame['actor']['state']['locomotion']='ACTOR_LOCOMOTION_STATE_ON_FOOT'
        self.assertEqual(p.context(frame,snapshot(frame)),('','Any seat'))

    def test_actual_controller_profile_applies_without_engine_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'prefs.json'
            player=FakePlayer()
            c=Controller(player=player,preferences_path=path)
            try:
                c.save_preferences(audio_buses={'missile':80},vehicle_profiles=[profile('ANVL_Lightning_F8C','Pilot',missile=40)])
                c.start_demo(100);engine=c.engine
                c.poll(100)
                self.assertEqual(c.profile_context,('anvl_lightning_f8c','Pilot'))
                self.assertIs(c.engine,engine)
                self.assertAlmostEqual(player.gain('missile'),.32*player.master*player.volumes.get('missile',1))
                c.stop()
                self.assertEqual(c.profile_context,('','Any seat'))
                self.assertFalse(player.profile_gains)
            finally:c.close()

    def test_audio_gain_multiplies_existing_master_and_per_warning(self):
        player=FakePlayer();player.set_master(.5);player.set_volume('missile',.5)
        player.bus_gains={'missile':.8,'voice':.6,'advisory':.4,'cues':.2}
        player.profile_gains={'missile':.25}
        self.assertAlmostEqual(player.gain('missile'),.05)
        self.assertAlmostEqual(player.gain('gear_up'),.2)
        self.assertAlmostEqual(player.gain('preview_sentinel_alert_caution'),.1)
        player.set_mute('missile',True);self.assertEqual(player.gain('missile'),0)

    def test_overlay_custom_positions_fit_negative_coordinate_display(self):
        rect=(-2560,-1440,0,0)
        for xy in ((0,0),(500,500),(1000,1000)):
            x,y,w,h=overlay.placement(rect,xy,160,255)
            self.assertGreaterEqual(x,rect[0]+12);self.assertGreaterEqual(y,rect[1]+12)
            self.assertLessEqual(x+w,rect[2]-12);self.assertLessEqual(y+h,rect[3]-12)
        manager=overlay.OverlayManager()
        manager.foreground.target=Mock(return_value=(0,0,1920,1080))
        with patch.object(overlay,'monitors',return_value={'DISPLAY2':rect}):
            self.assertEqual(manager._target(False,{'intel_monitor':'DISPLAY2'},'intel'),rect)
            self.assertEqual(manager._target(False,{'intel_monitor':'DISPLAY99'},'intel'),(0,0,1920,1080))
            manager.foreground.target.return_value=None
            self.assertIsNone(manager._target(False,{'intel_monitor':'DISPLAY2'},'intel'))

    def test_silent_stream_recovery_is_bounded(self):
        c=TelemetryConnection(Mock(method_path=f'/{SERVICE}/TelemetryStream'))
        c._stream=Mock();c._stream_activity=100
        self.assertFalse(c.check_stalled(119));self.assertTrue(c.check_stalled(120))
        c._stream.cancel.assert_called_once()
        self.assertFalse(c.check_stalled(121))
        c._stop.set();self.assertFalse(c.check_stalled(151))


class CurrentIntel(unittest.TestCase):
    def test_lookup_is_keyless_scoped_cached_and_escalates_only_after_baseline(self):
        from test_intel_network import summary
        def value(level,count):
            return {'version':1,'location':summary(level,count,count,0,10 if count else None),'system':summary()}
        send=Mock(side_effect=[value('UNKNOWN',0),value('HIGH',2),OSError('outage')])
        n=wire.Network(send);n.enable('https://example.com')
        n.tick(None,True,100);send.assert_not_called()
        scope=wire.scope('synthetic-shard','SyntheticSystem','SyntheticLocation')
        n.tick(None,True,100,current=scope);n.thread.join(1);n.tick(None,True,101,current=scope)
        self.assertEqual(n.current_result(101).location.level,'UNKNOWN')
        self.assertIsNone(n.current_notice)
        self.assertEqual(send.call_args.args[1:3],('','intel'))
        self.assertNotIn('synthetic-shard',str(send.call_args.args))
        n.tick(None,True,115,current=scope);n.thread.join(1);n.tick(None,True,116,current=scope)
        self.assertEqual(n.current_notice,'HIGH')
        n.tick(None,True,130,current=scope);n.thread.join(1);n.tick(None,True,131,current=scope)
        self.assertTrue(n.current_result(131).cached)
        self.assertIsNone(n.current_result(236))
        # Scope change clears both old risk and pending advisory.
        n.tick(None,True,132,current=None)
        self.assertIsNone(n.current_result(132));self.assertIsNone(n.current_notice)
