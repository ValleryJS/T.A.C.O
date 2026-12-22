"""Install and uninstall filesystem transactions, without modifying a developer PC."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import nullcontext

from betty import installation as setup, updater
from betty.version import VERSION
from test_updates import layout, archive


class Registration:
    def __init__(self,paths):
        self.paths=paths;self.marker=None;self.version=None;self.fail=False
    def exists(self):return self.marker is not None
    def matches(self,marker):return self.marker==marker
    def check_available(self,desktop):
        if self.exists():raise FileExistsError('registration exists')
    def register(self,marker,version,repair=False):
        self.marker=marker;self.version=version
        if self.fail:raise OSError('registration failure')
        self.paths.start.parent.mkdir(parents=True,exist_ok=True)
        self.paths.start.write_text('link')
        if marker['desktop']:
            self.paths.desktop.parent.mkdir(parents=True,exist_ok=True)
            self.paths.desktop.write_text('link')
    def remove(self,marker):
        if self.marker!=marker:return False
        self.marker=None
        self.paths.start.unlink(missing_ok=True);self.paths.desktop.unlink(missing_ok=True)
        return True
    def refresh(self,marker,version):
        if not self.matches(marker):raise ValueError('mismatch')
        self.version=version


class TestInstall(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.source=layout(self.base/'portable',VERSION,'[sound]\nvolume=1\n')
        (self.source/'ui_state.json').write_text('{"master":42}',encoding='utf-8')
        (self.source/'preferences.json').write_text('{"auto_connect":false}',encoding='utf-8')
        (self.source/'Recorder').mkdir();(self.source/'Recorder'/'retained.jsonl').write_text('test recording')
        (self.source/'unrelated.txt').write_text('Do not migrate unrelated downloads')
        self.paths=setup.InstallPaths(self.base/'Programs'/setup.PRODUCT,self.base/'user-data',
                                      self.base/'start'/'Sentinel.lnk',self.base/'desktop'/'Sentinel.lnk')
        self.reg=Registration(self.paths)

    def test_install_migrates_state_and_preserves_original(self):
        root=setup.install_copy(self.source,self.paths,self.reg,True)
        self.assertTrue(setup.registered(self.paths,self.reg))
        self.assertEqual(root,self.paths.root)
        self.assertEqual(json.loads((root/'ui_state.json').read_text())['master'],42)
        self.assertEqual((root/'Recorder'/'retained.jsonl').read_text(),'test recording')
        self.assertTrue(self.paths.start.is_file());self.assertTrue(self.paths.desktop.is_file())
        self.assertFalse((root/'unrelated.txt').exists())
        self.assertTrue((self.source/'unrelated.txt').is_file())
        self.assertTrue((self.source/updater.APP).is_file())

    def test_existing_unrelated_target_and_registration_refused(self):
        self.paths.root.mkdir(parents=True)
        (self.paths.root/'unrelated.txt').write_text('keep')
        with self.assertRaises(FileExistsError):setup.install_copy(self.source,self.paths,self.reg)
        self.assertEqual((self.paths.root/'unrelated.txt').read_text(),'keep')
        self.paths.root.joinpath('unrelated.txt').unlink();self.paths.root.rmdir()
        self.reg.marker={'id':'unrelated'}
        with self.assertRaises(FileExistsError):setup.install_copy(self.source,self.paths,self.reg)
        self.assertFalse(self.paths.root.exists())

    def test_failed_registration_rolls_back_installation_only(self):
        self.reg.fail=True
        with self.assertRaises(OSError):setup.install_copy(self.source,self.paths,self.reg)
        self.assertFalse(self.paths.root.exists())
        self.assertFalse(self.reg.exists())
        self.assertTrue(self.source.exists())

    def test_uninstall_preserves_data_and_removes_only_managed_root(self):
        root=setup.install_copy(self.source,self.paths,self.reg,False)
        self.assertFalse(self.paths.desktop.exists())
        (root/'custom.txt').write_text('custom user file')
        self.paths.data.mkdir();(self.paths.data/'telemetry.dpapi').write_bytes(b'synthetic encrypted data')
        backup_sibling=root.with_name(root.name+'.backup-12345678');backup_sibling.mkdir()
        (backup_sibling/'old.txt').write_text('old backup')
        saved,leftover=setup.uninstall_copy(self.paths,self.reg)
        self.assertIsNone(leftover)
        self.assertFalse(root.exists())
        self.assertFalse(self.reg.exists());self.assertFalse(self.paths.start.exists())
        self.assertEqual((saved/'custom.txt').read_text(),'custom user file')
        self.assertEqual((saved/'Recorder'/'retained.jsonl').read_text(),'test recording')
        self.assertFalse((saved/updater.APP).exists());self.assertFalse((saved/'_internal').exists())
        self.assertTrue((self.paths.data/'telemetry.dpapi').is_file())
        self.assertTrue(backup_sibling.is_dir());self.assertTrue(self.source.is_dir())

    def test_uninstall_refuses_missing_or_mismatched_marker(self):
        root=setup.install_copy(self.source,self.paths,self.reg)
        marker=root/setup.INSTALL_MARKER
        marker.write_text('{"format":1,"id":"00000000000000000000000000000000","desktop":true}')
        with self.assertRaises(ValueError):setup.uninstall_copy(self.paths,self.reg)
        self.assertTrue(root.exists())
        self.assertTrue(self.reg.exists())

    def test_links_are_refused_in_source_or_installed_data(self):
        target=self.base/'other';target.write_text('keep')
        try:(self.source/'Recorder'/'symlink').symlink_to(target)
        except (OSError,NotImplementedError):self.skipTest('Symlinks not available on this runner')
        with self.assertRaises(ValueError):setup.install_copy(self.source,self.paths,self.reg)
        self.assertEqual(target.read_text(),'keep')
        (self.source/'Recorder'/'symlink').unlink()
        root=setup.install_copy(self.source,self.paths,self.reg)
        (root/'unsafe').symlink_to(target)
        with self.assertRaises(ValueError):setup.uninstall_copy(self.paths,self.reg)
        self.assertEqual(target.read_text(),'keep');self.assertTrue(root.is_dir())

    def test_installed_marker_and_portable_optout_survive_update(self):
        root=setup.install_copy(self.source,self.paths,self.reg)
        prior=setup.read_marker(root)
        newer='9.0.0-alpha'
        new=layout(self.base/'new',newer,'[sound]\nvolume=2\n')
        dest=self.base/'next.zip'
        digest=archive(new,dest)
        (root/setup.PORTABLE_MARKER).write_text('portable')
        backup=updater.install_update(root,dest,newer,digest)
        self.reg.refresh(setup.read_marker(root),newer)
        self.assertEqual(setup.read_marker(root),prior)
        self.assertEqual(setup.read_marker(backup),prior)
        self.assertEqual(self.reg.version,newer)
        self.assertTrue((root/setup.PORTABLE_MARKER).is_file())
        self.assertEqual(json.loads((root/'ui_state.json').read_text())['master'],42)
        self.assertTrue(setup.registered(self.paths,self.reg))


if __name__=='__main__':unittest.main()
