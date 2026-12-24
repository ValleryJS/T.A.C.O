import test from 'node:test';
import assert from 'node:assert/strict';
import { Store, createServer } from './server.mjs';

test('public read / authenticated report API: dedup, expiry, shard/system/location isolation, revocation and validation', async t=>{
  const store=new Store(':memory:');
  let now=1000;
  const server=createServer(store,()=>now);
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(async()=>{await new Promise(resolve=>server.close(resolve));store.close();});
  const base='http://127.0.0.1:'+server.address().port;
  const a=store.issue(), b=store.issue(), c=store.issue();
  const scope={shard:'a'.repeat(64),system:'NyxSolarSystem',location:'RR_JP_NyxCastra'};
  const other={...scope,location:'DifferentStation'};
  async function post(route,body,key=route==='incidents'?a:''){
    const headers={'Content-Type':'application/json',...(key?{Authorization:'Bearer '+key}:{})};
    const res=await fetch(base+'/v1/'+route,{method:'POST',headers,body:JSON.stringify(body)});
    return {status:res.status,...await res.json()};
  }
  assert.equal((await fetch(base+'/v1/health')).status,200);
  assert.equal((await post('intel',scope,'bad')).status,200);
  assert.equal((await post('incidents',{...scope,kind:'missile'},'')).status,401);
  assert.equal((await post('incidents',{...scope,kind:'missile'},'bad')).status,401);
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
  assert.equal((await post('intel',scope,c)).status,200);
  assert.equal((await post('incidents',{...scope,kind:'missile'},c)).status,401);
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


test('public lookup budget is bounded and does not block authorized incident reports',async t=>{
  const store=new Store(':memory:');
  let now=1000;
  const server=createServer(store,()=>now,2);
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(async()=>{await new Promise(resolve=>server.close(resolve));store.close();});
  const base='http://127.0.0.1:'+server.address().port;
  const scope={shard:'a'.repeat(64),system:'NyxSolarSystem',location:'RR_JP_NyxCastra'};
  const key=store.issue();
  const post=async(path,body,headers={})=>fetch(base+'/v1/'+path,{method:'POST',
    headers:{'Content-Type':'application/json',...headers},body:JSON.stringify(body)});
  assert.equal((await post('intel',scope)).status,200);
  assert.equal((await post('intel',scope)).status,200);
  assert.equal((await post('intel',scope)).status,429);
  assert.equal((await post('incidents',{...scope,kind:'missile'},{Authorization:'Bearer '+key})).status,200);
  now+=60;
  const result=await post('intel',scope);
  assert.equal(result.status,200);
  assert.equal((await result.json()).location.level,'ELEVATED');
});

test('authenticated system-only coverage expires, moves, and never changes live risk',async t=>{
  const store=new Store(':memory:');let now=1000;
  const server=createServer(store,()=>now);
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(async()=>{await new Promise(resolve=>server.close(resolve));store.close();});
  const base='http://127.0.0.1:'+server.address().port;
  const a=store.issue(),b=store.issue(),scope={shard:'a'.repeat(64),system:'NyxSolarSystem'},other={...scope,system:'StantonSolarSystem'};
  async function post(route,body,key=''){
    const res=await fetch(base+'/v1/'+route,{method:'POST',headers:{'Content-Type':'application/json',...(key?{Authorization:'Bearer '+key}:{})},body:JSON.stringify(body)});
    return {status:res.status,...await res.json()};
  }
  assert.equal((await post('heartbeat',scope)).status,401);
  assert.equal((await post('heartbeat',{...scope,location:'NotAllowed'},a)).status,400);
  assert.equal((await post('heartbeat',scope,a)).accepted,true);
  assert.equal((await post('heartbeat',scope,a)).accepted,false);
  assert.equal((await post('heartbeat',scope,b)).accepted,true);
  let result=await post('intel',{...scope,location:'AnyLocation'});
  assert.equal(result.system.contributors,2);
  assert.equal(result.system.level,'UNKNOWN');
  assert.equal(result.system.total,0);
  assert.equal(result.location.contributors,undefined);
  assert.equal((await post('intel',{...scope,shard:'b'.repeat(64),location:''})).system.contributors,0);
  now+=60;
  assert.equal((await post('heartbeat',other,a)).accepted,true);
  assert.equal((await post('intel',{...scope,location:''})).system.contributors,1);
  assert.equal((await post('intel',{...other,location:''})).system.contributors,1);
  assert.equal(store.revoke(b),true);
  assert.equal((await post('intel',{...scope,location:''})).system.contributors,0);
  now+=150;
  assert.equal((await post('intel',{...other,location:''})).system.contributors,0);
  assert.equal(store.presence.size,0);
});

test('fixed minima are independent of live reports, global across shards, inherited and removable',()=>{
  const store=new Store(':memory:');
  try {
    const scope={shard:'a'.repeat(64),system:'TestSystem',location:'TestGate'};
    assert.equal(store.setRule({system:scope.system,location:'',level:'ELEVATED',label:'System'}),true);
    assert.equal(store.setRule({system:scope.system,location:scope.location,level:'HIGH',label:'Gate'}),true);
    let result=store.intel(scope,1000);
    assert.equal(result.system.minimum_level,'ELEVATED');
    assert.equal(result.location.minimum_level,'HIGH');
    assert.equal(result.location.level,'UNKNOWN');
    assert.equal(result.location.total,0);
    assert.equal(store.intel({...scope,shard:'b'.repeat(64)},1000).location.minimum_level,'HIGH');
    assert.equal(store.intel({...scope,location:'Other'},1000).location.minimum_level,'ELEVATED');
    assert.equal(store.intel({...scope,system:'Other'},1000).location.minimum_level,'UNKNOWN');
    for(let i=0;i<3;i++){const key=store.issue();store.report(store.authenticate(key),{...scope,kind:'missile'},1000);}
    result=store.intel(scope,1000);
    assert.equal(result.location.level,'CRITICAL');
    assert.equal(result.location.minimum_level,'HIGH');
    assert.equal(store.rules().length,2);
    assert.equal(store.removeRule(scope.system,scope.location),true);
    assert.equal(store.intel(scope,1900).location.minimum_level,'ELEVATED');
    assert.equal(store.intel(scope,1900).location.level,'UNKNOWN');
    assert.equal(store.removeRule(scope.system,''),true);
    assert.equal(store.intel(scope,1900).location.minimum_level,'UNKNOWN');
  }finally{store.close();}
});

test('manual incident reporting is authenticated, separately counted, expires and cannot create inferred missile evidence',async t=>{
  const store=new Store(':memory:');let now=1000;
  const server=createServer(store,()=>now);
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(async()=>{await new Promise(resolve=>server.close(resolve));store.close();});
  const base='http://127.0.0.1:'+server.address().port;
  const a=store.issue(),b=store.issue(),q={shard:'a'.repeat(64),system:'NyxSolarSystem',location:'ExamplePlanet'};
  async function post(route,body,key=''){
    const r=await fetch(base+'/v1/'+route,{method:'POST',headers:{'Content-Type':'application/json',...(key?{Authorization:'Bearer '+key}:{})},body:JSON.stringify(body)});
    return {status:r.status,...await r.json()};
  }
  assert.equal((await post('manual-incidents',{...q,kind:'piracy'})).status,401);
  assert.equal((await post('manual-incidents',{...q,kind:'piracy',player:'notallowed'},a)).status,400);
  assert.equal((await post('incidents',{...q,kind:'piracy'},a)).status,400);
  assert.equal((await post('manual-incidents',{...q,kind:'piracy'},a)).accepted,true);
  assert.equal((await post('manual-incidents',{...q,kind:'piracy'},a)).accepted,false);
  assert.equal((await post('manual-incidents',{...q,kind:'gate_camping'},b)).accepted,true);
  let result=await post('intel',q);
  assert.equal(result.location.level,'UNKNOWN');assert.equal(result.location.total,0);
  assert.equal(result.location.manual_level,'HIGH');assert.equal(result.location.manual_total,2);
  assert.equal(result.location.manual_reporters,2);
  assert.equal((await post('intel',{...q,location:'Other'})).location.manual_total,0);
  now+=900;
  assert.equal((await post('intel',q)).system.manual_total,0);
});
