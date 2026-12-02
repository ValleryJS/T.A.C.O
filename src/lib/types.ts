export type Persona = 'redline' | 'military';
export type Chatter = 'quiet' | 'balanced' | 'talkative';
export type Priority = 'routine' | 'caution' | 'critical';
export interface ShipState {
  name?: string; className?: string; manufacturer?: string; speed?: number; isLanded?: boolean;
  landingGear?: 'deployed' | 'retracted' | 'moving';
  powerOn?: boolean; shields?: number; hull?: number; hydrogen?: number;
  quantumFuel?: number; masterMode?: 'SCM' | 'NAV' | 'STEALTH';
  vtol?: 'deployed' | 'retracted' | 'moving';
  boostCritical?: boolean; boostReserve?: number; coolingWarning?: boolean; proximityWarning?: boolean;
  radarAltitude?: number; verticalSpeed?: number; atmosphericDensity?: number;
  radarAnnunciator?: number; missileAnnunciator?: number; hitAnnunciator?: number;
  timestamp: number;
}
export type EventId = 'power_on' | 'power_off' | 'gear_down' | 'gear_up' | 'flight' | 'landed' | 'nav' | 'scm' | 'fuel_low' | 'shields_low' | 'shields_critical' | 'hull_low' | 'hull_critical' | 'stealth' | 'fuel_critical' | 'quantum_fuel_low' | 'quantum_fuel_critical' | 'shields_recharged' | 'hull_deteriorating' | 'hull_still_critical' | 'shields_still_critical' | 'shields_recovering' | 'vtol_on' | 'vtol_off' | 'boost_critical' | 'cooling_warning' | 'proximity_warning';
export interface Announcement { id: EventId; priority: Priority; text: string; at: number; source?: 'live' | 'simulation' }
export interface Settings {
  persona: Persona; chatter: Chatter; volume: number; enabled: boolean;
  mutedEvents: EventId[];
  audioDevice?: string;
  warningVolume?: number;
  warningRepeat?: 'once' | 'repeat';
  shipProfiles?: Record<string, EventId[]>;
}
