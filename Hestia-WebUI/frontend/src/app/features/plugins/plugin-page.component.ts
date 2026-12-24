import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, computed, effect, inject, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map, startWith } from 'rxjs';
import { EmptyStateComponent, SettingLinkComponent, SpinnerComponent } from '../../ui';
import { CentralSettingsStore } from '../settings/central-settings.store';
import { PluginOutletComponent } from './plugin-outlet.component';
import { MascotService } from '../../services/mascot.service';
import { PluginsService } from './plugins.service';
import { TrPipe } from '../../core/i18n';

/** A module's page (SPEC §4.3): the plugin element fills the page; the shell gives the frame, the menu (side bar) and one gear in
 *  the top right corner that opens the settings of the module the page belongs to (when it has any): the same
 *  shortcut on every module page, drawn once here (dossier docs/work/2026-11-12-context-and-shortcuts §3.3). */
@Component({
  selector: 'app-plugin-page',
  imports: [TrPipe, PluginOutletComponent, EmptyStateComponent, SettingLinkComponent, SpinnerComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!plugins.catalog()) {
      <div class="center">@if (plugins.catalogError()) { <hx-empty icon="offline"  [title]="'Module catalog not reachable' | tr" /> } @else { <hx-spinner /> }</div>
    } @else {
      @if (match(); as m) {
        @if (hasSettings()) {
          <hx-setting-link class="gear" [module]="route().module" label="" [title]="('Settings of ' | tr) + moduleTitle()" />
        }
        <hx-plugin-outlet [module]="route().module" [element]="m.page.element" [ctx]="ctx()" />
      } @else {
        <div class="center"><hx-empty icon="puzzle"  [title]="'Page not found' | tr">
          {{ moduleTitle() }} {{ "doesn't have this page, or the module is not installed." | tr }}</hx-empty></div>
      }
    }`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; overflow: auto; position: relative;
            --head-inset-end: 34px; --foot-inset: 80px; }   /* the SDK keeps the title line clear of the gear, the last control clear of the round button */
    .gear { position: absolute; top: 18px; right: 14px; z-index: 5; }
    @media (max-width: 860px) { .gear { top: 14px; right: 6px; } }
    .center { flex: 1; display: grid; place-items: center; padding: 24px; }
    /* Phone: the shell's menu button sits on the title line of the plugin page (SDK .page > :first-child reads
       --head-inset), not on a row of its own. */
    @media (max-width: 860px) { :host { --head-inset: 44px; } }
  `],
})
export class PluginPageComponent {
  plugins = inject(PluginsService);
  private router = inject(Router);
  private settings = inject(CentralSettingsStore);

  private host = inject(ElementRef<HTMLElement>);
  private mascot = inject(MascotService);

  constructor() {
    if (!this.settings.modules().length) void this.settings.loadModules();   // which modules have settings
    // The same page component serves every plugin page: a new page starts at the top (2026-11-28: pages opened
    // scrolled down, title hidden, with the scroll of the page before).
    effect(() => { const r = this.route(); void r.module; void r.path; untracked(() => { this.host.nativeElement.scrollTop = 0; this.leave(); }); });
    inject(DestroyRef).onDestroy(() => this.leave());
  }
  /** What the page before gave to the frame. */
  private leave(): void { this.mascot.seat.set(null); this.mascot.box.set(false); this.plugins.side.set([]); }
  readonly hasSettings = computed(() => this.settings.modulesById().has(this.route().module));

  private url = toSignal(this.router.events.pipe(
    filter(e => e instanceof NavigationEnd), map(() => this.router.url), startWith(this.router.url)), { initialValue: this.router.url });

  readonly route = computed(() => {
    const tree = this.router.parseUrl(this.url());
    const segs = tree.root.children['primary']?.segments.map(s => s.path) ?? [];       // already decoded once
    return { module: segs[1] ?? '', path: segs.slice(2).map(encodeURIComponent).join('/'), query: { ...tree.queryParams } as Record<string, string> };
  });
  readonly match = computed(() => (this.plugins.catalog(), this.plugins.matchPage(this.route().module, this.route().path)));
  readonly moduleTitle = computed(() => this.plugins.modules().get(this.route().module)?.title ?? this.route().module);
  readonly ctx = computed(() => {
    const m = this.match();
    return m ? this.plugins.context(this.route().module, 'page', m.page.local_id, { params: m.params, query: this.route().query }) : {};
  });
}
