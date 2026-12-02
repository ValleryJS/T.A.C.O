import { describe, expect, it } from 'vitest';
import { UpdateManager } from './update-manager';

describe('update management', () => {
  it('distinguishes no update from a failed check', async () => {
    const manager = new UpdateManager(async () => null);
    await manager.check();
    expect(manager.state.kind).toBe('current');
    const failed = new UpdateManager(async () => { throw new Error('offline'); });
    await failed.check();
    expect(failed.state).toMatchObject({ kind: 'error', message: 'offline' });
  });
  it('shows new version and release notes before installation', async () => {
    const manager = new UpdateManager(async () => ({ version: '0.1.2', body: 'Fixes', downloadAndInstall: async () => {} }));
    await manager.check();
    expect(manager.state).toMatchObject({ kind: 'available', version: '0.1.2', notes: 'Fixes' });
  });
  it('does not make overlapping update checks', async () => {
    let calls = 0;
    let finish!: (value: null) => void;
    const manager = new UpdateManager(() => { calls++; return new Promise(resolve => { finish = resolve; }); });
    const one = manager.check();
    const two = manager.check();
    finish(null);
    await Promise.all([one, two]);
    expect(calls).toBe(1);
  });
  it('tracks installation completion without claiming install after a failure', async () => {
    const manager = new UpdateManager(async () => ({ version: '0.1.2', body: '', downloadAndInstall: async () => { throw new Error('invalid signature'); } }));
    await manager.check();
    await manager.install();
    expect(manager.state).toMatchObject({ kind: 'error', message: 'invalid signature' });
  });
});

it('does not contact the update endpoint in unsigned preview builds',async()=>{
  let calls=0;const m=new UpdateManager(async()=>{calls++;return null;},async()=>false);
  await m.check();await m.check();expect(m.state.kind).toBe('unsupported');expect(calls).toBe(0);
});
it('ignores late progress callbacks and clears the candidate after handoff',async()=>{
  let report:((event:import('./update-manager').DownloadEvent)=>void)|undefined;
  let installs=0;
  const m=new UpdateManager(async()=>({version:'0.3.0',downloadAndInstall:async cb=>{report=cb;installs++;cb?.({event:'Progress',data:{chunkLength:50}});}}));
  await m.check();await m.install();report?.({event:'Progress',data:{chunkLength:20}});await m.install();
  expect(m.state).toEqual({kind:'installed',version:'0.3.0'});expect(installs).toBe(1);
});
