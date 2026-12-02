import type {ShipState} from './types';
export const fields = ['name','className','manufacturer','speed','isLanded','landingGear','powerOn','shields','hull','hydrogen','quantumFuel','masterMode','vtol','boostCritical','boostReserve','coolingWarning','proximityWarning','radarAltitude','verticalSpeed','atmosphericDensity','radarAnnunciator','missileAnnunciator','hitAnnunciator'] as const;
export type Field = typeof fields[number];
export type Coverage = {frames:number;counts:Partial<Record<Field,number>>};
export function updateCoverage(previous:Coverage,frame:ShipState):Coverage{
  const counts={...previous.counts};
  for(const field of fields){
    const value=frame[field];
    if(value!==undefined&&value!==null&&(typeof value!=='number'||Number.isFinite(value)))counts[field]=(counts[field]??0)+1;
  }
  return {frames:previous.frames+1,counts};
}
