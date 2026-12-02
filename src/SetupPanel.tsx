import { useState } from 'react';
import { isTauri } from '@tauri-apps/api/core';

export default function SetupPanel({connected,hasVessel,nativeReady,onDiagnostics,onVoices,onOverview}:{connected:boolean;hasVessel:boolean;nativeReady:boolean;onDiagnostics:()=>void;onVoices:()=>void;onOverview:()=>void}){
  const [copied,setCopied]=useState(false);
  async function copy(){try{await navigator.clipboard.writeText('setx GRPC_CLIENT_SERVER_ENABLED true');setCopied(true);}catch{setCopied(false);}}
  return <>
    <div className="section-title">FIRST FLIGHT <span>SETUP &amp; VERIFICATION</span></div>
    <section className="panel settings-panel voice-library">
      <div className="panel-title">01 / ENABLE TELEMETRY</div>
      <p className="hint">Sentinel connects only to the local game telemetry endpoint. It does not inject code, modify game files, or send game actions. Availability and schema depend on the game build.</p>
      <p>For 4.10.3 LIVE, the community-documented opt-in is:</p>
      <div className="voice-preview-status"><code>setx GRPC_CLIENT_SERVER_ENABLED true</code><button onClick={()=>void copy()}>{copied?'COPIED':'COPY'}</button></div>
      <p className="hint">Run this in Windows Command Prompt, then fully restart the game and launcher. For supported 5.0 PTU builds, the community documents <code>server.game.telemetry.enabled=1</code> in the PTU user.cfg. Sentinel never applies either change automatically.</p>
      <div className="metric"><span>Native application</span><strong>{isTauri()?'DETECTED':'BROWSER PREVIEW'}</strong></div>
      <div className="metric"><span>Native voice configuration</span><strong>{nativeReady?'READY':'NOT READY'}</strong></div>
      <div className="metric"><span>Telemetry stream</span><strong>{connected?'CONNECTED':'NOT CONNECTED'}</strong></div>
      <div className="metric"><span>Vessel data</span><strong>{hasVessel?'RECEIVED':'AWAITING VESSEL'}</strong></div>
    </section>
    <section className="panel settings-panel">
      <div className="panel-title">02 / TEST THE AUDIO</div>
      <p>Use Voice library to preview both personalities, and Overview to step through the native test scenario. Test the radar and missile sounds in Configuration.</p>
      <p className="hint">When no approved recording exists, Windows speech is used locally. This is not the final ElevenLabs voice. Radar and missile tones are manual simulations until the game exposes a verified incoming-threat signal.</p>
      <div className="actions"><button onClick={onVoices}>VOICE LIBRARY</button><button onClick={onOverview}>TEST SCENARIO</button></div>
    </section>
    <section className="panel settings-panel">
      <div className="panel-title">03 / VERIFY IN GAME</div>
      <p>Enter a ship, verify the decoded values against the cockpit, then test takeoff, landing, power and flight-mode changes. Test audio again with the window minimized or hidden.</p>
      <p className="hint">Open Diagnostics to see field coverage and export a local report. No diagnostic data is uploaded automatically. Do not rely on Sentinel as a complete replacement for the game's warnings until its telemetry and playback have been verified.</p>
      <div className="actions"><button onClick={onDiagnostics}>DIAGNOSTICS</button></div>
    </section>
  </>;
}
