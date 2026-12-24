/** REDLINE SENTINEL Intel Network pilot API.
 * Single-process SQLite service; public aggregate read, issued-key writes.
 * Bind only loopback, use an HTTPS reverse proxy/Tunnel, never log bodies or keys.
 */
import http from 'node:http';
import { createHash, randomBytes } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { pathToFileURL } from 'node:url';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';

const TTL = 900;
const PRESENCE_TTL = 150;
const MIN_LEVELS = ['UNKNOWN','LOW','ELEVATED','HIGH','CRITICAL'];
const maxLevel=(a,b)=>MIN_LEVELS[Math.max(MIN_LEVELS.indexOf(a),MIN_LEVELS.indexOf(b))];
const ID = /^[A-Za-z0-9_.:-]{1,160}$/;
const SHARD = /^[a-f0-9]{64}$/;
const KEY = /^[A-Za-z0-9_-]{43}$/;
const KINDS = ['radar_lock', 'missile'];
const MANUAL_KINDS = ['radar_lock','missile','hostile_activity','gate_camping','piracy'];
const hash = value => createHash('sha256').update(value).digest('hex');
const nowSeconds = () => Math.floor(Date.now()/1000);
const unknown = () => ({level:'UNKNOWN',total:0,reporters:0,radar_locks:0,missiles:0,last_age_seconds:null});

export function summarize(rows, now) {
  if (!rows.length) return unknown();
  const sources = new Set(rows.map(r=>r.reporter));
  const missileSources = new Set(rows.filter(r=>r.kind==='missile').map(r=>r.reporter));
  const missiles = rows.filter(r=>r.kind==='missile').length;
  // No coverage signal: never assert safe/low. A source is a separately issued
  // credential, not proven independent players. High/critical require corroboration.
  const level = missileSources.size >= 3 ? 'CRITICAL'
              : sources.size >= 2 && (missiles>0 || rows.length>=3) ? 'HIGH' : 'ELEVATED';
  return {level,total:rows.length,reporters:sources.size,radar_locks:rows.length-missiles,missiles,
    last_age_seconds:Math.max(0,now-Math.max(...rows.map(r=>r.received)))};
}

function mixedSummary(rows,now) {
  const automated=rows.filter(r=>KINDS.includes(r.kind));
  const manual=rows.filter(r=>r.kind.startsWith('manual_')&&MANUAL_KINDS.includes(r.kind.slice(7)));
  const sources=new Set(manual.map(r=>r.reporter));
  // Self-reported observations are not confirmed attacks. Even multiple
  // manual reports never establish CRITICAL on their own.
  return {...summarize(automated,now),manual_total:manual.length,manual_reporters:sources.size,
    manual_level:sources.size>=2?'HIGH':sources.size?'ELEVATED':'UNKNOWN',
    manual_last_age_seconds:manual.length?Math.max(0,now-Math.max(...manual.map(r=>r.received))):null};
}

