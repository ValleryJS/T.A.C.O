/** Optional separately bound operator portal. No public enrollment or third-party assets. */
import http from 'node:http';
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';

const TOKEN=/^[A-Za-z0-9_-]{43}$/;
const HEX=/^[a-f0-9]{64}$/;
const RECORD=/^[A-Za-z0-9_.:-]{1,160}$/;
const RISK_LEVELS=['LOW','ELEVATED','HIGH','CRITICAL'];
const hash=value=>createHash('sha256').update(value).digest('hex');
const newToken=()=>randomBytes(32).toString('base64url');
const seconds=()=>Math.floor(Date.now()/1000);
const COOKIE='__Host-sentinel_admin';
const SESSION_TTL=7200;
const MAX_SESSIONS=32;
const MAX_KEYS=1000;

const HTML=`<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SENTINEL | Intel administration</title><link rel="stylesheet" href="/portal.css"><script defer src="/portal.js"></script></head>
<body><header><div class="brand"><span class="mark" aria-hidden="true">R</span><div><strong>REDLINE SENTINEL</strong><small>Intel administration</small></div></div><button id="logout" class="quiet" hidden>Sign out</button></header>
<main><section id="login"><h1>Administrator sign-in</h1><p>Manage reporting credentials for the Intel Network.</p>
<form id="login-form"><label for="password">Administrator password</label><input id="password" type="password" autocomplete="current-password" maxlength="43" required>
<button type="submit">Sign in</button></form></section>
<section id="dashboard" hidden><div class="heading"><div><h1>Reporting keys</h1><p>Manage credentials and fixed risk minima. Risk retrieval is public.</p></div><span id="count" class="count"></span></div>
<section class="issue"><h2>Issue reporting key</h2><form id="issue-form"><div><label for="label">Pilot label (optional)</label><input id="label" maxlength="80" placeholder="e.g. Pilot 01" autocomplete="off"></div><button type="submit">Generate key</button></form>
<div id="new-key" class="new-key" hidden><strong>Key generated</strong><p>Copy and share this key privately. It cannot be retrieved again.</p><div class="key-row"><input id="secret" readonly aria-label="Generated reporting key" autocomplete="off" spellcheck="false"><button id="copy" type="button">Copy</button><button id="dismiss" class="quiet" type="button">Dismiss</button></div></div>
</section>
<section class="inventory"><div class="inventory-head"><h2>Active credentials</h2><button id="refresh" class="quiet">Refresh</button></div><div class="table-wrap"><table><thead><tr><th>Label</th><th>Fingerprint</th><th>Issued</th><th>Action</th></tr></thead><tbody id="keys"></tbody></table></div><p id="empty" hidden>No reporting keys issued yet.</p><p id="truncated" hidden>Showing the first 1,000 credentials. Revoke unused keys to issue more.</p></section>
<section class="inventory" id="risk-rules"><div class="inventory-head"><h2>Fixed risk minima</h2><button id="risk-refresh" class="quiet">Refresh</button></div>
<p class="rule-help">Applies on every shard. Live incident risk can raise, never lower, the specified minimum. Use exact CIG record IDs; leave location blank to apply to the entire system.</p>
<form id="risk-form"><div><label for="rule-system">System record ID</label><input id="rule-system" required maxlength="160" placeholder="StantonSolarSystem" autocomplete="off"></div>
<div><label for="rule-location">Location record ID (optional)</label><input id="rule-location" maxlength="160" placeholder="Whole system if blank" autocomplete="off"></div>
<div><label for="rule-label">Area label (optional)</label><input id="rule-label" maxlength="80" autocomplete="off"></div>
<div><label for="rule-level">Minimum risk</label><select id="rule-level"><option>LOW</option><option>ELEVATED</option><option selected>HIGH</option><option>CRITICAL</option></select></div>
<button type="submit">Save minimum</button></form>
<div class="table-wrap"><table class="rules-table"><thead><tr><th>Area</th><th>System ID</th><th>Location ID</th><th>Minimum</th><th>Action</th></tr></thead><tbody id="rules"></tbody></table></div><p id="rules-empty" hidden>No fixed risk minima configured.</p></section>
</section><p id="status" role="status" aria-live="polite"></p></main></body></html>`;

