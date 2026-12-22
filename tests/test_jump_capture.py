"""Phase 0: evidence collection through actual 5.0 protobuf decoder, not a jump detector."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from betty import config, jump_capture
from betty.connection import frame_to_dict
from betty.controller import Controller
from betty.jump_capture import JumpCapture
from betty.schema import load_schema
from betty.sound import FakePlayer


def frame(system='Stanton', target=None, shard='sensitive-shard-A', game='IN_GAME',
          phase='IDLE', qdrv='OFF', local=None):
    proto=load_schema(config.app_path('schema', 'sc_telemetry_5.0.desc')).Response()
    proto.game.state='GAME_STATE_'+game
    if shard is not None:
        proto.game.debug.shard_id=shard
        proto.game.debug.shard_name='sensitive-shard-name'
    proto.actor.state.player_name='sensitive-pilot-name'
    if system is not None:
        proto.actor.state.location.hierarchy.add(id='system_'+system, display_name=system)
    if local is not None:
        proto.actor.state.location.hierarchy.add(id='loc_'+local, display_name=local)
    q=proto.vehicle.state.quantum_travel
    q.state='QUANTUM_TRAVEL_STATE_'+phase
    proto.vehicle.state.annunciators.qdrv='ANNUNCIATOR_STATE_'+qdrv
    proto.vehicle.state.master_mode.mode='VEHICLE_MASTER_MODE_NAVIGATION'
    if target:
        q.destination.id='gate_'+target
        q.destination.display_name=target
    if phase=='TRAVELING':
        q.eta_seconds=24
        q.remaining_distance_m=12345
    result=frame_to_dict(proto)
    # Extra unknown fields must never leak even if a future client supplies them.
    result['authorization']='Bearer sensitive-passphrase'
    result['actor']['state']['unexpected']='sensitive-other-field'
    return result


class TestJumpCapture(unittest.TestCase):
    def timeline(self, c):
        return json.loads(c.report_text())['timeline']

    def test_interstellar_timeline_and_privacy(self):
        c=JumpCapture()
        c.observe(frame(), now=0)
        self.assertEqual(c.frames, 0)
        c.start(now=10)
        c.transport('CONNECTED', True, now=10)
        c.observe(frame(target='Pyro Gateway', phase='ALIGNING'), now=10)
        c.observe(frame(target='Pyro Gateway', phase='TRAVELING'), now=11)
        c.observe(frame(local='Pyro Gateway', qdrv='MAJOR_ON'), now=12)
        # Loading and missing data must be observed directly, not filtered by overlay snapshot.
        f=frame(system=None, shard=None, game='LOADING', phase='TRAVELING')
        del f['vehicle']
        c.observe(f, now=13)
        c.transport('WAITING', False, now=15)
        c.observe(frame(system='Pyro', local='Stanton Gateway'), gap=True, now=19)
        c.transport('CONNECTED', True, now=19)
        c.observe(frame(system='Pyro', shard='sensitive-shard-B'), now=20)
        c.stop(now=21)
        report=c.report_text()
        payload=json.loads(report)
        self.assertEqual(payload['duration_s'],11)
        self.assertEqual(payload['frames_observed'],6)
        for secret in ('sensitive-shard-A', 'sensitive-shard-B', 'sensitive-shard-name',
                       'sensitive-pilot-name', 'sensitive-passphrase', 'sensitive-other-field'):
            self.assertNotIn(secret,report)
        self.assertEqual(c._aliases,{})
        rows=[x for x in payload['timeline'] if x['kind']=='telemetry']
        self.assertEqual(rows[0]['quantum_travel']['destination'],
                         {'id':'gate_Pyro Gateway','display_name':'Pyro Gateway'})
        self.assertEqual(rows[1]['quantum_travel']['eta_seconds'],24)
        self.assertEqual(rows[2]['location_hierarchy'][-1]['display_name'],'Pyro Gateway')
        self.assertEqual(rows[2]['qdrv'],'MAJOR_ON')
        self.assertEqual(rows[3]['game_state'],'LOADING')
        self.assertIsNone(rows[3]['quantum_travel'])
        self.assertIsNone(rows[3]['shard_alias'])
        self.assertEqual(rows[4]['location_hierarchy'][0]['display_name'],'Pyro')
        self.assertEqual(rows[4]['reason'],'after frame gap')
        self.assertEqual(rows[0]['shard_alias'], rows[4]['shard_alias'])
        self.assertNotEqual(rows[4]['shard_alias'], rows[5]['shard_alias'])
        self.assertTrue(any(x.get('connection')=='WAITING' and not x['recent_frame']
                            for x in payload['timeline']))

    def test_sampling_and_presence_changes(self):
        c=JumpCapture()
        c.start(now=0)
        f=frame(phase='TRAVELING', target='Gate')
        q=f['vehicle']['state']['quantum_travel']
        q['spool_ratio']=0
        c.observe(f, now=0)
        q['spool_ratio']=.1
        c.observe(f, now=.05)     # zero -> positive
        for i in range(1,100):
            q['spool_ratio']=.1+i*.008
            q['eta_seconds']=24-i*.1
            c.observe(f, now=.05+i*.04)
        self.assertEqual(len(c.entries),2)
        q['spool_ratio']=1
        c.observe(f, now=4.1)     # positive -> complete
        self.assertEqual(len(c.entries),3)
        c.observe(f, now=9.11)    # periodic
        self.assertEqual(c.entries[-1]['reason'],'periodic')
        del q['destination']
        c.observe(f, now=9.2)
        self.assertIsNone(c.entries[-1]['quantum_travel']['destination'])
        q['eta_seconds']=0
        c.observe(f, now=9.21)
        self.assertEqual(c.entries[-1]['quantum_travel']['eta_seconds'],0)
        del q['eta_seconds']
        c.observe(f, now=9.22)
        self.assertIsNone(c.entries[-1]['quantum_travel']['eta_seconds'])
        with self.assertRaises(ValueError):c.report_text()
        c.stop(now=10)
        self.assertEqual(len(self.timeline(c)),7)

    def test_bounds_and_new_capture(self):
        c=JumpCapture()
        c.start(now=0)
        c.transport('WAITING',False,now=jump_capture.MAX_SECONDS)
        self.assertFalse(c.active)
        self.assertEqual(json.loads(c.report_text())['stop_reason'],'time limit reached')
        c.start(now=0)
        with patch.object(jump_capture,'MAX_ENTRIES',2):
            c.observe(frame(shard='first'),now=1)
            c.observe(frame(shard='second'),now=2)
            c.observe(frame(shard='third'),now=3)
        self.assertFalse(c.active)
        self.assertEqual(len(c.entries),2)
        self.assertEqual(c.reason,'entry limit reached')
        c.start(now=0)
        c.observe(frame(shard='third'),now=1)
        self.assertEqual(c.entries[0]['shard_alias'],'shard-1')
        c.stop(now=2)

    def test_controller_only_live_5_0_and_retains_when_stream_recovers(self):
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'prefs.json');c.set_intel_lookup(False)
            try:
                with self.assertRaises(ValueError):c.start_jump_capture()
                c.start_demo(now=100);c.poll(100)
                with self.assertRaises(ValueError):c.start_jump_capture()
                c.stop()
                c.mode='Live';c.version='5.0';c.conn=Mock(status='CONNECTED')
                c.conn.get.side_effect=[(100,frame()),None]
                c.poll(100);c.start_jump_capture()
                c.conn.get.side_effect=[(101,frame(target='Gate',phase='TRAVELING')),None]
                c.poll(101)
                c.conn.status='WAITING';c.conn.get.side_effect=[None]
                c.poll(106)
                self.assertTrue(c.jump_capture.active)
                c.conn.status='CONNECTED';c.conn.get.side_effect=[(100,frame(system='Stale')),(107,frame(system='Pyro')),None]
                c.poll(107)
                self.assertEqual(c.jump_capture.frames,2)
                c.stop()
                self.assertFalse(c.jump_capture.active)
                report=c.jump_capture.report_text()
                self.assertIn('Pyro',report)
                self.assertNotIn('Stale',report)
                c.mode='Live';c.version='4.10';c.conn=Mock(status='CONNECTED');c.last_frame=108
                with self.assertRaises(ValueError):c.start_jump_capture()
                self.assertEqual(c.jump_capture.report_text(),report)
            finally:c.close()

    def test_window_capture_and_explicit_export(self):
        import tkinter as tk
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(f'No graphical display: {exc}')
        root.withdraw()
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'prefs.json');c.set_intel_lookup(False)
            try:
                c.recorder.folder=d
                win=SentinelWindow(root,c,enable_updates=False)
                win.show('Intel')
                self.assertEqual(win.jump_button.cget('state'),'disabled')
                self.assertEqual(win.jump_export.cget('state'),'disabled')
                c.mode='Live';c.conn=Mock(status='CONNECTED')
                c.conn.get.side_effect=[(time.time(),frame()),None]
                c.poll()
                win.render_intel()
                self.assertEqual(win.jump_button.cget('state'),'normal')
                with patch('betty.ui.messagebox.askyesno',return_value=False):
                    win.toggle_jump_capture()
                self.assertFalse(c.jump_capture.active)
                with patch('betty.ui.messagebox.askyesno',return_value=True):
                    win.toggle_jump_capture()
                self.assertTrue(c.jump_capture.active)
                self.assertEqual(win.jump_export.cget('state'),'disabled')
                c.conn.get.side_effect=[(time.time(),frame(target='Pyro Gateway',phase='TRAVELING')),None]
                c.poll()
                win.toggle_jump_capture()
                self.assertIn('Save report before closing',win.jump_status.cget('text'))
                path=Path(d)/'report.json'
                self.assertFalse(path.exists())
                with patch('betty.ui.filedialog.asksaveasfilename',return_value=str(path)):
                    win.save_jump_report()
                data=json.loads(path.read_text(encoding='utf-8'))
                self.assertEqual(data['frames_observed'],1)
                self.assertIn('Pyro Gateway',path.read_text(encoding='utf-8'))
                self.assertIn('Report saved',win.jump_status.cget('text'))
            finally:
                c.close();root.destroy()


if __name__=='__main__':unittest.main()
