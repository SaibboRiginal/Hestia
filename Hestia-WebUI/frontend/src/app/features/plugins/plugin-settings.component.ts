import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { UI } from '../../ui';
import { PluginsService } from './plugins.service';
import { tr, TrPipe } from '../../core/i18n';

/**
 * Settings → Personal → Modules and Home: what each module contributes to THIS WebUI (pages, widgets, quick
 * actions) with show/hide switches. Saved as this client's setting `webui.plugins.hidden` (other clients unaffected).
 */
@Component({
  selector: 'app-plugin-settings',
  imports: [TrPipe, ...UI, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p class="intro">{{ "Each module with an interface brings its pages here, the widgets for the dashboards and the quick actions of Home. What you hide disappears only from this WebUI; the other clients stay as they are." | tr }}</p>
    @if (!plugins.catalog()) {
      @if (plugins.catalogError()) { <hx-empty icon="offline"  [title]="'Catalog not reachable' | tr">{{ "The list of the modules does not arrive: {assistant} is starting, or it stopped. I keep trying by myself." | tr }}</hx-empty> }
      @else { <hx-spinner /> }
    } @else {
      @for (g of groups(); track g.module) {
        <!-- One row per module; its pages, widgets and quick actions only when opened (2026-12-14 settings cleanup). -->
        <section class="mod">
          <header>
            <button class="open-mod" type="button" [attr.aria-expanded]="open().has(g.module)" (click)="toggle(g.module)"
                    [disabled]="plugins.isHidden(g.module + '.*')">
              <hx-icon [name]="open().has(g.module) ? 'chevron-down' : 'chevron-right'" [size]="15" />
              <hx-icon [name]="g.icon || 'puzzle'" [size]="17" class="mi" />
              <span class="mt">{{ g.title }}</span>
              <span class="cnt">{{ g.summary }}</span>
            </button>
            <hx-toggle [checked]="!plugins.isHidden(g.module + '.*')" (changed)="plugins.setHidden(g.module + '.*', !$event)" [name]="('Show ' | tr) + g.title" [attr.title]="('Show ' | tr) + g.title" />
          </header>
          @if (open().has(g.module) && !plugins.isHidden(g.module + '.*')) {
            @if (g.description) { <p class="md">{{ g.description }}</p> }
            @for (row of g.rows; track row.id) {
              <div class="row">
                <hx-icon [name]="row.icon" [size]="15" />
                <span class="rk">{{ row.kind }}</span>
                <span class="rl">{{ row.label }}</span>
                <span class="hx-grow"></span>
                @if (row.link) { <a [routerLink]="row.link" class="open">{{ "Open" | tr }}</a> }
                <hx-toggle [checked]="!plugins.hidden().includes(row.id)" (changed)="plugins.setHidden(row.id, !$event)" [name]="('Show ' | tr) + row.label" [attr.title]="('Show ' | tr) + row.label" />
              </div>
            }
          }
        </section>
      } @empty {
        <hx-empty icon="puzzle"  [title]="'No module with an interface' | tr">{{ "When a module has one, it appears here by itself." | tr }}</hx-empty>
      }
    }`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 14px; max-width: 820px; }
    .intro { color: var(--text-2); font-size: 13.5px; line-height: 1.5; margin-bottom: 8px; }
    :host { gap: 0 !important; }
    .mod { border-top: 1px solid var(--border); padding: 6px 0; display: flex; flex-direction: column; gap: 4px; }
    .mod:first-of-type { border-top: 0; }
    header { display: flex; align-items: center; gap: 9px; }
    .open-mod { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; text-align: left; padding: 4px 0; color: var(--text); }
    .open-mod:disabled { opacity: .55; }
    .open-mod hx-icon { color: var(--text-3); }
    .open-mod .mi { color: var(--accent); }
    .mt { font-weight: 500; font-size: 14px; }
    .cnt { font-size: 12px; color: var(--text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .md { color: var(--text-3); font-size: 12.5px; margin: 0 0 4px 26px; }
    .row { display: flex; align-items: center; gap: 9px; padding: 6px 0 6px 26px; border-top: 1px solid var(--border); font-size: 13.5px; }
    .row hx-icon { color: var(--text-3); }
    .rk { font-size: 11.5px; color: var(--text-3); width: 82px; flex-shrink: 0; }
    .rl { color: var(--text); }
    .open { font-size: 12.5px; }
    @media (max-width: 600px) { .rk { display: none; } .row { padding-left: 4px; } }
  `],
})
export class PluginSettingsComponent implements OnInit {
  plugins = inject(PluginsService);

  readonly groups = computed(() => [...this.plugins.modules().values()].map(m => {
    const pages = this.plugins.allPages().filter(p => p.module === m.module && !p.detail)
      .map(p => ({ id: p.id, kind: tr('Page'), label: p.parent ? `↳ ${p.label}` : p.label, icon: p.icon || 'file', link: this.plugins.link(p.module, p.local_id) }));
    const widgets = this.plugins.allWidgets().filter(w => w.module === m.module)
      .map(w => ({ id: w.id, kind: 'Widget', label: w.label, icon: 'grid', link: '' }));
    const quick = this.plugins.allQuick().filter(q => q.module === m.module)
      .map(q => ({ id: q.id, kind: tr('Quick action'), label: q.label, icon: q.icon || 'zap', link: '' }));
    const parts = [pages.length === 1 ? tr('1 page') : pages.length ? tr('{0} pages', pages.length) : '',
      widgets.length === 1 ? tr('1 widget') : widgets.length ? tr('{0} widgets', widgets.length) : '',
      quick.length === 1 ? tr('1 quick action') : quick.length ? tr('{0} quick actions', quick.length) : ''].filter(Boolean);
    return { ...m, rows: [...pages, ...widgets, ...quick], summary: parts.join(' · ') };
  }).filter(g => g.rows.length));

  readonly open = signal(new Set<string>());
  toggle(module: string) {
    const next = new Set(this.open());
    if (next.has(module)) next.delete(module); else next.add(module);
    this.open.set(next);
  }

  ngOnInit(): void { void this.plugins.refreshCatalog(); void this.plugins.loadConfig(); }
}
