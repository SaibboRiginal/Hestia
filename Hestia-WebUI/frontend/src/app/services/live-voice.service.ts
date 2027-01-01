import { Injectable, inject, signal } from '@angular/core';
import { uid } from '../core/uid';
import { ChatDoorService } from './chat-door.service';
import { ChatService } from './chat.service';
import { PendingQuestion } from '../models/chat.models';
import { SessionService } from './session.service';
import { MicLevel, PLAY_FORMAT, VoiceService, b64ToBlob, blobToB64, recorderMime, speakableText } from './voice.service';
import { tr } from '../core/i18n';

/**
 * Live mode «Talk» (dossier docs/work/2026-10-20-voice-module §7.1): a conversation by voice with the same assistant
 * of the chat (same models, same conversation; no external live service). The browser only:
 * - notices when Marko starts and stops speaking (pause = `echo.live.silence_ms`, from the voice module);
 * - sends the microphone in chunks to the listen stream (partial text shown while speaking);
 * - sends the answer to the say stream while it is written and plays the sentences in order;
 * - stops talking when the owner starts speaking again (or taps «Interrupt»).
 * The chat shows everything as usual: voice bubble + transcript, written answer.
 * A question of the assistant is read with its options; the spoken answer is the next message, which closes it
 * (dossier docs/work/2026-10-30-questions-in-notifications).
 */
export type LiveState = 'off' | 'starting' | 'listening' | 'hearing' | 'thinking' | 'speaking';

const TICK_MS = 60;
const SPEECH_START_MS = 180;
const BARGE_IN_MS = 450;
const CHUNK_MS = 800;
/** The question frame follows the answer's `final`: wait this long before closing the spoken answer. */
const QUESTION_WAIT_MS = 400;

/** The options of a choice question, to say aloud after its text (confirm needs none: it is a yes/no question). */
export function spokenOptions(q: PendingQuestion | null): string {
  const labels = (q?.options || []).map(o => o.label).filter(Boolean);
  if (!q || q.kind === 'confirm' || labels.length < 2) return '';
  const list = tr('{0} or {1}', labels.slice(0, -1).join(', '), labels[labels.length - 1]);
  return q.kind === 'multi_choice' ? tr("You can choose more than one: {0}.", list) : tr("You can say: {0}.", list);
}

@Injectable({ providedIn: 'root' })
export class LiveVoiceService {
  private voice = inject(VoiceService);
  private chat = inject(ChatService);
  private session = inject(SessionService);
  private door = inject(ChatDoorService);

  state = signal<LiveState>('off');
  partial = signal('');
  error = signal('');
  /** The microphone is closed for a while: she goes on speaking, he is not heard. */
  readonly muted = signal(false);
  /** The sentence being spoken, and the last one he said (the page shows them big). */
  readonly saying = signal('');
  readonly said = signal('');
  /** An answer no voice could read: it stays written until he speaks again. */
  readonly unread = signal('');
  /** Kept small in a corner while he looks at the pages. */
  readonly small = signal(false);

  private stream: MediaStream | null = null;
  private mic = new MicLevel();
  private timer: number | undefined;
  private silenceMs = 1250;
  private floor = 0.01;
  private loudFor = 0;
  private quietFor = 0;
  private mode = 'auto';

  // hearing
  private rec: MediaRecorder | null = null;
  private mime = 'audio/webm';
  private parts: Blob[] = [];
  private listenId = '';
  private seq = 0;
  private sending: Promise<unknown> = Promise.resolve();
  private heardAt = 0;

  // speaking
  private answerId = '';
  private sayId = '';
  private sentLen = 0;
  private sayChain: Promise<unknown> = Promise.resolve();
  private queue: { sound: Blob; text: string }[] = [];
  private audio: HTMLAudioElement | null = null;
  private out: AudioContext | null = null;
  private outLevel: AnalyserNode | null = null;
  private outBuf = new Uint8Array(256);
  private answerDone = false;
  private sayDone = false;

  get on() { return this.state() !== 'off'; }

  /** How loud who is speaking is now, 0…1: the microphone while he speaks, her voice while she does. */
  level(): number {
    if (this.state() !== 'speaking') return this.muted() ? 0 : Math.min(1, Math.sqrt(this.mic.read() * 5));
    if (!this.audio || !this.outLevel || this.out?.state !== 'running') return this.audio ? .45 : 0;
    this.outLevel.getByteTimeDomainData(this.outBuf);
    let sum = 0;
    for (const v of this.outBuf) sum += (v - 128) * (v - 128);
    return Math.min(1, Math.sqrt(Math.sqrt(sum / this.outBuf.length) / 128 * 4));
  }
  /** How much of the sentence has been spoken, 0…1. */
  spoken(): number { const a = this.audio; return a && a.duration > 0 && isFinite(a.duration) ? Math.min(1, a.currentTime / a.duration) : 0; }