const CSS=`:root{color-scheme:dark;--bg:#111316;--panel:#1a1d21;--line:#34383e;--text:#f2f3f5;--muted:#a9afb8;--accent:#d84642;--accent-hover:#ee5d56}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}header{height:76px;display:flex;align-items:center;justify-content:space-between;padding:0 max(24px,calc((100vw - 1060px)/2));border-bottom:1px solid var(--line);background:#14171a}.brand{display:flex;align-items:center;gap:12px}.mark{display:grid;place-items:center;width:34px;height:34px;color:#fff;background:var(--accent);font-weight:850;font-style:italic;font-size:23px}.brand strong{font-size:13px;letter-spacing:.085em}.brand small{display:block;color:var(--muted);font-size:12px;margin-top:1px}main{max-width:1060px;margin:0 auto;padding:42px 24px}h1{font-size:29px;letter-spacing:-.03em;line-height:1.2;margin:0 0 8px}h2{font-size:16px;margin:0 0 18px;font-weight:650}p{color:var(--muted);margin:0 0 20px}.heading{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:12px}.count{font-size:13px;color:var(--muted);white-space:nowrap;margin-top:6px}#login{max-width:420px;margin:38px auto;background:var(--panel);border:1px solid var(--line);padding:30px}#login h1{font-size:25px}label{display:block;font-size:13px;color:var(--muted);margin-bottom:7px}input{width:100%;height:43px;min-width:0;background:#111316;border:1px solid #444a52;color:var(--text);padding:0 12px;border-radius:4px;font:inherit}input:focus,button:focus-visible{outline:2px solid #ee6960;outline-offset:2px}button{border:1px solid transparent;border-radius:4px;min-height:42px;padding:0 16px;font:600 14px system-ui;background:var(--accent);color:white;cursor:pointer;white-space:nowrap}button:hover{background:var(--accent-hover)}button:disabled{opacity:.5;cursor:wait}.quiet{background:transparent;border-color:var(--line);color:var(--text)}.quiet:hover{background:#292d33}.revoke{background:transparent;border-color:#603836;color:#f28a85;min-height:34px}.revoke:hover{background:#402322}#login-form button{margin-top:20px;width:100%}.issue,.inventory{background:var(--panel);border:1px solid var(--line);padding:24px;margin-top:18px}.issue form{display:flex;align-items:end;gap:12px}.issue form>div{flex:1;max-width:520px}.new-key{margin-top:22px;padding:18px;border:1px solid #5b7870;background:#192825}.new-key p{margin:4px 0 12px;color:#c0cfc8;font-size:13px}.key-row{display:flex;gap:8px}.key-row input{font-family:ui-monospace,Consolas,monospace;font-size:13px}.inventory-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}.inventory-head h2{margin:0}.inventory-head button{min-height:34px}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;text-align:left}th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);font-weight:600;white-space:nowrap}td,th{padding:12px 10px;border-bottom:1px solid var(--line)}td:first-child,th:first-child{padding-left:0}td:last-child,th:last-child{text-align:right;padding-right:0}td{overflow-wrap:anywhere;max-width:280px;font-size:14px}td:nth-child(2){font-family:ui-monospace,Consolas,monospace;color:var(--muted);white-space:nowrap}td:nth-child(3){white-space:nowrap;color:var(--muted)}#empty,#truncated{margin:18px 0 0}#status{margin-top:16px;min-height:24px}#status.error{color:#ff938e}#risk-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:18px 0 24px}#risk-form button{justify-self:start;grid-column:1/-1}select{width:100%;height:43px;background:#111316;border:1px solid #444a52;color:var(--text);padding:0 12px;border-radius:4px;font:inherit}.rule-help{font-size:13px;margin:0}#rules-empty{margin:18px 0 0}.rules-table td{white-space:normal;overflow-wrap:anywhere}.rules-table td:nth-child(2),.rules-table td:nth-child(3){font-family:ui-monospace,Consolas,monospace;font-size:12px;white-space:normal}[hidden]{display:none!important}@media(max-width:620px){main{padding:24px 16px}header{padding:0 16px}.heading{flex-direction:column;gap:0}.issue,.inventory{padding:18px}.issue form,.key-row{flex-wrap:wrap}.issue form>div,.key-row input{flex-basis:100%}#login{margin:12px auto;padding:22px}table{min-width:530px}#risk-form{grid-template-columns:1fr}}`;

