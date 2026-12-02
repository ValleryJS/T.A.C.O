import { useEffect, useRef, useState } from 'react';
import { AudioLines, Play, Square } from 'lucide-react';
import { eventCatalog, eventIds } from './lib/events';
import { loadVoiceManifest, type VoiceAssetStatus } from './lib/voice-assets';
import type { EventId, Persona, Priority } from './lib/types';
import type { VoicePlayer, PreviewStatus } from './lib/speech';

const names:Record<Persona,string>={redline:'REDLINE Personality',military:'Advanced Military AI'};
export default function VoiceLibrary({player,persona,enabled,replaying}:{player:VoicePlayer;persona:Persona;enabled:boolean;replaying:boolean}) {
  const [assets,setAssets]=useState<VoiceAssetStatus|null>(null);
  const [manifestFailed,setManifestFailed]=useState(false);
  useEffect(()=>{const abort=new AbortController();loadVoiceManifest(abort.signal).then(value=>{if(!abort.signal.aborted)setAssets(value);}).catch(()=>{if(!abort.signal.aborted)setManifestFailed(true);});return ()=>abort.abort();},[]);
  const [pack,setPack]=useState<Persona>(persona);
  const [filter,setFilter]=useState<Priority|'all'>('all');
  const [query,setQuery]=useState('');
  const [current,setCurrent]=useState<EventId|null>(null);
  const [message,setMessage]=useState('Select an announcement to test playback.');
  const generation=useRef(0);
  useEffect(()=>()=>{generation.current++;player.stopPreview();},[player]);
  useEffect(()=>{if(replaying)player.stopPreview();},[player,replaying]);

  function play(id:EventId) {
    if(!enabled||replaying)return;
    const token=++generation.current;
    const report=(status:PreviewStatus)=>{
      if(token!==generation.current)return;
      if(status==='loading'||status==='playing'){
        setCurrent(id);setMessage(status==='loading'?'Preparing preview...':'Preview playing: '+eventCatalog[id].label);
      }else{
        setCurrent(null);
        setMessage(status==='unavailable'?'Audio unavailable. Check Windows speech and sound settings, or add the recording.':status==='cancelled'?'Preview stopped.':'Preview ended.');
      }
    };
    if(!player.preview(id,pack,report)){setMessage('Live announcements are busy. Try again when the voice engine is idle.');}
  }
  const visible=eventIds.filter(id=>{
    const e=eventCatalog[id];
    return (filter==='all'||e.priority===filter)&&(!query||[id,e.label,e.lines[pack==='redline'?0:1]].some(v=>v.toLowerCase().includes(query.toLowerCase())));
  });
  return <>
    <div className="section-title">VOICE LIBRARY <span>{eventIds.length} EVENTS / 2 PERSONALITIES</span></div>
    <section className="panel settings-panel voice-library">
      <div className="panel-title"><AudioLines size={16}/> VOICE PREVIEW</div>
      <p className="hint">Preview either personality without changing your active voice pack. Live announcements take priority. Tests do not enter the announcement history or consume cooldowns.</p>
      <div className="choices">{(['redline','military'] as const).map(p=><button key={p} className={p===pack?'chosen':''} onClick={()=>{player.stopPreview();setPack(p);}}><strong>{names[p]}</strong><small>{assets?assets[p].size+'/'+eventIds.length+' recordings':'Recording status unavailable'}</small></button>)}</div>
      <p className="hint">{assets?assets[pack].size===eventIds.length?'All recordings bundled.':'Missing recordings use the installed Windows speech voice when available.':manifestFailed?'Recording manifest unavailable. Playback can still be tested.':'Checking bundled recordings...'}</p>
      <div className="voice-library-filters">
        <label>Search announcements<input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search..." /></label>
        <label>Priority<select value={filter} onChange={e=>setFilter(e.target.value as Priority|'all')}><option value="all">All</option><option value="routine">Routine</option><option value="caution">Caution</option><option value="critical">Critical</option></select></label>
      </div>
      <div className="voice-preview-status"><p role="status">{!enabled?'Enable voice announcements to test audio.':replaying?'Stop telemetry replay before testing audio.':message}</p><button disabled={current===null} onClick={()=>player.stopPreview()}><Square size={13}/> STOP</button></div>
      {visible.length===0&&<p className="hint">No matching announcements.</p>}
      {visible.map(id=>{const e=eventCatalog[id];return <div key={id} className="voice-library-row">
        <span className={'severity '+e.priority}>{e.priority.toUpperCase()}</span>
        <div><strong>{e.label}</strong><p>{e.lines[pack==='redline'?0:1]}</p><small>{assets?assets[pack].has(id)?'Bundled recording':'System voice fallback':'Recording status unknown'}{e.talkativeOnly?' / Talkative mode only':''}</small></div>
        <button disabled={!enabled||replaying} aria-label={'Preview '+e.label} onClick={()=>play(id)}><Play size={14}/> {current===id?'REPLAY':'PLAY'}</button>
      </div>;})}
    </section>
  </>;
}
