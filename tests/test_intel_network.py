"""Gateway test fixtures are synthetic frames using the observed public record IDs.
No player captures or actual shard identifiers are stored in the repository.
"""
import json
import time
import unittest
from unittest.mock import Mock, patch
from betty import intel, overlay, intel_network as wire, preferences
from betty.gateways import ROUTES


def gate_frame(gate=ROUTES[0], location=None, state='IDLE', target=None, shard='example-shard', game='IN_GAME'):
    return {'game':{'state':'GAME_STATE_'+game,'debug':{'shard_id':shard}},
            'actor':{'state':{'location':{'hierarchy':[{'id':gate.origin_id,'display_name':gate.origin+' System'},
                    {'id':gate.origin_id+'Star','display_name':gate.origin},
                    {'id':location if location is not None else gate.gate_id,'display_name':gate.gate_name}]}}},
            'vehicle':{'state':{'type':'VEHICLE_TYPE_SPACESHIP','class_name':'Example',
                    'quantum_travel':{'state':'QUANTUM_TRAVEL_STATE_'+state,
                                     **({'destination':{'id':target,'display_name':gate.gate_name}} if target else {})}}}}


def summary(level='UNKNOWN',total=0,reporters=0,missiles=0,age=None):
    return {'level':level,'total':total,'reporters':reporters,'radar_locks':total-missiles,
            'missiles':missiles,'last_age_seconds':age}


class TestGateway(unittest.TestCase):
    def test_exact_record_ids_map_both_routes(self):
        for gate in ROUTES:
            snap=intel.snapshot(gate_frame(gate))
            d=snap.destination
            self.assertEqual(d.gateway,gate)
            self.assertEqual(d.phase,'GATE AREA')
            self.assertEqual(d.system_id,gate.target_id)
            self.assertEqual(d.id,gate.exit_id)
            self.assertEqual(wire.query_scope(d).system,gate.target_id)
            self.assertEqual(wire.query_scope(d).location,gate.exit_id)
            self.assertTrue(intel.content_for(d,intel.Catalogue()).interstellar)
            self.assertIsNone(intel.snapshot(gate_frame(gate,location='UnverifiedGateway')).destination)
            self.assertIsNone(intel.snapshot(gate_frame(gate,game='LOADING')).destination)
        f=gate_frame();del f['vehicle']
        self.assertIsNone(intel.snapshot(f).destination)

    def test_crossing_suppresses_reverse_route_and_unknown_qt_not_guessed(self):
        prior=intel.snapshot(gate_frame())
        exit=intel.snapshot(gate_frame(ROUTES[1]),prior)
        self.assertIsNone(exit.destination)
        self.assertIsNone(intel.snapshot(gate_frame(ROUTES[1]),exit).destination)
        elsewhere=intel.snapshot(gate_frame(ROUTES[1],location='Elsewhere'),exit)
        self.assertIsNotNone(intel.snapshot(gate_frame(ROUTES[1]),elsewhere).destination)
        qt=intel.snapshot(gate_frame(location='Elsewhere',state='ALIGNING',target=ROUTES[0].gate_id))
        self.assertEqual(qt.destination.phase,'GATE APPROACH')
        retained=intel.snapshot(gate_frame(location='Elsewhere',state='TRAVELING'),qt)
        self.assertEqual(retained.destination.gateway,ROUTES[0])
        self.assertEqual(retained.destination.target_source,'last reported')
        normal=intel.snapshot(gate_frame(state='TRAVELING',target='OtherTarget'))
        self.assertIsNone(normal.destination.gateway)
        self.assertEqual(normal.destination.id,'OtherTarget')

    def test_overlay_scope_and_risk(self):
        d=intel.snapshot(gate_frame()).destination
        live=wire.parse_intel({'version':1,'system':summary('HIGH',3,2,2,50),'location':summary('ELEVATED',1,1,1,12)})
        content=intel.content_for(d,intel.Catalogue(),live=live)
        self.assertEqual(content.system_threat,'HIGH')
        self.assertEqual(content.threat,'ELEVATED')
        self.assertEqual(content.services,'Stanton Gateway')
        self.assertEqual(content.last_report,'0m 50s ago')
        self.assertEqual(intel.content_for(d,intel.Catalogue()).system_threat,'UNKNOWN')
        m=overlay.OverlayManager();m.native=Mock()
        with patch.object(overlay,'AVAILABLE',True),patch.object(m.foreground,'target',return_value=(0,0,1920,1080)):
            m.tick(d,intel.Catalogue(),preferences.DEFAULTS,live)
            self.assertEqual(m.native.show.call_args.args[0],content)
        m.close()


