import { MascotService } from '../../services/mascot.service';
import { ApplicationRef, EnvironmentInjector, Injectable, computed, createComponent, effect, inject, signal, untracked } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AuthService } from '../../services/auth.service';
import { AssistantService } from '../../services/assistant.service';
import { DialogService, ToastService } from '../../ui';
import { OwnerPrefsService } from '../../core/prefs/owner-prefs.service';
import { ThemeService } from '../../core/theme/theme.service';
import { CentralSettingsApi, apiError } from '../settings/central-settings.api';
import {
  Dashboard, DashboardItem, PluginBundle, PluginCatalog, PluginModule, PluginPage, PluginWidget, QuickActionDef, WidgetSize, SideGroup, SideLink, SideMonth,
} from './plugins.types';
import { cleaned, filled, mayKeep, readyNow, rowsOf } from '../../core/local-copy';
import { PageFacts } from './page-facts';
import { kvStore } from '../../core/kv-store';
import { Outbox, Sent, Waiting, mayWait } from '../../core/outbox';
import { phoneApp } from '../../core/phone-app';
import { uid } from '../../core/uid';
import { DeviceCopy } from '../../services/device-copy.service';
import { ConnectionService } from '../../services/connection.service';
import { tr, named, localize } from '../../core/i18n';
import { comesBack, why } from '../../core/why';

/** WebUI settings that hold this client's plugin configuration (Themis, user scope, client layer "webui"). */
export const CFG = {
  hidden: 'webui.plugins.hidden',
  order: 'webui.plugins.order',
  quick: 'webui.home.quick',
  dashboards: 'webui.dashboards',
  prefs: 'webui.plugins.prefs',
  pinned: 'webui.sidebar.pinned',
  collapsed: 'webui.sidebar.collapsed',
} as const;

export const SIZE_SPAN: Record<WidgetSize, { c: number; r: number }> = { s: { c: 1, r: 1 }, m: { c: 2, r: 1 }, l: { c: 2, r: 2 }, xl: { c: 4, r: 2 } };

type HostEvent = 'refresh' | 'theme' | 'visible' | 'hidden' | 'online' | 'offline' | 'read';
const BASE = '/api/webui/plugins';
/** The page waits this long for the true answer; then it opens with the copy and changes when the answer comes. */
const SOON_MS = 150;
/** Ready-made dashboard of the core modules' `auto` widgets (SPEC docs/work/2026-10-18-core-modules-and-external-mcp §A6). */
/** Titled «System status» (2026-10-29): «System» is the sidebar page of the system modules, only one of each name. */
const SYSTEM_DASHBOARD: Dashboard = { id: 'system', title: tr('alt::System status'), icon: 'pulse', auto: true, kind: 'core', created_by: 'user', items: [] };

const CATALOG_COPY = 'hestia_catalog_copy';
function keptCatalog(): PluginCatalog | null {
  try { return JSON.parse(localStorage.getItem(CATALOG_COPY) || 'null') as PluginCatalog | null; } catch { return null; }
}

/**
 * Client plugins runtime (SPEC docs/work/2026-10-17-client-plugins §4): Hub catalog for client=webui, this client's
 * configuration (visibility, order, pinned quick actions, dashboards, plugin prefs), bundle loading and the host
 * API given to every plugin element. Module bundles are fetched with the access token and imported as blob
 * modules; their bare imports (`@hestia/webui-sdk`, `lit`) resolve to /plugins/_sdk/sdk.js via the import map.
 */
@Injectable({ providedIn: 'root' })
export class PluginsService {
  private http = inject(HttpClient);
  private auth = inject(AuthService);
  private router = inject(Router);
  private toasts = inject(ToastService);
  private dialogs = inject(DialogService);
  private assistant = inject(AssistantService);
  private mascot = inject(MascotService);
  private theme = inject(ThemeService);
  private ownerPrefs = inject(OwnerPrefsService);
  private settingsApi = inject(CentralSettingsApi);

  /** The one of the last time at once, then the real one: the first page never waits for it. */
  readonly catalog = signal<PluginCatalog | null>(keptCatalog());
  readonly catalogError = signal(false);
  readonly configLoaded = signal(false);
  readonly hidden = signal<string[]>([]);
  readonly order = signal<string[]>([]);
  readonly quickPins = signal<string[]>([]);
  readonly dashboardsCfg = signal<Dashboard[] | null>(null);   // null = never saved (Home is automatic)
  readonly prefs = signal<Record<string, Record<string, unknown>>>({});
  /** Sidebar arranged by the user: pinned entry ids (in order) and collapsed section keys. */
  readonly navPinned = signal<string[]>([]);
  readonly navCollapsed = signal<string[]>([]);
  /** Counters next to plugin pages that declare a `badge` (page id → number). */
  /** What the page on screen lists in the side bar (host.side). */
  readonly side = signal<SideGroup[]>([]);
  /** What is open on the page on screen, as the page says it (host.here): the chat opened from there has it attached. */
  readonly here = signal<{ about: string; hints: Record<string, string | number> } | null>(null, { equal: (a, b) => JSON.stringify(a) === JSON.stringify(b) });
  readonly badges = signal<Record<string, number>>({});
  private connection = inject(ConnectionService);
  private app = inject(ApplicationRef);
  private injector = inject(EnvironmentInjector);
  readonly online = this.connection.online;
  /** What this device keeps of the modules (docs/work/2026-12-24-app-on-phone-and-tablet §3.3). */
  readonly copy = inject(DeviceCopy);

