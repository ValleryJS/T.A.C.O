import { useEffect, useRef, useState } from 'react';
import { isTauri } from '@tauri-apps/api/core';
import { listAudioDevices, previewWarningTone, type ToneId } from './lib/native-audio';
import type { VoicePlayer } from './lib/speech';
import type { Settings } from './lib/types';
import { threatStep, SIMULATION_LIMIT_MS, type RepeatMode } from './lib/threat-simulation';

const tones: {id:ToneId;label:string;description:string}[]=[
  {id:'radar_lock',label:'Radar lock',description:'Repeating electronic lock warning.'},
  {id:'missile_incoming',label:'Incoming missile',description:'Rapid pulsing threat alarm.'},
];
export default function AudioPanel({player,settings,onDevice,onVolume,onRepeat,enabled,replaying}:{player:VoicePlayer;settings:Settings;onDevice:(v:string|undefined)=>void;onVolume:(v:number)=>void;onRepeat:(v:RepeatMode)=>void;enabled:boolean;replaying:boolean}){
  const [devices,setDevices]=useState<string[]>([]);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState('');
  const [mode,setMode]=useState<RepeatMode>(settings.warningRepeat??'once');
  const timer=useRef<ReturnType<typeof setTimeout>|null>(null);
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
  function clearTimer(){if(timer.current!==null){clearTimeout(timer.current);timer.current=null;}}
  function clearTest(message='Test cleared.') {generation.current++;clearTimer();player.stopPreview();setCurrent(null);setStatus(message);}
  useEffect(()=>{if(desktop)void refresh();return()=>{request.current++;generation.current++;clearTimer();player.stopPreview();};},[player,desktop]);
  useEffect(()=>{if(replaying||!enabled)clearTest('Test stopped.');},[replaying,enabled,player]);
  useEffect(()=>{const hidden=()=>{if(document.hidden)clearTest('Test stopped when the window was hidden.');};document.addEventListener('visibilitychange',hidden);return()=>document.removeEventListener('visibilitychange',hidden);},[player]);
  function play(id:ToneId){
    if(!enabled||replaying||!desktop)return;
    clearTest();
    const token=++generation.current;
    const startedAt=performance.now();
    let lastPlayed:number|null=null;
    let playing=false;
    const finish=(message:string)=>{if(token===generation.current)clearTest(message);};
    function tick(){
      if(token!==generation.current)return;
      const now=performance.now();
      if(now-startedAt>=SIMULATION_LIMIT_MS){finish('Simulation time limit reached.');return;}
      const step=threatStep(id,mode,startedAt,lastPlayed,now);
      if(step.tone){
        if(playing){timer.current=setTimeout(tick,250);return;}
        if(!player.idle){finish('Live announcements are busy. Test stopped.');return;}
        lastPlayed=now;playing=true;
        const accepted=player.previewEffect(cb=>previewWarningTone(id,settings,cb),value=>{
          if(token!==generation.current)return;
          if(value==='loading')setStatus('Preparing simulated warning...');
          else if(value==='playing')setStatus('Simulated warning playing.');
          else if(value==='unavailable')finish('Audio unavailable. Check the selected output and Windows sound settings.');
          else if(value==='cancelled')finish('Test interrupted by another announcement.');
          else {playing=false;if(mode==='once')finish('Preview ended.');else setStatus('Simulated threat active; waiting for next tone.');}
        });
        if(!accepted){finish('Live announcements are busy. Test stopped.');return;}
      }
      if(token!==generation.current)return;
      if(mode==='repeat'){
        timer.current=setTimeout(tick,Math.max(1,Math.min(step.nextAt??startedAt+SIMULATION_LIMIT_MS,startedAt+SIMULATION_LIMIT_MS)-performance.now()));
      }
    }
    setCurrent(id);tick();
  }
  return <>
    <div className="section-title">AUDIO OUTPUT <span>NATIVE PLAYBACK</span></div>
    <div className="panel settings-panel voice-library">
      <div className="voice-library-filters"><label>Output device<select value={settings.audioDevice??''} disabled={!desktop||loading} onChange={e=>{clearTest();onDevice(e.target.value||undefined);}}>
        <option value="">Windows default</option>
        {settings.audioDevice&&!devices.includes(settings.audioDevice)&&<option value={settings.audioDevice}>{settings.audioDevice} (unavailable)</option>}
        {devices.map(name=><option key={name} value={name}>{name}</option>)}
      </select></label></div>
      <div className="actions"><button disabled={!desktop||loading} onClick={()=>void refresh()}>{loading?'REFRESHING':'REFRESH DEVICES'}</button></div>
      {error&&<p className="hint" role="alert">{error}</p>}
      <p className="hint">Native playback routes bundled recordings and warning tones to the selected device. Missing recordings use native Windows speech, which follows the default speech output instead of the selected MP3 device. A device change applies to the next playback.</p>
    </div>
    <div className="section-title">COCKPIT WARNING TONES <span>SIMULATION ONLY</span></div>
    <div className="panel settings-panel voice-library">
      <p className="hint">Original fighter-style sounds. Live radar lock and missile detection are not verified; these buttons simulate warnings only. Repeating tests stop automatically after 30 seconds.</p>
      <label htmlFor="warning-volume">Warning tone volume <span>{Math.round((settings.warningVolume??0.45)*100)}%</span></label>
      <input id="warning-volume" type="range" min="0" max="1" step="0.05" value={settings.warningVolume??0.45} onChange={e=>{clearTest();onVolume(Number(e.target.value));}}/>
      <label>Test repetition</label><div className="segmented">{(['once','repeat'] as const).map(v=><button key={v} className={mode===v?'chosen':''} onClick={()=>{clearTest();setMode(v);onRepeat(v);}}>{v==='once'?'ONCE':'REPEAT'}</button>)}</div>
      {current&&<p className="hint" role="status">SIMULATED THREAT: {current==='radar_lock'?'RADAR LOCK':'INCOMING MISSILE'}</p>}
      {tones.map(t=><div key={t.id} className="voice-library-row"><span className="severity caution">TEST</span><div><strong>{t.label}</strong><p>{t.description}</p></div><button disabled={!desktop||!enabled||replaying} onClick={()=>play(t.id)}>{current===t.id?'RESTART':'TEST'}</button></div>)}
      <div className="voice-preview-status"><p role="status">{!desktop?'Native desktop application required.':!enabled?'Audio is muted.':replaying?'Stop telemetry replay before testing.':status}</p><button disabled={current===null} onClick={()=>clearTest()}>CLEAR</button></div>
    </div>
  </>;
}
