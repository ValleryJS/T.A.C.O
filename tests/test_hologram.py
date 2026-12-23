import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from betty.hologram import HoloCatalogue, Hologram, load_mesh, render_mesh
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
