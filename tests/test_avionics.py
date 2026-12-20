"""v0.1.7: experimental malfunction rules, persistent preferences and pre-flight checks."""
import tempfile
import unittest
from pathlib import Path
from google.protobuf.json_format import ParseDict
from betty import config
from betty.connection import frame_to_dict
from betty.profiles import prepare
from betty.controller import Controller, demo_frame
from betty.sound import FakePlayer
from betty.state import GameState
from betty.engine import Engine

FAULTS={'power_fault','cooling_fault','radar_fault','shield_fault','weapon_fault','quantum_fault'}

class TestMalfunctions(unittest.TestCase):
    def make(self, experimental=True, profile='5.0'):
        settings, fields, schema = prepare(config.load_settings(), profile, experimental=experimental)
        state=GameState(fields,schema=schema); state.full_frame=profile=='5.0'
        player=FakePlayer(.05); engine=Engine(settings,player)
        return state, engine, player, schema

    def feed(self, state, engine, schema, t, f):
        state.update(frame_to_dict(ParseDict(f,schema.Response())),t); engine.tick(state,t)

    def test_new_rules_use_actual_v5_descriptor_and_not_legacy(self):
        s,e,p,sc=self.make(); self.assertFalse(s.bad_path & {'power_light','cool_light','radar_light','shield_light','weapon_light'})
        self.assertTrue(FAULTS <= set(e.tracks))
        self.assertFalse(FAULTS & set(self.make(False)[1].tracks))
        self.assertFalse(FAULTS & set(self.make(profile='4.10')[1].tracks))

    def test_major_faults_confirm_and_clear(self):
        s,e,p,sc=self.make(); f=demo_frame(0);v=f['vehicle']['state'];
        v['annunciators'].update({k:'ANNUNCIATOR_STATE_MAJOR_ON' for k in ('pwr','cool','radr','shld','wpn','qdrv')})
        for t in (0,1,2,3,4): self.feed(s,e,sc,t,f)
        self.assertTrue(FAULTS <= set(e.active_alerts()))
        f=demo_frame(0)
        for t in (5,6,7): self.feed(s,e,sc,t,f)
        self.assertFalse(FAULTS & set(e.active_alerts()))

    def test_off_minor_and_missing_not_reported_as_major_failure(self):
        s,e,p,sc=self.make();f=demo_frame(0);v=f['vehicle']['state']
        v['annunciators'].update(pwr='ANNUNCIATOR_STATE_OFF',cool='ANNUNCIATOR_STATE_MINOR_ON',radr='ANNUNCIATOR_STATE_UNSPECIFIED')
        for t in (0,1,2,3,4):self.feed(s,e,sc,t,f)
        self.assertFalse(FAULTS & set(e.active_alerts()))

    def test_quantum_travel_does_not_trigger_drive_fault(self):
        s,e,p,sc=self.make(); f=demo_frame(0);v=f['vehicle']['state']
        v['annunciators']['qdrv']='ANNUNCIATOR_STATE_MAJOR_ON';v['quantum_travel']={'state':'QUANTUM_TRAVEL_STATE_TRAVELING'}
        for t in (0,1,2,3,4):self.feed(s,e,sc,t,f)
        self.assertNotIn('quantum_fault',e.active_alerts())

class TestPreferences(unittest.TestCase):
    def test_preferences_do_not_store_secrets(self):
        from betty.preferences import load, save
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json'; value=load(path)
            value.update(auto_connect=True, port=2943, profile='4.10', output='WASAPI | Headset', close_to_tray=True, experimental=True, passphrase='secret')
            save(value,path)
            self.assertNotIn('secret',path.read_text());self.assertEqual(load(path)['port'],2943)
            self.assertEqual(load(path)['profile'],'4.10');self.assertTrue(load(path)['close_to_tray']);self.assertTrue(load(path)['experimental'])
            self.assertEqual(load(path)['output'],'WASAPI | Headset')

    def test_auto_connect_only_with_saved_secret_or_legacy_and_enabled(self):
        from betty.preferences import auto_connection
        p={'auto_connect':True,'profile':'5.0','port':2942}
        self.assertIsNone(auto_connection(p,''));self.assertEqual(auto_connection(p,'secret'),('5.0','secret',2942))
        p['profile']='4.10';self.assertEqual(auto_connection(p,''),('4.10','',2942))
        p['auto_connect']=False;self.assertIsNone(auto_connection(p,'secret'))

    def test_device_key_is_not_a_volatile_index(self):
        from betty.sound import output_devices, resolve_output
        class Backend:
            def query_devices(self): return [{'name':'Mic','max_output_channels':0,'hostapi':0},{'name':'Headset','max_output_channels':2,'hostapi':0}]
            def query_hostapis(self): return [{'name':'WASAPI','default_output_device':1}]
        sd=Backend(); choices=output_devices(sd); self.assertEqual(choices,{'WASAPI | Headset':1}); self.assertEqual(resolve_output(sd,'WASAPI | Headset'),1)
        with self.assertRaises(ValueError): resolve_output(sd,'missing')

    def test_preflight_does_not_claim_unheard_or_simulated_audio_live(self):
        from betty.preflight import checks
        c=Controller(player=FakePlayer())
        try:
            status=checks(c);self.assertEqual(status['telemetry'],'WAITING');self.assertEqual(status['audio'],'UNAVAILABLE')
            c.start_demo(1);c.poll(1);self.assertEqual(checks(c)['telemetry'],'SIMULATION')
        finally:c.close()

    def test_tray_commands_are_delivered_without_touching_tk_from_worker(self):
        from betty.tray import Tray
        t=Tray(); t.post('restore');t.post('exit');self.assertEqual(t.drain(),['restore','exit']);self.assertEqual(t.drain(),[])

