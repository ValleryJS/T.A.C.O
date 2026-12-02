import {eventIds} from './events';
import type {EventId,Persona} from './types';
export type VoiceAssetStatus = Record<Persona,ReadonlySet<EventId>>;
export function parseVoiceManifest(raw:unknown):VoiceAssetStatus {
  if(!raw||typeof raw!=='object')throw Error('Invalid voice manifest');
  const data=raw as {version?:unknown;entries?:unknown};
  if(data.version!==1||!Array.isArray(data.entries)||data.entries.length!==eventIds.length*2)throw Error('Invalid voice manifest');
  const assets={redline:new Set<EventId>(),military:new Set<EventId>()};
  const seen=new Set<string>();
  for(const entry of data.entries){
    if(!entry||!['redline','military'].includes(entry.pack)||!eventIds.includes(entry.id)||typeof entry.available!=='boolean')throw Error('Invalid voice entry');
    const key=entry.pack+'/'+entry.id;
    if(seen.has(key))throw Error('Duplicate voice entry');
    seen.add(key);
    if(entry.available){
      if(typeof entry.sha256!=='string'||!/^[a-f0-9]{64}$/.test(entry.sha256)||!Number.isSafeInteger(entry.bytes)||entry.bytes<512||entry.bytes>2097152)throw Error('Invalid audio metadata');
      assets[entry.pack as Persona].add(entry.id as EventId);
    }
  }
  return assets;
}
export async function loadVoiceManifest(signal?:AbortSignal):Promise<VoiceAssetStatus>{
  const response=await fetch(import.meta.env.BASE_URL+'voices/manifest.json',{signal});
  if(!response.ok)throw Error('Voice manifest unavailable');
  return parseVoiceManifest(await response.json());
}
