import type { Chatter, EventId, Persona, Settings } from './types';
import { eventIds } from './events';

export const defaults: Settings = { persona: 'redline', chatter: 'balanced', volume: 0.8, enabled: true, mutedEvents: [] };
const personas: Persona[] = ['redline', 'military'];
const chatter: Chatter[] = ['quiet', 'balanced', 'talkative'];

export function vesselKey(ship: {name?:string;className?:string}|null):string|undefined {
  const name=ship?.className||ship?.name;
  return typeof name==='string'&&name.length>0&&name.length<=200?name:undefined;
}
export function normalizeProfiles(raw:unknown):Record<string,EventId[]> {
  if(!raw||typeof raw!=='object'||Array.isArray(raw))return {};
  return Object.fromEntries(Object.entries(raw).slice(0,100).filter(([key,ids])=>key.length>0&&key.length<=200&&Array.isArray(ids)).map(([key,ids])=>[key,[...new Set((ids as unknown[]).filter((x):x is EventId=>typeof x==='string'&&eventIds.includes(x as EventId)))]]));
}
export function shipSettings(settings:Settings,ship:{name?:string;className?:string}|null):Settings {
  const key=vesselKey(ship);
  const local=key&&settings.shipProfiles&&Object.hasOwn(settings.shipProfiles,key)?settings.shipProfiles[key]:[];
  return {...settings,mutedEvents:[...new Set([...settings.mutedEvents,...local])]};
}
export function normalizeSettings(value: unknown): Settings {
  if (!value || typeof value !== 'object') return { ...defaults };
  const raw = value as Partial<Settings>;
  if (raw.persona !== undefined && !personas.includes(raw.persona)) return { ...defaults };
  if (raw.volume !== undefined && (typeof raw.volume !== 'number' || !Number.isFinite(raw.volume) || raw.volume < 0 || raw.volume > 1)) return { ...defaults };
  return {
    persona: personas.includes(raw.persona as Persona) ? raw.persona! : defaults.persona,
    chatter: chatter.includes(raw.chatter as Chatter) ? raw.chatter! : defaults.chatter,
    volume: typeof raw.volume === 'number' ? raw.volume : defaults.volume,
    enabled: typeof raw.enabled === 'boolean' ? raw.enabled : defaults.enabled,
    ...(typeof raw.audioDevice === 'string' && raw.audioDevice.length > 0 && raw.audioDevice.length <= 512 ? {audioDevice:raw.audioDevice} : {}),
    ...(typeof raw.warningVolume === 'number' && Number.isFinite(raw.warningVolume) && raw.warningVolume >= 0 && raw.warningVolume <= 1 ? {warningVolume:raw.warningVolume} : {}),
    ...(raw.warningRepeat === 'once' || raw.warningRepeat === 'repeat' ? {warningRepeat:raw.warningRepeat} : {}),
    ...(raw.shipProfiles&&typeof raw.shipProfiles==='object'?{shipProfiles:normalizeProfiles(raw.shipProfiles)}:{}),
    mutedEvents: Array.isArray(raw.mutedEvents) ? raw.mutedEvents.filter((x): x is EventId => eventIds.includes(x)) : [],
  };
}
const storageKey = 'redline-sentinel-settings-v1';
export function loadSettings(): Settings {
  try { return normalizeSettings(JSON.parse(localStorage.getItem(storageKey) || 'null')); }
  catch { return { ...defaults }; }
}
export function saveSettings(value: Settings) {
  try { localStorage.setItem(storageKey, JSON.stringify(value)); } catch { /* storage may be disabled */ }
}
