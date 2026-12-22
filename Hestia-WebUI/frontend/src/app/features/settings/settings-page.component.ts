import { ChangeDetectionStrategy, Component, ElementRef, HostListener, OnDestroy, OnInit, computed, effect, inject, signal, viewChild } from '@angular/core';
import { ActivatedRoute, ParamMap, Router, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { IconComponent, ResizeHandleComponent, ToggleComponent, savedWidth } from '../../ui';
import { CentralSettingsStore, moduleLabel } from './central-settings.store';
import { PERSONAL_SECTIONS, PersonalSettingsComponent, personalHits } from './personal-settings.component';
import { SystemSettingsComponent } from './system-settings.component';
import { PluginsService } from '../plugins/plugins.service';
import { PluginSettingsComponent } from '../plugins/plugin-settings.component';
import { TransferSettingsComponent } from './transfer-settings.component';
import { markHits } from './search-highlight';
import { tr, TrPipe } from '../../core/i18n';
import { activityOf, activityOrder } from './activities';

/**
 * Settings, like VS Code (2026-12-14, Marko's choice: the shell menu stays, the page menu is a list of chapters, easy
 * to search and filter): one search box and two filters over every setting; on the left the
 * chapters (Personal, Data, Your spaces, System, a module each); on the right one list that scrolls through all the
 * chapters, the one in view lit on the left. A search keeps only the matches, and the chapters that have some.
 * Deep links scroll to their place: /settings?module=oracle · ?section=assistant · ?tab=transfer · ?key=<central
 * setting> · ?section=messages&row=notice_mode (the last two also highlight the row; the target of every
 * <hx-setting-link>, the palette and the modules' host.openSetting). Phone: no chapter column, a «Go to» menu.
 */

/** Central settings that Personal edits with its own row. */
const KEY_ROWS: Record<string, string> = { 'oracle.chat.tone': 'tone', 'oracle.chat.instructions': 'instructions' };

interface Chapter { id: string; label: string; icon?: string; hits?: number; }
interface Part { id: string; label: string; chapters: Chapter[]; }

@Component({
  selector: 'app-settings-page',
  imports: [TrPipe, RouterLink, IconComponent, ResizeHandleComponent, ToggleComponent, PersonalSettingsComponent, SystemSettingsComponent,
            PluginSettingsComponent, TransferSettingsComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header class="top">
      <h1>{{ store.technical() ? ("Technical settings" | tr) : ("Settings" | tr) }}</h1>
      <label class="search">
        <hx-icon name="search" [size]="16" />
        <input #q class="hx-input" type="search" [placeholder]="'Search the settings' | tr" [title]="'Search in all the settings (Ctrl+F)' | tr" [value]="store.query()"
               (input)="search($any($event.target).value)" (keydown.escape)="search('')" [attr.aria-label]="'Search settings' | tr" />
        @if (store.query()) { <span class="count">{{ totalHits() === 1 ? ('1 result' | tr) : ('{0} results' | tr: totalHits()) }}</span> }
      </label>
      <div class="filters">
        <hx-toggle [label]="'Only changed' | tr" [checked]="store.onlyModified()" (changed)="store.onlyModified.set($event)" />
        @if (!store.technical()) { <hx-toggle [label]="advancedLabel()" [checked]="store.showAdvanced()" (changed)="store.showAdvanced.set($event)" /> }
      </div>
    </header>

    <div class="layout">
      <nav class="toc" [style.width.px]="width()" [attr.aria-label]="'Chapters' | tr">
        @for (p of parts(); track p.id) {
          <div class="head">{{ p.label }}</div>
          @for (c of p.chapters; track c.id) {
            <button class="item" [class.on]="active() === c.id" [attr.aria-current]="active() === c.id ? 'true' : null" (click)="go(c.id)">
              @if (c.icon) { <hx-icon [name]="c.icon" [size]="15" /> }
              <span class="hx-grow">{{ c.label }}</span>
              @if (searching()) { <span class="n">{{ c.hits }}</span> }
            </button>
          }
        }
      </nav>
      <hx-resize [(width)]="width" [inline]="true" [min]="180" [max]="420" [def]="240" key="settings-side" />

      <main class="main" #main (scroll)="spy()">
        <label class="jump">
          <span>{{ "Go to" | tr }}</span>
          <select class="hx-select" [value]="active()" (change)="go($any($event.target).value)" [attr.aria-label]="'Go to' | tr">
            @for (p of parts(); track p.id) {
              <optgroup [label]="p.label">
                @for (c of p.chapters; track c.id) { <option [value]="c.id" [selected]="active() === c.id">{{ c.label }}{{ searching() ? ' (' + c.hits + ')' : '' }}</option> }
              </optgroup>
            }
          </select>
        </label>

        @if (store.technical()) {
          <p class="technote">{{ "Knobs for whoever develops or debugs {assistant}: timeouts, caches, internal limits, log level. Change them only if you know why; the assistant can still propose them." | tr }}
            <a routerLink="/settings">{{ "Back to the settings" | tr }}</a></p>
        }
        @if (!store.technical() && (pTotal() || !searching())) {
          @if (!store.onlyModified()) {
            <h2 class="part" data-part="personal">{{ "Personal" | tr }}</h2>
            <app-personal-settings [all]="true" [query]="store.query()" />
          }
          @if (!searching() && !store.onlyModified()) {
            <div class="group" data-ch="p:plugin">
              <div class="gh"><h4><hx-icon name="puzzle" [size]="15" /> {{ "Modules and Home" | tr }}</h4></div>
              <app-plugin-settings />
            </div>
            <h2 class="part">{{ "Data" | tr }}</h2>
            <div data-ch="transfer"><app-transfer-settings /></div>
          }
        }
        <app-system-settings [parts]="systemParts()" />
        @if (searching() && !totalHits()) {
          <p class="none">{{ "No setting matches «{0}»." | tr: store.query() }}</p>
        }
        @if (!store.technical() && !searching() && store.technicalCount()) {
          <a class="techlink" routerLink="/settings" [queryParams]="{ level: 'technical' }">
            <hx-icon name="wrench" [size]="15" /> {{ "Technical settings ({0})" | tr: store.technicalCount() }}</a>
        }
      </main>
    </div>`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .top { display: flex; align-items: center; gap: 12px 18px; padding: 16px 24px 14px 24px; border-bottom: 1px solid var(--border); flex-shrink: 0; flex-wrap: wrap; }
    @media (max-width: 860px) { .top { padding-left: 56px; } }
    h1 { font-weight: 600; font-size: 22px; color: var(--text); }
    .search { position: relative; flex: 1; min-width: 200px; max-width: 640px; display: block; }
    .search hx-icon { position: absolute; left: 11px; top: 50%; transform: translateY(-50%); color: var(--text-3); }
    .search .hx-input { padding-left: 34px; padding-right: 96px; height: 38px; }
    .count { position: absolute; right: 12px; top: 50%; transform: translateY(-50%); font-size: 12px; color: var(--text-3); }
    .filters { display: flex; gap: 16px; flex-wrap: wrap; }
    .layout { flex: 1; display: flex; min-height: 0; }
    .toc { flex-shrink: 0; border-right: 1px solid var(--border); padding: 12px 10px; overflow-y: auto;
           display: flex; flex-direction: column; gap: 1px; }
    .head { font-size: 11.5px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: var(--text-3); padding: 12px 10px 6px; }
    .head:first-child { padding-top: 2px; }
    .item { display: flex; align-items: center; gap: 9px; padding: 6px 10px; border-radius: var(--radius-md); font-size: 13.5px;
            color: var(--text-2); text-align: left; }
    .item:hover { background: var(--surface-2); color: var(--text); }
    .item.on { background: var(--accent-soft); color: var(--accent); font-weight: 500; }
    .n { font-size: 11.5px; color: var(--text-3); font-variant-numeric: tabular-nums; }
    .main { flex: 1; min-width: 0; overflow-y: auto; padding: 8px 24px 60vh; display: flex; flex-direction: column; gap: 14px; }
    .part { font-size: 13px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: var(--text-3); margin: 18px 0 -6px; }
    .group { border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 6px 14px 12px; background: var(--surface); }
    .gh { padding: 8px 0 6px; }
    .gh h4 { font-size: 14px; font-weight: 600; display: flex; align-items: center; gap: 7px; }
    .technote { font-size: 13px; color: var(--text-2); margin: 14px 0 4px; line-height: 1.5; }
    .technote a, .techlink { color: var(--accent); text-decoration: none; }
    .techlink { display: inline-flex; align-items: center; gap: 6px; margin: 28px 0 0; font-size: 13.5px; }
    .technote a:hover, .techlink:hover { text-decoration: underline; }
    .none { color: var(--text-3); font-size: 13.5px; padding: 20px 0; }
    .jump { display: none; }
    @media (max-width: 760px) {
      .toc, hx-resize { display: none; }
      .top { gap: 10px; }
      .search { flex-basis: 100%; }
      .main { padding: 0 14px 60vh; }
      .jump { display: flex; align-items: center; gap: 8px; position: sticky; top: 0; z-index: 5; margin: 0 -14px; padding: 8px 14px;
              background: var(--bg); border-bottom: 1px solid var(--border);
              font-size: 13px; color: var(--text-2); }
      .jump select { flex: 1; min-width: 0; }
    }
  `],
})
export class SettingsPageComponent implements OnInit, OnDestroy {
  readonly store = inject(CentralSettingsStore);
  private plugins = inject(PluginsService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private searchBox = viewChild<ElementRef<HTMLInputElement>>('q');
  private mainEl = viewChild<ElementRef<HTMLElement>>('main');

  /** The chapter in view (lit on the left): 'p:<section>' · 'transfer' · module id. */
  readonly active = signal('p:you');
  readonly searching = computed(() => !!this.store.query().trim());
  readonly pHits = computed(() => {
    const hits = personalHits(this.store.query(), this.store.query().trim() ? this.store.personalCentral() : []);
    const extra = this.store.personalExtra().length;
    if (extra) hits.set('assistant', (hits.get('assistant') ?? 0) + extra);
    return hits;
  });
  readonly pTotal = computed(() => this.store.onlyModified() ? 0 : [...this.pHits().values()].reduce((a, b) => a + b, 0));
  readonly totalHits = computed(() => (this.store.technical() ? 0 : this.pTotal()) + this.store.visible().length);
  /** «Advanced» alone; while searching it says how many matches it would add (a bare total helped nobody). */
  readonly advancedLabel = computed(() => this.searching() && this.store.hiddenAdvanced()
    ? tr('Advanced ({0})', this.store.hiddenAdvanced()) : tr('Advanced'));

  /** Modules with settings or a settings panel, split as the rail splits them: your spaces, then the system. */
  private readonly moduleIds = computed(() => {
    // Modules with settings of the system (the owner's own data of Themis lives in Personal, not in a chapter).
    const ids = new Set(this.store.systemItems().map(i => i.module));
    for (const p of this.plugins.settingsPanels()) ids.add(p.module);
    return [...ids].sort((a, b) => moduleLabel(a).localeCompare(moduleLabel(b)));
  });
  private isCore(id: string) { return (this.plugins.modules().get(id)?.kind ?? 'core') === 'core'; }
  readonly systemParts = computed(() => [
    { label: tr('Your spaces'), modules: this.moduleIds().filter(m => !this.isCore(m)) },
    { label: tr('System'), modules: this.moduleIds().filter(m => this.isCore(m)), byActivity: true },
  ]);

  /** The chapter list; while searching only the chapters with matches, with their number. */
  readonly parts = computed<Part[]>(() => {
    const q = this.searching(), only = this.store.onlyModified();
    const hits = this.store.hitsByModule();
    const changed = new Map<string, number>();
    if (only && !q) for (const i of this.store.visible()) changed.set(i.module, (changed.get(i.module) ?? 0) + 1);
    const personal: Chapter[] = only || this.store.technical() ? [] : PERSONAL_SECTIONS
      .map(s => ({ id: 'p:' + s.id, label: s.label, icon: s.icon, hits: this.pHits().get(s.id) ?? 0 }))
      .filter(c => !q || c.hits);
    const mods = (ids: string[]): Chapter[] => ids.map(id => ({ id, label: moduleLabel(id), hits: hits.get(id) ?? 0 }))
      .filter(c => q ? c.hits : !only || changed.has(c.id));
    // System: one chapter per activity (brain, voice, notifications…), its count = the sum of its modules.
    const acts = (chs: Chapter[]): Chapter[] => {
      const out = new Map<string, Chapter>();
      for (const c of [...chs].sort((a, b) => activityOrder(a.id) - activityOrder(b.id))) {
        const a = activityOf(c.id), cur = out.get(a.id);
        if (cur) cur.hits = (cur.hits ?? 0) + (c.hits ?? 0);
        else out.set(a.id, { id: 'a:' + a.id, label: a.label, icon: a.icon, hits: c.hits ?? 0 });
      }
      return [...out.values()];
    };
    const out: Part[] = [
      { id: 'personal', label: tr('Personal'), chapters: personal },
      { id: 'data', label: tr('Data'), chapters: q || only || this.store.technical() ? [] : [{ id: 'transfer', label: tr('Export and import'), icon: 'download' }] },
      ...this.systemParts().map((p, i) => ({ id: 'sys' + i, label: p.label,
        chapters: p.byActivity ? acts(mods(p.modules)) : mods(p.modules) })),
    ];
    return out.filter(p => p.chapters.length);
  });

  private sub?: Subscription;
  private host = inject(ElementRef<HTMLElement>);

  private hitsObserver?: MutationObserver;
  private hitsFrame = 0;

  constructor() {
    // Found words are highlighted in the list while searching (also after the list re-renders).
    effect(() => {
      const el = this.mainEl()?.nativeElement;
      this.store.query();
      if (el && !this.hitsObserver) {
        this.hitsObserver = new MutationObserver(() => this.markHits());
        this.hitsObserver.observe(el, { childList: true, subtree: true, characterData: true });
      }
      this.markHits();
    });
  }

  private markHits() {
    cancelAnimationFrame(this.hitsFrame);
    this.hitsFrame = requestAnimationFrame(() => markHits(this.mainEl()?.nativeElement, this.store.query()));
  }

  ngOnInit() {
    void this.store.init();
    this.sub = this.route.queryParamMap.subscribe(p => void this.follow(p));
  }
  ngOnDestroy() {
    this.sub?.unsubscribe(); this.store.stopPolling();
    this.hitsObserver?.disconnect(); cancelAnimationFrame(this.hitsFrame); markHits(null, '');
  }

  search(q: string) {
    this.store.search(q);
    this.mainEl()?.nativeElement.scrollTo({ top: 0 });
    queueMicrotask(() => this.spy());
  }

  /** The address says where to scroll (also while the page is open: a shortcut from the palette lands here). */
  private async follow(p: ParamMap) {
    const key = p.get('key'), module = p.get('module'), section = p.get('section'), row = p.get('row');
    if (!key) this.store.technical.set(p.get('level') === 'technical');
    if (key) { await this.goToKey(key); return; }   // the owner's data lands in Personal, the rest in its module
    const target = module ? module : p.get('tab') === 'transfer' ? 'transfer'
      : section && PERSONAL_SECTIONS.some(s => s.id === section) ? 'p:' + section : '';
    if (row) {
      this.flash(`[data-row="${row}"]`);
      void this.router.navigate([], { queryParams: { row: null }, queryParamsHandling: 'merge', replaceUrl: true });
    } else if (target) {
      void this.land(target);
    }
  }

  /** From an address: the chapters above are still arriving and push the target away, so it is kept in place until the
   *  page stops growing or the owner scrolls. */
  private async land(id: string) {
    const until = Date.now() + 5000;
    let mine = true, height = -1;
    const stop = () => { mine = false; };
    const events = ['wheel', 'touchstart', 'keydown', 'mousedown'];
    events.forEach(e => this.host.nativeElement.addEventListener(e, stop, { passive: true, once: true }));
    while (mine && Date.now() < until) {
      const now = this.mainEl()?.nativeElement.scrollHeight ?? 0;
      if (now !== height) { height = now; this.go(id); }
      await new Promise(done => setTimeout(done, 250));
    }
    events.forEach(e => this.host.nativeElement.removeEventListener(e, stop));
  }

  /** One central setting: filters out of the way, scrolled to and highlighted. */
  private async goToKey(key: string) {
    await this.store.init();
    if (!this.store.items().length) await this.store.loadItems();
    const item = this.store.items().find(i => i.key === key);
    if (item) this.store.reveal(item);
    void this.router.navigate([], { queryParams: { key: null, level: item?.technical ? 'technical' : null },
      queryParamsHandling: 'merge', replaceUrl: true });
    if (item) this.flash(KEY_ROWS[key] ? `[data-row="${KEY_ROWS[key]}"]` : `[data-setting="${key}"]`);
  }

  private find(selector: string) { return this.host.nativeElement.querySelector(selector) as HTMLElement | null; }

  /** Scrolls to an element of the content once it is drawn and marks it for a moment. */
  private flash(selector: string, tries = 30) {
    const el = this.find(selector);
    if (!el) { if (tries > 0) setTimeout(() => this.flash(selector, tries - 1), 100); return; }
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    el.classList.add('hx-flash');
    setTimeout(() => el.classList.remove('hx-flash'), 3600);
  }

  /** A chapter from the list: its top at the top of the content (retries while the page is still drawing). */
  go(id: string, tries = 0) {
    const main = this.mainEl()?.nativeElement;
    // A module of the system part has no chapter of its own: `?module=oracle` lands on its section, its activity lit.
    const el = this.find(`[data-ch="${CSS.escape(id)}"]`) ?? this.find(`[data-mod="${CSS.escape(id)}"]`);
    if (!main || !el) { if (tries > 0) setTimeout(() => this.go(id, tries - 1), 100); return; }
    this.active.set(el.dataset['ch'] ?? el.dataset['act'] ?? id);
    this.locked = Date.now() + 700;        // the smooth scroll passes other chapters: keep this one lit
    const top = el.getBoundingClientRect().top - main.getBoundingClientRect().top + main.scrollTop - (this.phone() ? 56 : 8);
    main.scrollTo({ top, behavior: 'smooth' });
  }

  /** Scroll spy: the last chapter whose top has passed the top of the content is the one in view. */
  private locked = 0;
  private frame = 0;
  spy() {
    if (this.frame || Date.now() < this.locked) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      const main = this.mainEl()?.nativeElement;
      if (!main) return;
      const limit = main.getBoundingClientRect().top + (this.phone() ? 72 : 40);
      let cur = '';
      for (const el of Array.from(main.querySelectorAll<HTMLElement>('[data-ch]'))) {
        if (el.getBoundingClientRect().top <= limit) cur = el.dataset['ch'] ?? cur; else break;
      }
      cur ||= this.parts()[0]?.chapters[0]?.id ?? '';
      if (cur && cur !== this.active()) this.active.set(cur);
    });
  }
  private phone() { return matchMedia('(max-width: 760px)').matches; }

  /** Ctrl/⌘+F focuses the settings search (like VS Code). */
  @HostListener('document:keydown', ['$event'])
  onKey(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
      e.preventDefault();
      this.searchBox()?.nativeElement.focus();
      this.searchBox()?.nativeElement.select();
    }
  }

  /** Chapter column width (<hx-resize>), kept per browser. */
  readonly width = signal(savedWidth('settings-side', 240));
}
