"""Preview updater: trust boundary, archive safety and actual filesystem replacement."""
import hashlib
import io
import json
import os
import uuid
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from betty import updater


def release(version, digest='a'*64, **changes):
    name = f'REDLINE-SENTINEL-v{version}-windows.zip'
    row = {'tag_name': 'v'+version, 'draft': False, 'prerelease': version.endswith('-alpha'),
           'assets': [{'name': name, 'size': 100, 'digest': 'sha256:'+digest,
                       'browser_download_url': f'https://github.com/ValleryJS/T.A.C.O/releases/download/v{version}/{name}'}]}
    row.update(changes)
    return row


def layout(root, version, settings):
    root.mkdir()
    (root/'REDLINE SENTINEL.exe').write_bytes(b'exe '+version.encode())
    (root/'SentinelUpdater.exe').write_bytes(b'helper')
    (root/'_internal').mkdir(); (root/'_internal'/'runtime.dll').write_bytes(b'dll')
    (root/'sentinel-version.txt').write_text(version, encoding='utf-8')
    (root/'settings.toml').write_text(settings, encoding='utf-8')
    (root/'defaults').mkdir(); (root/'defaults'/'settings.toml').write_text(settings, encoding='utf-8')
    (root/'field_map.toml').write_text('[fields]\n', encoding='utf-8')
    (root/'defaults'/'field_map.toml').write_text('[fields]\n', encoding='utf-8')
    (root/'schema').mkdir(); (root/'schema'/'sc_telemetry_5.0.desc').write_bytes(b'desc')
    return root


def archive(root, target, extra=None):
    with zipfile.ZipFile(target,'w') as z:
        for p in root.rglob('*'):
            if p.is_file(): z.write(p,'REDLINE SENTINEL/'+p.relative_to(root).as_posix())
        if extra: z.writestr(extra, b'evil')
    return hashlib.sha256(target.read_bytes()).hexdigest()


