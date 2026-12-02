import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validateVersions,validateUpdaterManifest} from './release-check.mjs';
test('rejects mismatched application manifests',()=>{
  const pkg={version:'0.5.0'},lock={version:'0.5.0',packages:{'':{version:'0.5.0'}}};
  assert.equal(validateVersions(pkg,lock,{version:'0.5.0'},'version = "0.5.0"'),'0.5.0');
  assert.throws(()=>validateVersions(pkg,lock,{version:'0.4.0'},'version = "0.5.0"'));
});
test('checks release manifest URL, platform and signature text',()=>{
  const signature='x'.repeat(64),version='0.5.0';
  const value={signature,url:'https://github.com/ValleryJS/T.A.C.O/releases/download/v0.5.0/Sentinel.exe'};
  const m={version,platforms:{'windows-x86_64':value}};
  assert.equal(validateUpdaterManifest(m,version,[signature]),true);
  assert.throws(()=>validateUpdaterManifest(m,version,[]));
  assert.throws(()=>validateUpdaterManifest({...m,version:'0.4.0'},version,[signature]));
  assert.throws(()=>validateUpdaterManifest({...m,platforms:{'windows-x86_64':{...value,url:'https://example.com/Sentinel.exe'}}},version,[signature]));
});
