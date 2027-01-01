import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { ThinkingStep } from '../../models/chat.models';
import { IconComponent } from '../../ui';
import { locale, tr, TrPipe } from '../../core/i18n';
import { ThingsViewComponent } from './things.component';

const time = (ms: number | undefined) => !ms ? '' : ms < 950 ? `${Math.round(ms)} ms` : `${(ms / 1000).toLocaleString(locale(), { maximumFractionDigits: ms < 9500 ? 1 : 0 })} s`;

/** The words for what is most often asked to a tool; any other name is shown only at the most detailed level. */
const ASKED: Record<string, string> = {
  query: tr('asked::Searched'), text: tr('asked::Text'), title: tr('asked::Title'), name: tr('asked::Name'), date: tr('asked::Day'), day: tr('asked::Day'), when: tr('asked::When'),
  date_from: tr('asked::From'), start: tr('asked::From'), from: tr('asked::From'), date_to: tr('asked::To'), end: tr('asked::To'), to: tr('asked::To'), days: tr('asked::Days'), limit: tr('asked::At most'),
  city: tr('asked::Town'), place: tr('asked::Place'), address: tr('asked::Address'), category: tr('asked::Kind'), status: tr('asked::State'), amount: tr('asked::Amount'), price_max: tr('asked::Up to'), max_price: tr('asked::Up to'), min_price: tr('asked::Starting from'),
};

/** <hx-step-list [steps]="…" [full]="true" /> — what the assistant did, one line each; a line opens on what was asked,
 *  what came back and how long it took. `full` = all open, with the answer as the model read it. */
