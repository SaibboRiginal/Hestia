import { ChangeDetectionStrategy, Component, booleanAttribute, computed, input, model, output, signal } from '@angular/core';
import { IconComponent } from './icon.component';
import { SpinnerComponent } from './basics';
import { TrPipe } from '../core/i18n';

/**
 * The one field for a password, a key or a token on the pages of the site: the twin of the modules' `<hxk-secret>`
 * (webui-sdk `kit/secret.ts`), here because the page «Enter» works before the modules' kit is loaded.
 * What was typed stays as dots whatever the answer was: no page empties it (gate `check_secret_fields.py`).
 * `saved` = what the server tells of the one saved before: the last four characters, or «•».
 *
 * <hx-secret label="Key" [(value)]="key" [saved]="hint" [result]="'bad'" note="Not valid" (enter)="save()" />
 */
@Component({
  selector: 'hx-secret',
  imports: [IconComponent, SpinnerComponent, TrPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (label()) { <label class="l" [for]="id">{{ label() }}</label> }
    <div class="row">
      <div class="box">
        <input class="hx-input mono" [id]="id" [class.kept]="kept()" [type]="shown() ? 'text' : 'password'" [attr.name]="name() || null" [attr.autocomplete]="autocomplete()"
               autocapitalize="off" spellcheck="false" [attr.aria-label]="label() ? null : (ariaLabel() || placeholder())" [placeholder]="kept() ? dots() : placeholder()"
               [value]="value()" (input)="value.set($any($event.target).value)" (keydown.enter)="enter.emit()" />
        @if (value()) {
          <button type="button" class="eye" [attr.aria-pressed]="shown()" [attr.aria-label]="shown() ? ('Hide' | tr) : ('Show' | tr)" (click)="shown.set(!shown())">
            <hx-icon [name]="shown() ? 'eye-off' : 'eye'" [size]="17" /></button>
        }
      </div>
      <ng-content />
    </div>
    @if (result()) {
      <span class="res {{ result() }}" role="status">
        @if (result() === 'busy') { <hx-spinner [size]="15" /> } @else { <hx-icon [name]="result() === 'ok' ? 'check' : 'alert'" [size]="16" /> }
        {{ note() || (result() === 'ok' ? ('Saved' | tr) : '') }}</span>
    } @else if (kept()) { <span class="res"><hx-icon name="check" [size]="16" tone="success" /> {{ "Saved" | tr }}</span> }
    @if (hint()) { <span class="h">{{ hint() }}</span> }`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 5px; min-width: 0; text-align: left; }
    .l { font-size: 12.5px; font-weight: 500; color: var(--text-2); }
    .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .box { position: relative; flex: 1 1 220px; min-width: 0; }
    .box input { width: 100%; padding-right: 44px; }
    .box input.kept::placeholder { color: var(--text-2); opacity: 1; letter-spacing: .06em; }
    .eye { position: absolute; right: 2px; top: 50%; transform: translateY(-50%); display: grid; place-items: center; width: 38px; height: 34px;
           border: 0; background: none; color: var(--text-3); border-radius: var(--radius-sm); }
    .eye:hover { color: var(--text); }
    .eye:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
    .res { display: flex; gap: 6px; align-items: center; font-size: 13px; line-height: 1.45; color: var(--text-2); overflow-wrap: anywhere; }
    .res.ok { color: var(--success); } .res.bad { color: var(--danger); }
    .h { font-size: 12px; color: var(--text-3); }
  `],
})
export class SecretComponent {
  private static count = 0;
  readonly id = `hx-secret-${++SecretComponent.count}`;
  label = input('');
  ariaLabel = input('');
  name = input('');
  value = model('');
  saved = input<string | null | undefined>('');
  placeholder = input('');
  result = input<'' | 'busy' | 'ok' | 'bad'>('');
  note = input<string | null | undefined>('');
  hint = input<string | null | undefined>('');
  autocomplete = input('off');
  /** Shown from the start: a phrase made here has to be copied by its owner. */
  open = input(false, { transform: booleanAttribute });
  enter = output<void>();
  private touched = signal<boolean | null>(null);
  readonly shown = Object.assign(computed(() => this.touched() ?? this.open()), { set: (v: boolean) => this.touched.set(v) });
  readonly kept = computed(() => !this.value() && !!this.saved());
  readonly dots = computed(() => '••••••••' + (this.saved() === '•' ? '' : ` ${this.saved()}`));
}
