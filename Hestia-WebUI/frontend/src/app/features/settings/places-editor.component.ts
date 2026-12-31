import { ChangeDetectionStrategy, Component, OnInit, effect, inject, input, output, signal, untracked } from '@angular/core';
import { ButtonComponent, IconComponent } from '../../ui';
import { CentralSettingsApi } from './central-settings.api';
import { tr, TrPipe } from '../../core/i18n';

export interface Place { id: string; name: string; address: string; kind: 'home' | 'work' | 'other'; icon?: string; lat?: number; lon?: number }

const KINDS: { value: Place['kind']; label: string; icon: string }[] = [
  { value: 'home', label: tr('Home'), icon: 'home' }, { value: 'work', label: tr('Work'), icon: 'briefcase' },
  { value: 'other', label: tr('Other'), icon: 'map-pin' },
];

/**
 * <hx-places-editor [key] [value] (commit)> — personal setting `themis.personal.places` (editor "places").
 * One row per place (name, city or address, kind). Exactly one Home: the default place for the weather.
 * After saving, each row shows what the weather service found for it (Themis → options_source on Hecate).
 */
@Component({
  selector: 'hx-places-editor',
  imports: [TrPipe, ButtonComponent, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (p of rows(); track $index; let i = $index) {
      <div class="row">
        <select class="hx-select kind" [disabled]="disabled()" [attr.aria-label]="('Type of ' | tr) + (p.name || ('place' | tr))"
                (change)="set(i, 'kind', $any($event.target).value)">
          @for (k of kinds; track k.value) { <option [value]="k.value" [selected]="k.value === p.kind">{{ k.label }}</option> }
        </select>
        <input class="hx-input name"  [placeholder]="'Name (e.g. Gym)' | tr" [value]="p.name" [disabled]="disabled()"
                [attr.aria-label]="'Place name' | tr" (input)="set(i, 'name', $any($event.target).value)" />
        <input class="hx-input addr"  [placeholder]="'City, or address with the city' | tr" [value]="p.address" [disabled]="disabled()"
                [attr.aria-label]="'City or address' | tr" (input)="set(i, 'address', $any($event.target).value)" />
        <button hx-btn variant="ghost" size="sm" icon="trash" iconOnly  [attr.aria-label]="'Remove place' | tr" [disabled]="disabled()"
                (click)="remove(i)"></button>
        @if (found()[p.id]; as f) {
          <div class="found" [class.bad]="!f.ok"><hx-icon [name]="f.ok ? 'map-pin' : 'alert'" [size]="13" [tone]="f.ok ? 'success' : 'warning'" /> {{ f.label }}</div>
        }
      </div>
    } @empty {
      <div class="hint">{{ "No places. Add at least Home: it's the default place for the weather." | tr }}</div>
    }
    <div class="bar">
      <button hx-btn variant="secondary" size="sm" icon="plus" [disabled]="disabled()" (click)="add()">{{ "Add place" | tr }}</button>
      @if (dirty()) { <button hx-btn variant="primary" size="sm" icon="check" [disabled]="disabled()" (click)="save()">{{ "Save places" | tr }}</button> }
      @if (error()) { <span class="err">{{ error() }}</span> }
    </div>`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
    .row { display: grid; grid-template-columns: 110px minmax(110px, 1fr) minmax(140px, 2fr) auto; gap: 6px; align-items: center; }
    .found { grid-column: 2 / -1; font-size: 12px; color: var(--text-3); display: inline-flex; gap: 4px; align-items: center; }
    .found.bad { color: var(--warning); }
    .bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .hint { font-size: 13px; color: var(--text-3); }
    .err { font-size: 12px; color: var(--danger); }
    @media (max-width: 640px) { .row { grid-template-columns: 1fr auto; } .row .kind, .row .addr { grid-column: 1 / -1; } .found { grid-column: 1 / -1; } }
  `],
})
export class PlacesEditorComponent implements OnInit {
  private api = inject(CentralSettingsApi);

