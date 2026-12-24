import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import http from 'node:http';
import vm from 'node:vm';
import { Store, createServer } from './server.mjs';
import { createAdminServer } from './admin.mjs';

const origin='https://sentinel-admin.example.test';
const password='P'.repeat(43);
const digest=value=>createHash('sha256').update(value).digest('hex');
const config={origin,passwordDigest:digest(password)};
const browserHeaders={Host:new URL(origin).host,Origin:origin,'X-Sentinel-Admin':'1'};
const listen=server=>new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const close=server=>new Promise(resolve=>server.close(resolve));
function request(server,path,body,headers={}){
  return new Promise((resolve,reject)=>{
    const data=body===undefined?undefined:JSON.stringify(body);
    const req=http.request({hostname:'127.0.0.1',port:server.address().port,path,
      method:data===undefined?'GET':'POST',
      headers:{...browserHeaders,...(data===undefined?{}:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(data)}),...headers}},
    res=>{let text='';res.setEncoding('utf8');res.on('data',x=>text+=x);res.on('end',()=>resolve({
      status:res.statusCode,headers:res.headers,text,body:res.headers['content-type']?.startsWith('application/json')?JSON.parse(text):null
    }));});
    req.on('error',reject);req.end(data);
  });
}

test('admin key lifecycle, session/CSRF isolation, public API interoperation and revocation',async t=>{
  const store=new Store(':memory:');
  const admin=createAdminServer(store,config);
  const api=createServer(store);
  await Promise.all([listen(admin),listen(api)]);
  t.after(async()=>{await Promise.all([close(admin),close(api)]);store.close();});
  const get=path=>request(admin,path);
  assert.throws(()=>createAdminServer(store,{origin:'http://example.test',passwordDigest:config.passwordDigest}));
  assert.throws(()=>createAdminServer(store,{origin,passwordDigest:'bad'}));
  assert.equal((await request(admin,'/',undefined,{Host:'sentinel-api.example.test'})).status,403);
  const page=await get('/');
  assert.equal(page.status,200);
  assert.match(page.text,/Reporting keys/);
  assert.equal(page.headers['cache-control'],'no-store');
  assert.match(page.headers['content-security-policy'],/frame-ancestors 'none'/);
  const script=await get('/portal.js');
  assert.equal(script.status,200);
  assert.doesNotThrow(()=>new vm.Script(script.text));
  assert.equal((await get('/portal.css')).status,200);
  assert.equal((await get('/admin/keys')).status,401);
  assert.equal((await request(admin,'/admin/issue',{label:'anonymous'})).status,401);
  assert.equal((await request(api,'/admin/keys')).status,404);
  assert.equal((await request(api,'/admin/login',{password})).status,404);
  assert.equal((await request(admin,'/admin/login',{password},{Origin:'https://evil.example'})).status,403);
  assert.equal((await request(admin,'/admin/login',{password},{'X-Sentinel-Admin':'0'})).status,403);
  assert.equal((await request(admin,'/admin/login',{password:'Z'.repeat(43)})).status,401);
  const login=await request(admin,'/admin/login',{password});
  assert.equal(login.status,200);
  const setCookie=login.headers['set-cookie'][0];
  assert.match(setCookie,/^__Host-sentinel_admin=[A-Za-z0-9_-]{43}; Path=\/; Max-Age=7200; Secure; HttpOnly; SameSite=Strict$/);
  const auth={Cookie:setCookie.split(';')[0]};
  assert.equal((await request(admin,'/admin/issue',{label:'cross site'},{...auth,Origin:'https://evil.example'})).status,403);
  assert.equal((await request(admin,'/admin/issue',{label:'x'.repeat(81)},auth)).status,400);
  assert.equal((await request(admin,'/admin/issue',{label:'bad\nlabel'},auth)).status,400);
  assert.equal((await request(admin,'/admin/issue',{label:'pilot',extra:true},auth)).status,400);
  const issue=await request(admin,'/admin/issue',{label:' <img src=x onerror=alert(1)> '},auth);
  assert.equal(issue.status,201);
  const key=issue.body.key;
  assert.match(key,/^[A-Za-z0-9_-]{43}$/);
  const list=await request(admin,'/admin/keys',undefined,auth);
  assert.equal(list.status,200);
  assert.equal(list.body.total,1);
  assert.equal(list.body.keys[0].id,digest(key));
  assert.equal(list.body.keys[0].label,'<img src=x onerror=alert(1)>');
  assert.equal(typeof list.body.keys[0].created,'number');
  assert.ok(!list.text.includes(key));
  const scope={shard:'a'.repeat(64),system:'SyntheticSystem',location:'SyntheticLocation'};
  assert.equal((await request(api,'/v1/incidents',{...scope,kind:'radar_lock'},{Authorization:'Bearer '+key})).body.accepted,true);
  assert.equal((await request(api,'/v1/intel',scope)).body.system.level,'ELEVATED');
  assert.equal((await request(admin,'/admin/revoke',{id:key},auth)).status,400);
  assert.equal((await request(admin,'/admin/revoke',{id:digest(key)},auth)).status,200);
  assert.equal((await request(admin,'/admin/revoke',{id:digest(key)},auth)).status,404);
  assert.equal((await request(api,'/v1/incidents',{...scope,kind:'missile'},{Authorization:'Bearer '+key})).status,401);
  assert.equal((await request(api,'/v1/intel',scope)).body.system.level,'UNKNOWN');
  assert.equal((await request(admin,'/admin/keys',undefined,auth)).body.total,0);
  assert.equal(store.db.prepare('SELECT COUNT(*) AS n FROM key_metadata').get().n,0);
  const rule={system:'TestSystem',location:'TestGate',level:'HIGH',label:'Test gate'};
  assert.equal((await request(admin,'/admin/risk')).status,401);
  assert.equal((await request(admin,'/admin/risk/save',rule)).status,401);
  assert.equal((await request(admin,'/admin/risk/save',rule,{...auth,Origin:'https://evil.example'})).status,403);
  assert.equal((await request(admin,'/admin/risk/save',{...rule,level:'SAFE'},auth)).status,400);
  assert.equal((await request(admin,'/admin/risk/save',rule,auth)).status,200);
  assert.deepEqual((await request(admin,'/admin/risk',undefined,auth)).body.rules,[rule]);
  const lookup=await request(api,'/v1/intel',{shard:'a'.repeat(64),system:rule.system,location:rule.location});
  assert.equal(lookup.body.location.minimum_level,'HIGH');
  assert.equal(lookup.body.location.level,'UNKNOWN');
  assert.equal((await request(admin,'/admin/risk/remove',{system:rule.system,location:rule.location},auth)).status,200);
  assert.equal((await request(admin,'/admin/risk',undefined,auth)).body.rules.length,0);
  const logout=await request(admin,'/admin/logout',{},auth);
  assert.equal(logout.status,200);
  assert.match(logout.headers['set-cookie'][0],/Max-Age=0/);
  assert.equal((await request(admin,'/admin/keys',undefined,auth)).status,401);
});

