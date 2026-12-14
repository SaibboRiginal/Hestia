import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { ButtonComponent, EmptyStateComponent, IconComponent, SegmentedComponent, SegmentOption, SpinnerComponent } from '../../ui';
import { PresetGroup, Proposal, SettingItem } from './central-settings.api';
import { CentralSettingsStore, isModified, moduleLabel } from './central-settings.store';
import { SettingControlComponent } from './setting-control.component';
import { SettingRowComponent, showValue } from './setting-row.component';
import { PluginOutletComponent } from '../plugins/plugin-outlet.component';
import { PluginsService } from '../plugins/plugins.service';
import { tr, TrPipe } from '../../core/i18n';
import { Activity, activityOf, activityOrder } from './activities';


interface Grid { rows: string[]; columns: string[]; cell: Map<string, SettingItem>; }

/**
 * Settings → the modules' settings (Themis), one chapter per module (`data-ch` = module id) in one scrolling list,
 * like VS Code: groups, presets, settings and the module's own panels; a search keeps only the matches.
 * The chapter list, the search box and the filters live in the page (shared with Personal).
 * Module health is not shown here: it belongs to System › Health (2026-12-14).
 */
@Component({
  selector: 'app-system-settings',
  imports: [TrPipe, ButtonComponent, EmptyStateComponent, IconComponent, SegmentedComponent, SpinnerComponent,
            SettingRowComponent, SettingControlComponent, PluginOutletComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="main">
      @if (store.offline()) {
        <div class="hx-notices"><div class="hx-notice" data-level="error"><hx-icon name="alert" [size]="15" />
          <span class="nt">{{ "Settings not reachable" | tr }}</span><span class="nd">{{ "They are not answering right now: I'll retry on my own." | tr }}</span></div></div>
      }

      @if (!store.query()) { @for (p of store.proposals(); track p.proposal_id) {
        <div class="proposal">
          <hx-icon name="sparkle" [size]="16" />
          <div class="hx-grow">
            <div class="pt">{{ '{0} proposes:' | tr: proposer(p) }} <b>{{ labelOf(p) }}</b> → <b>{{ proposedValue(p) }}</b></div>
            @if (p.reason) { <div class="pd">{{ p.reason }}</div> }
          </div>
          <button hx-btn size="sm" variant="primary" icon="check" (click)="store.decide(p, true)">{{ "Approve" | tr }}</button>
          <button hx-btn size="sm" variant="ghost" (click)="store.decide(p, false)">{{ "Reject" | tr }}</button>
        </div>
      } }

      @if (!store.offline() || store.items().length) {
        @if (store.restartNeeded().length) {
          <div class="hx-notices"><div class="hx-notice" data-level="warning"><hx-icon name="refresh" [size]="15" />
            <span class="nt">{{ "Restart needed" | tr }}</span>
            <span class="nd">{{ store.restartNeeded().length === 1 ? ('1 saved value applies' | tr) : ('{0} saved values apply' | tr: store.restartNeeded().length) }} {{ "from the next module restart." | tr }}</span></div></div>
        }

        @if (store.loading() && !store.items().length) { <div class="center"><hx-spinner /></div> }
        @else if (!chapters().length) {
          <hx-empty icon="search"  [title]="'Nothing to show' | tr">
            @if (store.onlyModified()) { {{ "No setting changed here." | tr }} }
            @else if (store.hiddenAdvanced()) { {{ "I'm here" | tr }} {{ store.hiddenAdvanced() }} {{ "advanced settings: turn on «Advanced»." | tr }} }
            @else { {{ "No system setting found." | tr }} }
          </hx-empty>
        }

        @for (s of chapters(); track s.module; let i = $index) {
          @if (s.part && s.part !== chapters()[i - 1]?.part) { <h2 class="part">{{ s.part }}</h2> }
          @if (s.act && s.act.id !== chapters()[i - 1]?.act?.id) {
            <h3 class="acthead" [attr.data-ch]="'a:' + s.act.id"><hx-icon [name]="s.act.icon" [size]="17" /> {{ s.act.label }}</h3>
          }
          <section class="chapter" [attr.data-ch]="s.act ? null : s.module" [attr.data-mod]="s.module" [attr.data-act]="s.act ? 'a:' + s.act.id : null">
          @if (!s.act || s.shared) { <h3 class="modhead" [class.sub]="!!s.act">{{ name(s.module) }}</h3> }
          @for (g of s.groups; track g.group) {
            <div class="group">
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
                @for (it of g.items; track it.key) { <hx-setting [item]="it" /> }
              }
            </div>
          }
          <!-- Panels a module adds to its own settings (plugin contribution settings_panel), e.g. Backup. -->
          @if (!store.query()) { @for (p of panelsOf(s.module); track p.id) {
            <div class="group panel">
              <div class="gh"><h4><hx-icon [name]="p.icon || 'puzzle'" [size]="15" /> {{ p.label }}</h4></div>
              @if (p.help) { <p class="ph">{{ p.help }}</p> }
              <hx-plugin-outlet [module]="p.module" [element]="p.element" [ctx]="panelCtx(p)" />
            </div>
          } }
          </section>
        }
      }
    </section>`,
  styles: [`
    :host { display: block; }
    .main { display: flex; flex-direction: column; gap: 14px; }
    .proposal { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-radius: var(--radius-lg);
                background: var(--accent-soft); color: var(--text); flex-wrap: wrap; }
    .proposal hx-icon { color: var(--accent); }
    .pt { font-size: 13.5px; } .pd { font-size: 12.5px; color: var(--text-2); margin-top: 2px; }
    .center { display: flex; justify-content: center; padding: 30px; }
    .chapter { display: flex; flex-direction: column; gap: 10px; }
    .part { font-size: 13px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: var(--text-3); margin: 26px 0 -6px; }
    .modhead { font-size: 18px; font-weight: 600; color: var(--text); margin: 18px 0 0; }
    .acthead { font-size: 18px; font-weight: 600; color: var(--text); margin: 18px 0 0; display: flex; align-items: center; gap: 8px; }
    .modhead.sub { font-size: 13px; font-weight: 600; color: var(--text-3); text-transform: uppercase; letter-spacing: .04em; margin: 6px 0 0; }
    .group { border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 6px 14px 4px; background: var(--surface); }
    .gh { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 8px 0 6px; }
    .gh h4 { font-size: 14px; font-weight: 600; }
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
  /** The parts of the chapter list (e.g. «Your spaces», «System»): a heading before the first module of each. */
  parts = input<{ label: string; modules: string[]; byActivity?: boolean }[]>([]);
  private plugins = inject(PluginsService);

  /** settings_panel contributions of a module, in manifest order. */
  panelsOf(module: string) {
    return this.plugins.settingsPanels().filter(p => p.module === module).sort((a, b) => a.order - b.order);
  }

  /** One chapter per module with something to show: its settings, or (not searching) a panel of its own. */
  readonly chapters = computed(() => {
    const out: { module: string; groups: ReturnType<CentralSettingsStore['sections']>[number]['groups']; part?: string }[] =
      [...this.store.sections()];
    if (!this.store.query() && !this.store.onlyModified()) {
      for (const p of this.plugins.settingsPanels()) {
        if (!out.some(s => s.module === p.module)) out.push({ module: p.module, groups: [] });
      }
    }
    const parts = this.parts();
    const at = (m: string) => { const i = parts.findIndex(p => p.modules.includes(m)); return i < 0 ? parts.length : i; };
    // The system part is in chapters by activity (`activities.ts`): a heading per activity, and the module's name
    // under it only when the activity gathers more than one module.
    const byAct = (m: string) => parts[at(m)]?.byActivity ? activityOf(m) : undefined;
    const rows = out.map(s => ({ ...s, part: parts[at(s.module)]?.label, act: byAct(s.module) as Activity | undefined, shared: false }))
      .sort((a, b) => at(a.module) - at(b.module) || (a.act ? activityOrder(a.module) - activityOrder(b.module) : 0)
        || moduleLabel(a.module).localeCompare(moduleLabel(b.module)));
    for (const r of rows) r.shared = !!r.act && rows.filter(x => x.act?.id === r.act!.id).length > 1;
    return rows;
  });
  private ctxCache = new Map<string, object>();
  panelCtx(p: { id: string; module: string; local_id: string }) {
    let ctx = this.ctxCache.get(p.id);
    if (!ctx) { ctx = this.plugins.context(p.module, 'settings_panel', p.local_id); this.ctxCache.set(p.id, ctx); }
    return ctx;
  }


  name = moduleLabel;
  modified = isModified;
  show = showValue;

  proposer(p: Proposal) { return p.proposer === 'athena' || p.proposer === 'oracle' ? tr('{assistant}') : p.proposer; }
  private itemOf(p: Proposal) { return this.store.items().find(i => i.key === p.key); }
  labelOf(p: Proposal) { return this.itemOf(p)?.label ?? p.label ?? p.key; }
  proposedValue(p: Proposal) { const it = this.itemOf(p); return it ? showValue(it, p.value) : String(p.value); }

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
