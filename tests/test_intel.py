import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

from betty import config, intel, intel_fetch, overlay, preferences
from betty.connection import frame_to_dict
from betty.controller import Controller, scrub_frame
from betty.schema import load_schema
from betty.sound import FakePlayer


def frame(phase='TRAVELING', named=True, debug=True):
    schema=load_schema(config.app_path('schema','sc_telemetry_5.0.desc'))
    proto=schema.Response()
    proto.game.state='GAME_STATE_IN_GAME'
    if debug:
        proto.game.debug.shard_id='private-shard-id'
        proto.game.debug.shard_name='private-shard-name'
    proto.actor.state.player_name='private-pilot'
    proto.actor.state.location.hierarchy.add(id='private-origin',display_name='Origin')
    q=proto.vehicle.state.quantum_travel
    q.state='QUANTUM_TRAVEL_STATE_'+phase
    if named:
        q.destination.id='private-record-id'
        q.destination.display_name='Destination'
    q.eta_seconds=24
    q.remaining_distance_m=100000
    return frame_to_dict(proto)


class TestSnapshot(unittest.TestCase):
    def test_from_real_descriptor(self):
        snap=intel.snapshot(frame())
        self.assertEqual(snap.destination.name,'Destination')
        self.assertEqual(snap.destination.id,'private-record-id')
        self.assertEqual(snap.shard_id,'private-shard-id')
        self.assertEqual(snap.destination.eta,24)
        self.assertEqual(snap.destination.distance,100000)
        self.assertEqual(snap.destination.system,'Origin')
    def test_no_align_eta_or_stale_destination(self):
        d=intel.snapshot(frame('ALIGNING')).destination
        self.assertIsNone(d.eta);self.assertIsNone(d.distance)
        for phase in ('IDLE','OFF','COOLDOWN'):
            self.assertIsNone(intel.snapshot(frame(phase)).destination)
        d=intel.snapshot(frame(named=False)).destination
        self.assertEqual(d.phase,'TRAVELING')
        self.assertEqual(d.display_name,'Destination not reported')
        self.assertEqual(d.target_source,'not reported')
        self.assertEqual(intel.snapshot(frame(debug=False)).shard_id,'')
        f=frame();f['game']['state']='GAME_STATE_FRONT_END'
        self.assertIsNone(intel.snapshot(f).destination);self.assertEqual(intel.snapshot(f).game_state,'FRONT_END')
        f=frame();del f['vehicle']
        self.assertIsNone(intel.snapshot(f).destination)
    def test_partial_telemetry_and_target_provenance(self):
        f=frame('ALIGNING');prior=intel.snapshot(f)
        no_name=frame('TRAVELING',named=False)
        clear=intel.snapshot(no_name)
        self.assertEqual(clear.destination.target_source,'not reported')
        kept=intel.snapshot(no_name,prior)
        self.assertEqual(kept.destination.display_name,'Destination')
        self.assertEqual(kept.destination.target_source,'last reported')
        self.assertIn('Last reported target',intel.content_for(kept.destination,intel.Catalogue()).source)
        self.assertEqual(intel.snapshot(no_name,kept).destination.target_source,'last reported')
        idle=intel.snapshot(frame('IDLE',named=False),kept)
        self.assertIsNone(idle.destination)
        self.assertEqual(intel.snapshot(no_name,idle).destination.target_source,'not reported')
        self.assertEqual(intel.snapshot(frame('ALIGNING',named=False),kept).destination.target_source,'not reported')
        different=frame('TRAVELING',named=False);different['game']['debug']['shard_id']='new-shard'
        self.assertEqual(intel.snapshot(different,kept).destination.target_source,'not reported')
        no_name['game'].pop('state')
        self.assertEqual(intel.snapshot(no_name).destination.phase,'TRAVELING')
        q=no_name['vehicle']['state']['quantum_travel']
        q['state']='QUANTUM_TRAVEL_STATE_UNSPECIFIED'
        self.assertEqual(intel.snapshot(no_name).destination.phase,'TRAVELING')
        q.pop('eta_seconds');q.pop('remaining_distance_m')
        self.assertIsNone(intel.snapshot(no_name).destination)
        q['destination']={'id':'record','display_name':'Destination'}
        self.assertEqual(intel.snapshot(no_name).destination.phase,'TARGET AVAILABLE')
        q['state']='QUANTUM_TRAVEL_STATE_IDLE'
        self.assertIsNone(intel.snapshot(no_name).destination)

    def test_unknown_and_zero_are_distinct(self):
        f=frame()
        q=f['vehicle']['state']['quantum_travel']
        q.pop('eta_seconds');q['remaining_distance_m']=0
        d=intel.snapshot(f).destination
        self.assertIsNone(d.eta);self.assertEqual(d.distance,0)
        q['eta_seconds']='NaN';q['remaining_distance_m']=-1
        self.assertIsNone(intel.snapshot(f).destination.eta)
        self.assertIsNone(intel.snapshot(f).destination.distance)
    def test_private_fields_not_recorded(self):
        import json
        result=json.dumps(scrub_frame(frame()))
        for secret in ('private-record-id','private-shard-id','private-shard-name','private-pilot','private-origin','Destination'):
            self.assertNotIn(secret,result)
    def test_controller_clears_on_frame_loss_disconnect_and_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'prefs.json');c.set_intel_lookup(False)
            try:
                c.mode='Live'
                c.conn=Mock(status='CONNECTED')
                c.conn.get.side_effect=[(100,frame()),None]
                c.poll(100)
                self.assertIsNotNone(c.intel.destination)
                c.conn.get.side_effect=[None]
                c.poll(104)
                self.assertEqual(c.intel,intel.Snapshot())
                c.conn.get.side_effect=[(105,frame()),None]
                c.poll(105);self.assertIsNotNone(c.intel.destination)
                c.conn.status='WAITING';c.conn.get.side_effect=[None]
                c.poll(105.1);self.assertEqual(c.intel,intel.Snapshot())
                c.stop();self.assertEqual(c.intel,intel.Snapshot())
                c.mode='Live';c.version='4.10';c.conn=Mock(status='CONNECTED')
                c.conn.get.side_effect=[(106,frame()),None]
                c.poll(106);self.assertEqual(c.intel,intel.Snapshot())
            finally:c.close()


