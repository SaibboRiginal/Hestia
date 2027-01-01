import { ChangeDetectionStrategy, Component, Injectable, computed, effect, inject, output, signal, untracked } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { ChatService } from '../../services/chat.service';
import { SessionService } from '../../services/session.service';
import { ButtonComponent, IconComponent, SettingLinkComponent, ToastService } from '../../ui';
import { locale, tr, TrPipe } from '../../core/i18n';

interface ModelUsage {
  provider: string; model: string; calls: number; input_tokens: number; cached_tokens: number; output_tokens: number;
  cost_usd?: number; estimated?: boolean;
}
interface SessionUsage {
  calls?: number; input_tokens?: number; cached_tokens?: number; output_tokens?: number;
  cost_usd?: number; estimated?: boolean; last_prompt_tokens?: number; provider?: string; model?: string;
  by_model?: ModelUsage[];
}
interface Part { id: string; label: string; tokens: number; }
interface ContextStats {
  context_window: number;
  /** Always read from the provider, never set in Hestia: runtime (the local program) · service (declared by the
   *  cloud service) · floor (the program's own is too small) · provider (not declared: the usual value) ·
   *  default (not read yet). */
  window_source?: string;
  over_window?: boolean;
  breakdown?: Part[];
  breakdown_measured?: boolean;
  context_used_tokens: number;
  context_used_pct: number;
  context_measured: boolean;
  history_messages: number;
  compaction_available: boolean;
  active?: { provider: string; provider_label: string; model: string; billing: string; context_window: number };
  session_usage?: SessionUsage;
}

const WINDOW_SOURCE: Record<string, string> = {
  runtime: tr('read from the program that runs the model'),
  service: tr('declared by the service'),
  floor: tr('the local program set one too small: I use the minimum'),
  default: tr('not read by the local program yet: starting value'),
  provider: tr('the usual value of the service (it does not declare it)'),
};

/** 12345 → "12,3k" · 1048576 → "1,05M" */
export function tokens(n: number | undefined | null): string {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toLocaleString(locale(), { maximumFractionDigits: 2 })}M`;
  if (v >= 1000) return `${(v / 1000).toLocaleString(locale(), { maximumFractionDigits: 1 })}k`;
  return String(v);
}

/** How full the context window of the model in use is for THIS conversation, and what the conversation consumed (Oracle
 *  /api/chat/context via WebUI). Read again when an answer ends and when the conversation changes. */
@Injectable({ providedIn: 'root' })
export class ChatContextService {
  private http = inject(HttpClient);
  private chat = inject(ChatService);
  private session = inject(SessionService);

  readonly stats = signal<ContextStats | null>(null);
  readonly error = signal('');
  readonly pct = computed(() => Math.round(Math.min(100, this.stats()?.context_used_pct ?? 0)));
  /** The size of the window was really read: before that there is no percentage to show. */
  readonly known = computed(() => !!this.stats() && this.stats()!.window_source !== 'default');
  readonly dash = computed(() => { const c = 2 * Math.PI * 8; return `${(c * this.pct()) / 100} ${c}`; });
  readonly cachePct = computed(() => {
    const u = this.stats()?.session_usage;
    return u?.input_tokens ? Math.round((100 * (u.cached_tokens || 0)) / u.input_tokens) : 0;
  });
  /** Parts of the last prompt with their share of the WINDOW (the bar's free rest is the space left). */
  readonly parts = computed(() => {
    const s = this.stats();
    const win = Math.max(1, s?.context_window ?? 1);
    const rows = (s?.breakdown ?? []).filter(p => p.tokens > 0);
    const used = rows.reduce((n, p) => n + p.tokens, 0);
    const scale = used > win ? win / used : 1;             // over the window: the bar is full, never wider
    return rows.map(p => ({ ...p, share: (100 * p.tokens * scale) / win }));
  });
  readonly free = computed(() => Math.max(0, (this.stats()?.context_window ?? 0) - (this.stats()?.context_used_tokens ?? 0)));
  readonly windowSource = computed(() => WINDOW_SOURCE[this.stats()?.window_source ?? ''] ?? WINDOW_SOURCE['provider']);
  readonly measureNote = computed(() => {
    const s = this.stats();
    if (!s?.context_measured) return tr('Estimate: no call measured yet.');
    return s.breakdown_measured ? tr('Measured on the last call to the model.') : tr('Measured total; the breakdown is an estimate.');
  });
  readonly models = computed(() => this.stats()?.session_usage?.by_model ?? []);
  private wasStreaming = false;

  constructor() {
    effect(() => { this.session.sessionId(); untracked(() => void this.load()); });
    effect(() => { if (this.chat.lateAnswers()) untracked(() => void this.load()); });
    effect(() => {   // an answer just ended → new numbers
      const streaming = this.chat.isStreaming();
      if (this.wasStreaming && !streaming) untracked(() => void this.load());
      this.wasStreaming = streaming;
    });
  }

  async load(): Promise<void> {
    try {
      this.stats.set(await firstValueFrom(this.http.get<ContextStats>('/api/webui/chat/context')));
      this.error.set('');
    } catch {
      this.error.set(tr('Context not available now.'));
    }
  }
}

/** <hx-chat-gauge (press)="…" /> — the ring of the chat's header: how full the context is; it opens the side panel. */
@Component({
  selector: 'hx-chat-gauge',
  imports: [TrPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button class="gauge" [class.warn]="ctx.pct() >= 70" [class.full]="ctx.pct() >= 90" (click)="press.emit()"
            [title]="ctx.known() ? ('Context: ' | tr) + ctx.pct() + ('% of ' | tr) + fmt(ctx.stats()!.context_window) + (' tokens' | tr) : ('Context' | tr)"
            [attr.aria-label]="'Context and usage' | tr">
      <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
        <circle cx="10" cy="10" r="8" class="bg" />
        <circle cx="10" cy="10" r="8" class="fg" [attr.stroke-dasharray]="ctx.dash()" transform="rotate(-90 10 10)" />
      </svg>
      <span>{{ ctx.known() ? ctx.pct() + '%' : '—' }}</span>
    </button>`,
  styles: [`
    :host { display: inline-flex; }
    .gauge { display: inline-flex; align-items: center; gap: 5px; height: 30px; padding: 0 8px; border-radius: var(--radius-full); font-size: 12.5px; color: var(--text-3); }
    .gauge:hover { background: var(--surface-2); color: var(--text-2); }
    .bg { fill: none; stroke: var(--border-strong); stroke-width: 2.5; }
    .fg { fill: none; stroke: var(--accent); stroke-width: 2.5; stroke-linecap: round; transition: stroke-dasharray var(--dur); }
    .gauge.warn .fg { stroke: var(--warning); }
    .gauge.full .fg { stroke: var(--danger); }
  `],
})
export class ChatGaugeComponent {
  readonly ctx = inject(ChatContextService);
  readonly press = output<void>();
  readonly fmt = tokens;
}

