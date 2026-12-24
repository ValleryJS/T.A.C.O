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


    @unittest.skipUnless(os.name=='nt','Windows DPAPI required')
    def test_reporting_key_encrypted_and_origin_bound(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'reporting.dpapi';s=credentials.ReportingKeyStore(path)
            a='https://sentinel-api.redline-arsenal.net';b='https://example.test'
            key='R'*43
            s.save(a,key);self.assertNotIn(key.encode(),path.read_bytes())
            self.assertEqual(credentials.ReportingKeyStore(path).load(a),key)
            self.assertEqual(s.load(b),'')
            s.save(b,'Z'*43);self.assertEqual(s.load(a),'');self.assertEqual(s.load(b),'Z'*43)
            s.forget();self.assertFalse(path.exists())

    def test_reporting_key_store_roundtrip_and_origin_binding_without_windows(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'reporting.dpapi'
            s=credentials.ReportingKeyStore(path);s.store.available=True
            a='https://sentinel-api.redline-arsenal.net';b='https://example.test'
            # Stub protection only. Actual storage, validation and origin binding run.
            with patch('betty.credentials._crypt',side_effect=lambda data,protect:bytes(c^173 for c in data)):
                s.save(a,'A'*43);self.assertEqual(s.load(a),'A'*43);self.assertEqual(s.load(b),'')
                self.assertNotIn(b'A'*43,path.read_bytes())
                with self.assertRaises(ValueError):s.save(a,'invalid')
                s.forget();self.assertEqual(s.load(a),'')

    @unittest.skipUnless(os.name=='nt','Windows DPAPI required')
    def test_reporting_field_restored_without_enabling_sharing(self):
        import tkinter as tk
        from betty.controller import Controller
        from betty.sound import FakePlayer
        from betty.ui import SentinelWindow
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);store=credentials.ReportingKeyStore(folder/'reporting.dpapi')
            c=Controller(player=FakePlayer(),preferences_path=folder/'prefs.json')
            try:root=tk.Tk()
            except tk.TclError as exc:c.close();self.skipTest(str(exc))
            root.withdraw()
            try:
                store.save(c.prefs['intel_origin'],'A'*43)
                win=SentinelWindow(root,c,credential_store=credentials.CredentialStore(folder/'telemetry.dpapi'),reporting_store=store,enable_updates=False)
                self.assertEqual(win.network_key.get(),'A'*43);self.assertFalse(c.network.share)
                win.network_key.set('B'*43);win.persist_reporting_key()
                self.assertEqual(store.load(c.prefs['intel_origin']),'B'*43)
                win.network_lookup.set(False);win.toggle_lookup()
                self.assertEqual(win.network_key.get(),'B'*43)
                win.forget_reporting_key();self.assertEqual(store.load(c.prefs['intel_origin']),'');self.assertEqual(win.network_key.get(),'')
            finally:c.close();root.destroy()
