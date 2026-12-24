import { Injectable, computed, signal } from '@angular/core';

/**
 * Whether Hestia answers, not whether there is a network: with mobile data on and nobody answering, the browser says
 * «online» and every page would wait. A call that fails, or is slow, asks for a look; while nobody answers it looks
 * again by itself (docs/work/2026-12-24-app-on-phone-and-tablet §3.2).
 */
@Injectable({ providedIn: 'root' })
export class ConnectionService {
  readonly online = signal(typeof navigator === 'undefined' || navigator.onLine);
  /** home = the home network · outside = through the way from outside · off = not connected. */
  readonly place = computed<'home' | 'outside' | 'off'>(() => !this.online() ? 'off' : homeHost(location.hostname) ? 'home' : 'outside');
  private looking: Promise<boolean> | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private tries = 0;

  constructor() {
    window.addEventListener('offline', () => this.set(false));
    window.addEventListener('online', () => void this.look());
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !this.online()) void this.look(); });
    if (!this.online()) this.again();
  }

  /** Asks Hestia for a sign of life. One question at a time. */
  look(): Promise<boolean> {
    return this.looking ??= (async () => {
      let ok = false;
      try { ok = (await fetch('/health', { cache: 'no-store', signal: AbortSignal.timeout(3000) })).ok; } catch { /* nobody */ }
      this.looking = null;
      this.set(ok);
      return ok;
    })();
  }

  private set(ok: boolean): void {
    this.online.set(ok);
    if (ok) { this.tries = 0; if (this.timer) clearTimeout(this.timer); this.timer = null; } else this.again();
  }

  /** 3 s, then slower, at most a minute; only while the page is looked at. */
  private again(): void {
    if (this.timer) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      if (document.hidden || !navigator.onLine) return this.again();
      void this.look();
    }, Math.min(60_000, 3000 * 1.6 ** this.tries++));
  }
}

/** Same rule as the server's `LocalAccess.IsHomeHost`. */
export function homeHost(host: string): boolean {
  const h = host.replace(/^\[|\]$/g, '').toLowerCase();
  if (/^(127|10)\.|^192\.168\.|^172\.(1[6-9]|2\d|3[01])\.|^169\.254\.|^::1$|^f[cd]|^fe80:/.test(h) && /^[\d.:a-f]+$/.test(h)) return true;
  return !h.includes('.') || /\.(local|lan|home|internal|localhost|home\.arpa)$/.test(h);
}