class TestNetwork(unittest.TestCase):
    def test_endpoint_and_sensitive_metadata(self):
        for invalid in ('http://example.com','https://user:pass@example.com','https://example.com/path','https://example.com?token=foo'):
            with self.assertRaises(ValueError):wire.endpoint(invalid)
        self.assertEqual(wire.endpoint('https://example.com/'),'https://example.com')
        self.assertEqual(wire.endpoint('http://127.0.0.1:8787'),'http://127.0.0.1:8787')
        d=intel.snapshot(gate_frame()).destination
        payload=wire.query_scope(d).body()
        self.assertNotIn('example-shard',json.dumps(payload));self.assertEqual(len(payload['shard']),64)
        self.assertIsNone(wire.scope('',d.system_id,d.id))
        self.assertIsNone(wire.scope('id','arbitrary system','gate'))
        with self.assertRaises(ValueError):wire.parse_intel({'version':1,'system':summary('HIGH'),'location':summary()})
        with self.assertRaises(ValueError):wire.parse_intel({'version':1,'system':summary('LOW',1,1,0,10),'location':summary()})

    def test_opt_in_async_lookup_and_cache_isolation(self):
        send=Mock(return_value={'version':1,'system':summary('HIGH',2,2,1,40),'location':summary()})
        n=wire.Network(send)
        d=intel.snapshot(gate_frame()).destination
        n.tick(d,True);send.assert_not_called()
        n.enable('https://example.com')
        n.tick(d,False);send.assert_not_called()
        n.tick(d,True,100);n.thread.join(1);n.tick(d,True,101)
        self.assertEqual(n.result_for(d,101).system.level,'HIGH')
        self.assertIsNone(n.result_for(d,132))
        other=intel.snapshot(gate_frame(ROUTES[1])).destination
        self.assertIsNone(n.result_for(other,101))
        n.disable();self.assertIsNone(n.result_for(d,101))
        self.assertEqual(send.call_count,1)
        self.assertEqual(send.call_args.args[1],'')

    def test_sustained_major_episode_sharing_only(self):
        n=wire.Network(Mock(return_value={'accepted':True}))
        f=gate_frame()
        f['vehicle']['state']['annunciators']={'misl':'ANNUNCIATOR_STATE_MAJOR_ON'}
        s=intel.snapshot(f)
        n.enable('https://example.com')
        n.observe(f,s,0);n.observe(f,s,2);self.assertEqual(len(n.pending),0)
        n.enable_reporting('x'*43)
        n.observe(f,s,0);n.observe(f,s,.5);self.assertEqual(len(n.pending),0)
        n.observe(f,s,1.1);n.observe(f,s,2);self.assertEqual(len(n.pending),1)
        payload=n.pending[0][1]
        self.assertEqual(payload['location'],ROUTES[0].gate_id)
        self.assertEqual(payload['system'],ROUTES[0].origin_id)
        self.assertEqual(payload['kind'],'radar_lock')
        f['vehicle']['state']['annunciators']['misl']='ANNUNCIATOR_STATE_MAJOR_FLASHING'
        n.observe(f,s,3);n.observe(f,s,4.1);self.assertEqual(len(n.pending),2)
        n.disable_reporting();self.assertTrue(n.enabled);self.assertFalse(n.share);self.assertEqual(n.token,'')
        self.assertEqual(len(n.pending),0)
        n.observe(f,s,5);self.assertEqual(len(n.pending),0)

    def test_public_requests_never_carry_reporting_key(self):
        response=Mock()
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.read.return_value=b'{"version":1}'
        with patch.object(wire,'build_opener') as opener:
            opener.return_value.open.return_value=response
            wire.request('https://example.com','x'*43,'intel',{})
            self.assertIsNone(opener.return_value.open.call_args.args[0].get_header('Authorization'))
            wire.request('https://example.com','x'*43,'incidents',{})
            self.assertEqual(opener.return_value.open.call_args.args[0].get_header('Authorization'),'Bearer '+'x'*43)
            with self.assertRaises(ValueError):wire.request('https://example.com','','incidents',{})

    def test_default_lookup_and_persisted_opt_out_no_keys(self):
        from pathlib import Path
        import tempfile
        from betty.controller import Controller
        from betty.sound import FakePlayer
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'prefs.json'
            c=Controller(player=FakePlayer(),preferences_path=path)
            try:
                self.assertTrue(c.network.enabled)
                self.assertFalse(c.network.share)
                self.assertEqual(c.network.origin,wire.DEFAULT_ORIGIN)
                self.assertEqual(c.network.token,'')
                # The default client must actually fetch risk on a known live
                # scope, without a key or any real Internet traffic in this test.
                c.network.send=Mock(return_value={'version':1,'system':summary(),'location':summary()})
                c.mode='Live';c.conn=Mock(status='CONNECTED')
                c.conn.get.side_effect=[(time.time(),gate_frame()),None]
                c.poll()
                c.network.thread.join(1)
                self.assertEqual(c.network.send.call_args.args[1:3],('','intel'))
                c.conn.get.side_effect=[None]
                c.poll()
                self.assertIsNotNone(c.network.result_for(c.intel.destination))
                c.stop()
                c.set_intel_lookup(False)
                self.assertFalse(c.network.enabled)
                self.assertFalse(preferences.load(path)['intel_lookup'])
                c.set_intel_lookup(True,'http://127.0.0.1:8787')
                self.assertTrue(c.network.enabled)
                self.assertEqual(c.network.origin,'http://127.0.0.1:8787')
                c.network.enable_reporting('x'*43)
                c.set_intel_lookup(True,'https://example.com')
                self.assertFalse(c.network.share)
                self.assertEqual(c.network.token,'')
                self.assertNotIn('x'*43,path.read_text())
                c.set_intel_lookup(False)
            finally:c.close()
            c=Controller(player=FakePlayer(),preferences_path=path)
            try:self.assertFalse(c.network.enabled)
            finally:c.close()


    def test_ui_public_lookup_and_separate_reporting(self):
        import tkinter as tk
        from pathlib import Path
        import tempfile
        from betty.controller import Controller
        from betty.sound import FakePlayer
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        root.withdraw()
        with tempfile.TemporaryDirectory() as folder:
            c=Controller(player=FakePlayer(),preferences_path=Path(folder)/'prefs.json')
            try:
                win=SentinelWindow(root,c,enable_updates=False);win.show('Intel')
                self.assertTrue(win.network_lookup.get())
                self.assertTrue(c.network.enabled);self.assertFalse(c.network.share)
                self.assertEqual(win.network_button.cget('text'),'Enable incident reporting')
                win.network_lookup.set(False);win.toggle_lookup()
                self.assertFalse(c.network.enabled)
                self.assertEqual(win.network_button.cget('state'),'disabled')
                win.network_lookup.set(True);win.toggle_lookup()
                self.assertTrue(c.network.enabled)
                win.network_key.set('x'*43)
                with patch('betty.ui.messagebox.askyesno',return_value=True):win.toggle_reporting()
                self.assertTrue(c.network.share);self.assertTrue(c.network.enabled)
                self.assertEqual(win.network_key.get(),'')
                win.toggle_reporting()
                self.assertFalse(c.network.share);self.assertTrue(c.network.enabled)
                self.assertIn('Public lookup only',win.network_status.cget('text'))
            finally:win.close()


if __name__=='__main__':unittest.main()
