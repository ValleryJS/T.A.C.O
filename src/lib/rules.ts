import type { Announcement, EventId, Priority, Settings, ShipState } from './types';

const lines: Record<EventId, [string, string]> = {
  power_on: ['Ship power online.', 'Power systems online.'],
  power_off: ['Ship power offline.', 'Power systems offline.'],
  gear_down: ['Landing gear deployed.', 'Landing gear deployed.'],
  gear_up: ['Landing gear retracted.', 'Landing gear retracted.'],
  flight: ['Airborne.', 'Flight confirmed.'], landed: ['Touchdown.', 'Landing confirmed.'],
  nav: ['Navigation mode.', 'Navigation mode engaged.'], scm: ['Combat mode.', 'Standard combat mode engaged.'],
  fuel_low: ['Hydrogen is running low.', 'Caution. Low hydrogen fuel.'],
  shields_low: ['Shields are getting low.', 'Caution. Shield integrity low.'],
  shields_critical: ['Shields critical.', 'Warning. Shield integrity critical.'],
  hull_low: ['Hull integrity is low.', 'Caution. Hull integrity low.'],
  hull_critical: ['Critical hull damage.', 'Warning. Critical hull integrity.'],
};

// Shield and hull percentages are normalized to 0..100 by the native bridge.
export function evaluate(previous: ShipState | null, current: ShipState, settings: Settings): Announcement[] {
  if (!previous || !settings.enabled) return [];
  if (previous.name && current.name && previous.name !== current.name) return [];
  const result: Announcement[] = [];
  function add(id: EventId, priority: Priority) {
    if (settings.mutedEvents.includes(id) || (settings.chatter === 'quiet' && priority === 'routine')) return;
    result.push({ id, priority, text: lines[id][settings.persona === 'redline' ? 0 : 1], at: current.timestamp });
  }
  function threshold(field: 'shields' | 'hull' | 'hydrogen', low: EventId, critical?: EventId) {
    const old = previous![field]; const next = current[field];
    if (old === undefined || next === undefined || !Number.isFinite(old) || !Number.isFinite(next)) return;
    // Crossing, rather than a steady low value, triggers a warning.
    if (critical && old > 10 && next <= 10) add(critical, 'critical');
    else if (old > 25 && next <= 25) add(low, 'caution');
  }
  threshold('shields','shields_low','shields_critical');
  threshold('hull','hull_low','hull_critical');
  threshold('hydrogen','fuel_low');
  if (typeof previous.powerOn === 'boolean' && typeof current.powerOn === 'boolean' && previous.powerOn !== current.powerOn) add(current.powerOn ? 'power_on' : 'power_off','routine');
  if (previous.landingGear && current.landingGear && previous.landingGear !== current.landingGear) {
    if (current.landingGear === 'deployed') add('gear_down','routine');
    if (current.landingGear === 'retracted') add('gear_up','routine');
  }
  if (typeof previous.isLanded === 'boolean' && typeof current.isLanded === 'boolean' && previous.isLanded !== current.isLanded) add(current.isLanded ? 'landed' : 'flight','routine');
  if (previous.masterMode && current.masterMode && previous.masterMode !== current.masterMode) {
    if (current.masterMode === 'NAV') add('nav','routine');
    if (current.masterMode === 'SCM') add('scm','routine');
  }
  return result.sort((a,b) => ({ critical: 0, caution: 1, routine: 2 })[a.priority] - ({ critical: 0, caution: 1, routine: 2 })[b.priority]);
}
