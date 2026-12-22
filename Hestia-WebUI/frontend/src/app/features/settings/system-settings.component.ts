import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { IconComponent, SegmentedComponent, SegmentOption } from '../../ui';
import { PresetGroup, SettingItem } from './central-settings.api';
import { CentralSettingsStore, isModified, moduleLabel } from './central-settings.store';
import { SettingControlComponent } from './setting-control.component';
import { SettingRowComponent, showValue } from './setting-row.component';
import { PluginOutletComponent } from '../plugins/plugin-outlet.component';
import { PluginsService } from '../plugins/plugins.service';
import { tr, TrPipe } from '../../core/i18n';


interface Grid { rows: string[]; columns: string[]; cell: Map<string, SettingItem>; }

/**
 * The central settings (Themis) of one chapter of the page: a card per group, with its presets, and the modules' own
 * panels; the cards flow in the columns of the page (`data-mod` = where a shortcut to a module lands).
 * Module health is not shown here: it belongs to System › Health (2026-12-14).
 */
@Component({
  selector: 'app-system-settings',
  imports: [TrPipe, IconComponent, SegmentedComponent,
            SettingRowComponent, SettingControlComponent, PluginOutletComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
        @for (s of modules(); track s.module) {
          @if (head()) { <h3 class="modhead" [attr.data-mod]="s.module">{{ name(s.module) }}</h3> }
          @for (g of s.groups; track g.group) {
            <div class="group" [class.wide]="wide(g.items)" [attr.data-mod]="s.module">
              <div class="gh">
                <h4>{{ g.group }}</h4>
                @if (g.presets; as pg) {
                  <hx-segmented [options]="presetOptions(pg)" [value]="pg.active" (changed)="pickPreset(pg, $event)" />
                }
              </div>
              @if (g.presets; as pg) { @if (presetHelp(pg); as h) { <p class="ph">{{ h }}</p> } }

              @if (grid(g.items); as t) {
                <div class="grid-wrap">
                  <table class="grid">
                    <thead><tr><th></th>@for (c of t.columns; track c) { <th>{{ c }}</th> }</tr></thead>
                    <tbody>
                      @for (r of t.rows; track r) {
                        <tr>
                          <th scope="row">{{ r }}</th>
                          @for (c of t.columns; track c) {
                            <td>
                              @if (t.cell.get(r + '|' + c); as it) {
                                <div class="cell" [title]="it.help || it.label">
                                  <hx-setting-control [item]="it" [compact]="true" [disabled]="!store.enabled(it) || store.saving() === it.key"
                                                      (commit)="store.set(it, $event)" />
                                  @if (modified(it)) {
                                    <button class="rst" (click)="store.reset(it)" [title]="('Restore default: ' | tr) + show(it, it.default)">
                                      <hx-icon name="undo" [size]="13" /></button>
                                  }
                                </div>
                              }
                            </td>
                          }
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
                @for (it of rest(g.items); track it.key) { <hx-setting [item]="it" /> }
              } @else {
                @for (it of single(g.items); track it.key) { <hx-setting [item]="it" /> }
              }
            </div>
          }
          <!-- Panels a module adds to its own settings (plugin contribution settings_panel), e.g. Backup. -->
          @if (panels()) { @for (p of panelsOf(s.module); track p.id) {
            <div class="group panel wide" [attr.data-mod]="s.module">
              <div class="gh"><h4><hx-icon [name]="p.icon || 'puzzle'" [size]="15" /> {{ p.label }}</h4></div>
              @if (p.help) { <p class="ph">{{ p.help }}</p> }
              <hx-plugin-outlet [module]="p.module" [element]="p.element" [ctx]="panelCtx(p)" />
            </div>
          } }
        }`,
  styles: [`
    :host { display: contents; }
    .gh hx-segmented { max-width: 100%; overflow-x: auto; }
    .ph { font-size: 12.5px; color: var(--text-3); margin: -2px 0 6px; }
    .grid-wrap { overflow-x: auto; margin: 4px 0 8px; }
    .grid { border-collapse: collapse; width: 100%; min-width: 520px; }
    .grid th { font-size: 12px; font-weight: 500; color: var(--text-3); text-align: left; padding: 6px 8px; white-space: nowrap; }
    .grid tbody th { color: var(--text); font-size: 13.5px; font-weight: 500; }
    .grid td { padding: 6px 8px; vertical-align: top; border-top: 1px solid var(--border); }
    .grid tbody th { border-top: 1px solid var(--border); }
    .cell { display: flex; align-items: flex-start; gap: 4px; min-width: 150px; }
    .cell hx-setting-control { flex: 1; }
    .rst { color: var(--accent); padding: 8px 2px; }
    .panel { padding-bottom: 12px; }
    .panel h4 { display: flex; align-items: center; gap: 6px; }
  `],
})
export class SystemSettingsComponent {
  readonly store = inject(CentralSettingsStore);
  /** Which chapter (`chapters.ts`); empty = every setting that passes the filters (the technical list). */
  chapter = input('');
  /** Each module's name above its cards. */
  head = input(false);
  private plugins = inject(PluginsService);

  /** settings_panel contributions of a module, in manifest order. */
  panelsOf(module: string) {
    return this.plugins.settingsPanels().filter(p => p.module === module).sort((a, b) => a.order - b.order);
  }

  /** Values edited together on a page of their own (engines, chains, uses) are one row, not one each with the same link. */
  single(items: SettingItem[]) {
    if (this.store.query().trim()) return items;
    const kind = (i: SettingItem) => i.type === 'object' && i.editor ? i.editor.split('_')[0] : '';
    return items.filter((i, n) => !kind(i) || items.findIndex(x => kind(x) === kind(i)) === n);
  }
  readonly panels = computed(() => !this.store.query().trim() && !this.store.onlyModified() && !this.store.technical());
  /** The modules of the chapter with something to show: settings, or a panel of their own. */
  readonly modules = computed(() => {
    const id = this.chapter(), out = this.store.sectionsOf(id ? this.store.byChapter().get(id) ?? [] : this.store.visible());
    if (id && this.panels()) for (const p of this.plugins.settingsPanels()) {
      if (this.store.chapterOfModule(p.module) === id && !out.some(s => s.module === p.module)) out.push({ module: p.module, groups: [] });
    }
    return out.sort((a, b) => moduleLabel(a.module).localeCompare(moduleLabel(b.module)));
  });
  /** Tables and editors of their own take the whole width of the page. */
  wide(items: SettingItem[]) { return !!this.grid(items); }
  private ctxCache = new Map<string, object>();
  panelCtx(p: { id: string; module: string; local_id: string }) {
    let ctx = this.ctxCache.get(p.id);
    if (!ctx) { ctx = this.plugins.context(p.module, 'settings_panel', p.local_id); this.ctxCache.set(p.id, ctx); }
    return ctx;
  }


  name = moduleLabel;
  modified = isModified;
  show = showValue;

  presetOptions(pg: PresetGroup): SegmentOption[] {
    return [...pg.presets.map(p => ({ value: p.id, label: p.label, title: p.help })),
            { value: 'custom', label: tr('Custom'), title: tr('Values chosen by hand') }];
  }
  presetHelp(pg: PresetGroup) {
    return pg.active === 'custom' ? tr('Custom: the values match no preset.')
      : pg.presets.find(p => p.id === pg.active)?.help ?? '';
  }
  pickPreset(pg: PresetGroup, id: string) {
    if (id !== 'custom') void this.store.applyPreset(pg, id);
  }

  /** Settings declaring row+column become a table (e.g. Oracle use cases × provider/model). */
  grid(items: SettingItem[]): Grid | null {
    const cells = items.filter(i => i.row && i.column);
    if (cells.length < 2) return null;
    const rows: string[] = [], columns: string[] = [], cell = new Map<string, SettingItem>();
    for (const i of cells) {
      if (!rows.includes(i.row!)) rows.push(i.row!);
      if (!columns.includes(i.column!)) columns.push(i.column!);
      cell.set(`${i.row}|${i.column}`, i);
    }
    return rows.length > 1 ? { rows, columns, cell } : null;
  }
  rest(items: SettingItem[]) { return items.filter(i => !(i.row && i.column)); }
}
