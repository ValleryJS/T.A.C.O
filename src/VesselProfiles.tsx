import { useState } from 'react';
import { eventCatalog,eventIds } from './lib/events';
import { vesselKey } from './lib/settings';
import type { EventId,Settings,ShipState } from './lib/types';

export default function VesselProfiles({settings,ship,onChange}:{settings:Settings;ship:ShipState|null;onChange:(profiles:Record<string,EventId[]>)=>void}){
  const profiles=settings.shipProfiles??{};
  const current=vesselKey(ship);
  const keys=[...new Set([...Object.keys(profiles),...(current?[current]:[])])].sort();
  const [selected,setSelected]=useState('');
  const key=keys.includes(selected)?selected:current??keys[0]??'';
  const muted=key&&Object.hasOwn(profiles,key)?profiles[key]:[];
  function toggle(id:EventId,checked:boolean){
    if(!key)return;
    const ids=checked?muted.filter(x=>x!==id):[...new Set([...muted,id])];
    onChange({...profiles,[key]:ids});
  }
  function remove(){if(!key)return;const next=Object.fromEntries(Object.entries(profiles).filter(([k])=>k!==key));onChange(next);}
  return <>
    <div className="section-title">VESSEL PROFILES <span>OPTIONAL OVERRIDES</span></div>
    <section className="panel settings-panel voice-library">
      <p className="hint">Mute individual announcements for a specific vessel class. Global mutes always take priority. Sentinel does not assume equipment from the vessel name.</p>
      {keys.length===0?<p>Connect to a live vessel to create its profile.</p>:<>
        <div className="voice-library-filters"><label>Vessel class or name<select value={key} onChange={e=>setSelected(e.target.value)}>{keys.map(k=><option key={k} value={k}>{k}{k===current?' (current vessel)':''}</option>)}</select></label></div>
        <p className="hint">{muted.length} vessel-specific mutes. Unavailable class identifiers fall back to the reported vessel name.</p>
        <div className="event-grid">{eventIds.map(id=><label key={id} className="switch-row"><span>{eventCatalog[id].label}{settings.mutedEvents.includes(id)&&<small>Globally muted</small>}</span><input type="checkbox" checked={!muted.includes(id)&&!settings.mutedEvents.includes(id)} disabled={settings.mutedEvents.includes(id)} onChange={e=>toggle(id,e.target.checked)}/></label>)}</div>
        <div className="actions"><button disabled={!Object.hasOwn(profiles,key)} onClick={remove}>RESET VESSEL PROFILE</button></div>
      </>}
    </section>
  </>;
}
