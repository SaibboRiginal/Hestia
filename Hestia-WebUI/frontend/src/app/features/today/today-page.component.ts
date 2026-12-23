import { ChangeDetectionStrategy, Component, DestroyRef, computed, effect, inject, signal, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router, RouterLink } from '@angular/router';
import { ButtonComponent, IconComponent, SpinnerComponent, ToastService } from '../../ui';
import { AssistantService } from '../../services/assistant.service';
import { AppearanceService } from '../../services/appearance.service';
import { ChatService } from '../../services/chat.service';
import { LiveVoiceService } from '../../services/live-voice.service';
import { MascotService } from '../../services/mascot.service';
import { MetisService } from '../../services/metis.service';
import { HestiaNotification, NotificationsService, noEmoji, plain } from '../../services/notifications.service';
import { SessionService } from '../../services/session.service';
import { TodayFact, TodayItem, TodayOffer, TodayService } from '../../services/today.service';
import { toneOf } from '../../layout/nav.service';
import { PluginsService } from '../plugins/plugins.service';
import { SetupCardComponent } from '../setup/setup-card.component';
import { locale, tr, TrPipe } from '../../core/i18n';

const SHOWN = 4;

/**
 * «Today» (docs/work/2026-12-22-today-page), the first page of the site: the assistant's sentence about the day, the
 * day on one line of time, what needs an answer (answered here), what she did by herself, and a box to write to her.
 * Home, with the quick actions and the widgets, is its own page (`/home`).
 */