class TestUpdateSelection(unittest.TestCase):
    def test_selects_newest_compatible_preview_not_lexical(self):
        self.assertTrue(hasattr(updater,'select_update'), 'release discovery must exist')
        selected = updater.select_update([release('0.1.9-alpha'), release('0.1.10-alpha'),
                    release('0.1.99-alpha', draft=True), release('0.1.4-alpha')], '0.1.6-alpha')
        self.assertEqual(selected.version, '0.1.10-alpha')
        self.assertIsNone(updater.select_update([release('0.1.6-alpha'), release('0.1.5-alpha')], '0.1.6-alpha'))

    def test_four_part_hotfix_and_future_normal_release(self):
        self.assertEqual(updater.version_key('0.1.26-alpha'),(0,1,26,0))
        self.assertEqual(updater.version_key('v0.1.26.1-alpha'),(0,1,26,1))
        self.assertEqual(updater.select_update([release('0.1.26.1-alpha')],'0.1.26-alpha').version,'0.1.26.1-alpha')
        self.assertEqual(updater.select_update([release('0.1.26.1-alpha'),release('0.1.26.10-alpha')],'0.1.26.1-alpha').version,'0.1.26.10-alpha')
        self.assertEqual(updater.select_update([release('0.1.27-alpha'),release('0.1.26.10-alpha')],'0.1.26.1-alpha').version,'0.1.27-alpha')
        self.assertEqual(updater.select_update([release('0.1.28-alpha'),release('0.1.27-alpha')],'0.1.27-alpha').version,'0.1.28-alpha')
        self.assertIsNone(updater.select_update([release('0.1.26-alpha'),release('0.1.26.1-alpha')],'0.1.26.1-alpha'))
        for malformed in ('0.1.26.0-alpha','0.1.26.01-alpha','0.1.26.1.2-alpha','0.1.26.1','0.1.26.1-beta'):
            with self.subTest(version=malformed), self.assertRaises(ValueError):
                updater.version_key(malformed)

    def test_rejects_untrusted_url_and_missing_digest(self):
        self.assertTrue(hasattr(updater,'select_update'))
        malicious=release('0.1.7-alpha'); malicious['assets'][0]['browser_download_url']='https://example.com/evil.zip'
        unhashed=release('0.1.8-alpha'); unhashed['assets'][0]['digest']=None
        self.assertIsNone(updater.select_update([malicious, unhashed], '0.1.6-alpha'))

    def test_https_allowlist_rejects_untrusted_origins_and_redirects(self):
        for url in ('http://github.com/x','https://github.com.evil.example/x',
                    'https://user:pw@github.com/x','https://github.com:444/x','file:///tmp/x'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                updater._open(url)
        handler=updater._GitHubRedirect()
        with self.assertRaises(ValueError):
            handler.redirect_request(None,None,302,'',{},'https://example.com/evil.zip')

    def test_download_verifies_digest_size_and_cleans_failed_partial(self):
        data=b'zip payload'; sha=hashlib.sha256(data).hexdigest()
        update=updater.Update('0.1.7-alpha','https://github.com/ValleryJS/T.A.C.O/example.zip',sha,len(data))
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'update.zip'
            with patch.object(updater,'_open',return_value=io.BytesIO(data)):
                self.assertEqual(updater.download_update(update,target),target)
            self.assertEqual(target.read_bytes(),data)
            with patch.object(updater,'_open',return_value=io.BytesIO(data)):
                with self.assertRaises(FileExistsError): updater.download_update(update,target)
            self.assertEqual(target.read_bytes(),data)
            bad=Path(d)/'bad.zip'
            with patch.object(updater,'_open',return_value=io.BytesIO(b'bad payload')):
                with self.assertRaises(ValueError): updater.download_update(update,bad)
            self.assertFalse(bad.exists())


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()  # Windows temp paths may use 8.3 aliases
        self.install=layout(self.root/'installed','0.1.6-alpha','[sound]\nvolume=1\n[alerts.old]\nrepeat=3\n')
        self.new=layout(self.root/'new','0.1.7-alpha','[sound]\nvolume=2\n[alerts.old]\nrepeat=4\n[alerts.new]\nenabled=true\n')
        self.zip=self.root/'next.zip'
        (self.install/'settings.toml').write_text('[sound]\nvolume=0.42\n[alerts.old]\nrepeat=3\n',encoding='utf-8')
        (self.install/'ui_state.json').write_text('{"master":42}',encoding='utf-8')
        (self.install/'Recorder').mkdir(); (self.install/'Recorder'/'flight.jsonl').write_text('flight')

    def test_install_replaces_app_preserves_modified_settings_and_data(self):
        self.assertTrue(hasattr(updater,'install_update'))
        digest=archive(self.new,self.zip)
        backup=updater.install_update(self.install,self.zip,'0.1.7-alpha',digest)
        self.assertEqual((self.install/'sentinel-version.txt').read_text(),'0.1.7-alpha')
        self.assertEqual(json.loads((self.install/'ui_state.json').read_text()),{'master':42})
        self.assertEqual((self.install/'Recorder'/'flight.jsonl').read_text(),'flight')
        import tomllib
        merged=tomllib.loads((self.install/'settings.toml').read_text())
        self.assertEqual(merged['sound']['volume'],.42)
        self.assertEqual(merged['alerts']['old']['repeat'],4)
        self.assertTrue(merged['alerts']['new']['enabled'])
        self.assertEqual((backup/'sentinel-version.txt').read_text(),'0.1.6-alpha')

    def test_bad_digest_and_traversal_leave_original_intact(self):
        self.assertTrue(hasattr(updater,'install_update'))
        archive(self.new,self.zip)
        with self.assertRaises(ValueError): updater.install_update(self.install,self.zip,'0.1.7-alpha','0'*64)
        digest=archive(self.new,self.zip,'REDLINE SENTINEL/../../outside.exe')
        with self.assertRaises(ValueError): updater.install_update(self.install,self.zip,'0.1.7-alpha',digest)
        self.assertFalse((self.root/'outside.exe').exists())
        self.assertEqual((self.install/'sentinel-version.txt').read_text(),'0.1.6-alpha')
        self.assertEqual((self.install/'ui_state.json').read_text(),'{"master":42}')

    def test_wrong_version_refused(self):
        self.assertTrue(hasattr(updater,'install_update'))
        digest=archive(self.new,self.zip)
        with self.assertRaises(ValueError): updater.install_update(self.install,self.zip,'0.1.8-alpha',digest)
        self.assertEqual((self.install/'sentinel-version.txt').read_text(),'0.1.6-alpha')

    def test_install_rolls_back_if_final_rename_fails(self):
        self.assertTrue(hasattr(updater,'install_update'))
        digest=archive(self.new,self.zip)
        original=Path.rename
        def fail_stage(path,dest):
            if Path(dest)==self.install and path.name=='REDLINE SENTINEL':
                raise OSError('simulated locked target')
            return original(path,dest)
        with patch.object(Path,'rename',fail_stage):
            with self.assertRaises(OSError): updater.install_update(self.install,self.zip,'0.1.7-alpha',digest)
        self.assertEqual((self.install/'sentinel-version.txt').read_text(),'0.1.6-alpha')
        self.assertEqual((self.install/'ui_state.json').read_text(),'{"master":42}')


    def test_retry_rename_transient_windows_lock(self):
        target=self.root/'retry-target'
        real=Path.rename
        locked=PermissionError('temporary Windows lock')
        locked.winerror=32
        calls=[]
        def rename(source,destination):
            calls.append(destination)
            if len(calls)<3:raise locked
            return real(source,destination)
        with patch.object(Path,'rename',rename),patch.object(updater.time,'sleep') as delay:
            updater.retry_rename(self.install,target)
        self.assertEqual(len(calls),3);self.assertEqual(delay.call_count,2);self.assertTrue(target.is_dir())

    def test_retry_rename_does_not_replace_existing_destination(self):
        target=self.root/'occupied';target.mkdir();(target/'keep').write_text('safe')
        with self.assertRaises(FileExistsError):updater.retry_rename(self.install,target)
        self.assertTrue(self.install.is_dir())
        self.assertEqual((target/'keep').read_text(),'safe')

    def test_update_trace_indicates_failure_before_replacement(self):
        import updater_launcher as launch
        archive(self.new,self.zip)
        with patch.dict(os.environ,{'LOCALAPPDATA':str(self.root/'local')}),patch.object(launch,'managed_context',return_value=(None,None)):
            rc=launch.update_main([str(self.install),str(self.zip),'0.1.7-alpha','0'*64,'0','--no-restart'])
        self.assertEqual(rc,1);self.assertTrue(self.install.exists())
        log=(self.root/'local'/'REDLINE'/'SENTINEL'/'update-last.log').read_text()
        self.assertIn('Failure at Verify downloaded archive',log)
        self.assertIn('SHA-256',log)
        self.assertNotIn(str(self.install),log)

    def test_update_trace_succeeds_and_preserves_backup(self):
        import updater_launcher as launch
        digest=archive(self.new,self.zip)
        with patch.dict(os.environ,{'LOCALAPPDATA':str(self.root/'local')}),patch.object(launch,'managed_context',return_value=(None,None)):
            rc=launch.update_main([str(self.install),str(self.zip),'0.1.7-alpha',digest,'0','--no-restart'])
        self.assertEqual(rc,0)
        self.assertEqual((self.install/'sentinel-version.txt').read_text(),'0.1.7-alpha')
        self.assertTrue(list(self.root.glob(self.install.name+'.backup-*')))
        self.assertIn('Update completed successfully',(self.root/'update.log').read_text())

    def test_utf8_bom_custom_settings_are_preserved(self):
        prior=self.install/'settings.toml'
        prior.write_text(prior.read_text(encoding='utf-8'),encoding='utf-8-sig')
        digest=archive(self.new,self.zip)
        updater.install_update(self.install,self.zip,'0.1.7-alpha',digest)
        self.assertEqual(updater.tomlkit.parse((self.install/'settings.toml').read_text())['sound']['volume'],.42)

    @unittest.skipUnless(os.name=='nt','Windows registration acceptance test')
    def test_registered_update_uses_real_registry_lock_and_custom_location(self):
        import updater_launcher as launch
        from betty import installation as setup
        paths=setup.InstallPaths(self.install,self.root/'managed-data',self.root/'Start'/'sentinel.lnk',
             self.root/'Desktop'/'sentinel.lnk',setup.REGISTRY+'.UpdateTest.'+uuid.uuid4().hex)
        reg=setup.WindowsRegistration(paths)
        marker={'format':1,'id':uuid.uuid4().hex,'desktop':False}
        (self.install/setup.INSTALL_MARKER).write_text(json.dumps(marker))
        try:
            reg.register(marker,'0.1.6-alpha')
            digest=archive(self.new,self.zip)
            with patch.dict(os.environ,{'LOCALAPPDATA':str(self.root/'local')}),patch.object(launch,'windows_paths',return_value=paths):
                rc=launch.update_main([str(self.install),str(self.zip),'0.1.7-alpha',digest,'0','--no-restart'])
            self.assertEqual(rc,0)
            self.assertTrue(setup.registered(paths,reg))
            self.assertEqual(reg.display_version(),'0.1.7-alpha')
            self.assertEqual(setup.read_marker(self.install),marker)
            self.assertEqual((self.install/'ui_state.json').read_text(),'{"master":42}')
            self.assertTrue(reg.shortcut_matches(paths.start))
        finally:
            if reg.matches(marker):reg.remove(marker)

    @unittest.skipUnless(os.name=='nt','Windows repair entry point')
    def test_repair_uses_verified_release_and_requests_confirmation(self):
        import updater_launcher as launch
        import sys
        update=updater.Update('0.1.7-alpha','https://github.com/ValleryJS/T.A.C.O/example.zip','a'*64,1024)
        with patch.object(sys,'frozen',True,create=True),patch.object(launch,'managed_context',return_value=(None,None)),patch.object(launch,'check_for_update',return_value=update),patch.object(launch,'message',return_value=7),patch.object(launch,'download_update') as dl:
            self.assertEqual(launch.repair_start(self.install),0);dl.assert_not_called()
        with patch.object(sys,'frozen',True,create=True),patch.object(launch,'managed_context',return_value=(None,None)),patch.object(launch,'check_for_update',return_value=update),patch.object(launch,'message',return_value=6),patch.object(launch.tempfile,'mkdtemp',return_value=str(self.root)),patch.object(launch,'download_update') as dl,patch.object(launch,'update_main',return_value=0) as apply:
            self.assertEqual(launch.repair_start(self.install),0)
            dl.assert_called_once_with(update,self.root/'update.zip')
            apply.assert_called_once_with([str(self.install),str(self.root/'update.zip'),update.version,update.digest,'0'])
