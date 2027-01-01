import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { tr } from '../../core/i18n';
import { whyNot } from '../../core/why';

/** Guided setup «Welcome» (docs/work/2026-10-30-one-click-setup §4.2): browser → WebUI → Hub → Hephaestus. */
export interface SetupState {
  completed: boolean;
  /** false: this Hestia is installed without the voice (a small computer always on). */
  voice_available?: boolean;
  later: string[];
  /** Empty until listening and voice were confirmed. */
  voice?: Record<string, unknown>;
  /** ``done`` (``recipe`` on a home set up before 1.2): somebody can answer; ``summary`` = who, in one sentence. */
  brain: { done?: boolean; recipe?: string; summary?: string };
  hardware: { os?: string; ram_gb?: number; gpu?: string; vram_gb?: number; free_gb?: number };
  /** ``token_hint`` and ``hint``: what may be told of a saved secret (``hestia_common.secret_hint``). */
  telegram: { token: boolean; token_hint?: string; owner: boolean; linked: boolean; code_active: boolean };
  backup: { passphrase: boolean; hint?: string };
}
/** Any module's download (models through Ollama, voices in Hestia's data folder), as the Download page lists them. */
export interface Download { module?: string; id: string; what: string; source?: string;
  state: 'queued' | 'running' | 'paused' | 'done' | 'error'; size: number; done: number;
  speed?: number; eta_s?: number | null; error?: string; stalled?: boolean; trouble?: string; }
export interface Outcome { ok: boolean; detail?: string; }
export interface TunnelState { on: boolean; url: string; detail?: string; phase?: '' | 'start' | 'download' | 'address' | 'ready' | 'error'; }

@Injectable({ providedIn: 'root' })
export class SetupApi {
  private http = inject(HttpClient);
  private base = '/api/webui/setup';

  private get<T>(path: string) { return firstValueFrom(this.http.get<T>(`${this.base}/${path}`)); }
  private post<T>(path: string, body: object = {}) { return firstValueFrom(this.http.post<T>(`${this.base}/${path}`, body)); }

  state() { return this.get<SetupState>('state'); }
  later(step: string) { return this.post<SetupState>('later', { step }); }
  complete() { return this.post<SetupState>('complete'); }
  /** «The models are ready»: the assistant's first message, written with the models just chosen. */
  hello() { return this.post<{ ok: boolean; text?: string; model?: string; provider?: string; detail?: string }>('brain/hello'); }
  /** The models are chosen on their own page (saved there at once): here only «done», refused when nobody can answer. */
  apply() { return this.post<Outcome>('brain/apply'); }
  /** Listening and voice, chosen on their own page (saved there at once): done, and what runs at home starts to arrive. */
  voiceApply() { return this.post<Outcome & { queued?: string[] }>('voice/apply'); }
  pulls() { return this.get<{ downloads: Download[] }>('brain/pulls').then(r => r.downloads || []); }
  /** Every download of every module (models and voices): the same list as the Download page. */
  allDownloads() {
    return firstValueFrom(this.http.get<{ downloads: Download[] }>('/api/webui/downloads')).then(r => r.downloads || []);
  }
  downloadOp(d: Download, op: string) {
    return firstValueFrom(this.http.post(`/api/webui/downloads/${encodeURIComponent(d.module || '')}/${op}`, { id: d.id }));
  }
  telegramToken(token: string) { return this.post<Outcome & { code?: string; expires_in?: number }>('telegram/token', { token }); }
  telegramCode() { return this.post<{ code: string; expires_in: number }>('telegram/code'); }
  backup(passphrase: string) { return this.post<Outcome>('backup', { passphrase }); }
  /** «Away from home»: the Cloudflare quick tunnel to this WebUI (Hephaestus starts/stops it). */
  tunnel() { return this.get<TunnelState>('tunnel'); }
  setTunnel(on: boolean) { return this.post<TunnelState>('tunnel', { on }); }
}

/** Plain words for an HTTP error of these endpoints. */
export function setupError(e: any): string {
  return Array.isArray(e?.error?.detail) ? tr('Check the value entered.')
    : typeof e?.error?.detail === 'string' && /\D/.test(e.error.detail) ? e.error.detail : whyNot(e);
}