export class Store {
  constructor(file) {
    if (file!==':memory:') mkdirSync(dirname(resolve(file)), {recursive:true,mode:0o700});
    this.db = new DatabaseSync(file);
    this.db.exec(`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=3000;
      CREATE TABLE IF NOT EXISTS keys (digest TEXT PRIMARY KEY);
      CREATE TABLE IF NOT EXISTS key_metadata (
        digest TEXT PRIMARY KEY, label TEXT NOT NULL, created INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS risk_minima (
        system TEXT NOT NULL, location TEXT NOT NULL, level TEXT NOT NULL, label TEXT NOT NULL,
        PRIMARY KEY(system,location)
      );
      CREATE TABLE IF NOT EXISTS incidents (
        shard TEXT NOT NULL, system TEXT NOT NULL, location TEXT NOT NULL,
        kind TEXT NOT NULL, reporter TEXT NOT NULL, received INTEGER NOT NULL
      );
      CREATE INDEX IF NOT EXISTS scope_idx ON incidents(shard,system,received);
      CREATE INDEX IF NOT EXISTS expiry_idx ON incidents(received);
      CREATE INDEX IF NOT EXISTS reporter_idx ON incidents(reporter,received);`);
    // Current system presence only, never persisted or retained as a trail.
    this.presence=new Map();
    this.getMinimum=this.db.prepare('SELECT level FROM risk_minima WHERE system=? AND location=?');
    this.listMinima=this.db.prepare('SELECT system,location,level,label FROM risk_minima ORDER BY system,location LIMIT 1000');
    this.countMinima=this.db.prepare('SELECT COUNT(*) AS n FROM risk_minima');
    this.putMinimum=this.db.prepare('INSERT INTO risk_minima VALUES(?,?,?,?) ON CONFLICT(system,location) DO UPDATE SET level=excluded.level,label=excluded.label');
    this.deleteMinimum=this.db.prepare('DELETE FROM risk_minima WHERE system=? AND location=?');
    this.getKey=this.db.prepare('SELECT digest FROM keys WHERE digest=?');
    this.insertKey=this.db.prepare('INSERT INTO keys(digest) VALUES(?)');
    this.insertMetadata=this.db.prepare('INSERT OR REPLACE INTO key_metadata(digest,label,created) VALUES(?,?,?)');
    this.deleteMetadata=this.db.prepare('DELETE FROM key_metadata WHERE digest=?');
    this.keyCount=this.db.prepare('SELECT COUNT(*) AS n FROM keys');
    this.listKeys=this.db.prepare(`SELECT k.digest AS id, COALESCE(m.label,'') AS label, m.created
      FROM keys k LEFT JOIN key_metadata m ON k.digest=m.digest
      ORDER BY m.created DESC,k.digest LIMIT 1000`);
    this.deleteKey=this.db.prepare('DELETE FROM keys WHERE digest=?');
    this.deleteReporter=this.db.prepare('DELETE FROM incidents WHERE reporter=?');
    this.pruneStmt=this.db.prepare('DELETE FROM incidents WHERE received<=?');
    this.recent=this.db.prepare('SELECT kind,reporter,received,location FROM incidents WHERE shard=? AND system=? AND received>? ORDER BY received DESC LIMIT 10000');
    this.duplicate=this.db.prepare('SELECT 1 FROM incidents WHERE reporter=? AND shard=? AND system=? AND location=? AND kind=? AND received>? LIMIT 1');
    this.quota=this.db.prepare('SELECT COUNT(*) AS n FROM incidents WHERE reporter=? AND received>?');
    this.insert=this.db.prepare('INSERT INTO incidents VALUES(?,?,?,?,?,?)');
  }
  issue(label='',created=nowSeconds()) {
    const key=randomBytes(32).toString('base64url');
    const digest=hash(key);
    this.db.exec('BEGIN IMMEDIATE');
    try {
      this.insertKey.run(digest);
      this.insertMetadata.run(digest,label,created);
      this.db.exec('COMMIT');
      return key;
    } catch (e) { this.db.exec('ROLLBACK');throw e; }
  }
  keys() { return {total:this.keyCount.get().n,keys:this.listKeys.all()}; }
  revoke(token) { return this.revokeDigest(hash(token)); }
  revokeDigest(digest) {
    if (!SHARD.test(digest)) return false;
    this.db.exec('BEGIN IMMEDIATE');
    try {
      const result=this.deleteKey.run(digest);
      this.deleteReporter.run(digest);
      this.deleteMetadata.run(digest);
      this.db.exec('COMMIT');
      this.presence.delete(digest);
      return result.changes===1;
    } catch (e) { this.db.exec('ROLLBACK');throw e; }
  }
  authenticate(token) {
    if (!KEY.test(token)) return null;
    const digest=hash(token);
    return this.getKey.get(digest) ? digest : null;
  }
  prune(now) {
    this.pruneStmt.run(now-TTL);
    for(const [key,p] of this.presence)if(now-p.received>=PRESENCE_TTL||now<p.received)this.presence.delete(key);
  }
  heartbeat(reporter,body,now) {
    this.prune(now);
    const previous=this.presence.get(reporter);
    if(previous&&now-previous.received<30)return false;
    if(!previous&&this.presence.size>=1000)return false;
    this.presence.set(reporter,{shard:body.shard,system:body.system,received:now});
    return true;
  }
  contributors(body) {
    let count=0;
    for(const [key,p] of this.presence) {
      if(p.shard!==body.shard||p.system!==body.system)continue;
      if(this.getKey.get(key))count++;
      else this.presence.delete(key);
    }
    return count;
  }
  rules() {return this.listMinima.all();}
  setRule(body) {
    if(!this.getMinimum.get(body.system,body.location)&&this.countMinima.get().n>=1000)return false;
    this.putMinimum.run(body.system,body.location,body.level,body.label);
    return true;
  }
  removeRule(system,location){return this.deleteMinimum.run(system,location).changes===1;}
  report(reporter,body,now) {
    this.prune(now);
    if (this.duplicate.get(reporter,body.shard,body.system,body.location,body.kind,now-90)) return false;
    // Durable limit; restart does not reset reporting quota.
    if (this.quota.get(reporter,now-60).n>=6 || this.quota.get(reporter,now-TTL).n>=40) return false;
    this.insert.run(body.shard,body.system,body.location,body.kind,reporter,now);
    return true;
  }
  intel(body,now) {
    this.prune(now);
    const all=this.recent.all(body.shard,body.system,now-TTL);
    const minimum=this.getMinimum.get(body.system,'')?.level||'UNKNOWN';
    const localMinimum=body.location?maxLevel(minimum,this.getMinimum.get(body.system,body.location)?.level||'UNKNOWN'):'UNKNOWN';
    // Keep the existing live level/count semantics so older clients can read
    // v1. New clients display the maximum of live evidence and fixed minimum.
    return {version:1,
      system:{...mixedSummary(all,now),minimum_level:minimum,contributors:this.contributors(body)},
      location:{...(mixedSummary(body.location?all.filter(x=>x.location===body.location):[],now)),minimum_level:localMinimum}};

  }
  close() {this.db.close();}
}

