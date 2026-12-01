export interface UpdateCandidate {
  version: string;
  body?: string;
  downloadAndInstall(onEvent?: (event: DownloadEvent) => void): Promise<void>;
}
export type DownloadEvent =
  | { event: 'Started'; data: { contentLength?: number } }
  | { event: 'Progress'; data: { chunkLength: number } }
  | { event: 'Finished' };
export type UpdateState =
  | { kind: 'idle' | 'checking' | 'current' }
  | { kind: 'available'; version: string; notes: string }
  | { kind: 'installing'; version: string; downloaded: number; total?: number }
  | { kind: 'installed'; version: string }
  | { kind: 'error'; message: string };

export class UpdateManager {
  state: UpdateState = { kind: 'idle' };
  onChange?: (state: UpdateState) => void;
  private candidate: UpdateCandidate | null = null;
  private busy = false;
  constructor(private readonly fetchUpdate: () => Promise<UpdateCandidate | null>) {}

  private setState(state: UpdateState) { this.state = state; this.onChange?.(state); }
  async check(): Promise<void> {
    if (this.busy) return;
    this.busy = true;
    this.setState({ kind: 'checking' });
    try {
      this.candidate = await this.fetchUpdate();
      if (this.candidate) this.setState({ kind: 'available', version: this.candidate.version, notes: this.candidate.body || '' });
      else this.setState({ kind: 'current' });
    } catch (error) {
      this.candidate = null;
      this.setState({ kind: 'error', message: error instanceof Error ? error.message : String(error) });
    } finally { this.busy = false; }
  }
  async install(): Promise<void> {
    if (this.busy || !this.candidate) return;
    this.busy = true;
    const version = this.candidate.version;
    let downloaded = 0;
    let total: number | undefined;
    this.setState({ kind: 'installing', version, downloaded });
    try {
      await this.candidate.downloadAndInstall(event => {
        if (event.event === 'Started') total = event.data.contentLength;
        if (event.event === 'Progress') downloaded += event.data.chunkLength;
        this.setState({ kind: 'installing', version, downloaded, total });
      });
      this.setState({ kind: 'installed', version });
    } catch (error) {
      this.setState({ kind: 'error', message: error instanceof Error ? error.message : String(error) });
    } finally { this.busy = false; }
  }
}
