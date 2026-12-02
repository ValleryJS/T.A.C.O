import type { EventId, Priority } from './types';

interface EventDefinition {
  label: string;
  priority: Priority;
  lines: readonly [redline:string,military:string];
  talkativeOnly?: boolean;
}

// One source of truth for event controls, priority and both offline voice packs.
export const eventCatalog: Record<EventId, EventDefinition> = {
  power_on: {label:'Ship power online',priority:'routine',lines:['Ship power online.','Power systems online.']},
  power_off: {label:'Ship power offline',priority:'routine',lines:['Ship power offline.','Power systems offline.']},
  gear_down: {label:'Gear deployed',priority:'routine',lines:['Landing gear deployed.','Landing gear deployed.']},
  gear_up: {label:'Gear retracted',priority:'routine',lines:['Landing gear retracted.','Landing gear retracted.']},
  flight: {label:'Takeoff',priority:'routine',lines:['Airborne.','Flight confirmed.']},
  landed: {label:'Landing',priority:'routine',lines:['Touchdown.','Landing confirmed.']},
  nav: {label:'Navigation mode',priority:'routine',lines:['Navigation mode.','Navigation mode engaged.']},
  scm: {label:'Combat mode',priority:'routine',lines:['Combat mode.','Standard combat mode engaged.']},
  stealth: {label:'Stealth mode',priority:'routine',lines:['Stealth mode.','Stealth mode engaged.']},
  fuel_low: {label:'Low hydrogen',priority:'caution',lines:['Hydrogen is running low.','Caution. Low hydrogen fuel.']},
  fuel_critical: {label:'Critical hydrogen',priority:'critical',lines:['Hydrogen fuel critical.','Warning. Critical hydrogen fuel level.']},
  quantum_fuel_low: {label:'Low quantum fuel',priority:'caution',lines:['Quantum fuel is running low.','Caution. Low quantum fuel.']},
  quantum_fuel_critical: {label:'Critical quantum fuel',priority:'critical',lines:['Quantum fuel critical.','Warning. Critical quantum fuel level.']},
  shields_low: {label:'Low shields',priority:'caution',lines:['Shields are getting low.','Caution. Shield integrity low.']},
  shields_critical: {label:'Critical shields',priority:'critical',lines:['Shields critical.','Warning. Shield integrity critical.']},
  shields_recharged: {label:'Shields recharged',priority:'routine',talkativeOnly:true,lines:['Shields recharged.','Shield charge restored.']},
  hull_low: {label:'Low hull',priority:'caution',lines:['Hull integrity is low.','Caution. Hull integrity low.']},
  hull_deteriorating: {label:'Deteriorating hull',priority:'caution',lines:['Hull integrity is dropping.','Caution. Hull integrity declining.']},
  hull_still_critical: {label:'Sustained critical hull',priority:'critical',lines:['Hull integrity remains critical.','Warning. Hull integrity remains critical.']},
  shields_still_critical: {label:'Sustained critical shields',priority:'critical',lines:['Shields are still critical.','Warning. Shield charge remains critical.']},
  shields_recovering: {label:'Shield recovery',priority:'routine',lines:['Shields are recovering.','Shield charge recovering.']},
  hull_critical: {label:'Critical hull',priority:'critical',lines:['Critical hull damage.','Warning. Critical hull integrity.']},
  vtol_on: {label:'VTOL deployed',priority:'routine',lines:['VTOL engaged.','Vertical lift configuration engaged.']},
  vtol_off: {label:'VTOL retracted',priority:'routine',lines:['VTOL retracted.','Standard flight configuration restored.']},
  boost_critical: {label:'Critical boost reserve',priority:'caution',lines:['Boost reserve is critical.','Caution. Boost reserve critical.']},
  cooling_warning: {label:'Cooling warning',priority:'caution',lines:['Cooling system warning.','Caution. Cooling system warning.']},
  proximity_warning: {label:'Proximity warning',priority:'caution',lines:['Proximity warning.','Caution. Proximity warning.']},
};
export const eventIds = Object.keys(eventCatalog) as EventId[];
export const warningPairs: ReadonlyArray<readonly [EventId,EventId]> = [
  ['shields_low','shields_critical'],['hull_low','hull_critical'],
  ['fuel_low','fuel_critical'],['quantum_fuel_low','quantum_fuel_critical'],
];
