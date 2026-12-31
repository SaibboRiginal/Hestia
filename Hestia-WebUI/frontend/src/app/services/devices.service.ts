import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { tr } from '../core/i18n';

export interface DeviceVisit { at: string; until: string; home: boolean; }
export interface Device { id: string; name: string; kind: string; client: string; app?: boolean; online: boolean; blocked: boolean; created_at: string; visits: DeviceVisit[]; }
export interface WaitingDevice { id: string; name: string; kind: string; client: string; number: string; home: boolean; needs_code: boolean; was: string; can_be: { id: string; name: string; blocked: boolean }[]; }
export interface DevicesState {
  me: string; how: string; closed: boolean; authenticator: boolean; recovery_left: number; telegram_stopped: boolean;
  /** The owner's bot, "" = none; where the app of phone and tablet is. */
  bot: string; app_url: string;
  devices: Device[]; waiting: WaitingDevice[];
}
export interface Asked { request_id: string; claim: string; number: string; expires_in: number; codes?: boolean; }

/** Recognised devices (docs/work/2026-12-24-app-on-phone-and-tablet §3.4), `/api/webui/devices`. */
@Injectable({ providedIn: 'root' })
export class DevicesService {
  private http = inject(HttpClient);
  private api = '/api/webui/devices';

  state() { return firstValueFrom(this.http.get<DevicesState>(this.api)); }
  post<T = { status: string }>(path: string, body: object = {}) { return firstValueFrom(this.http.post<T>(`${this.api}/${path}`, body)); }
  rename(id: string, name: string) { return firstValueFrom(this.http.put(`${this.api}/${id}`, { name })); }
  remove(id: string) { return firstValueFrom(this.http.delete(`${this.api}/${id}`)); }

  /** What this browser is, as a person would call it. */
  here(): { name: string; kind: string } {
    const ua = navigator.userAgent;
    const android = /Android/.test(ua);
    // A tablet that asks for the «desktop site» (Samsung does it by itself) calls itself Linux or Mac: it is told by the finger.
    const finger = !android && /Linux|Mac OS/.test(ua) && !/iPhone/.test(ua) && navigator.maxTouchPoints > 0 && matchMedia('(pointer: coarse)').matches;
    const kind = /iPad/.test(ua) || finger || (android && !/Mobile/.test(ua)) ? 'tablet' : android || /iPhone/.test(ua) ? 'phone' : 'computer';
    const os = android || finger && /Linux/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) || finger ? 'iOS' : /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'macOS' : 'Linux';
    const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : 'Safari';
    const what = kind === 'phone' ? tr('Phone') : kind === 'tablet' ? tr('Tablet') : tr('Computer');
    return { name: `${what} ${os} (${browser})`, kind };
  }
}

/** The sentence of the server, or a plain one. */
export function deviceError(e: any): string {
  return typeof e?.error?.detail === 'string' ? e.error.detail : tr('Not reachable at the moment');
}
