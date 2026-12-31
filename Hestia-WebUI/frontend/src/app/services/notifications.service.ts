import { computed, effect, inject, Injectable, signal } from '@angular/core';
import { OwnerPrefsService } from '../core/prefs/owner-prefs.service';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { NavigationEnd, Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConnectionService } from './connection.service';
import { HermesPush, SignalRService } from './signalr.service';
import { MetisService } from './metis.service';
import { ToastService } from '../ui';
import { tr } from '../core/i18n';

/**
 * Hermes notifications in the WebUI (SPEC docs/work/2026-10-10-hermes-global-notifications).
 * Inbox = Archive through Hermes (`/api/webui/notifications*`); live pushes on SignalR. The page itself is Hermes'
 * plugin (`/p/hermes/notifications`, SPEC docs/work/2026-10-18-core-modules-and-external-mcp P6): here stay the badge, the
 * toasts (mode in the owner's look, told to the page through localStorage + the `hestia:notification-prefs` event) and seen-on-push.
 * Read state is global: what is seen here is seen on Telegram too, and vice versa.
 * Repeat chains (SPEC docs/work/2026-10-17-hermes-repeat-notifications): a reminder sent again
 * replaces the previous one (update `superseded` → removed here) and carries `repeat.text`.
 */
export type NotificationLevel = 'info' | 'success' | 'warning' | 'error';
export type NotificationFilter = 'unread' | 'pending' | 'all';
export type ToastMode = 'all' | 'important' | 'none';

export interface NotificationAction { id: string; label: string; style: string;
  /** `<module>.<id>`: the button opens that card in Connections and starts the sign-in; the notice stays until it is linked. */
  connection?: string; }
export interface NotificationAnswer {
  action_id?: string; label?: string; by?: string; at?: string; status?: string; outcome_text?: string;
}
export interface HestiaNotification {
  id: string;
  created_at: string;
  updated_at?: string;
  state: string;
  read: boolean;
  pending: boolean;
  title: string;
  message: string;
  level: NotificationLevel;
  source: string;
  event_type: string;
  actions: NotificationAction[];
  audience: 'global' | 'origin';
  origin: { client: string; session_id?: string } | null;
  other_client: boolean;
  seen: { by: string; at: string } | null;
  answer: NotificationAnswer | null;
  /** Same reminder sent again: how many times it was skipped (null on the first one). */
  repeat?: NotificationRepeat | null;
  /** Module page to open (`_link` of a module event): WebUI route /p/<module>/<page>?params. */
  link?: NotificationLink | null;
}
export interface NotificationLink { module: string; page: string; params?: Record<string, string>; }
export interface NotificationRepeat { count: number; skipped: number; since?: string; text: string; }
export interface NotificationCounts { unread: number; pending: number; }

const CLIENT = 'webui';
const PREFS_KEY = 'hestia_notification_prefs';
const PREFS_EVENT = 'hestia:notification-prefs';
const PAGE = '/p/hermes/notifications';
export const CLIENT_LABELS: Record<string, string> = { telegram: 'Telegram', webui: 'WebUI' };
export const clientLabel = (name?: string | null) => (name && CLIENT_LABELS[name]) || name || '';

@Injectable({ providedIn: 'root' })
export class NotificationsService {
  private http = inject(HttpClient);
  private signalR = inject(SignalRService);
  private toast = inject(ToastService);
  private router = inject(Router);
  private connection = inject(ConnectionService);
  private metis = inject(MetisService);
  private base = '/api/webui/notifications';

  readonly items = signal<HestiaNotification[]>([]);
  readonly counts = signal<NotificationCounts>({ unread: 0, pending: 0 });
  readonly loading = signal(false);
  readonly hasMore = signal(false);
  readonly filter = signal<NotificationFilter>('unread');
  readonly source = signal('');
  readonly showOtherClients = signal(false);
  private prefs = inject(OwnerPrefsService);
  readonly toastMode = computed<ToastMode>(() => (this.prefs.get('notices')['toast'] as ToastMode) || 'all');
  /** The notices page (a plugin) reads the choice here. */
  private readonly told = effect(() => { try { localStorage.setItem(PREFS_KEY, JSON.stringify({ toast: this.toastMode() })); } catch { /* private mode */ } });
  /** Page open: new items are shown in place (and seen) instead of only toasted. */
  readonly pageOpen = signal(false);
  readonly busy = signal<string | null>(null);

  readonly badge = computed(() => this.counts().unread);
  readonly visible = computed(() => this.items().filter(n => this.showOtherClients() || !n.other_client));
  readonly sources = computed(() => [...new Set(this.items().map(n => n.source).filter(Boolean))].sort());

  private started = false;