  readonly modules = computed(() => new Map((this.catalog()?.modules ?? []).map(m => [m.module, m] as [string, PluginModule])));
  private readonly webui = computed(() => this.catalog()?.contributions?.webui ?? {});
  readonly allPages = computed(() => this.webui().page ?? []);
  readonly allWidgets = computed(() => this.webui().widget ?? []);
  readonly allQuick = computed(() => this.webui().quick_action ?? []);
  readonly settingsPanels = computed(() => this.webui().settings_panel ?? []);
  /** Search providers of the online modules («Search everything», Ctrl+K), in manifest order. */
  /** Areas that can be searched but are off now (the search says so instead of «nothing found»). */
  readonly searchesOff = computed(() => (this.webui().search ?? []).filter(s => s.online === false).map(s => s.label));
  readonly searches = computed(() => (this.webui().search ?? []).filter(s => s.online !== false).sort((a, b) => a.order - b.order));
  /** Every external service a module links (catalog type «connection»): page «Connections», Ctrl+K, setup. */
  readonly connections = computed(() => this.webui().connection ?? []);
  readonly bundles = computed(() => new Map((this.webui().bundle ?? []).map(b => [b.module, b] as [string, PluginBundle])));

  /** Sidebar pages: visible, top-level or children, in the user's order then the manifest order. */
  readonly navPages = computed(() => {
    const order = this.order();
    const rank = (p: PluginPage) => { const i = order.indexOf(p.id); return i < 0 ? 1000 + p.order : i; };
    return this.allPages().filter(p => !p.detail && !this.isHidden(p.id)).sort((a, b) => rank(a) - rank(b) || a.label.localeCompare(b.label));
  });
  readonly widgets = computed(() => this.allWidgets().filter(w => !this.isHidden(w.id)));
  readonly quickActions = computed(() => this.allQuick().filter(q => !this.isHidden(q.id)));

  /** Dashboards: the saved ones (or the automatic Home built from the domain modules' visible `auto` widgets), plus
   *  the ready-made «System» built from the core modules' `auto` widgets until the user deletes it. */
  readonly dashboards = computed<Dashboard[]>(() => {
    const saved = this.dashboardsCfg() ?? [];
    const list: Dashboard[] = saved.length ? saved : [{ id: 'home', title: tr('alt::Home'), icon: 'home', auto: true, created_by: 'user', items: [] }];
    const savedSystem = list.some(d => d.id === SYSTEM_DASHBOARD.id);
    return [...list, ...(savedSystem ? [] : [SYSTEM_DASHBOARD])]
      .filter(d => !d.removed)
      .map(d => d.id === SYSTEM_DASHBOARD.id && d.title === 'System' ? { ...d, title: SYSTEM_DASHBOARD.title } : d)
      .map(d => d.auto ? { ...d, items: this.autoItems(d.items, d.dismissed, d.kind ?? 'domain') } : d)
      .filter(d => savedSystem || d.id !== SYSTEM_DASHBOARD.id || d.items.length > 0);   // no core widget yet: no empty tab
  });

  private started = false;
  private bundleLoads = new Map<string, Promise<boolean>>();
  private listeners = new Map<string, Set<{ ev: HostEvent; cb: () => void }>>();

  constructor() {
    effect(() => { this.theme.active(); this.emitAll('theme'); });
    let was = this.online();
    effect(() => {
      const now = this.online();
      if (now === was) return;
      was = now;
      untracked(() => { this.emitAll(now ? 'online' : 'offline'); if (now) { void this.sendWaiting(); void this.refreshCatalog(); } });
    });
  }

  // ── lifecycle ────────────────────────────────────────────────────────
  start(): void {
    if (this.started) return;
    this.started = true;
    void this.sendWaiting();
    void this.refreshCatalog();
    void this.loadConfig();
    // Config too: a dashboard approved from a chat or from another device shows up without a reload.
    setInterval(() => { if (document.visibilityState === 'visible') { void this.refreshCatalog(); void this.loadConfig(); } }, 60_000);
    document.addEventListener('visibilitychange', () => {
      const visible = document.visibilityState === 'visible';
      this.emitAll(visible ? 'visible' : 'hidden');
      if (visible) void this.refreshCatalog();
    });
  }

  /** The catalog is here (asked for if it is not): who needs to know a module's kind before drawing. */
  async ready(): Promise<void> { if (!this.catalog()) await this.refreshCatalog(); }

  async refreshCatalog(fresh = false): Promise<void> {
    try {
      const cat = namedCatalog(await firstValueFrom(this.http.get<PluginCatalog>(`${BASE}/catalog`, { params: fresh ? { fresh: 'true' } : {} })));
      const prev = this.catalog();
      this.catalog.set(cat);
      this.catalogError.set(false);
      try { localStorage.setItem(CATALOG_COPY, JSON.stringify(cat)); } catch { /* private mode or full */ }
      void this.refreshBadges();
      void this.prepare();
      if (!prev) void this.copy.keepOnly(m => !!cat.contributions?.webui?.bundle?.find(b => b.module === m)?.offline);
      // A bundle whose version changed is reloaded on next use (elements already defined stay: definePlugin is idempotent).
      for (const b of cat.contributions?.webui?.bundle ?? []) {
        const old = prev?.contributions?.webui?.bundle?.find(x => x.module === b.module);
        if (old && old.version !== b.version) this.bundleLoads.delete(b.module);
      }
    } catch {
      this.catalogError.set(true);
    }
  }

  /** The saved configuration was read at least once: before that nothing may be written over it. */
  private configRead = false;
  /** Grows at every save: an answer asked for before it is already old. */
  private writes = 0;

