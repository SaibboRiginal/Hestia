import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { UI, ToastService } from '../../ui';
import { ConnectionService } from '../../services/connection.service';
import { setupError } from '../setup/setup.api';
import { copyText } from '../../core/clipboard';
import { currentLanguage, tr, TrPipe } from '../../core/i18n';
import { ComputerNode, ComputersState, HERE, jobsOf } from './computers';

const SCRIPT = 'https://raw.githubusercontent.com/SaibboRiginal/Hestia/main/install.sh';

/**
 * Link a computer (docs/work/2027-01-01-everything-from-the-page §3.3): which one, then a file to open with two clicks
 * (address and code are inside) or a code to write on the other one, then «linked». Inside the site (`computers/link`), and
 * open at `/link` for the other computer, which is not a recognised device: there only the code is asked.
 */
@Component({
  selector: 'app-link-computer',
  imports: [TrPipe, RouterLink, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.alone]': 'alone' },
  template: `
    <main>
      @if (done(); as n) {
        <span class="mark good"><hx-icon name="check" [size]="34" tone="success" /></span>
        <h1>{{ linked(n) }}</h1>
        @if (n.online) { <p>{{ "From now on it helps when it is on. When it is off, {assistant} does without it." | tr }}</p>
          <div class="hx-card pick still"><hx-icon name="check" tone="success" [size]="20" /><span class="main"><b>{{ jobs(n) }}</b><span>{{ "Tried now, it answers" | tr }}</span></span></div>
        } @else { <p class="wait" role="status"><hx-spinner [size]="16" /> {{ "It is switching on: a few minutes the first time." | tr }}</p> }
        <a hx-btn variant="primary" size="lg" routerLink="/computers">{{ "Done" | tr }}</a>
      } @else if (step() === 'choose') {
        <h1>{{ alone ? ('This computer helps {assistant}' | tr) : ('Which computer do you link?' | tr) }}</h1>
        <p>{{ "You keep using it as before. It helps only when it is on." | tr }}</p>
        @if (outside()) { <p class="bad" role="alert">{{ "You are outside home: a computer is linked from the wifi of home." | tr }}</p> }
        @if (alone) {
          <label class="code"><span>{{ "The code you see in «Link a computer»" | tr }}</span>
            <input class="hx-input" inputmode="numeric" autocomplete="off" maxlength="7" [value]="code()" (input)="code.set($any($event.target).value)" placeholder="000 000" /></label>
        } @else if (!lives) {
          <div class="list" role="radiogroup" [attr.aria-label]="'Which computer do you link?' | tr">
            <button type="button" role="radio" class="hx-card pick" [class.on]="mine()" [attr.aria-checked]="mine()" (click)="mine.set(true)"><hx-icon name="laptop" [size]="20" tone="accent" /><span class="main"><b>{{ "The one I am using" | tr }}</b><span>{{ windows ? ('With Windows' | tr) : ('With Mac or Linux' | tr) }}</span></span><i></i></button>
            <button type="button" role="radio" class="hx-card pick" [class.on]="!mine()" [attr.aria-checked]="!mine()" (click)="mine.set(false)"><hx-icon name="link" [size]="20" tone="info" /><span class="main"><b>{{ "Another one" | tr }}</b><span>{{ "I give you a code to write there" | tr }}</span></span><i></i></button>
          </div>
        }
        @if (here() && windows) {
          <h2>{{ "What it lends" | tr }}</h2>
          <div class="list" role="radiogroup" [attr.aria-label]="'What it lends' | tr">
            <button type="button" role="radio" class="hx-card pick" [class.on]="!all()" [attr.aria-checked]="!all()" (click)="all.set(false)"><hx-icon name="search" [size]="20" tone="accent" /><span class="main"><b>{{ "It reads sites and listings" | tr }}</b><span>{{ "With your Edge, in the background. Ready in a few minutes." | tr }}</span></span><i></i></button>
            <button type="button" role="radio" class="hx-card pick" [class.on]="all()" [attr.aria-checked]="all()" (click)="all.set(true)"><hx-icon name="brain" [size]="20" tone="info" /><span class="main"><b>{{ "Also its graphics card, for voice and models" | tr }}</b><span>{{ "It downloads several GB and may ask to restart Windows." | tr }}</span></span><i></i></button>
          </div>
        }
        <button hx-btn variant="primary" size="lg" [loading]="busy()" [disabled]="outside() || (alone && digits().length !== 6)" (click)="next()">{{ "alt::Next" | tr }}</button>
      } @else if (here()) {
        @if (windows) {
          <h1>{{ "Download the file and open it with two clicks" | tr }}</h1>
          <p>{{ "The code is already inside. If the browser asks, choose «Keep»; if Windows asks, press «Run» and then «Yes»." | tr }}</p>
          <a hx-btn variant="primary" size="lg" icon="download" [href]="file()" download (click)="waiting.set(true)">{{ "Download the file" | tr }}</a>
        } @else {
          <h1>{{ "Open the terminal and paste this line" | tr }}</h1>
          <div class="cmd"><code>{{ line() }}</code><button hx-btn size="sm" variant="ghost" icon="copy" iconOnly [attr.aria-label]="'Copy' | tr" [title]="'Copy' | tr" (click)="copy()"></button></div>
        }
        @if (alone) { <p>{{ "When the window says «linked» you have finished." | tr }}</p> }
        @else if (waiting() || !windows) { <p class="wait" role="status"><hx-spinner [size]="16" /> {{ "I'm waiting for it: this page tells you when it is linked." | tr }}</p> }
      } @else {
        <h1>{{ "On the other computer open" | tr }}<br /><span class="where">{{ address() }}</span></h1>
        <p>{{ "and write this code" | tr }}</p>
        <div class="number" role="status">{{ digits().slice(0, 3) }} {{ digits().slice(3) }}</div>
        <p class="small">{{ "It works once, for twelve hours." | tr }}</p>
        <p class="wait" role="status"><hx-spinner [size]="16" /> {{ "I'm waiting for it: this page tells you when it is linked." | tr }}</p>
      }
      @if (!done()) {
        @if (step() === 'do') { <button hx-btn variant="ghost" icon="arrow-left" (click)="step.set('choose')">{{ "Back" | tr }}</button> }
        @else if (!alone) { <a class="later" routerLink="/computers">{{ "Not now" | tr }}</a> }
      }
    </main>`,
  styles: [`
    :host { display: grid; flex: 1; min-height: 0; overflow: auto; } :host(.alone) { min-height: 100dvh; background: var(--backdrop, var(--bg)); }
    main { width: min(600px, 100%); margin: auto; padding: 28px 20px var(--foot-inset, 28px); display: flex; flex-direction: column; align-items: center; gap: 14px; text-align: center; }
    h1 { font-size: 24px; font-weight: 600; letter-spacing: -.3px; text-wrap: balance; } h2 { font-size: 14px; font-weight: 600; align-self: flex-start; margin-top: 4px; } p { color: var(--text-2); max-width: 520px; text-wrap: pretty; }
    .mark { width: 76px; height: 76px; border-radius: 50%; display: grid; place-items: center; background: var(--success-soft); }
    .list { width: 100%; display: flex; flex-direction: column; gap: 9px; }
    .pick { width: 100%; display: flex; align-items: center; gap: 14px; padding: 14px 16px; text-align: left; font: inherit; color: inherit; cursor: pointer; border: 1px solid var(--border); }
    .pick.on { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); } .still { cursor: default; }
    .pick:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    .pick i { width: 20px; height: 20px; flex: none; border-radius: 50%; border: 2px solid var(--border-strong, var(--border)); } .pick.on i { border: 6px solid var(--accent); }
    .main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } b { font-weight: 600; } .main span { font-size: 13px; color: var(--text-3); }
    .where { color: var(--accent); overflow-wrap: anywhere; } .number { font-size: clamp(44px, 14vw, 68px); font-weight: 700; letter-spacing: .08em; font-variant-numeric: tabular-nums; line-height: 1.1; white-space: nowrap; }
    .code { display: flex; flex-direction: column; gap: 6px; } .code input { font-size: 28px; text-align: center; letter-spacing: .12em; height: 58px; width: 240px; margin: auto; }
    .cmd { width: 100%; display: flex; align-items: center; gap: 8px; background: var(--surface-2); border-radius: var(--radius); padding: 10px; } .cmd code { flex: 1; min-width: 0; font-size: 12.5px; overflow-wrap: anywhere; text-align: left; }
    .wait { display: flex; gap: 10px; align-items: center; font-size: 13.5px; text-align: left; } .small, .later { color: var(--text-3); font-size: 13.5px; } .bad { color: var(--danger); }
  `],
})
export class LinkComputerComponent {
  private http = inject(HttpClient);
  private toasts = inject(ToastService);
  private connection = inject(ConnectionService);
  private route = inject(ActivatedRoute).snapshot;
  /** `/link`: on the computer to link, without being a recognised device. */
  readonly alone = !!this.route.data['alone'];
  readonly windows = /Windows/i.test(navigator.userAgent);
  /** Opened on the computer she lives on: only another one can be linked. */
  readonly lives = /^(localhost|127\.)/.test(location.hostname);
  readonly step = signal<'choose' | 'do'>('choose');
  readonly mine = signal(!this.lives && !/Android|iPhone|iPad/i.test(navigator.userAgent));
  readonly all = signal(false);
  readonly busy = signal(false);
  readonly waiting = signal(false);
  readonly code = signal(this.route.queryParamMap.get('code') || '');
  readonly done = signal<ComputerNode | null>(null);
  private central = signal('');
  readonly digits = computed(() => this.code().replace(/\D/g, '').slice(0, 6));
  readonly here = computed(() => this.alone || this.mine());
  readonly outside = computed(() => !this.alone && this.connection.place() === 'outside');
  readonly file = computed(() => `/api/webui/link/file?code=${this.digits()}&what=${this.all() ? 'all' : 'sites'}&lang=${currentLanguage()}`);
  readonly host = computed(() => this.lives ? this.central() || location.hostname : location.hostname);
  readonly address = computed(() => `${this.host()}:${location.protocol === 'https:' || !location.port ? 19015 : location.port}/link`);
  readonly line = computed(() => `curl -fsSL ${SCRIPT} | bash -s -- --join ${this.digits()} --central ${this.central() || this.host()}`);
  private before = new Set<string>();

