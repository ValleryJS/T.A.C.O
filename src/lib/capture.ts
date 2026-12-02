import type { ShipState } from './types';
export type Sample = { at: number; state: ShipState | null };
export const MAX_SAMPLES = 18000;
export const MAX_BYTES = 8 * 1024 * 1024;
export const MAX_DURATION = 30 * 60 * 1000;
const envelopeBytes = new TextEncoder().encode(JSON.stringify({format:'sentinel-telemetry',version:1,samples:[]})).length;
export type CaptureStop = 'manual' | 'duration' | 'samples' | 'size' | 'invalid-clock' | null;
const numeric = ['speed','shields','hull','hydrogen','quantumFuel','boostReserve'] as const;
export function sanitizeState(value: unknown): ShipState {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid ship state');
  const v = value as Record<string, unknown>;
  if (typeof v.timestamp !== 'number' || !Number.isSafeInteger(v.timestamp) || v.timestamp < 0) throw new Error('Invalid timestamp');
  const s: ShipState = {timestamp: v.timestamp};
  for (const k of numeric) { const n = v[k]; if (typeof n === 'number' && Number.isFinite(n) && n >= 0 && (k === 'speed' || n <= 100)) s[k] = n; }
  for (const k of ['radarAltitude','verticalSpeed','atmosphericDensity'] as const) { const n=v[k]; if(typeof n==='number'&&Number.isFinite(n)&&Math.abs(n)<1e9) s[k]=n; }
  for (const k of ['radarAnnunciator','missileAnnunciator','hitAnnunciator'] as const) { const n=v[k]; if(typeof n==='number'&&Number.isInteger(n)&&n>=1&&n<=6)s[k]=n; }
  for (const k of ['name','className','manufacturer'] as const) if (typeof v[k] === 'string') s[k] = v[k].slice(0,200);
  for (const k of ['isLanded','powerOn','boostCritical','coolingWarning','proximityWarning'] as const) if (typeof v[k] === 'boolean') s[k] = v[k];
  if (v.landingGear === 'deployed' || v.landingGear === 'retracted' || v.landingGear === 'moving') s.landingGear = v.landingGear;
  if (v.vtol === 'deployed' || v.vtol === 'retracted' || v.vtol === 'moving') s.vtol = v.vtol;
  if (v.masterMode === 'NAV' || v.masterMode === 'SCM' || v.masterMode === 'STEALTH') s.masterMode = v.masterMode;
  return s;
}
export class Capture {
  samples: Sample[] = [];
  active = false;
  private startAt = 0;
  bytes = envelopeBytes;
  stopReason: CaptureStop = null;
  saved = false;
  constructor(private readonly maxBytes=MAX_BYTES) {}
  start(now: number) {
    this.samples=[];this.bytes=envelopeBytes;this.startAt=now;this.stopReason=null;this.saved=false;
    this.active=Number.isFinite(now);
    if(!this.active)this.stopReason='invalid-clock';
  }
  discard() { if(this.active)return;this.samples=[];this.bytes=envelopeBytes;this.stopReason=null;this.saved=false; }
  markSaved(snapshot:Sample[]) { if(!this.active&&snapshot===this.samples)this.saved=true; }
  stop(reason:Exclude<CaptureStop,null>='manual') { if(this.active){this.active=false;this.stopReason=reason;} }
  expire(now:number) {
    if(!this.active)return;
    if(!Number.isFinite(now)||now<this.startAt)this.stop('invalid-clock');
    else if(now-this.startAt>=MAX_DURATION)this.stop('duration');
  }
  add(state: ShipState | null, now: number) {
    this.expire(now);
    if(!this.active)return;
    if(this.samples.length>=MAX_SAMPLES){this.stop('samples');return;}
    const at=Math.max(this.samples.at(-1)?.at??0,Math.round(now-this.startAt));
    let cleaned:ShipState|null;
    try{cleaned=state?sanitizeState(state):null;}catch{return;}
    // Keep a single explicit boundary rather than filling the recording with empty frames.
    if(cleaned===null&&this.samples.at(-1)?.state===null)return;
    const sample={at,state:cleaned};
    const bytes=new TextEncoder().encode(JSON.stringify(sample)).length+(this.samples.length?1:0);
    if(this.bytes+bytes>this.maxBytes){this.stop('size');return;}
    this.samples.push(sample);this.bytes+=bytes;
    if(this.samples.length>=MAX_SAMPLES)this.stop('samples');
  }
  encode() { return JSON.stringify({format:'sentinel-telemetry',version:1,samples:this.samples}); }
}
export function decodeCapture(text: string): Sample[] {
  if (new TextEncoder().encode(text).length > MAX_BYTES) throw new Error('Recording exceeds 8 MiB');
  const v = JSON.parse(text);
  if (!v || v.format !== 'sentinel-telemetry' || v.version !== 1 || !Array.isArray(v.samples) || v.samples.length === 0 || v.samples.length > MAX_SAMPLES) throw new Error('Unsupported or empty recording');
  let last = 0;
  return v.samples.map((sample: unknown) => {
    if (!sample || typeof sample !== 'object') throw new Error('Invalid sample');
    const s = sample as Record<string,unknown>;
    if (typeof s.at !== 'number' || !Number.isSafeInteger(s.at) || s.at < last || s.at > MAX_DURATION) throw new Error('Invalid sample timing');
    last = s.at;
    return {at:s.at,state:s.state === null ? null : sanitizeState(s.state)};
  });
}
