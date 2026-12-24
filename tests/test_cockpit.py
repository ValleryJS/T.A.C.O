"""Experimental cockpit presentation, preference migration, and real Tk switch."""
from dataclasses import replace
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from betty.cockpit import (DisplayData, Painter, PAGES, collect, draw_display,
                           tape_ticks, view_key, warning_state, GREEN, GOLD, RED, MUTED)
from betty.controller import Controller
from betty.sound import FakePlayer
from betty import preferences


class RecordingCanvas:
    def __init__(self):self.items=[]
    def __getattr__(self,name):
        if not name.startswith('create_'):raise AttributeError(name)
        def create(*coords,**kw):
            self.items.append((name,coords,kw))
        return create


class CockpitTests(unittest.TestCase):
    def test_existing_preferences_remain_classic_and_layout_is_persisted(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json'
            path.write_text('{"close_to_tray": true, "intel_lookup": false}')
            old=preferences.load(path)
            self.assertEqual(old['dashboard_layout'],'classic')
            preferences.save({**old,'dashboard_layout':'cockpit'},path)
            saved=preferences.load(path)
            self.assertEqual(saved['dashboard_layout'],'cockpit')
            self.assertTrue(saved['close_to_tray']);self.assertFalse(saved['intel_lookup'])
            preferences.save({**saved,'dashboard_layout':'bad'},path)
            self.assertEqual(preferences.load(path)['dashboard_layout'],'classic')

    def test_live_snapshot_and_simulated_values_never_fake_intel(self):
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'prefs.json')
            try:
                c.start_demo(1);c.poll(10)
                data=collect(c,True)
                self.assertEqual((data.mode,data.heading,data.speed,data.hull),('SIMULATION',81,120,87))
                self.assertEqual((data.decoys,data.noise,data.ready,data.weapons),(28,10,1,2))
                self.assertEqual(data.faces,(94,100,12,45))
                self.assertEqual(data.system_risk,'UNKNOWN')
                self.assertEqual(data.destination,'')
                with patch.object(c.state,'get',side_effect=lambda key:'ON_FOOT' if key=='locomotion' else None):
                    onfoot=collect(c,True);self.assertEqual(onfoot.vehicle,'');self.assertIsNone(onfoot.speed)
                    self.assertIsNone(onfoot.hull);self.assertEqual(onfoot.faces,())
                c.stop()
                self.assertEqual(collect(c,False),DisplayData())
            finally:c.close()

    def test_warning_colors_are_only_based_on_confirmed_alerts(self):
        self.assertEqual(warning_state(False,('missile',)),('NO TELEMETRY',MUTED))
        self.assertEqual(warning_state(True,()),('NO ACTIVE WARNINGS',GREEN))
        self.assertEqual(warning_state(True,('lock',)),('MASTER CAUTION',GOLD))
        self.assertEqual(warning_state(True,('lock','missile')),('MASTER WARNING',RED))

    def test_tape_ticks_and_page_specific_redraw_key(self):
        self.assertEqual(tape_ticks(None,'speed'),())
        self.assertTrue(all(v>=0 for v,_ in tape_ticks(0,'speed')))
        for value in (0,15,218,1200,1000000000):
            self.assertLessEqual(len(tape_ticks(value,'altitude')),7)
        data=DisplayData(receiving=True,heading=22,speed=100)
        changed=replace(data,heading=23,speed=101)
        self.assertNotEqual(view_key('FLIGHT',data),view_key('FLIGHT',changed))
        self.assertEqual(view_key('BIOMETRICS',data),view_key('BIOMETRICS',changed))
        self.assertEqual(view_key('INTEL',data),view_key('INTEL',changed))

    def test_every_mfd_page_draws_within_scaled_canvas_and_handles_missing(self):
        loaded=DisplayData(receiving=True,mode='SIMULATION',vehicle='Test Ship',model='Synthetic',
            speed=218,radar_altitude=1240,vertical_speed=-23,heading=45,hull=87,shield=65,
            hydrogen=74,quantum=31,boost=92,faces=(94,100,12,45),power=(True,False,None)*3,
            health=80,food=70,water=66,oxygen=98,heart=78,active=('missile',),decoys=0,noise=10)
        for width,height in ((735,410),(900,500),(1450,800)):
            for data in (DisplayData(),loaded):
                for page in PAGES:
                    with self.subTest(page=page,width=width,mode=data.mode):
                        canvas=RecordingCanvas()
                        geometry=draw_display(Painter(canvas,width,height),page,data)
                        self.assertGreater(len(canvas.items),20)
                        self.assertEqual(geometry is not None,page in ('FLIGHT','TACTICAL'))
                        for name,coords,kw in canvas.items:
                            self.assertTrue(all(-.01<=v<=(width if i%2==0 else height)+.01 for i,v in enumerate(coords)),(name,coords))

    def test_switch_layout_during_session_and_restore_saved_preference(self):
        import tkinter as tk
        from betty.ui import SentinelWindow
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json'
            c=Controller(player=FakePlayer(),preferences_path=path)
            errors=[];root.report_callback_exception=lambda exc,val,tb:errors.append(val)
            try:
                win=SentinelWindow(root,c,enable_updates=False);root.update()
                self.assertEqual(win.dashboard_layout,'classic');self.assertIsNone(win.cockpit)
                win.demo();root.update()
                engine=c.engine;player=c.player;started=c.demo_started
                win.layout_button.invoke();root.update()
                self.assertEqual(preferences.load(path)['dashboard_layout'],'cockpit')
                self.assertFalse(win.dashboard_classic.winfo_ismapped())
                self.assertTrue(win.cockpit.winfo_ismapped())
                disp=win.cockpit.display
                self.assertEqual(disp.data.mode,'SIMULATION');self.assertGreater(disp.draw_count,0)
                for page,button in win.cockpit.buttons.items():
                    button.invoke();root.update()
                    self.assertEqual(disp.page,page)
                    self.assertEqual(disp.holo_geometry is not None,page in ('FLIGHT','TACTICAL'))
                self.assertEqual(c.engine,engine);self.assertIs(c.player,player);self.assertEqual(c.demo_started,started)
                # Switch away from the hidden renderer without an engine restart.
                win.layout_button.invoke();root.update()
                count=disp.draw_count
                for _ in range(3):win.refresh();root.update()
                self.assertEqual(disp.draw_count,count)
                self.assertEqual(preferences.load(path)['dashboard_layout'],'classic')
                self.assertTrue(win.dashboard_classic.winfo_ismapped());self.assertIs(c.engine,engine)
                win.layout_button.invoke();root.update()
                win.stop();root.update()
                self.assertFalse(disp.data.receiving);self.assertIsNone(disp.data.hull)
                # A saved choice is opt-in and loads on the next launch.
                self.assertEqual(preferences.load(path)['dashboard_layout'],'cockpit')
                self.assertFalse(errors,errors)
                win.close()
            finally:
                c.close()
                try:root.destroy()
                except tk.TclError:pass
            root2=tk.Tk();c2=Controller(player=FakePlayer(),preferences_path=path)
            try:
                win2=SentinelWindow(root2,c2,enable_updates=False);root2.update()
                self.assertEqual(win2.dashboard_layout,'cockpit')
                self.assertTrue(win2.cockpit.winfo_ismapped())
                win2.close()
            finally:
                c2.close()
                try:root2.destroy()
                except tk.TclError:pass


if __name__=='__main__':unittest.main()