  async loadConfig(): Promise<void> {
    const asked = this.writes;
    try {
      const page = await this.settingsApi.items('webui');
      this.ownerPrefs.take(page.items);
      if (asked !== this.writes) return;
      const val = (k: string) => page.items.find(i => i.key === k)?.value;
      this.hidden.set(asList(val(CFG.hidden)));
      this.order.set(asList(val(CFG.order)));
      this.quickPins.set(asList(val(CFG.quick)));
      const dash = val(CFG.dashboards) as { dashboards?: Dashboard[] } | undefined;
      this.dashboardsCfg.set(Array.isArray(dash?.dashboards) && dash!.dashboards.length ? dash!.dashboards : null);
      const prefs = val(CFG.prefs);
      this.prefs.set(prefs && typeof prefs === 'object' ? prefs as Record<string, Record<string, unknown>> : {});
      this.navPinned.set(asList(val(CFG.pinned)));
      this.navCollapsed.set(asList(val(CFG.collapsed)));
      this.configRead = true;
    } catch {
      /* Settings not reachable: what was read before, or the defaults (everything visible, automatic Home) */
    } finally {
      this.configLoaded.set(true);
    }
  }

  /** Saves one configuration key on this client's layer (Themis keeps history/undo). */
  async saveConfig(key: string, value: unknown): Promise<boolean> {
    if (!this.configRead) {
      // The value was built on the defaults: saved, it would wipe the owner's pages, pins and dashboards.
      await this.loadConfig();
      this.toasts.error(tr('Setting not saved: your choices were not read yet, try again'));
      return false;
    }
    this.writes++;
    try {
      await this.settingsApi.set(key, value, 'client');
      return true;
    } catch (e) {
      this.toasts.error(apiError(e, tr('Setting not saved')));
      return false;
    } finally {
      this.writes++;
    }
  }

  // ── visibility / ordering / pins ─────────────────────────────────────
  isHidden(id: string): boolean {
    const h = this.hidden();
    return h.includes(id) || h.includes(`${id.split('.')[0]}.*`);
  }

  async setHidden(id: string, hide: boolean): Promise<void> {
    const next = hide ? [...new Set([...this.hidden(), id])] : this.hidden().filter(x => x !== id);
    const prev = this.hidden();
    this.hidden.set(next);
    if (!(await this.saveConfig(CFG.hidden, next))) this.hidden.set(prev);
  }

  async setOrder(ids: string[]): Promise<void> {
    const prev = this.order();
    this.order.set(ids);
    if (!(await this.saveConfig(CFG.order, ids))) this.order.set(prev);
  }