class TestCatalogue(unittest.TestCase):
    def test_bulk_requests_only_use_public_system_ids(self):
        requests=[]
        def fetch(endpoint):
            requests.append(endpoint)
            if endpoint=='star_systems':
                return [{'id':1,'name':'System','is_available_live':1},
                        {'id':2,'name':'Not live','is_available_live':0}]
            return [{'name':'Destination','nickname':'Alias','is_available_live':1,
                     'is_monitored':0,'is_armistice':1,'has_refuel':1,
                     'jurisdiction_name':'Authority','planet_name':'Planet'}] if endpoint.startswith('space_stations') else []
        catalogue=intel_fetch.download_catalogue(fetch)
        self.assertEqual(requests,['star_systems']+[f'{e}?id_star_system=1' for e in intel.KINDS])
        dest=intel.snapshot(frame()).destination
        loc=catalogue.match(dest)
        self.assertEqual(loc.name,'Destination')
        self.assertFalse(loc.monitored);self.assertTrue(loc.armistice);self.assertEqual(loc.services,('Fuel',))
        content=intel.content_for(dest,catalogue)
        self.assertIn('Unmonitored',content.security);self.assertIn('Armistice',content.security)
        self.assertEqual(content.jurisdiction,'Authority')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'intel.json'
            intel.save_catalogue(path,catalogue)
            self.assertEqual(intel.load_catalogue(path).match(dest),loc)
            self.assertNotIn('private-shard-id',path.read_text())
            self.assertNotIn('private-record-id',path.read_text())
            path.write_text('broken')
            self.assertFalse(intel.load_catalogue(path).locations)
    def test_ambiguous_names_and_unlisted_security_unknown(self):
        d=intel.Destination('id','Same','ALIGNING')
        cat=intel.Catalogue([intel.Location('Same','A'),intel.Location('Same','B')],time.time())
        self.assertIsNone(cat.match(d))
        self.assertEqual(intel.content_for(d,cat).security,'Unknown')
        loc=intel.Location('Same','A')
        view=intel.content_for(d,intel.Catalogue([loc],1))
        self.assertEqual(view.security,'Monitoring unknown')
        self.assertIn('older than',view.source)
    def test_network_allowlist_blocks_arbitrary_destinations(self):
        for endpoint in ('https://evil.example/', 'space_stations?name=private-destination',
                         'space_stations?id_star_system=1&shard=private', 'users', 'star_systems?private=1'):
            with self.assertRaises(ValueError):intel_fetch.fetch_rows(endpoint)
        import json
        resp=Mock()
        resp.__enter__=Mock(return_value=resp);resp.__exit__=Mock(return_value=False)
        resp.read.return_value=json.dumps({'status':'ok','data':[]}).encode()
        with patch.object(intel_fetch.urllib.request,'build_opener') as build:
            build.return_value.open.return_value=resp
            self.assertEqual(intel_fetch.fetch_rows('star_systems'),[])
            request=build.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,'https://api.uexcorp.uk/2.0/star_systems')
            self.assertEqual(request.get_method(),'GET')

    def test_failed_or_empty_download_does_not_invent_data(self):
        with self.assertRaises(ValueError):intel_fetch.download_catalogue(lambda _:[])
        self.assertEqual(intel.content_for(intel.snapshot(frame()).destination,intel.Catalogue()).security,'Unknown')
    def test_preferences_limits(self):
        p=preferences._clean({'intel_overlay':False,'intel_corner':'Bottom left','intel_scale':999,'intel_opacity':20})
        self.assertFalse(p['intel_overlay']);self.assertEqual(p['intel_corner'],'Bottom left')
        self.assertEqual(p['intel_scale'],100);self.assertEqual(p['intel_opacity'],92)


