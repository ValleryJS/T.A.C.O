import type { Announcement, EventId, Settings, ShipState } from './types';

import { eventCatalog } from './events';

function validPercent(value: unknown): value is number { return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100; }

// Shield and hull percentages are normalized to 0..100 by the native bridge.
export function evaluate(previous: ShipState | null, current: ShipState, settings: Settings): Announcement[] {
  if (!previous || !settings.enabled) return [];
  if (previous.name && current.name && previous.name !== current.name) return [];
  const result: Announcement[] = [];
  function add(id: EventId) {
    const event = eventCatalog[id];
    if (settings.mutedEvents.includes(id) || (settings.chatter === 'quiet' && event.priority === 'routine') || (event.talkativeOnly && settings.chatter !== 'talkative')) return;
    result.push({ id, priority: event.priority, text: event.lines[settings.persona === 'redline' ? 0 : 1], at: current.timestamp });
  }
  function threshold(field: 'shields' | 'hull' | 'hydrogen' | 'quantumFuel', low: EventId, critical?: EventId) {
    const old = previous![field]; const next = current[field];
    if (!validPercent(old) || !validPercent(next)) return;
    // Crossing, rather than a steady low value, triggers a warning.
    if (critical && old > 10 && next <= 10) add(critical);
    else if (old > 25 && next <= 25) add(low);
  }
  threshold('shields','shields_low','shields_critical');
  threshold('hull','hull_low','hull_critical');
  threshold('hydrogen','fuel_low','fuel_critical');
  threshold('quantumFuel','quantum_fuel_low','quantum_fuel_critical');
  if (validPercent(previous.shields) && validPercent(current.shields) && previous.shields < 99 && current.shields >= 99) add('shields_recharged');
  if (typeof previous.powerOn === 'boolean' && typeof current.powerOn === 'boolean' && previous.powerOn !== current.powerOn) add(current.powerOn ? 'power_on' : 'power_off');
  if (previous.landingGear && current.landingGear && previous.landingGear !== current.landingGear) {
    if (current.landingGear === 'deployed') add('gear_down');
    if (current.landingGear === 'retracted') add('gear_up');
  }
  if (typeof previous.isLanded === 'boolean' && typeof current.isLanded === 'boolean' && previous.isLanded !== current.isLanded) add(current.isLanded ? 'landed' : 'flight');
  if (previous.masterMode && current.masterMode && previous.masterMode !== current.masterMode) {
    if (current.masterMode === 'NAV') add('nav');
    if (current.masterMode === 'SCM') add('scm');
    if (current.masterMode === 'STEALTH') add('stealth');
  }
  if(previous.vtol&&current.vtol&&previous.vtol!==current.vtol){
    if(current.vtol==='deployed')add('vtol_on');
    if(current.vtol==='retracted')add('vtol_off');
  }
  if(previous.boostCritical===false&&current.boostCritical===true)add('boost_critical');
  if(previous.coolingWarning===false&&current.coolingWarning===true)add('cooling_warning');
  if(previous.proximityWarning===false&&current.proximityWarning===true)add('proximity_warning');
  return result.sort((a,b) => ({ critical: 0, caution: 1, routine: 2 })[a.priority] - ({ critical: 0, caution: 1, routine: 2 })[b.priority]);
}
