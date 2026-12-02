import { describe, expect, it } from 'vitest';
import { evaluate } from './rules';
import { defaults } from './settings';
import type { ShipState } from './types';
const state = (p: Partial<ShipState>): ShipState => ({ timestamp: 10000, ...p });
describe('ship announcements', () => {
  it('does not announce initial state', () => expect(evaluate(null, state({ shields: 3 }), defaults)).toEqual([]));
  it('announces shield danger only on crossing critical threshold', () => {
    expect(evaluate(state({ shields: 27 }), state({ shields: 9 }), defaults).map(x => x.id)).toEqual(['shields_critical']);
    expect(evaluate(state({ shields: 9 }), state({ shields: 8 }), defaults)).toEqual([]);
  });
  it('does not mistake missing telemetry for zero', () => expect(evaluate(state({ hull: 80 }), state({}), defaults)).toEqual([]));
  it('respects disabled events', () => expect(evaluate(state({ landingGear: 'retracted' }), state({ landingGear: 'deployed' }), { ...defaults, mutedEvents: ['gear_down'] })).toEqual([]));
  it('keeps quiet mode to warnings', () => expect(evaluate(state({ powerOn: false }), state({ powerOn: true }), { ...defaults, chatter: 'quiet' })).toEqual([]));
  it('detects gear transitions', () => expect(evaluate(state({ landingGear: 'retracted' }), state({ landingGear: 'deployed' }), defaults).map(x => x.id)).toEqual(['gear_down']));
  it('warns when shields first cross the critical threshold', () => expect(evaluate(state({ shields: 11 }), state({ shields: 9 }), defaults).map(x => x.id)).toEqual(['shields_critical']));
  it('does not repeat while shields remain critical', () => expect(evaluate(state({ shields: 9 }), state({ shields: 8 }), defaults)).toEqual([]));
});

describe('telemetry session boundaries', () => {
  it('does not announce changes between named vessels', () => expect(evaluate(state({ name: 'Hornet', hull: 100 }), state({ name: 'Gladius', hull: 5 }), defaults)).toEqual([]));
  it('does not turn absent boolean values into power or landing events', () => expect(evaluate(state({ powerOn: true, isLanded: false }), state({ powerOn: null, isLanded: null } as unknown as Partial<ShipState>), defaults)).toEqual([]));
  it('still recognizes explicit false values', () => expect(evaluate(state({ powerOn: true }), state({ powerOn: false }), defaults).map(x => x.id)).toEqual(['power_off']));
});

describe('expanded fuel and flight events', () => {
  it('announces hydrogen and quantum fuel at low and critical thresholds', () => {
    expect(evaluate(state({hydrogen:40,quantumFuel:50}),state({hydrogen:25,quantumFuel:24}),defaults).map(x=>x.id)).toEqual(['fuel_low','quantum_fuel_low']);
    expect(evaluate(state({hydrogen:24,quantumFuel:24}),state({hydrogen:10,quantumFuel:9}),defaults).map(x=>x.id)).toEqual(['fuel_critical','quantum_fuel_critical']);
  });
  it('prioritizes critical fuel over routine and low warnings', () => {
    expect(evaluate(state({hydrogen:60,quantumFuel:60,masterMode:'NAV'}),state({hydrogen:5,quantumFuel:20,masterMode:'SCM'}),defaults).map(x=>x.id)).toEqual(['fuel_critical','quantum_fuel_low','scm']);
  });
  it('does not warn for absent, invalid or out-of-range percentages', () => {
    for(const n of [undefined,NaN,Infinity,-1,101]) {
      expect(evaluate(state({hydrogen:90,quantumFuel:90}),state({hydrogen:n,quantumFuel:n}),defaults)).toEqual([]);
    }
    expect(evaluate(state({}),state({quantumFuel:0}),defaults)).toEqual([]);
  });
  it('announces stealth only on an observed mode transition', () => {
    expect(evaluate(state({masterMode:'NAV'}),state({masterMode:'STEALTH'}),defaults).map(x=>x.id)).toEqual(['stealth']);
    expect(evaluate(state({}),state({masterMode:'STEALTH'}),defaults)).toEqual([]);
  });
  it('distinguishes talkative mode from balanced and quiet', () => {
    for(const chatter of ['balanced','quiet'] as const)expect(evaluate(state({shields:90}),state({shields:100}),{...defaults,chatter})).toEqual([]);
    expect(evaluate(state({shields:90}),state({shields:99}),{...defaults,chatter:'talkative'}).map(x=>x.id)).toEqual(['shields_recharged']);
    expect(evaluate(state({shields:99}),state({shields:100}),{...defaults,chatter:'talkative'})).toEqual([]);
  });
  it('respects muting and quiet mode for new warnings', () => {
    expect(evaluate(state({hydrogen:50,quantumFuel:50}),state({hydrogen:9,quantumFuel:9}),{...defaults,chatter:'quiet',mutedEvents:['fuel_critical']}).map(x=>x.id)).toEqual(['quantum_fuel_critical']);
  });
});

it('recognizes explicit new system transitions but not ambiguous radar/missile indicators',()=>{
  expect(evaluate(state({vtol:'retracted',boostCritical:false,coolingWarning:false,proximityWarning:false}),state({vtol:'deployed',boostCritical:true,coolingWarning:true,proximityWarning:true,radarAnnunciator:5,missileAnnunciator:6}),defaults).map(x=>x.id)).toEqual(['boost_critical','cooling_warning','proximity_warning','vtol_on']);
  expect(evaluate(state({}),state({boostCritical:true,coolingWarning:true,radarAnnunciator:5,missileAnnunciator:6}),defaults)).toEqual([]);
});
