import { ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, input, linkedSignal, signal, untracked } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { ButtonComponent, IconComponent, SpinnerComponent, ToastService } from '../../ui';
import { AppearanceService } from '../../services/appearance.service';
import { MascotService } from '../../services/mascot.service';
import { MetisService } from '../../services/metis.service';
import { HestiaNotification, NotificationsService, lines, noEmoji, plain } from '../../services/notifications.service';
import { TodayFact, TodayItem, TodayOffer, TodayService } from '../../services/today.service';
import { toneOf } from '../../layout/nav.service';
import { PluginsService } from '../plugins/plugins.service';
import { locale, tr, TrPipe } from '../../core/i18n';

interface Node { it: TodayItem; key: string; right: boolean; open: boolean; way: '' | 'on' | 'to'; }
const SHOWN = 4;

/**
 * «My day» (docs/work/2026-12-24-day-in-one-tap §3.3): the path. What is done is green and stays where it really happened;
 * what comes is only a suggestion, dashed; what was not done and is not possible any more is simply not there. Under it, or
 * beside it on a wide window, what needs an answer and what she did by herself.
 */
@Component({
  selector: 'hx-day-view',
  imports: [TrPipe, RouterLink, ButtonComponent, IconComponent, SpinnerComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (today.view()?.headline?.text; as h) { <p class="head">{{ h }}</p> }
    <div class="cols">
      <section class="way" [attr.aria-label]="'My day' | tr">
        @if (nodes().length) {
          <ol>
            @for (n of nodes(); track n.key) {
              <li [class.r]="n.right" [attr.data-state]="n.it.state" [class.open]="n.open" [style.--h]="color(n.it.module)">
                <div class="box">
                  <a class="n" [routerLink]="n.it.kind === 'step' ? null : path(n.it)" tabindex="0" [attr.role]="n.it.kind === 'step' ? 'button' : null" (click)="tap($event, n)" (keydown.enter)="tap($event, n)" [attr.aria-expanded]="n.it.kind === 'step' ? n.open : null">
                    <span class="ic"><hx-icon [name]="icon(n.it)" [size]="n.open ? 30 : 25" />@if (n.it.state === 'done') { <i class="yes" [title]="'alt3::done' | tr"><hx-icon name="check" [size]="13" /></i> }</span>
                    <span class="tx"><b>{{ n.it.title }}</b><small>{{ words(n.it) }}</small></span>
                  </a>
                  @if (n.open) {
                    <span class="acts">
                      @if (n.it.state === 'done') {
                        <button hx-btn size="sm" variant="secondary" [disabled]="!!today.busy()" (click)="act('undo', n)">{{ "Undo" | tr }}</button>
                      } @else {
                        @if (n.it.do) { <button hx-btn size="sm" variant="primary" [disabled]="!!today.busy()" (click)="act('do', n)">{{ n.it.label || ('Done' | tr) }}</button>
                          <a hx-btn size="sm" variant="secondary" [routerLink]="path(n.it)">{{ "Open" | tr }}</a> }
                        @else { <a hx-btn size="sm" variant="primary" [routerLink]="path(n.it)">{{ n.it.label || ('Open' | tr) }}</a> }
                        <button hx-btn size="sm" variant="ghost" [disabled]="!!today.busy()" (click)="act('skip', n)">{{ "Not today" | tr }}</button>
                      }
                    </span>
                  }
                </div>
                @if (n.way) { <span class="dots" aria-hidden="true" [class.on]="n.way === 'on'"><svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d="M6 0C48 2 74 26 78 96" /></svg></span> }
              </li>
            }
          </ol>
        } @else if (today.view()) { <p class="none">{{ "Nothing planned today." | tr }}</p> }
        @else if (today.failed()) {
          <p class="none">{{ "Your day is not available right now." | tr }} <button hx-btn variant="ghost" size="sm" (click)="reload()">{{ "Try again" | tr }}</button></p>
        } @else { <div class="center"><hx-spinner /></div> }
        @if (look.assistant()) { <div class="seat" [class.l]="!!nodes().length && nodes().at(-1)!.right" [attr.data-assistant-seat]="active() ? '' : null" data-zoom="1.6" aria-hidden="true"></div> }
      </section>

      <div class="side">
        @if (waiting()) {
          <section class="card" aria-labelledby="t-need">
            <h2 id="t-need">{{ "Needs you" | tr }}<span class="num"> · {{ waiting() }}</span></h2>
            @for (n of pending(); track n.id) {
              <article class="need" [style.--h]="color(n.source)">
                <i></i>
                <a class="tx" [routerLink]="['/p/hermes/notifications']" [queryParams]="{ focus: n.id }"><b>{{ title(n) }}</b>@if (text(n)) {<small>{{ text(n) }}</small>}</a>
                <span class="nb">
                  @for (a of buttons(n); track a.id; let first = $first) {
                    <button hx-btn size="sm" [variant]="first ? 'primary' : 'secondary'" [disabled]="notices.busy() === n.id" (click)="notices.answer(n, a)">{{ clean(a.label) }}</button>
                  } @empty { <a hx-btn size="sm" variant="primary" routerLink="/p/hermes/notifications" [queryParams]="{ focus: n.id }">{{ "Open" | tr }}</a> }
                </span>
              </article>
            }
            @if (waiting() > pending().length && pending().length) { <a class="all" routerLink="/p/hermes/notifications" [queryParams]="{ filter: 'pending' }">{{ "See all" | tr }}</a> }
          </section>
        }
        @if (today.view(); as v) {
          @if (v.loose.length || v.done.length || offers().length) {
            <section class="card">
              @if (v.loose.length) {
                <h2>{{ "During the day" | tr }}</h2>
                <ul class="facts">@for (f of v.loose; track f.module + f.text) { <li [attr.data-tone]="f.tone || null"><hx-icon [name]="f.icon || 'dot'" [size]="17" /><span>{{ f.text }}</span></li> }</ul>
              }
              @if (v.done.length) {
                <h2>{{ "So far" | tr }}</h2>
                <ul class="facts">@for (f of v.done; track f.module + f.text) { <li><hx-icon [name]="f.icon || 'check'" [size]="17" /><span>{{ f.text }}</span></li> }</ul>
              }
              @if (offers().length) { <div class="offers">@for (o of offers(); track o.module + o.label) { <button hx-btn size="sm" variant="secondary" (click)="offer(o)">{{ o.label }}</button> }</div> }
            </section>
          }
          @if (v.handled.length) {
            <section class="card">
              <h2>{{ "I took care of it" | tr }}</h2>
              <ul class="facts">@for (f of v.handled; track f.module + f.text) { <li><hx-icon name="check" [size]="17" /><a [routerLink]="home(f)">{{ f.text }}</a></li> }</ul>
            </section>
          }
        }
      </div>
    </div>`,
  styles: [`
    :host { display: block; }
    a { color: inherit; text-decoration: none; } b { font-weight: 650; } small { color: var(--text-3); }
    .head { margin: 0 0 18px; max-width: 62ch; color: var(--text-2); font-size: 16px; line-height: 1.45; }
    .cols { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 28px; align-items: start; }
    .cols:not(:has(.card)) { grid-template-columns: minmax(0, 720px); justify-content: center; }
    .way { position: relative; padding-bottom: 8px; }
    ol { list-style: none; margin: 0 auto; padding: 0; max-width: 600px; display: flex; flex-direction: column; gap: var(--gap); --gap: 26px; }
    /* Left, right, left: the dots leave the side of a card and come down on the next one. */
    ol > li { position: relative; display: flex; }
    ol > li.r { flex-direction: row-reverse; }
    .box { width: fit-content; max-width: min(76%, 380px); min-width: 46%; padding: 9px 16px 9px 9px; border-radius: 24px; border: 1.500px dashed var(--border-strong); background: linear-gradient(var(--surface), var(--surface)), var(--bg); }
    .r .box { padding: 9px 9px 9px 16px; }
    li:is([data-state=done], [data-state=past]) .box { border: 1px solid var(--border); }
    li.open .box, li[data-state=next] .box { border: 1px solid var(--border); box-shadow: var(--shadow-2); } li.open .box { padding: 13px; border-radius: 28px; max-width: min(86%, 400px); }
    .dots { position: relative; flex: 1 1 0; min-width: 0; pointer-events: none; } .r .dots { transform: scaleX(-1); }
    svg { position: absolute; left: 0; top: 50%; width: 100%; height: calc(50% + var(--gap)); overflow: visible; }
    path { fill: none; stroke: var(--border-strong); stroke-width: 9; stroke-linecap: round; stroke-dasharray: 1 19; vector-effect: non-scaling-stroke; } .on path { stroke: #22a06b; }
    .n { display: flex; align-items: center; gap: 13px; min-height: 54px; border-radius: 18px; } .r .n { flex-direction: row-reverse; text-align: right; } .r .acts { justify-content: flex-end; } .n:focus-visible { outline: 3px solid var(--focus-ring); }
    .ic { position: relative; width: 54px; height: 54px; flex: none; border-radius: 18px; display: grid; place-items: center; color: #fff; background: color-mix(in srgb, var(--h) 52%, var(--bg)); }
    li:is([data-state=next], [data-state=done], .open) .ic { background: var(--h); } .open .ic { width: 64px; height: 64px; border-radius: 21px; }
    .yes { position: absolute; top: -7px; right: -7px; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; background: #22a06b; color: #fff; border: 2.500px solid var(--bg); } .r .yes { right: auto; left: -7px; }
    .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; font-size: 15.5px; line-height: 1.25; } .tx b, .tx small { overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; } .n small { font-size: 13.5px; -webkit-line-clamp: 1; }
    .open .n small { -webkit-line-clamp: 2; } li[data-state=past] :is(b, small) { color: var(--text-3); }
    .acts { display: flex; flex-wrap: wrap; gap: 6px; padding: 11px 0 0; } .acts > * { min-height: 40px; }
    .way:has(.seat) { padding-bottom: 84px; } .seat { position: absolute; bottom: 0; right: max(2%, 50% - 290px); height: 158px; width: 110px; pointer-events: none; } .seat.l { right: auto; left: max(2%, 50% - 290px); }
    .side { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: 24px; padding: 18px 20px; min-width: 0; }
    h2 { margin: 0 0 10px; font: 650 16px/1.3 var(--font-sans); } ul + h2 { margin-top: 18px; } .num { color: var(--accent); }
    ul { list-style: none; margin: 0; padding: 0; }
    .facts li { position: static; width: auto; border: 0; background: none; display: flex; gap: 10px; padding: 5px 0; font-size: 14.5px; line-height: 1.4; color: var(--text-2); overflow-wrap: anywhere; } .facts hx-icon { color: var(--text-3); flex: none; margin-top: 2px; } .facts [data-tone=warning] hx-icon { color: var(--warning); }
    .facts span, .facts a { min-width: 0; } .facts a:hover { text-decoration: underline; }
    .need { display: flex; align-items: center; gap: 12px; padding: 11px 0; border-top: 1px solid var(--border); flex-wrap: wrap; } .need:first-of-type { border-top: 0; }
    .need > i { width: 4px; align-self: stretch; border-radius: 2px; background: var(--h); } .need .tx { flex-basis: calc(100% - 36px); font-size: 14.5px; padding: 6px 8px; margin: -6px 0 -6px -8px; border-radius: var(--radius-md); } .need .tx:hover { background: var(--surface-2); } .need small { font-size: 13px; }
    .nb { display: flex; flex-wrap: wrap; gap: 6px; padding-left: 16px; } .all { display: inline-block; margin-top: 8px; font-size: 14px; color: var(--accent); }
    .offers { display: flex; flex-wrap: wrap; gap: 8px; } ul + .offers { padding-top: 14px; } .none { color: var(--text-3); font-size: 15px; } .center { display: grid; place-items: center; padding: 40px; }
    @media (max-width: 1080px) { .cols, .cols:not(:has(.card)) { grid-template-columns: minmax(0, 720px); justify-content: center; } }
    @media (max-width: 860px) { .head { margin-bottom: 14px; font-size: 15.5px; } .cols { gap: 16px; } .side { padding-bottom: 14px; } }
  `],
})
export class DayViewComponent {
  readonly active = input(false);
  readonly today = inject(TodayService);
  readonly notices = inject(NotificationsService);
  readonly look = inject(AppearanceService);
  private plugins = inject(PluginsService);
  private mascot = inject(MascotService);
  private metis = inject(MetisService);
  private toasts = inject(ToastService);
  private router = inject(Router);
  private host = inject<ElementRef<HTMLElement>>(ElementRef);

  private readonly items = computed(() => this.today.view()?.timeline ?? []);
  /** The node that shows its buttons: the next step by itself, any other with a tap ('-' = none). */
  private readonly opened = linkedSignal({ source: () => this.items().find(i => i.state === 'next')?.ref ?? '', computation: ref => ref });
  readonly nodes = computed<Node[]>(() => {
    const all = this.items(), over = (it: TodayItem) => it.state === 'done' || it.state === 'past';
    return all.map((it, i) => {
      const next = all[i + 1];
      // Green between two things already done, and up to what comes now.
      return { it, key: it.ref + '|' + (it.kind === 'step' ? '' : it.at), right: i % 2 === 1, open: it.kind === 'step' && this.opened() === it.ref,
               way: !next ? '' : over(it) && (over(next) || next.state === 'next') ? 'on' : 'to' };
    });
  });

  /** What waits, the newest first; the same notice sent again is one thing to do. */
  private readonly open = computed(() => {
    const seen = new Set<string>();
    return this.notices.items().filter(n => n.pending).filter(n => { const key = [n.source, n.title, n.message].join('|'); return !seen.has(key) && !!seen.add(key); });
  });
  readonly waiting = computed(() => this.open().length);
  readonly pending = computed(() => this.open().slice(0, SHOWN));
  /** What the areas offer in the evening, without what a notice above already has as a button (the recap's own). */
  readonly offers = computed(() => {
    const said = new Set(this.pending().flatMap(n => this.buttons(n).map(a => this.clean(a.label))));
    return (this.today.view()?.offers ?? []).filter(o => !said.has(this.clean(o.label)));
  });

  constructor() {
    // A long path opens where the day is, not at its beginning.
    let was = false;
    effect(() => {
      const on = this.active() && !!this.nodes().length;
      if (on && !was) untracked(() => requestAnimationFrame(() => this.show()));
      was = on;
    });
  }
  private show(): void {
    const el = this.host.nativeElement.querySelector<HTMLElement>('li.open, li[data-state=next]'), pane = this.host.nativeElement.closest<HTMLElement>('.pane');
    if (!el || !pane) return;
    const r = el.getBoundingClientRect(), p = pane.getBoundingClientRect();
    if (r.bottom > p.bottom - 90 || r.top < p.top) pane.scrollTop += r.top - p.top - p.height * .3;
  }

  reload(): void { void this.today.load(); }
  color(module: string): string { return toneOf(this.plugins.modules().get(module)?.color ?? ''); }
  path(it: TodayItem): string { return this.plugins.link(it.module, it.page || this.topPage(it.module)); }
  home(f: TodayFact): string { return this.plugins.link(f.module, this.topPage(f.module)); }
  private topPage(module: string): string { return this.plugins.navPages().find(p => p.module === module && !p.parent)?.local_id ?? ''; }
  icon(it: TodayItem): string { return it.icon || (it.kind === 'reminder' ? 'bell' : it.kind === 'special' ? 'star' : it.kind === 'plan' ? this.plugins.modules().get(it.module)?.icon || 'calendar' : 'calendar'); }
  words(it: TodayItem): string {
    const clock = it.all_day ? tr('all day') : it.at ? new Date(it.at).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' }) : '';
    const at = clock && it.state === 'done' && it.kind === 'step' ? tr('m::done at {0}', clock) : clock;
    return [at, it.detail].filter(Boolean).join(' · ');
  }

  /** A step opens its buttons here, once more closes them; anything else opens its page. */
  tap(e: Event, n: Node): void {
    if (n.it.kind !== 'step') return;
    e.preventDefault();
    this.opened.set(n.open ? '-' : n.it.ref);
  }
  async act(what: 'do' | 'undo' | 'skip', n: Node): Promise<void> {
    const r = await this.today.act(what, n.it);
    if (r.open) { void this.router.navigateByUrl(this.plugins.link(r.open.module, r.open.page)); return; }
    if (r.error) { this.toasts.error(r.error); return; }
    if (what === 'do') this.mascot.order({ who: 'pet', act: 'jump', where: 'block:' + n.it.title });
    if (what === 'skip') this.toasts.show(tr('Not today, all right.'), 'info', r.back ? { label: tr('Undo'), run: () => void this.today.act('undo', n.it) } : undefined);
  }

  clean(label: string): string { return noEmoji(label); }
  title(n: HestiaNotification): string { return noEmoji(n.title || '') || plain(n.message).slice(0, 90); }
  text(n: HestiaNotification): string {
    const t = lines(n.message), head = this.title(n);
    return t.startsWith(head) ? t.slice(head.length).replace(/^[\s:.·-]+/, '') : t;
  }
  /** Answered here with the notice's own buttons; many choices, a question or a secret open the notice. */
  buttons(n: HestiaNotification) { return n.actions.length <= 3 ? n.actions : []; }

  async offer(o: TodayOffer): Promise<void> {
    if (o.command) { this.metis.open(o.command, {}, o.label); return; }
    const r = await this.plugins.call(o.service || o.module, o.method || 'POST', o.path || '', { body: o.body ?? {} });
    if (r.ok) { this.toasts.success(tr('Done')); void this.today.load(); } else this.toasts.error(r.error || tr('Error'));
  }
}
