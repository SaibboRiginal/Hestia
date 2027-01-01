import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { tr } from '../core/i18n';
import { htmlText } from '../core/clipboard';

/**
 * Voice in the WebUI (dossier docs/work/2026-10-20-voice-module §7). The browser only records and plays:
 * listening and speaking happen in the voice module through `/api/webui/voice/*`.
 * - voice messages in the chat (recording kept with its message, transcript shown under the audio);
 * - «Listen» under a reply (audio kept with the reply: the second time it is not generated again);
 * - helpers for live mode «Talk» (listen/say streams), used by LiveVoiceService.
 */
export const VOICE_API = '/api/webui/voice';
/** mp3 plays everywhere (Safari has no ogg/opus in <audio>). */
export const PLAY_FORMAT = 'mp3';

export interface Heard { text: string; provider?: string; duration_s?: number; }

export function blobToB64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(',', 2)[1] || '');
    r.onerror = () => reject(r.error);
    r.readAsDataURL(blob);
  });
}

export function b64ToBlob(b64: string, mime: string): Blob {
  const raw = atob(b64);
  const buf = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) buf[i] = raw.charCodeAt(i);
  return new Blob([buf], { type: mime });
}

/** Plain text of a rendered answer (the voice module also drops markdown, links and code). */
export function speakableText(html: string): string {
  return htmlText(html, 'pre, code, table');
}

export function recorderMime(): string {
  const types = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
  return types.find(t => (window as any).MediaRecorder?.isTypeSupported?.(t)) || '';
}

/** How loud the microphone is, for the wave on screen and for noticing who speaks (0 = silence, a voice is about .1). */
export class MicLevel {
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private buf = new Float32Array(1024);

  open(stream: MediaStream): void {
    this.ctx = new AudioContext();
    void this.ctx.resume();                    // some browsers start it asleep: the level would stay at zero
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 1024;
    this.ctx.createMediaStreamSource(stream).connect(this.analyser);
  }
  read(): number {
    if (!this.analyser) return 0;
    this.analyser.getFloatTimeDomainData(this.buf);
    let sum = 0;
    for (const v of this.buf) sum += v * v;
    return Math.sqrt(sum / this.buf.length);
  }
  close(): void {
    void this.ctx?.close().catch(() => undefined);
    this.ctx = this.analyser = null;
  }
}

/** Microphone recording: a voice message, or a dictation that leaves in pieces while it is spoken (`onPiece`). */
export class MicRecorder {
  private rec: MediaRecorder | null = null;
  private stream: MediaStream | null = null;
  private parts: Blob[] = [];
  private startedAt = 0;
  private loud = new MicLevel();
  mime = 'audio/webm';

  get active() { return !!this.rec; }
  /** 0…1, to draw. */
  readonly level = (): number => Math.min(1, Math.sqrt(this.loud.read() * 5));

  async start(onPiece?: (piece: Blob) => void, everyMs = 700): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    try { this.loud.open(this.stream); } catch { /* no wave, the recording is the same */ }
    const mime = recorderMime();
    this.rec = new MediaRecorder(this.stream, mime ? { mimeType: mime } : undefined);
    this.mime = (this.rec.mimeType || mime || 'audio/webm').split(';')[0];
    this.parts = [];
    this.rec.ondataavailable = e => { if (e.data.size) { this.parts.push(e.data); onPiece?.(e.data); } };
    if (onPiece) this.rec.start(everyMs); else this.rec.start();
    this.startedAt = performance.now();
  }

  /** Stops; `null` when cancelled or too short to be a message. */
  stop(cancel = false): Promise<{ blob: Blob; seconds: number } | null> {
    return new Promise(resolve => {
      const rec = this.rec;
      if (!rec) { resolve(null); return; }
      const seconds = (performance.now() - this.startedAt) / 1000;
      rec.onstop = () => {
        this.stream?.getTracks().forEach(t => t.stop());
        this.stream = null;
        this.loud.close();
        const blob = new Blob(this.parts, { type: this.mime });
        resolve(cancel || seconds < 0.6 || !blob.size ? null : { blob, seconds });
      };
      this.rec = null;
      rec.stop();
    });
  }
}

