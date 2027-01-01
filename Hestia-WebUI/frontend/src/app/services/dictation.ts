import { HttpClient } from '@angular/common/http';
import { signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { MicRecorder, VoiceService, blobToB64 } from './voice.service';

/** What was dictated: `text` put in order with the conversation beside it, `said` = his own words. */
export interface Dictated { text: string; said: string; changed: boolean; }

/**
 * A dictation inside the writing bar (docs/work/2027-01-01-usable-chat): the words appear while they are spoken, the
 * whole recording is listened to again at the end and the text is put in order by the assistant. The recording leaves in
 * pieces, one request at a time: on a slow line what is waiting goes together, nothing piles up.
 */
export class Dictation {
  readonly state = signal<'off' | 'starting' | 'on' | 'tidy'>('off');
  readonly partial = signal('');
  readonly seconds = signal(0);
  readonly level = (): number => this.mic.level();

  private mic = new MicRecorder();
  private timer: number | undefined;
  private stream = '';
  private seq = 0;
  private pieces: Blob[] = [];
  private sending: Promise<void> | null = null;
  private broken = false;
  private run = 0;

  constructor(private voice: VoiceService, private http: HttpClient) {}

  get busy(): boolean { return this.state() !== 'off'; }

  /** False when the browser gives no microphone. */
  async start(): Promise<boolean> {
    if (this.busy) return true;
    const run = ++this.run;
    this.state.set('starting');
    this.partial.set('');
    this.seconds.set(0);
    this.stream = '';
    this.seq = 0;
    this.pieces = [];
    this.broken = false;
    this.sending = null;
    try { await this.mic.start(p => { this.pieces.push(p); this.feed(run); }); }
    catch { if (run === this.run) this.state.set('off'); return false; }
    if (run !== this.run) { void this.mic.stop(true); return true; }   // closed while the browser was asking
    this.state.set('on');
    const from = performance.now();
    this.timer = window.setInterval(() => this.seconds.set((performance.now() - from) / 1000), 250);
    return true;
  }

  private feed(run: number): void {
    if (this.sending || this.broken || run !== this.run) return;
    this.sending = (async () => {
      while (this.pieces.length && !this.broken && run === this.run) {
        const piece = new Blob(this.pieces.splice(0), { type: this.mic.mime });
        try {
          if (!this.stream) this.stream = (await this.voice.post<{ stream_id: string }>('listen', { mime_type: this.mic.mime, use_case: 'webui.dictation' })).stream_id;
          const r = await this.voice.post<{ partial?: string }>(`listen/${this.stream}/chunk`, { seq: this.seq++, audio_b64: await blobToB64(piece) });
          if (r?.partial && run === this.run && this.state() === 'on') this.partial.set(r.partial);
        } catch { this.broken = true; }          // a hole in the middle: the whole recording goes at the end
      }
    })().finally(() => { this.sending = null; });
  }

  /** ✓: the final text; null when nothing was heard. Throws when nobody could listen to it. */
  async finish(sessionId = ''): Promise<Dictated | null> {
    const run = this.run;
    window.clearInterval(this.timer);
    this.state.set('tidy');
    try {
      const out = await this.mic.stop();
      if (!out) return null;
      if (this.sending) await this.sending;
      this.feed(run);
      if (this.sending) await this.sending;
      const heard = this.stream && !this.broken
        ? await this.voice.post<{ text?: string }>(`listen/${this.stream}/end`, {}).catch(() => null) : null;
      const said = String((heard ?? await this.voice.dictate(out.blob, this.mic.mime)).text || '').trim();
      if (!said || run !== this.run) return null;
      this.partial.set(said);
      const tidy = await firstValueFrom(this.http.post<Dictated>('/api/webui/chat/dictation', { text: said, session_id: sessionId })).catch(() => null);
      if (run !== this.run) return null;
      return { text: tidy?.text?.trim() || said, said, changed: !!tidy?.changed };
    } finally {
      if (run === this.run) { this.state.set('off'); this.partial.set(''); }
    }
  }

  cancel(): void {
    this.run++;
    window.clearInterval(this.timer);
    this.pieces = [];
    if (this.mic.active) void this.mic.stop(true);
    this.state.set('off');
    this.partial.set('');
  }
}
