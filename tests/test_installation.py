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
    def __init__(self,paths,state=None):
        self.paths=paths
        self.state=state if state is not None else {'marker':None,'version':None,'root':None,'fail':False}
    @property
    def marker(self):return self.state['marker']
    @marker.setter
    def marker(self,value):self.state['marker']=value
    @property
    def version(self):return self.state['version']
    @version.setter
    def version(self,value):self.state['version']=value
    @property
    def fail(self):return self.state['fail']
    @fail.setter
    def fail(self,value):self.state['fail']=value
    def at(self,paths):return Registration(paths,self.state)
    def _values(self):
        return {'InstallLocation':str(self.state['root']),'SentinelInstallId':self.marker['id']} if self.marker else None
    def exists(self):return self.marker is not None
    def matches(self,marker):return self.marker==marker and self.state['root']==self.paths.root
    def shortcut_matches(self,path):
        return path.is_file() and path.read_text()==str(self.paths.root)
    def check_available(self,desktop):
        if self.exists():raise FileExistsError('registration exists')
    def register(self,marker,version,repair=False):
        self.marker=marker;self.version=version;self.state['root']=self.paths.root
        if self.fail or self.state.get('fail_root')==self.paths.root:raise OSError('registration failure')
        self.paths.start.parent.mkdir(parents=True,exist_ok=True)
        self.paths.start.write_text(str(self.paths.root))
        if marker['desktop']:
            self.paths.desktop.parent.mkdir(parents=True,exist_ok=True)
            self.paths.desktop.write_text(str(self.paths.root))
    def remove(self,marker):
        if not self.matches(marker):return False
        self.marker=None;self.state['root']=None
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

    def test_custom_path_discovery_and_legacy_move(self):
        root=setup.install_copy(self.source,self.paths,self.reg,True)
        marker=setup.read_marker(root)
        (root/'custom.txt').write_text('custom user file')
        target=self.base/'Other drive folder'/'My Sentinel'
        new,old=setup.relocate_copy(self.paths,self.reg,target)
        self.assertEqual(new.root,target)
        self.assertFalse(root.exists())
        self.assertTrue(old.is_dir())
        self.assertEqual(setup.discover_paths(self.paths,self.reg),new)
        moved=self.reg.at(new)
        self.assertTrue(setup.registered(new,moved))
        self.assertEqual(setup.read_marker(target),marker)
        self.assertTrue(moved.shortcut_matches(new.start))
        self.assertTrue(moved.shortcut_matches(new.desktop))
        self.assertEqual((target/'custom.txt').read_text(),'custom user file')
        self.assertEqual((target/'Recorder'/'retained.jsonl').read_text(),'test recording')
        self.assertIsNone(setup.finish_relocation(old))
        self.assertFalse(old.exists())
        backup,leftover=setup.uninstall_copy(new,moved)
        self.assertIsNone(leftover)
        self.assertEqual((backup/'custom.txt').read_text(),'custom user file')
        self.assertFalse(target.exists())

    def test_failed_registration_during_move_restores_old_install(self):
        root=setup.install_copy(self.source,self.paths,self.reg)
        target=self.base/'other'/'SENTINEL'
        self.reg.state['fail_root']=target
        with self.assertRaises(OSError):setup.relocate_copy(self.paths,self.reg,target)
        self.assertTrue(setup.registered(self.paths,self.reg))
        self.assertTrue(self.reg.shortcut_matches(self.paths.start))
        self.assertFalse(target.exists())
        self.assertTrue((root/'Recorder'/'retained.jsonl').is_file())

    def test_failed_launch_rollback_restores_registration_and_tree(self):
        root=setup.install_copy(self.source,self.paths,self.reg)
        new,old=setup.relocate_copy(self.paths,self.reg,self.base/'other'/'SENTINEL')
        setup.rollback_relocation(self.paths,self.reg,new,old)
        self.assertTrue(root.exists())
        self.assertFalse(new.root.exists())
        self.assertFalse(old.exists())
        self.assertTrue(setup.registered(self.paths,self.reg))

    def test_destination_rejects_existing_nested_and_userdata_paths(self):
        root=setup.install_copy(self.source,self.paths,self.reg)
        for target in (root,root/'nested',root.parent,self.paths.data/'nested',self.base,'relative'):
            with self.subTest(target=target),self.assertRaises((ValueError,FileExistsError)):
                setup.destination_paths(root,self.paths,target)
        existing=self.base/'existing';existing.mkdir()
        (existing/'keep').write_text('do not touch')
        with self.assertRaises(FileExistsError):setup.relocate_copy(self.paths,self.reg,existing)
        self.assertEqual((existing/'keep').read_text(),'do not touch')

    def test_custom_path_installs_and_updates(self):
        custom=setup.destination_paths(self.source,self.paths,self.base/'custom'/'SENTINEL')
        reg=self.reg.at(custom)
        root=setup.install_copy(self.source,custom,reg,False)
        self.assertEqual(setup.discover_paths(self.paths,self.reg),custom)
        marker=setup.read_marker(root)
        new=layout(self.base/'new','9.0.0-alpha','[sound]\nvolume=2\n')
        zip_path=self.base/'next.zip'
        backup=updater.install_update(root,zip_path,'9.0.0-alpha',archive(new,zip_path))
        reg.refresh(setup.read_marker(root),'9.0.0-alpha')
        self.assertEqual(setup.read_marker(root),marker)
        self.assertTrue(setup.registered(custom,reg))
        self.assertTrue(backup.exists())


if __name__=='__main__':unittest.main()