const JS=`'use strict';
const byId=id=>document.getElementById(id);
const show=(id,on)=>{byId(id).hidden=!on;};
const status=(message,error=false)=>{byId('status').textContent=message;byId('status').classList.toggle('error',error);};
function clearKey(){byId('secret').value='';show('new-key',false);}
function loggedIn(on){show('login',!on);show('dashboard',on);show('logout',on);if(!on){clearKey();byId('keys').replaceChildren();byId('rules').replaceChildren();byId('count').textContent='';}}
async function api(path,body){
 const res=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
   ...(body===undefined?{}:{headers:{'Content-Type':'application/json','X-Sentinel-Admin':'1'},body:JSON.stringify(body)})});
 if(res.status===401){loggedIn(false);throw new Error(path==='/admin/login'?'Incorrect administrator password.':'Sign in to continue.');}
 if(res.status===429)throw new Error('Too many requests. Wait a minute and try again.');
 if(res.status===409)throw new Error('Entry limit reached. Remove an unused entry first.');
 if(res.status===400)throw new Error('Invalid input. Check record IDs and field lengths.');
 if(!res.ok)throw new Error('Request failed ('+res.status+'). Please refresh.');
 return res.json();
}
function cell(row,value){const td=row.insertCell();td.textContent=value;return td;}
let busy=false;
function setBusy(on){busy=on;for(const btn of document.querySelectorAll('button:not(#copy):not(#dismiss)'))btn.disabled=on;}
async function act(fn){if(busy)return;setBusy(true);try{await fn();}catch(e){status(e.message,true);}finally{setBusy(false);}}
async function refresh(){
 const data=await api('/admin/keys');loggedIn(true);
 byId('count').textContent=data.total+' active '+(data.total===1?'key':'keys');
 const list=byId('keys');list.replaceChildren();
 show('empty',data.total===0);show('truncated',data.total>data.keys.length);
 for(const key of data.keys){
  const row=list.insertRow();cell(row,key.label||'Unlabelled');cell(row,key.id.slice(0,12));
  cell(row,key.created===null?'Legacy / unknown':new Date(key.created*1000).toLocaleString());
  const btn=document.createElement('button');btn.className='revoke';btn.textContent='Revoke';
  btn.addEventListener('click',()=>act(async()=>{
   if(!window.confirm('Revoke '+(key.label||key.id.slice(0,12))+'? Its recent reports will also be removed.'))return;
   await api('/admin/revoke',{id:key.id});clearKey();await refresh();status('Reporting key revoked.');
  }));row.insertCell().append(btn);
 }
 await refreshRules();
}
async function refreshRules(){
 const data=await api('/admin/risk'),list=byId('rules');list.replaceChildren();show('rules-empty',data.rules.length===0);
 for(const rule of data.rules){
  const row=list.insertRow();cell(row,rule.label||'Unlabelled');cell(row,rule.system);cell(row,rule.location||'Entire system');cell(row,rule.level);
  const actions=row.insertCell(),edit=document.createElement('button'),remove=document.createElement('button');
  edit.className='quiet';edit.textContent='Edit';edit.addEventListener('click',()=>{
   byId('rule-system').value=rule.system;byId('rule-location').value=rule.location;byId('rule-label').value=rule.label;byId('rule-level').value=rule.level;
   byId('rule-system').focus();
  });actions.append(edit,document.createTextNode(' '));
  remove.className='revoke';remove.textContent='Remove';remove.addEventListener('click',()=>act(async()=>{
   if(!window.confirm('Remove this fixed risk minimum?'))return;
   await api('/admin/risk/remove',{system:rule.system,location:rule.location});await refreshRules();status('Risk minimum removed.');
  }));actions.append(remove);
 }
}
byId('risk-form').addEventListener('submit',e=>{e.preventDefault();act(async()=>{
 const rule={system:byId('rule-system').value.trim(),location:byId('rule-location').value.trim(),label:byId('rule-label').value.trim(),level:byId('rule-level').value};
 await api('/admin/risk/save',rule);byId('risk-form').reset();await refreshRules();status('Risk minimum saved.');
});});
byId('risk-refresh').addEventListener('click',()=>act(async()=>{await refreshRules();status('Risk minima refreshed.');}));
byId('login-form').addEventListener('submit',e=>{e.preventDefault();act(async()=>{
 const password=byId('password').value;byId('password').value='';
 await api('/admin/login',{password});await refresh();status('');
});});
byId('issue-form').addEventListener('submit',e=>{e.preventDefault();act(async()=>{
 clearKey();const result=await api('/admin/issue',{label:byId('label').value.trim()});byId('label').value='';
 byId('secret').value=result.key;show('new-key',true);status('Reporting key issued. Copy it before leaving this page.');await refresh();
});});
byId('copy').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(byId('secret').value);status('Key copied. Share it privately.');}catch{byId('secret').select();status('Clipboard unavailable. Press Ctrl+C to copy.');}});
byId('dismiss').addEventListener('click',clearKey);
byId('refresh').addEventListener('click',()=>act(async()=>{await refresh();status('Key list refreshed.');}));
byId('logout').addEventListener('click',()=>act(async()=>{clearKey();await api('/admin/logout',{});loggedIn(false);status('Signed out.');}));
window.addEventListener('pagehide',clearKey);
window.addEventListener('pageshow',e=>{if(e.persisted)act(refresh);});
act(async()=>{try{await refresh();}catch(e){if(!byId('login').hidden&&e.message==='Sign in to continue.')return;throw e;}});
`;