  /** Pins/unpins a sidebar entry; a pinned entry leaves its own section (never shown twice). */
  async toggleNavPin(id: string): Promise<void> {
    const prev = this.navPinned();
    const next = prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id];
    this.navPinned.set(next);
    if (!(await this.saveConfig(CFG.pinned, next))) this.navPinned.set(prev);
  }

  async setNavPinned(ids: string[]): Promise<void> {
    const prev = this.navPinned();
    this.navPinned.set(ids);
    if (!(await this.saveConfig(CFG.pinned, ids))) this.navPinned.set(prev);
  }

  async toggleNavSection(key: string): Promise<void> {
    const prev = this.navCollapsed();
    const next = prev.includes(key) ? prev.filter(x => x !== key) : [...prev, key];
    this.navCollapsed.set(next);
    if (!(await this.saveConfig(CFG.collapsed, next))) this.navCollapsed.set(prev);
  }

  /** Reads every visible page badge through the page's own module (same api_prefix guard as plugin calls). */
  async refreshBadges(): Promise<void> {
    const pages = this.navPages().filter(p => p.badge?.source && p.online);
    if (!pages.length) { if (Object.keys(this.badges()).length) this.badges.set({}); return; }
    const out: Record<string, number> = {};
    await Promise.all(pages.map(async p => {
      try {
        const r = await this.call<Record<string, unknown> | null>(p.module, 'GET', p.badge!.source);
        const n = r.ok ? Number(r.data?.[p.badge!.field]) : NaN;
        if (Number.isFinite(n) && n > 0) out[p.id] = n;
      } catch { /* module unreachable: no badge */ }
    }));
    this.badges.set(out);
  }

  async togglePin(key: string): Promise<void> {
    const pins = this.quickPins();
    const next = pins.includes(key) ? pins.filter(k => k !== key) : [...pins, key];
    this.quickPins.set(next);
    if (!(await this.saveConfig(CFG.quick, next))) this.quickPins.set(pins);
  }

  async saveDashboards(list: Dashboard[]): Promise<boolean> {
    const prev = this.dashboardsCfg();
    // Deleting the ready-made «System» leaves a marker (kept on later saves), otherwise it would be offered again at once.
    const sys = SYSTEM_DASHBOARD.id;
    const wasRemoved = (prev ?? []).some(d => d.id === sys && d.removed) || this.dashboards().some(d => d.id === sys);
    if (!list.some(d => d.id === sys) && wasRemoved) list = [...list, { ...SYSTEM_DASHBOARD, items: [], removed: true }];
    this.dashboardsCfg.set(list);
    const ok = await this.saveConfig(CFG.dashboards, { dashboards: list });
    if (!ok) this.dashboardsCfg.set(prev);
    return ok;
  }

  private autoItems(existing: DashboardItem[], dismissed: string[] = [], kind: 'domain' | 'core' = 'domain'): DashboardItem[] {
    const have = new Set([...existing.map(i => i.widget), ...dismissed]);
    const ofKind = (w: PluginWidget) => (this.modules().get(w.module)?.kind ?? 'domain') === kind;
    const extra = this.widgets().filter(w => w.auto && ofKind(w) && !have.has(w.id)).map(w => ({ widget: w.id, size: w.size }));
    return [...existing, ...extra];
  }

  widget(id: string): PluginWidget | undefined { return this.allWidgets().find(w => w.id === id); }

  /** Page of a module matching a path as it is in the address, still encoded ('case/123' → page 'case/:id' with {id: '123'}). */
  matchPage(module: string, path: string): { page: PluginPage; params: Record<string, string> } | null {
    const parts = path.split('/').filter(Boolean).map(decoded);
    const pages = this.allPages().filter(p => p.module === module);
    if (!parts.length) {
      const first = pages.filter(p => !p.detail && !p.parent).sort((a, b) => a.order - b.order)[0];
      return first ? { page: first, params: {} } : null;
    }
    for (const page of pages) {
      const pat = page.local_id.split('/');
      if (pat.length !== parts.length) continue;
      const params: Record<string, string> = {};
      if (pat.every((seg, i) => seg.startsWith(':') ? (params[seg.slice(1)] = parts[i], true) : seg === parts[i]))
        return { page, params };
    }
    return null;
  }

  // ── bundles ──────────────────────────────────────────────────────────
  private sdkLoad: Promise<boolean> | null = null;
  /** The plugin SDK alone (its `hxk-*` kit), for a core page that draws a kit element (`hxk-connections`). */
  loadSdk(): Promise<boolean> {
    return this.sdkLoad ??= dynamicImport('/plugins/_sdk/sdk.js').then(() => true, e => {
      console.warn('event=plugin_sdk_failed', e);
      this.sdkLoad = null;
      return false;
    });
  }

  /** Loads (once per version) the module's WebUI bundle: fetched with the token, imported as a blob module. */
  loadBundle(module: string): Promise<boolean> {
    const existing = this.bundleLoads.get(module);
    if (existing) return existing;
    const bundle = this.bundles().get(module);
    if (!bundle?.entry) return Promise.resolve(false);
    const p = (async () => {
      try {
        const code = await firstValueFrom(this.http.get(bundleFile(bundle), { responseType: 'text' }));
        const url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
        try { await dynamicImport(url); } finally { URL.revokeObjectURL(url); }
        return true;
      } catch (e) {
        console.warn(`event=plugin_bundle_failed module=${module}`, e);
        this.bundleLoads.delete(module);
        return false;
      }
    })();
    this.bundleLoads.set(module, p);
    return p;
  }

  // ── host API (SDK HestiaHost) ────────────────────────────────────────
  emit(module: string, ev: HostEvent): void {
    for (const l of this.listeners.get(module) ?? []) if (l.ev === ev) { try { l.cb(); } catch { /* plugin error */ } }
  }

  on(module: string, ev: HostEvent, cb: () => void): () => void {
    const set = this.listeners.get(module) ?? new Set();
    const entry = { ev, cb };
    set.add(entry);
    this.listeners.set(module, set);
    return () => set.delete(entry);
  }

  /** The open pages read their data again: something changed outside of them. */
  readAgain(): void { this.emitAll('refresh'); }

  private emitAll(ev: HostEvent): void { for (const m of this.listeners.keys()) this.emit(m, ev); }

  /** Calls a plugin's own module through the WebUI proxy (path must be under its api_prefix, else 403). */
  /** The last module whose data was changed from this site (`n` grows at every change): who shows its data outside its
   *  pages reads it again (the look, the characters). */
  readonly changed = signal<{ module: string; n: number }>({ module: '', n: 0 });
  private touch(module: string): void { this.changedAt.set(module, Date.now()); this.changed.update(c => ({ module, n: c.n + 1 })); }

  async call<T = unknown>(module: string, method: string, path: string, opts: { query?: Record<string, unknown>; body?: unknown } = {}):
      Promise<Answer<T>> {
    const url = address(module, path, opts.query);
    const verb = method.toUpperCase();
    await this.outbox.ready;                                               // a page draws what waits together with the answer
    const rule = this.bundles().get(module)?.offline;
    const keep = verb === 'GET' && mayKeep(rule, path);
    const kept = keep ? await this.copy.get(url) : null;
    const old: Answer<T> | null = kept && { status: 200, ok: true, data: kept.data as T, at: kept.at };
    const copyOf = (r: Answer<T>): Answer<T> => old && nobody(r.status) ? { ...old, old: true } : r;      // nobody answers: the copy, and the page says of when it is
    // The owner's marks of the day are not lost without network: they wait here and leave by themselves, once.
    // Not one with a price in it: money never stays on the device, not even while it waits.
    const money = rule?.hide.some(k => (opts.body as Record<string, unknown> | undefined)?.[k] != null && (opts.body as Record<string, unknown>)[k] !== '');
    if (verb !== 'GET' && !money && mayWait(rule?.writes, verb, path)) {
      const row: Waiting = { op: uid(), module, method: verb, url, body: opts.body, at: new Date().toISOString() };
      if (this.connection.online() && !this.waiting()) {
        const r = await this.ask<T>(module, verb, url, opts.body, { op: row.op });
        if (r.status !== 0) return r;
      }
      if (await this.outbox.add(row)) return { status: 202, ok: false, data: null as T, error: tr('Saved here: I send it as soon as you are connected') };
    }
    if (!this.connection.online()) return copyOf({ status: 0, ok: false, data: null as T, error: tr('You are offline') });
    // Read again after a change found in the background: that answer, whole, is already here.
    const news = this.news.get(url);
    if (news && news.at > Date.now() - 4000 && news.at > (this.changedAt.get(module) ?? 0)) return { status: 200, ok: true, data: news.data as T };
    this.news.delete(url);
    const live = this.ask<T>(module, verb, url, opts.body);
    if (!keep) return live;
    void live.then(r => { if (r.ok) void this.copy.put(url, module, cleaned(r.data, rule!, m => this.keepsNothing(m))); });
    // What the owner changed here after the copy was made is not in it: the page waits for the true answer.
    if (!old || (this.changedAt.get(module) ?? 0) >= kept!.at) return copyOf(await live);
    const first = await Promise.race([live, new Promise<null>(res => setTimeout(() => res(null), SOON_MS))]);
    if (first) return copyOf(first);
    const slow = setTimeout(() => void this.connection.look(), 2500);
    void live.then(r => {
      clearTimeout(slow);
      if (!r.ok || JSON.stringify(r.data) === JSON.stringify(old.data)) return;     // what is hidden in the copy counts too
      this.news.set(url, { at: Date.now(), data: r.data });
      this.emit(module, 'refresh');
    });
    return old;
  }

  /** What the pages need without network is taken while there is one, opened or not (Marko 2026-12-31): the day of
   *  tomorrow, every outfit, person, product and house of the lists, their pictures, the files of the pages. In the app
   *  of phone and tablet and in the browser alike. */
  private preparedAt = 0;
  private preparing = false;
  async prepare(): Promise<void> {
    if (this.preparing || !this.connection.online() || this.waiting() || Date.now() - this.preparedAt < 30 * 60_000) return;
    this.preparing = true;
    const start = Date.now();
    try {
      await new Promise(r => setTimeout(r, 3000));                          // first the page he is looking at
      // The texts in the owner's language: read before entering, and the entrance empties the copy.
      await firstValueFrom(this.http.get('/api/webui/i18n.js', { responseType: 'text' })).catch(() => undefined);
      for (const b of [...this.bundles().values()].filter(x => x.offline && x.online !== false)) {
        const file = bundleFile(b);
        if (file) await firstValueFrom(this.http.get(file, { responseType: 'text' })).catch(() => undefined);     // the worker keeps it
        for (const a of readyNow(b.offline!.ready)) {
          if (!this.connection.online()) return;
          const [path, query] = a.split('?'), url = address(b.module, path, Object.fromEntries(new URLSearchParams(query)));
          if (!mayKeep(b.offline, path) || ((await this.copy.get(url))?.at ?? 0) > start - 10 * 60_000) continue;
          const r = await this.ask(b.module, 'GET', url, undefined);
          if (r.ok) await this.copy.put(url, b.module, cleaned(r.data, b.offline!, m => this.keepsNothing(m)));
        }
      }
      if (!phoneApp) navigator.serviceWorker?.controller?.postMessage('take');           // the app takes its files by itself
      for (const b of [...this.bundles().values()].filter(x => x.offline?.each?.length && x.online !== false)) await this.prepareEach(b);
      if (!this.connection.online()) return;
      this.preparedAt = Date.now();
    } finally { this.preparing = false; }
  }

  /** What opens from the rows of the lists: only what is missing, changed since, or older than a day. */
  private async prepareEach(b: PluginBundle): Promise<void> {
    const rule = b.offline!, wanted: string[] = [], pictures: string[] = [];
    for (const e of rule.each!) {
      const [path, query] = (readyNow([e.source])[0] ?? '').split('?');
      const list = await this.copy.get(address(b.module, path, Object.fromEntries(new URLSearchParams(query))));
      const mine = (r: Record<string, unknown>) => Object.entries(e.where ?? {}).every(([k, v]) => r[k] === v);
      for (const row of list ? rowsOf(list.data, e.rows).filter(mine).slice(0, 1500) : []) {
        const changed = Date.parse(String(row['updated_at'] ?? '')) || 0;
        for (const a of e.take.flatMap(t => filled(t, row))) {
          const [p, q] = a.split('?'), at = await this.copy.at(address(b.module, p, Object.fromEntries(new URLSearchParams(q))));
          if (mayKeep(rule, p) && (!at || at < changed || at < Date.now() - DAY_MS)) wanted.push(a);
        }
        pictures.push(...(e.pictures ?? []).flatMap(t => filled(t, row)));
      }
    }
    await this.few(wanted, async a => {
      const [p, q] = a.split('?'), url = address(b.module, p, Object.fromEntries(new URLSearchParams(q)));
      const r = await this.ask(b.module, 'GET', url, undefined);
      if (r.ok) await this.copy.put(url, b.module, cleaned(r.data, rule, m => this.keepsNothing(m)));
    });
    // Pictures weigh: at home, or on Wi-Fi. The worker keeps them, and answers at once for those already here.
    const wifi = (navigator as { connection?: { type?: string } }).connection?.type === 'wifi';
    if ((this.connection.place() !== 'home' && !wifi) || typeof caches === 'undefined' || !(phoneApp || navigator.serviceWorker?.controller)) return;
    const here = await caches.open('hestia-pictures-v1');
    await this.few([...new Set(pictures)], async p => {
      const url = this.picture(b.module, p), bare = new URL(url, document.baseURI);
      bare.searchParams.delete('token');
      if (!await here.match(bare.href)) await fetch(url).then(r => r.arrayBuffer()).catch(() => undefined);
    });
  }
  /** Four at a time, while the site is connected: his own page is served first. */
  private async few(list: string[], one: (x: string) => Promise<unknown>): Promise<void> {
    const queue = [...new Set(list)];
    await Promise.all(Array.from({ length: 4 }, async () => { for (let x; (x = queue.shift()) && this.connection.online();) await one(x); }));
  }
  private picture(module: string, path: string): string {
    const token = this.auth.getToken();
    return `${BASE}/${encodeURIComponent(module)}/image?path=${encodeURIComponent(path)}${token ? `&token=${encodeURIComponent(token)}` : ''}`;
  }

  /** What waits for the network, in order (core/outbox.ts). */
  readonly waiting = signal(0);
  private outbox = (() => {
    const kv = kvStore('hestia.outbox');
    return new Outbox({ load: () => kv.get('rows') as Promise<Waiting[] | undefined>, save: rows => kv.set('rows', rows) }, n => this.waiting.set(n));
  })();

  /** Sends what was waiting; the pages read again what changed. */
  async sendWaiting(): Promise<void> {
    await this.outbox.ready;
    if (!this.outbox.count || !this.connection.online()) return;
    const touched = new Set<string>(), refused: string[] = [];
    const n = await this.outbox.flush(async (row): Promise<Sent> => {
      const r = await this.ask(row.module, row.method, row.url, row.body, row);
      if (r.status === 0 || r.status === 401 || r.status === 429 || r.status >= 500) return 'later';
      touched.add(row.module);
      // 404/409 = already so, or no longer there: nothing to tell.
      if (!r.ok && r.status !== 404 && r.status !== 409) { refused.push(r.error ?? ''); return 'refused'; }
      return 'done';
    });
    for (const m of touched) this.emit(m, 'refresh');
    if (refused.length) this.toasts.error(tr('Not accepted, do it again: {0}', refused[0]));
    else if (n) this.toasts.success(n === 1 ? tr('Sent what you marked without network') : tr('Sent the {0} things you marked without network', n));
    if (this.outbox.count && this.connection.online()) setTimeout(() => void this.sendWaiting(), 30_000);     // a module is off: later
  }

  /** Answers changed in the background, by address (when). */
  private news = new Map<string, { at: number; data: unknown }>();
  private changedAt = new Map<string, number>();
  /** A module's answer as this device may keep it (without what it hides, and of the modules that keep nothing); null = not at all. */
  forDevice<T>(module: string, data: T): T | null {
    const rule = this.bundles().get(module)?.offline;
    return rule ? cleaned(data, rule, m => this.keepsNothing(m)) as T : null;
  }
  private keepsNothing(module: string): boolean { const b = this.bundles().get(module); return !!b && !b.offline; }

  private async ask<T>(module: string, method: string, url: string, body: unknown, sent?: { op: string; at?: string }): Promise<{ status: number; ok: boolean; data: T; error?: string }> {
    const headers: Record<string, string> = {};
    const token = this.auth.getToken();
    if (token) headers['X-Access-Token'] = token;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (sent) { headers['X-Hestia-Op'] = sent.op; if (sent.at) headers['X-Hestia-At'] = sent.at; }
    try {
      const resp = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined,
                                       signal: AbortSignal.timeout(method === 'GET' ? 40_000 : 140_000) });
      const text = await resp.text();
      let data: any = null;
      try { data = text ? JSON.parse(text) : null; } catch { data = text; }
      // Plugin data carries English source texts too (labels, titles, areas): same translation as every API answer
      // (the HTTP interceptor does not see fetch).
      if (data && typeof data === 'object') data = localize(data);
      // `error` is a sentence for people (2026-11-28: «unreachable» was shown as is): the cause (core/why.ts).
      const error = resp.ok ? undefined
        : why(resp.status, data);
      if (resp.ok && method !== 'GET') this.touch(module);
      return { status: resp.status, ok: resp.ok, data, error };
    } catch {
      void this.connection.look();
      return { status: 0, ok: false, data: null as T, error: tr('You are offline') };
    }
  }

  /** A double press on «Remove» is one removal: the second asks nothing and gets the answer of the first. */
  private removing = new Map<string, Promise<unknown>>();
  private once<R>(url: string, run: () => Promise<R>): Promise<R> {
    const going = this.removing.get(url);
    if (going) return going as Promise<R>;
    const asked = run();
    this.removing.set(url, asked);
    void asked.finally(() => setTimeout(() => this.removing.delete(url), 400));
    return asked;
  }

  /** Who could not be read and will come back (it is starting, the computer is busy): the open pages of that module read
   *  again after 4, 8, 16… at most 60 seconds, until it answers. Nobody has to press «Try again». */
  private lost = new Map<string, { urls: Set<string>; n: number; timer?: ReturnType<typeof setTimeout> }>();
  private askAgain(module: string, url: string, failed: boolean): boolean {
    const l = this.lost.get(module) ?? { urls: new Set<string>(), n: 0 };
    if (!failed) {
      if (l.urls.delete(url) && !l.urls.size) { clearTimeout(l.timer); this.lost.delete(module); }
      return false;
    }
    l.urls.add(url);
    this.lost.set(module, l);
    l.timer ??= setTimeout(() => {
      l.timer = undefined;
      if (!this.listeners.get(module)?.size) { this.lost.delete(module); return; }         // its pages were closed
      l.urls.clear();
      this.emit(module, 'refresh');
    }, Math.min(60_000, 4000 * 2 ** l.n++));
    return true;
  }

  /** `facts` = what this page could read (page-facts.ts): the frame and the kit say what is missing. */
  host(module: string, facts = new PageFacts()): object {
    const svc = this;
    const tone = (t?: string) => (t === 'success' || t === 'danger' || t === 'warning' ? t : 'info') as 'info' | 'success' | 'danger' | 'warning';
    return {
      sdk: '1',
      module,
      api: async (method: string, path: string, opts?: { query?: Record<string, unknown>; body?: unknown; optional?: boolean }) => {
        if (method.toUpperCase() === 'DELETE') return svc.once(address(module, path, opts?.query), () => svc.call(module, method, path, opts));
        if (method.toUpperCase() !== 'GET') return svc.call(module, method, path, opts);
        facts.ask();
        const r = await svc.call(module, method, path, opts);
        const was = facts.part();
        facts.note(address(module, path, opts?.query), r, opts?.optional);
        const again = svc.askAgain(module, address(module, path, opts?.query), !r.ok && !opts?.optional && comesBack(r.status, r.data));
        if (again && r.error) r.error += ' ' + tr('I keep trying by myself.');
        if (facts.part() !== was) svc.emit(module, 'read');
        return r;
      },
      missing: () => facts.part(),
      readAgain: () => { void svc.connection.look(); svc.emit(module, 'refresh'); },
      image: (path: string) => svc.picture(module, path),
      upload: (opts?: { accept?: string; maxSide?: number; multiple?: boolean; capture?: boolean }) =>
        pickFiles(opts, (name: string, why: 'big' | 'unreadable') => svc.toasts.error(why === 'big' ? tr('«{0}» is too big, at most {1} MB', name, MAX_FILE_MB) : tr('I cannot read «{0}»', name))),
      navigate: (page: string, params?: Record<string, string>, other?: string) =>
        void svc.router.navigateByUrl(svc.link(other || module, page, params)),
      link: (page: string, params?: Record<string, string>, other?: string) => svc.link(other || module, page, params),
      openSetting: (key?: string) =>
        void svc.router.navigate(['/settings'], { queryParams: key ? { key } : { tab: 'system', module } }),
      openConnection: (id?: string, start?: boolean) =>
        void svc.router.navigate(['/connections'], { queryParams: id ? { open: id.includes('.') ? id : `${module}.${id}`, ...(start ? { start: 1 } : {}) } : {} }),
      toast: (text: string, t?: string, action?: { label: string; run: () => void }) => svc.toasts.show(text, text === tr('Saved here: I send it as soon as you are connected') ? 'info' : tone(t), action, action ? 6000 : 4500),
      confirm: (title: string, text: string, o?: { label?: string; danger?: boolean }) => svc.dialogs.confirm(title, text, o?.label ?? tr('Confirm'), !!o?.danger),
      assistant: (o: { label: string; hints?: Record<string, string | number>; prompt?: string; suggestions?: string[] }) =>
        svc.assistant.open({ page: `plugin:${module}`, intent: 'ask', label: o.label, hints: { module, ...(o.hints ?? {}) }, prompt: o.prompt, suggestions: o.suggestions }),
      say: (text: string, hints?: Record<string, string | number>) =>
        svc.mascot.say(text, AssistantService.serialize({ page: `plugin:${module}`, intent: 'ask', hints: { module, ...(hints ?? {}) } })),
      chat: (el: HTMLElement, o: { session: string; hints?: Record<string, string | number>; placeholder?: string; answered?: () => void }) => {
        const here = { page: `plugin:${module}`, intent: 'ask', label: String(o.hints?.['title'] ?? ''), hints: { module, ...(o.hints ?? {}) }, session: `${module}-${o.session}` };
        const open = { about: here.label, hints: o.hints ?? {} };
        svc.here.set(open);                          // the assistant's button has it attached
        const leave = () => { if (svc.here()?.about === open.about) svc.here.set(null); };
        let end = () => { end = () => {}; gone = true; leave(); }, gone = false;
        // Loaded when a page asks for it: the chat needs this service.
        void import('../chat/page-chat.component').then(({ PageChatComponent }) => {
          if (gone) return;
          const c = createComponent(PageChatComponent, { environmentInjector: svc.injector });
          c.setInput('session', here.session);
          c.setInput('context', AssistantService.serialize(here));
          c.setInput('placeholder', o.placeholder ?? '');
          if (o.answered) c.instance.answered.subscribe(o.answered);
          const place = c.location.nativeElement as HTMLElement;
          place.slot = 'chat';                     // in the light of the page's element: the site's styles reach it
          svc.app.attachView(c.hostView);
          el.appendChild(place);
          end = () => { end = () => {}; c.destroy(); leave(); };
        });
        return () => end();
      },
      side: (sections: { label?: string; month?: SideMonth; items: (Omit<SideLink, 'link' | 'query'> & { page?: string; query?: Record<string, string> })[] }[]) => {
        svc.side.set(sections.map(s => ({ ...s, items: s.items.map(i => ({ ...i, link: i.page ? svc.link(module, i.page) : '', query: i.query ?? {} })) })));
      },
      here: (about: string, hints?: Record<string, string | number>) => { svc.here.set({ about: String(about || '').trim().slice(0, 120), hints: hints ?? {} }); },
      seat: (el: HTMLElement | null) => { svc.mascot.seat.set(el); },
      box: () => { svc.mascot.box.set(true); },
      notify: (title: string, body?: string, o?: { tag?: string }) => notify(title, body, o?.tag),
      // What the owner just did → a short reaction of the mascot by fixed rules (piece 4 of the WebUI rethink).
      event: (kind: string, data?: Record<string, unknown>) => (kind === 'changed' ? svc.touch(module) : svc.mascot.pageEvent(kind, data ?? {}, module)),
      config: {
        get: (key: string, fallback?: unknown) => (svc.prefs()[module] ?? {})[key] ?? fallback,
        set: async (key: string, value: unknown) => {
          const prev = svc.prefs(), next = { ...prev, [module]: { ...(prev[module] ?? {}), [key]: value } };
          svc.prefs.set(next);
          if (!(await svc.saveConfig(CFG.prefs, next)) && svc.prefs() === next) svc.prefs.set(prev);
        },
      },
      waiting: () => svc.outbox.of(module),
      store: (name: string) => kvStore(`hestia.${module}.${name}`),
      get online() { return svc.online(); },
      on: (ev: HostEvent, cb: () => void) => svc.on(module, ev, cb),
    };
  }

  link(module: string, page: string, params?: Record<string, string>): string {
    const qs = params && Object.keys(params).length ? '?' + new URLSearchParams(params).toString() : '';
    return `/p/${encodeURIComponent(module)}/${page.replace(/^\//, '')}${qs}`;
  }

  context(module: string, surface: 'page' | 'widget' | 'settings_panel', id: string, extra: { params?: Record<string, unknown>; query?: Record<string, string>; size?: WidgetSize; title?: string } = {}) {
    return {
      module, surface, id,
      params: Object.fromEntries(Object.entries(extra.params ?? {}).map(([k, v]) => [k, v == null ? '' : String(v)])),
      query: extra.query ?? {},
      size: extra.size, title: extra.title,
      theme: this.theme.active().mode,
      client: 'webui',
      phone: window.innerWidth < 861,
    };
  }
}

