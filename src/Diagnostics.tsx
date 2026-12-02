import {useState,useRef} from 'react';
import {invoke,isTauri} from '@tauri-apps/api/core';
import {Capture,decodeCapture,MAX_BYTES,type Sample} from './lib/capture';
import {fields,type Coverage} from './lib/telemetry-coverage';
export interface DiagnosticsState { frames:number; empty:number; attempts:number; lastFrame:number|null; reason:string; coverage:Coverage; }
export default function Diagnostics({stats,capture,onStart,onStop,onReplay,onStopReplay,onResetCoverage,onSaved,onDiscard,replaying,updatePending}:{
  stats:DiagnosticsState; capture:Capture; onStart:()=>void; onStop:()=>void; onReplay:(samples:Sample[])=>void; onStopReplay:()=>void; onResetCoverage:()=>void; onSaved:(snapshot:Sample[])=>void; onDiscard:()=>void; replaying:boolean; updatePending:boolean;
}) {
  const file=useRef<HTMLInputElement>(null);
  const [message,setMessage]=useState('');
  const [saving,setSaving]=useState(false);
  const pending=useRef(false);
  async function saveFile(kind:'recording'|'coverage',data:string,snapshot?:Sample[]){
    if(pending.current)return;
    pending.current=true;setSaving(true);
    try{
      if(!isTauri())throw Error('Use the native Windows app to save diagnostics.');
      const saved=await invoke<boolean>('export_diagnostics',{kind,data});
      if(saved&&kind==='recording'&&snapshot)onSaved(snapshot);
      setMessage(saved?'Export saved.':'Save cancelled.');
    }catch(error){setMessage(String(error));}finally{pending.current=false;setSaving(false);}
  }
  function save() {
    void saveFile('recording',capture.encode(),capture.samples);
  }
  function exportCoverage(){
    const report={format:'sentinel-field-coverage',version:1,frames:stats.coverage.frames,fields:Object.fromEntries(fields.map(f=>[f,stats.coverage.counts[f]??0]))};
    void saveFile('coverage',JSON.stringify(report,null,2));
  }
  async function load(f:File) {
    try { if(f.size>MAX_BYTES)throw new Error('Recording exceeds 8 MiB'); const samples=decodeCapture(await f.text()); onReplay(samples); setMessage('Replay started. Live telemetry is isolated.'); }
    catch(e){setMessage(e instanceof Error?e.message:String(e));}
  }
  return <section className="panel settings-panel">
    <div className="panel-title">TELEMETRY DIAGNOSTICS</div>
    <p className="hint">Local endpoint: 127.0.0.1:2942. Experimental decoder; game compatibility is not verified.</p>
    <div className="metric"><span>Connection attempts</span><strong>{stats.attempts}</strong></div>
    <div className="metric"><span>Vessel frames received</span><strong>{stats.frames}</strong></div>
    <div className="metric"><span>Frames without vessel</span><strong>{stats.empty}</strong></div>
    <div className="metric"><span>Last frame</span><strong>{stats.lastFrame===null?'None':new Date(stats.lastFrame).toLocaleTimeString()}</strong></div>
    <p className="hint" role="status">{stats.reason}</p>
    <div className="panel-title">LIVE DECODED FIELD COVERAGE</div>
    <p className="hint">Session-wide counts from native live vessel frames only; simulation and replay are excluded. Presence does not validate field semantics or units.</p>
    {fields.map(field=><div key={field} className="metric"><span>{field}</span><strong>{stats.coverage.frames===0?'Awaiting data':(stats.coverage.counts[field]??0)+' / '+stats.coverage.frames}</strong></div>)}
    <div className="actions"><button disabled={saving||!stats.coverage.frames} onClick={exportCoverage}>EXPORT COVERAGE</button><button disabled={!stats.coverage.frames} onClick={onResetCoverage}>RESET COVERAGE</button></div>
    <p className="hint">Coverage export includes counts only, not ship names or telemetry values.</p>
    <p className="hint">Incoming radar lock and missile detection: no verified mapping. Automatic warnings disabled.</p>
    <div className="panel-title">LOCAL RECORDING & REPLAY</div>
    <p className="hint">Opt-in recording stores decoded ship data in memory only, up to 30 minutes or 18,000 samples. Export saves a JSON file locally. No upload. Recording includes vessel names and system values. Replay uses simulated alerts.</p>
    <p>{capture.active?'Recording':'Not recording'} / {capture.samples.length} samples / {(capture.bytes/1024/1024).toFixed(2)} MiB{capture.stopReason?' / '+capture.stopReason:''}{capture.saved?' / SAVED':''}</p>
    <div className="actions">
      <button disabled={saving||updatePending||replaying||(!capture.active&&capture.samples.length>0)} onClick={capture.active?onStop:onStart}>{capture.active?'STOP RECORDING':'START RECORDING'}</button>
      <button disabled={saving||!capture.samples.length||capture.active} onClick={save}>EXPORT JSON</button>
      <button disabled={saving||updatePending||capture.active||replaying} onClick={()=>file.current?.click()}>IMPORT & REPLAY</button>
      {replaying&&<button onClick={onStopReplay}>STOP REPLAY</button>}
    </div>
    <div className="actions"><button disabled={saving||capture.active||!capture.samples.length} onClick={()=>{if(window.confirm('Discard this recording from memory? Export it first if needed.'))onDiscard();}}>DISCARD RECORDING</button></div>
    <p className="hint">After exporting, discard the in-memory copy before starting a new recording. Recording is capped at 8 MiB.</p>
    <input ref={file} type="file" accept=".json,application/json" hidden onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(f)void load(f);}}/>
    <p role="status" className="hint">{message}</p>
  </section>;
}