/** Why «Listen» gave no sound, in words for the owner (the cause the server gave, when it gave one). */
export function listenError(err: unknown, stage: 'speak' | 'play'): string {
  if (stage === 'play') return tr('I can\'t start the audio in this browser.');
  const e = err as { status?: number; error?: { detail?: unknown; error?: unknown } } | null;
  if (!e || e.status === 0) return tr('I can\'t read it: the site doesn\'t reach the server.');
  const detail = e.error?.detail ?? e.error?.error;
  if (typeof detail === 'string' && detail.trim()) return tr("I can't read it: {0}", detail.trim().slice(0, 160));
  if (e.status === 502 || e.status === 503 || e.status === 504) return tr('I can\'t read it: the voice is not ready or doesn\'t answer.');
  return tr('I can\'t read it now.');
}

@Injectable({ providedIn: 'root' })
export class VoiceService {
  private http = inject(HttpClient);
  private player: HTMLAudioElement | null = null;
  private playerUrl = '';
  /** Id of the message whose audio is playing (or loading), for the play/stop toggle. */
  playing = signal<string | null>(null);
  loading = signal<string | null>(null);
  /** The last «Listen» that gave no sound, with the reason (the page shows it; `n` tells two failures apart). */
  failed = signal<{ id: string; text: string; n: number } | null>(null);
  private fails = 0;

  post<T = any>(path: string, body: unknown): Promise<T> {
    return firstValueFrom(this.http.post<T>(`${VOICE_API}/${path}`, body));
  }

  get<T = any>(path: string, params: Record<string, string> = {}): Promise<T> {
    return firstValueFrom(this.http.get<T>(`${VOICE_API}/${path}`, { params }));
  }

  /** Text of a voice message; the recording is kept with the message `messageId`. */
  async transcribe(blob: Blob, mime: string, messageId: string, useCase = 'webui.voice_note'): Promise<Heard> {
    return this.post<Heard>('transcribe', {
      audio_b64: await blobToB64(blob), mime_type: mime, use_case: useCase,
      keep: { kind: 'recording', message_id: messageId },
    });
  }

  /** Dictation (W7, brainstorm C12): the text only, to read again before sending; nothing is kept. */
  async dictate(blob: Blob, mime: string): Promise<Heard> {
    return this.post<Heard>('transcribe', { audio_b64: await blobToB64(blob), mime_type: mime, use_case: 'webui.dictation' });
  }

  /** «Listen»: play/stop the reading of a reply (the kept one when it exists). */
  async toggle(messageId: string, html: string): Promise<void> {
    if (this.playing() === messageId || this.loading() === messageId) { this.stop(); return; }
    this.stop();
    const text = speakableText(html);
    if (!text) return;
    this.loading.set(messageId);
    try {
      const out = await this.post<any>('speak', { text, format: PLAY_FORMAT, use_case: 'webui.listen',
                                                 keep: { kind: 'generated', message_id: messageId } });
      if (this.loading() !== messageId) return;          // stopped meanwhile
      if (!out?.audio_b64) throw { status: 502 };
      this.play(messageId, b64ToBlob(out.audio_b64, out.mime_type || 'audio/mpeg'),
                err => this.failed.set({ id: messageId, text: listenError(err, 'play'), n: ++this.fails }));
    } catch (err) {
      // never silent: a reading that does not start says why
      if (this.loading() === messageId) this.failed.set({ id: messageId, text: listenError(err, 'speak'), n: ++this.fails });
    } finally {
      if (this.loading() === messageId) this.loading.set(null);
    }
  }

  /** Plays a blob (a recorded voice message or a reading); one sound at a time. */
  play(id: string, blob: Blob, onFail?: (err: unknown) => void, onEnd?: () => void): HTMLAudioElement {
    this.stop();
    this.playerUrl = URL.createObjectURL(blob);
    const el = new Audio(this.playerUrl);
    this.player = el;
    this.playing.set(id);
    el.onended = () => { if (this.player === el) { this.stop(); onEnd?.(); } };
    el.play().catch(err => { if (this.player === el) this.stop(); onFail?.(err); });
    return el;
  }

  stop(): void {
    this.player?.pause();
    this.player = null;
    if (this.playerUrl) URL.revokeObjectURL(this.playerUrl);
    this.playerUrl = '';
    this.playing.set(null);
    this.loading.set(null);
  }
}
