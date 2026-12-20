"""Preview updater: trust boundary, archive safety and actual filesystem replacement."""
import hashlib
import io
import json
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
