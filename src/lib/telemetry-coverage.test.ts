import {it,expect} from 'vitest';
import {updateCoverage} from './telemetry-coverage';
it('counts explicit zero and false rather than treating them as absent',()=>{
  const a=updateCoverage({frames:0,counts:{}},{timestamp:1,shields:0,powerOn:false});
  expect(a).toEqual({frames:1,counts:{shields:1,powerOn:1}});
  expect(updateCoverage(a,{timestamp:2,shields:NaN,hydrogen:55})).toEqual({frames:2,counts:{shields:1,powerOn:1,hydrogen:1}});
});
