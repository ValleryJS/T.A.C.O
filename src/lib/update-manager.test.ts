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
