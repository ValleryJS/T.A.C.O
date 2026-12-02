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

describe('voice previews',()=>{
  it('uses the requested personality without altering history or cooldown',()=>{
    const h=harness();const report=vi.fn();
    expect(h.player.preview('fuel_low','military',report)).toBe(true);
    expect(h.calls[0].a.text).toBe('Caution. Low hydrogen fuel.');
    h.calls[0].cb.started();h.calls[0].cb.finished();
    expect(report.mock.calls.map(c=>c[0])).toEqual(['loading','playing','finished']);
    expect(h.history).toEqual([]);
    h.player.enqueue(event('fuel_low','caution'));expect(h.calls).toHaveLength(2);
  });
  it('allows an explicit preview of a muted event but respects master mute',()=>{
    const h=harness();h.settings({mutedEvents:['flight'],chatter:'quiet'});
    expect(h.player.preview('flight','redline',vi.fn())).toBe(true);
    h.settings({enabled:false});expect(h.calls[0].cancel).toHaveBeenCalledOnce();
    expect(h.player.preview('flight','redline',vi.fn())).toBe(false);
  });
  it('does not interrupt live audio',()=>{
    const h=harness();h.player.enqueue(event('flight','routine'));
    expect(h.player.preview('hull_critical','military',vi.fn())).toBe(false);
    expect(h.calls[0].cancel).not.toHaveBeenCalled();
  });
  it('allows live events of any priority to supersede a preview',()=>{
    const h=harness();const report=vi.fn();
    h.player.preview('hull_critical','military',report);h.calls[0].cb.started();
    h.player.enqueue(event('flight','routine'));h.calls[0].cb.finished();
    expect(report.mock.calls.map(c=>c[0])).toEqual(['loading','playing','cancelled']);
    expect(h.player.idle).toBe(false);expect(h.calls[1].a.id).toBe('flight');
  });
  it('preserves a preview across telemetry reset and reports unavailable audio',()=>{
    const h=harness();const report=vi.fn();
    h.player.preview('flight','redline',report);h.player.resetTelemetry();
    expect(h.calls[0].cancel).not.toHaveBeenCalled();h.calls[0].cb.finished();
    expect(report.mock.calls.map(c=>c[0])).toEqual(['loading','unavailable']);
  });
  it('stopping a preview never stops a subsequent live announcement',()=>{
    const h=harness();h.player.preview('flight','redline',vi.fn());
    h.player.enqueue(event('flight','routine'));h.player.stopPreview();
    expect(h.calls[1].cancel).not.toHaveBeenCalled();
  });
});

describe('non-verbal warning previews',()=>{
  it('does not interrupt genuine voice announcements',()=>{
    const h=harness();h.player.enqueue(event('flight','routine'));
    const factory=vi.fn(()=>({cancel:vi.fn()}));
    expect(h.player.previewEffect(factory,vi.fn())).toBe(false);expect(factory).not.toHaveBeenCalled();
  });
  it('gives live voice priority over a warning tone test and ignores stale callbacks',()=>{
    const h=harness();const report=vi.fn();const cancel=vi.fn();
    let callbacks:PlaybackCallbacks|undefined;
    expect(h.player.previewEffect(cb=>{callbacks=cb;return {cancel};},report)).toBe(true);
    callbacks!.started();expect(h.player.idle).toBe(false);
    h.player.enqueue(event('hull_critical','critical'));
    callbacks!.finished();expect(cancel).toHaveBeenCalledOnce();
    expect(report.mock.calls.map(c=>c[0])).toEqual(['loading','playing','cancelled']);
    expect(h.calls[0].a.id).toBe('hull_critical');expect(h.player.idle).toBe(false);
    expect(h.history).toEqual([]);
  });
  it('honors the master mute and leaves no history or cooldown entry',()=>{
    const h=harness();const report=vi.fn();const cancel=vi.fn();
    h.player.previewEffect(cb=>{cb.started();return {cancel};},report);
    h.settings({enabled:false});expect(cancel).toHaveBeenCalledOnce();expect(h.player.idle).toBe(true);
    expect(h.history).toEqual([]);expect(h.player.previewEffect(()=>({cancel:vi.fn()}),vi.fn())).toBe(false);
  });
  it('preserves explicit tests across disconnected telemetry resets',()=>{
    const h=harness();const cancel=vi.fn();h.player.previewEffect(()=>({cancel}),vi.fn());
    h.player.resetTelemetry();expect(cancel).not.toHaveBeenCalled();h.player.stopPreview();expect(cancel).toHaveBeenCalledOnce();
  });
});

describe('state reconciliation',()=>{
  it('discards queued warnings when telemetry recovers',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));h.calls[0].cb.started();
    h.player.enqueue(event('shields_still_critical','critical'));h.player.enqueue(event('fuel_low','caution'));
    h.player.reconcileFrame({timestamp:2,hull:8,shields:90,hydrogen:75});
    h.calls[0].cb.finished();expect(h.calls).toHaveLength(1);expect(h.player.idle).toBe(true);
  });
  it('cancels a pending state warning on missing data but preserves previews',()=>{
    const h=harness();h.player.enqueue(event('hull_still_critical','critical'));
    h.player.reconcileFrame({timestamp:2});expect(h.calls[0].cancel).toHaveBeenCalledOnce();
    h.player.preview('hull_still_critical','redline',vi.fn());
    h.player.reconcileFrame({timestamp:3});expect(h.calls[1].cancel).not.toHaveBeenCalled();
  });
  it('keeps already-started announcements and supported queued warnings',()=>{
    const h=harness();h.player.enqueue(event('hull_critical','critical'));h.calls[0].cb.started();
    h.player.enqueue(event('shields_still_critical','critical'));
    h.player.reconcileFrame({timestamp:2,hull:75,shields:5});
    expect(h.calls[0].cancel).not.toHaveBeenCalled();
    h.calls[0].cb.finished();expect(h.calls[1].a.id).toBe('shields_still_critical');
  });
});