@Component({
  selector: 'app-today-page',
  imports: [TrPipe, RouterLink, ButtonComponent, IconComponent, SpinnerComponent, SetupCardComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="body">
      <div class="wrap">
        <header class="hero">
          @if (look.assistant()) { <div class="seat" data-assistant-seat aria-hidden="true"></div> }
          <div class="say">
            <div class="date">{{ dateLabel() }}</div>
            <h1 [class.writing]="today.writing() && !today.view()?.headline?.written" aria-live="polite">{{ headline() }}</h1>
            <p>{{ waitingLine() }}</p>
          </div>
          <a hx-btn variant="ghost" size="sm" routerLink="/home" class="home"><hx-icon name="grid" [size]="16" />{{ "alt::Home" | tr }}</a>
        </header>

        <hx-setup-card />

        <div class="cols">
          <section class="card" aria-labelledby="t-day">
            <h2 id="t-day">{{ "Your day" | tr }}</h2>
            @if (today.view(); as v) {
              <ol class="line">
                @for (it of v.timeline; track it.ref + it.at + it.title; let i = $index) {
                  @if (i === nowAt()) { <li class="now"><span>{{ "Now" | tr }} {{ clock() }}</span></li> }
                  <li>
                    <a class="it" [routerLink]="path(it)" [attr.data-state]="it.state" [style.--h]="color(it.module)">
                      <time>{{ it.all_day ? ('all day' | tr) : hhmm(it.at) }}</time>
                      <i></i>
                      <span class="tx"><b>{{ it.title }}</b>@if (it.detail) {<small>{{ it.detail }}</small>}</span>
                      @if (it.state === 'done') { <hx-icon name="check" [size]="16" [attr.aria-label]="'alt3::done' | tr" /> }
                      @else if (it.state === 'skipped') { <small class="st">{{ "alt3::skipped" | tr }}</small> }
                    </a>
                  </li>
                }
                @if (nowAt() === v.timeline.length && v.timeline.length) { <li class="now"><span>{{ "Now" | tr }} {{ clock() }}</span></li> }
              </ol>
              @if (!v.timeline.length) { <p class="none">{{ "Nothing with a time today." | tr }}</p> }
              @if (v.loose.length) {
                <h3>{{ "During the day" | tr }}</h3>
                <ul class="facts">@for (f of v.loose; track f.module + f.text) {
                  <li [attr.data-tone]="f.tone || null"><hx-icon [name]="f.icon || 'dot'" [size]="16" /><span>{{ f.text }}</span></li> }</ul>
              }
              @if (v.done.length) {
                <h3>{{ "So far" | tr }}</h3>
                <ul class="facts">@for (f of v.done; track f.module + f.text) {
                  <li><hx-icon [name]="f.icon || 'check'" [size]="16" /><span>{{ f.text }}</span></li> }</ul>
              }
            } @else if (today.failed()) {
              <p class="none">{{ "Your day is not available right now." | tr }}
                <button hx-btn variant="ghost" size="sm" (click)="reload()">{{ "Try again" | tr }}</button></p>
            } @else { <div class="center"><hx-spinner /></div> }
          </section>

          <div class="side">
            <section class="card" [class.first]="waiting()" aria-labelledby="t-need">
              <h2 id="t-need">{{ "Needs you" | tr }}@if (waiting()) {<span class="n"> · {{ waiting() }}</span>}</h2>
              @for (n of pending(); track n.id) {
                <article class="need" [style.--h]="color(n.source)">
                  <i></i>
                  <a class="tx" [routerLink]="['/p/hermes/notifications']" [queryParams]="{ focus: n.id }"><b>{{ title(n) }}</b>@if (text(n)) {<small>{{ text(n) }}</small>}</a>
                  <span class="acts">
                    @for (a of buttons(n); track a.id; let first = $first) {
                      <button hx-btn size="sm" [variant]="first ? 'primary' : 'secondary'" [disabled]="notices.busy() === n.id"
                              (click)="notices.answer(n, a)">{{ clean(a.label) }}</button>
                    } @empty {
                      <a hx-btn size="sm" variant="primary" routerLink="/p/hermes/notifications" [queryParams]="{ focus: n.id }">{{ "Open" | tr }}</a>
                    }
                  </span>
                </article>
              } @empty { <p class="none">{{ "Nothing waits for you." | tr }}</p> }
              @if (waiting() > pending().length && pending().length) {
                <a class="all" routerLink="/p/hermes/notifications" [queryParams]="{ filter: 'pending' }">{{ "See all" | tr }}</a>
              }
              @if (today.view()?.offers?.length) {
                <div class="offers">@for (o of today.view()!.offers; track o.module + o.label) {
                  <button hx-btn size="sm" variant="secondary" (click)="offer(o)">{{ o.label }}</button> }</div>
              }
            </section>

            @if (today.view()?.handled?.length) {
              <section class="card" aria-labelledby="t-did">
                <h2 id="t-did">{{ "I took care of it" | tr }}</h2>
                <ul class="did">@for (f of today.view()!.handled; track f.module + f.text) {
                  <li><a [routerLink]="home(f)">{{ f.text }}</a></li> }</ul>
              </section>
            }
          </div>
        </div>

        <form class="box" (submit)="$event.preventDefault(); send()">
          <input [value]="draft()" (input)="draft.set($any($event.target).value)" [placeholder]="'Write to {assistant}…' | tr" [attr.aria-label]="'Message' | tr" autocomplete="off">
          <button type="button" class="ib" (click)="talk()" [attr.aria-label]="(live.on ? 'Stop Talk' : 'Talk') | tr"><hx-icon name="waveform" [size]="18" /></button>
          <button type="submit" class="ib send" [disabled]="!draft().trim() || chat.isStreaming()" [attr.aria-label]="'Send' | tr"><hx-icon name="send" [size]="17" /></button>
        </form>
      </div>
    </div>`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .body { flex: 1; overflow: auto; padding: 30px 28px 0; }
    .wrap { max-width: 1240px; margin: 0 auto; display: flex; flex-direction: column; gap: 20px; }
    .hero { display: flex; align-items: center; gap: 22px; min-height: 124px; padding-left: var(--head-inset, 0px); }
    .seat { width: 92px; height: 124px; flex: none; }
    .say { flex: 1; min-width: 0; }
    .date { font-size: 13.5px; color: var(--text-3); margin-bottom: 6px; }
    .date::first-letter { text-transform: uppercase; }
    h1 { margin: 0; font: 700 clamp(22px, 2.5vw, 34px)/1.22 var(--font-display, var(--font-sans)); letter-spacing: -.02em; text-wrap: balance;
         max-width: 40ch; overflow-wrap: anywhere; transition: opacity var(--dur) var(--ease); }
    h1.writing { opacity: .55; }
    .say p { margin: 8px 0 0; color: var(--text-2); font-size: 15px; }
    .home { align-self: flex-start; }
    hx-setup-card { display: contents; }
    .cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 18px; align-items: start; }
    .side { display: flex; flex-direction: column; gap: 18px; min-width: 0; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 18px 20px; min-width: 0; }
    h2 { margin: 0 0 10px; font: 650 16px/1.3 var(--font-sans); } h2 .n { color: var(--accent); }
    h3 { margin: 16px 0 6px; font: 600 12.5px var(--font-sans); color: var(--text-3); }
    ol, ul { list-style: none; margin: 0; padding: 0; }
    b { font-weight: 600; } small { font-size: 13px; color: var(--text-3); }
    .it { display: flex; align-items: center; gap: 12px; min-height: 48px; padding: 6px 8px; margin: 0 -8px; border-radius: var(--radius-md); color: var(--text); text-decoration: none; }
    .it:hover, .need .tx:hover b { background: var(--surface-2); }
    .it time { width: 52px; flex: none; font-size: 13.5px; color: var(--text-2); font-variant-numeric: tabular-nums; }
    .it > i, .need > i { width: 4px; align-self: stretch; min-height: 32px; border-radius: 2px; background: var(--h, var(--accent)); flex: none; }
    .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; font-size: 14.5px; line-height: 1.35; overflow-wrap: anywhere; color: var(--text); text-decoration: none; }
    .it hx-icon { color: var(--success); flex: none; }
    .it[data-state=done] :is(b, small, time), .it[data-state=past] :is(b, small, time), .it[data-state=skipped] :is(b, small, time) { color: var(--text-3); font-weight: 500; }
    .it:is([data-state=done], [data-state=past], [data-state=skipped]) > i { opacity: .4; }
    .now { display: flex; align-items: center; margin: 4px 0; } .now::before { content: ''; flex: 1; height: 2px; background: var(--accent); }
    .now span { padding: 2px 9px; border-radius: var(--radius-full); background: var(--accent); color: var(--accent-contrast); font-size: 12px; font-weight: 600; }
    .facts li { display: flex; gap: 10px; padding: 5px 0; font-size: 14px; line-height: 1.4; color: var(--text-2); overflow-wrap: anywhere; }
    .facts span { min-width: 0; } .facts hx-icon { color: var(--text-3); flex: none; margin-top: 2px; } .facts [data-tone=warning] hx-icon { color: var(--warning); }
    .need { display: flex; align-items: center; gap: 12px; padding: 11px 0; border-top: 1px solid var(--border); }
    .need:first-of-type { border-top: 0; }
    .need small { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .acts { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; max-width: 48%; }
    .all { display: inline-block; margin-top: 8px; font-size: 13.5px; color: var(--accent); }
    .offers { display: flex; flex-wrap: wrap; gap: 8px; padding-top: 12px; margin-top: 8px; border-top: 1px solid var(--border); }
    .did li { padding: 5px 0; font-size: 14.5px; line-height: 1.4; overflow-wrap: anywhere; } .did a { color: var(--text); text-decoration: none; } .did a:hover { text-decoration: underline; }
    .none { margin: 0; color: var(--text-3); font-size: 14px; } .center { display: grid; place-items: center; padding: 28px; }
    .box { position: sticky; bottom: 0; margin-right: var(--say-inset, 0px); z-index: 2; display: flex; align-items: center; gap: 6px; padding: 6px 8px 6px 18px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border); border-radius: var(--radius-xl); box-shadow: var(--shadow-2); }
    .box:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
    .box input { flex: 1; min-width: 0; height: 40px; border: 0; background: none; font: inherit; font-size: 15px; color: var(--text); outline: none; }
    .ib { width: 40px; height: 40px; display: grid; place-items: center; border-radius: 50%; color: var(--text-3); flex: none; } .ib:hover { background: var(--surface-2); color: var(--text); }
    .send { background: var(--accent); color: var(--accent-contrast); } .send:hover { background: var(--accent); color: var(--accent-contrast); } .send:disabled { opacity: .4; }
    /* One column: what needs an answer comes before the day. */
    @media (max-width: 1080px) { .cols { grid-template-columns: minmax(0, 1fr); } .side { display: contents; } .first { order: -1; } }
    @media (max-width: 860px) {
      .body { padding: 14px 14px 0; }
      .wrap { gap: 14px; }
      .hero { padding-left: 0; padding-top: 40px; gap: 12px; min-height: 0; position: relative; align-items: flex-start; }
      .home { position: absolute; right: 0; top: 0; }
      .seat { width: 62px; height: 92px; }
      .card { padding: 15px 15px; }
      .need { flex-wrap: wrap; } .need > i { min-height: 0; } .need .tx { flex-basis: calc(100% - 20px); }
      .acts { max-width: none; justify-content: flex-start; padding-left: 16px; }
    }
    @media (prefers-reduced-motion: reduce) { h1 { transition: none; } }
  `],
})
export class TodayPageComponent {
  readonly today = inject(TodayService);
  readonly notices = inject(NotificationsService);
  readonly look = inject(AppearanceService);
  readonly chat = inject(ChatService);
  readonly live = inject(LiveVoiceService);
  private plugins = inject(PluginsService);
  private metis = inject(MetisService);
  private mascot = inject(MascotService);
  private session = inject(SessionService);
  private toasts = inject(ToastService);
  private router = inject(Router);

