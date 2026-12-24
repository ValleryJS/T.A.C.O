import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from betty.hologram import HoloCatalogue, Hologram, load_mesh, render_mesh, heading_yaw, shield_arcs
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

    def test_heading_rotation_and_shield_geometry(self):
        for heading,yaw in ((0,0),(90,270),(180,180),(270,90),(360,0),(None,0),(float('nan'),0)):
            self.assertEqual(heading_yaw(heading),yaw)
        faces=(.9,.8,.2,.4)
        north=shield_arcs(faces,heading_yaw(0));east=shield_arcs(faces,heading_yaw(90))
        self.assertEqual(tuple(a[2] for a in north),faces)
        self.assertEqual(tuple(a[2] for a in east),faces)
        self.assertEqual((north[0][0]+north[0][1]/2)%360,90)
        self.assertEqual((east[0][0]+east[0][1]/2)%360,0)
        self.assertEqual(shield_arcs((.5,),270),((90,360,.5),))
        self.assertEqual(len(shield_arcs((.5,.4),180)),2)
        self.assertEqual(shield_arcs((.5,.4,.3),0),())
        # -Z forward projects upward when north, right when east; +Y is the top.
        points=np.array([[0,0,-1],[0,1,0]],dtype=np.float32)
        from math import radians,cos,sin
        for bearing,expected in ((0,(0,1)),(90,(1,0)),(180,(0,-1)),(270,(-1,0))):
            a=radians(heading_yaw(bearing))
            x,y,z=holo._rotate(points,cos(a),sin(a),0,1)
            np.testing.assert_allclose([x[0],y[0]],expected,atol=1e-6)
            self.assertAlmostEqual(z[1],1.)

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

    def test_shortest_path_fractional_heading_interpolation_and_settle(self):
        motion=holo.HeadingMotion()
        motion.update(359.,1.,snap=True);motion.update(1.,2.)
        self.assertAlmostEqual(motion.value(2.025),359.5)
        self.assertAlmostEqual(motion.value(2.075),.5)
        self.assertEqual(motion.value(2.2),1.)
        motion.update(359.,3.)
        self.assertAlmostEqual(motion.value(3.025),.5)
        self.assertAlmostEqual(motion.value(3.075),359.5)
        # Repeated identical telemetry must not restart motion.
        started=motion.started;motion.update(359.,3.04)
        self.assertEqual(motion.started,started)
        self.assertEqual(motion.value(3.2),359.)
        motion.update(0,4.,snap=True);self.assertEqual(motion.value(4.),0)
        self.assertAlmostEqual(heading_yaw(12.25),347.75)

    def test_cached_top_projection_rotates_pixels_without_another_raster(self):
        from unittest.mock import patch
        from io import BytesIO
        from PIL import Image
        # An asymmetric nose points north in the verified Y-up coordinate frame.
        v=np.array([[-.3,0,.4],[.3,0,.4],[0,0,-.9]],np.float32)
        f=np.array([[0,1,2]],np.int32)
        prepared=holo.prepare_mesh(v,f);g=holo.layer_geometry(450,283)
        with patch.object(holo,'render_mesh',wraps=holo.render_mesh) as raster:
            layer,north=holo.build_top_frame(v,f,prepared,None,g,0)
            cached,east=holo.build_top_frame(v,f,prepared,layer,g,270)
            self.assertIs(layer,cached);self.assertEqual(raster.call_count,1)
        self.assertEqual(layer.mode,'RGBA');self.assertEqual(layer.size,(273,273))
        # Independently compare rotated silhouette against the directly projected
        # mesh: the nose's forward centroid must stay on the correct axis.
        east_layer=np.asarray(layer.rotate(270))[:,:,3]>128
        direct=np.asarray(render_mesh(v,f,273,273,270,90,prepared,layer=True))[:,:,3]>128
        self.assertGreater(np.count_nonzero(east_layer),100)
        self.assertGreater(np.count_nonzero(east_layer&direct)/np.count_nonzero(east_layer|direct),.97)
        self.assertNotEqual(north,east)
        self.assertEqual(layer.getpixel((0,0))[3],0)
        # Stationary background grid and exact centered geometry on large windows.
        self.assertEqual(holo.layer_geometry(2000,1200),(616,211,768))
        self.assertEqual(tuple(np.asarray(Image.open(BytesIO(north)))[0,0]),tuple(np.asarray(Image.open(BytesIO(east)))[0,0]))

    def test_top_view_follows_heading_and_never_spins_when_idle(self):
        import tkinter as tk
        import time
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
                v=np.array([[-20000,0,-15000],[20000,0,-15000],[10000,0,18000],[0,15000,0]],dtype=np.int16)
                f=np.array([[0,1,3],[1,2,3],[0,2,3],[0,1,2]],dtype=np.uint16)
                np.savez_compressed(p,vertices=v,faces=f)
                card=Hologram(root,catalogue=c,pack_dir=d);card.pack(fill='both',expand=True);root.update()
                card.set_vehicle('ANVL_Lightning_F8C',heading=0,shields=(.94,1.,.12,.45));pump(.4)
                self.assertIsNotNone(card.photo);self.assertEqual(card.yaw,0);self.assertEqual(card.pitch,90)
                before=card.last;photo=card.photo;layer=card.layer;self.assertIsNotNone(layer);self.assertEqual(len(card.find_withtag('hud')),5)
                pump(.3);self.assertEqual(card.last,before);self.assertIsNone(card.future);self.assertIsNone(card.frame_timer)
                card.set_vehicle('ANVL_Lightning_F8C',heading=90,shields=(.94,1.,.12,.45));pump(.4)
                self.assertEqual(card.yaw,270);self.assertEqual(card.displayed[-2],270);self.assertEqual(card.pitch,90);self.assertIs(card.photo,photo);self.assertIs(card.layer,layer)
                same=card.last
                card.set_vehicle('ANVL_Lightning_F8C',heading=90,shields=(.2,1.));pump(.15)
                self.assertEqual(card.last,same);self.assertIsNone(card.future);self.assertEqual(len(card.find_withtag('hud')),3)
                card.pack_forget();root.update();card.set_vehicle('ANVL_Lightning_F8C',heading=180.25);pump(.2)
                self.assertIsNone(card.future);self.assertIsNone(card.frame_timer)
                card.pack(fill='both',expand=True);pump(.4);self.assertEqual(card.displayed[-2],179.75)
                card.set_vehicle('ANVL_Lightning_F8C',heading=None);pump(.3)
                self.assertEqual(card.yaw,0);self.assertTrue(any('HDG —' in card.itemcget(i,'text') for i in card.find_withtag('hud') if card.type(i)=='text'))
                card.set_vehicle(seated_without_identity=True);root.update()
                self.assertEqual(card.status,'unreported');self.assertIsNone(card.photo)
                self.assertIn('VEHICLE\nNOT REPORTED',[card.itemcget(i,'text') for i in card.find_all() if card.type(i)=='text'])
                card.set_vehicle();root.update();self.assertEqual(card.status,'empty')
        finally:root.destroy()
