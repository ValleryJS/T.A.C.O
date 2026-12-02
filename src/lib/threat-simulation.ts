import type { ToneId } from './native-audio';
export type ThreatState = 'clear' | 'radar_lock' | 'missile_incoming';
export type RepeatMode = 'once' | 'repeat';
export interface ThreatStep { tone: ToneId | null; nextAt: number | null }
export const SIMULATION_LIMIT_MS = 30000;
export function threatStep(state:ThreatState,mode:RepeatMode,startedAt:number,lastPlayed:number|null,now:number):ThreatStep {
  if(state==='clear'||!Number.isFinite(now)||!Number.isFinite(startedAt)||now<startedAt||now-startedAt>=SIMULATION_LIMIT_MS)return {tone:null,nextAt:null};
  const interval=state==='missile_incoming'?3000:5000;
  if(lastPlayed===null)return {tone:state,nextAt:mode==='repeat'?now+interval:null};
  if(mode==='once')return {tone:null,nextAt:null};
  const nextAt=lastPlayed+interval;
  if(nextAt>=startedAt+SIMULATION_LIMIT_MS)return {tone:null,nextAt:null};
  return now>=nextAt?{tone:state,nextAt:now+interval}:{tone:null,nextAt};
}