  readonly draft = signal('');
  readonly tick = signal(Date.now());
  readonly clock = computed(() => this.hhmm(new Date(this.tick()).toISOString()));
  readonly dateLabel = computed(() => new Date(this.tick()).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }));
  readonly headline = computed(() => this.today.view()?.headline.text ?? tr('Today'));
  /** What waits, the newest first; the same notice sent again is one thing to do. */
  private readonly open = computed(() => {
    const seen = new Set<string>();
    return this.notices.items().filter(n => n.pending).filter(n => {
      const key = [n.source, n.title, n.message].join('|');
      return !seen.has(key) && !!seen.add(key);
    });
  });
  readonly waiting = computed(() => this.open().length);
  readonly pending = computed(() => this.open().slice(0, SHOWN));
  readonly waitingLine = computed(() => {
    const n = this.waiting();
    return n === 0 ? tr('Nothing waits for you.') : n === 1 ? tr('One thing waits for your answer.') : tr('{0} things wait for your answer.', n);
  });
  /** Where the «now» mark goes: before the first thing still to come. */
  readonly nowAt = computed(() => {
    const items = this.today.view()?.timeline ?? [];
    const now = this.tick();
    const i = items.findIndex(x => !x.all_day && new Date(x.at ?? 0).getTime() > now);
    return i < 0 ? items.length : i;
  });

  constructor() {
    this.notices.filter.set('pending');
    // The catalog arrives after the first paint: read once the module is known, and again when notices change.
    effect(() => { if (this.plugins.modules().has('athena')) untracked(() => this.reload()); });
    let last = -1;
    effect(() => {
      const n = this.notices.counts().pending;
      untracked(() => { if (last >= 0 && n !== last && n !== this.notices.items().filter(x => x.pending).length) void this.notices.refresh(); last = n; });
    });
    inject(AssistantService).changed$.pipe(takeUntilDestroyed()).subscribe(() => void this.today.load());
    const back = () => { if (!document.hidden) { this.tick.set(Date.now()); this.reload(); } };
    document.addEventListener('visibilitychange', back);
    // The clock of the «now» mark; when something of the day passes, the day is read again.
    const timer = setInterval(() => {
      const before = this.nowAt(), day = new Date(this.tick()).getDate();
      this.tick.set(Date.now());
      if (before !== this.nowAt() || day !== new Date().getDate()) void this.today.load();
    }, 30_000);
    inject(DestroyRef).onDestroy(() => { clearInterval(timer); document.removeEventListener('visibilitychange', back); });
  }

  reload(): void { void this.today.load(); void this.notices.refresh(); }

  hhmm(iso: string | null): string {
    return iso ? new Date(iso).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' }) : '';
  }
  color(module: string): string { return toneOf(this.plugins.modules().get(module)?.color ?? ''); }
  path(it: TodayItem): string { return this.plugins.link(it.module, it.page || this.topPage(it.module)); }
  home(f: TodayFact): string { return this.plugins.link(f.module, this.topPage(f.module)); }
  private topPage(module: string): string {
    return this.plugins.navPages().find(p => p.module === module && !p.parent)?.local_id ?? '';
  }

  clean(label: string): string { return noEmoji(label); }
  title(n: HestiaNotification): string { return noEmoji(n.title || '') || plain(n.message).slice(0, 90); }
  text(n: HestiaNotification): string {
    const t = plain(n.message), head = this.title(n);
    return t.startsWith(head) ? t.slice(head.length).replace(/^[\s:.·-]+/, '') : t;
  }
  /** Answered here with the notice's own buttons; many choices, a question or a secret open the notice. */
  buttons(n: HestiaNotification) { return n.actions.length <= 3 ? n.actions : []; }

  async offer(o: TodayOffer): Promise<void> {
    if (o.command) { this.metis.open(o.command, {}, o.label); return; }
    const r = await this.plugins.call(o.service || o.module, o.method || 'POST', o.path || '', { body: o.body ?? {} });
    if (r.ok) { this.toasts.success(tr('Done')); void this.today.load(); } else this.toasts.error(tr('Did not work, try again'));
  }

  send(): void {
    const t = this.draft().trim();
    if (!t || this.chat.isStreaming()) return;
    void this.chat.sendMessage(t, this.session.sessionId() || '', 'auto', 'generic');
    this.draft.set('');
    this.mascot.chatOpen.set(true);
  }
  talk(): void {
    if (this.live.on) { this.live.stop(); return; }
    void this.live.start().then(() => { if (this.live.error()) this.toasts.error(this.live.error()); });
  }
}
