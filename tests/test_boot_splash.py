import unittest
import time
import tkinter as tk
from betty import ui


class TestBootSplash(unittest.TestCase):
    def test_splash_animates_and_transitions_to_dashboard(self):
        try: root=tk.Tk()
        except tk.TclError as exc: self.skipTest(f'No graphical display: {exc}')
        try:
            self.assertTrue(hasattr(ui,'BootSplash'))
            splash=ui.BootSplash(root)
            root.update()
            self.assertTrue(splash.window.winfo_exists())
            before=splash.canvas.coords(splash.sweep)
            deadline=time.monotonic()+.2
            while time.monotonic()<deadline:
                root.update(); time.sleep(.025)
            self.assertNotEqual(splash.canvas.coords(splash.sweep),before)
            splash.stage('Loading warning library',.8)
            splash.finish(minimum=0)
            root.update()
            self.assertFalse(splash.window.winfo_exists())
            self.assertEqual(root.state(),'normal')
        finally: root.destroy()
