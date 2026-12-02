import type { Announcement, EventId, Persona, Priority, Settings, ShipState } from './types';
import { eventCatalog, warningPairs } from './events';

const rank: Record<Priority, number> = {routine:1,caution:2,critical:3};
const cooldownMs: Record<Priority, number> = {routine:45000,caution:45000,critical:15000};
const ttlMs: Record<Priority, number> = {routine:5000,caution:15000,critical:30000};
const MAX_QUEUE = 4;
export function canPreempt(active: Priority, incoming: Priority): boolean {
  return rank[incoming] > rank[active];
}

export interface Playback {
  cancel(): void;
  setVolume?(volume:number):void;
}
export interface PlaybackCallbacks { started():void; finished():void }
export type PlaybackFactory = (a:Announcement, settings:Settings, callbacks:PlaybackCallbacks)=>Playback;
type Pending = { a:Announcement; queuedAt:number; persona:Settings['persona'] };
export type PreviewStatus = 'loading' | 'playing' | 'finished' | 'unavailable' | 'cancelled';
type Active = Pending & { token:number; started:boolean; playback?:Playback; preview?: (status:PreviewStatus)=>void };

// Remove queued state warnings when the latest measured state no longer supports them.
function stillRelevant(id:EventId,frame:ShipState):boolean {
  function within(value:number|undefined,min:number,max:number){
    return typeof value==='number'&&Number.isFinite(value)&&value>=min&&value<=max;
  }
  switch(id){
    case 'hull_low':return within(frame.hull,0,25);
    case 'hull_critical':case 'hull_still_critical':return within(frame.hull,0,10);
    case 'hull_deteriorating':return within(frame.hull,25,100)&&frame.hull!==25;
    case 'shields_low':return within(frame.shields,0,25);
    case 'shields_critical':case 'shields_still_critical':return within(frame.shields,0,10);
    case 'shields_recovering':return within(frame.shields,50,100);
    case 'shields_recharged':return within(frame.shields,99,100);
    case 'fuel_low':return within(frame.hydrogen,0,25);
    case 'fuel_critical':return within(frame.hydrogen,0,10);
    case 'quantum_fuel_low':return within(frame.quantumFuel,0,25);
    case 'quantum_fuel_critical':return within(frame.quantumFuel,0,10);
    case 'boost_critical':return frame.boostCritical===true;
    case 'cooling_warning':return frame.coolingWarning===true;
    case 'proximity_warning':return frame.proximityWarning===true;
    default:return true;
  }
}

export class VoicePlayer {
  private active: Active | null = null;
  private effect: {started:boolean;playback?:Playback;report:(status:PreviewStatus)=>void}|null=null;
  private queue: Pending[] = [];
  private cooldown = new Map<string, number>();
  private generation = 0;
  onPlayed?: (a: Announcement) => void;
  constructor(private settings:()=>Settings, private factory:PlaybackFactory=browserPlayback, private clock:()=>number=()=>performance.now()) {}
  get idle() { return this.active===null && this.effect===null && this.queue.length===0; }

