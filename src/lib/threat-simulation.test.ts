import {describe,it,expect} from 'vitest';
import {threatStep} from './threat-simulation';
describe('manual threat simulation',()=>{
  it('plays one tone only when repetition is off',()=>{
    expect(threatStep('radar_lock','once',0,null,0)).toEqual({tone:'radar_lock',nextAt:null});
    expect(threatStep('radar_lock','once',0,0,5000)).toEqual({tone:null,nextAt:null});
  });
  it('repeats on a bounded cadence without catching up missed tones',()=>{
    expect(threatStep('missile_incoming','repeat',0,0,1000)).toEqual({tone:null,nextAt:3000});
    expect(threatStep('missile_incoming','repeat',0,0,9000)).toEqual({tone:'missile_incoming',nextAt:12000});
  });
  it('clears immediately and stops after 30 seconds',()=>{
    expect(threatStep('clear','repeat',0,null,0)).toEqual({tone:null,nextAt:null});
    expect(threatStep('radar_lock','repeat',0,25000,30000)).toEqual({tone:null,nextAt:null});
    expect(threatStep('radar_lock','repeat',0,null,-1)).toEqual({tone:null,nextAt:null});
  });
});