/** An answer of a module; `at` = when the copy shown was taken, `old` = it is shown because nobody answers now. */
export interface Answer<T> { status: number; ok: boolean; data: T; error?: string; at?: number; old?: boolean }
const DAY_MS = 86_400_000;
/** The module, or the way to it, does not answer. */
const nobody = (status: number) => status === 0 || (status >= 502 && status <= 504);

/** The address of a module's call: a page and `prepare()` must write it the same way, the copy is found by it. */
function address(module: string, path: string, query: Record<string, unknown> = {}): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
  return `${BASE}/${encodeURIComponent(module)}/call/${path.replace(/^\//, '')}${qs.toString() ? '?' + qs : ''}`;
}

function bundleFile(b: PluginBundle): string {
  return b.entry ? `${BASE}/${encodeURIComponent(b.module)}/bundle/${b.entry.replace(/^\/ui\/webui\//, '')}?v=${encodeURIComponent(b.version)}` : '';
}

// ── helpers ────────────────────────────────────────────────────────────

/** One piece of an address in plain words; as it is when it was not encoded («100%»). */
function decoded(part: string): string { try { return decodeURIComponent(part); } catch { return part; } }

function asList(v: unknown): string[] { return Array.isArray(v) ? v.map(String) : []; }

/** `import()` of a runtime URL (blob: module). Not `new Function` (CSP has no unsafe-eval); the bundler leaves a
 *  non-literal import untouched. CSP allows `script-src blob:` for this (Program.cs). */
