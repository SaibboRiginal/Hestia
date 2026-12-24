import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, afterNextRender, computed, effect, inject, signal, untracked, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { IconComponent } from '../../ui';
import { AppearanceService } from '../../services/appearance.service';
import { AssistantService } from '../../services/assistant.service';
import { MascotService } from '../../services/mascot.service';
import { NotificationsService } from '../../services/notifications.service';
import { TilesService } from '../../services/tiles.service';
import { TodayService } from '../../services/today.service';
import { PluginsService } from '../plugins/plugins.service';
import { DayViewComponent } from './day-view.component';
import { GarlandComponent } from './decor.component';
import { HomeViewComponent } from './home-view.component';
import { ConnectionService } from '../../services/connection.service';
import { WriteBoxComponent } from './write-box.component';
import { locale, tr, TrPipe } from '../../core/i18n';

type View = 'home' | 'day';

/**
 * The first page of the site and of the app (docs/work/2026-12-24-day-in-one-tap): the home and «My day» side by side, both
 * always there. A sideways swipe or one of the two buttons on top goes from one to the other at once; `?view=day` opens the
 * second. The page with the widgets is its own (`/home`).
 */
@Component({
  selector: 'app-today-page',
  imports: [TrPipe, RouterLink, IconComponent, HomeViewComponent, DayViewComponent, GarlandComponent, WriteBoxComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (garland()) { <hx-garland [kind]="garland()" /> }
    <header>
      <div class="hi"><h1>{{ view() === 'day' ? ('My day' | tr) : greeting() }}</h1><span class="date">{{ date() }}</span></div>
      <div class="seg" role="tablist" data-perch="off">
        <button type="button" role="tab" [attr.aria-selected]="view() === 'home'" [class.on]="view() === 'home'" (click)="go('home')"><hx-icon name="home" [size]="18" />{{ "alt::Home" | tr }}</button>
        <button type="button" role="tab" [attr.aria-selected]="view() === 'day'" [class.on]="view() === 'day'" (click)="go('day')"><hx-icon name="sun" [size]="18" />{{ "view::Day" | tr }}</button>
      </div>
      <a class="st" routerLink="/connection" [attr.data-state]="link().state" [title]="link().label"><i></i><span>{{ link().label }}</span></a>
    </header>
    <div class="pager" #pager (scroll)="slid()">
      <div class="pane" [attr.inert]="view() === 'home' ? null : ''"><div class="wrap"><hx-home-view [active]="view() === 'home'" [waiting]="waiting()" (day)="go('day')" /></div></div>
      <div class="pane" [attr.inert]="view() === 'day' ? null : ''"><div class="wrap"><hx-day-view [active]="view() === 'day'" /></div></div>
    </div>
    <footer><hx-write-box [hint]="view() === 'day' ? ('Today I skip the gym…' | tr) : ('Write to {assistant}…' | tr)" /></footer>`,
  styles: [`
    :host { position: relative; display: flex; flex-direction: column; flex: 1; min-height: 0; min-width: 0; }
    header { position: relative; z-index: 1; display: flex; align-items: center; gap: 18px; width: 100%; max-width: 1296px; margin: 0 auto; padding: 26px 28px 14px; }
    .hi { flex: 1; min-width: 0; padding-left: var(--head-inset, 0px); }
    h1 { margin: 0; font: 700 clamp(24px, 2.4vw, 32px)/1.15 var(--font-display, var(--font-sans)); letter-spacing: -.02em; overflow-wrap: anywhere; }
    .date { display: block; margin-top: 3px; color: var(--text-3); font-size: 14px; } .date::first-letter { text-transform: uppercase; }
    .seg { display: flex; gap: 3px; padding: 4px; border-radius: 999px; background: linear-gradient(var(--surface-2), var(--surface-2)), var(--bg); border: 1px solid var(--border); }
    .seg button { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 40px; padding: 0 18px; border: 0; border-radius: 999px; background: none; color: var(--text-2); font: 600 14.5px var(--font-sans); cursor: pointer; }
    .seg .on { background: var(--surface); color: var(--text); box-shadow: var(--shadow-1); } .seg .on hx-icon { color: var(--accent); }
    .st { display: flex; align-items: center; gap: 8px; min-height: 36px; padding: 0 14px; border-radius: 999px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border); color: var(--text-2); font-size: 13.5px; text-decoration: none; white-space: nowrap; }
    .st i { width: 9px; height: 9px; border-radius: 50%; background: #22a06b; } .st[data-state=away] i { background: #3b6fe0; } .st[data-state=offline] i { background: #d9971e; }
    .pager { flex: 1; min-height: 0; display: grid; grid-auto-flow: column; grid-auto-columns: 100%; grid-template-rows: minmax(0, 1fr); overflow: auto hidden; scroll-snap-type: x mandatory; scrollbar-width: none; overscroll-behavior-x: contain; }
    .pager::-webkit-scrollbar { display: none; }
    .pane { min-width: 0; overflow: hidden auto; overscroll-behavior-y: contain; scroll-snap-align: start; scroll-snap-stop: always; }
    .wrap { max-width: 1296px; margin: 0 auto; padding: 14px 28px 20px; }
    footer { width: 100%; max-width: 1296px; margin: 0 auto; padding: 6px 28px 12px; padding-right: calc(28px + var(--say-inset, 0px)); position: relative; z-index: 2; }
    @media (hover: hover) and (pointer: fine) { .pager { overflow-x: hidden; } }
    @media (max-width: 860px) {
      header { flex-wrap: wrap; gap: 8px 10px; padding: 8px 14px 6px; }
      .seg { order: -2; flex: 1 1 0; margin-left: var(--head-inset, 0px); } .seg button { flex: 1; padding: 0 8px; min-height: 38px; }
      .hi { flex: 1 1 100%; padding: 4px 0 0; } h1 { font-size: 25px; } .date { display: none; } .st { order: -1; padding: 0 11px; min-height: 32px; font-size: 13px; }
      .wrap { padding: 8px 14px 14px; } footer { padding: 4px 14px 8px; }
    }
  `],
})
export class TodayPageComponent {
  private today = inject(TodayService);
  private tiles = inject(TilesService);
  private notices = inject(NotificationsService);
  private look = inject(AppearanceService);
  private plugins = inject(PluginsService);
  private connection = inject(ConnectionService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private pager = viewChild.required<ElementRef<HTMLElement>>('pager');

  readonly view = signal<View>(this.route.snapshot.queryParamMap.get('view') === 'day' ? 'day' : 'home');
  private readonly tick = signal(Date.now());
  readonly date = computed(() => new Date(this.tick()).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }));
  readonly garland = computed(() => this.look.now()?.decor?.garland ?? '');
  readonly greeting = computed(() => {
    const h = new Date(this.tick()).getHours();
    return this.look.now()?.greeting || (h >= 5 && h < 13 ? tr('Good morning') : h >= 13 && h < 18 ? tr('Good afternoon') : tr('Good evening'));
  });
  readonly link = computed(() => this.connection.place() === 'off' ? { state: 'offline', label: tr('No network') }
    : this.connection.place() === 'home' ? { state: 'home', label: tr('At home') } : { state: 'away', label: tr('Away from home') });
  readonly waiting = computed(() => new Set(this.notices.items().filter(n => n.pending).map(n => [n.source, n.title, n.message].join('|'))).size);

  constructor() {
    afterNextRender(() => this.slide(false));
    const mascot = inject(MascotService);
    mascot.box.set(true);                                                // the box is at the bottom: no free strip under it
    inject(DestroyRef).onDestroy(() => mascot.box.set(false));
    this.route.queryParamMap.pipe(takeUntilDestroyed()).subscribe(p => {
      const to: View = p.get('view') === 'day' ? 'day' : 'home';
      if (to !== this.view()) { this.view.set(to); this.slide(true); }
    });
    this.notices.filter.set('pending');
    // The catalog arrives after the first paint: read once the module is known, and again when notices change.
    effect(() => { if (this.plugins.modules().has('athena')) untracked(() => this.reload()); });
    let last = -1;
    effect(() => {
      const n = this.notices.counts().pending;
      untracked(() => { if (last >= 0 && n !== last && n !== this.notices.items().filter(x => x.pending).length) void this.notices.refresh(); last = n; });
    });
    effect(() => { const { module } = this.plugins.changed(); if (module && module !== 'athena') untracked(() => void this.today.load()); });
    inject(AssistantService).changed$.pipe(takeUntilDestroyed()).subscribe(() => { void this.today.load(); void this.tiles.load(true); });
    const back = () => { if (!document.hidden) { this.tick.set(Date.now()); this.reload(); } };
    document.addEventListener('visibilitychange', back);
    // When something of the day passes, or the day changes, the day is read again.
    const passed = () => (this.today.view()?.timeline ?? []).filter(i => i.at && !i.all_day && new Date(i.at).getTime() < Date.now()).length + ':' + new Date().getHours();
    let before = passed();
    const timer = setInterval(() => { this.tick.set(Date.now()); const now = passed(); if (now !== before) { before = now; void this.today.load(); } }, 30_000);
    const fit = () => this.slide(false);
    window.addEventListener('resize', fit);
    inject(DestroyRef).onDestroy(() => { clearInterval(timer); document.removeEventListener('visibilitychange', back); window.removeEventListener('resize', fit); });
  }

  private reload(): void { void this.today.load(); void this.tiles.load(); void this.notices.refresh(); }

  /** One tap: the other page is already there. */
  go(to: View): void {
    if (to === this.view()) return;
    this.view.set(to);
    this.slide(true);
    this.address();
  }
  private moving = 0;
  private slide(smooth: boolean): void {
    const el = this.pager().nativeElement, still = document.documentElement.dataset['motion'] === 'none' || matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.moving = Date.now() + 700;
    el.scrollTo({ left: this.view() === 'day' ? el.clientWidth : 0, behavior: smooth && !still ? 'smooth' : 'instant' });
  }
  /** Swiped with a finger: the page follows, and so do the title and the address. */
  slid(): void {
    const el = this.pager().nativeElement, at = el.scrollLeft / (el.clientWidth || 1);
    if (Date.now() < this.moving) return;
    const to: View = at > .5 ? 'day' : 'home';
    if (to !== this.view()) { this.view.set(to); this.address(); }
  }
  private address(): void {
    const day = this.view() === 'day';
    void this.router.navigate([], { relativeTo: this.route, queryParams: { view: day ? 'day' : null }, queryParamsHandling: 'merge', replaceUrl: !day });
  }
}
