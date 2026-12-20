"""The passphrase is encrypted for the Windows user or not stored at all."""
import os
from pathlib import Path
import tempfile
import unittest
from betty import credentials


class TestCredentials(unittest.TestCase):
    @unittest.skipUnless(os.name=='nt','Windows DPAPI required')
    def test_windows_roundtrip_replacement_forget_and_corruption(self):
        self.assertTrue(hasattr(credentials,'CredentialStore'))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'secret.dpapi'; s=credentials.CredentialStore(p)
            self.assertEqual(s.load(),'')
            s.save('test-secret-123')
            self.assertNotIn(b'test-secret-123',p.read_bytes())
            self.assertEqual(credentials.CredentialStore(p).load(),'test-secret-123')
            s.save('replacement-456'); self.assertEqual(s.load(),'replacement-456')
            p.write_bytes(b'corrupted'); self.assertEqual(s.load(),'')
            s.forget(); self.assertFalse(p.exists())

    @unittest.skipIf(os.name=='nt','non-Windows plaintext fallback must be disabled')
    def test_unsupported_platform_never_writes_plaintext(self):
        self.assertTrue(hasattr(credentials,'CredentialStore'))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'secret.dpapi'; s=credentials.CredentialStore(p)
            self.assertFalse(s.available)
            with self.assertRaises(OSError): s.save('test-secret-123')
            self.assertFalse(p.exists()); self.assertEqual(s.load(),'')

    @unittest.skipUnless(os.name=='nt','Windows DPAPI required')
    def test_connection_ui_restores_saves_and_forgets(self):
        import tkinter as tk
        from unittest.mock import patch
        from betty.controller import Controller
        from betty.sound import FakePlayer
        from betty.ui import SentinelWindow
        try: root=tk.Tk()
        except tk.TclError as exc: self.skipTest(f'No graphical display: {exc}')
        root.withdraw()
        c=Controller(player=FakePlayer())
        try:
            with tempfile.TemporaryDirectory() as d:
                store=credentials.CredentialStore(Path(d)/'secret.dpapi');store.save('test-ui-first')
                win=SentinelWindow(root,c,credential_store=store,enable_updates=False)
                self.assertEqual(win.passphrase.get(),'test-ui-first')
                win.passphrase.set('test-ui-second')
                # Stub only the external live connection; real DPAPI and window logic run.
                with patch.object(c,'start_live',return_value=None): win.connect()
                self.assertEqual(store.load(),'test-ui-second')
                win.forget_passphrase();self.assertEqual(store.load(),'');self.assertEqual(win.passphrase.get(),'')
        finally: c.close();root.destroy()
