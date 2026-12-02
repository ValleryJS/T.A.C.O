import { Channel, invoke, isTauri } from '@tauri-apps/api/core';
import { browserPlayback, type Playback, type PlaybackCallbacks } from './speech';
import type { Announcement, Persona, Settings } from './types';

export type ToneId = 'radar_lock' | 'missile_incoming';
type AudioEvent = {kind:'started'} | {kind:'finished'} | {kind:'failed';message:string};
type Sound = {kind:'tone';id:ToneId} | {kind:'recording';id:Announcement['id'];persona:Persona};
let sequence=0;
function nextToken(){sequence=Math.max(sequence+1,Date.now()*1000);return sequence;}

export async function listAudioDevices():Promise<string[]> {
  if(!isTauri())return [];
  return invoke<string[]>('native_audio_devices');
}

function nativePlayback(sound:Sound,device:string|undefined,initialVolume:number,callbacks:PlaybackCallbacks,onError?:(error:string)=>void):Playback {
  const token=nextToken();
  let volume=initialVolume;
  let cancelled=false,done=false,started=false;
  const channel=new Channel<AudioEvent>();
  const stop=()=>{void invoke('native_audio_stop',{token}).catch(()=>{});};
  const finish=(error?:string)=>{
    if(cancelled||done)return;
    done=true;clearTimeout(watchdog);
    if(error&&onError)onError(error);else callbacks.finished();
  };
  const watchdog=setTimeout(()=>{stop();finish('Native audio playback timed out');},22000);
  channel.onmessage=event=>{
    if(cancelled||done)return;
    if(event.kind==='started'&&!started){started=true;callbacks.started();
      void invoke('native_audio_volume',{token,volume}).catch(()=>{});
    }else if(event.kind==='finished'){finish();}
    else if(event.kind==='failed'){finish(event.message);}
  };
  void invoke('native_audio_play',{token,kind:sound.kind,id:sound.id,persona:sound.kind==='recording'?sound.persona:null,device:device??null,volume,onEvent:channel})
    .then(()=>{if(cancelled||done)stop();})
    .catch(error=>finish(String(error)));
  return {cancel(){if(cancelled)return;cancelled=true;clearTimeout(watchdog);stop();},setVolume(v){volume=v;if(!cancelled&&!done&&started)void invoke('native_audio_volume',{token,volume:v}).catch(()=>{});}};
}

// Recorded clips use the selected native output in the desktop app. Local speech
// fallback is intentionally limited to missing recordings (including dev builds).
export function nativeVoicePlayback(a:Announcement,s:Settings,cb:PlaybackCallbacks):Playback {
  if(!isTauri())return browserPlayback(a,s,cb);
  let cancelled=false;
  let volume=s.volume;
  let fallback:Playback|undefined;
  const native=nativePlayback({kind:'recording',id:a.id,persona:s.persona},s.audioDevice,volume,cb,error=>{
    if(cancelled)return;
    if(error.includes('Bundled recording unavailable')){
      fallback=browserPlayback(a,{...s,volume},cb);
      if(cancelled)fallback.cancel();
    }else{console.warn('Native recording playback:',error);cb.finished();}
  });
  return {cancel(){cancelled=true;native.cancel();fallback?.cancel();},setVolume(v){volume=v;native.setVolume?.(v);fallback?.setVolume?.(v);}};
}

export function previewWarningTone(id:ToneId,s:Settings,cb:PlaybackCallbacks):Playback {
  if(!isTauri()){cb.finished();return {cancel(){}};}
  return nativePlayback({kind:'tone',id},s.audioDevice,s.warningVolume??0.45,cb);
}
