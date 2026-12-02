import { useEffect, useRef, useState } from 'react';
import { isTauri } from '@tauri-apps/api/core';
import { listAudioDevices, previewWarningTone, type ToneId } from './lib/native-audio';
import type { VoicePlayer, PreviewStatus } from './lib/speech';
import type { Settings } from './lib/types';

const tones: {id:ToneId;label:string;description:string}[]=[
  {id:'radar_lock',label:'Radar lock',description:'Repeating electronic lock warning.'},
  {id:'missile_incoming',label:'Incoming missile',description:'Rapid pulsing threat alarm.'},
];
export default function AudioPanel({player,settings,onDevice,onVolume,enabled,replaying}:{player:VoicePlayer;settings:Settings;onDevice:(v:string|undefined)=>void;onVolume:(v:number)=>void;enabled:boolean;replaying:boolean}){
  const [devices,setDevices]=useState<string[]>([]);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState('');
  const [current,setCurrent]=useState<ToneId|null>(null);
  const [status,setStatus]=useState('Ready for manual test.');
  const generation=useRef(0);
  const request=useRef(0);
  const desktop=isTauri();
  async function refresh(){
    const token=++request.current;setLoading(true);setError('');
    try{const names=await listAudioDevices();if(token===request.current)setDevices(names);}
    catch(e){if(token===request.current)setError(String(e));}
    finally{if(token===request.current)setLoading(false);}
  }
  useEffect(()=>{if(desktop)void refresh();return()=>{request.current++;generation.current++;player.stopPreview();};},[player,desktop]);
  useEffect(()=>{if(replaying||!enabled)player.stopPreview();},[replaying,enabled,player]);
  function play(id:ToneId){
    if(!enabled||replaying||!desktop)return;
    const token=++generation.current;
    const report=(value:PreviewStatus)=>{
      if(token!==generation.current)return;
      setCurrent(value==='playing'||value==='loading'?id:null);
      setStatus(value==='loading'?'Preparing native audio...':value==='playing'?'Playing warning tone.':value==='unavailable'?'Audio unavailable. Check the selected output and Windows sound settings.':value==='cancelled'?'Preview stopped.':'Preview ended.');
    };
    if(!player.previewEffect(cb=>previewWarningTone(id,settings,cb),report))setStatus('Live announcements are busy. Try again when idle.');
  }
  return <>
    <div className="section-title">AUDIO OUTPUT <span>NATIVE PLAYBACK</span></div>
    <div className="panel settings-panel voice-library">
      <div className="voice-library-filters"><label>Output device<select value={settings.audioDevice??''} disabled={!desktop||loading} onChange={e=>{player.stopPreview();onDevice(e.target.value||undefined);}}>
        <option value="">Windows default</option>
        {settings.audioDevice&&!devices.includes(settings.audioDevice)&&<option value={settings.audioDevice}>{settings.audioDevice} (unavailable)</option>}
        {devices.map(name=><option key={name} value={name}>{name}</option>)}
      </select></label></div>
      <div className="actions"><button disabled={!desktop||loading} onClick={()=>void refresh()}>{loading?'REFRESHING':'REFRESH DEVICES'}</button></div>
      {error&&<p className="hint" role="alert">{error}</p>}
      <p className="hint">Native playback routes bundled recordings and warning tones to the selected device. Missing recordings use local system speech, which follows Windows' own audio routing. A device change applies to the next playback.</p>
    </div>
    <div className="section-title">COCKPIT WARNING TONES <span>MANUAL TESTS</span></div>
    <div className="panel settings-panel voice-library">
      <p className="hint">Original fighter-style sounds. Live radar lock and missile detection are not verified; these buttons only play test sounds.</p>
      <label htmlFor="warning-volume">Warning tone volume <span>{Math.round((settings.warningVolume??0.45)*100)}%</span></label>
      <input id="warning-volume" type="range" min="0" max="1" step="0.05" value={settings.warningVolume??0.45} onChange={e=>{player.stopPreview();onVolume(Number(e.target.value));}}/>
      {tones.map(t=><div key={t.id} className="voice-library-row"><span className="severity caution">TEST</span><div><strong>{t.label}</strong><p>{t.description}</p></div><button disabled={!desktop||!enabled||replaying} onClick={()=>play(t.id)}>{current===t.id?'REPLAY':'PLAY'}</button></div>)}
      <div className="voice-preview-status"><p role="status">{!desktop?'Native desktop application required.':!enabled?'Audio is muted.':replaying?'Stop telemetry replay before testing.':status}</p><button disabled={current===null} onClick={()=>player.stopPreview()}>STOP</button></div>
    </div>
  </>;
}
