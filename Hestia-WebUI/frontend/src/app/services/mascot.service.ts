import { Injectable, inject, signal } from '@angular/core';
import { tr } from '../core/i18n';
import type { Pace } from '../layout/characters/pet-brain';
import { ToastService } from '../ui/overlays';

/** How the assistant/mascot answers an event: the character side plays its own pose for each kind. */
export type ReactionKind = 'cheer' | 'proud' | 'comfort' | 'nudge';

export interface ReactionAction { label: string; prompt?: string }

export interface Reaction { id: number; kind: ReactionKind; text?: string; action?: ReactionAction; at: number }

/** Who is on screen and the names of what is around them, as told to the assistant. */
export interface Stage { who: ('assistant' | 'pet')[]; places: string[] }

/** Something that deserves a little scene: the owner is back, the assistant wrote first. */
export interface Moment { why: 'back' | 'wrote_first'; away_minutes?: number; text?: string }

/** One order for the characters: who does what, where (docs/work/2026-12-22-mascot-game §3.3). */
export interface StageOrder { who: 'assistant' | 'pet'; act: string; where?: string }

const SIZE_KEY = 'hx.characters.size';
function readSize(): number { try { const n = Number(localStorage.getItem(SIZE_KEY)); return n >= .5 && n <= 2 ? n : 1; } catch { return 1; } }

const PACE_KEY = 'hx.characters.pace';
/** How often the pet gets up: on this browser, like the size. */
export const PACE_CHOICES: { value: Pace; label: string; icon: string }[] = [
  { value: 'calm', label: tr('pet::Calm'), icon: 'moon' }, { value: 'lively', label: tr('pet::Lively'), icon: 'smile' }, { value: 'wild', label: tr('pet::Wild'), icon: 'wind' }];
function readPace(): Pace { try { const p = localStorage.getItem(PACE_KEY); return PACE_CHOICES.find(c => c.value === p)?.value ?? 'calm'; } catch { return 'calm'; } }

interface Rule { (data: Record<string, unknown>, module: string): Omit<Reaction, 'id' | 'at'> | null }

/** Fixed rules (no model): a page event → a short reaction. Texts in the owner's language. */
const RULES: Record<string, Rule> = {
  mood_logged: d => {
    const score = Number(d['score'] ?? d['mood'] ?? 0);
    if (score && score <= 2) return { kind: 'comfort', text: tr("I'm here, if you want to talk about it."),
      action: { label: tr('Talk about it'), prompt: tr("Today I'm not feeling great") } };
    if (score >= 4) return { kind: 'cheer', text: tr('Glad to hear it!') };
    return { kind: 'cheer', text: tr('Noted, thank you.') };
  },
  workout_done: d => Number(d['records'] ?? 0) > 0
    ? { kind: 'proud', text: tr('New record! Well done.') }
    : { kind: 'cheer', text: tr('Workout done, well done!') },
  deadline_done: () => ({ kind: 'cheer', text: tr('One less thing to think about.') }),
  budget_over: d => ({ kind: 'nudge', text: d['category'] ? tr('«{0}» is over budget this month.', d['category']) : tr('This month is over budget.'),
    action: { label: tr('Where can I save?'), prompt: tr('Where can I save this month?') } }),
  item_added: () => ({ kind: 'cheer' }),
};

/** One reaction at a time, and not more often than this: the site never nags. */
const QUIET_MS = 15_000;

/**
 * The link between the site and the mascot (docs/work/2026-11-27-webui-rethink piece 4).
 * - Pages tell what the owner did with `host.event(kind, data)` (SDK) → `pageEvent()` → rules → `react()`.
 * - The mascot side reads `reaction()` and plays a pose for its `kind` (cheer · proud · comfort · nudge) with the
 *   optional text and action in a bubble; it never needs to know which page sent it, and the site never knows the
 *   sprites. `react()` is also the door for anything else that wants a reaction.
 * - `order()` is the door for orders (the assistant's, from the chat or on its own), `perform()` for a few in a row; the
 *   characters side sets `stage`, `scene` (what the assistant is told) and `moment` (something worth a little scene).
 * - `chatOpen` is the mini chat next to the mascot (a click on it); `present` says a mascot is on screen, so the
 *   bottom-right bubble steps aside (one door to the assistant).
 */
