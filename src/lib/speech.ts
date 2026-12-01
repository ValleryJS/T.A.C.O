import type { Announcement, Priority, Settings } from './types';
export function canPreempt(active: Priority, incoming: Priority): boolean {
  return ({ routine: 1, caution: 2, critical: 3 })[incoming] > ({ routine: 1, caution: 2, critical: 3 })[active];
}

export class VoicePlayer {
  private playing: Announcement | null = null;
  private queue: Announcement[] = [];
  private cooldown = new Map<string, number>();
  private audio: HTMLAudioElement | null = null;
  private settings: () => Settings;
  onPlayed?: (a: Announcement) => void;
  constructor(settings: () => Settings) { this.settings = settings; }
  enqueue(a: Announcement) {
    if (!this.settings().enabled || this.settings().mutedEvents.includes(a.id)) return;
    if ((this.cooldown.get(a.id) ?? -Infinity) + (a.priority === 'critical' ? 15000 : 45000) > a.at) return;
    this.cooldown.set(a.id,a.at);
    if (this.playing && canPreempt(this.playing.priority,a.priority)) this.stop();
    if (this.playing) {
      if (a.priority !== 'routine' && this.queue.length < 4) this.queue.push(a);
      return;
    }
    this.play(a);
  }
  private stop() {
    this.audio?.pause(); this.audio = null;
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
    this.playing = null;
  }
  private next() { this.playing = null; this.audio = null; const next = this.queue.shift(); if (next) this.play(next); }
  private play(a: Announcement) {
    this.playing = a; this.onPlayed?.(a);
    // Approved ElevenLabs assets can be added as /voices/{persona}/{event}.mp3.
    // If absent, use local OS speech synthesis; there are no bundled recordings yet.
    const audio = new Audio(`/voices/${this.settings().persona}/${a.id}.mp3`);
    this.audio = audio; audio.volume = this.settings().volume;
    audio.onended = () => this.next();
    audio.onerror = () => {
      if (this.playing !== a) return;
      this.audio = null;
      if (typeof speechSynthesis === 'undefined') { this.next(); return; }
      const utterance = new SpeechSynthesisUtterance(a.text);
      utterance.volume = this.settings().volume;
      utterance.rate = this.settings().persona === 'military' ? 0.96 : 1.02;
      utterance.onend = () => this.next(); utterance.onerror = () => this.next();
      speechSynthesis.speak(utterance);
    };
    void audio.play().catch(() => audio.onerror?.(new Event('error')));
  }
  reset() { this.stop(); this.queue = []; this.cooldown.clear(); }
}