class TestDesktopIntegration(unittest.TestCase):
    def test_controller_applies_experimental_switch_without_changing_user_mutes(self):
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'preferences.json')
            try:
                c.player.set_mute('lock',True); c.set_experimental(True)
                self.assertIn('power_fault',c.engine.tracks); self.assertIn('lock',c.player.mutes)
                c.start_demo(1)
                with self.assertRaises(ValueError):c.set_experimental(False)
                c.stop();c.set_experimental(False);self.assertNotIn('power_fault',c.engine.tracks)
            finally:c.close()

    def test_preflight_executes_isolated_engine_and_does_not_change_live_session(self):
        from betty.preflight import engine_test
        c=Controller(player=FakePlayer())
        try:
            c.start_demo(1);c.poll(1); before=c.engine
            self.assertTrue(engine_test())
            self.assertIs(c.engine,before);self.assertEqual(c.mode,'Simulation')
        finally:c.close()

    def test_update_preserves_desktop_preferences(self):
        from betty.updater import _preserve
        with tempfile.TemporaryDirectory() as d:
            old=Path(d)/'old';new=Path(d)/'new';old.mkdir();new.mkdir()
            (old/'preferences.json').write_text('{"output":"System default","auto_connect":false}')
            _preserve(old,new)
            self.assertEqual((new/'preferences.json').read_text(),(old/'preferences.json').read_text())

class TestNewPages(unittest.TestCase):
    def test_preflight_settings_and_tray_restore_keep_session(self):
        import tkinter as tk
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        root.withdraw()
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'preferences.json')
            try:
                win=SentinelWindow(root,c,enable_updates=False);root.update_idletasks()
                win.show('Settings');self.assertEqual(win.page,'Settings')
                win.show('Pre-flight');self.assertEqual(win.page,'Pre-flight')
                win.run_preflight();self.assertEqual(win.preflight_values['engine_test'].cget('text'),'PASS (SIMULATED)')
                c.start_demo(1);c.poll(1);win.tray.post('ready');win.poll_tray();root.update_idletasks()
                self.assertEqual(root.state(),'withdrawn');self.assertEqual(c.mode,'Simulation')
                win.tray.post('restore');win.poll_tray();root.update_idletasks()
                self.assertNotEqual(root.state(),'withdrawn');self.assertEqual(c.mode,'Simulation')
            finally:c.close();root.destroy()

    def test_auto_connect_startup_uses_saved_port_and_auth_on_real_loopback(self):
        import tkinter as tk
        import grpc,time
        from concurrent.futures import ThreadPoolExecutor
        from betty.ui import SentinelWindow
        from betty.preferences import save
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        root.withdraw()
        class Store:
            available=True
            def load(self):return 'test-auto-token'
        _,_,schema=prepare(config.load_settings(),'5.0')
        def stream(request,ctx):
            if dict(ctx.invocation_metadata()).get('authorization')!='Bearer test-auto-token':ctx.abort(grpc.StatusCode.UNAUTHENTICATED,'bad')
            while ctx.is_active():
                yield ParseDict(demo_frame(9),schema.Response());time.sleep(.03)
        server=grpc.server(ThreadPoolExecutor(max_workers=2));server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler('sc.game.telemetry.v1.GameTelemetryService',{'TelemetryStream':grpc.unary_stream_rpc_method_handler(stream,request_deserializer=schema.Request.FromString,response_serializer=schema.Response.SerializeToString)}),));port=server.add_insecure_port('127.0.0.1:0');server.start()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json';save({'auto_connect':True,'port':port},path);c=Controller(player=FakePlayer(),preferences_path=path)
            try:
                win=SentinelWindow(root,c,credential_store=Store(),enable_updates=False);win.auto_connect_startup()
                deadline=time.monotonic()+5
                while c.last_frame is None and time.monotonic()<deadline:root.update();time.sleep(.02)
                self.assertEqual(c.mode,'Live');self.assertIsNotNone(c.last_frame);self.assertEqual(c.state.get('missile_light'),'MAJOR_FLASHING')
                win.stop();self.assertEqual(c.mode,'Offline')
            finally:c.close();root.destroy();server.stop(0).wait(2)

class TestOutputSwitch(unittest.TestCase):
    def test_switch_persists_volume_and_mutes_and_failed_selection_keeps_player(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json';old=FakePlayer();c=Controller(player=old,preferences_path=path);replacement=FakePlayer()
            try:
                old.set_master(.4);old.set_volume('missile',.7);old.set_mute('lock',True)
                with patch.object(c,'_new_player',return_value=replacement):c.select_output('WASAPI | Headset')
                self.assertIs(c.player,replacement);self.assertEqual(replacement.master,.4);self.assertEqual(replacement.volumes['missile'],.7);self.assertIn('lock',replacement.mutes)
                self.assertEqual(c.prefs['output'],'WASAPI | Headset')
                with patch.object(c,'_new_player',side_effect=OSError('unavailable')):
                    with self.assertRaises(OSError):c.select_output('WASAPI | Missing')
                self.assertIs(c.player,replacement);self.assertEqual(c.prefs['output'],'WASAPI | Headset')
            finally:c.close()