@Component({
  selector: 'hx-step-list',
  imports: [TrPipe, IconComponent, ThingsViewComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <ol>
      @for (s of steps(); track s.stepNumber) {
        <li [attr.data-type]="s.type" [class.bad]="s.type === 'tool_result' && !s.metadata?.ok">
          <button type="button" (click)="toggle(s)" [attr.aria-expanded]="isOpen(s)">
            <hx-icon [name]="s.type === 'reasoning' ? 'brain' : s.type === 'tool_call' ? 'zap' : !s.metadata?.ok ? 'alert' : s.metadata?.writes ? 'edit' : 'check'" [size]="16" />
            <span class="t"><b>{{ name(s) }}</b>@if (outcome(s); as o) { <small>{{ o }}</small> }</span>
            <em>{{ s.type === 'tool_call' ? ('in progress' | tr) : took(s) }}</em>
            @if (can(s)) { <hx-icon class="ch" [name]="isOpen(s) ? 'chevron-up' : 'chevron-down'" [size]="14" /> }
          </button>
          @if (isOpen(s) && can(s)) {
            <div class="in">
              @if (s.type === 'reasoning') { <p class="think">{{ s.content }}</p> }
              @if (asked(s).length) {
                <h5>{{ "What was asked" | tr }}</h5>
                <dl>@for (a of asked(s); track a[0]) { <div>@if (a[0]) { <dt>{{ a[0] }}</dt> }<dd>{{ a[1] }}</dd></div> }</dl>
              }
              @if (s.metadata?.shows; as x) { <h5>{{ "What came back" | tr }}</h5><hx-things-view [x]="x" [small]="true" (left)="left.emit()" /> }
              @if (s.metadata?.result; as r) {
                <details [open]="full() && !s.metadata?.shows"><summary>{{ "The whole answer" | tr }}</summary><pre>{{ r }}</pre></details>
              }
            </div>
          }
        </li>
      }
    </ol>`,
  styles: [`
    :host { display: block; }
    ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 1px; }
    li { border-radius: var(--radius-md); } li:has([aria-expanded=true]) { background: color-mix(in srgb, var(--surface-2) 55%, transparent); }
    button { display: flex; align-items: flex-start; gap: 10px; width: 100%; min-height: 40px; padding: 8px 10px; text-align: left; font-size: 14px; border-radius: var(--radius-md); color: var(--text); }
    button:hover { background: var(--surface-2); }
    button > hx-icon { margin-top: 2px; flex: none; color: var(--success); } [data-type=reasoning] > button > hx-icon { color: var(--info, var(--accent)); } [data-type=tool_call] > button > hx-icon { color: var(--accent); animation: hx-pulse 1.2s infinite; }
    .bad > button > hx-icon { color: var(--danger) !important; } button > .ch { color: var(--text-3) !important; margin-top: 3px; }
    .t { flex: 1; min-width: 0; } b { font-weight: 500; } small { display: block; margin-top: 1px; font-size: 12.5px; color: var(--text-3); overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
    em { font-style: normal; font-size: 12.5px; color: var(--text-3); white-space: nowrap; margin-top: 1px; font-variant-numeric: tabular-nums; }
    .in { padding: 0 12px 12px 36px; display: flex; flex-direction: column; gap: 6px; font-size: 13.5px; }
    h5 { margin: 4px 0 0; font-size: 12px; font-weight: 600; color: var(--text-3); }
    .think { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--text-2); line-height: 1.5; }
    dl { margin: 0; display: grid; gap: 3px; } dl div { display: flex; flex-wrap: wrap; gap: 0 8px; } dt { color: var(--text-3); } dd { margin: 0; color: var(--text); overflow-wrap: anywhere; }
    summary { cursor: pointer; font-size: 12.5px; color: var(--text-3); padding: 4px 0; } summary:hover { color: var(--text); }
    pre { margin: 4px 0 0; padding: 10px; max-height: 260px; overflow: auto; font-size: 12px; line-height: 1.5; white-space: pre-wrap; overflow-wrap: anywhere; border-radius: var(--radius-md); background: var(--surface-2); color: var(--text-2); }
    @media (prefers-reduced-motion: reduce) { button > hx-icon { animation: none !important; } }
  `],
})
export class StepListComponent {
  readonly steps = input.required<ThinkingStep[]>();
  readonly full = input(false);
  /** A page of the site was opened from a step. */
  readonly left = output<void>();
  /** Lines the owner opened or closed by hand: that wins over `full`. */
  private touched = signal<Record<number, boolean>>({});

  isOpen(s: ThinkingStep): boolean { return this.touched()[s.stepNumber] ?? this.full(); }
  toggle(s: ThinkingStep): void { const now = this.isOpen(s); this.touched.update(t => ({ ...t, [s.stepNumber]: !now })); }

  name(s: ThinkingStep): string { return s.type === 'reasoning' ? tr('Reasoned') : s.title || tr('Tool'); }
  took(s: ThinkingStep): string { return time(s.metadata?.duration_ms); }
  asked(s: ThinkingStep): [string, string][] {
    return Object.entries(s.metadata?.asked ?? {}).map(([k, v]) => [ASKED[k] ?? (this.full() ? k.replace(/_/g, ' ') : ''), v === 'true' ? tr('Yes') : v === 'false' ? tr('No') : v]);
  }
  can(s: ThinkingStep): boolean { return s.type === 'reasoning' ? s.content.length > 90 || s.content.includes('\n') || this.full() : !!(this.asked(s).length || s.metadata?.shows || s.metadata?.result); }

  /** How it went, in a line: what it found, or the first words of a thought. */
  outcome(s: ThinkingStep): string {
    if (s.type === 'reasoning') return this.isOpen(s) && this.can(s) ? '' : s.content.split('\n')[0];
    const m = s.metadata;
    if (s.type === 'tool_call' || !m) return '';
    if (!m.ok) return tr('It did not work');
    if (m.shows) return [m.shows.title, m.shows.subtitle].filter(Boolean).join(' · ');
    const n = m.result_count ?? 0;
    return n > 1 ? tr('{0} results', n) : '';
  }
}

/**
 * <chat-thinking [steps] [live] [display] (aside)="…" /> — the line above an answer that says what the assistant did, in
 * plain words, with its steps under it. `display` (Settings → what it did): simple = the line alone · steps = the list
 * open · full = everything open. A click always wins. `aside` = the small button that opens the same steps in the side
 * panel, with the context and the rest.
 */
@Component({
  selector: 'chat-thinking',
  imports: [TrPipe, IconComponent, StepListComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="line">
      <button type="button" class="toggle" (click)="hand.set(!open())" [attr.aria-expanded]="open()">
        <hx-icon [name]="live() ? 'sparkle' : failed() ? 'alert' : 'check'" [size]="15" [class.pulse]="live()" />
        <span>{{ title() }}</span>
        <hx-icon [name]="open() ? 'chevron-up' : 'chevron-down'" [size]="14" />
      </button>
      @if (panel()) { <button type="button" class="side" (click)="aside.emit()" [title]="'Open at the side' | tr" [attr.aria-label]="'Open at the side what it did, the context and the rest' | tr"><hx-icon name="sidebar-right" [size]="16" /></button> }
    </div>
    @if (open()) { <div class="box"><hx-step-list [steps]="steps()" [full]="display() === 'full'" /></div> }`,
  styles: [`
    :host { display: block; margin-bottom: 10px; }
    .line { display: flex; align-items: center; gap: 4px; }
    .toggle { display: inline-flex; align-items: center; gap: 8px; min-height: 34px; min-width: 0; padding: 4px 12px; border-radius: var(--radius-full); background: var(--surface-2); font-size: 13.5px; color: var(--text-2); text-align: left; }
    .toggle span { overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
    .toggle:hover { color: var(--text); background: var(--surface-3, var(--surface-2)); } .toggle hx-icon { flex: none; } .toggle > hx-icon:first-child { color: var(--accent); }
    .side { width: 34px; height: 34px; flex: none; display: grid; place-items: center; border-radius: 50%; color: var(--text-3); } .side:hover { background: var(--surface-2); color: var(--text); }
    .pulse { animation: hx-pulse 1.2s infinite; }
    .box { margin-top: 8px; padding: 5px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: color-mix(in srgb, var(--surface) 60%, transparent); }
    @media (prefers-reduced-motion: reduce) { .pulse { animation: none; } }
  `],
})
export class ThinkingStepsComponent {
  readonly steps = input.required<ThinkingStep[]>();
  readonly live = input(false);
  /** simple | steps | full. */
  readonly display = input<string>('simple');
  /** The page has the side panel. */
  readonly panel = input(false);
  readonly aside = output<void>();
  /** Opened or closed by hand. */
  readonly hand = signal<boolean | null>(null);
  readonly open = computed(() => this.hand() ?? this.display() !== 'simple');

  private tools = computed(() => this.steps().filter(s => s.type !== 'reasoning'));
  readonly failed = computed(() => this.tools().length > 0 && this.tools().every(s => s.type === 'tool_result' && !s.metadata?.ok));

  /** «Search houses, Agenda and 1 more»: the names people use; only a thought = «Reasoned». */
  readonly title = computed(() => {
    const now = this.tools().find(s => s.type === 'tool_call');
    if (this.live()) return now ? `${now.title || tr('Tool')}…` : tr('alt2::Thinking…');
    const names = [...new Set(this.tools().map(s => s.title || tr('Tool')))];
    if (!names.length) return tr('Reasoned before answering');
    const rest = names.length - 2;
    return rest > 0 ? tr('{0}, {1} and {2} more', names[0], names[1], rest) : names.join(', ');
  });
}
