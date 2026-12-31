import { locale, tr } from '@hestia/webui-sdk';
/** Helpers shared by the Voice page: API prefix, labels, audio in the browser (play base64, record the mic). */
export const API = '/api/voice';

export const STATES: Record<string, { label: string; tone: string }> = {
  ready: { label: tr('m::ready'), tone: 'success' },
  no_key: { label: tr('the key is missing'), tone: 'warning' },
  no_url: { label: tr('the address is missing'), tone: 'warning' },
  not_installed: { label: tr('not installed'), tone: 'warning' },
  downloading: { label: tr('downloading the model'), tone: 'info' },
  // A service that has finished its day is a normal day: grey, never a warning.
  quota: { label: tr('Finished for now'), tone: 'neutral' },
  limit: { label: tr('At the limit you set'), tone: 'neutral' },
  missing: { label: tr('provider removed'), tone: 'danger' },
  wrong_direction: { label: tr('wrong direction'), tone: 'danger' },
};

export const DIRECTIONS = [{ value: 'listen', label: tr('Listening (voice → text)') }, { value: 'voice', label: tr('Voice (text → speech)') }];

export function slug(s: string): string {
  return s.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '');
}

export function clone<T>(v: T): T { return JSON.parse(JSON.stringify(v ?? {})); }

export function bytes(n: number | null | undefined): string {
  const v = Number(n || 0);
  if (v < 1024 * 1024) return `${Math.round(v / 1024)} KB`;
  if (v < 1024 ** 3) return `${(v / 1024 / 1024).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB`;
  return `${(v / 1024 ** 3).toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })} GB`;
}

export function secs(n: number | null | undefined): string {
  const v = Math.round(Number(n || 0));
  return v < 60 ? `${v} s` : `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`;
}

export function when(iso: string | null | undefined): string {
  if (!iso) return '–';
  const d = new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function money(eur: number | null | undefined): string {
  const v = Number(eur || 0);
  const d = v < 0.01 ? 4 : 2;
  return v ? `${v.toLocaleString(locale(), { minimumFractionDigits: d, maximumFractionDigits: d })} €` : '0 €';
}

/** Plays base64 audio; returns the element so the caller can stop it. */
export function playB64(b64: string, mime = 'audio/ogg'): HTMLAudioElement {
  const raw = atob(b64);
  const buf = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) buf[i] = raw.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([buf], { type: mime }));
  const el = new Audio(url);
  el.onended = () => URL.revokeObjectURL(url);
  el.play().catch(() => URL.revokeObjectURL(url));
  return el;
}

export function blobToB64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(',', 2)[1] || '');
    r.onerror = () => reject(r.error);
    r.readAsDataURL(blob);
  });
}

/** Microphone recorder (webm/opus where the browser has it). */
export class Recorder {
  private rec: MediaRecorder | null = null;
  private parts: Blob[] = [];
  private stream: MediaStream | null = null;
  mime = '';

  async start(): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const types = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
    const mime = types.find(t => (window as any).MediaRecorder?.isTypeSupported?.(t)) || '';
    this.rec = new MediaRecorder(this.stream, mime ? { mimeType: mime } : undefined);
    this.mime = (this.rec.mimeType || mime || 'audio/webm').split(';')[0];
    this.parts = [];
    this.rec.ondataavailable = e => { if (e.data.size) this.parts.push(e.data); };
    this.rec.start();
  }

  stop(): Promise<Blob | null> {
    return new Promise(resolve => {
      if (!this.rec) { resolve(null); return; }
      this.rec.onstop = () => {
        this.stream?.getTracks().forEach(t => t.stop());
        resolve(this.parts.length ? new Blob(this.parts, { type: this.mime }) : null);
        this.rec = null;
      };
      this.rec.stop();
    });
  }
}