test('legacy database migration preserves issued keys and incidents; labels survive reopening',()=>{
  const dir=mkdtempSync(join(tmpdir(),'sentinel-admin-'));const path=join(dir,'intel.sqlite');
  try{
    const old=new DatabaseSync(path);
    old.exec(`CREATE TABLE keys (digest TEXT PRIMARY KEY);
      CREATE TABLE incidents (shard TEXT NOT NULL, system TEXT NOT NULL, location TEXT NOT NULL,
        kind TEXT NOT NULL, reporter TEXT NOT NULL, received INTEGER NOT NULL)`);
    const legacy='L'.repeat(43);old.prepare('INSERT INTO keys VALUES(?)').run(digest(legacy));
    old.prepare('INSERT INTO incidents VALUES(?,?,?,?,?,?)').run('a'.repeat(64),'TestSystem','TestLocation','radar_lock',digest(legacy),123);old.close();
    let store=new Store(path);
    assert.deepEqual({...store.keys().keys[0]},{id:digest(legacy),label:'',created:null});
    assert.equal(store.authenticate(legacy),digest(legacy));
    assert.equal(store.intel({shard:'a'.repeat(64),system:'TestSystem',location:'TestLocation'},123).location.level,'ELEVATED');
    const key=store.issue('Test label',123);
    store.setRule({system:'TestSystem',location:'',level:'HIGH',label:'System test'});
    store.close();
    store=new Store(path);
    const migrated=store.keys();
    assert.equal(migrated.total,2);
    assert.equal(store.intel({shard:'a'.repeat(64),system:'TestSystem',location:'TestLocation'},123).location.minimum_level,'HIGH');
    assert.equal(migrated.keys[0].id,digest(key));
    assert.equal(migrated.keys[0].label,'Test label');
    assert.equal(migrated.keys[0].created,123);
    assert.equal(store.revoke(legacy),true);
    store.close();
  }finally{rmSync(dir,{recursive:true,force:true});}
});

test('login attempts bounded, sessions expire and re-login rotates session',async t=>{
  const store=new Store(':memory:');let now=1000;
  const admin=createAdminServer(store,{...config,clock:()=>now});
  await listen(admin);t.after(async()=>{await close(admin);store.close();});
  for(let i=0;i<10;i++)assert.equal((await request(admin,'/admin/login',{password:'X'.repeat(43)})).status,401);
  assert.equal((await request(admin,'/admin/login',{password})).status,429);
  now+=60;
  const a=await request(admin,'/admin/login',{password});
  const auth={Cookie:a.headers['set-cookie'][0].split(';')[0]};
  const b=await request(admin,'/admin/login',{password},auth);
  const next={Cookie:b.headers['set-cookie'][0].split(';')[0]};
  assert.notEqual(auth.Cookie,next.Cookie);
  assert.equal((await request(admin,'/admin/keys',undefined,auth)).status,401);
  assert.equal((await request(admin,'/admin/keys',undefined,next)).status,200);
  now+=7200;
  assert.equal((await request(admin,'/admin/keys',undefined,next)).status,401);
  assert.equal((await request(admin,'/admin/issue',{label:''},next)).status,401);
});
