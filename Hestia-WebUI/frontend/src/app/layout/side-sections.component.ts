import { ChangeDetectionStrategy, Component, computed, inject, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { PluginsService } from '../features/plugins/plugins.service';
import { SideLink, SideMonth } from '../features/plugins/plugins.types';
import { IconComponent } from '../ui';
import { TrPipe, locale } from '../core/i18n';

const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** What the page on screen lists in the side bar (`host.side`): its own entries, things to show or hide, a small month. */
@Component({
  selector: 'app-side-sections',
  imports: [RouterLink, IconComponent, TrPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (s of plugins.side(); track $index) {
      @if (s.month; as m) {
        <div class="mh"><b>{{ title() }}</b>
          <button type="button" (click)="turn(-1)" [attr.aria-label]="'Previous month' | tr"><hx-icon name="chevron-left" [size]="14" /></button>
          <button type="button" (click)="turn(1)" [attr.aria-label]="'Next month' | tr"><hx-icon name="chevron-right" [size]="14" /></button></div>
        <div class="mg">
          @for (w of names(); track $index) { <span>{{ w }}</span> }
          @for (d of cells(); track d.iso) {
            <button type="button" [class.out]="d.out" [class.now]="d.iso === today" [class.sel]="d.iso === m.day" [attr.aria-current]="d.iso === today ? 'date' : null"
                    (click)="pick(m, d.iso)">{{ d.n }}@if (d.dot) { <i></i> }</button>
          }
        </div>
      }
      @if (s.label) { <div class="sect">{{ s.label }}</div> }
      @for (i of s.items; track $index) {
        @if (i.link) {
          <a class="item" [class.active]="i.active" [style.padding-left.px]="10 + 20 * (i.depth ?? 0)" [routerLink]="i.link" [queryParams]="i.query" [attr.title]="i.label"
             [attr.aria-current]="i.active ? 'page' : null" (click)="left.emit()">
            <hx-icon [name]="i.icon || 'folder'" [size]="17" /><span>{{ i.label }}</span>
            @if (i.count) { <small>{{ i.count }}</small> }
          </a>
        } @else {
          <button type="button" class="item" [class.active]="i.active" [class.dim]="i.checked === false" [attr.role]="i.checked === undefined ? null : 'checkbox'"
                  [attr.aria-checked]="i.checked ?? null" [attr.title]="i.label" (click)="press(i)">
            @if (i.checked === undefined) { <hx-icon [name]="i.icon || 'folder'" [size]="17" /> }
            @else { <span class="tick" [class.on]="i.checked" [style.--c]="i.color || 'var(--accent)'">@if (i.checked) { <hx-icon name="check" [size]="12" /> }</span> }
            <span>{{ i.label }}</span>
            @if (i.count) { <small>{{ i.count }}</small> }
          </button>
        }
      }
    }`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 1px; }
    .sect { font: 600 11px var(--font-sans); color: var(--text-3); text-transform: uppercase; letter-spacing: .05em; padding: 14px 10px 4px; }
    .item { display: flex; align-items: center; gap: 10px; min-height: 36px; padding: 0 10px; border-radius: var(--radius-md); width: 100%; color: var(--text-2);
            font: 500 14px var(--font-sans); text-decoration: none; background: none; border: 0; cursor: pointer; text-align: left; white-space: nowrap; overflow: hidden; }
    .item span:not(.tick) { overflow: hidden; text-overflow: ellipsis; }
    a.item span { white-space: normal; line-height: 1.25; padding: 4px 0; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
    .item:hover { background: var(--surface-2); color: var(--text); }
    .item.active { background: var(--accent-soft); color: var(--text); font-weight: 600; } .item.dim { color: var(--text-3); }
    .item hx-icon { color: var(--text-3); flex-shrink: 0; } .item.active hx-icon { color: var(--accent); }
    small { margin-left: auto; color: var(--text-3); font-size: 12.5px; }
    .tick { width: 18px; height: 18px; border-radius: 6px; border: 1.5px solid var(--border-strong); display: grid; place-items: center; flex: none; }
    .tick.on { background: var(--c); border-color: var(--c); } .tick hx-icon { color: #fff; }
    .mh { display: flex; align-items: center; padding: 16px 4px 4px 10px; } .mh b { flex: 1; font: 600 11px var(--font-sans); color: var(--text-3); text-transform: uppercase; letter-spacing: .05em; }
    .mh button { width: 26px; height: 26px; display: grid; place-items: center; background: none; border: 0; border-radius: var(--radius-sm); color: var(--text-3); cursor: pointer; }
    .mh button:hover { background: var(--surface-2); color: var(--text); }
    .mg { display: grid; grid-template-columns: repeat(7, 1fr); padding: 0 2px; text-align: center; }
    .mg span { font-size: 11px; color: var(--text-3); padding: 4px 0; }
    .mg button { position: relative; height: 28px; background: none; border: 0; border-radius: 50%; font: 500 12.5px var(--font-sans); color: var(--text-2); cursor: pointer; padding: 0; width: 28px; justify-self: center; }
    .mg button:hover { background: var(--surface-2); } .mg .out { color: var(--text-3); opacity: .65; } .mg .sel { background: var(--accent-soft); color: var(--text); font-weight: 700; }
    .mg .now, .mg .now:hover { background: var(--accent); color: var(--accent-contrast); font-weight: 700; }
    .mg i { position: absolute; bottom: 2px; left: calc(50% - 2px); width: 4px; height: 4px; border-radius: 50%; background: var(--accent); } .mg .now i { background: currentColor; }
    :is(.item, .mh button, .mg button):focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
  `],
})
export class SideSectionsComponent {
  readonly plugins = inject(PluginsService);
  /** Something opened a page or chose a day: the phone's drawer closes. */
  readonly left = output<void>();
  readonly today = day(new Date());
  /** Months turned here without choosing a day; a new day chosen on the page brings its month back. */
  private readonly turned = signal<{ from: string; by: number }>({ from: '', by: 0 });
  private readonly month = computed(() => this.plugins.side().find(s => s.month)?.month);
  private readonly shown = computed(() => {
    const at = this.month()?.day ?? this.today, d = new Date(`${at.slice(0, 7)}-01T12:00:00`);
    if (this.turned().from === at) d.setMonth(d.getMonth() + this.turned().by);
    return d;
  });
  readonly title = computed(() => this.shown().toLocaleDateString(locale(), { month: 'long', year: 'numeric' }));
  readonly names = computed(() => Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(locale(), { weekday: 'narrow' })));
  readonly cells = computed(() => {
    const first = this.shown(), marked = new Set(this.month()?.marked ?? []), d = new Date(first);
    d.setDate(1 - ((first.getDay() + 6) % 7));
    const lead = (first.getDay() + 6) % 7, length = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    return Array.from({ length: Math.ceil((lead + length) / 7) * 7 }, () => {
      const cell = { iso: day(d), n: d.getDate(), out: d.getMonth() !== first.getMonth(), dot: marked.has(day(d)) };
      d.setDate(d.getDate() + 1);
      return cell;
    });
  });
  turn(n: number): void {
    const at = this.month()?.day ?? this.today;
    this.turned.update(t => ({ from: at, by: (t.from === at ? t.by : 0) + n }));
  }
  pick(m: SideMonth, iso: string): void { m.pick(iso); this.left.emit(); }
  press(i: SideLink): void { i.run?.(); if (i.checked === undefined) this.left.emit(); }
}
