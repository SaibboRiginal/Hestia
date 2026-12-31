import { Injectable, inject, signal } from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs';
import { PluginsService } from '../features/plugins/plugins.service';

/** One suggestion of the «Now» row (GET /api/metis/now). */
export interface NowItem { tool: string; title: string; module: string; args: Record<string, unknown>; reason: string; source: string; }
/** One feature of «Discover» (GET /api/metis/discover). */
export interface DiscoverItem { tool: string; title: string; description: string; module: string; uses: number; reason: string;
  area?: string; area_label?: string; area_icon?: string; area_order?: number; }

type TapKind = 'tool' | 'page' | 'action';
interface Tap { client: 'webui'; kind: TapKind; ref: string; label?: string; at: string; }

const FLUSH_MS = 20_000;
const MAX_BATCH = 40;
/** Offline for days: only the latest are worth sending. */
const MAX_KEPT = 400;

/**
 * Usage taps and suggestions of the WebUI (dossier 2026-10-24-whole-cindy-brainstorm C11 + C14, W7): every page
 * opened and every action run becomes a tap, sent in batches to Metis (`POST /api/metis/usage`) so «Now» learns
 * from this client too; reads «Now» and «Discover». Everything goes through the Metis plugin door (api_prefix
 * /api/metis/), never a new URL.
 */
@Injectable({ providedIn: 'root' })
export class MetisService {
  private plugins = inject(PluginsService);
  private router = inject(Router);
  private queue: Tap[] = [];
  private timer: ReturnType<typeof setTimeout> | null = null;
  private started = false;
  private lastPage = '';

  readonly now = signal<NowItem[]>([]);
  readonly nowLoaded = signal(false);

  start(): void {
    if (this.started) return;
    this.started = true;
    this.router.events.pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd)).subscribe(e => this.pageTap(e.urlAfterRedirects));
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') void this.flush(); });
  }

  /** A page opened: `/p/<module>/<page>` (module pages) or the WebUI's own page; detail ids are dropped. */
  private pageTap(url: string): void {
    const path = url.split('?')[0].split('#')[0];
    let ref = '';
    const m = /^\/p\/([^/]+)\/([^/]+)/.exec(path);
    if (m) ref = `${decodeURIComponent(m[1])}.${decodeURIComponent(m[2])}`;
    else if (/^\/d\//.test(path)) ref = 'webui.dashboard';
    else if (path.length > 1) ref = `webui.${path.slice(1).split('/')[0]}`;
    if (!ref || ref === this.lastPage) return;
    this.lastPage = ref;
    this.tap('page', ref);
  }

  tap(kind: TapKind, ref: string, label?: string): void {
    if (!ref) return;
    this.queue.push({ client: 'webui', kind, ref: ref.slice(0, 120), label: label?.slice(0, 120), at: new Date().toISOString() });
    if (this.queue.length >= MAX_BATCH) { void this.flush(); return; }
    this.timer ??= setTimeout(() => void this.flush(), FLUSH_MS);
  }

  private async flush(): Promise<void> {
    if (this.timer) { clearTimeout(this.timer); this.timer = null; }
    if (!this.queue.length || !this.plugins.modules().has('metis')) return;
    const taps = this.queue.splice(0, MAX_BATCH);
    const r = await this.plugins.call('metis', 'POST', '/api/metis/usage', { body: { taps } });
    if (!r.ok && r.status === 0) this.queue = [...taps, ...this.queue].slice(-MAX_KEPT);   // offline: retry on the next tap, the oldest go first
  }

  async loadNow(): Promise<void> {
    if (!this.plugins.modules().has('metis')) { this.now.set([]); this.nowLoaded.set(true); return; }
    const r = await this.plugins.call<{ items?: NowItem[] }>('metis', 'GET', '/api/metis/now', { query: { client: 'webui' } });
    if (r.ok) this.now.set((r.data?.items ?? []).slice(0, 6));
    this.nowLoaded.set(true);
  }

  async discover(): Promise<{ ok: boolean; items: DiscoverItem[]; total: number; tools: number; error?: string }> {
    const r = await this.plugins.call<{ items?: DiscoverItem[]; total?: number; tools?: number }>('metis', 'GET', '/api/metis/discover', { query: { client: 'webui', limit: 50 } });
    return { ok: r.ok, error: r.error, items: r.data?.items ?? [], total: r.data?.total ?? 0, tools: r.data?.tools ?? 0 };
  }

  /** Opens a tool on the «Commands» page with its arguments filled (and run at once when it needs nothing more). */
  open(tool: string, args: Record<string, unknown> = {}, label?: string): void {
    this.tap('tool', tool, label);
    const params: Record<string, string> = { command: tool, run: '1' };
    if (Object.keys(args).length) params['args'] = JSON.stringify(args);
    void this.router.navigateByUrl(this.plugins.link('mcp', 'commands', params));
  }
}
