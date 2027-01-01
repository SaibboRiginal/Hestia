import { HttpClient } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, effect, inject, input, model, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { CentralSettingsApi, apiError } from '../settings/central-settings.api';
import { SessionService } from '../../services/session.service';
import { ChatService } from '../../services/chat.service';
import { IconComponent, PopoverComponent, SegmentedComponent, SpinnerComponent, ToastService } from '../../ui';
import { tr, TrPipe } from '../../core/i18n';

const MODE = 'oracle.chat.mode', MODEL = 'oracle.chat.model', LEVEL = 'oracle.chat.thinking';

/** How the assistant works through a question (Oracle's setting oracle.chat.mode), beside the model and its level. */
export const CHAT_MODES = [
  { value: 'auto', label: tr('Auto'), help: tr('{assistant} decides: quick answer or reasoned with the tools.') },
  { value: 'quick', label: tr('Quick'), help: tr('A single answer, no tools. The fastest.') },
  { value: 'thinking', label: tr('Thoughtful'), help: tr('Always reasons and uses the tools before answering.') },
  { value: 'cot', label: 'CoT', help: tr('Deep step by step reasoning, with the steps at the bottom. Slower.') },
];

interface Brain { id: string; label: string; service: string; available: boolean; detail: string; until: string; busy: boolean; levels: string[]; }
interface Brains { models: Brain[]; pick: { model: string; level: string; id: string }; automatic: string; now: string; level_labels: Record<string, string>; }

/**
 * <hx-chat-brain [(mode)]="mode" [session]="…" /> — one button of the writing bar: who answers and how much they
 * reason, for THIS conversation only. The model picked goes first in the owner's order, the others stay behind it; only
 * the models already set up are offered, each with the levels it really has.
 */
