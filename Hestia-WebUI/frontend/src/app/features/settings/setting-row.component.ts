import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, signal } from '@angular/core';
import { BadgeComponent, ButtonComponent, IconComponent, PopoverComponent, SpinnerComponent } from '../../ui';
import { fmt } from '../../ui/date-utils';
import { CentralSettingsApi, HistoryRow, SettingItem } from './central-settings.api';
import { firstWords } from './setting-shell.component';
import { CentralSettingsStore, isModified } from './central-settings.store';
import { SettingControlComponent } from './setting-control.component';
import { tr, TrPipe } from '../../core/i18n';

/** Human text for a stored value (option label, yes/no…). */
export function showValue(item: SettingItem, v: unknown): string {
  if (v === null || v === undefined) return tr('default');
  if (item.type === 'bool') return v ? tr('yes') : tr('no');
  const opt = item.options?.find(o => JSON.stringify(o.value) === JSON.stringify(v));
  if (opt) return opt.label;
  if (Array.isArray(v)) return v.join(', ') || '—';
  if (typeof v === 'object') return JSON.stringify(v);
  const s = String(v);
  return item.unit ? `${s} ${tr(item.unit)}` : s;
}

const ACTORS: Record<string, string> = {
  webui: tr('you (WebUI)'), telegram: tr('you (Telegram)'), user: tr('you'), oracle: tr('{assistant}\'s proposal'), athena: tr('{assistant}\'s proposal'),
};

/**
 * <hx-setting [item] /> — one central setting: label, help, state badges, the control and a
 * popover with the last changes (undo) and "restore default". Changes go through the store.
 */