  key = input.required<string>();
  value = input<unknown>([]);
  disabled = input(false);
  commit = output<Place[]>();

  readonly kinds = KINDS;
  readonly rows = signal<Place[]>([]);
  readonly dirty = signal(false);
  readonly error = signal('');
  readonly found = signal<Record<string, { ok: boolean; label: string }>>({});

  constructor() {
    effect(() => {
      const v = this.normalize(this.value());
      untracked(() => {
        if (this.dirty() && same(v) !== this.sent) return;     // typed and not saved (or refused): it stays here
        this.sent = '';
        this.dirty.set(false);
        this.rows.set(v);
      });
    });
  }

  /** What was sent to be saved: it is saved when the setting comes back equal. */
  private sent = '';

  ngOnInit() { void this.resolve(); }

  private normalize(v: unknown): Place[] {
    return (Array.isArray(v) ? v : []).filter(x => x && typeof x === 'object').map((x: any) => ({
      id: String(x.id || ''), name: String(x.name || ''), address: String(x.address || ''),
      kind: (['home', 'work', 'other'].includes(x.kind) ? x.kind : 'other') as Place['kind'],
      ...(x.icon ? { icon: String(x.icon) } : {}),                 // chosen on the map of the houses: kept
      ...(typeof x.lat === 'number' && typeof x.lon === 'number' ? { lat: x.lat, lon: x.lon } : {}),
    }));
  }

  set(i: number, field: 'name' | 'address' | 'kind', v: string) {
    this.rows.update(rs => rs.map((r, j) => {
      if (j === i) {
        const next = { ...r, [field]: v } as Place;
        if (field === 'address') { delete next.lat; delete next.lon; }
        return next;
      }
      // one Home only: choosing Home elsewhere turns the old one into Other
      return field === 'kind' && v === 'home' && r.kind === 'home' ? { ...r, kind: 'other' } : r;
    }));
    this.dirty.set(true);
  }

  add() {
    const hasHome = this.rows().some(r => r.kind === 'home');
    this.rows.update(rs => [...rs, { id: '', name: hasHome ? '' : tr('Home'), address: '', kind: hasHome ? 'other' : 'home' }]);
    this.dirty.set(true);
  }

  remove(i: number) { this.rows.update(rs => rs.filter((_, j) => j !== i)); this.dirty.set(true); }

  save() {
    const rows = this.rows().map(r => ({ ...r, name: r.name.trim(), address: r.address.trim() }))
      .filter(r => r.name || r.address);
    const names = rows.map(r => r.name.toLowerCase());
    if (names.some((n, i) => n && names.indexOf(n) !== i)) { this.error.set(tr('Two places with the same name')); return; }
    const used = new Set<string>();
    for (const r of rows) {
      let id = r.id || slug(r.name || r.address) || 'place';
      while (used.has(id)) id += '-2';
      used.add(id); r.id = id;
    }
    this.error.set('');
    this.rows.set(rows);
    this.sent = same(rows);
    if (this.sent === same(this.normalize(this.value()))) { this.sent = ''; this.dirty.set(false); return; }   // nothing changed
    this.commit.emit(rows);
    setTimeout(() => void this.resolve(), 1200);
  }

  async resolve() {
    try {
      const opts = await this.api.options(this.key());
      const out: Record<string, { ok: boolean; label: string }> = {};
      for (const o of opts) {
        const label = String(o.label || '');
        out[String(o.value)] = { ok: (o as { ok?: boolean }).ok ?? true, label: label || tr('not found') };
      }
      this.found.set(out);
    } catch { /* weather service away: rows stay without the check */ }
  }
}

const same = (rows: Place[]) => JSON.stringify(rows.map(r => [r.id, r.name, r.address, r.kind]));

function slug(s: string): string {
  return s.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
}
