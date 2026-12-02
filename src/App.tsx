import { useEffect, useRef, useState } from 'react';
import { Activity, AudioLines, Bell, Cpu, Gauge, Radio, Settings2, Shield, Volume2, Wifi, WifiOff } from 'lucide-react';
import { isTauri } from '@tauri-apps/api/core';
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { check } from '@tauri-apps/plugin-updater';
import Diagnostics, {type DiagnosticsState} from './Diagnostics';
import {Capture, type Sample} from './lib/capture';
import { evaluate } from './lib/rules';
import { ContextMonitor } from './lib/context';
import { eventCatalog, eventIds } from './lib/events';
import { loadSettings, saveSettings, shipSettings } from './lib/settings';
import { VoicePlayer } from './lib/speech';
import VoiceLibrary from './VoiceLibrary';
import DesktopPanel, {useDesktop} from './DesktopPanel';
import AudioPanel from './AudioPanel';
import VesselProfiles from './VesselProfiles';
import SetupPanel from './SetupPanel';
import {updateCoverage} from './lib/telemetry-coverage';
import { nativeVoicePlayback } from './lib/native-audio';
import './voice-library.css';
import UpdatePanel from './UpdatePanel';
import { UpdateManager, type UpdateState } from './lib/update-manager';
import type { Announcement, Chatter, Persona, Settings, ShipState } from './lib/types';

type Connection = 'disconnected' | 'connecting' | 'connected' | 'simulation';
type Tab = 'overview' | 'announcements' | 'settings' | 'diagnostics' | 'voices' | 'setup';
const events = eventIds;
const demoSteps: Partial<ShipState>[] = [
  { powerOn: true, isLanded: true, landingGear: 'deployed', speed: 0, shields: 100, hull: 100, hydrogen: 83, quantumFuel: 80, masterMode: 'NAV' },
  { isLanded: false, landingGear: 'retracted', speed: 180 },
  { speed: 720, hydrogen: 24, quantumFuel: 24 },
  { shields: 24, masterMode: 'SCM' },
  { shields: 8, hull: 68 },
  { hull: 9, shields: 0, hydrogen: 8, quantumFuel: 8 },
  { shields: 100, hull: 100, hydrogen: 83, quantumFuel: 80, isLanded: true, landingGear: 'deployed', speed: 0, masterMode: 'NAV' },
];
const metric = (v?: number, suffix = '%') => typeof v !== 'number' || !Number.isFinite(v) ? '—' : `${Math.round(v)}${suffix}`;

function Metric({ label, value, danger = false }: { label: string; value: string; danger?: boolean }) {
  return <div className="metric"><span>{label}</span><strong className={danger ? 'danger' : ''}>{value}</strong></div>;
}

