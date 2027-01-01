import { ChangeDetectionStrategy, Component, ElementRef, HostListener, OnDestroy, OnInit, computed, effect, inject, signal, viewChild } from '@angular/core';
import { ActivatedRoute, ParamMap, Router, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { ButtonComponent, EmptyStateComponent, IconComponent, SpinnerComponent } from '../../ui';
import { AppearanceService } from '../../services/appearance.service';
import { MascotService } from '../../services/mascot.service';
import { CentralSettingsStore, moduleLabel } from './central-settings.store';
import { Proposal } from './central-settings.api';
import { CHAPTERS, Chapter, chapter, chapterOfSection } from './chapters';
import { PersonalSettingsComponent, personalHits, personalSectionOf } from './personal-settings.component';
import { SettingRowComponent, showValue } from './setting-row.component';
import { SettingShellComponent } from './setting-shell.component';
import { SystemSettingsComponent } from './system-settings.component';
import { WishService } from './wish';
import { PluginsService } from '../plugins/plugins.service';
import { PluginSettingsComponent } from '../plugins/plugin-settings.component';
import { TransferSettingsComponent } from './transfer-settings.component';
import { ThemeService } from '../../core/theme/theme.service';
import { markHits } from './search-highlight';
import { tr, TrPipe } from '../../core/i18n';

/** Central settings that Personal edits with its own row. */
const KEY_ROWS: Record<string, string> = { 'oracle.chat.tone': 'tone', 'oracle.chat.instructions': 'instructions' };

/**
 * Settings (docs/work/2026-12-22-pages-redesign §3.6). The menu is the side bar (`chapters.ts`), there is no other one
 * here. First page: a card per chapter with the few rows people change, and the way to the rest; `?chapter=` = one
 * chapter, whole. On top a box: the owner says what he would like different, she shows old and new and waits for the
 * yes (`wish.ts`). A search, or «Only changed», lists the matches of every chapter, the words found marked.
 * Shortcuts land on their row, marked for a moment: ?key=<central setting> · ?module=oracle · ?section=messages(&row=…)
 * · ?tab=transfer · ?level=technical (every <hx-setting-link>, the palette and the modules' host.openSetting).
 */
@Component({
  selector: 'app-settings-page',
  imports: [TrPipe, RouterLink, ButtonComponent, EmptyStateComponent, IconComponent, SpinnerComponent, PersonalSettingsComponent, SettingRowComponent,
            SettingShellComponent, SystemSettingsComponent, PluginSettingsComponent, TransferSettingsComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="body" #main>
      <div class="wrap">
        <header class="hero">
          @if (look.assistant()) { <div class="seat" #seat data-assistant-seat aria-hidden="true"></div> }
          <div class="say">
            <div class="k">{{ "Settings" | tr }}</div>
            <h1>{{ heading() }}</h1>
            <p>{{ sub() }}</p>
          </div>
          <div class="tools">
            <label class="search">
              <hx-icon name="search" [size]="16" />
              <input #q class="hx-input" type="search" [placeholder]="'Search' | tr" [value]="store.query()"
                     (input)="search($any($event.target).value)" (keydown.escape)="search('')" [attr.aria-label]="'Search settings' | tr" />
            </label>
            <button class="chip" type="button" [attr.aria-pressed]="store.onlyModified()" (click)="store.onlyModified.set(!store.onlyModified())">{{ "Only changed" | tr }}</button>
            @if (!store.technical() && (open() || listing())) {
              <button class="chip" type="button" [attr.aria-pressed]="store.showAdvanced()" (click)="store.showAdvanced.set(!store.showAdvanced())">{{ advancedLabel() }}</button>
            }
          </div>
        </header>

        <form class="box" (submit)="$event.preventDefault(); ask()">
          <input [value]="words()" (input)="words.set($any($event.target).value)" [placeholder]="'write to me less in the evening' | tr" [attr.aria-label]="'What would you like different?' | tr" autocomplete="off">
          <button type="submit" [disabled]="!words().trim() || wish.thinking()" [attr.aria-label]="'Send' | tr"><hx-icon name="send" [size]="17" /></button>
        </form>

        @if (wish.thinking()) { <div class="card wait"><hx-spinner [size]="16" /> {{ "alt::One moment…" | tr }}</div> }
        @if (wish.changes().length) {
          <section class="card wish" aria-live="polite">
            <h2>{{ (wish.changes().length === 1 ? 'I would change this one' : 'I would change these') | tr }}</h2>
            @for (c of wish.changes(); track $index) {
              <div class="ch"><b>{{ c.label }}</b><span><s>{{ c.before }}</s> <strong>{{ c.after }}</strong></span></div>
            }
            <div class="acts">
              <button hx-btn variant="primary" [loading]="wish.saving()" (click)="yes()">{{ "All right" | tr }}</button>
              <button hx-btn (click)="wish.clear()">{{ "Leave it as it is" | tr }}</button>
            </div>
          </section>
        }
        @if (wish.answer(); as a) {
          <section class="card wish" aria-live="polite"><p>{{ a.text }}</p>
            <div class="acts">
              @if (a.planned) { <a hx-btn variant="primary" routerLink="/p/chronos/planned" [queryParams]="{ say: a.planned }" (click)="wish.clear()">{{ "Set it up" | tr }}</a> }
              <button hx-btn (click)="wish.clear()">{{ "Close" | tr }}</button>
            </div></section>
        }

        @if (store.offline()) {
          <div class="hx-notices"><div class="hx-notice" data-level="error"><hx-icon name="alert" [size]="15" />
            <span class="nt">{{ "Settings not reachable" | tr }}</span><span class="nd">{{ "They are not answering right now: I'll retry on my own." | tr }}</span></div></div>
        }
        @if (store.restartNeeded().length) {
          <div class="hx-notices"><div class="hx-notice" data-level="warning"><hx-icon name="refresh" [size]="15" />
            <span class="nt">{{ "Restart needed" | tr }}</span>
            <span class="nd">{{ store.restartNeeded().length === 1 ? ('1 saved value applies' | tr) : ('{0} saved values apply' | tr: store.restartNeeded().length) }} {{ "from the next module restart." | tr }}</span></div></div>
        }
        @if (!searching()) { @for (p of store.proposals(); track p.proposal_id) {
          <section class="card wish">
            <h2>{{ "I have a proposal" | tr }}</h2>
            <div class="ch"><b>{{ labelOf(p) }}</b><span><s>{{ now(p) }}</s> <strong>{{ proposed(p) }}</strong></span></div>
            @if (p.reason) { <p>{{ p.reason }}</p> }
            <div class="acts">
              <button hx-btn variant="primary" (click)="store.decide(p, true)">{{ "All right" | tr }}</button>
              <button hx-btn (click)="store.decide(p, false)">{{ "Leave it as it is" | tr }}</button>
            </div>
          </section>
        } }

        @if (store.loading() && !store.items().length) { <div class="center"><hx-spinner /></div> }
        @else if (store.technical()) {
          <div class="hx-cards"><app-system-settings [head]="true" /></div>
          @if (!store.visible().length) { <hx-empty icon="search" [title]="'Nothing to show' | tr" /> }
        } @else if (listing()) {
          @for (c of found(); track c.id) {
            <h2 class="part"><a [routerLink]="[]" [queryParams]="{ chapter: c.id }" (click)="search('')"><hx-icon [name]="c.icon" [size]="16" /> {{ c.label }}</a></h2>
            <div class="hx-cards">
              @if (!store.onlyModified()) { <app-personal-settings [sections]="c.personal" [query]="store.query()" /> }
              <app-system-settings [chapter]="c.id" [head]="c.part === 'system' || c.id === 'spaces'" />
            </div>
          } @empty {
            <hx-empty icon="search" [title]="(searching() ? 'Nothing with these words' : 'Nothing changed') | tr">
              @if (searching() && store.hiddenAdvanced()) { {{ "There is something among the advanced ones: press «Advanced»." | tr }} }
              @else if (searching()) { {{ "Try other words, or ask me in the box above." | tr }} }
              @else { {{ "Everything is as it was at the start." | tr }} }
            </hx-empty>
          }
        } @else if (open()) {
          @let c = open()!;
          <div class="hx-cards">
            <app-personal-settings [sections]="c.personal" />
            @if (c.id === 'notices') { <div class="group"><hx-setting-shell [label]="'What I tell you, and at what time' | tr" [help]="'Every notice and planned thing in one sentence, to change or stop.' | tr">
              <a hx-btn size="sm" routerLink="/p/chronos/planned">{{ "Open" | tr }}</a></hx-setting-shell></div> }
            <app-system-settings [chapter]="c.id" [head]="c.part === 'system' || c.id === 'spaces'" />
            @if (c.id === 'copies') { <div class="group wide" data-row="transfer"><div class="gh"><h4>{{ "Export and import" | tr }}</h4></div><app-transfer-settings /></div> }
            @if (c.id === 'spaces') { <div class="group wide" data-row="plugin"><div class="gh"><h4>{{ "Modules and Home" | tr }}</h4></div><app-plugin-settings /></div> }
          </div>
          @if (c.id === 'dev' && store.technicalCount()) {
            <a class="more" routerLink="/settings" [queryParams]="{ level: 'technical' }">{{ "Technical settings ({0})" | tr: store.technicalCount() }}</a>
          }
        } @else {
          <div class="first">
            @for (c of firsts; track c.id) {
              <section class="card" [attr.aria-labelledby]="'s-' + c.id">
                <h2 [id]="'s-' + c.id">{{ c.label }}</h2>
                @if (c.id === 'look') {
                  <hx-setting-shell [label]="'Colours' | tr"><select class="hx-select" [attr.aria-label]="'Colours' | tr" (change)="theme.set($any($event.target).value)">
                    <option value="auto" [selected]="theme.selected() === 'auto'">{{ "Automatic (system)" | tr }}</option>
                    @for (t of theme.themes; track t.id) { <option [value]="t.id" [selected]="theme.selected() === t.id">{{ t.label }}</option> }
                  </select></hx-setting-shell>
                }
                @if (c.id === 'notices') {
                  <hx-setting-shell [label]="'What I tell you, and at what time' | tr"><a hx-btn size="sm" routerLink="/p/chronos/planned">{{ "Open" | tr }}</a></hx-setting-shell>
                }
                @for (it of mainItems(c); track it.key) { <hx-setting [item]="it" [brief]="true" /> }
                <app-personal-settings [sections]="c.personal" [only]="c.main!" [bare]="true" />
                @if (c.id === 'voice') {
                  <hx-setting-shell [label]="'Voice' | tr"><a hx-btn size="sm" routerLink="/p/echo/voice">{{ "Choose" | tr }}</a></hx-setting-shell>
                }
                <a class="more" routerLink="/settings" [queryParams]="{ chapter: c.id }">{{ "All of «{0}»" | tr: c.label }}</a>
              </section>
            }
            <section class="card all" aria-labelledby="s-spaces">
              <h2 id="s-spaces">{{ "Your spaces" | tr }}</h2>
              <div class="chips">
                @for (m of spaces(); track m) { <a class="chip" routerLink="/settings" [queryParams]="{ module: m }">{{ name(m) }}</a> }
                <a class="chip" routerLink="/settings" [queryParams]="{ section: 'plugin' }">{{ "Which ones I see" | tr }}</a>
              </div>
            </section>
          </div>
        }
      </div>
    </div>`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .body { flex: 1; overflow: auto; padding: 26px 28px var(--foot-inset, 40px); }
    .wrap { max-width: 1240px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }
    .hero { display: flex; align-items: center; gap: 18px; min-height: 96px; padding-left: var(--head-inset, 0px); }
    .seat { width: 74px; height: 104px; flex: none; }
    .say { flex: 1; min-width: 0; } .k { font-size: 13.5px; color: var(--text-3); margin-bottom: 3px; }
    h1 { margin: 0; font: 700 clamp(20px, 2.1vw, 28px)/1.22 var(--font-display, var(--font-sans)); letter-spacing: -.02em; text-wrap: balance; }
    .say p { margin: 5px 0 0; color: var(--text-2); font-size: 14.5px; }
    .tools { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
    .search { position: relative; width: 190px; } .search hx-icon { position: absolute; left: 12px; top: 50%; transform: translateY(-50%); color: var(--text-3); }
    .search .hx-input { padding-left: 34px; height: 38px; width: 100%; border-radius: var(--radius-full); }
    .chip { display: inline-flex; align-items: center; min-height: 38px; padding: 0 15px; border-radius: var(--radius-full); border: 1px solid var(--border); background: var(--surface);
            color: var(--text); font: 500 13.5px var(--font-sans); text-decoration: none; cursor: pointer; }
    .chip:hover { border-color: var(--accent); color: var(--accent); } .chip[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
    .box { display: flex; align-items: center; gap: 6px; padding: 6px 8px 6px 20px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border);
           border-radius: var(--radius-xl); box-shadow: var(--shadow-1); }
    .box:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
    .box input { flex: 1; min-width: 0; height: 42px; border: 0; background: none; font: inherit; font-size: 15.5px; color: var(--text); outline: none; }
    .box button { width: 42px; height: 42px; display: grid; place-items: center; border-radius: 50%; flex: none; background: var(--accent); color: var(--accent-contrast); } .box button:disabled { opacity: .4; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 18px 22px 14px; min-width: 0; container-type: inline-size; }
    h2 { margin: 0 0 4px; font: 650 17px/1.3 var(--font-sans); }
    .wish { border-color: var(--accent); display: flex; flex-direction: column; gap: 12px; padding-bottom: 18px; } .wish p { margin: 0; color: var(--text-2); font-size: 14.5px; line-height: 1.5; }
    .ch { display: flex; flex-direction: column; gap: 3px; font-size: 14.5px; overflow-wrap: anywhere; } .ch b { font-weight: 600; } .ch s { color: var(--text-3); margin-right: 6px; } .ch strong { color: var(--accent); font-weight: 650; }
    .acts { display: flex; gap: 8px; flex-wrap: wrap; } .wait { display: flex; align-items: center; gap: 10px; color: var(--text-2); font-size: 14.5px; padding-bottom: 18px; }
    .first { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; align-items: start; } .all { grid-column: 1 / -1; padding-bottom: 20px; }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .more { display: inline-block; padding: 12px 0 6px; font-size: 13.5px; font-weight: 500; color: var(--accent); text-decoration: none; } .more:hover { text-decoration: underline; }
    .part { margin: 10px 0 -6px; } .part a { display: inline-flex; align-items: center; gap: 8px; color: var(--text); text-decoration: none; } .part a:hover { color: var(--accent); }
    .center { display: grid; place-items: center; padding: 40px; }
    @media (max-width: 1080px) { .hero { flex-wrap: wrap; } .tools { flex: 1 0 100%; justify-content: flex-start; } .search { flex: 1; max-width: 420px; } .first { grid-template-columns: minmax(0, 1fr); } }
    @media (max-width: 860px) {
      .body { padding: 12px 12px var(--foot-inset, 24px); } .wrap { gap: 14px; }
      .hero { gap: 10px 12px; min-height: 0; } .seat { width: 52px; height: 74px; } .say { flex-basis: 60%; }
      .tools { margin-left: calc(-1 * var(--head-inset, 0px)); flex-wrap: nowrap; } .search { flex: 1 1 70px; min-width: 0; max-width: none; } .tools .chip { padding: 0 11px; white-space: nowrap; font-size: 13px; }
      .card { padding: 15px 16px 12px; } .box { padding-left: 16px; }
    }
  `],
})
export class SettingsPageComponent implements OnInit, OnDestroy {
  readonly store = inject(CentralSettingsStore);
  readonly look = inject(AppearanceService);
  readonly theme = inject(ThemeService);
  readonly wish = inject(WishService);
  private plugins = inject(PluginsService);
  private mascot = inject(MascotService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private searchBox = viewChild<ElementRef<HTMLInputElement>>('q');
  private mainEl = viewChild<ElementRef<HTMLElement>>('main');
  private host = inject(ElementRef<HTMLElement>);

  readonly words = signal('');
  readonly open = signal<Chapter | null>(null);
  readonly searching = computed(() => !!this.store.query().trim());
  /** The page is a list of matches: a search, or «Only changed». */
  readonly listing = computed(() => this.searching() || this.store.onlyModified());
  readonly firsts = CHAPTERS.filter(c => c.main);
  readonly name = moduleLabel;

  readonly heading = computed(() => this.store.technical() ? tr('Technical settings') : this.listing() ? this.hitsLabel() : this.open()?.label ?? tr('Everything you can adjust.'));
  readonly sub = computed(() => this.store.technical()
    ? tr('Knobs for whoever develops or debugs {assistant}: timeouts, caches, internal limits, log level. Change them only if you know why; the assistant can still propose them.')
    : this.listing() ? '' : this.open()?.help ?? tr('Touch, search, or ask me in words.'));

  private readonly personalHits = computed(() => {
    if (!this.searching() || this.store.onlyModified()) return new Map<string, number>();
    const hits = personalHits(this.store.query(), this.store.personalCentral()), extra = this.store.personalExtra().length;
    if (extra) hits.set('assistant', (hits.get('assistant') ?? 0) + extra);
    return hits;
  });
  private hitsOf(c: Chapter) { return c.personal.reduce((n, s) => n + (this.personalHits().get(s) ?? 0), 0) + (this.store.byChapter().get(c.id)?.length ?? 0); }
  readonly found = computed(() => CHAPTERS.filter(c => this.hitsOf(c)));
  private hitsLabel() {
    const n = CHAPTERS.reduce((sum, c) => sum + this.hitsOf(c), 0);
    return this.searching() ? n === 1 ? tr('1 result') : tr('{0} results', n) : n === 1 ? tr('1 setting changed') : tr('{0} settings changed', n);
  }
  /** «Advanced» alone; while searching it says how many matches it would add. */
  readonly advancedLabel = computed(() => this.searching() && this.store.hiddenAdvanced() ? tr('Advanced ({0})', this.store.hiddenAdvanced()) : tr('Advanced'));

  mainItems(c: Chapter) { return (c.main ?? []).map(k => this.store.items().find(i => i.key === k)).filter(i => !!i); }
  /** The spaces that have something to set. */
  readonly spaces = computed(() => {
    const ids = new Set((this.store.byChapter().get('spaces') ?? []).map(i => i.module));
    for (const p of this.plugins.settingsPanels()) if (this.store.chapterOfModule(p.module) === 'spaces') ids.add(p.module);
    return [...ids].sort((a, b) => moduleLabel(a).localeCompare(moduleLabel(b)));
  });

  private itemOf(p: Proposal) { return this.store.items().find(i => i.key === p.key); }
  labelOf(p: Proposal) { return this.itemOf(p)?.label ?? p.label ?? p.key; }
  now(p: Proposal) { const it = this.itemOf(p); return it ? showValue(it, it.value) : ''; }
  proposed(p: Proposal) { const it = this.itemOf(p); return it ? showValue(it, p.value) : String(p.value); }

  ask() { const text = this.words().trim(); if (text && !this.wish.thinking()) void this.wish.ask(text); }
  async yes() { await this.wish.yes(); this.words.set(''); }

  private sub$?: Subscription;
  private hitsObserver?: MutationObserver;
  private hitsFrame = 0;

  private seatEl = viewChild<ElementRef<HTMLElement>>('seat');

  constructor() {
    effect(() => this.mascot.seat.set(this.seatEl()?.nativeElement ?? null));   // she is up here: no free strip at the bottom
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
    this.sub$ = this.route.queryParamMap.subscribe(p => void this.follow(p));
  }
  ngOnDestroy() {
    this.mascot.seat.set(null); this.sub$?.unsubscribe(); this.store.stopPolling(); this.store.query.set(''); this.wish.clear();
    this.hitsObserver?.disconnect(); cancelAnimationFrame(this.hitsFrame); markHits(null, '');
  }

  search(q: string) { this.store.search(q); this.top(); }
  private top() { this.mainEl()?.nativeElement.scrollTo({ top: 0 }); }

  /** The address says what to show (also while the page is open: the side bar, a shortcut from the palette). */
  private async follow(p: ParamMap) {
    const key = p.get('key'), module = p.get('module'), section = p.get('section'), row = p.get('row');
    if (key) { await this.goToKey(key); return; }   // the owner's data lands in his chapter, the rest in its own
    if (this.landing) { this.landing = false; return; }          // the address `show` has just written
    this.store.technical.set(p.get('level') === 'technical');
    this.store.query.set(''); this.store.onlyModified.set(false);
    if (module) { await this.ready(); await this.plugins.ready(); this.show(this.store.chapterOfModule(module), `[data-mod="${CSS.escape(module)}"]`, 'start'); return; }
    if (p.get('tab') === 'transfer') { this.show('copies', '[data-row="transfer"]', 'start'); return; }
    if (section) { this.show(chapterOfSection(section), row ? `[data-row="${CSS.escape(row)}"]` : section === 'plugin' ? '[data-row="plugin"]' : '', row ? 'center' : 'start'); return; }
    this.open.set(chapter(p.get('chapter') ?? '') ?? null);
    this.top();
  }

  /** The settings are here, asked for once. */
  private async ready() { await this.store.init(); if (!this.store.items().length) await this.store.loadItems(); }

  /** One central setting: filters out of the way, scrolled to and highlighted. */
  private async goToKey(key: string) {
    await this.ready();
    const item = this.store.items().find(i => i.key === key);
    if (!item) { this.open.set(null); return; }
    this.store.reveal(item);
    const row = KEY_ROWS[key], personal = key.startsWith('themis.personal.') ? personalSectionOf(key) : item.scope === 'user' ? 'assistant' : '';
    const reminder = /\.(reminder\.enabled|reminder\.max_per_week|notifications\.voice)$/.test(key) && !item.technical;
    const at = reminder ? 'notices' : personal ? chapterOfSection(personal) : this.store.chapterOf(item);
    this.show(item.technical ? '' : at, row ? `[data-row="${row}"]` : reminder ? '[data-row="reminders"]' : `[data-setting="${CSS.escape(key)}"]`);
  }

  /** Opens a chapter and brings a row (or a card) in view, marked for a moment. The address becomes the chapter's. */
  private show(id: string, selector = '', block: ScrollLogicalPosition = 'center') {
    this.open.set(chapter(id) ?? null);
    this.landing = true;
    void this.router.navigate([], { queryParams: this.store.technical() ? { level: 'technical' } : { chapter: id || null }, replaceUrl: true });
    if (selector) setTimeout(() => this.land(selector, block)); else this.top();
  }
  /** `show` is writing the address of the chapter it opened: nothing to do when it arrives here. */
  private landing = false;

  /** Panels above may still be arriving and push the target away: it is kept in place until the page stops growing or
   *  the owner touches it. */
  private async land(selector: string, block: ScrollLogicalPosition) {
    const until = Date.now() + 5000, el = this.host.nativeElement as HTMLElement;
    let mine = true, height = -1, marked = false;
    const stop = () => { mine = false; }, events = ['wheel', 'touchstart', 'keydown', 'mousedown'];
    events.forEach(e => el.addEventListener(e, stop, { passive: true, once: true }));
    while (mine && Date.now() < until) {
      const target = el.querySelector<HTMLElement>(selector), now = this.mainEl()?.nativeElement.scrollHeight ?? 0;
      if (target && now !== height) {
        height = now;
        target.scrollIntoView({ block });
        if (!marked) { marked = true; target.classList.add('hx-flash'); setTimeout(() => target.classList.remove('hx-flash'), 3600); }
      }
      await new Promise(done => setTimeout(done, 200));
    }
    events.forEach(e => el.removeEventListener(e, stop));
  }

  /** Ctrl/⌘+F focuses the settings search (like VS Code). */
  @HostListener('document:keydown', ['$event'])
  onKey(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
      e.preventDefault();
      this.searchBox()?.nativeElement.focus();
      this.searchBox()?.nativeElement.select();
    }
  }
}
