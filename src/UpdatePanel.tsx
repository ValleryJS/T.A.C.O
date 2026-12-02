import { Download, RefreshCw, ShieldCheck } from 'lucide-react';
import { isTauri } from '@tauri-apps/api/core';
import type { UpdateState } from './lib/update-manager';

export default function UpdatePanel({ state, onCheck, onInstall, installBlocked }: { state: UpdateState; installBlocked: boolean; onCheck: () => void; onInstall: () => void }) {
  const installed = isTauri();
  const busy = state.kind === 'checking' || state.kind === 'installing';
  const progress = state.kind === 'installing' && state.total ? Math.min(100, Math.round(state.downloaded / state.total * 100)) : null;
  return <section className="panel updater-panel">
    <div className="panel-title"><Download size={16}/> APPLICATION UPDATES</div>
    <div className="update-status"><div>
      <strong>{state.kind === 'available' ? `Sentinel ${state.version} available` : state.kind === 'installing' ? 'Installing update' : state.kind === 'installed' ? 'Update handed to installer' : state.kind === 'checking' ? 'Checking for updates' : state.kind === 'unsupported' ? 'Preview build' : state.kind === 'error' ? 'Update failed' : state.kind === 'current' ? 'Sentinel is up to date' : 'Update service'}</strong>
      <p>{!installed ? 'Update checks are available in the installed Windows application.' : state.kind === 'available' ? 'A signed update is available to install.' : state.kind === 'installing' ? (progress === null ? 'Downloading and installing…' : `${progress}% downloaded`) : state.kind === 'installed' ? 'The installer will complete the update. Sentinel may close automatically.' : state.kind === 'unsupported' || state.kind === 'error' ? state.message : state.kind === 'current' ? 'No newer release is available.' : 'Sentinel checks for updates when the application starts.'}</p>
    </div><ShieldCheck size={26} className="update-security"/></div>
    {state.kind === 'available' && !!state.notes && <div className="update-notes"><span>RELEASE NOTES</span><p>{state.notes}</p></div>}
    {state.kind === 'installing' && <div className="update-progress"><div style={{ width: progress === null ? '5%' : `${progress}%` }}/></div>}
    {state.kind==='available'&&installBlocked&&<p className="hint">Stop recording or replay and export or discard any unsaved recording before installing.</p>}
    <div className="actions"><button disabled={!installed || busy || state.kind==='unsupported' || state.kind==='installed'} onClick={onCheck}><RefreshCw size={13}/> CHECK FOR UPDATES</button>{state.kind === 'available' && <button className="primary" disabled={installBlocked} onClick={onInstall}><Download size={13}/> INSTALL UPDATE</button>}</div>
  </section>;
}
