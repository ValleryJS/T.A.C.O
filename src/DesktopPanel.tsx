import { useEffect, useRef, useState } from 'react';
import { invoke,isTauri } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';

type DesktopSnapshot={trayAvailable:boolean;closeToTray:boolean;trayMuted:boolean};
const initial:DesktopSnapshot={trayAvailable:false,closeToTray:false,trayMuted:false};
const storageKey='sentinel-close-to-tray';
function savedClose(){try{return localStorage.getItem(storageKey)==='true';}catch{return false;}}
function saveClose(value:boolean){try{localStorage.setItem(storageKey,String(value));}catch{/* storage unavailable */}}
function describe(error:unknown){return error instanceof Error?error.message:String(error);}

export function useDesktop(){
  const [desktop,setDesktop]=useState(initial);
  const [startup,setStartup]=useState<boolean|null>(null);
  const [ready,setReady]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const pending=useRef(false);
  useEffect(()=>{
    if(!isTauri())return;
    let active=true;
    let off:(()=>void)|undefined;
    let muteEvents=0;
    async function init(){
      try{
        const unlisten=await listen<DesktopSnapshot>('sentinel://desktop',event=>{
          if(active){muteEvents++;setDesktop(d=>({...d,trayMuted:event.payload.trayMuted}));}
        });
        if(!active){unlisten();return;}
        off=unlisten;
        const before=muteEvents;
        const snapshot=await invoke<DesktopSnapshot>('desktop_state');
        const configured=await invoke<DesktopSnapshot>('set_close_to_tray',{enabled:snapshot.trayAvailable&&savedClose()});
        if(active){setDesktop(d=>({...configured,trayMuted:muteEvents===before?configured.trayMuted:d.trayMuted}));setReady(true);}
        const value=await invoke<boolean>('startup_enabled');
        if(active)setStartup(value);
      }catch(e){if(active)setError(describe(e));}
    }
    void init();
    return ()=>{active=false;off?.();};
  },[]);
  async function perform(action:()=>Promise<void>){
    if(pending.current||!ready)return;
    pending.current=true;setBusy(true);setError('');
    try{await action();}catch(e){setError(describe(e));}
    finally{pending.current=false;setBusy(false);}
  }
  function changeClose(enabled:boolean){void perform(async()=>{
    const result=await invoke<DesktopSnapshot>('set_close_to_tray',{enabled});
    setDesktop(d=>({...d,closeToTray:result.closeToTray}));
    saveClose(result.closeToTray);
  });}
  function changeStartup(enabled:boolean){void perform(async()=>{
    setStartup(await invoke<boolean>('set_startup_enabled',{enabled}));
  });}
  function changeMute(muted:boolean){void perform(async()=>{
    // The native event is authoritative and also updates changes made from the tray.
    await invoke<DesktopSnapshot>('set_tray_muted',{muted});
  });}
  return {desktop,startup,ready,busy,error,changeClose,changeStartup,changeMute};
}
export default function DesktopPanel({controls}:{controls:ReturnType<typeof useDesktop>}){
  const {desktop,startup,ready,busy,error,changeClose,changeStartup,changeMute}=controls;
  return <>
    <div className="section-title">DESKTOP <span>WINDOW &amp; STARTUP</span></div>
    <div className="panel settings-panel">
      <label className="switch-row"><span>Keep running when closed<small>Close the window to the system tray instead of exiting.</small></span><input type="checkbox" checked={desktop.closeToTray} disabled={!ready||busy||!desktop.trayAvailable} onChange={e=>changeClose(e.target.checked)}/></label>
      <label className="switch-row"><span>Start with Windows<small>Launch Sentinel when signing in. Disabled until explicitly enabled.</small></span><input type="checkbox" checked={startup===true} disabled={!ready||busy||startup===null} onChange={e=>changeStartup(e.target.checked)}/></label>
      <label className="switch-row"><span>Temporary tray mute<small>Applies until resumed or the app is restarted. Does not change the saved voice setting.</small></span><input type="checkbox" checked={desktop.trayMuted} disabled={!ready||busy||!desktop.trayAvailable} onChange={e=>changeMute(e.target.checked)}/></label>
      <p className="hint">{!ready?'Native desktop controls are unavailable or loading.':desktop.trayAvailable?'Open Sentinel from the notification area. To fully exit, choose Quit Sentinel in the tray menu.':'System tray unavailable; closing the window exits Sentinel.'}</p>
      {startup===null&&ready&&<p className="hint">Windows startup status could not be read.</p>}
      <p className="hint">Background operation keeps the native telemetry worker running. Hidden-window voice playback is still experimental on Windows.</p>
      {error&&<p className="hint" role="alert">{error}</p>}
    </div>
  </>;
}
