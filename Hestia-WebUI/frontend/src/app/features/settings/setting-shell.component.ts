import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

/** The first sentence of a help, when it is short enough to be read at a glance. */
export function firstWords(help: string): string {
  const first = /^.*?[.;](?=\s|$)/s.exec(help)?.[0] ?? help;
  return first.length <= 90 ? first.replace(/[;.]$/, '') : '';
}

/**
 * <hx-setting-shell label help [wide]> control </hx-setting-shell> — the same row as <hx-setting>
 * (label + help on the left, control on the right) for settings that live in this client
 * (theme, notices…), so Personal and System look and read the same. `wide` puts the control
 * under the label (theme cards, long text).
 */
@Component({
  selector: 'hx-setting-shell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="meta">
      <div class="lbl"><span>{{ label() }}</span><ng-content select="[badge]" /></div>
      @if (shown(); as h) { <div class="help" [attr.title]="brief() ? help() : null">{{ h }}</div> }
    </div>
    <div class="ctl"><ng-content /></div>`,
  styles: [`
    :host { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 344px); gap: 6px 14px; align-items: center;
            padding: 12px 0; border-bottom: 1px solid var(--border); }
    :host(:last-child) { border-bottom: 0; }
    :host(.wide) { grid-template-columns: minmax(0, 1fr); }
    :host(.wide) .ctl { grid-column: 1; }
    .ctl { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; min-width: 0; }
    :host(.wide) .ctl { justify-content: flex-start; }
    .lbl { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 14px; color: var(--text); font-weight: 500; }
    .help { font-size: 12.5px; color: var(--text-3); margin-top: 3px; line-height: 1.4; }
    @container (max-width: 640px) { :host(:not(.wide)) { grid-template-columns: minmax(0, 1fr) minmax(0, 52%); } }
    @container (max-width: 340px) { :host(:not(.wide)) { grid-template-columns: minmax(0, 1fr); } .ctl { justify-content: flex-start; } }
  `],
  host: { '[class.wide]': 'wide()' },
})
export class SettingShellComponent {
  label = input.required<string>();
  help = input('');
  wide = input(false);
  /** Only the first words of the help (the cards of the first page); the rest is its tooltip. */
  brief = input(false);
  readonly shown = computed(() => this.brief() ? firstWords(this.help()) : this.help());
}
