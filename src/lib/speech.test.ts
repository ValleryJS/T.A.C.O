import { describe, expect, it, vi } from 'vitest';
import { VoicePlayer, canPreempt, browserPlayback, type PlaybackCallbacks, type PlaybackFactory } from './speech';
import { defaults } from './settings';
import type { Announcement, EventId, Priority, Settings } from './types';
const event=(id:EventId,priority:Priority):Announcement=>({id,priority,text:id,at:1});
function harness(){
  let now=0;
  let settings:Settings={...defaults,mutedEvents:[]};
  const calls:{a:Announcement; cb:PlaybackCallbacks; cancel:ReturnType<typeof vi.fn>; setVolume:ReturnType<typeof vi.fn>}[]=[];
  const factory:PlaybackFactory=(a,_s,cb)=>{
    const call={a,cb,cancel:vi.fn(),setVolume:vi.fn()};calls.push(call);return call;
  };
  const player=new VoicePlayer(()=>settings,factory,()=>now);
  const history:EventId[]=[];player.onPlayed=a=>history.push(a.id);
  return {player,calls,history,advance:(ms:number)=>{now+=ms;},settings:(s:Partial<Settings>)=>{settings={...settings,...s};player.syncSettings();}};
}
describe('voice queue',()=>{
  it('only allows higher priority to interrupt',()=>{
    expect(canPreempt('routine','critical')).toBe(true);
    expect(canPreempt('critical','routine')).toBe(false);
    expect(canPreempt('critical','critical')).toBe(false);
  });
  it('ignores callbacks from interrupted audio',()=>{
    const h=harness();h.player.enqueue(event('flight','routine'));h.calls[0].cb.started();
    h.player.enqueue(event('hull_critical','critical'));h.calls[1].cb.started();
    h.calls[0].cb.finished();h.calls[0].cb.started();
    expect(h.calls[0].cancel).toHaveBeenCalledOnce();
    expect(h.player.idle).toBe(false);expect(h.history).toEqual(['flight','hull_critical']);
    h.calls[1].cb.finished();expect(h.player.idle).toBe(true);
  });
  it('prioritizes critical queued warnings and deduplicates them',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));
    h.player.enqueue(event('fuel_low','caution'));h.player.enqueue(event('shields_critical','critical'));
    h.player.enqueue(event('shields_critical','critical'));h.player.enqueue(event('flight','routine'));
    h.calls[0].cb.finished();expect(h.calls[1].a.id).toBe('shields_critical');
    h.calls[1].cb.finished();expect(h.calls[2].a.id).toBe('fuel_low');
    h.calls[2].cb.finished();expect(h.player.idle).toBe(true);
  });
  it('discards obsolete low warnings when the system becomes critical',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));
    h.player.enqueue(event('shields_low','caution'));h.player.enqueue(event('shields_critical','critical'));
    h.calls[0].cb.finished();expect(h.calls[1].a.id).toBe('shields_critical');
    h.calls[1].cb.finished();expect(h.player.idle).toBe(true);
  });
  it('only charges cooldown when playback starts, independent of telemetry time',()=>{
    const h=harness();const a=event('fuel_low','caution');
    h.player.enqueue(a);h.calls[0].cb.finished();h.player.enqueue(a);
    h.calls[1].cb.started();h.calls[1].cb.finished();h.player.enqueue({...a,at:99999999});
    expect(h.calls).toHaveLength(2);h.advance(45000);h.player.enqueue(a);expect(h.calls).toHaveLength(3);
  });
  it('expires stale queued warnings',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));h.player.enqueue(event('fuel_low','caution'));
    h.advance(16000);h.calls[0].cb.finished();expect(h.player.idle).toBe(true);expect(h.calls).toHaveLength(1);
  });
  it('applies mute and volume changes to current playback',()=>{
    const h=harness();h.player.enqueue(event('flight','routine'));h.settings({volume:0.2});
    expect(h.calls[0].setVolume).toHaveBeenCalledWith(0.2);
    h.settings({enabled:false});expect(h.calls[0].cancel).toHaveBeenCalledOnce();expect(h.player.idle).toBe(true);
    h.player.enqueue(event('hull_critical','critical'));expect(h.calls).toHaveLength(1);
  });
  it('clears stale callbacks and queued events on reset',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));h.player.enqueue(event('fuel_low','caution'));
    h.player.reset();h.player.enqueue(event('flight','routine'));h.calls[0].cb.finished();
    expect(h.calls).toHaveLength(2);expect(h.player.idle).toBe(false);
  });
  it('drops queued muted events and stops the previous personality',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));h.player.enqueue(event('fuel_low','caution'));
    h.settings({mutedEvents:['fuel_low']});h.settings({persona:'military'});
    expect(h.player.idle).toBe(true);expect(h.calls[0].cancel).toHaveBeenCalledOnce();
  });
});
describe('browser fallback',()=>{
  it('does not retry the same fallback twice after media error and rejected play',async()=>{
    vi.useFakeTimers();
    let mediaError:(()=>void)|null=null;
    const speak=vi.fn();
    class FakeAudio {
      volume=1;onended:null|(()=>void)=null;
      set onerror(fn:null|(()=>void)){if(fn)mediaError=fn;}
      pause(){}
      play(){return Promise.reject(new Error('missing'));}
    }
    class FakeUtterance {voice:unknown;lang='';volume=1;rate=1;onstart:unknown;onend:unknown;onerror:unknown;}
    vi.stubGlobal('Audio',FakeAudio);vi.stubGlobal('SpeechSynthesisUtterance',FakeUtterance);
    vi.stubGlobal('speechSynthesis',{getVoices:()=>[{localService:true,lang:'en-US',default:true}],speak,cancel:vi.fn()});
    try{
      const p=browserPlayback(event('flight','routine'),defaults,{started:vi.fn(),finished:vi.fn()});
      (mediaError as unknown as (()=>void))();await Promise.resolve();expect(speak).toHaveBeenCalledOnce();p.cancel();
    } finally {vi.unstubAllGlobals();vi.useRealTimers();}
  });
});

it('supersedes pending low fuel warnings with critical warnings',()=>{
  const h=harness();h.player.enqueue(event('hull_critical','critical'));
  h.player.enqueue(event('fuel_low','caution'));h.player.enqueue(event('fuel_critical','critical'));
  h.player.enqueue(event('quantum_fuel_low','caution'));h.player.enqueue(event('quantum_fuel_critical','critical'));
  h.calls[0].cb.finished();expect(h.calls[1].a.id).toBe('fuel_critical');
  h.calls[1].cb.finished();expect(h.calls[2].a.id).toBe('quantum_fuel_critical');
  h.calls[2].cb.finished();expect(h.player.idle).toBe(true);
});
