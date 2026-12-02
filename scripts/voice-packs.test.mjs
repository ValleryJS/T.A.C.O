import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,dirname} from 'node:path';
import {createHash} from 'node:crypto';
import {eventCatalog} from '../src/lib/events.ts';
import {entries,audioPath,textHash,checkMp3,inspect} from './voice-packs.mjs';
function sample(){const b=Buffer.alloc(1024);b.set([255,251,144,0]);return b;}
test('catalogue has a unique clip per persona and event',()=>{
  const all=entries();assert.equal(all.length,54);assert.equal(new Set(all.map(audioPath)).size,all.length);
});
test('rejects invalid MP3 data and invalid ID3 header',()=>{
  assert.throws(()=>checkMp3(Buffer.from('not audio')));
  assert.throws(()=>checkMp3(Buffer.alloc(1024)));
  const bad=Buffer.alloc(1024);bad.write('ID3');bad[6]=255;assert.throws(()=>checkMp3(bad));
  assert.doesNotThrow(()=>checkMp3(sample()));
});
test('empty bundles permit explicit fallback; unapproved and stale recordings fail validation',async()=>{
  const root=await mkdtemp(join(tmpdir(),'sentinel-voices-'));
  try{
    let manifest=await inspect(root);assert.equal(manifest.entries.filter(e=>e.available).length,0);
    const e=entries()[0],audio=sample(),path=join(root,audioPath(e));
    const meta={version:1,pack:e.pack,id:e.id,textSha256:textHash(e),audioSha256:createHash('sha256').update(audio).digest('hex'),approved:false};
    await mkdir(dirname(path),{recursive:true});await writeFile(path,audio);
    await assert.rejects(inspect(root),/Missing audio or metadata/);
    await writeFile(path+'.json',JSON.stringify(meta));
    await assert.rejects(inspect(root),/Unapproved/);
    await writeFile(path+'.json',JSON.stringify({...meta,approved:true}));
    manifest=await inspect(root);assert.equal(manifest.entries.filter(e=>e.available).length,1);
    await writeFile(path+'.json',JSON.stringify({...meta,approved:true,textSha256:'wrong'}));
    await assert.rejects(inspect(root),/Stale or mismatched/);
  }finally{await rm(root,{recursive:true,force:true});}
});

test('native and frontend catalogues match exactly',async()=>{const native=JSON.parse(await readFile(new URL('../src-tauri/src/event_catalog.json',import.meta.url),'utf8'));assert.deepEqual(native,eventCatalog);});