  /** Called once by the shell after SignalR connects. */
  start(): void {
    if (this.started) return;
    this.started = true;
    this.signalR.notifications$.subscribe(push => this.onPush(push));
    this.signalR.reconnected$.subscribe(() => void this.refresh());
    // The Notifications plugin page is open: new items are shown there (and seen) instead of toasted.
    const atPage = (url: string) => url.split('?')[0].startsWith(PAGE);
    this.pageOpen.set(atPage(this.router.url));
    this.router.events.subscribe(e => { if (e instanceof NavigationEnd) this.pageOpen.set(atPage(e.urlAfterRedirects)); });
    if (typeof window !== 'undefined') {
      window.addEventListener(PREFS_EVENT, (e: Event) => {
        const mode = (e as CustomEvent<{ toast?: ToastMode }>).detail?.toast;
        if (mode) this.setToastMode(mode);
      });
    }
    void this.loadCounts();
  }

  // ── API ─────────────────────────────────────────────────────────────────

  async loadCounts(): Promise<void> {
    try { this.counts.set(await firstValueFrom(this.http.get<NotificationCounts>(`${this.base}/counts`))); }
    catch { /* Hermes down: badge stays as is */ }
  }

  async refresh(): Promise<void> { await this.load(false); }

  async load(more = false): Promise<void> {
    this.loading.set(true);
    try {
      let params = new HttpParams().set('filter', this.filter()).set('limit', 40);
      if (this.source()) params = params.set('source', this.source());
      const last = this.items().at(-1);
      if (more && last) params = params.set('before', last.created_at);
      const res = await firstValueFrom(this.http.get<{ items: HestiaNotification[]; counts: NotificationCounts }>(this.base, { params }));
      const items = res?.items ?? [];
      this.items.set(more ? [...this.items(), ...items] : items);
      this.hasMore.set(items.length >= 40);
      if (res?.counts) this.counts.set(res.counts);
    } catch {
      if (this.connection.online()) this.toast.error(tr('Notifications not available right now'));     // without network the strip on top says it
    } finally {
      this.loading.set(false);
    }
  }

  async markSeen(n: HestiaNotification): Promise<void> {
    if (n.read) return;
    this.patch(n.id, { read: true, state: 'seen', seen: { by: CLIENT, at: new Date().toISOString() } });
    this.counts.update(c => ({ ...c, unread: Math.max(0, c.unread - 1) }));
    try { await firstValueFrom(this.http.post(`${this.base}/${n.id}/seen`, {})); } catch { /* retried on next view */ }
  }

  async markAllSeen(): Promise<void> {
    try {
      await firstValueFrom(this.http.post(`${this.base}/seen-all`, {}));
      this.items.update(list => list.map(n => n.read ? n : { ...n, read: true, state: 'seen' }));
      await this.loadCounts();
      if (this.filter() === 'unread') await this.refresh();
    } catch {
      this.toast.error(tr('Did not work, try again'));
    }
  }

  async answer(n: HestiaNotification, action: NotificationAction): Promise<void> {
    if (action.connection) {
      void this.markSeen(n);
      void this.router.navigate(['/connections'], { queryParams: { open: action.connection, start: 1 } });
      return;
    }
    this.busy.set(n.id);
    try {
      const res = await firstValueFrom(this.http.post<{ status: string; answer: NotificationAnswer; execute?: string; command?: string }>(
        `${this.base}/${n.id}/answer`, { actionId: action.id }));
      this.applyAnswer(n.id, res?.answer ?? { label: action.label, by: CLIENT, status: 'done' });
      // A button that starts a tool: Hermes only hands it over, this client runs it.
      if (res?.execute === 'command' && res.command) this.metis.open(res.command, {}, action.label);
      else this.toast.success(res?.answer?.outcome_text || action.label);
    } catch (err) {
      const e = err as HttpErrorResponse;
      if (e.status === 409) {
        const answer: NotificationAnswer = e.error?.answer ?? {};
        this.applyAnswer(n.id, answer);
        this.toast.show(answer.by && answer.by !== CLIENT ? tr("Already handled by {0}", clientLabel(answer.by)) : tr('Already handled'), 'info');
      } else {
        this.toast.error(tr('Did not work: {0}', typeof e.error?.detail === 'string' && e.error.detail || tr('try again later')));
      }
    } finally {
      this.busy.set(null);
      void this.loadCounts();
    }
  }

  setToastMode(mode: ToastMode): void {
    if (mode !== this.toastMode()) this.prefs.patch('notices', { toast: mode });
  }

  // ── Live pushes ──────────────────────────────────────────────────────────

  private onPush(push: HermesPush): void {
    if (push.kind === 'notification') this.onNew(push);
    else if (push.kind === 'update') this.onUpdate(push);
  }

