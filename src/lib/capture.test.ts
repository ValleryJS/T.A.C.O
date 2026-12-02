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
    const c=new Capture(); c.start(0); for(let i=0;i<MAX_SAMPLES+1;i++)c.add(null,i);
    expect(c.samples.length).toBe(MAX_SAMPLES); expect(c.active).toBe(false);
    c.start(0); c.add(null,1800001); expect(c.active).toBe(false);
  });
});
