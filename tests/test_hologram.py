import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from betty.hologram import HoloCatalogue, Hologram, load_mesh, render_mesh, clockwise_yaw
from betty import hologram as holo
from betty import config


class HologramTests(unittest.TestCase):
    def test_catalogue_complete_and_exact_variants(self):
        c=HoloCatalogue()
        self.assertEqual(len(c.rows),258)
        self.assertEqual(sum(bool(x.get('mesh')) for x in c.rows),251)
        self.assertEqual(len({x['mesh'] for x in c.rows if x.get('mesh')}),226)
        mk1=c.resolve('ANVL_Hornet_F7C');mk2=c.resolve('ANVL_Hornet_F7C_Mk2')
        self.assertEqual(mk1['name'],'F7C Hornet Mk I');self.assertEqual(mk2['name'],'F7C Hornet Mk II')
        self.assertNotEqual(mk1['mesh'],mk2['mesh'])
        self.assertEqual(c.resolve('ANVL_Lightning_F8C','Custom ship')['name'],'F8C Lightning')
        self.assertEqual(c.resolve('','Anvil F8C Lightning')['name'],'F8C Lightning')
        self.assertEqual(c.resolve('RSI_Ursa_Rover')['name'],'Ursa')
        self.assertNotIn('mesh',c.resolve('RSI_Ursa_Rover','Ursa Medivac'))
        self.assertNotIn('mesh',c.resolve('MRAI_Pulse'))
        self.assertIsNone(c.resolve('ANVL_Lightning_F8','F8C Lightning'))
        self.assertIsNone(c.resolve('ANVL_Hornet_Unknown','Not a ship'))

    def test_no_model_for_unavailable_exact_names(self):
        c=HoloCatalogue()
        for name in ('Pulse','PTV','P-72 Archimedes Emerald','Ursa Fortuna','Ursa','85X','Merchantman'):
            with self.subTest(name=name):self.assertNotIn('mesh',c.resolve('',name))
        self.assertIsNone(c.resolve('','Unknown test ship'))

    def test_mesh_renderer_and_corrupt_mesh(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.npz'
            v=np.array([[-20000,-15000,0],[20000,-15000,0],[20000,15000,0],[-20000,15000,0],[0,0,18000]],dtype=np.int16)
            f=np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4],[0,3,2],[0,2,1]],dtype=np.uint16)
            np.savez_compressed(p,vertices=v,faces=f)
            a,n=load_mesh(p);first=render_mesh(a,n,190,118);other=render_mesh(a,n,190,118,92,40)
            self.assertEqual(first.shape,(118,190,3));self.assertEqual(first.dtype,np.uint8)
            self.assertFalse(np.array_equal(first,other));self.assertGreater(int(first[:,:,1].max()),100)
            # A large filled triangle surface, not a dot cloud.
            self.assertGreater(np.count_nonzero(first[:,:,1]>100),1000)
            np.savez_compressed(p,vertices=v,faces=np.array([[0,1,999]],dtype=np.uint16))
            self.assertRaises(ValueError,load_mesh,p)

    def test_depth_test_is_independent_of_face_order(self):
        v=np.array([[-.7,-.7,.3],[.7,-.7,.3],[0,.7,.3],[-.7,-.7,-.3],[.7,-.7,-.3],[0,.7,-.3]],dtype=np.float32)
        f=np.array([[0,1,2],[3,4,5]],dtype=np.int32)
        a=render_mesh(v,f,190,118,0,0);b=render_mesh(v,f[::-1],190,118,0,0)
        np.testing.assert_array_equal(a,b)

    def test_canvas_red_banner_and_switch_to_real_sample(self):
        import tkinter as tk
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(f'No graphical display: {exc}')
        try:
            root.geometry('250x170')
            c=HoloCatalogue();card=Hologram(root,catalogue=c);card.pack(fill='both',expand=True);root.update()
            card.set_vehicle('RSI_Ursa_Rover','Ursa');root.update()
            self.assertEqual(card.status,'unavailable')
            self.assertIn('HOLOGRAM\nUNAVAILABLE',[card.itemcget(i,'text') for i in card.find_all() if card.type(i)=='text'])
            card.set_vehicle('','');root.update();self.assertEqual(card.status,'empty')
            r=c.resolve('ANVL_Lightning_F8C');sample=Path(config.app_path('data','holograms-mesh',r['mesh']+'.npz'))
            card.set_vehicle('ANVL_Lightning_F8C','F8C Lightning');root.update()
            self.assertEqual(card.status,'ready' if sample.is_file() else 'unavailable')
            if sample.is_file():
                import time
                deadline=time.monotonic()+5
                while card.photo is None and time.monotonic()<deadline:root.update();time.sleep(.02)
                self.assertIsNotNone(card.photo);before=card.last;card.set_vehicle('ANVL_Lightning_F8C','F8C Lightning');self.assertEqual(card.last,before)
            card.set_vehicle('','');self.assertEqual(card.status,'empty');self.assertIsNone(card.vertices)
        finally:root.destroy()

    def test_exact_new_vehicle_aliases_reuse_the_existing_meshes(self):
        c=HoloCatalogue()
        for model,name,expected in (
            ('ANVL_Auxilia','Anvil Auxilia','HM6 Auxilia'),
            ('ANVL_HM6_Auxilia','','HM6 Auxilia'),
            ('','Anvil HM6 Auxilia','HM6 Auxilia'),
            ('','Anvil MH6 Auxilia','HM6 Auxilia'),
            ('GRIN_MFC','','MFC'),
            ('','Greycat MFC','MFC'),
            ('MISC_Raptor','','RAPTOR'),
            ('','MISC R.A.P.T.O.R.','RAPTOR')):
            with self.subTest(model=model,name=name):
                row=c.resolve(model,name)
                self.assertEqual(row['name'],expected)
                self.assertTrue(row['mesh'])
        self.assertIsNone(c.resolve('ANVL_Auxilia_UnknownVariant',''))

    def test_clockwise_rotation_and_wraparound(self):
        self.assertAlmostEqual(clockwise_yaw(34.,1.),28.)
        self.assertAlmostEqual(clockwise_yaw(34.,60.),34.)
        self.assertAlmostEqual(clockwise_yaw(2.,1.),356.)
        self.assertEqual(clockwise_yaw(34.,-1.),34.)

    @unittest.skipIf(holo._holo_raster is None,'Native renderer not built')
    def test_native_raster_agrees_with_reference(self):
        x=np.array([[5,30,15],[8,25,15]],np.float32)
        y=np.array([[5,8,30],[8,8,25]],np.float32)
        z=np.array([[.2,.3,.2],[.6,.6,.6]],np.float32)
        shade=np.array([80,220],np.int32)
        expected=holo._rasterize_numpy(x,y,z,shade,40,40)
        actual=np.frombuffer(holo._holo_raster.rasterize(x,y,z,shade,40,40),np.int32)
        np.testing.assert_array_equal(actual>0,expected>0)
        np.testing.assert_array_equal(actual&255,expected&255)
        self.assertLessEqual(int(np.max(np.abs((actual>>8)-(expected>>8)))),1)
        with self.assertRaises(ValueError):holo._holo_raster.rasterize(x,y,z,shade,1000,40)
        with self.assertRaises(ValueError):holo._holo_raster.rasterize(x,y,z,shade[:1],40,40)

    def test_visible_rotation_pause_drag_and_unreported_seat(self):
        import tkinter as tk
        import time
        from types import SimpleNamespace
        try:root=tk.Tk()
        except tk.TclError as exc:self.skipTest(f'No graphical display: {exc}')
        def pump(seconds):
            until=time.monotonic()+seconds
            while time.monotonic()<until:root.update();time.sleep(.01)
        try:
            root.geometry('260x180');c=HoloCatalogue()
            with tempfile.TemporaryDirectory() as d:
                row=c.resolve('ANVL_Lightning_F8C')
                p=Path(d)/(row['mesh']+'.npz')
                v=np.array([[-20000,-15000,0],[20000,-15000,0],[20000,15000,0],[0,0,18000]],dtype=np.int16)
                f=np.array([[0,1,3],[1,2,3],[0,2,3],[0,1,2]],dtype=np.uint16)
                np.savez_compressed(p,vertices=v,faces=f)
                card=Hologram(root,catalogue=c,pack_dir=d);card.pack(fill='both',expand=True);root.update()
                card.set_vehicle('ANVL_Lightning_F8C');pump(.4)
                self.assertIsNotNone(card.photo);self.assertLess(card.yaw,34.)
                first=card.yaw;item=card.image_item;photo=card.photo
                pump(.3);self.assertLess(card.yaw,first);self.assertEqual(card.image_item,item);self.assertIs(card.photo,photo)
                card.start_drag(SimpleNamespace(x=20,y=20));first=card.yaw;pump(.25)
                self.assertEqual(card.yaw,first);self.assertIsNone(card.animation)
                card.move_drag(SimpleNamespace(x=40,y=20));pump(.15);self.assertGreater(card.yaw,first)
                card.end_drag();first=card.yaw;pump(.25);self.assertEqual(card.yaw,first)
                pump(1.6);self.assertLess(card.yaw,first)
                card.pack_forget();root.update();first=card.yaw;pump(.3)
                self.assertEqual(card.yaw,first);self.assertIsNone(card.animation);self.assertIsNone(card.request)
                card.pack(fill='both',expand=True);pump(.3);self.assertLess(card.yaw,first)
                card.set_vehicle(seated_without_identity=True);root.update()
                self.assertEqual(card.status,'unreported');self.assertIsNone(card.animation);self.assertIsNone(card.photo)
                self.assertIn('VEHICLE\nNOT REPORTED',[card.itemcget(i,'text') for i in card.find_all() if card.type(i)=='text'])
                card.set_vehicle();root.update();self.assertEqual(card.status,'empty')
        finally:root.destroy()