@Injectable({ providedIn: 'root' })
export class MascotService {
  readonly reaction = signal<Reaction | null>(null);
  readonly chatOpen = signal(false);
  readonly present = signal(false);
  /** Where a module page wants the assistant's figure (SDK `hxk-hero`); gone with the page. While there
   *  is one the page needs no free strip at the bottom: the figure is up there, and off it it stands beside the controls. */
  readonly seat = signal<HTMLElement | null>(null);
  /** The page has its box at the bottom: no free strip under it, the figure stands next to it. */
  readonly box = signal(false);
  /** A sentence written in a page's box, waiting for the mini chat to send it. */
  readonly outbox = signal<{ text: string; context: string } | null>(null);
  /** Text put in the mini chat's box by a reaction's action («Talk about it»). */
  readonly draft = signal('');
  /** Where the assistant's figure stays (px, its middle): the mini chat opens next to it. */
  readonly place = signal<{ x: number; y: number } | null>(null);
  /** Size of the characters on this browser (1 = normal). */
  readonly size = signal(readSize());
  readonly pace = signal<Pace>(readPace());
  /** Set by `<hx-characters>` while they are on screen. */
  stage: ((o: StageOrder) => boolean) | null = null;
  scene: (() => Stage) | null = null;
  moment: ((m: Moment) => void) | null = null;
  private toasts = inject(ToastService);
  private seq = 0;
  private last = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;

  react(kind: ReactionKind, text?: string, action?: ReactionAction): void {
    const now = Date.now();
    if (now - this.last < QUIET_MS) return;
    this.last = now;
    if (!this.present()) {   // no mascot on screen: only an offer (comfort, nudge) becomes a notice; the page already said «done»
      if (text && action) this.toasts.show(text, kind === 'nudge' ? 'warning' : 'success', action ? { label: action.label, run: () => this.run(action) } : undefined);
      return;
    }
    this.reaction.set({ id: ++this.seq, kind, text, action, at: now });
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.reaction.set(null), action ? 9000 : 5000);
  }

  /** A reaction's button: the mini chat opens with its sentence ready to send. */
  run(action: ReactionAction): void {
    this.dismiss();
    if (action.prompt) this.draft.set(action.prompt);
    this.chatOpen.set(true);
  }

  /** The box of a page: the mini chat opens and sends it, with the page as context. */
  say(text: string, context = ''): void { this.outbox.set({ text, context }); this.chatOpen.set(true); }

  dismiss(): void { clearTimeout(this.timer); this.reaction.set(null); }

  /** A plugin page's `host.event(kind, data)`: unknown kinds are ignored. */
  pageEvent(kind: string, data: Record<string, unknown> = {}, module = ''): void {
    const rule = RULES[String(kind || '')];
    const r = rule ? rule(data && typeof data === 'object' ? data : {}, module) : null;
    if (r) this.react(r.kind, r.text, r.action);
  }

  setSize(n: number): void {
    this.size.set(n);
    try { localStorage.setItem(SIZE_KEY, String(n)); } catch { /* kept for this visit only */ }
  }

  setPace(p: Pace): void {
    this.pace.set(p);
    try { localStorage.setItem(PACE_KEY, p); } catch { /* kept for this visit only */ }
  }

  /** False when nobody can do it here and now. */
  order(o: StageOrder): boolean { return this.stage?.(o) ?? false; }

  /** Several orders are a small scene: each character does its own one after the other, with the time to be seen. */
  perform(orders: StageOrder[]): void {
    for (const o of orders) {
      const list = this.queue.get(o.who);
      if (list) list.push(o); else { this.queue.set(o.who, [o]); this.next(o.who); }
    }
  }
  private readonly queue = new Map<string, StageOrder[]>();
  private next(who: string): void {
    const o = this.queue.get(who)?.shift();
    if (!o) { this.queue.delete(who); return; }
    setTimeout(() => this.next(who), this.order(o) ? 4500 : 0);
  }
}