  private allowed(p:Pending) {
    const s=this.settings();
    return s.enabled && s.persona===p.persona && !s.mutedEvents.includes(p.a.id) && !(s.chatter==='quiet' && p.a.priority==='routine') && (!eventCatalog[p.a.id].talkativeOnly || s.chatter==='talkative');
  }
  private fresh(p:Pending) { return this.clock()-p.queuedAt <= ttlMs[p.a.priority]; }
  private cooling(p:Pending) { return (this.cooldown.get(p.a.id)??-Infinity)+cooldownMs[p.a.priority]>this.clock(); }
  enqueue(a:Announcement) {
    const p:Pending={a,queuedAt:this.clock(),persona:this.settings().persona};
    if(!this.allowed(p)||this.cooling(p)||(this.active?.a.id===a.id&&!this.active.preview)||this.queue.some(q=>q.a.id===a.id))return;
    this.stopEffect();
    if(this.active?.preview)this.cancelActive();
    const critical=warningPairs.find(([low])=>low===a.id)?.[1];
    if(critical&&(this.active?.a.id===critical||this.queue.some(q=>q.a.id===critical)))return;
    // Do not play an obsolete low warning after the same system becomes critical.
    const low=warningPairs.find(([,criticalId])=>criticalId===a.id)?.[0];
    if(low)this.queue=this.queue.filter(q=>q.a.id!==low);
    this.queue=this.queue.filter(q=>this.allowed(q)&&this.fresh(q));
    if(this.active && canPreempt(this.active.a.priority,a.priority)) {
      this.cancelActive();
      this.start(p);
    } else if(this.active) {
      if(a.priority==='routine')return;
      this.queue.push(p);
      this.queue.sort((x,y)=>rank[y.a.priority]-rank[x.a.priority]);
      this.queue=this.queue.slice(0,MAX_QUEUE);
    } else {
      this.start(p);
    }
  }
  preview(id:EventId, persona:Persona, onStatus:(status:PreviewStatus)=>void):boolean {
    if(!this.settings().enabled || (this.active&&!this.active.preview) || this.queue.length)return false;
    this.stopEffect();
    if(this.active?.preview)this.cancelActive();
    const event=eventCatalog[id];
    this.start({a:{id,priority:event.priority,text:event.lines[persona==='redline'?0:1],at:Date.now()},queuedAt:this.clock(),persona},onStatus);
    return true;
  }
  previewEffect(factory:(callbacks:PlaybackCallbacks)=>Playback,report:(status:PreviewStatus)=>void):boolean {
    if(!this.settings().enabled||(this.active&&!this.active.preview)||this.queue.length)return false;
    this.stopPreview();
    const effect:{started:boolean;playback?:Playback;report:(status:PreviewStatus)=>void}={started:false,report};
    this.effect=effect;
    report('loading');
    try{
      const playback=factory({
        started:()=>{if(this.effect===effect&&!effect.started){effect.started=true;report('playing');}},
        finished:()=>{if(this.effect===effect)this.stopEffect(effect.started?'finished':'unavailable');}
      });
      if(this.effect===effect)effect.playback=playback;else playback.cancel();
    }catch{if(this.effect===effect)this.stopEffect('unavailable');}
    return true;
  }
  private stopEffect(status:PreviewStatus='cancelled') {
    const effect=this.effect;this.effect=null;
    effect?.playback?.cancel();effect?.report(status);
  }
  stopPreview() { this.stopEffect();if(this.active?.preview){this.cancelActive();this.drain();} }
  private cancelActive(previewStatus:PreviewStatus='cancelled') {
    const old=this.active;
    this.active=null;
    this.generation++;
    old?.playback?.cancel();
    old?.preview?.(previewStatus);
  }
  private drain() {
    if(this.active)return;
    while(this.queue.length) {
      const p=this.queue.shift()!;
      if(this.allowed(p)&&this.fresh(p)&&!this.cooling(p)){this.start(p);return;}
    }
  }
  private start(p:Pending, preview?: (status:PreviewStatus)=>void) {
    const token=++this.generation;
    const active:Active={...p,token,started:false,preview};
    this.active=active;
    const valid=()=>this.active?.token===token;
    preview?.('loading');
    try {
      const playback=this.factory(p.a,preview?{...this.settings(),persona:p.persona}:this.settings(),{
        started:()=>{
          if(!valid()||active.started)return;
          active.started=true;
          if(preview)preview('playing');
          else {this.cooldown.set(p.a.id,this.clock());this.onPlayed?.(p.a);}
        },
        finished:()=>{
          if(!valid())return;
          this.cancelActive(active.started?'finished':'unavailable');
          this.drain();
        }
      });
      if(valid())active.playback=playback;else playback.cancel();
    } catch {
      if(valid()){this.cancelActive('unavailable');this.drain();}
    }
  }
  reconcileFrame(frame:ShipState) {
    this.queue=this.queue.filter(p=>stillRelevant(p.a.id,frame));
    // Never cut an already spoken line or a manual preview mid-sentence.
    if(this.active&&!this.active.preview&&!this.active.started&&!stillRelevant(this.active.a.id,frame)){
      this.cancelActive();this.drain();
    }
  }
  syncSettings() {
    if(!this.settings().enabled)this.stopEffect();
    this.queue=this.queue.filter(q=>this.allowed(q)&&this.fresh(q));
    if(this.active&&(this.active.preview?!this.settings().enabled:!this.allowed(this.active)))this.cancelActive();
    this.active?.playback?.setVolume?.(this.settings().volume);
    this.drain();
  }
  // A disconnected game must not stop an explicitly requested offline preview.
  resetTelemetry() { this.queue=[]; if(!this.active?.preview)this.cancelActive(); this.cooldown.clear(); }
  reset() {
    this.stopEffect();
    this.queue=[];
    this.cancelActive();
    this.cooldown.clear();
  }
}