function valid(body, route) {
  if (!body || typeof body!=='object' || Array.isArray(body)) return false;
  const manual=route==='/v1/manual-incidents',report=route==='/v1/incidents'||manual,heartbeat=route==='/v1/heartbeat';
  const exact=report?['shard','system','location','kind']:heartbeat?['shard','system']:['shard','system','location'];
  if (Object.keys(body).length!==exact.length || !exact.every(k=>Object.hasOwn(body,k))) return false;
  return typeof body.shard==='string' && SHARD.test(body.shard) &&
    typeof body.system==='string' && ID.test(body.system) &&
    (heartbeat || (typeof body.location==='string' && (body.location==='' || ID.test(body.location)))) &&
    (!report || (manual?MANUAL_KINDS:KINDS).includes(body.kind));
}

function reply(res, status, body) {
  res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});
  res.end(JSON.stringify(body));
}

async function bodyOf(req) {
  if (!/^application\/json(?:;|$)/i.test(req.headers['content-type']||'')) throw new Error('content type');
  if (Number(req.headers['content-length']||0)>2048) throw new Error('size');
  let size=0, chunks=[];
  for await (const chunk of req) {
    size+=chunk.length;
    if (size>2048) throw new Error('size');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

export function createServer(store, clock=nowSeconds, publicReadsPerMinute=600) {
  if (!Number.isInteger(publicReadsPerMinute) || publicReadsPerMinute<1 || publicReadsPerMinute>100000)
    throw new Error('Invalid public read limit');
  const limits=new Map();
  // A bounded service-wide budget prevents anonymous lookups from growing an
  // untrusted IP map behind a tunnel. Never trust arbitrary forwarded IP headers.
  // Configure per-client limits at the HTTPS edge as well.
  let readWindow=0, readCount=0;
  const server=http.createServer(async (req,res)=>{
    const now=clock();
    if (req.method==='GET' && req.url==='/v1/health') return reply(res,200,{version:1,status:'ok'});
    if (req.method!=='POST' || !['/v1/intel','/v1/incidents','/v1/manual-incidents','/v1/heartbeat'].includes(req.url)) return reply(res,404,{error:'not_found'});
    const manual=req.url==='/v1/manual-incidents',report=req.url==='/v1/incidents'||manual, heartbeat=req.url==='/v1/heartbeat', authenticated=report||heartbeat;
    let token='', reporter=null;
    if (authenticated) {
      token=/^Bearer ([A-Za-z0-9_-]{43})$/.exec(req.headers.authorization||'')?.[1]||'';
      try{reporter=store.authenticate(token);}catch{return reply(res,503,{error:'temporarily_unavailable'});}
      if (!reporter) return reply(res,401,{error:'unauthorized'});
      for (const [k,v] of limits) if (now-v.start>=60) limits.delete(k);
      let limit=limits.get(reporter);
      if (!limit) {limit={start:now,count:0};limits.set(reporter,limit);}
      if (++limit.count>45) return reply(res,429,{error:'rate_limited'});
    } else {
      // Public lookup ignores Authorization completely. Legacy authenticated
      // readers also work, but only aggregate counts are returned.
      if (now<readWindow || now-readWindow>=60) {readWindow=now;readCount=0;}
      if (++readCount>publicReadsPerMinute) return reply(res,429,{error:'rate_limited'});
    }
    let body;
    try{body=await bodyOf(req);}catch{return reply(res,400,{error:'invalid_body'});}
    if (!valid(body,req.url)) return reply(res,400,{error:'invalid_fields'});
    try {
      if (authenticated && !store.authenticate(token)) return reply(res,401,{error:'unauthorized'});
      return reply(res,200,report?{accepted:store.report(reporter,manual?{...body,kind:'manual_'+body.kind}:body,now)}:heartbeat?{accepted:store.heartbeat(reporter,body,now)}:store.intel(body,now));
    } catch {
      return reply(res,503,{error:'temporarily_unavailable'});
    }
  });
  server.requestTimeout=10000;
  server.headersTimeout=5000;
  server.maxHeadersCount=32;
  server.maxConnections=256;
  const timer=setInterval(()=>{try{store.prune(clock());}catch{}},60000);
  timer.unref();
  server.on('close',()=>clearInterval(timer));
  return server;
}

if (process.argv[1] && import.meta.url===pathToFileURL(resolve(process.argv[1])).href) {
  // Files created by this service are private by default, including WAL/SHM.
  process.umask(0o077);
  const store=new Store(process.env.SENTINEL_DB||'./state/intel.sqlite');
  if(process.argv[2]==='issue-key') {
    console.log(store.issue());store.close();
  } else if (process.argv[2]==='revoke-key') {
    // Read via stdin rather than exposing tokens as process arguments.
    let token='';for await(const chunk of process.stdin) token+=chunk;
    token=token.trim();
    if(!KEY.test(token)) {console.error('Expected access key on stdin');process.exitCode=1;}
    else if(!store.revoke(token)) {console.error('Key not found');process.exitCode=1;}
    else console.log('Revoked');
    store.close();
  } else {
    const port=Number(process.env.PORT||8787);
    if(!Number.isInteger(port)||port<1||port>65535) throw new Error('Invalid PORT');
    const server=createServer(store,nowSeconds,Number(process.env.INTEL_READS_PER_MINUTE||600));
    const listeners=[server];
    // Optional admin listener is never exposed by the public API socket.
    const {SENTINEL_ADMIN_ORIGIN:origin,SENTINEL_ADMIN_PASSWORD_SHA256:passwordDigest,SENTINEL_ADMIN_PORT:adminPort}=process.env;
    if (origin || passwordDigest || adminPort) {
      const adminNumber=Number(adminPort||8788);
      if (!Number.isInteger(adminNumber) || adminNumber<1 || adminNumber>65535 || adminNumber===port)
        throw new Error('Invalid admin port');
      const {createAdminServer}=await import('./admin.mjs');
      const admin=createAdminServer(store,{origin,passwordDigest});
      listeners.push(admin);
      admin.listen(adminNumber,'127.0.0.1',()=>console.log('SENTINEL admin portal listening on loopback'));
    }
    server.listen(port,'127.0.0.1',()=>console.log('SENTINEL Intel API listening on loopback'));
    let stopping=false;
    const stop=async()=>{
      if(stopping)return;
      stopping=true;
      await Promise.all(listeners.map(listener=>new Promise(resolve=>listener.close(resolve))));
      store.close();process.exit(0);
    };
    process.on('SIGINT',stop);process.on('SIGTERM',stop);
  }
}
