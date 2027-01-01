import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, output, signal, viewChild } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { ButtonComponent, IconComponent } from '../../ui';
import { AppearanceService } from '../../services/appearance.service';
import { DAY_CARD, TileView, TilesService } from '../../services/tiles.service';
import { TodayItem, TodayService } from '../../services/today.service';
import { NavService, toneOf } from '../../layout/nav.service';
import { PluginsService } from '../plugins/plugins.service';
import { QuickActionsService } from '../plugins/quick-actions.service';
import { QuickChipView } from '../plugins/plugins.types';
import { SetupCardComponent } from '../setup/setup-card.component';
import { LedgeComponent } from '../../layout/effects/ledge.component';
import { assistantName, locale, tr, TrPipe } from '../../core/i18n';

interface Card {
  id: string; module: string; label: string; icon: string; color: string; link: string; query?: Record<string, string>; online: boolean;
  tile: TileView | null; photo: string; size: 'tall' | 'wide' | '';
}
interface Small { id: string; module: string; label: string; icon: string; color: string; link: string; online: boolean; }

/** When a step without an hour is for, in one word. */
const PARTS: Record<string, string> = { morning: 'Morning', midday: 'Lunch', afternoon: 'Afternoon', evening: 'Evening' };
const clock = (at: string) => new Date(at).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });

/**
 * The home (docs/work/2026-12-24-day-in-one-tap §3.2): she says what counts now, with the two buttons that matter; the
 * owner's favourites are living cards, the rest small icons. One tap opens, a long press (or the right button) has the
 * quick actions, «Arrange» moves things. Everything is drawn from the copy of the last time: the page never waits.
 */