class TestOverlay(unittest.TestCase):
    def test_placement_multimonitor_and_small_window(self):
        self.assertEqual(overlay.placement((-1920,0,0,1080)),(-377,12,365,350))
        x,y,w,h=overlay.placement((120,100,480,400),'Bottom left',160)
        self.assertGreaterEqual(x,120);self.assertGreaterEqual(y,100)
        self.assertLessEqual(x+w,480);self.assertLessEqual(y+h,400)
        self.assertIsNone(overlay.placement((0,0,100,100)))
        self.assertEqual(overlay.placement((0,0,1920,1080),'Mid-Right'),(1543,365,365,350))
        self.assertEqual(overlay.placement((-1920,0,0,1080),'Mid-Left'),(-1908,365,365,350))
        for name in ('Mid-Right','Mid-Left'):
            self.assertEqual(preferences._clean({'intel_corner':name})['intel_corner'],name)
    def test_foreground_recognition_is_narrow(self):
        self.assertEqual(overlay.recognized_game('StarCitizen.EXE'),'game process')
        self.assertEqual(overlay.recognized_game('','Star Citizen - LIVE'),'game window caption')
        self.assertEqual(overlay.recognized_game('','Star Citizen (PTU)'),'game window caption')
        self.assertEqual(overlay.recognized_game('chrome.exe','Star Citizen'),'')
        self.assertEqual(overlay.recognized_game('','Star Citizen - Google Chrome'),'')
    def test_live_unknown_target_still_submits_and_keeps_diagnostic(self):
        m=overlay.OverlayManager();fake=Mock();fake.visible=True;m.native=fake
        dest=intel.snapshot(frame(named=False)).destination
        prefs=preferences.DEFAULTS.copy()
        with patch.object(overlay,'AVAILABLE',True),patch.object(m.foreground,'target',return_value=(0,0,1920,1080)):
            m.tick(dest,intel.Catalogue(),prefs)
            self.assertEqual(fake.show.call_args.args[0].name,'Destination not reported')
            self.assertIn('submitted during this jump',m.last_live)
        with patch.object(overlay,'AVAILABLE',True),patch.object(m.foreground,'target',return_value=None):
            m.tick(dest,intel.Catalogue(),prefs)
            self.assertIn('submitted during this jump',m.last_live)
            m.tick(None,intel.Catalogue(),prefs)
            self.assertIn('submitted during this jump',m.last_live)
        m.close()
    def test_manager_hides_outside_game_and_no_destination(self):
        m=overlay.OverlayManager()
        fake=Mock();fake.visible=True;m.native=fake
        prefs=preferences.DEFAULTS.copy()
        dest=intel.snapshot(frame()).destination
        with patch.object(overlay,'AVAILABLE',True),patch.object(m.foreground,'target',return_value=None):
            m.tick(dest,intel.Catalogue(),prefs)
            fake.hide.assert_called()
            fake.show.assert_not_called()
        with patch.object(overlay,'AVAILABLE',True),patch.object(m.foreground,'target',return_value=(0,0,1920,1080)):
            m.tick(dest,intel.Catalogue(),prefs)
            fake.show.assert_called_once()
            m.tick(None,intel.Catalogue(),prefs)
            self.assertEqual(fake.hide.call_count,2)
            m.preview()
            m.tick(None,intel.Catalogue(),prefs)
            self.assertTrue(fake.show.call_args.args[0].preview)
        m.close()
    def test_intel_page_scroll_and_wrapping_at_minimum_size(self):
        import tkinter as tk
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'prefs.json');c.set_intel_lookup(False)
            win=None
            try:
                win=SentinelWindow(root,c,enable_updates=False);root.geometry('1000x660')
                win.show('Intel');root.update();root.update_idletasks()
                region=win.intel_canvas.bbox('all')
                self.assertIsNotNone(region)
                self.assertLessEqual(int(win.intel_details.cget('wraplength')),win.intel_canvas.winfo_width())
                win.intel_canvas.yview_moveto(1);root.update()
                self.assertLessEqual(win.intel_details.winfo_rooty()+win.intel_details.winfo_height(),
                                     win.intel_canvas.winfo_rooty()+win.intel_canvas.winfo_height()+1)
            finally:
                if win:win.close()
                else:c.close();root.destroy()

    @unittest.skipUnless(overlay.AVAILABLE,'Windows native overlay')
    def test_native_layered_topmost_clickthrough_no_focus(self):
        overlay.native_smoke()