  async start(mode = 'auto'): Promise<void> {
    if (this.on) return;
    this.small.set(false);
    this.muted.set(false);
    this.unread.set('');
    this.said.set('');
    try {                                         // opened by his tap: later the browser would keep it asleep
      this.out = new AudioContext();
      void this.out.resume();
      this.outLevel = this.out.createAnalyser();
      this.outLevel.fftSize = 256;
      this.outLevel.connect(this.out.destination);
    } catch { this.out = null; }
    this.mode = mode;
    this.state.set('starting');
    this.error.set('');
    await this.door.begin();
    try {
      const cfg = await this.voice.get<any>('live').catch(() => ({}));
      this.silenceMs = Number(cfg?.silence_ms) || this.silenceMs;
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (!this.on) { stream.getTracks().forEach(t => t.stop()); return; }   // closed while the browser was asking
      this.stream = stream;
      this.mic.open(stream);
    } catch {
      this.error.set(tr('The browser doesn\'t give me the microphone.'));
      this.stop();
      return;
    }
    this.mime = (recorderMime() || 'audio/webm').split(';')[0];
    this.state.set('listening');
    this.timer = window.setInterval(() => this.tick(), TICK_MS);
  }

  stop(): void {
    window.clearInterval(this.timer);
    this.timer = undefined;
    this.cancelSpeaking();
    if (this.rec) { try { this.rec.stop(); } catch { /* */ } this.rec = null; }
    this.stream?.getTracks().forEach(t => t.stop());
    this.stream = null;
    this.mic.close();
    void this.out?.close().catch(() => undefined);
    this.out = this.outLevel = null;
    this.partial.set('');
    this.state.set('off');
  }

  /** «Interrupt»: stop the voice (and the answer still being written), listen again. */
  interrupt(): void {
    if (this.chat.isStreaming()) this.chat.cancelStream();
    this.cancelSpeaking();
    if (this.on) this.state.set('listening');
  }

  /** «Show»: a photo in the conversation by voice; she says what she sees. */
  show(photo: File): void {
    if (!this.on) return;
    this.cancelSpeaking();
    if (this.chat.isStreaming()) this.chat.cancelStream();
    this.state.set('thinking');
    this.partial.set('');
    this.said.set('');
    void this.chat.sendDocument(photo, '', this.session.sessionId() || '', this.mode, this.door.packet() || undefined);
    this.followAnswer();
  }

  // ── microphone level ───────────────────────────────────────────────────
  private tick(): void {
    const lvl = this.muted() ? 0 : this.mic.read();
    const st = this.state();
    if (st === 'listening' || st === 'thinking') this.floor = this.floor * 0.97 + Math.min(lvl, 0.05) * 0.03;
    const loud = lvl > Math.max(0.02, this.floor * 3);
    this.loudFor = loud ? this.loudFor + TICK_MS : 0;
    this.quietFor = loud ? 0 : this.quietFor + TICK_MS;
    if (st === 'listening' && this.loudFor >= SPEECH_START_MS) void this.beginHearing();
    else if (st === 'hearing' && this.quietFor >= this.silenceMs) void this.endHearing();
    else if (st === 'speaking' && lvl > Math.max(0.05, this.floor * 6) && this.loudFor >= BARGE_IN_MS) {
      this.interrupt();
      void this.beginHearing();
    }
  }

  // ── hearing: mic → listen stream ───────────────────────────────────────
  private async beginHearing(): Promise<void> {
    if (!this.stream || this.rec) return;
    this.state.set('hearing');
    this.partial.set('');
    this.unread.set('');
    this.parts = [];
    this.seq = 0;
    this.listenId = '';
    this.heardAt = performance.now();
    const rec = new MediaRecorder(this.stream, recorderMime() ? { mimeType: recorderMime() } : undefined);
    this.rec = rec;
    const opened = this.voice.post<any>('listen', { mime_type: this.mime, use_case: 'webui.live.listening' })
      .then(r => { this.listenId = r.stream_id; }).catch(() => { this.listenId = ''; });
    this.sending = opened;
    rec.ondataavailable = e => {
      if (!e.data.size) return;
      this.parts.push(e.data);
      const seq = this.seq++;
      const chunk = e.data;
      this.sending = this.sending.then(async () => {
        if (!this.listenId) return;
        const r = await this.voice.post<any>(`listen/${this.listenId}/chunk`, { seq, audio_b64: await blobToB64(chunk) })
          .catch(() => null);
        if (!r) { this.listenId = ''; return; }       // a hole in the stream spoils the rest: the whole recording is sent at the end
        if (r.partial && this.state() === 'hearing') this.partial.set(r.partial);
      });
    };
    rec.start(CHUNK_MS);
  }