const dynamicImport = (u: string): Promise<unknown> => import(/* @vite-ignore */ /* webpackIgnore: true */ u);

async function notify(title: string, body?: string, tag?: string): Promise<boolean> {
  if (!('Notification' in window)) return false;
  let perm = Notification.permission;
  if (perm === 'default') perm = await Notification.requestPermission();
  if (perm !== 'granted') return false;
  try {
    const reg = await navigator.serviceWorker?.getRegistration();
    if (reg) await reg.showNotification(title, { body, tag });
    else new Notification(title, { body, tag });
    return true;
  } catch { return false; }
}

const MAX_FILE_MB = 8;

/** File picker; images are resized on the device (long side ≤ maxSide, JPEG) and returned as base64;
 *  `left` hears of each file that stays out. */
function pickFiles(opts: { accept?: string; maxSide?: number; multiple?: boolean; capture?: boolean } = {}, left: (name: string, why: 'big' | 'unreadable') => void) {
  return new Promise<Array<{ name: string; mime: string; data_b64: string; width?: number; height?: number }>>(resolve => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = opts.accept ?? 'image/*';
    input.multiple = !!opts.multiple;
    if (opts.capture) input.setAttribute('capture', 'environment');
    input.onchange = async () => {
      const files = Array.from(input.files ?? []);
      const out = [];
      for (const f of files) {
        try {
          const u = f.type.startsWith('image/') && f.type !== 'image/svg+xml' ? await resizeImage(f, opts.maxSide ?? 2048) : await rawFile(f);
          if (u.data_b64.length * 0.75 > MAX_FILE_MB * 1024 * 1024) left(f.name, 'big'); else out.push(u);
        } catch { left(f.name, 'unreadable'); }
      }
      resolve(out);
    };
    input.oncancel = () => resolve([]);
    input.click();
  });
}