class NyxLocationTests(unittest.TestCase):
    def test_continuous_travel_partial_target_preserved_and_system_only(self):
        named=frame('ALIGNING')
        named['actor']['state']['location']['hierarchy']=[{'id':'NyxSolarSystem','display_name':'Nyx System'},{'id':'NyxStar','display_name':'Nyx'},{'id':'ExamplePlanet','display_name':'Example planet'},{}]
        prior=intel.snapshot(named)
        self.assertEqual(prior.current_location_id,'ExamplePlanet')
        self.assertEqual(prior.current_location_name,'Example planet')
        raw=frame('TRAVELING',named=False);raw['actor']=named['actor']
        raw['vehicle']['state']['quantum_travel']['state']='QUANTUM_TRAVEL_STATE_UNSPECIFIED'
        kept=intel.snapshot(raw,prior)
        self.assertEqual(kept.destination.display_name,'Destination')
        self.assertEqual(kept.destination.target_source,'last reported')
        unknown=intel.snapshot(raw)
        self.assertEqual(unknown.destination.display_name,'Destination not reported')
        from betty.intel_network import query_scope
        self.assertEqual(query_scope(unknown.destination).location,'')
        self.assertEqual(query_scope(unknown.destination).system,'NyxSolarSystem')
        self.assertTrue(intel.content_for(unknown.destination,intel.Catalogue()).system_only)
        self.assertIn('Nyx',intel.content_for(unknown.destination,intel.Catalogue()).location)

    def test_placeholder_name_falls_back_to_real_record_not_fake_location(self):
        f=frame()
        f['vehicle']['state']['quantum_travel']['destination']={'id':'NyxPlanetRecord','display_name':'No Location Reported'}
        result=intel.snapshot(f)
        self.assertEqual(result.destination.display_name,'NyxPlanetRecord')
        f['vehicle']['state']['quantum_travel']['destination']={'display_name':'No Location Reported'}
        self.assertEqual(intel.snapshot(f).destination.display_name,'Destination not reported')

    def test_catalogue_orbits_and_duplicate_names_scoped(self):
        dest=intel.Destination('Planet','Example planet','TRAVELING',system='Nyx System')
        moon=intel.Location('Example planet','Nyx',kind='planets')
        orbit=intel.Location('Example planet','Nyx',kind='orbits')
        other=intel.Location('Example planet','Stanton',kind='planets')
        self.assertEqual(intel.Catalogue([moon,orbit,other]).match(dest),moon)
        self.assertEqual(intel.Catalogue([orbit]).match(dest),orbit)
