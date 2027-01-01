import { ChangeDetectionStrategy, Component, computed, DestroyRef, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ConnectionService } from '../../services/connection.service';
import { PluginsService } from '../plugins/plugins.service';
import { APP_URL, phoneApp } from '../../core/phone-app';
import { currentLanguage, tr, TrPipe } from '../../core/i18n';
import { qrPath } from '../../core/qr';
import { UI } from '../../ui';

/** «Connection»: where this device reaches the assistant now, one button to connect again, and how to put the app on
 *  a phone or tablet (docs/work/2026-12-24-app-on-phone-and-tablet §3.2). */
@Component({
  selector: 'app-connection-page',
  imports: [TrPipe, RouterLink, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <hx-page-header [title]="'Connection' | tr" [subtitle]="'Where this device reaches {assistant}' | tr"></hx-page-header>
    <div class="body">
      <section class="hx-card now" aria-live="polite">
        <hx-icon [name]="connection.place() === 'home' ? 'home' : connection.place() === 'outside' ? 'cloud' : 'offline'" [size]="34" [tone]="connection.place() === 'off' ? 'warning' : 'success'" />
        <h2>{{ title() }}</h2>
        <p>{{ line() }}</p>
        @if (plugins.waiting(); as n) { <hx-badge tone="warning">{{ n }} {{ "to send" | tr }}</hx-badge> }
        @if (connection.place() === 'off') {
          <button hx-btn variant="primary" size="lg" block icon="refresh" [loading]="busy()" (click)="connect()">{{ "Connect me" | tr }}</button>
          @if (asked()) {
            <ol><li>{{ "In Telegram tap «Start»: I open the way from outside home." | tr }}</li><li>{{ "Come back here, or tap the notification: this device connects by itself." | tr }}</li></ol>
            <a hx-btn block icon="send" [href]="app!.ask" target="_blank" rel="noopener">{{ "Open Telegram again" | tr }}</a>
          } @else if (failed()) { <p class="bad" role="alert">{{ "I did not find {assistant}. At home check the wifi; outside, write «connect me» to the bot on Telegram." | tr }}</p> }
        }
      </section>

      @if (app && connection.place() === 'home') {
        <section class="hx-card row"><hx-icon name="cloud" [size]="22" [tone]="ready() ? 'success' : 'muted'" />
          <div class="main"><b>{{ "Going out?" | tr }}</b><span class="sub">{{ ready() ? ('Ready: outside home this device connects by itself.' | tr) : ('Open the way from outside now, so you are already connected when you leave the wifi.' | tr) }}</span>
            @if (late()) { <span class="bad" role="alert">{{ "It is still opening: the first time it can take a few minutes. I keep looking by myself." | tr }}</span> }</div>
          @if (!ready()) { <button hx-btn size="sm" variant="primary" [loading]="busy()" (click)="prepare()">{{ "Get ready" | tr }}</button> }</section>
      }
      @if (app) {
        <a class="hx-card row link" [href]="app.base + '?connect'"><hx-icon name="settings" [size]="20" tone="muted" /><div class="main"><b>{{ "Address of home" | tr }}</b><span class="sub">{{ app.home }}</span></div></a>
      } @else {
        <section class="hx-card phone">
          <div class="main"><b>{{ "Put it on the phone or tablet" | tr }}</b>
            <span class="sub">{{ "On the wifi of home, scan the code with the camera. It becomes an app: it opens at once, works without network and connects from outside too." | tr }}</span>
            <a [href]="open" target="_blank" rel="noopener">{{ "On this device: open the app" | tr }}</a></div>
          @if (code) { <svg viewBox="-2 -2 41 41" role="img" [attr.aria-label]="'Code to scan' | tr"><rect x="-2" y="-2" width="41" height="41" fill="#fff" /><path [attr.d]="code" fill="#000" /></svg> }
        </section>
      }
      <a class="hx-card row link" routerLink="/devices"><hx-icon name="lock" [size]="20" tone="muted" /><div class="main"><b>{{ "Devices and access" | tr }}</b></div></a>
    </div>`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .body { flex: 1; overflow: auto; padding: 18px 24px var(--foot-inset, 32px); display: flex; flex-direction: column; gap: 12px; } .body > * { max-width: 620px; width: 100%; flex-shrink: 0; }
    .now { display: flex; flex-direction: column; align-items: center; gap: 10px; text-align: center; padding: 26px 20px; } h2 { font-size: 20px; font-weight: 600; } .now p { color: var(--text-2); max-width: 440px; }
    ol { text-align: left; padding-left: 22px; display: grid; gap: 6px; color: var(--text-2); }
    .row { display: flex; align-items: center; gap: 12px; padding: 14px; min-height: 56px; } .link { color: inherit; text-decoration: none; }
    .main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; } b { font-weight: 600; font-size: 14.5px; } .sub { font-size: 13px; color: var(--text-3); overflow-wrap: anywhere; }
    .phone { display: flex; gap: 18px; padding: 16px; flex-wrap: wrap; align-items: center; } .phone .main { min-width: 220px; } .phone a { color: var(--accent); font-size: 13.5px; } .phone svg { width: 170px; border-radius: var(--radius-md); }
    .now .bad, .bad { color: var(--danger); font-size: 13px; }
    @media (max-width: 720px) { .body { padding: 14px 12px var(--foot-inset, 28px); } }
  `],
})
export class ConnectionPageComponent {
  readonly connection = inject(ConnectionService);
  readonly plugins = inject(PluginsService);
  readonly app = phoneApp;
  readonly url = `${APP_URL}?lang=${currentLanguage()}&home=${location.protocol === 'http:' && location.hostname !== 'localhost' ? location.origin : 'http://hestia.local:19015'}`;
  /** Followed on this device: Hestia adds the way from outside, so it works away from home too. */
  readonly open = `/connect?lang=${currentLanguage()}`;
  readonly code = phoneApp ? '' : qrPath(this.url);
  busy = signal(false);
  asked = signal(false);
  failed = signal(false);
  late = signal(false);
  ready = signal(!!phoneApp?.open);
  title = computed(() => ({ home: tr('Connected, at home'), outside: tr('Connected, from outside home'), off: tr('Not connected') })[this.connection.place()]);
  line = computed(() => ({ home: tr('Over the wifi of your home.'), outside: tr('Through the way from outside.'),
    off: tr('Your pages open with the last saved data; what you mark leaves by itself when you are connected again.') })[this.connection.place()]);

  /** Home and the last way from outside first; when nobody answers the bot opens a new one. */
  async connect() {
    this.busy.set(true);
    this.failed.set(false);
    const ok = await this.connection.look();
    this.busy.set(false);
    if (ok) return;
    const bot = this.app?.ask;
    if (!bot) { this.failed.set(true); return; }
    this.asked.set(true);
    window.open(bot, '_blank', 'noopener');
  }

  private looking = true;
  constructor() { inject(DestroyRef).onDestroy(() => { this.looking = false; }); }

  /** Not open yet: asked again by itself while the page is looked at. */
  async prepare() {
    this.busy.set(true);
    const ok = await this.app!.prepare().catch(() => false);
    this.ready.set(ok);
    this.late.set(!ok);
    this.busy.set(false);
    if (!ok) setTimeout(() => { if (this.looking && !this.busy() && !this.ready()) void this.prepare(); }, 15_000);
  }
}