  private onNew(push: HermesPush): void {
    const origin = (push['origin'] as HestiaNotification['origin']) ?? null;
    const actions = (push['actions'] as NotificationAction[]) ?? [];
    const n: HestiaNotification = {
      id: push.notification_id,
      created_at: String(push['created_at'] ?? new Date().toISOString()),
      // Buttons, a secret form or a question (2026-10-30-questions-in-notifications): it waits for an answer.
      state: 'delivered', read: false, pending: push['pending'] !== false && (actions.length > 0 || !!push['question'] || !!push['secret']),
      title: String(push['title'] ?? ''), message: String(push['message'] ?? ''),
      level: (push['level'] as NotificationLevel) ?? 'info', source: String(push['source'] ?? ''),
      event_type: String(push['event_type'] ?? ''), actions,
      audience: origin ? 'origin' : 'global', origin,
      other_client: !!origin && origin.client !== CLIENT, seen: null, answer: null,
      repeat: (push['repeat'] as NotificationRepeat | null) ?? null,
      link: (push['link'] as NotificationLink | null) ?? null,
    };
    if (this.items().some(x => x.id === n.id)) return;
    if (this.filter() !== 'pending' || n.pending) {
      if (!this.source() || this.source() === n.source) this.items.update(list => [n, ...list]);
    }
    this.counts.update(c => ({ unread: c.unread + 1, pending: c.pending + (n.pending ? 1 : 0) }));
    if (push['silent']) return; // pushed to another client: inbox only

    if (n.pending && n.link?.module === 'webui' && n.link.page === 'devices') return;   // its window is already open on every page
    const visible = typeof document !== 'undefined' && document.visibilityState === 'visible' && document.hasFocus();
    if (this.pageOpen() && visible) { void this.markSeen(n); return; }
    const mode = this.toastMode();
    const important = n.pending || n.level === 'warning' || n.level === 'error';
    if (mode === 'none' || (mode === 'important' && !important)) return;
    const base = noEmoji(n.title || '') || plain(n.message).slice(0, 140) || tr('New notification');
    const text = n.repeat ? `${base} · ${n.repeat.text}` : base;
    this.toast.show(text, toneOf(n.level), {
      label: n.pending ? tr('Reply') : tr('Open'),
      // That notification, first and highlighted (the page's filter would otherwise hide an answered or read one).
      run: () => void this.router.navigateByUrl(`${PAGE}?focus=${encodeURIComponent(n.id)}`),
    }, n.pending ? 10000 : 6000);
    if (visible) void this.markSeen(n);
  }

  private onUpdate(push: HermesPush): void {
    const state = String(push['state'] ?? '');
    const known = this.items().find(x => x.id === push.notification_id);
    if (state === 'superseded') {
      // A newer occurrence of the same reminder replaced it: only the live one is listed.
      this.items.update(list => list.filter(n => n.id !== push.notification_id));
    } else if (state === 'seen') {
      if (known && !known.read) {
        this.patch(known.id, { read: true, state: 'seen', seen: (push['seen'] as HestiaNotification['seen']) ?? null });
      }
    } else if (state === 'answered' || state === 'expired') {
      this.applyAnswer(push.notification_id, (push['answer'] as NotificationAnswer) ?? {}, state);
    }
    void this.loadCounts();
  }

  private applyAnswer(id: string, answer: NotificationAnswer, state = 'answered'): void {
    this.patch(id, { answer, state, pending: false, read: true });
    if (this.filter() === 'pending') this.items.update(list => list.filter(n => n.id !== id));
  }

  private patch(id: string, changes: Partial<HestiaNotification>): void {
    this.items.update(list => list.map(n => n.id === id ? { ...n, ...changes } : n));
  }
}

function toneOf(level: NotificationLevel): 'info' | 'success' | 'danger' | 'warning' {
  return level === 'error' ? 'danger' : level === 'warning' ? 'warning' : level === 'success' ? 'success' : 'info';
}

/** The words of a text with HTML in it, line breaks kept. */
export function textOnly(html: string): string {
  // DOMParser runs no scripts/handlers (unlike innerHTML on a detached element).
  return new DOMParser().parseFromString(html, 'text/html').body.textContent || '';
}

/** Hermes messages are Telegram-style HTML: plain text for toasts. */
export function plain(html: string): string {
  if (typeof DOMParser === 'undefined') return html;
  // DOMParser runs no scripts/handlers (unlike innerHTML on a detached element).
  const doc = new DOMParser().parseFromString(html.replace(/<br\s*\/?>/gi, ' '), 'text/html');
  return noEmoji(doc.body.textContent || '');
}

/** The same with the lines of a list kept apart: «Sleep 7 h · 4 notices», never one word against the next. */
export function lines(html: string): string {
  if (typeof DOMParser === 'undefined') return html;
  return textOnly(html.replace(/<br\s*\/?>/gi, '\n')).split('\n')
    .map(l => noEmoji(l).replace(/^[\u2713\u2714•·*\-\s]+/, '')).filter(Boolean).join(' · ').replace(/([:.!?…]) · /g, '$1 ');
}

/** Modules write emoji for Telegram; the WebUI draws icons by level instead (DESIGN-SYSTEM: no emoji). */
export function noEmoji(text: string): string {
  return text.replace(/[\p{Extended_Pictographic}\u{FE0F}\u{20E3}]/gu, '').replace(/\s+/g, ' ').trim();
}