/** <hx-chat-context /> — the numbers of this conversation, in the side panel of the chat. */
@Component({
  selector: 'hx-chat-context',
  imports: [TrPipe, ButtonComponent, IconComponent, SettingLinkComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
      <div class="pop">
        @if (ctx.stats(); as s) {
          @if (s.active; as a) {
            <div class="prov">
              <b>{{ a.provider_label }}</b><span class="model">{{ a.model }}</span>
              <span class="hx-grow"></span>
              <hx-setting-link module="oracle"  [title]="'Change the model that answers' | tr" (go)="left.emit()" />
              @if (a.billing) { <span class="bill">{{ a.billing }}</span> }
            </div>
          }
          <div class="sec">
            <div class="row"><span>{{ "Context" | tr }}</span><b>{{ fmt(s.context_used_tokens) }}@if (ctx.known()) { / {{ fmt(s.context_window) }} · {{ ctx.pct() }}% }</b></div>
            <div class="bar" role="img" [attr.aria-label]="('Context used: ' | tr) + ctx.pct() + '%'">
              @for (p of ctx.parts(); track p.id) { <i [attr.data-part]="p.id" [style.width.%]="p.share" [title]="p.label + ': ' + fmt(p.tokens)"></i> }
            </div>
            <div class="note win">
              <span>{{ 'Window:' | tr }} {{ ctx.windowSource() }}</span>
            </div>
            @if (s.over_window) {
              <div class="over"><hx-icon name="alert" [size]="14" />
                <span>{{ "The prompt is bigger than the window: the model loses part of it. Raise the window in the local program, or compact." | tr }}</span></div>
            }
            <div class="grid legend">
              @for (p of ctx.parts(); track p.id) {
                <span><i class="dot" [attr.data-part]="p.id"></i>{{ p.label }}@if (p.id === 'history') { · {{ s.history_messages }} msg }</span><span>{{ fmt(p.tokens) }}</span>
              }
              <span><i class="dot" data-part="free"></i>{{ "Free space" | tr }}</span><span>{{ fmt(ctx.free()) }}</span>
            </div>
            <div class="note">{{ ctx.measureNote() }}</div>
          </div>
          <div class="sec">
            <div class="row"><span>{{ "Usage of this conversation" | tr }}</span></div>
            @if (s.session_usage?.calls) {
              <div class="grid">
                <span>{{ "Calls to the model" | tr }}</span><span>{{ s.session_usage!.calls }}</span>
                <span>{{ "Input tokens" | tr }}</span><span>{{ fmt(s.session_usage!.input_tokens) }}</span>
                <span>{{ "· of which from cache" | tr }}</span><span>{{ fmt(s.session_usage!.cached_tokens) }} ({{ ctx.cachePct() }}%)</span>
                <span>{{ "Generated tokens" | tr }}</span><span>{{ fmt(s.session_usage!.output_tokens) }}</span>
                @if (s.session_usage!.cost_usd) {
                  <span>{{ s.active?.provider === 'claude_cli' ? ('API equivalent' | tr) : ('Cost' | tr) }}</span><span>$ {{ s.session_usage!.cost_usd!.toFixed(4) }}</span>
                }
              </div>
              @if (ctx.models().length > 1 || (ctx.models().length === 1 && ctx.models()[0].estimated)) {
                <div class="models">
                  @for (m of ctx.models(); track m.provider + m.model) {
                    <div class="mrow"><span class="model">{{ m.model }}</span>
                      <span>{{ m.calls === 1 ? ('1 call' | tr) : ('{0} calls' | tr: m.calls) }} · {{ fmt(m.input_tokens) }}@if (m.estimated) { <em  [title]="'The local program doesn\\'t say how much prompt it reused: input and cache are computed from the text length' | tr"> {{ "estimated" | tr }}</em> }</span></div>
                  }
                </div>
              }
            } @else {
              <div class="note">{{ "No call recorded since the last restart." | tr }}</div>
            }
          </div>
          <div class="acts">
            <button hx-btn size="sm" variant="ghost" icon="refresh" (click)="ctx.load()">{{ "Refresh" | tr }}</button>
            <button hx-btn size="sm" [disabled]="!s.compaction_available || compacting()" (click)="compact()"
                     [title]="'Summarises the oldest messages and frees context' | tr">{{ compacting() ? ('Compacting…' | tr) : ('f::Compact' | tr) }}</button>
          </div>
        } @else {
          <div class="note">{{ ctx.error() || ('Loading…' | tr) }}</div>
        }
      </div>`,
  styles: [`
    .pop { display: flex; flex-direction: column; gap: 12px; font-size: 13px; }
    .prov { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; }
    .prov b { font-weight: 600; }
    .model { color: var(--text-2); font-family: var(--font-mono); font-size: 12px; }
    .bill { width: 100%; font-size: 12px; color: var(--text-3); }
    .hx-grow { flex: 1; }
    .sec { display: flex; flex-direction: column; gap: 6px; }
    .row { display: flex; justify-content: space-between; gap: 8px; color: var(--text-2); }
    .row b { font-weight: 600; color: var(--text); }
    .bar { display: flex; height: 8px; border-radius: 4px; background: var(--surface-2); overflow: hidden; }
    .bar i { display: block; height: 100%; min-width: 2px; }
    [data-part=system] { background: var(--info); }
    [data-part=tools] { background: var(--accent); }
    [data-part=history] { background: var(--success); }
    [data-part=message] { background: var(--warning); }
    [data-part=results] { background: color-mix(in srgb, var(--accent) 45%, var(--info)); }
    [data-part=other] { background: var(--text-3); }
    [data-part=free] { background: var(--surface-3, var(--surface-2)); box-shadow: inset 0 0 0 1px var(--border-strong); }
    .dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 6px; }
    .legend span:nth-child(odd) { display: flex; align-items: center; }
    .win { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
    .over { display: flex; gap: 6px; align-items: flex-start; padding: 7px 9px; border-radius: var(--radius-sm);
            background: color-mix(in srgb, var(--danger) 12%, transparent); color: var(--text); font-size: 12px; line-height: 1.35; }
    .over hx-icon { color: var(--danger); flex-shrink: 0; margin-top: 1px; }
    .models { display: flex; flex-direction: column; gap: 3px; padding-top: 5px; border-top: 1px solid var(--border); font-size: 12px; color: var(--text-2); }
    .mrow { display: flex; justify-content: space-between; gap: 8px; }
    .mrow em { font-style: normal; color: var(--text-3); }
    .grid { display: grid; grid-template-columns: 1fr auto; gap: 3px 12px; color: var(--text-2); font-size: 12.5px; }
    .grid span:nth-child(even) { text-align: right; color: var(--text); font-variant-numeric: tabular-nums; }
    .note { font-size: 11.5px; color: var(--text-3); }
    .acts { display: flex; justify-content: flex-end; gap: 6px; }
  `],
})
export class ChatContextComponent {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  readonly ctx = inject(ChatContextService);
  readonly compacting = signal(false);
  /** Gone to another page (a setting). */
  readonly left = output<void>();
  readonly fmt = tokens;

  async compact() {
    this.compacting.set(true);
    try {
      await firstValueFrom(this.http.post('/api/webui/chat/compact', {}));
      this.toast.success(tr('Conversation compacted'));
      await this.ctx.load();
    } catch {
      this.toast.error(tr('Compaction failed'));
    } finally {
      this.compacting.set(false);
    }
  }
}