// One playback attempt per event. Audio failure may fall back to a local OS voice,
// but cannot advance or interrupt a newer playback after cancellation.
export function browserPlayback(a:Announcement,s:Settings,cb:PlaybackCallbacks):Playback {
  let cancelled=false, fallback=false, done=false, mediaStarted=false;
  let volume=s.volume;
  let utterance:SpeechSynthesisUtterance|null=null;
  let audio:HTMLAudioElement|null=null;
  let timer:ReturnType<typeof setTimeout>;
  let voiceTimer:ReturnType<typeof setTimeout>|undefined;
  let voiceListener:(()=>void)|undefined;
  const clearVoiceWait=()=>{if(voiceTimer!==undefined){clearTimeout(voiceTimer);voiceTimer=undefined;}if(voiceListener&&typeof speechSynthesis!=='undefined'){speechSynthesis.removeEventListener('voiceschanged',voiceListener);voiceListener=undefined;}};
  const live=()=>!cancelled&&!done;
  const finish=()=>{if(!live())return;done=true;clearTimeout(timer);cb.finished();};
  const disposeAudio=()=>{
    if(!audio)return;
    audio.onended=null;audio.onerror=null;audio.pause();audio=null;
  };
  const cancel=()=>{
    if(cancelled)return;
    cancelled=true;clearTimeout(timer);clearVoiceWait();disposeAudio();
    if(utterance){utterance.onstart=null;utterance.onend=null;utterance.onerror=null;utterance=null;
      if(typeof speechSynthesis!=='undefined')speechSynthesis.cancel();}
  };
  const useFallback=()=>{
    if(!live()||fallback)return;
    fallback=true;disposeAudio();
    if(mediaStarted){finish();return;}
    try {
      if(typeof speechSynthesis==='undefined'||typeof SpeechSynthesisUtterance==='undefined'){finish();return;}
      const speakLocal=()=>{
      if(!live())return false;
      if(utterance)return true;
      const voices=speechSynthesis.getVoices().filter(v=>v.localService&&v.lang.toLowerCase().startsWith('en'));
      const voice=voices.find(v=>v.default)??voices[0];
      if(!voice)return false;
      clearVoiceWait();
      utterance=new SpeechSynthesisUtterance(a.text);
      utterance.voice=voice;utterance.lang=voice.lang;utterance.volume=volume;
      utterance.rate=s.persona==='military'?0.96:1.02;
      utterance.onstart=()=>{if(live())cb.started();};
      utterance.onend=finish;utterance.onerror=finish;
      speechSynthesis.speak(utterance);return true;
      };
      if(!speakLocal()){
        voiceListener=()=>{try{void speakLocal();}catch{finish();}};
        speechSynthesis.addEventListener('voiceschanged',voiceListener);
        voiceTimer=setTimeout(()=>{clearVoiceWait();try{if(!speakLocal())finish();}catch{finish();}},1000);
      }
    } catch {finish();}
  };
  timer=setTimeout(()=>{if(!live())return;finish();cancel();},20000);
  try {
    audio=new Audio('/voices/'+s.persona+'/'+a.id+'.mp3');
    audio.volume=volume;
    audio.onended=finish;audio.onerror=useFallback;
    void audio.play().then(()=>{if(live()&&!fallback){mediaStarted=true;cb.started();}},useFallback);
  } catch {useFallback();}
  return {cancel,setVolume(v){volume=v;if(audio)audio.volume=v;if(utterance)utterance.volume=v;}};
}