@Component({
  selector: 'hx-home-view',
  imports: [TrPipe, RouterLink, ButtonComponent, IconComponent, SetupCardComponent, LedgeComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="grid">
      <section class="stage" [class.alone]="!look.assistant()">
        <div class="say" data-perch="off">
          <hx-ledge /><p aria-live="polite">{{ says() }}</p>
          <div class="bs">
            <button hx-btn variant="primary" (click)="day.emit()">{{ "What do I do today?" | tr }}</button>
            @if (step(); as s) { <a hx-btn variant="secondary" [routerLink]="stepLink(s)">{{ s.label || s.title }}</a> }
          </div>
        </div>
        @if (look.assistant()) { <div class="seat" [attr.data-assistant-seat]="active() ? '' : null" data-zoom="6" aria-hidden="true"></div> }
      </section>

      <div class="rest">
        @if (waiting()) {
          <button type="button" class="wait" (click)="day.emit()"><hx-icon name="bell" [size]="18" /><span>{{ waiting() === 1 ? ('One thing waits for your answer.' | tr) : ('{0} things wait for your answer.' | tr: waiting()) }}</span><hx-icon name="chevron-right" [size]="16" /></button>
        }

        <div class="cards" [class.edit]="arranging()">
          @for (c of cards(); track c.id) {
            <a class="c" [routerLink]="arranging() ? null : c.link" tabindex="0" [queryParams]="c.query" [attr.data-id]="c.id" [attr.data-size]="c.size || null" [class.off]="!c.online"
               [style.--h]="c.color" [class.held]="held() === c.id" draggable="false" (contextmenu)="menu($event, c)"
               (pointerdown)="take($event, c.id)" (pointermove)="drag($event)" (pointerup)="drop()" (pointercancel)="drop()" (keydown)="nudge($event, c.id)">
              <hx-ledge />
              @if (c.photo) {
                <img [src]="c.photo" (error)="broken.set(broken().concat(c.photo))" alt="" draggable="false" decoding="async"><span class="cv"><b>{{ c.label }}</b><small>{{ c.tile?.text }}</small></span>
              } @else {
                @if (c.tile?.figure; as f) { @if (f.kind === 'fill') { <span class="fill" [style.background-size]="'100% ' + pct(f) + '%'"></span> } }
                <span class="tt"><span class="ic" [class.did]="c.tile?.done" [title]="c.tile?.done ? ('alt3::done' | tr) : ''"><hx-icon [name]="c.tile?.done ? 'check' : c.icon" [size]="19" /></span><span>{{ c.label }}</span></span>
                @if (c.tile?.rows?.length) {
                  <span class="rows">@for (r of c.tile!.rows!; track $index) { <span><b>{{ r.value }}</b><small>{{ r.text }}</small></span> }</span>
                } @else if (c.tile) {
                  <span class="vv">
                    <span class="wd">@if (c.tile.value) {<b>{{ c.tile.value }}</b>}<small>{{ c.tile.text }}</small></span>
                    @if (c.tile.figure; as f) {
                      @if (f.kind === 'ring') {
                        <svg class="ring" viewBox="0 0 44 44"><circle cx="22" cy="22" r="18" /><circle class="on" [style.opacity]="f.at ? 1 : 0" cx="22" cy="22" r="18" pathLength="100" [attr.stroke-dasharray]="pct(f) + ' 100'" /></svg>
                      } @else if (f.kind === 'dots') { <span class="dots">@for (d of dots(f); track $index) { <i [class.on]="d"></i> }</span> }
                    }
                  </span>
                }
              }
              @if (c.tile?.done && c.photo) { <span class="ok" [title]="'alt3::done' | tr"><hx-icon name="check" [size]="15" /></span> }
              @if (arranging()) { <button type="button" class="x" (pointerdown)="$event.stopPropagation()" (click)="remove($event, c.id)" [attr.aria-label]="'Take off favourites' | tr"><hx-icon name="x" [size]="15" /></button> }
            </a>
          }
        </div>
        @if (arranging()) { <p class="tip">{{ "Drag a card to move it. Tap an icon below to make it a card." | tr }}</p> }

        <div class="small">
          @for (s of small(); track s.id) {
            <a [routerLink]="arranging() ? null : s.link" tabindex="0" (keydown.enter)="arranging() ? add($event, s.id) : null" [class.off]="!s.online" [style.--h]="s.color" (click)="arranging() ? add($event, s.id) : null" (contextmenu)="menu($event, s)">
              <span class="ic"><hx-icon [name]="s.icon" [size]="21" />@if (arranging()) {<em><hx-icon name="plus" [size]="12" /></em>}</span><span>{{ s.label }}</span></a>
          }
          <button type="button" (click)="arranging.set(!arranging())" [class.on]="arranging()">
            <span class="ic g"><hx-icon [name]="arranging() ? 'check' : 'swap'" [size]="21" /></span><span>{{ (arranging() ? 'Done' : 'Arrange') | tr }}</span></button>
        </div>
        <hx-setup-card />
      </div>
    </div>

    <dialog #sheet class="sheet" (click)="$event.target === sheet && sheet.close()" (close)="chosen.set(null)">
      @if (chosen(); as c) {
        <h2>{{ c.label }}</h2>
        @for (q of actions(); track q.key) {
          <button type="button" [disabled]="quick.busy() === q.key" (click)="run(q)"><hx-icon [name]="q.icon || 'zap'" [size]="19" /><span>{{ q.label }}@if (q.hint) {<small>{{ q.hint }}</small>}</span>
            @if (q.state === 'done') { <hx-icon class="yes" name="check" [size]="18" /> }</button>
        }
        @if (actions().length) { <hr> }
        <a [routerLink]="c.link" (click)="sheet.close()"><hx-icon name="external" [size]="19" /><span>{{ "Open" | tr }}</span></a>
        @if (tiles.favourites().includes(c.id)) {
          <button type="button" (click)="remove($event, c.id); sheet.close()"><hx-icon name="x" [size]="19" /><span>{{ "Take off favourites" | tr }}</span></button>
        } @else { <button type="button" (click)="add($event, c.id); sheet.close()"><hx-icon name="plus" [size]="19" /><span>{{ "Put among favourites" | tr }}</span></button> }
        <button type="button" (click)="arranging.set(true); sheet.close()"><hx-icon name="swap" [size]="19" /><span>{{ "Arrange" | tr }}</span></button>
      }
    </dialog>`,
  styles: [`
    :host { display: block; }
    a { color: inherit; text-decoration: none; }
    .grid { display: grid; grid-template-columns: 330px minmax(0, 1fr); gap: 28px; }
    .stage { position: relative; height: min(640px, calc(100dvh - 236px)); min-height: 360px; }
    .stage.alone { height: auto; min-height: 0; }
    .say { position: absolute; left: 0; top: 0; width: 262px; z-index: 3; padding: 18px 19px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border);
           border-radius: 24px 24px 6px 24px; box-shadow: var(--shadow-2); }
    .alone .say { position: static; width: 100%; }
    .say p { margin: 0; font: 600 17px/1.38 var(--font-sans); display: -webkit-box; -webkit-line-clamp: 6; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
    .bs { display: flex; flex-direction: column; gap: 8px; margin-top: 14px; } .bs > * { width: 100%; min-height: 44px; justify-content: center; }
    .seat { position: absolute; right: 0; bottom: 0; width: 86%; height: 66%; pointer-events: none; }
    .rest { min-width: 0; padding-top: 6px; }
    .wait { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 46px; padding: 8px 14px; margin-bottom: 16px; border-radius: 16px; border: 1px solid var(--border); background: var(--accent-soft); color: var(--text); font: 500 14.5px var(--font-sans); text-align: left; cursor: pointer; }
    .wait span { flex: 1; } .wait hx-icon { color: var(--accent); }

    .cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); grid-auto-rows: 150px; grid-auto-flow: dense; gap: 14px; }
    .c { position: relative; display: flex; flex-direction: column; min-width: 0; padding: 16px 17px; border-radius: 24px; background: var(--surface); border: 1px solid var(--border); box-shadow: var(--shadow-1);
         transition: transform var(--dur) var(--ease), box-shadow var(--dur) var(--ease); user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; touch-action: manipulation; }
    .c:hover { box-shadow: var(--shadow-2); } .c:active { transform: scale(.975); } .c:focus-visible, .small > :focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; }
    .c.off, .small .off { opacity: .55; }
    .c[data-size=tall] { grid-row: span 3; padding: 0; } .c[data-size=wide] { grid-column: span 2; }
    .c > img { width: 100%; height: 100%; object-fit: cover; border-radius: 23px; min-height: 0; }
    .cv { position: absolute; inset: auto 0 0; padding: 46px 17px 15px; border-radius: 0 0 23px 23px; background: linear-gradient(transparent, rgba(8, 14, 22, .78)); color: #fff; display: flex; flex-direction: column; gap: 2px; }
    .cv b { font: 650 17px var(--font-sans); } .cv small { font-size: 13.5px; opacity: .92; }
    .tt { position: relative; display: flex; align-items: center; gap: 10px; font: 600 15.5px/1.2 var(--font-sans); min-width: 0; } .tt > span:last-child { min-width: 0; overflow-wrap: break-word; hyphens: auto; } .edit .tt { padding-right: 24px; }
    .ic { position: relative; display: grid; place-items: center; width: 36px; height: 36px; flex: none; border-radius: 12px; color: var(--h, var(--accent)); background: color-mix(in srgb, var(--h, var(--accent)) 15%, transparent); }
    .ic.did { color: #fff; background: #22a06b; }
    .vv, .rows { position: relative; margin-top: auto; display: flex; align-items: flex-end; justify-content: space-between; gap: 10px; min-width: 0; }
    .wd { display: flex; flex-direction: column; min-width: 0; } .c b { font-weight: 700; } .vv b { font-size: 26px; line-height: 1.1; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
    .vv small, .rows small { color: var(--text-2); font-size: 13.5px; line-height: 1.25; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .rows { justify-content: flex-start; gap: 18px; align-items: flex-start; } .rows > span { flex: 1; min-width: 0; display: flex; flex-direction: column; } .rows b { font-size: 18px; font-variant-numeric: tabular-nums; }
    .ring { width: 48px; height: 48px; flex: none; transform: rotate(-90deg); } .ring circle { fill: none; stroke: var(--surface-3); stroke-width: 6; } .ring .on { stroke: var(--h); stroke-linecap: round; transition: stroke-dasharray .5s var(--ease); }
    .dots { display: flex; gap: 6px; padding-bottom: 6px; flex-wrap: wrap; justify-content: flex-end; } .dots i { width: 13px; height: 13px; border-radius: 50%; background: var(--surface-3); } .dots i.on { background: #22a06b; }
    .fill { position: absolute; inset: 0; border-radius: 23px; transition: background-size .5s var(--ease);
      background: linear-gradient(color-mix(in srgb, var(--h) 20%, transparent) 0 0) bottom / 100% 0 no-repeat; }
    .ok { position: absolute; right: 12px; top: 12px; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; background: #22a06b; color: #fff; }
    .edit .c { touch-action: none; cursor: grab; border-style: dashed; border-color: var(--accent); } .c.held { transform: scale(1.04); box-shadow: var(--shadow-3); z-index: 4; cursor: grabbing; }
    .edit .ok { display: none; }
    .x { position: absolute; right: 8px; top: 8px; width: 34px; height: 34px; min-height: 0; padding: 0; border-radius: 50%; display: grid; place-items: center; border: 0; background: var(--text); color: var(--bg); cursor: pointer; z-index: 3; }
    .tip { margin: 12px 2px 0; color: var(--text-2); font-size: 14px; }

    .small { display: grid; grid-template-columns: repeat(auto-fill, minmax(88px, 1fr)); gap: 14px 8px; padding: 22px 0 26px; }
    .small > * { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 4px 2px; border: 0; background: none; border-radius: 14px; font: 500 12.5px/1.2 var(--font-sans); color: var(--text-2); text-align: center; cursor: pointer; -webkit-touch-callout: none; user-select: none; min-width: 0; overflow-wrap: anywhere; }
    .small .ic { width: 46px; height: 46px; border-radius: 16px; } .small .ic.g { color: var(--text-2); background: var(--surface-3); } .small .on .ic.g { color: var(--accent-contrast); background: var(--accent); }
    .small em { position: absolute; right: -5px; top: -5px; width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; background: var(--accent); color: var(--accent-contrast); }

    .sheet { margin: auto; width: min(380px, calc(100vw - 24px)); padding: 10px; border: 1px solid var(--border); border-radius: 24px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); color: var(--text); box-shadow: var(--shadow-3); }
    .sheet::backdrop { background: var(--overlay); }
    .sheet h2 { margin: 8px 12px 8px; font: 650 16px var(--font-sans); } .sheet hr { border: 0; border-top: 1px solid var(--border); margin: 6px 12px; }
    .sheet :is(a, button) { display: flex; align-items: center; gap: 14px; width: 100%; min-height: 50px; padding: 8px 14px; border: 0; border-radius: 14px; background: none; color: var(--text); font: 500 15.5px var(--font-sans); text-align: left; cursor: pointer; }
    .sheet :is(a, button):hover { background: var(--surface-2); } .sheet button > span, .sheet a > span { flex: 1; } .sheet small { display: block; color: var(--text-3); font-size: 13px; } .sheet hx-icon { color: var(--text-3); } .sheet .yes { color: #22a06b; }

    /* She stands under her own words, as tall as the room that is left: never on a button. */
    @media (min-width: 861px) { .stage:not(.alone) { display: flex; flex-direction: column; } .stage:not(.alone) .say { position: relative; flex: none; } .seat { position: relative; align-self: flex-end; flex: 1 1 0; height: 0; margin-top: 26px; } }
    @media (max-width: 1180px) and (min-width: 861px) { .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); } .grid { grid-template-columns: 290px minmax(0, 1fr); gap: 22px; } .say { width: 236px; } }
    @media (max-width: 860px) {
      .grid { display: block; }
      .stage { height: 262px; min-height: 0; } .stage.alone { margin-bottom: 14px; }
      .say { width: calc(100% - 128px); max-width: 330px; padding: 13px 15px; } .say p { font-size: 15.5px; -webkit-line-clamp: 5; } .bs { margin-top: 10px; }
      .seat { width: 150px; height: 236px; right: -8px; }
      .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: 108px; gap: 11px; } .c[data-size=tall] { grid-row: span 2; }
      .c { padding: 12px 13px; } .c[data-size=tall] { padding: 0; } .tt { font-size: 14.5px; letter-spacing: -.01em; gap: 7px; } .ic { width: 30px; height: 30px; border-radius: 11px; } .vv b { font-size: 21px; } .rows b { font-size: 16px; } .vv small, .rows small { font-size: 13px; }
      .ring { width: 40px; height: 40px; } .small { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px 4px; padding: 18px 0 20px; }
      .sheet { margin: auto auto 0; width: 100%; max-width: 560px; border-radius: 26px 26px 0 0; padding-bottom: calc(14px + env(safe-area-inset-bottom, 0px)); }
    }
    @media (min-width: 600px) and (max-width: 860px) { .cards { grid-template-columns: repeat(3, minmax(0, 1fr)); grid-auto-rows: 128px; } .c[data-size=tall] { grid-row: span 3; } .small { grid-template-columns: repeat(8, minmax(0, 1fr)); } .say { max-width: 400px; } .stage { height: 290px; } .seat { right: 40px; height: 270px; } }
    @media (prefers-reduced-motion: reduce) { .c, .fill, .ring .on { transition: none; } }
  `],
})
export class HomeViewComponent {
  /** On screen now: only then the assistant takes her seat here. */
  readonly active = input(true);
  readonly waiting = input(0);
  /** «What do I do today?» */
  readonly day = output<void>();

  readonly look = inject(AppearanceService);
  readonly tiles = inject(TilesService);
  readonly quick = inject(QuickActionsService);
  private today = inject(TodayService);
  private plugins = inject(PluginsService);
  private nav = inject(NavService);
  private router = inject(Router);
  private sheet = viewChild.required<ElementRef<HTMLDialogElement>>('sheet');

  readonly arranging = signal(false);
  readonly held = signal('');
  readonly chosen = signal<Card | Small | null>(null);
  /** Pictures that did not arrive (no network): their card is a plain one. */
  readonly broken = signal<string[]>([]);
  readonly says = computed(() => this.today.view()?.headline.text || tr('{0} is here. What do you need?', assistantName()));
  /** What can be done next with one tap: the first open step a module put on the path. */
  readonly step = computed(() => this.today.view()?.timeline.find(i => i.kind === 'step' && (i.state === 'next' || i.state === 'later')) ?? null);

  readonly cards = computed<Card[]>(() => this.tiles.favourites().map(id => {
    if (id === DAY_CARD) return this.dayCard();
    const p = this.tiles.page(id)!, tile = this.tiles.tiles()[id] ?? null;
    const url = tile?.photo ? (this.plugins.host(p.module) as { image(path: string): string }).image(tile.photo) : '';
    const photo = this.broken().includes(url) ? '' : url;
    return { id, module: p.module, label: p.label, icon: p.icon || 'grid', color: this.color(p.module), link: this.plugins.link(p.module, p.local_id), online: p.online !== false,
             tile, photo, size: photo ? 'tall' : tile?.rows?.length ? 'wide' : '' } as Card;
  }));
  private dayCard(): Card {
    // What comes next, in the order of the path; the next thing with an hour is always among them, whatever can be done before it.
    const open = (this.today.view()?.timeline ?? []).filter(i => i.state === 'next' || i.state === 'later');
    const shown = open.slice(0, 3), hour = open.find(i => i.at && !i.all_day);
    if (hour && !shown.includes(hour)) shown[2] = hour;
    const rows = shown.map(i => ({ value: i.at && !i.all_day ? clock(i.at) : i.kind === 'step' ? (i === open[0] ? tr('Now') : tr(PARTS[i.slot ?? ''] ?? 'Today')) : tr('Today'), text: i.title }));
    return { id: DAY_CARD, module: 'athena', label: tr('My day'), icon: 'sun', color: 'var(--accent)', link: '/today', query: { view: 'day' }, online: true, photo: '', size: 'wide',
             tile: { value: '', text: rows.length ? '' : tr('Nothing with a time today.'), done: false, keep: true, updated_at: '', rows } };
  }
  readonly small = computed<Small[]>(() => {
    const has = new Set(this.tiles.favourites()), by = this.nav.byPlace();
    const out: Small[] = [...by.space, ...by.agenda].filter(l => !has.has(l.id)).map(l => ({ id: l.id, module: this.tiles.page(l.id)?.module ?? '', label: l.label, icon: l.icon, color: l.color, link: l.link, online: l.online }));
    if (!has.has(DAY_CARD) && this.arranging()) out.unshift(this.dayCard());
    return out;
  });
  readonly actions = computed(() => { const m = this.chosen()?.module; return m ? this.quick.sorted().filter(q => q.action.module === m).slice(0, 5) : []; });

  private color(module: string): string { return toneOf(this.plugins.modules().get(module)?.color ?? ''); }
  pct(f: { at: number; of: number }): number { return Math.round(Math.min(1, f.at / f.of) * 100); }
  dots(f: { at: number; of: number }): boolean[] { return Array.from({ length: f.of }, (_, i) => i < f.at); }
  stepLink(s: TodayItem): string { return this.plugins.link(s.module, s.page); }

  // ── quick actions: long press on touch, right button with the mouse
  menu(e: Event, c: Card | Small): void {
    e.preventDefault();
    if (this.arranging()) return;
    this.chosen.set(c);
    void this.quick.reload(true);
    this.sheet().nativeElement.showModal();
  }
  async run(q: QuickChipView): Promise<void> {
    this.sheet().nativeElement.close();
    if (await this.quick.run(q)) { void this.tiles.load(true); void this.today.load(); }
  }

  // ── «Arrange»: drag, arrows on the keyboard, in and out of the favourites
  take(e: PointerEvent, id: string): void {
    if (!this.arranging()) return;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    this.held.set(id);
  }
  drag(e: PointerEvent): void {
    const id = this.held();
    if (!id) return;
    const over = document.elementsFromPoint(e.clientX, e.clientY).map(x => x.closest<HTMLElement>('.c')?.dataset['id']).find(x => x && x !== id);
    if (over) this.move(id, this.tiles.favourites().indexOf(over));
  }
  drop(): void { this.held.set(''); }
  nudge(e: KeyboardEvent, id: string): void {
    const by = ({ ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 } as Record<string, number>)[e.key];
    if (!this.arranging() || !by) return;
    e.preventDefault();
    this.move(id, this.tiles.favourites().indexOf(id) + by);
  }
  private move(id: string, to: number): void {
    const list = this.tiles.favourites().filter(x => x !== id);
    list.splice(Math.max(0, Math.min(list.length, to)), 0, id);
    this.tiles.save(list);
  }
  add(e: Event, id: string): void { e.preventDefault(); this.tiles.save([...this.tiles.favourites().filter(x => x !== id), id]); }
  remove(e: Event, id: string): void { e.preventDefault(); e.stopPropagation(); this.tiles.save(this.tiles.favourites().filter(x => x !== id)); }
}
