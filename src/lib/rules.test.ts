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