@Component({
  selector: 'hx-chat-brain',
  imports: [TrPipe, RouterLink, IconComponent, PopoverComponent, SegmentedComponent, SpinnerComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button type="button" class="pick" [class.mine]="chosen()" (mousedown)="$event.stopPropagation()" (click)="toggle($event)" aria-haspopup="dialog" [attr.aria-expanded]="open()"
            [title]="'Who answers and how much they reason' | tr" [attr.aria-label]="('Who answers and how much they reason' | tr) + ': ' + (name() || ('Automatic' | tr)) + ' ' + levelName()">
      <hx-icon name="sparkle" [size]="15" /><span class="n">{{ name() || ('Automatic' | tr) }}</span>@if (levelName()) { <span class="l">{{ levelName() }}</span> }<hx-icon name="chevron-down" [size]="13" />
    </button>
    <hx-popover [open]="open()" [anchor]="anchor()" [width]="330" (closed)="open.set(false)">
      @if (data(); as d) {
        <div class="pop">
          <h3>{{ "Who answers" | tr }}</h3>
          <div class="list" role="listbox" [attr.aria-label]="'Who answers' | tr">
            <button type="button" class="opt" role="option" [attr.aria-selected]="!d.pick.id" [class.on]="!d.pick.id" (click)="pickModel('')">
              <span><b>{{ "Automatic" | tr }}</b><small>{{ "In your order" | tr }}@if (label(d.automatic); as n) {: {{ n }}}</small></span>
              @if (!d.pick.id) { <hx-icon name="check" [size]="16" /> }
            </button>
            @for (m of d.models; track m.id) {
              <button type="button" class="opt" role="option" [attr.aria-selected]="m.id === d.pick.id" [class.on]="m.id === d.pick.id" [class.off]="!m.available" (click)="pickModel(m.id)">
                <span><b>{{ m.label }}</b><small>{{ m.service }}@if (!m.available && m.detail) { · {{ m.detail }} } @else if (m.busy) { · {{ "busy now" | tr }} }</small></span>
                @if (m.id === d.pick.id) { <hx-icon name="check" [size]="16" /> }
              </button>
            }
          </div>
          <h3 id="hx-lv">{{ "How much it reasons" | tr }}</h3>
          @if (levels().length) {
            <div class="lv" role="radiogroup" aria-labelledby="hx-lv">
              <button type="button" role="radio" class="auto" [attr.aria-checked]="!level()" [class.cur]="!level()" (click)="pickLevel('')">{{ "Auto" | tr }}</button>
              @for (v of levels(); track v; let i = $index) {
                <button type="button" role="radio" [attr.aria-checked]="v === level()" [class.cur]="v === level()" [class.f]="i <= at()" (click)="pickLevel(v)">{{ d.level_labels[v] || v }}</button>
              }
            </div>
          } @else { <p class="no">{{ "This model decides by itself: it has no levels." | tr }}</p> }
          <h3>{{ "How it works on it" | tr }}</h3>
          <hx-segmented [options]="modes" [value]="mode()" (changed)="pickMode($event)" />
          <p class="no">{{ modeHelp() }}</p>
          <div class="foot"><span>{{ "Applies to this conversation" | tr }}</span><a routerLink="/p/oracle/models" (click)="open.set(false)">{{ "Your models" | tr }}</a></div>
        </div>
      } @else { <div class="wait">@if (failed()) { {{ failed() }} } @else { <hx-spinner [size]="18" /> }</div> }
    </hx-popover>`,
  styles: [`
    :host { display: inline-flex; min-width: 0; }
    .pick { display: inline-flex; align-items: center; gap: 6px; height: 36px; padding: 0 11px; border-radius: var(--radius-full); min-width: 0;
            font-size: 13.5px; color: var(--text-2); border: 1px solid var(--border); white-space: nowrap; }
    .pick:hover, .pick[aria-expanded=true] { background: var(--surface-2); color: var(--text); }
    .pick.mine > hx-icon:first-child { color: var(--accent); } .pick hx-icon { flex: none; }
    .n { overflow: hidden; text-overflow: ellipsis; } .l { color: var(--text-3); }
    .pop { padding: 12px 10px 10px; display: flex; flex-direction: column; gap: 8px; }
    h3 { margin: 2px 6px 0; font-size: 12.5px; font-weight: 600; color: var(--text-3); }
    .list { display: flex; flex-direction: column; gap: 2px; max-height: 262px; overflow-y: auto; }
    .opt { display: flex; align-items: center; gap: 10px; min-height: 44px; padding: 7px 10px; border-radius: var(--radius-md); text-align: left; }
    .opt:hover { background: var(--surface-2); } .opt.on { background: var(--surface-3, var(--surface-2)); } .opt.off { opacity: .6; }
    .opt span { flex: 1; min-width: 0; } .opt b { display: block; font-weight: 600; font-size: 14px; } .opt small { display: block; font-size: 12px; color: var(--text-3); }
    .opt hx-icon { color: var(--accent); flex: none; }
    .lv { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 4px; padding: 0 4px; }
    .lv button { display: grid; gap: 6px; padding: 8px 1px 6px; font-size: 11.5px; color: var(--text-3); text-align: center; border-radius: var(--radius-sm); min-width: 0; line-height: 1.15; align-content: start; }
    .lv button::before { content: ''; height: 9px; border-radius: 6px; background: var(--surface-3, var(--border)); transition: background var(--dur); }
    .lv .f::before, .lv .auto.cur::before { background: var(--accent); } .lv button:hover::before { box-shadow: 0 0 0 1px var(--accent); }
    .lv .cur { color: var(--text); font-weight: 600; }
    hx-segmented { align-self: stretch; margin: 0 4px; }
    .no { margin: 0 6px; font-size: 12px; line-height: 1.4; color: var(--text-3); }
    .foot { display: flex; justify-content: space-between; gap: 10px; margin: 4px 6px 0; padding-top: 9px; border-top: 1px solid var(--border); font-size: 12px; color: var(--text-3); } .foot a { color: var(--accent); text-decoration: none; }
    .wait { padding: 26px; display: grid; place-items: center; text-align: center; font-size: 13px; color: var(--text-3); }
  `],
})
export class ChatBrainComponent {
  private http = inject(HttpClient);
  private api = inject(CentralSettingsApi);
  private mine = inject(SessionService);
  private chat = inject(ChatService);
  private toast = inject(ToastService);

  readonly mode = model('auto');
  /** The conversation of a page; empty = the one of the chat. */
  readonly session = input('');
  readonly modes = CHAT_MODES.map(({ value, label, help }) => ({ value, label, title: help }));
  readonly data = signal<Brains | null>(null);
  readonly failed = signal('');
  readonly open = signal(false);
  readonly anchor = signal<DOMRect | null>(null);

  readonly level = computed(() => this.data()?.pick.level ?? '');
  readonly chosen = computed(() => !!(this.data()?.pick.id || this.level()));
  private who = computed(() => this.data()?.pick.id || this.data()?.automatic || '');
  readonly levels = computed(() => this.data()?.models.find(m => m.id === this.who())?.levels ?? []);
  readonly at = computed(() => this.levels().indexOf(this.level()));
  readonly name = computed(() => this.label(this.data()?.pick.id ?? ''));
  readonly levelName = computed(() => this.data()?.level_labels[this.level()] ?? '');
  readonly modeHelp = computed(() => CHAT_MODES.find(m => m.value === this.mode())?.help ?? '');

  private asked = 0;
  private wasBusy = false;

  constructor() {
    // Another conversation: its own model, level and way of working.
    effect(() => { this.session() || this.mine.sessionId(); untracked(() => { void this.load(); void this.loadMode(); }); });
    effect(() => {                                    // an answer ended: who is available may have changed
      const busy = this.chat.isStreaming();
      if (this.wasBusy && !busy && untracked(() => this.open())) untracked(() => void this.load());
      this.wasBusy = busy;
    });
  }

  label(id: string): string { return this.data()?.models.find(m => m.id === id)?.label ?? ''; }

  private async load(): Promise<void> {
    const n = ++this.asked, own = this.session();
    try {
      const d = await firstValueFrom(this.http.get<Brains>('/api/webui/chat/models', own ? { params: { session_id: own } } : {}));
      if (n === this.asked && d?.models) { this.data.set(d); this.failed.set(''); }
    } catch { if (n === this.asked) this.failed.set(tr('I can\'t read the models now.')); }
  }

  private async loadMode(): Promise<void> {
    try {
      const v = (await this.api.items('oracle')).items.find(i => i.key === MODE)?.value;
      if (typeof v === 'string' && CHAT_MODES.some(m => m.value === v)) this.mode.set(v);
    } catch { /* the current choice stays, Oracle has its own default */ }
  }

  toggle(e: MouseEvent): void {
    if (this.open()) { this.open.set(false); return; }
    this.anchor.set((e.currentTarget as HTMLElement).getBoundingClientRect());
    this.open.set(true);
    void this.load();
  }

  async pickModel(id: string): Promise<void> {
    const d = this.data();
    if (!d || id === d.pick.id) return;
    const has = d.models.find(m => m.id === (id || d.automatic))?.levels ?? [];
    const level = has.includes(d.pick.level) ? d.pick.level : '';        // a level this one does not have is not kept
    this.asked++;
    this.data.set({ ...d, pick: { model: id.slice(id.indexOf('/') + 1), id, level } });
    await this.keep(d, async () => {
      await this.save(MODEL, id);
      if (level !== d.pick.level) await this.save(LEVEL, '');
    });
  }

  async pickLevel(level: string): Promise<void> {
    const d = this.data();
    if (!d || level === d.pick.level) return;
    this.asked++;
    this.data.set({ ...d, pick: { ...d.pick, level } });
    await this.keep(d, () => this.save(LEVEL, level));
  }

  async pickMode(v: string): Promise<void> {
    if (v === this.mode()) return;
    this.mode.set(v);   // sent with the next message even if saving fails
    try { await this.save(MODE, v); } catch (e) { this.toast.error(apiError(e, tr('Mode not saved for this conversation'))); }
  }

  /** Empty = as in the settings: the choice of this conversation is taken away. */
  private async save(key: string, value: string): Promise<void> {
    const own = this.session() || undefined;
    if (value) await this.api.set(key, value, 'session', own); else await this.api.reset(key, 'session', own);
  }

  private async keep(before: Brains, save: () => Promise<void>): Promise<void> {
    try { await save(); } catch (e) { this.data.set(before); this.toast.error(apiError(e, tr('Not saved for this conversation'))); }
  }
}
