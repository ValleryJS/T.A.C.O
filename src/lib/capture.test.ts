import {describe,it,expect} from 'vitest';
import {Capture,decodeCapture,sanitizeState,MAX_SAMPLES} from './capture';
describe('local telemetry recording',()=>{
  it('records only after opt-in and preserves boundaries',()=>{
    const c=new Capture(); c.add({timestamp:1},1); expect(c.samples).toHaveLength(0);
    c.start(100); c.add({timestamp:110,hull:0,powerOn:false},110); c.add(null,120); c.stop();
    expect(decodeCapture(c.encode())).toEqual([{at:10,state:{timestamp:110,hull:0,powerOn:false}},{at:20,state:null}]);
  });
  it('rejects invalid recordings and non-monotonic timing',()=>{
    expect(()=>decodeCapture('{}')).toThrow();
    expect(()=>decodeCapture(JSON.stringify({format:'sentinel-telemetry',version:1,samples:[{at:4,state:null},{at:3,state:null}]}))).toThrow();
  });
  it('strips unknown fields and invalid values',()=>{
    expect(sanitizeState({timestamp:1,hull:200,shields:0,powerOn:false,extra:'private'})).toEqual({timestamp:1,shields:0,powerOn:false});
  });
  it('bounds recording size and duration',()=>{
    const c=new Capture(); c.start(0); for(let i=0;i<MAX_SAMPLES+1;i++)c.add({timestamp:i},i);
    expect(c.samples.length).toBe(MAX_SAMPLES); expect(c.active).toBe(false);
    c.start(0); c.add(null,1800001); expect(c.active).toBe(false);
  });
});

it('counts UTF-8 bytes exactly and exports within its size budget',()=>{
  const c=new Capture(300);
  c.start(0);c.add({timestamp:1,name:'🚀é'.repeat(20)},1);
  expect(c.bytes).toBe(new TextEncoder().encode(c.encode()).length);
  c.add({timestamp:2,name:'🚀'.repeat(200)},2);
  expect(c.stopReason).toBe('size');expect(c.active).toBe(false);
  expect(decodeCapture(c.encode())).toHaveLength(1);
});
it('expires during silence and coalesces empty frames',()=>{
  const c=new Capture();c.start(0);c.add(null,1);c.add(null,2);
  expect(c.samples).toHaveLength(1);
  c.expire(1800000);expect(c.stopReason).toBe('duration');
});
it('ignores malformed samples and keeps an explicit boundary after vessel data',()=>{
  const c=new Capture();c.start(0);c.add({timestamp:NaN},1);c.add({timestamp:2},2);c.add(null,3);c.add(null,4);
  expect(c.samples).toEqual([{at:2,state:{timestamp:2}},{at:3,state:null}]);
});

it('never marks a newer recording saved when an older save dialog completes',()=>{
  const c=new Capture();c.start(0);c.add({timestamp:1},1);c.stop();const old=c.samples;
  c.discard();expect(c.samples).toHaveLength(0);expect(c.bytes).toBe(new TextEncoder().encode(c.encode()).length);
  c.start(5);c.add({timestamp:6},6);c.stop();c.markSaved(old);expect(c.saved).toBe(false);c.markSaved(c.samples);expect(c.saved).toBe(true);
});