async function rawFile(f: File) {
  const buf = new Uint8Array(await f.arrayBuffer());
  let bin = '';
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { name: f.name, mime: f.type || 'application/octet-stream', data_b64: btoa(bin) };
}

async function resizeImage(f: File, maxSide: number) {
  const bmp = await createImageBitmap(f);
  const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
  const w = Math.round(bmp.width * scale), h = Math.round(bmp.height * scale);
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = h;
  const g = canvas.getContext('2d')!;
  g.fillStyle = '#fff';                            // JPEG has no transparency: without this it becomes black
  g.fillRect(0, 0, w, h);
  g.drawImage(bmp, 0, 0, w, h);
  bmp.close();
  const dataUrl = canvas.toDataURL('image/jpeg', 0.86);
  return { name: f.name.replace(/\.[^.]+$/, '') + '.jpg', mime: 'image/jpeg', data_b64: dataUrl.split(',')[1], width: w, height: h };
}

/** Module texts written with `{assistant}` («{assistant}'s agenda», «What {assistant} remembers about you») show the
 * chosen name; nothing else changes (docs/work/2026-11-16-name-everywhere). */
function namedCatalog(cat: PluginCatalog): PluginCatalog {
  if (!cat) return cat;
  const fix = <T extends Record<string, any>>(x: T): T => {
    const out: Record<string, any> = { ...x };
    for (const k of ['title', 'description', 'label', 'help', 'confirm']) if (typeof out[k] === 'string') out[k] = named(out[k]);
    return out as T;
  };
  const w = cat.contributions?.webui;
  return {
    ...cat,
    modules: (cat.modules ?? []).map(fix),
    contributions: { ...cat.contributions, webui: w ? {
      ...w, page: w.page?.map(fix), widget: w.widget?.map(fix), quick_action: w.quick_action?.map(fix),
      settings_panel: w.settings_panel?.map(fix), connection: w.connection?.map(fix),
    } : w },
  };
}