  constructor() {
    if (this.alone) return;
    const timer = setInterval(() => { if (this.step() === 'do' && !this.done()?.online) void this.look(); }, 4000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  linked(n: ComputerNode): string { return tr('{0} is linked', n.name); }
  readonly jobs = (n: ComputerNode): string => { const t = jobsOf(n); return t.charAt(0).toUpperCase() + t.slice(1); };

  async next() {
    if (this.alone) { this.step.set('do'); return; }
    this.busy.set(true);
    try {
      this.before = new Set((await this.nodes()).map(n => n.id));
      if (!this.digits()) {      // the one already given still works after «Back»
        const p = await firstValueFrom(this.http.post<{ code: string; central: string }>('/api/webui/setup/machines/pair', {}));
        this.central.set(p.central || '');
        this.code.set(p.code);
      }
      this.step.set('do');
    } catch (e: any) { this.toasts.error(setupError(e)); }
    this.busy.set(false);
  }

  private async nodes(): Promise<ComputerNode[]> {
    return (await firstValueFrom(this.http.get<ComputersState>('/api/webui/setup/machines'))).nodes || [];
  }

  private async look() {
    const all = await this.nodes().catch(() => null);
    const fresh = all?.find(n => n.id === this.done()?.id) ?? all?.find(n => !this.before.has(n.id));
    if (!fresh) return;
    if (this.mine()) localStorage.setItem(HERE, fresh.id);
    this.done.set(fresh);
  }

  async copy() {
    if (await copyText(this.line())) this.toasts.success(tr('Copied')); else this.toasts.error(tr('Copy failed: select it by hand'));
  }
}