function reply(res,status,body,type='application/json',headers={}) {
  res.writeHead(status,{
    'Content-Type':type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
    'X-Frame-Options':'DENY','Referrer-Policy':'no-referrer',
    'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
    ...headers
  });
  res.end(type==='application/json'?JSON.stringify(body):body);
}

async function bodyOf(req){
  if (!/^application\/json(?:;|$)/i.test(req.headers['content-type']||'') ||
      Number(req.headers['content-length']||0)>2048) throw new Error('invalid body');
  let size=0;const chunks=[];
  for await(const chunk of req){size+=chunk.length;if(size>2048)throw new Error('invalid body');chunks.push(chunk);}
  const body=JSON.parse(Buffer.concat(chunks).toString('utf8'));
  if(!body||typeof body!=='object'||Array.isArray(body))throw new Error('invalid body');
  return body;
}
const exact=(body,...fields)=>Object.keys(body).length===fields.length&&fields.every(f=>Object.hasOwn(body,f));
const cookie=(token,age)=>`${COOKIE}=${token}; Path=/; Max-Age=${age}; Secure; HttpOnly; SameSite=Strict`;
function readSession(req){
  const values=(req.headers.cookie||'').split(';').map(x=>x.trim()).filter(x=>x.startsWith(COOKIE+'='));
  if(values.length!==1)return null;
  const token=values[0].slice(COOKIE.length+1);
  return TOKEN.test(token)?hash(token):null;
}

