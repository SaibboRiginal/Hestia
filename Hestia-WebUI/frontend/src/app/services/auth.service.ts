import { Injectable, signal, computed, inject } from '@angular/core';
import { DeviceCopy } from './device-copy.service';
import { HttpClient } from '@angular/common/http';
import { phoneApp } from '../core/phone-app';
import { firstValueFrom } from 'rxjs';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private http = inject(HttpClient);
  private copy = inject(DeviceCopy);
  private apiBase = '/api/webui';
  private accessCheck: Promise<boolean> | null = null;

  token = signal<string | null>(localStorage.getItem('hestia_token'));
  /** Opened from the home network: the server needs no token (never through the Cloudflare tunnel). */
  local = signal(false);
  /** Every device must be recognised: a new one asks to enter (docs/work/2026-12-24-app-on-phone-and-tablet). */
  deviceNeeded = signal(false);
  /** The app on phone and tablet enters with its own key, not with a token. */
  private device = signal(phoneApp?.device || '');
  isAuthenticated = computed(() => phoneApp ? this.device() !== '' : this.local() || (this.token() !== null && this.token()!.length >= 32));

  /** Telegram's signed launch data when the page was opened as a Mini App (read once: the router drops the hash). */
  private telegramInitData = AuthService.readTelegramInitData();

  private static readTelegramInitData(): string {
    const fromScript = (window as any).Telegram?.WebApp?.initData;
    if (fromScript) return String(fromScript);
    const hash = new URLSearchParams((location.hash || '').replace(/^#/, ''));
    return hash.get('tgWebAppData') || '';
  }

  /** Opened inside Telegram: log in with the signed launch data (the bot checks it is the owner). */
  private async telegramLogin(): Promise<boolean> {
    if (!this.telegramInitData) return false;
    try {
      const resp = await firstValueFrom(this.http.post<{ status: string; token: string }>(
        `${this.apiBase}/auth/telegram`, { initData: this.telegramInitData }));
      if (resp.status === 'ok' && resp.token) {
        this.token.set(resp.token);
        localStorage.setItem('hestia_token', resp.token);
        return true;
      }
    } catch {
      // not the owner, or the bot is not reachable: the login page asks for the token as usual
    }
    this.telegramInitData = '';
    return false;
  }

  /** Asks the server once whether this browser needs the token. Error → token required. */
  checkAccess(): Promise<boolean> {
    if (phoneApp) { this.deviceNeeded.set(true); return Promise.resolve(this.device() !== ''); }
    this.accessCheck ??= firstValueFrom(
      this.http.get<{ local: boolean; tokenRequired: boolean; deviceNeeded?: boolean }>(`${this.apiBase}/auth/access`)
    ).then(async r => {
      if (r?.tokenRequired && this.telegramInitData) await this.telegramLogin();
      this.deviceNeeded.set(!!r?.deviceNeeded);
      const local = !!r?.local && !r.tokenRequired;
      if (local) localStorage.setItem('hestia_local', '1'); else localStorage.removeItem('hestia_local');
      return local;
    // Offline (PWA, status 0): keep the last answer so the home-network app still opens without a token.
    }).catch(e => e?.status === 0 && localStorage.getItem('hestia_local') === '1').then(local => {
      this.local.set(local);
      return local;
    });
    return this.accessCheck;
  }

  /** null = the server did not answer: the token may well be right. */
  async login(token: string): Promise<boolean | null> {
    try {
      const resp = await firstValueFrom(
        this.http.post<{ status: string; expiresInSeconds: number }>(
          `${this.apiBase}/auth/login`, { token }
        )
      );
      if (resp.status === 'ok') {
        this.token.set(token);
        localStorage.setItem('hestia_token', token);
        return true;
      }
    } catch (e) {
      const status = (e as { status?: number })?.status ?? 0;
      if (status === 0 || status >= 500) return null;
    }
    return false;
  }

  /** This browser is a recognised device now: its own token replaces whatever let it in before. Kept like the
   *  login one: on plain http the browser has no key store (the app at the https address uses a key instead). */
  recognised(token: string, device = ''): void {
    if (phoneApp) { this.device.set(device); void phoneApp.recognised(device); return; }
    this.token.set(token);
    localStorage.setItem('hestia_token', token);
    this.local.set(false);
    this.deviceNeeded.set(false);
    this.accessCheck = null;
  }

  /** `forget` false = refused by Hestia: the app keeps its key, so a device let in again enters by itself. */
  logout(forget = true): void {
    if (phoneApp) { this.device.set(''); if (forget) void phoneApp.forget(); }
    this.token.set(null);
    this.local.set(false);
    this.accessCheck = null;   // asked again on the next navigation (e.g. local access switched off)
    for (const k of ['hestia_token', 'hestia_today_copy', 'hestia_tiles_copy', 'hestia_catalog_copy']) localStorage.removeItem(k);
    navigator.serviceWorker?.controller?.postMessage('logout');   // drop cached catalog/settings/bundles
    void this.copy.clear();                                       // and what the device kept of the pages
  }

  getToken(): string | null {
    return this.token();
  }
}