  private async endHearing(): Promise<void> {
    const rec = this.rec;
    if (!rec) return;
    this.rec = null;
    this.state.set('thinking');
    const seconds = (performance.now() - this.heardAt) / 1000;
    await new Promise<void>(resolve => { rec.onstop = () => resolve(); rec.stop(); });
    await this.sending;
    const id = uid();
    const blob = new Blob(this.parts, { type: this.mime });
    let text = '';
    try {
      const heard = this.listenId
        ? await this.voice.post<any>(`listen/${this.listenId}/end`, { keep: { kind: 'recording', message_id: id } }).catch(() => null) : null;
      const out = heard ?? await this.voice.transcribe(blob, this.mime, id, 'webui.live.listening');
      text = String(out?.text || '').trim();
    } catch { text = ''; }
    this.partial.set('');
    if (!this.on) return;
    if (!text) { this.state.set('listening'); return; }
    this.said.set(text);
    this.chat.messages.update(msgs => [...msgs, { id, role: 'user', content: text, timestamp: new Date(),
                                                  audio: { url: URL.createObjectURL(blob), seconds } }]);
    await this.chat.sendMessage(text, this.session.sessionId() || '', this.mode, 'generic', this.door.packet() || undefined, id, true);
    this.followAnswer();
  }

  // ── speaking: answer text → say stream → sentences played in order ─────
  private followAnswer(): void {
    this.answerId = this.chat.currentStreamingId() || '';
    this.sayId = '';
    this.sentLen = 0;
    this.queue = [];
    this.answerDone = false;
    this.sayDone = false;
    this.sayChain = this.voice.post<any>('say', { format: PLAY_FORMAT, use_case: 'webui.live.voice' })
      .then(r => { this.sayId = r.stream_id; }).catch(() => { this.sayId = ''; });
    const poll = window.setInterval(() => {
      if (!this.on || this.state() === 'hearing' || this.state() === 'listening' && !this.answerId) { window.clearInterval(poll); return; }
      const msg = this.chat.messages().find(m => m.id === this.answerId);
      if (!msg) { window.clearInterval(poll); this.state.set('listening'); return; }
      const text = speakableText(msg.content);
      if (text.length > this.sentLen && !msg.isStreaming || text.length > this.sentLen + 40) {
        const delta = text.slice(this.sentLen);
        this.sentLen = text.length;
        this.pushSay('text', delta);
      }
      if (!msg.isStreaming && !this.answerDone) {
        this.answerDone = true;
        window.clearInterval(poll);
        if (msg.error || !text) { this.state.set('listening'); return; }
        // A question with choices arrives right after the answer: its options are said too (the card is not seen).
        const answerId = this.answerId;
        window.setTimeout(() => {
          if (answerId !== this.answerId) return;
          const extra = spokenOptions(this.chat.pendingQuestion());
          if (extra) this.pushSay('text', ` ${extra}`);
          this.pushSay('end', '', answerId);
        }, QUESTION_WAIT_MS);
      }
    }, 300);
  }

  private pushSay(step: 'text' | 'end', delta: string, keepId = ''): void {
    const answerId = this.answerId;
    this.sayChain = this.sayChain.then(async () => {
      if (answerId !== this.answerId) return;
      if (!this.sayId) {                              // no voice: the answer is on the page, he can speak again
        if (step === 'end') {
          const written = this.chat.messages().find(m => m.id === answerId);
          this.unread.set(written ? speakableText(written.content) : '');
          this.sayDone = true;
          this.playNext();
        }
        return;
      }
      const body: any = step === 'text' ? { delta } : { keep: { kind: 'generated', message_id: keepId } };
      const r = await this.voice.post<any>(`say/${this.sayId}/${step}`, body).catch(() => null);
      if (answerId !== this.answerId) return;
      for (const b of r?.blocks || []) this.queue.push({ sound: b64ToBlob(b.audio_b64, b.mime_type || 'audio/mpeg'), text: String(b.text || '') });
      if (step === 'end') this.sayDone = true;
      this.playNext();
    });
  }

  private playNext(): void {
    if (this.audio || !this.on) return;
    const next = this.queue.shift();
    if (!next) {
      if (this.sayDone && (this.state() === 'speaking' || this.state() === 'thinking')) this.state.set('listening');
      return;
    }
    this.state.set('speaking');
    this.loudFor = 0;
    this.saying.set(next.text);
    const url = URL.createObjectURL(next.sound);
    const el = new Audio(url);
    this.audio = el;
    // Only through a running context: an asleep one would play it without sound.
    if (this.out?.state === 'running' && this.outLevel) { try { this.out.createMediaElementSource(el).connect(this.outLevel); } catch { /* heard anyway */ } }
    const done = () => { URL.revokeObjectURL(url); if (this.audio === el) { this.audio = null; this.playNext(); } };
    el.onended = done;
    el.onerror = done;
    el.play().catch(done);
  }

  private cancelSpeaking(): void {
    this.answerId = '';
    this.queue = [];
    this.sayDone = true;
    this.saying.set('');
    if (this.audio) { this.audio.pause(); this.audio = null; }
  }
}