@Component({
  selector: 'hx-setting',
  imports: [TrPipe, SettingControlComponent, BadgeComponent, ButtonComponent, IconComponent, PopoverComponent, SpinnerComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let it = item();
    <div class="meta">
      <div class="lbl">
        <span>{{ it.label }}</span>
        @if (modified()) { <hx-badge tone="accent" dot  [title]="'Different from the default' | tr">{{ "changed" | tr }}</hx-badge> }
        @if (it.status === 'restart_required') {
          <hx-badge tone="warning" dot  [title]="'The saved value applies from the next restart of the module' | tr">{{ "restart needed" | tr }}</hx-badge>
        } @else if (it.status === 'offline') {
          <hx-badge tone="danger" dot  [title]="'The module doesn\\'t answer: the value is saved and will be used when it comes back' | tr">{{ "module offline" | tr }}</hx-badge>
        } @else if (it.apply === 'restart') {
          <hx-badge  [title]="'Changing it requires restarting the module' | tr">{{ "on restart" | tr }}</hx-badge>
        }
        <span class="act">
          @if (store.saving() === it.key) { <hx-spinner [size]="14" /> }
          <button type="button" data-dense [attr.aria-label]="'History and restore' | tr" [title]="'History and restore' | tr" (click)="openHistory($event)"><hx-icon name="clock" [size]="14" /></button>
        </span>
      </div>
      @if (!enabled()) { <div class="dep"><hx-icon name="info" [size]="13" /> {{ store.dependencyLabel(it) }}</div> }
      @else if (help()) { <div class="help" [attr.title]="brief() ? it.help : null">{{ help() }}</div> }
    </div>
    <div class="ctl">
      <hx-setting-control [item]="it" [disabled]="!enabled() || store.saving() === it.key" (commit)="store.set(it, $event)" />
    </div>
    <hx-popover [open]="historyOpen()" [anchor]="anchor()" [width]="330" (closed)="historyOpen.set(false)">
      <div class="pop">
        <div class="ph">{{ it.label }}</div>
        <div class="pk">@if (it.technical) { {{ it.key }} · }{{ 'default:' | tr }} {{ show(it.default) }}</div>
        @if (loadingHistory()) { <div class="row-c"><hx-spinner [size]="16" /></div> }
        @else if (!history().length) { <div class="empty">{{ "alt::No change recorded." | tr }}</div> }
        @else {
          <ol>
            @for (h of history(); track $index) {
              <li>
                <span class="hv">{{ show(h.old_value) }} → <b>{{ show(h.new_value) }}</b></span>
                <span class="hm">{{ when(h.created_at) }} · {{ actor(h.actor) }}@if (h.reason) { · {{ h.reason }} }</span>
              </li>
            }
          </ol>
        }
        <div class="pa">
          <button hx-btn size="sm" icon="undo" [disabled]="!history().length" (click)="undo()">{{ "Undo last" | tr }}</button>
          <button hx-btn size="sm" variant="ghost" icon="refresh" [disabled]="!modified()" (click)="reset()">{{ "Restore default" | tr }}</button>
        </div>
      </div>
    </hx-popover>`,
  styles: [`
    :host { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 344px); gap: 6px 14px; align-items: center;
            padding: 12px 0; border-bottom: 1px solid var(--border); }
    :host(:last-child) { border-bottom: 0; }
    .lbl { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 14px; color: var(--text); font-weight: 500; }
    .help, .dep { font-size: 12.5px; color: var(--text-3); margin-top: 3px; line-height: 1.4; }
    .dep { display: flex; align-items: center; gap: 5px; }
    :host(.dim) .meta { opacity: .6; }
    .act { display: inline-flex; align-items: center; gap: 4px; width: 0; margin-left: -6px; overflow: visible; } .act button { flex: none; margin-left: 6px; display: grid; place-items: center; width: 22px; height: 20px; color: var(--text-3); border-radius: var(--radius-sm); }
    .act button:hover { color: var(--accent); }
    .ctl { min-width: 0; --ctl-align: flex-end; } :host(.long) .ctl { --ctl-align: stretch; }
    /* The history is there when you look for it: on the row under the pointer, or once the setting was changed. */
    .act button { opacity: 0; } :host(:hover) .act button, .act button:focus-visible, :host(.mod) .act button { opacity: 1; }
    @media (hover: none) { .act button { opacity: .6; } }
    /* The room is the card's, not the window's (the page's sheet in the page). */
    @container (max-width: 640px) { :host { grid-template-columns: minmax(0, 1fr) minmax(0, 52%); } }
    :host(.long) { grid-template-columns: minmax(0, 1fr); }
    :host(.long) .ctl { grid-column: 1 / -1; grid-row: 2; }
    @container (max-width: 340px) {
      :host(:not(.tiny)) { grid-template-columns: minmax(0, 1fr); }
      :host(:not(.tiny)) .ctl { grid-column: 1 / -1; grid-row: 2; --ctl-align: flex-start; }
      :host(.tiny) { grid-template-columns: minmax(0, 1fr) auto; }
    }
    .pop { padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }
    .ph { font-weight: 600; font-size: 14px; }
    .pk { font-size: 11.5px; color: var(--text-3); font-family: var(--font-mono); word-break: break-all; }
    .empty { font-size: 13px; color: var(--text-3); }
    .row-c { display: flex; justify-content: center; padding: 8px; }
    ol { list-style: none; display: flex; flex-direction: column; gap: 8px; max-height: 240px; overflow: auto; }
    li { display: flex; flex-direction: column; gap: 2px; font-size: 13px; }
    .hv { color: var(--text-2); word-break: break-word; }
    .hv b { color: var(--text); font-weight: 600; }
    .hm { font-size: 11.5px; color: var(--text-3); }
    .pa { display: flex; flex-wrap: wrap; gap: 6px; padding-top: 4px; border-top: 1px solid var(--border); }
  `],
  host: { '[class.dim]': '!enabled()', '[class.mod]': 'modified()', '[class.long]': 'long()', '[class.tiny]': 'tiny()', '[attr.data-setting]': 'item().key' },
})
export class SettingRowComponent {
  readonly store = inject(CentralSettingsStore);
  private api = inject(CentralSettingsApi);
  private el = inject(ElementRef<HTMLElement>);

  item = input.required<SettingItem>();
  /** Only the first words of the help (the cards of the first page). */
  brief = input(false);
  readonly help = computed(() => this.brief() ? firstWords(this.item().help ?? '') : this.item().help);
  readonly enabled = computed(() => this.store.enabled(this.item()));
  readonly modified = computed(() => isModified(this.item()));

  /** Lists, texts and places need the whole width: the control goes under the label. */
  readonly long = computed(() => ['text', 'list'].includes(this.item().type) || this.item().editor === 'places');

  /** A switch or a bare number stays beside its label on a phone too. */
  readonly tiny = computed(() => ['bool', 'int'].includes(this.item().type) && !this.item().unit_id);

  readonly historyOpen = signal(false);
  readonly anchor = signal<{ x: number; y: number; width: number; height: number } | null>(null);
  readonly history = signal<HistoryRow[]>([]);
  readonly loadingHistory = signal(false);

  show(v: unknown) { return showValue(this.item(), v); }
  actor(a?: string | null) { return a ? (ACTORS[a] ?? a) : '—'; }
  when(t?: string | null) {
    if (!t) return '';
    const d = new Date(t);
    return isNaN(d.getTime()) ? '' : `${fmt.dayMonth(d)} ${fmt.time(d)}`;
  }

  async openHistory(e: MouseEvent) {
    e.stopPropagation();
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    this.anchor.set({ x: r.left, y: r.top, width: r.width, height: r.height });
    this.historyOpen.set(true);
    this.loadingHistory.set(true);
    try { this.history.set(await this.api.history(this.item().key)); } catch { this.history.set([]); }
    finally { this.loadingHistory.set(false); }
  }

  async undo() { this.historyOpen.set(false); await this.store.undo(this.item()); }
  async reset() { this.historyOpen.set(false); await this.store.reset(this.item()); }
}