export default function App() {
  const [settings, setSettings] = useState<Settings>(loadSettings);
  const desktopControls=useDesktop();
  const trayMuted=desktopControls.desktop.trayMuted;
  const effectiveEnabled=settings.enabled&&!trayMuted;
  const settingsRef = useRef(settings); settingsRef.current = {...settings,enabled:effectiveEnabled};
  const [connection, setConnection] = useState<Connection>('disconnected');
  const simulation = useRef(false);
  const capture = useRef(new Capture()).current;
  const [stats,setStats] = useState<DiagnosticsState>({frames:0,empty:0,attempts:0,lastFrame:null,reason:'Waiting for connection',coverage:{frames:0,counts:{}}});
  const [,refreshCapture] = useState(0);
  const [replaying,setReplaying] = useState(false);
  const replayTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const replayGeneration = useRef(0);
  const liveConnection = useRef<Connection>('disconnected');
  const [ship, setShip] = useState<ShipState | null>(null);
  const previous = useRef<ShipState | null>(null);
  const context = useRef(new ContextMonitor()).current;
  const player = useRef<VoicePlayer | null>(null);
  if (!player.current) player.current = new VoicePlayer(() => settingsRef.current,nativeVoicePlayback);
  const [nativeReady,setNativeReady]=useState(!isTauri());
  const [nativeError,setNativeError]=useState('');
  const nativeRevision=useRef(0);
  const modeChanging=useRef(false);
  const [switching,setSwitching]=useState(false);
  const [history, setHistory] = useState<Announcement[]>([]);
  const [tab, setTab] = useState<Tab>('overview');
  const [demoIndex, setDemoIndex] = useState(0);
  const [updateState, setUpdateState] = useState<UpdateState>({ kind: 'idle' });
  const updates = useRef<UpdateManager | null>(null);
  if (!updates.current) updates.current = new UpdateManager(check,()=>isTauri()?invoke<boolean>('updater_enabled'):Promise.resolve(false));

  useEffect(() => {
    saveSettings(settings);
    if(!isTauri())return;
    const revision=Math.max(nativeRevision.current+1,Date.now()*1000);
    nativeRevision.current=revision;
    void invoke('configure_live_audio',{settings,revision}).then(()=>{
      if(nativeRevision.current===revision){setNativeReady(true);setNativeError('');}
    }).catch(error=>{if(nativeRevision.current===revision){setNativeReady(false);setNativeError(String(error));}});
  }, [settings]);
  useEffect(() => { player.current?.syncSettings(); }, [settings,trayMuted]);
  useEffect(() => {
    const manager = updates.current!;
    manager.onChange = setUpdateState;
    if (isTauri()) void manager.check();
    const timer=setInterval(()=>{if(isTauri()&&['idle','current','error'].includes(manager.state.kind))void manager.check();},6*60*60*1000);
    return () => { clearInterval(timer);manager.onChange = undefined; };
  }, []);
  useEffect(() => { const voice = player.current!; voice.onPlayed = a => setHistory(h => [a, ...h].slice(0, 60)); return () => { voice.onPlayed = undefined; voice.reset(); }; }, []);
  function applyFrame(next: ShipState, observedAt=performance.now()) {
    if (previous.current?.name && next.name && previous.current.name !== next.name) clearState();
    if(isTauri()&&!simulation.current){previous.current=next;setShip(next);return;}
    const resolved=shipSettings(settingsRef.current,next);
    const announcements = [...evaluate(previous.current, next, resolved), ...context.update(next, resolved, observedAt)];
    const rank = {critical:0,caution:1,routine:2};
    announcements.sort((a,b)=>rank[a.priority]-rank[b.priority]);
    player.current?.reconcileFrame(next);
    previous.current = next; setShip(next);
    announcements.forEach(a => player.current?.enqueue({...a,source:'simulation'}));
  }
  function clearState() { context.reset(); previous.current = null; setShip(null); player.current?.resetTelemetry(); }
  useEffect(() => {
    if (!isTauri()) return;
    let active = true;
    const off: Array<() => void> = [];
    void Promise.all([
      listen('sentinel://demo-ended',()=>{if(active&&simulation.current){simulation.current=false;clearState();setConnection(liveConnection.current);setDemoIndex(0);setNativeError('Native test ended automatically; live announcements resumed.');}}),
      listen<Announcement>('sentinel://announcement', e => {
        if(active&&((e.payload.source==='simulation')===simulation.current))setHistory(h=>[e.payload,...h].slice(0,60));
      }),
      listen<string>('sentinel://audio-error', e=>{if(active)setNativeError(e.payload);}),
      listen<ShipState>('sentinel://telemetry', e => {
        if (!active) return;
        setStats(s=>({...s,frames:s.frames+1,lastFrame:Date.now(),reason:'Vessel data received',coverage:updateCoverage(s.coverage,e.payload)}));
        if (capture.active) { capture.add(e.payload,performance.now()); refreshCapture(n=>n+1); }
        if (!simulation.current) { setConnection('connected'); applyFrame(e.payload); }
      }),
      listen('sentinel://no-vessel', () => {
        if (!active) return;
        setStats(s=>({...s,empty:s.empty+1,lastFrame:Date.now(),reason:'Stream active; no vessel'}));
        if (capture.active) { capture.add(null,performance.now()); refreshCapture(n=>n+1); }
        if (!simulation.current && previous.current) clearState();
      }),
      listen<string>('sentinel://diagnostic', e=>{if(active)setStats(s=>({...s,reason:e.payload}));}),
      listen<Connection>('sentinel://connection', e => {
        if (!active) return;
        liveConnection.current = e.payload;
        setStats(s=>({...s,attempts:s.attempts+(e.payload==='connecting'?1:0)}));
        if(e.payload==='disconnected' && capture.active){capture.add(null,performance.now());refreshCapture(n=>n+1);}
        if (simulation.current) return;
        setConnection(e.payload);
        if (e.payload === 'disconnected') clearState();
      }),
    ]).then(unsub => {
      if (!active) { unsub.forEach(fn => fn()); return; }
      off.push(...unsub);
      return invoke('start_telemetry');
    }).catch(() => { if (active && !simulation.current) setConnection('disconnected'); });
    return () => { active = false; off.forEach(fn => fn()); };
  }, []);

  useEffect(()=>{const timer=setInterval(()=>{if(capture.active){capture.expire(performance.now());if(!capture.active)refreshCapture(n=>n+1);}},1000);return()=>clearInterval(timer);},[capture]);
  useEffect(()=>()=>{replayGeneration.current++; if(replayTimer.current!==null)clearTimeout(replayTimer.current);},[]);
  async function switchSimulation(enabled:boolean):Promise<boolean>{
    if(modeChanging.current||(!nativeReady&&enabled))return false;
    modeChanging.current=true;setSwitching(true);
    try{
      // Disable native live alerts before any simulated frame can reach the player.
      if(enabled){player.current?.stopPreview();if(isTauri())await invoke('suspend_live_audio',{suspended:true});}
      clearState();
      if(!enabled&&isTauri())await invoke('suspend_live_audio',{suspended:false});
      simulation.current=enabled;
      setConnection(enabled?'simulation':liveConnection.current);
      setDemoIndex(0);
      setNativeError('');return true;
    }catch(error){setNativeError('Could not switch live/simulation mode: '+String(error));return false;}
    finally{modeChanging.current=false;setSwitching(false);}
  }
  async function stopReplay() {
    replayGeneration.current++;
    if(replayTimer.current!==null)clearTimeout(replayTimer.current);
    replayTimer.current=null;setReplaying(false);
    await switchSimulation(false);
  }
  async function startReplay(samples:Sample[]) {
    if(capture.active||updates.current?.state.kind==='installing'||updates.current?.state.kind==='installed'||modeChanging.current)return;
    if(!await switchSimulation(true))return;
    setReplaying(true);
    const generation=++replayGeneration.current;
    const origin=performance.now();
    let index=0;
    function next(){
      if(generation!==replayGeneration.current)return;
      const elapsed=performance.now()-origin;
      // Yield after a bounded batch rather than monopolizing the UI after a pause.
      let count=0;
      while(index<samples.length&&samples[index].at<=elapsed&&count++<128){
        const sample=samples[index++];
        if(sample.state)applyFrame({...sample.state,timestamp:Date.now()},sample.at);else clearState();
      }
      if(index===samples.length){
        if(player.current?.idle){void stopReplay();return;}
        replayTimer.current=setTimeout(next,250);return;
      }
      replayTimer.current=setTimeout(next,Math.max(1,samples[index].at-(performance.now()-origin)));
    }
    next();
  }
  async function simulate() {
    if(replaying||modeChanging.current)return;
    const already=simulation.current;
    if(!already&&!await switchSimulation(true))return;
    const step=already?demoIndex:0;
    const base=already?ship:null;
    if(isTauri()){
      modeChanging.current=true;setSwitching(true);
      try{const frame=await invoke<ShipState>('native_demo_step',{index:step});previous.current=frame;setShip(frame);setDemoIndex((step+1)%demoSteps.length);}
      catch(error){setNativeError(String(error));}
      finally{modeChanging.current=false;setSwitching(false);}
    }else{
      applyFrame({name:'ANVIL F7C HORNET',manufacturer:'ANVIL',...base,...demoSteps[step],timestamp:Date.now()});
      setDemoIndex((step+1)%demoSteps.length);
    }
  }
  function stopDemo(){void switchSimulation(false);}
  function change<K extends keyof Settings>(key: K, value: Settings[K]) { setSettings(s => ({ ...s, [key]: value })); }
  const statusColor = connection === 'connected' ? 'green' : connection === 'simulation' ? 'amber' : 'red';
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-symbol">R<span>/</span></div><div><small>REDLINE SYSTEMS</small><h1>SENTINEL</h1><p>SHIPBOARD INTELLIGENCE</p></div></div>
      <div className="nav-label">SYSTEM</div>
      <nav>
        <button className={tab === 'overview' ? 'active' : ''} onClick={() => setTab('overview')}><Activity size={17}/> Overview</button>
        <button className={tab === 'announcements' ? 'active' : ''} onClick={() => setTab('announcements')}><Bell size={17}/> Announcements</button>
        <button className={tab === 'settings' ? 'active' : ''} onClick={() => setTab('settings')}><Settings2 size={17}/> Configuration</button>
        <button className={tab === 'voices' ? 'active' : ''} onClick={() => setTab('voices')}><AudioLines size={17}/> Voice library</button>
        <button className={tab === 'diagnostics' ? 'active' : ''} onClick={() => setTab('diagnostics')}><Radio size={17}/> Diagnostics</button>
        <button className={tab==='setup'?'active':''} onClick={()=>setTab('setup')}><Wifi size={17}/> First flight</button>
      </nav>
      <div className="sidebar-bottom"><span className={'status-dot '+statusColor}/><span>{connection === 'simulation' ? 'SIMULATION ACTIVE' : connection === 'connected' ? 'TELEMETRY CONNECTED' : connection === 'connecting' ? 'CONNECTING' : 'AWAITING TELEMETRY'}</span><small>v0.5.0 / BETA CANDIDATE</small></div>
    </aside>
    <main className="main">
      <header className="topbar"><div><span className="eyebrow">REDLINE SYSTEMS / SHIPBOARD INTELLIGENCE</span><h2>{tab === 'overview' ? 'System overview' : tab === 'announcements' ? 'Voice events' : tab === 'diagnostics' ? 'Diagnostics' : tab === 'voices' ? 'Voice library' : tab==='setup'?'First flight':'Configuration'}</h2></div><div className="top-status"><span className={'status-dot '+statusColor}/>{connection.toUpperCase()}</div></header>
      {connection==='simulation'&&<div className="update-banner"><span>SIMULATION ACTIVE / LIVE WARNINGS SUSPENDED</span><button disabled={switching} onClick={replaying?()=>void stopReplay():stopDemo}>RETURN TO LIVE</button></div>}
      {nativeError&&<div className="update-banner" role="alert"><span>Audio / native engine: {nativeError}</span><button onClick={()=>setNativeError('')}>DISMISS</button></div>}
      {updateState.kind === 'available' && <div className="update-banner"><span>Sentinel v{updateState.version} is available.</span><button onClick={() => setTab('settings')}>VIEW UPDATE</button></div>}
      {tab === 'overview' && <>
        <div className="section-title">LIVE STATUS <span>01 / TELEMETRY</span></div>
        <div className="hero-panel"><div className="hero-copy"><span className="eyebrow">CURRENT VESSEL</span><h3>{ship?.name || 'NO VESSEL DETECTED'}</h3><p>{ship ? `${ship.manufacturer || 'UNKNOWN MANUFACTURER'} / ${connection === 'simulation' ? 'SIMULATION' : 'LIVE TELEMETRY'}` : 'Waiting for an active Star Citizen ship session.'}</p></div><div className="hero-mark"><Shield size={76} strokeWidth={0.75}/></div></div>
        <div className="metric-grid">
          <div className="panel"><div className="panel-title"><Shield size={16}/> DEFENSIVE SYSTEMS</div><Metric label="Shield integrity" value={metric(ship?.shields)} danger={(ship?.shields ?? 100) <= 25}/><Metric label="Hull integrity" value={metric(ship?.hull)} danger={(ship?.hull ?? 100) <= 25}/></div>
          <div className="panel"><div className="panel-title"><Gauge size={16}/> FLIGHT SYSTEMS</div><Metric label="Velocity" value={metric(ship?.speed, '')}/><Metric label="Landing gear" value={ship?.landingGear?.toUpperCase() || '—'}/><Metric label="Flight mode" value={ship?.masterMode || '—'}/><Metric label="VTOL" value={ship?.vtol?.toUpperCase() || '—'}/><Metric label="Boost reserve" value={metric(ship?.boostReserve)} danger={ship?.boostCritical===true}/></div>
          <div className="panel"><div className="panel-title"><Cpu size={16}/> POWER & FUEL</div><Metric label="Main power" value={typeof ship?.powerOn !== 'boolean' ? '—' : ship.powerOn ? 'ONLINE' : 'OFFLINE'}/><Metric label="Hydrogen" value={metric(ship?.hydrogen)}/><Metric label="Quantum fuel" value={metric(ship?.quantumFuel)}/></div>
        </div>
        <div className="panel"><div className="panel-title">ENVIRONMENT / EXPERIMENTAL INSTRUMENTS</div><Metric label="Radar altitude (raw)" value={metric(ship?.radarAltitude,'')}/><Metric label="Vertical speed (raw)" value={metric(ship?.verticalSpeed,'')}/><Metric label="Atmospheric density (raw)" value={ship?.atmosphericDensity===undefined?'—':ship.atmosphericDensity.toPrecision(4)}/><Metric label="Cooling warning" value={ship?.coolingWarning===undefined?'—':ship.coolingWarning?'WARNING':'CLEAR'} danger={ship?.coolingWarning===true}/><Metric label="Proximity warning" value={ship?.proximityWarning===undefined?'—':ship.proximityWarning?'WARNING':'CLEAR'} danger={ship?.proximityWarning===true}/><Metric label="RADR annunciator (raw)" value={metric(ship?.radarAnnunciator,'')}/><Metric label="MISL annunciator (raw)" value={metric(ship?.missileAnnunciator,'')}/><Metric label="HIT annunciator (raw)" value={metric(ship?.hitAnnunciator,'')}/><p className="hint">RADR, MISL and HIT are observational values, not verified incoming-threat signals. Instrument units and availability are game-build dependent; no environmental warning thresholds are inferred.</p></div>
        <div className="two-columns"><section className="panel"><div className="panel-title"><AudioLines size={16}/> VOICE ENGINE</div><div className="voice-status"><strong>{settings.persona === 'redline' ? 'REDLINE PERSONALITY' : 'ADVANCED MILITARY AI'}</strong><span>{trayMuted?'TEMPORARILY MUTED':!settings.enabled?'VOICE DISABLED':'OFFLINE VOICE MODE / '+settings.chatter.toUpperCase()}</span></div><p className="hint">Live rules and playback run natively on Windows. Missing recordings use the installed Windows speech voice. Check Voice library for pack completeness.</p></section><section className="panel"><div className="panel-title"><Radio size={16}/> CONNECTION TEST</div><p className="hint">Step through a native demonstration without launching Star Citizen. The test suspends live warnings and ends after two minutes.</p><div className="actions"><button className="primary" disabled={replaying||switching||!nativeReady} onClick={()=>void simulate()}>SIMULATE NEXT EVENT</button>{connection === 'simulation' && <button disabled={switching} onClick={replaying?()=>void stopReplay():stopDemo}>STOP</button>}</div></section></div>
      </>}
      {tab === 'announcements' && <><div className="section-title">ANNOUNCEMENT HISTORY <span>LOCAL SESSION</span></div><div className="panel history">{history.length === 0 ? <p className="empty">No announcements yet. Events appear here as telemetry changes.</p> : history.map((a,i) => <div key={`${a.at}-${i}`} className="history-row"><span className={'severity '+a.priority}>{a.priority.toUpperCase()}</span><div><strong>{eventCatalog[a.id].label}{a.source==='simulation'?' / TEST':''}</strong><p>{a.text}</p></div><time>{new Date(a.at).toLocaleTimeString()}</time></div>)}</div></>}
      {tab === 'settings' && <><div className="section-title">VOICE & BEHAVIOUR <span>02 / CONFIGURATION</span></div><div className="panel settings-panel"><label>Voice personality</label><div className="choices">{([['redline','REDLINE Personality','Natural, restrained, subtly dry.'],['military','Advanced Military AI','Precise and procedural.']] as const).map(([id,title,sub]) => <button key={id} className={settings.persona === id ? 'chosen' : ''} onClick={() => { change('persona',id as Persona); player.current?.reset(); }}><strong>{title}</strong><small>{sub}</small></button>)}</div><label>Communication frequency</label><div className="segmented">{(['quiet','balanced','talkative'] as Chatter[]).map(c => <button key={c} className={settings.chatter === c ? 'chosen' : ''} onClick={() => change('chatter',c)}>{c.toUpperCase()}</button>)}</div><label htmlFor="volume">Output volume <span>{Math.round(settings.volume*100)}%</span></label><div className="volume"><Volume2 size={18}/><input id="volume" type="range" min="0" max="1" step="0.05" value={settings.volume} onChange={e => change('volume',Number(e.target.value))}/></div><label className="switch-row"><span>Voice announcements <small>Enable or mute the entire voice engine.</small></span><input type="checkbox" checked={settings.enabled} onChange={e => change('enabled',e.target.checked)}/></label></div>
        <div className="section-title">EVENT CONTROL <span>{events.length} EVENTS</span></div><div className="panel event-grid">{events.map(id => <label key={id} className="switch-row"><span>{eventCatalog[id].label}</span><input type="checkbox" checked={!settings.mutedEvents.includes(id)} onChange={e => change('mutedEvents',e.target.checked ? settings.mutedEvents.filter(x => x !== id) : [...settings.mutedEvents,id])}/></label>)}</div>
        <VesselProfiles settings={settings} ship={connection==='connected'?ship:null} onChange={v=>change('shipProfiles',v)}/>
        <AudioPanel player={player.current!} settings={settings} enabled={effectiveEnabled} replaying={replaying} onDevice={v=>change('audioDevice',v)} onVolume={v=>change('warningVolume',v)} onRepeat={v=>change('warningRepeat',v)}/>
        <DesktopPanel controls={desktopControls}/>
        <div className="section-title updater-heading">SOFTWARE <span>03 / MAINTENANCE</span></div><UpdatePanel state={updateState} installBlocked={capture.active||replaying||(!capture.saved&&capture.samples.length>0)} onCheck={() => void updates.current?.check()} onInstall={() => {if(!capture.active&&!replaying&&(capture.saved||!capture.samples.length))void updates.current?.install();}}/>
      </>}
      {tab==='diagnostics'&&<Diagnostics stats={stats} capture={capture} replaying={replaying||switching} onStart={()=>{if(capture.active||capture.samples.length||updates.current?.state.kind==='installing'||updates.current?.state.kind==='installed')return;capture.start(performance.now());refreshCapture(n=>n+1);}} onStop={()=>{capture.stop();refreshCapture(n=>n+1);}} onReplay={samples=>void startReplay(samples)} onStopReplay={()=>void stopReplay()} updatePending={updateState.kind==='installing'||updateState.kind==='installed'} onSaved={snapshot=>{capture.markSaved(snapshot);refreshCapture(n=>n+1);}} onDiscard={()=>{capture.discard();refreshCapture(n=>n+1);}} onResetCoverage={()=>setStats(s=>({...s,coverage:{frames:0,counts:{}}}))}/>}
      {tab==='voices'&&<VoiceLibrary player={player.current!} persona={settings.persona} enabled={effectiveEnabled} replaying={replaying}/>}
      {tab==='setup'&&<SetupPanel connected={connection==='connected'} hasVessel={connection==='connected'&&!!ship} nativeReady={nativeReady} onDiagnostics={()=>setTab('diagnostics')} onVoices={()=>setTab('voices')} onOverview={()=>setTab('overview')}/>}
      <footer><span><Wifi size={13}/> LOCAL CONNECTION ONLY</span><span>{connection === 'connected' ? <><Wifi size={13}/> TELEMETRY ACTIVE</> : <><WifiOff size={13}/> NO LIVE DATA</>}</span><span>REDLINE / SENTINEL / 0.5.0</span></footer>
    </main>
  </div>;
}
