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
  | { kind: 'unsupported'; message: string }
  | { kind: 'available'; version: string; notes: string }
  | { kind: 'installing'; version: string; downloaded: number; total?: number }
  | { kind: 'installed'; version: string }
  | { kind: 'error'; message: string };

export class UpdateManager {
  state: UpdateState = { kind: 'idle' };
  onChange?: (state: UpdateState) => void;
  private candidate: UpdateCandidate | null = null;
  private busy = false;
  constructor(private readonly fetchUpdate: () => Promise<UpdateCandidate | null>, private readonly supported: () => Promise<boolean> = async () => true) {}

  private setState(state: UpdateState) { this.state = state; this.onChange?.(state); }
  async check(): Promise<void> {
    if (this.busy || this.state.kind === 'installed' || this.state.kind === 'unsupported') return;
    this.busy = true;
    this.setState({ kind: 'checking' });
    try {
      if (!await this.supported()) {
        this.candidate = null;
        this.setState({kind:'unsupported',message:'This preview build does not contain the signed updater. Install an official signed release to enable automatic updates.'});
        return;
      }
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
    let acceptingProgress = true;
    let downloaded = 0;
    let total: number | undefined;
    this.setState({ kind: 'installing', version, downloaded });
    try {
      await this.candidate.downloadAndInstall(event => {
        if (!acceptingProgress) return;
        if (event.event === 'Started') {const n=event.data.contentLength;total=typeof n==='number'&&Number.isFinite(n)&&n>0?n:undefined;}
        if (event.event === 'Progress' && Number.isFinite(event.data.chunkLength) && event.data.chunkLength>0) downloaded += event.data.chunkLength;
        this.setState({ kind: 'installing', version, downloaded, total });
      });
      acceptingProgress=false;
      this.candidate=null;
      this.setState({ kind: 'installed', version });
    } catch (error) {
      acceptingProgress=false;
      this.candidate=null;
      this.setState({ kind: 'error', message: error instanceof Error ? error.message : String(error) });
    } finally { this.busy = false; }
  }
}
