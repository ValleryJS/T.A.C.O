import type { ShipState } from './types';
export type Sample = { at: number; state: ShipState | null };
export const MAX_SAMPLES = 18000;
export const MAX_BYTES = 8 * 1024 * 1024;
const numeric = ['speed','shields','hull','hydrogen','quantumFuel'] as const;
export function sanitizeState(value: unknown): ShipState {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid ship state');
  const v = value as Record<string, unknown>;
  if (typeof v.timestamp !== 'number' || !Number.isSafeInteger(v.timestamp) || v.timestamp < 0) throw new Error('Invalid timestamp');
  const s: ShipState = {timestamp: v.timestamp};
  for (const k of numeric) { const n = v[k]; if (typeof n === 'number' && Number.isFinite(n) && n >= 0 && (k === 'speed' || n <= 100)) s[k] = n; }
  for (const k of ['name','manufacturer'] as const) if (typeof v[k] === 'string') s[k] = v[k].slice(0,200);
  for (const k of ['isLanded','powerOn'] as const) if (typeof v[k] === 'boolean') s[k] = v[k];
  if (v.landingGear === 'deployed' || v.landingGear === 'retracted' || v.landingGear === 'moving') s.landingGear = v.landingGear;
  if (v.masterMode === 'NAV' || v.masterMode === 'SCM' || v.masterMode === 'STEALTH') s.masterMode = v.masterMode;
  return s;
}
export class Capture {
  samples: Sample[] = [];
  active = false;
  private startAt = 0;
  start(now: number) { this.samples = []; this.startAt = now; this.active = true; }
  stop() { this.active = false; }
  add(state: ShipState | null, now: number) {
    if (!this.active) return;
    if (this.samples.length >= MAX_SAMPLES || now - this.startAt > 30 * 60 * 1000) { this.stop(); return; }
    const at = Math.max(this.samples.at(-1)?.at ?? 0, Math.round(now - this.startAt));
    this.samples.push({at, state: state ? sanitizeState(state) : null});
    if (this.samples.length >= MAX_SAMPLES) this.stop();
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
    if (typeof s.at !== 'number' || !Number.isSafeInteger(s.at) || s.at < last || s.at > 30 * 60 * 1000) throw new Error('Invalid sample timing');
    last = s.at;
    return {at:s.at,state:s.state === null ? null : sanitizeState(s.state)};
  });
}
