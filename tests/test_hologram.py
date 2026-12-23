import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from betty.hologram import HoloCatalogue, Hologram, load_points, render_points, SAMPLE_COUNT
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

    def test_point_renderer_and_corrupt_sample(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.npz';rng=np.random.default_rng(42)
            coords=rng.integers(-22000,22000,(SAMPLE_COUNT,3),dtype=np.int16)
            normals=np.full((SAMPLE_COUNT,3),72,dtype=np.int8)
            np.savez_compressed(p,points=coords,normals=normals)
            a,n=load_points(p);first=render_points(a,n,190,118);other=render_points(a,n,190,118,92,40)
            self.assertEqual(first.shape,(118,190,3));self.assertEqual(first.dtype,np.uint8)
            self.assertFalse(np.array_equal(first,other));self.assertGreater(int(first[:,:,1].max()),100)
            np.savez_compressed(p,points=coords[:10],normals=normals[:10]);self.assertRaises(ValueError,load_points,p)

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
            r=c.resolve('ANVL_Lightning_F8C');sample=Path(config.app_path('data','holograms',r['mesh']+'.npz'))
            card.set_vehicle('ANVL_Lightning_F8C','F8C Lightning');root.update()
            self.assertEqual(card.status,'ready' if sample.is_file() else 'unavailable')
            if sample.is_file():
                self.assertIsNotNone(card.photo);before=card.last;card.set_vehicle('ANVL_Lightning_F8C','F8C Lightning');self.assertEqual(card.last,before)
            card.set_vehicle('','');self.assertEqual(card.status,'empty');self.assertIsNone(card.points)
        finally:root.destroy()
