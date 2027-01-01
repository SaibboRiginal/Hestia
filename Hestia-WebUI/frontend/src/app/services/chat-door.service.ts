import { Injectable, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';
import { PluginsService } from '../features/plugins/plugins.service';
import type { PluginPage } from '../features/plugins/plugins.types';
import { assistantName } from '../core/i18n';
import { AssistantService } from './assistant.service';
import { ChatService } from './chat.service';
import { SessionService } from './session.service';

/** The page attached to what he writes: `label` is what he reads, `packet` what the assistant is told. */
export interface AttachedPage { key: string; label: string; icon: string; packet: string }

/**
 * The assistant's button (docs/work/2027-01-01-chat-from-this-page): it opens the chat with the page he is looking at
 * already attached, as a file would be; taken off, the conversation starts from nothing. What is open on a page is said
 * by the page itself, in one way: `hxk-say` (its hints and its `about`) or `host.here()`. A page that says
 * nothing is attached with its name.
 */
@Injectable({ providedIn: 'root' })
export class ChatDoorService {
  private router = inject(Router);
  private plugins = inject(PluginsService);
  private chat = inject(ChatService);
  private session = inject(SessionService);
  private url = toSignal(this.router.events.pipe(filter(e => e instanceof NavigationEnd), map(() => this.router.url)), { initialValue: this.router.url });

  /** The page on screen; null where there is none to speak of (the chat itself). */
  readonly page = computed<AttachedPage | null>(() => {
    const url = this.url(), path = url.split(/[?#]/)[0];
    if (/^\/(chat|login|setup)(\/|$)/.test(path)) return null;
    const open = this.plugins.here();
    const [, p, module, ...rest] = path.split('/');
    if (p === 'p' && module) {
      const m = this.plugins.matchPage(decodeURIComponent(module), rest.join('/'));
      const title = m?.page.label ?? '';
      if (!m || !title) return null;
      const label = open?.about || title;
      return { key: path + '|' + (open?.about ?? ''), label, icon: this.iconOf(m.page),
               packet: AssistantService.serialize({ page: `plugin:${module}`, intent: 'ask', hints: { title, open: open?.about, path, ...m.params, ...(open?.hints ?? {}) } }) };
    }
    let route = this.router.routerState.snapshot.root;
    while (route.firstChild) route = route.firstChild;
    const title = (route.title ?? '').replace(` · ${assistantName()}`, '').trim();
    return title ? { key: path, label: open?.about || title, icon: 'file', packet: AssistantService.serialize({ page: p || 'today', intent: 'ask', hints: { title, path, ...(open?.hints ?? {}) } }) } : null;
  });

  /** A page opened from another one has the icon of that one. */
  private iconOf(p: PluginPage): string {
    return (p.detail && this.plugins.matchPage(p.module, p.parent)?.page.icon) || p.icon || 'file';
  }

  /** The page he took off: another one is attached again. */
  private off = signal('');
  readonly attached = computed(() => { const p = this.page(); return p && p.key !== this.off() ? p : null; });
  readonly packet = computed(() => this.attached()?.packet ?? '');
  /** There is a page and he took it off: «Attach» offers it again. */
  readonly canAttach = computed(() => !!this.page() && !this.attached());

  detach(): void { this.off.set(this.page()?.key ?? ''); }
  attach(): void { this.off.set(''); }

  /** Where the conversation on screen was started, and the empty one already made ready. */
  private from = '';
  private ready = '';

  /** The button was pressed: where he was already talking he goes on, anywhere else he starts from the page he sees. */
  async begin(): Promise<void> {
    const key = this.page()?.key;
    if (!key || this.chat.isStreaming() || this.chat.pendingQuestion()) { this.follow(); return; }
    if (this.chat.messages().length && this.from === key) return;
    await this.fresh();
  }

  /** The chat is open and he changes page: the same conversation goes on, with the page he sees now. */
  follow(): void { const key = this.page()?.key; if (key) this.from = key; }

  /** A new conversation; the one before stays in the list. */
  async fresh(): Promise<void> {
    this.attach();
    this.follow();
    if (!this.chat.messages().length && this.ready && this.ready === this.session.sessionId()) return;
    try { this.ready = await this.session.clear(); } catch { return; }      // not reached: the one in course stays
    this.chat.clearMessages();
  }
}
