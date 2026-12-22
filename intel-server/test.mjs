import test from 'node:test';
import assert from 'node:assert/strict';
import { Store, createServer } from './server.mjs';

test('authenticated HTTP API: dedup, expiry, shard/system/location isolation, revocation and validation', async t=>{
  const store=new Store(':memory:');
  let now=1000;
  const server=createServer(store,()=>now);
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(async()=>{await new Promise(resolve=>server.close(resolve));store.close();});
  const base='http://127.0.0.1:'+server.address().port;
  const a=store.issue(), b=store.issue(), c=store.issue();
  const scope={shard:'a'.repeat(64),system:'NyxSolarSystem',location:'RR_JP_NyxCastra'};
  const other={...scope,location:'DifferentStation'};
  async function post(route,body,key=a){
    const res=await fetch(base+'/v1/'+route,{method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify(body)});
    return {status:res.status,...await res.json()};
  }
  assert.equal((await fetch(base+'/v1/health')).status,200);
  assert.equal((await post('intel',scope,'bad')).status,401);
  assert.equal((await post('intel',scope)).system.level,'UNKNOWN');
  assert.equal((await post('incidents',{...scope,kind:'missile',player:'not allowed'})).status,400);
  assert.equal((await post('incidents',{...scope,kind:'ship_destroyed'})).status,400);
  assert.equal((await post('incidents',{...scope,kind:'missile'})).accepted,true);
  assert.equal((await post('incidents',{...scope,kind:'missile'})).accepted,false);
  assert.equal((await post('intel',scope)).system.level,'ELEVATED');
  assert.equal((await post('incidents',{...other,kind:'radar_lock'},b)).accepted,true);
  let result=await post('intel',scope);
  assert.equal(result.system.level,'HIGH'); assert.equal(result.system.total,2);
  assert.equal(result.location.level,'ELEVATED');assert.equal(result.location.total,1);
  assert.equal((await post('intel',{...scope,shard:'b'.repeat(64)})).system.level,'UNKNOWN');
  assert.equal((await post('intel',{...scope,system:'StantonSolarSystem'})).system.level,'UNKNOWN');
  assert.equal((await post('incidents',{...scope,kind:'missile'},b)).accepted,true);
  assert.equal((await post('incidents',{...scope,kind:'missile'},c)).accepted,true);
  result=await post('intel',scope);
  assert.equal(result.system.level,'CRITICAL');assert.equal(result.location.level,'CRITICAL');
  assert.equal(result.location.reporters,3);
  assert.equal(store.revoke(c),true);
  assert.equal((await post('intel',scope,c)).status,401);
  assert.equal((await post('intel',scope)).location.reporters,2);
  now+=900;
  assert.equal((await post('intel',scope)).system.level,'UNKNOWN');
  assert.equal(store.db.prepare('SELECT COUNT(*) AS n FROM incidents').get().n,0);
});

test('server uses receipt time and limits per key',()=>{
  const store=new Store(':memory:');
  try {
    const key=store.issue(), digest=store.authenticate(key);
    assert.ok(digest && digest!==key);
    for(let i=0;i<6;i++)assert.equal(store.report(digest,{shard:'a'.repeat(64),system:'System',location:'L'+i,kind:'missile'},100),true);
    assert.equal(store.report(digest,{shard:'a'.repeat(64),system:'System',location:'L7',kind:'missile'},100),false);
  } finally {store.close();}
});