export function createAdminServer(store,{origin,passwordDigest,clock=seconds}={}){
  let parsed;
  try{parsed=new URL(origin);}catch{throw new Error('Admin requires explicit HTTPS origin');}
  if(parsed.protocol!=='https:'||parsed.origin!==origin||typeof passwordDigest!=='string'||!HEX.test(passwordDigest))
    throw new Error('Admin requires a canonical HTTPS origin and generated password digest');
  const expected=Buffer.from(passwordDigest,'hex');
  const sessions=new Map();
  let loginStart=0,loginCount=0;
  const server=http.createServer(async(req,res)=>{
    const send=(code,body,headers)=>reply(res,code,body,'application/json',headers);
    if(req.headers.host?.toLowerCase()!==parsed.host.toLowerCase())return send(403,{error:'invalid_host'});
    if(req.method==='GET'){
      if(req.url==='/')return reply(res,200,HTML,'text/html; charset=utf-8');
      if(req.url==='/portal.css')return reply(res,200,CSS,'text/css; charset=utf-8');
      if(req.url==='/portal.js')return reply(res,200,JS,'text/javascript; charset=utf-8');
    }
    const now=clock();
    for(const [id,session] of sessions)if(session.expires<=now)sessions.delete(id);
    const sid=readSession(req),session=sessions.get(sid);
    if(req.method==='POST'){
      // Exact trusted origin and custom header; never trust forwarded host or CORS.
      if(req.headers.origin!==origin||req.headers['x-sentinel-admin']!=='1')return send(403,{error:'invalid_origin'});
      if(req.url==='/admin/login'){
        if(now<loginStart||now-loginStart>=60){loginStart=now;loginCount=0;}
        if(++loginCount>10)return send(429,{error:'rate_limited'});
        let body;try{body=await bodyOf(req);}catch{return send(400,{error:'invalid_body'});}
        if(!exact(body,'password')||typeof body.password!=='string'||!TOKEN.test(body.password)||
            !timingSafeEqual(expected,Buffer.from(hash(body.password),'hex')))return send(401,{error:'unauthorized'});
        if(sid)sessions.delete(sid);
        while(sessions.size>=MAX_SESSIONS)sessions.delete(sessions.keys().next().value);
        const token=newToken();sessions.set(hash(token),{expires:now+SESSION_TTL,window:now,count:0});
        return send(200,{ok:true},{'Set-Cookie':cookie(token,SESSION_TTL)});
      }
    }
    if(!session)return send(401,{error:'unauthorized'});
    if(now<session.window||now-session.window>=60){session.window=now;session.count=0;}
    if(++session.count>120)return send(429,{error:'rate_limited'});
    try{
      if(req.method==='GET'&&req.url==='/admin/keys')return send(200,store.keys());
      if(req.method==='GET'&&req.url==='/admin/risk')return send(200,{rules:store.rules()});
      if(req.method==='POST'&&['/admin/issue','/admin/revoke','/admin/logout','/admin/risk/save','/admin/risk/remove'].includes(req.url)){
        let body;try{body=await bodyOf(req);}catch{return send(400,{error:'invalid_body'});}
        // An overlapping sign-out or session expiry invalidates a pending mutation.
        if(sessions.get(sid)!==session||session.expires<=clock())return send(401,{error:'unauthorized'});
        if(req.url==='/admin/logout'){
          if(!exact(body))return send(400,{error:'invalid_fields'});
          sessions.delete(sid);return send(200,{ok:true},{'Set-Cookie':cookie('',0)});
        }
        if(req.url==='/admin/issue'){
          if(!exact(body,'label')||typeof body.label!=='string'||body.label.length>80||/[\x00-\x1f\x7f]/.test(body.label))
            return send(400,{error:'invalid_fields'});
          if(store.keyCount.get().n>=MAX_KEYS)return send(409,{error:'key_limit'});
          const key=store.issue(body.label.trim(),clock());
          return send(201,{key});
        }
        if(req.url==='/admin/risk/save'||req.url==='/admin/risk/remove'){
          const saving=req.url.endsWith('/save');
          if(!exact(body,...(saving?['system','location','label','level']:['system','location']))||
             typeof body.system!=='string'||!RECORD.test(body.system)||
             typeof body.location!=='string'||(body.location&&!RECORD.test(body.location)))return send(400,{error:'invalid_fields'});
          if(saving){
            if(!RISK_LEVELS.includes(body.level)||typeof body.label!=='string'||body.label.length>80||/[\x00-\x1f\x7f]/.test(body.label))
              return send(400,{error:'invalid_fields'});
            return store.setRule({...body,label:body.label.trim()})?send(200,{ok:true}):send(409,{error:'rule_limit'});
          }
          return store.removeRule(body.system,body.location)?send(200,{ok:true}):send(404,{error:'not_found'});
        }
        if(!exact(body,'id')||typeof body.id!=='string'||!HEX.test(body.id))return send(400,{error:'invalid_fields'});
        return store.revokeDigest(body.id)?send(200,{ok:true}):send(404,{error:'not_found'});
      }
      return send(404,{error:'not_found'});
    }catch{return send(503,{error:'temporarily_unavailable'});}
  });
  server.requestTimeout=10000;server.headersTimeout=5000;server.maxHeadersCount=32;server.maxConnections=32;
  server.on('close',()=>sessions.clear());
  return server;
}

if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
  if(process.argv[2]!=='generate-password'){
    console.error('Usage: node admin.mjs generate-password');process.exitCode=1;
  }else{
    const password=newToken();
    console.log('Administrator password (save privately): '+password);
    console.log('SENTINEL_ADMIN_PASSWORD_SHA256='+hash(password));
  }
}
