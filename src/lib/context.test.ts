import {describe,it,expect} from 'vitest';
import {ContextMonitor} from './context';
import {defaults} from './settings';
import type {ShipState,Settings} from './types';
function step(m:ContextMonitor,at:number,state:Partial<ShipState>,settings:Settings=defaults){
  return m.update({timestamp:at,...state},settings,at).map(e=>e.id);
}
describe('contextual ship warnings',()=>{
  it('issues one sustained critical reminder per observed episode',()=>{
    const m=new ContextMonitor();
    for(let t=0;t<20000;t+=1000)expect(step(m,t,{shields:5,hull:8})).toEqual([]);
    expect(step(m,20000,{shields:5,hull:8})).toEqual(['shields_still_critical','hull_still_critical']);
    for(let t=21000;t<=40000;t+=1000)expect(step(m,t,{shields:5,hull:8})).toEqual([]);
    expect(step(m,41000,{shields:80,hull:80})).toEqual([]);
    for(let t=42000;t<62000;t+=1000)expect(step(m,t,{hull:8})).toEqual([]);
    expect(step(m,62000,{hull:8})).toEqual(['hull_still_critical']);
  });
  it('never counts time across missing data, long gaps, or vessel changes',()=>{
    const m=new ContextMonitor();
    step(m,0,{name:'A',hull:3});step(m,2000,{name:'A',hull:3});
    expect(step(m,24000,{name:'A',hull:3})).toEqual([]);
    for(let t=25000;t<=42000;t+=1000)step(m,t,{name:'A',hull:3});
    expect(step(m,43000,{name:'B',hull:3})).toEqual([]);
    for(let t=44000;t<=61000;t+=1000)step(m,t,{name:'B',hull:3});
    step(m,62000,{name:'B'});
    expect(step(m,63000,{name:'B',hull:3})).toEqual([]);
  });
  it('announces measured deterioration only after multiple losses',()=>{
    const m=new ContextMonitor();
    expect(step(m,0,{hull:95})).toEqual([]);
    expect(step(m,1000,{hull:88})).toEqual([]);
    expect(step(m,2000,{hull:82})).toEqual(['hull_deteriorating']);
    expect(step(m,3000,{hull:70})).toEqual([]);
    m.reset();step(m,0,{hull:90});
    expect(step(m,1000,{hull:50})).toEqual([]);
    expect(step(m,2000,{hull:50})).toEqual([]);
  });
  it('requires observed low shields and sustained partial recovery',()=>{
    const m=new ContextMonitor();
    step(m,0,{shields:20});step(m,1000,{shields:55});step(m,2000,{shields:57});
    expect(step(m,3000,{shields:35})).toEqual([]);
    step(m,4000,{shields:60});step(m,5000,{shields:61});step(m,6000,{shields:65});
    expect(step(m,7000,{shields:70})).toEqual(['shields_recovering']);
    expect(step(m,8000,{shields:80})).toEqual([]);
  });
  it('does not fabricate recovery across missing values or at full recharge',()=>{
    const m=new ContextMonitor();
    step(m,0,{shields:15});step(m,1000,{});step(m,2000,{shields:60});step(m,3000,{shields:60});step(m,4000,{shields:60});
    expect(step(m,5000,{shields:60})).toEqual([]);
    m.reset();step(m,0,{shields:15});step(m,1000,{shields:80});step(m,2000,{shields:90});step(m,3000,{shields:98});
    expect(step(m,4000,{shields:99})).toEqual([]);
  });
  it('respects quiet mode, master mute and individual event mute',()=>{
    const m=new ContextMonitor();
    step(m,0,{shields:10});for(let t=1000;t<4000;t+=1000)step(m,t,{shields:60},{...defaults,chatter:'quiet'});
    expect(step(m,4000,{shields:60},{...defaults,chatter:'quiet'})).toEqual([]);
    m.reset();step(m,0,{hull:95});step(m,1000,{hull:89});
    expect(step(m,2000,{hull:80},{...defaults,mutedEvents:['hull_deteriorating']})).toEqual([]);
    m.reset();step(m,0,{hull:95});step(m,1000,{hull:89});
    expect(step(m,2000,{hull:80},{...defaults,enabled:false})).toEqual([]);
  });
});
