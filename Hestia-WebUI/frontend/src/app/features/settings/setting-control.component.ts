import { ChangeDetectionStrategy, Component, computed, effect, inject, input, output, signal, untracked } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { RouterLink } from '@angular/router';
import { SegmentedComponent, SegmentOption, TimeFieldComponent, ToastService, ToggleComponent } from '../../ui';
import { CentralSettingsApi, SettingItem, SettingOption } from './central-settings.api';
import { PlacesEditorComponent } from './places-editor.component';
import { tr, TrPipe } from '../../core/i18n';

/** Seconds in each time unit a setting may declare. */
const SECONDS: Record<string, number> = { ms: 0.001, s: 1, min: 60, minutes: 60, h: 3600, hours: 3600, days: 86400, weeks: 604800 };
const DUR_UNITS = ['ms', 's', 'min', 'h', 'days', 'weeks'];

/**
 * <hx-setting-control [item] [disabled] (commit)="store.set(item, $event)" />
 * The input for one central setting, chosen by its declared type. Emits only a complete value
 * (on toggle/select, or when a text field is confirmed): Themis validates and answers.
 * Reusable anywhere a setting is shown (Settings, chat quick menu…).
 */
@Component({
  selector: 'hx-setting-control',
  imports: [TrPipe, NgTemplateOutlet, RouterLink, ToggleComponent, SegmentedComponent, TimeFieldComponent, PlacesEditorComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let it = item();
    @let card = connectionOf(it.editor);
    @if (it.editor === 'date') {
      <input class="hx-input date" type="date" [value]="text(it.value)" [disabled]="disabled()" [attr.aria-label]="it.label"
             (change)="commitText($any($event.target).value)" />
    } @else if (it.editor === 'places') {
      <hx-places-editor [key]="it.key" [value]="it.value" [disabled]="disabled()" (commit)="commit.emit($event)" />
    } @else if (card) {
      <!-- Set and tested from its card in Connections (hestia_common.connections): one editor only. -->
      <span class="conn"><span class="val">{{ text(it.value) || ('not set' | tr) }}</span>
        <a class="editor" routerLink="/connections" [queryParams]="{ open: card }">{{ 'Edit in Connections' | tr }}</a></span>
    } @else {
    @switch (it.type) {
      @case ('bool') {
        <hx-toggle [name]="it.label" [checked]="!!it.value" [disabled]="disabled()" (changed)="commit.emit($event)" />
      }
      @case ('enum') {
        @if (dynamicEmpty()) {
          <!-- A list that comes from an account or an engine you have not connected yet: say where to do it
               instead of an empty menu (2026-12-14 settings review). -->
          <a class="editor" routerLink="/connections">{{ "Nothing to choose yet: connect it first" | tr }}</a>
        } @else if (segmented()) {
          <hx-segmented [options]="segments()" [value]="indexOf(it.value)" (changed)="pick($event)"
                        [class.off]="disabled()" />
        } @else {
          <select class="hx-select" [disabled]="disabled()" (change)="pick($any($event.target).value)"
                  [attr.aria-label]="it.label">
            @for (o of options(); track $index) {
              <option [value]="'' + $index" [selected]="same(o.value, it.value)">{{ o.label }}</option>
            }
          </select>
        }
      }
      @case ('model') {
        @if (options().length) {
          <select class="hx-select" [disabled]="disabled()" [attr.aria-label]="it.label" (change)="pick($any($event.target).value)">
            @for (o of options(); track $index) {
              <option [value]="'' + $index" [selected]="same(o.value, it.value)">{{ o.label }}</option>
            }
          </select>
        } @else if (loadingChoices()) { <span class="hint">{{ "loading models…" | tr }}</span> }
        @else {
          <input class="hx-input mono" [value]="text(it.value)" [disabled]="disabled()"
                 [attr.aria-label]="it.label"  [placeholder]="'model name' | tr"
                 (change)="commitText($any($event.target).value)" (keydown.enter)="blur($event)" />
        }
      }
      @case ('int') { <ng-container [ngTemplateOutlet]="dur() ? durTpl : num" /> }
      @case ('float') { <ng-container [ngTemplateOutlet]="dur() ? durTpl : slider() ? sliderTpl : num" /> }
      @case ('time') {
        <hx-time [value]="text(it.value)" [disabled]="disabled()" (valueChange)="$event && commit.emit($event)" />
      }
      @case ('text') {
        <textarea class="hx-textarea" rows="4" [value]="text(it.value)" [disabled]="disabled()"
                  [attr.aria-label]="it.label" (change)="commitText($any($event.target).value)"></textarea>
      }
      @case ('list') {
        @if (options().length) {
          <!-- A list with known values (e.g. voice uses) is a set of checkboxes, not names to type. -->
          <span class="checks">
            @for (o of options(); track $index) {
              <label class="check"><input type="checkbox" [checked]="has(it.value, o.value)" [disabled]="disabled()"
                     (change)="toggleIn(o.value, $any($event.target).checked)" /> {{ o.label }}</label>
            }
          </span>
        } @else {
        <textarea class="hx-textarea mono" rows="3" [value]="lines(it.value)" [disabled]="disabled()"
                  [attr.aria-label]="it.label"  [placeholder]="'one value per line' | tr"
                  (change)="commitList($any($event.target).value)"></textarea>
        }
      }
      @case ('object') {
        @if (editorLink(it.editor); as link) {
          <!-- One editor only (2026-11-28: raw JSON here was impossible to fill): the page made for it. -->
          <a class="editor big" [routerLink]="link.path" [queryParams]="link.query">{{ link.label }}</a>
        } @else {
          <textarea class="hx-textarea mono" rows="5" [value]="json(it.value)" [disabled]="disabled()"
                    [attr.aria-label]="it.label" (change)="commitJson($any($event.target).value)"></textarea>
        }
      }
      @default {
        <input class="hx-input" [value]="text(it.value)" [disabled]="disabled()" [attr.aria-label]="it.label"
               [placeholder]="it.type === 'duration' ? ('e.g. 30s, 5m, 2h' | tr) : ''"
               (change)="commitText($any($event.target).value)" (keydown.enter)="blur($event)" />
      }
    }
    }
    <ng-template #sliderTpl>
      @let sl = slider()!;
      <span class="slider">
        <span class="end">{{ sl.low }}</span>
        <input type="range" [min]="item().min" [max]="item().max" [step]="sl.step" [value]="item().value" [disabled]="disabled()"
               [attr.aria-label]="item().label" (change)="commitNumber($any($event.target).value)" />
        <span class="end">{{ sl.high }}</span>
        <span class="val">{{ item().value }}</span>
      </span>
    </ng-template>
    <ng-template #durTpl>
      @let d = dur()!;
      <span class="num">
        <input class="hx-input" type="number" min="0" step="any" [value]="d.shown" [disabled]="disabled()" [attr.aria-label]="item().label"
               (change)="commitDuration($any($event.target).value, d.unit)" (keydown.enter)="blur($event)" />
        <select class="hx-select unitsel" [disabled]="disabled()" [attr.aria-label]="'Unit' | tr" (change)="unit.set($any($event.target).value)">
          @for (u of d.units; track u) { <option [value]="u" [selected]="u === d.unit">{{ unitLabel(u) }}</option> }
        </select>
      </span>
    </ng-template>
    <ng-template #num>
      <span class="num">
        <input class="hx-input" type="number" [value]="item().value" [disabled]="disabled()" [attr.aria-label]="item().label"
               [attr.min]="item().min ?? null" [attr.max]="item().max ?? null" [attr.step]="item().type === 'int' ? 1 : 'any'"
               (change)="commitNumber($any($event.target).value)" (keydown.enter)="blur($event)" />
        @if (item().unit) { <span class="unit">{{ item().unit! | tr }}</span> }
      </span>
    </ng-template>`,
  styles: [`
    :host { display: flex; flex-direction: column; align-items: var(--ctl-align, flex-start); gap: 4px; min-width: 0; }
    :host > :is(.hx-input, .hx-select, .hx-textarea, .slider, hx-places-editor):not(.date) { width: 100%; }
    .num { display: inline-flex; align-items: center; gap: 8px; }
    .num { max-width: 100%; } .num .hx-input { width: 86px; flex: 0 1 auto; min-width: 56px; }
    .date { width: 180px; }
    .unitsel { width: auto; min-width: 92px; }
    .slider { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12.5px; color: var(--text-2); }
    .slider input { flex: 1; min-width: 120px; accent-color: var(--accent); }
    .slider .val { font-size: 11.5px; color: var(--text-3); font-variant-numeric: tabular-nums; }
    .unit, .hint { font-size: 12px; color: var(--text-3); }
    .editor { font-size: 13px; color: var(--accent); text-decoration: none; }
    .editor:hover { text-decoration: underline; }
    .checks { display: flex; flex-wrap: wrap; gap: 6px 16px; }
    .check { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer; }
    .editor.big { display: inline-flex; align-items: center; height: 36px; padding: 0 14px; border: 1px solid var(--border); border-radius: var(--radius-md); font-weight: 500; }
    .editor.big:hover { text-decoration: none; background: var(--surface-2); }
    .conn { display: inline-flex; align-items: baseline; gap: 10px; flex-wrap: wrap; min-width: 0; }
    .conn .val { font-size: 13px; color: var(--text-2); overflow-wrap: anywhere; }
    hx-segmented { flex-wrap: wrap; justify-content: center; max-width: 100%; }
    hx-segmented.off { opacity: .5; pointer-events: none; }
  `],
})
export class SettingControlComponent {
  private api = inject(CentralSettingsApi);
  private toast = inject(ToastService);

  item = input.required<SettingItem>();
  disabled = input(false);
  /** Table cells: always a dropdown, never a wide segmented control. */
  compact = input(false);
  commit = output<unknown>();

  readonly choices = signal<SettingOption[]>([]);
  readonly loadingChoices = signal(false);

  /** Static choices, or the ones the owning module gives (calendars, engines…), loaded once per setting. The current
   *  value stays in the list even when the module no longer offers it, so it is never shown as something else. */
  readonly options = computed<SettingOption[]>(() => {
    const it = this.item();
    const list = it.options?.length ? it.options : it.options_source ? this.choices() : [];
    if (it.type === 'list' && Array.isArray(it.value)) {
      if (!list.length) return list;
      const extra = it.value.filter(v => !list.some(o => this.same(o.value, v)));
      return [...list, ...extra.map(v => ({ value: v, label: String(v) }))];
    }
    const v = it.value;
    if (!(it.type === 'enum' || (it.type === 'model' && list.length)) || v === '' || v == null || list.some(o => this.same(o.value, v))) return list;
    return [...list, { value: v, label: String(v) }];
  });
  readonly dynamicEmpty = computed(() => {
    const it = this.item();
    return !!it.options_source && !it.options?.length && this.loaded() && !this.choices().length;
  });
  private readonly loaded = signal(false);
  private loadedKey = '';

  constructor() {
    effect(() => {
      const it = this.item();
      if (!['enum', 'list', 'model'].includes(it.type) || !it.options_source || it.options?.length || this.loadedKey === it.key) return;
      this.loadedKey = it.key;
      untracked(() => this.loadChoices().then(() => this.loaded.set(true)));
    });
  }

  /** A time setting (declared in ms, s, min, hours, days…) is shown in the most readable unit — «1 hour», not
   *  «3600 s» — with a unit menu; the stored value stays in the declared unit (2026-12-14 settings review). */
  readonly unit = signal<string | null>(null);
  readonly dur = computed(() => {
    const it = this.item();
    const base = SECONDS[it.unit_id ?? ''];
    if (!base || typeof it.value !== 'number') return null;
    const units = DUR_UNITS.filter(u => SECONDS[u] >= base && (u !== 'ms' || base < 1) && SECONDS[u] / base <= 604800);
    const secs = it.value * base;
    const best = [...units].reverse().find(u => secs >= SECONDS[u] && Number.isInteger(+(secs / SECONDS[u]).toFixed(6))) ?? units[0];
    const unit = this.unit() && units.includes(this.unit()!) ? this.unit()! : best;
    return { units, unit, shown: +(secs / SECONDS[unit]).toFixed(3) };
  });
  /** A number between two close limits (a threshold, a similarity) is a slider with words at its ends, not a bare
   *  «0.55» to guess (2026-12-14 settings review). */
  readonly slider = computed(() => {
    const it = this.item();
    if (it.min == null || it.max == null || it.max - it.min > 1 || typeof it.value !== 'number') return null;
    return { low: it.ends?.[0] ?? tr('Low'), high: it.ends?.[1] ?? tr('High'), step: (it.max - it.min) / 100 };
  });
  unitLabel(u: string) {
    const one = this.dur()?.shown === 1;
    return ((one ? { ms: 'ms', s: tr('second'), min: tr('minute'), h: tr('hour'), days: tr('day'), weeks: tr('week') }
      : { ms: 'ms', s: tr('seconds'), min: tr('minutes'), h: tr('hours'), days: tr('days'), weeks: tr('weeks') }) as Record<string, string>)[u] ?? u;
  }
  commitDuration(v: string, unit: string) {
    if (v.trim() === '') return;
    const n = Number(v);
    if (Number.isNaN(n) || n < 0) { this.toast.error(tr('Invalid number')); return; }
    const it = this.item();
    const raw = n * SECONDS[unit] / SECONDS[it.unit_id!];
    this.commit.emit(it.type === 'int' ? Math.round(raw) : raw);
  }
  readonly segmented = computed(() => {
    const o = this.options();
    return !this.compact() && o.length > 1 && o.length <= 3 && o.reduce((n, x) => n + String(x.label).length, 0) <= 26;
  });
  readonly segments = computed<SegmentOption[]>(() => this.options().map((o, i) => ({ value: String(i), label: o.label })));

  same(a: unknown, b: unknown) { return JSON.stringify(a) === JSON.stringify(b); }
  indexOf(v: unknown) { const i = this.options().findIndex(o => this.same(o.value, v)); return i < 0 ? null : String(i); }
  pick(index: string) { const o = this.options()[+index]; if (o) this.commit.emit(o.value); }

  text(v: unknown) { return v === null || v === undefined ? '' : String(v); }
  lines(v: unknown) { return Array.isArray(v) ? v.join('\n') : ''; }
  json(v: unknown) { return v === null || v === undefined ? '' : JSON.stringify(v, null, 2); }
  blur(e: Event) { (e.target as HTMLElement).blur(); }

  commitText(v: string) { this.commit.emit(v.trim()); }
  commitNumber(v: string) {
    if (v.trim() === '') return;
    const n = Number(v);
    if (Number.isNaN(n)) { this.toast.error(tr('Invalid number')); return; }
    this.commit.emit(n);
  }
  has(list: unknown, v: unknown) { return Array.isArray(list) && list.some(x => this.same(x, v)); }
  toggleIn(v: unknown, on: boolean) {
    const cur = Array.isArray(this.item().value) ? (this.item().value as unknown[]) : [];
    const rest = cur.filter(x => !this.same(x, v));
    this.commit.emit(on ? [...rest, v] : rest);
  }
  commitList(v: string) { this.commit.emit(v.split('\n').map(s => s.trim()).filter(Boolean)); }
  /** Object values with a dedicated editor: link to it (the JSON stays editable below). */
  /** `connection:<module>.<id>` → the card that edits this value (Connections page). */
  connectionOf(editor?: string): string | null {
    return editor?.startsWith('connection:') ? editor.slice('connection:'.length) : null;
  }

  editorLink(editor?: string): { path: string; query: Record<string, string>; label: string } | null {
    if (editor?.startsWith('llm_')) return { path: '/p/oracle/brain', query: { tab: 'models' }, label: tr('Change the models') };
    if (editor?.startsWith('voice_')) return { path: '/p/echo/voice', query: { tab: 'engines' }, label: tr('Change the voice engines') };
    return null;
  }

  commitJson(v: string) {
    try { this.commit.emit(JSON.parse(v)); } catch { this.toast.error(tr('Invalid JSON')); }
  }

  /** Model names come from the owning module (e.g. installed Ollama models), via Themis. */
  async loadChoices() {
    const it = this.item();
    if (!it.options_source && !it.options?.length) return;
    this.loadingChoices.set(true);
    try { this.choices.set(await this.api.options(it.key)); } catch { this.choices.set([]); }
    finally { this.loadingChoices.set(false); }
  }
}
