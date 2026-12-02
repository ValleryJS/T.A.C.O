import {createHash} from 'node:crypto';
import {readFile,mkdir,writeFile,rename,unlink} from 'node:fs/promises';
import {resolve,dirname} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {eventCatalog,eventIds} from '../src/lib/events.ts';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const packs=['redline','military'];
const maxBytes=2*1024*1024;
const hash=value=>createHash('sha256').update(value).digest('hex');
const isMissing=e=>e?.code==='ENOENT';

export function entries(){
  return packs.flatMap((pack,index)=>eventIds.map(id=>({pack,id,text:eventCatalog[id].lines[index]})));
}
export function audioPath(e){return 'voices/'+e.pack+'/'+e.id+'.mp3';}
export function textHash(e){return hash(e.text);}

// Reject non-audio responses, truncated ID3 tags and implausible MPEG headers.
// This is a structural check, not a full audio decoder or listening approval.
export function checkMp3(buffer){
  if(buffer.length<512||buffer.length>maxBytes)throw Error('MP3 size outside limits');
  let offset=0;
  if(buffer.subarray(0,3).toString()==='ID3'){
    if(buffer.length<10||buffer.subarray(6,10).some(n=>n>127))throw Error('Invalid ID3 header');
    offset=10+((buffer[6]<<21)|(buffer[7]<<14)|(buffer[8]<<7)|buffer[9]);
    if(buffer[5]&16)offset+=10;
  }
  for(let i=offset;i<Math.min(buffer.length-4,offset+4096);i++){
    const a=buffer[i],b=buffer[i+1],c=buffer[i+2];
    if(a===255&&(b&224)===224&&(b&24)!==8&&(b&6)===2&&(c&240)!==0&&(c&240)!==240&&(c&12)!==12)return;
  }
  throw Error('No plausible MPEG Layer III frame header');
}
async function atomic(path,data){
  await mkdir(dirname(path),{recursive:true});
  const temp=path+'.tmp-'+process.pid;
  try{await writeFile(temp,data,{flag:'wx'});await rename(temp,path);}
  finally{await unlink(temp).catch(()=>{});}
}
async function optional(path){try{return await readFile(path);}catch(e){if(isMissing(e))return null;throw e;}}
async function readAsset(base,e){
  const path=resolve(base,audioPath(e));
  const audio=await optional(path);
  const meta=await optional(path+'.json');
  if(!audio&&!meta)return null;
  if(!audio||!meta)throw Error('Missing audio or metadata: '+audioPath(e));
  checkMp3(audio);
  const info=JSON.parse(meta.toString('utf8'));
  if(info.version!==1||info.pack!==e.pack||info.id!==e.id||info.textSha256!==textHash(e)||info.audioSha256!==hash(audio))throw Error('Stale or mismatched asset: '+audioPath(e));
  return {audio,info};
}
export async function inspect(base){
  const results=[];
  for(const e of entries()){
    const asset=await readAsset(base,e);
    if(asset&&asset.info.approved!==true)throw Error('Unapproved bundled asset: '+audioPath(e));
    results.push({pack:e.pack,id:e.id,available:!!asset,...(asset?{sha256:asset.info.audioSha256,bytes:asset.audio.length}:{})});
  }
  return {version:1,entries:results};
}
async function generate(selected,execute,force){
  console.log('Selected '+selected.length+' scripts / '+selected.reduce((sum,e)=>sum+e.text.length,0)+' characters.');
  if(!execute){for(const e of selected)console.log(e.pack+'/'+e.id+': '+e.text);console.log('Dry run. No requests sent. Use --execute to generate staged audio.');return;}
  const key=process.env.ELEVENLABS_API_KEY;
  if(!key)throw Error('Set ELEVENLABS_API_KEY in the developer environment.');
  const model=process.env.ELEVENLABS_MODEL_ID||'eleven_multilingual_v2';
  const base=resolve(root,'.voice-staging');
  const voices=new Map();
  for(const pack of new Set(selected.map(e=>e.pack))){
    const voice=process.env[pack==='redline'?'ELEVENLABS_REDLINE_VOICE_ID':'ELEVENLABS_MILITARY_VOICE_ID'];
    if(!voice||! /^[A-Za-z0-9_-]+$/.test(voice))throw Error('Set a valid voice ID for '+pack);
    voices.set(pack,voice);
  }
  for(const e of selected){
    const voice=voices.get(e.pack);
    const path=resolve(base,audioPath(e));
    if(!force){
      try{const old=await readAsset(base,e);if(old&&old.info.model===model&&old.info.voiceId===voice){console.log('Existing staged clip: '+audioPath(e));continue;}}
      catch{throw Error('Invalid staged clip; use --force after reviewing '+audioPath(e));}
      if(await optional(path))throw Error('Voice/model changed; use --force to replace '+audioPath(e));
    }
    const response=await fetch('https://api.elevenlabs.io/v1/text-to-speech/'+encodeURIComponent(voice)+'?output_format=mp3_44100_128',{
      method:'POST',redirect:'error',headers:{'xi-api-key':key,'Content-Type':'application/json','Accept':'audio/mpeg'},
      body:JSON.stringify({text:e.text,model_id:model}),signal:AbortSignal.timeout(60000)
    });
    if(!response.ok)throw Error('ElevenLabs HTTP '+response.status+' for '+e.pack+'/'+e.id+'; no automatic retry.');
    if(!/^audio\//i.test(response.headers.get('content-type')||''))throw Error('Unexpected non-audio response');
    const reader=response.body?.getReader();
    if(!reader)throw Error('Empty audio response');
    const chunks=[];let total=0;
    try{while(true){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>maxBytes)throw Error('Audio response exceeds limit');chunks.push(Buffer.from(value));}}
    finally{await reader.cancel().catch(()=>{});}
    const audio=Buffer.concat(chunks);checkMp3(audio);
    const info={version:1,pack:e.pack,id:e.id,textSha256:textHash(e),audioSha256:hash(audio),model,voiceId:voice,approved:false};
    await atomic(path,audio);await atomic(path+'.json',JSON.stringify(info,null,2)+'\n');
    console.log('Staged '+audioPath(e));
  }
}
async function approve(selected,confirmed,force){
  if(!confirmed)throw Error('Listen to the selected staged recordings, confirm redistribution rights, then pass --confirm.');
  // Validate all selected files before writing any approved assets.
  const verified=[];
  for(const e of selected){
    const asset=await readAsset(resolve(root,'.voice-staging'),e);
    if(!asset)throw Error('Missing staged recording: '+audioPath(e));
    const path=resolve(root,'public',audioPath(e));
    if(!force&&((await optional(path))||(await optional(path+'.json'))))throw Error('Approved asset already exists; use --force after review: '+audioPath(e));
    verified.push({path,asset});
  }
  for(const {path,asset} of verified){
    await atomic(path,asset.audio);
    await atomic(path+'.json',JSON.stringify({...asset.info,approved:true},null,2)+'\n');
  }
  console.log('Approved '+verified.length+' clips.');
}
export async function main(args){
  const [command,...flags]=args;
  const packFlag=flags.find(v=>v.startsWith('--pack='));
  const eventFlag=flags.find(v=>v.startsWith('--event='));
  const pack=packFlag?.slice(7),id=eventFlag?.slice(8);
  const allowed=['--execute','--force','--confirm','--require-complete'];
  if(flags.some(v=>!allowed.includes(v)&&!v.startsWith('--pack=')&&!v.startsWith('--event=')))throw Error('Unknown option');
  if((packFlag&&!packs.includes(pack))||(eventFlag&&!eventIds.includes(id)))throw Error('Invalid pack or event selector');
  const selected=entries().filter(e=>(!pack||e.pack===pack)&&(!id||e.id===id));
  if(!selected.length)throw Error('No matching voice scripts');
  if(command==='generate')return generate(selected,flags.includes('--execute'),flags.includes('--force'));
  if(command==='approve')return approve(selected,flags.includes('--confirm'),flags.includes('--force'));
  if(command==='prepare'||command==='check'){
    const manifest=await inspect(resolve(root,'public'));
    const count=manifest.entries.filter(e=>e.available).length;
    console.log('Approved recordings: '+count+'/'+manifest.entries.length);
    if(flags.includes('--require-complete')&&count!==manifest.entries.length)throw Error('Voice packs incomplete');
    if(command==='prepare')await atomic(resolve(root,'public/voices/manifest.json'),JSON.stringify(manifest,null,2)+'\n');
    return;
  }
  throw Error('Use generate, approve, prepare or check');
}
if(process.argv[1]&&pathToFileURL(resolve(process.argv[1])).href===import.meta.url){
  main(process.argv.slice(2)).catch(e=>{console.error(e.message);process.exitCode=1;});
}
