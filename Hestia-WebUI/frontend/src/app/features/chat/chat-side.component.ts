import { ChangeDetectionStrategy, Component, HostListener, computed, inject, input, model, output, signal } from '@angular/core';
import { Shows, ThinkingStep } from '../../models/chat.models';
import { ButtonComponent, IconComponent, ResizeHandleComponent, SegmentedComponent, ToastService, savedWidth } from '../../ui';
import { tr, TrPipe } from '../../core/i18n';
import { SettingsService, THINKING_DISPLAY_OPTIONS } from '../../services/settings.service';
import { apiError } from '../settings/central-settings.api';
import { ChatQuickSettingsComponent } from '../settings/chat-quick-settings.component';
import { ChatContextComponent } from './chat-context.component';
import { StepListComponent } from './thinking-steps.component';
import { AnswerThingsComponent, ThingsViewComponent, thingsOf } from './things.component';

export type SidePart = 'steps' | 'things' | 'context' | 'options';

/**
 * <hx-chat-side [steps]="…" [(look)]="thing" [part]="'steps'" (closed)="…" /> — the chat's side panel (from the bottom on
 * a phone): what the assistant did for an answer, what it found, how much of the context is used, the options of this
 * conversation. With `look` it shows one thing found, as the button under the answer opens it.
 */
@Component({
  selector: 'hx-chat-side',
  imports: [TrPipe, ButtonComponent, IconComponent, ResizeHandleComponent, SegmentedComponent, StepListComponent, ThingsViewComponent, AnswerThingsComponent, ChatContextComponent, ChatQuickSettingsComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="scrim" (click)="closed.emit()"></div>
    <aside class="hx-glass" [style.--w.px]="width()" [attr.aria-label]="'Details of the conversation' | tr">
      <hx-resize [(width)]="width" edge="left" [min]="300" [max]="720" [def]="370" key="chat-side" />
      <header>
        @if (look(); as x) {
          <button hx-btn variant="ghost" size="sm" icon="arrow-left" iconOnly [attr.aria-label]="'Back' | tr" (click)="look.set(null)"></button>
          <h2>{{ x.title }}@if (x.subtitle) { <small>{{ x.subtitle }}</small> }</h2>
        } @else { <h2>{{ "This conversation" | tr }}</h2> }
        <button hx-btn variant="ghost" size="sm" icon="x" iconOnly [attr.aria-label]="'Close' | tr" (click)="closed.emit()"></button>
      </header>
      <div class="body">
        @if (look(); as x) { <hx-things-view [x]="x" (left)="closed.emit()" /> }
        @else {
          <details [open]="part() !== 'context' && part() !== 'options'" >
            <summary><hx-icon name="list" [size]="16" />{{ "What it did" | tr }}<span>{{ steps().length || '' }}</span></summary>
            @if (steps().length) { <hx-step-list [steps]="steps()" (left)="closed.emit()" /> } @else { <p>{{ "For this answer nothing had to be looked for or done." | tr }}</p> }
            <div class="lvl"><span>{{ "In the answers show" | tr }}</span><hx-segmented [options]="levels" [value]="prefs.settings().thinkingDisplay" (changed)="show($event)" /></div>
          </details>
          @if (things().length) {
            <details open><summary><hx-icon name="grid" [size]="16" />{{ "What it found" | tr }}<span>{{ things().length }}</span></summary>
              <hx-answer-things class="in" [things]="things()" (look)="look.set($event)" /></details>
          }
          <details [open]="part() === 'context'"><summary><hx-icon name="brain" [size]="16" />{{ "Context and usage" | tr }}</summary><hx-chat-context (left)="closed.emit()" /></details>
          <details [open]="part() === 'options'"><summary><hx-icon name="settings" [size]="16" />{{ "Options of this conversation" | tr }}</summary><hx-chat-quick-settings (left)="closed.emit()" /></details>
        }
      </div>
    </aside>`,
  styles: [`
    :host { display: contents; } .scrim { display: none; }
    aside { position: relative; width: var(--w); flex: none; display: flex; flex-direction: column; min-height: 0; border-left: 1px solid var(--border); background: var(--surface); animation: in var(--dur) var(--ease); }
    @keyframes in { from { opacity: 0; transform: translateX(16px); } }
    header { display: flex; align-items: center; gap: 6px; min-height: 52px; padding: 10px 10px 6px 16px; }
    header:has(h2 ~ button ~ button) { padding-left: 8px; }
    h2 { flex: 1; min-width: 0; margin: 0; font-size: 16px; font-weight: 600; line-height: 1.3; } h2 small { display: block; font-size: 12.5px; font-weight: 400; color: var(--text-3); }
    .body { flex: 1; overflow-y: auto; padding: 4px 16px var(--foot-inset, 20px); }
    details { border-top: 1px solid var(--border); } details:first-child { border-top: 0; } details > :not(summary) { margin: 2px 0 16px; } details > hx-step-list { margin-inline: -10px !important; display: block; }
    summary { display: flex; align-items: center; gap: 9px; min-height: 46px; cursor: pointer; font-size: 14px; font-weight: 600; list-style: none; } summary::-webkit-details-marker { display: none; }
    summary::after { content: ''; width: 7px; height: 7px; margin: 0 4px 0 auto; border: solid var(--text-3); border-width: 0 1.8px 1.8px 0; transform: rotate(45deg) translate(-2px, -2px); transition: transform var(--dur); } details[open] > summary::after { transform: rotate(-135deg) translate(-2px, -2px); }
    summary hx-icon { color: var(--accent); } summary span { font-weight: 400; font-size: 12.5px; color: var(--text-3); }
    .lvl { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; color: var(--text-2); }
    p { margin: 0; font-size: 13.5px; color: var(--text-3); }
    @media (max-width: 860px) {
      .scrim { display: block; position: fixed; inset: 0; z-index: 870; background: var(--overlay); }
      aside { position: fixed; inset: auto 0 0; z-index: 880; width: auto; max-height: 82dvh; border: 1px solid var(--border-strong); border-bottom: 0; border-radius: 24px 24px 0 0; background: linear-gradient(var(--surface-float, var(--surface)), var(--surface-float, var(--surface))), var(--bg); box-shadow: var(--shadow-3); padding-bottom: env(safe-area-inset-bottom, 0px); animation-name: up; }
      aside::before { content: ''; width: 40px; height: 4px; margin: 9px auto 0; border-radius: 2px; background: var(--border-strong); flex: none; }
      @keyframes up { from { transform: translateY(40%); opacity: 0; } }
    }
    @media (prefers-reduced-motion: reduce) { aside { animation: none; } }
  `],
})
export class ChatSideComponent {
  readonly steps = input<ThinkingStep[]>([]);
  readonly part = input<SidePart>('steps');
  readonly look = model<Shows | null>(null);
  readonly closed = output<void>();
  readonly width = signal(savedWidth('chat-side', 370));
  readonly things = computed(() => thingsOf(this.steps()));

  readonly prefs = inject(SettingsService);
  private toast = inject(ToastService);
  /** How much every answer shows of what was done: the same choice as in the settings. */
  readonly levels = THINKING_DISPLAY_OPTIONS;
  async show(v: string): Promise<void> {
    try { await this.prefs.update({ thinkingDisplay: v }); } catch (e) { this.toast.error(apiError(e, tr('Saving failed'))); }
  }

  @HostListener('document:keydown.escape') onEsc(): void { this.closed.emit(); }
}
