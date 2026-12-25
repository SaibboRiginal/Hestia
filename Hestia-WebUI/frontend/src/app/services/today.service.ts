import { Injectable, inject, signal } from '@angular/core';
import { tr } from '../core/i18n';
import { PluginsService } from '../features/plugins/plugins.service';

/** One line of the day (Chronos `GET /api/agenda/day`, completed by Athena). */
export interface TodayItem {
  ref: string; at: string | null; end: string | null; all_day: boolean; title: string; detail: string;
  kind: 'event' | 'reminder' | 'plan' | 'special' | 'step'; module: string; page: string;
  state: 'done' | 'past' | 'next' | 'later' | '';
  /** A step a module put on the path: its part of the day when it has no hour, its picture, what can be done with one tap. */
  slot?: 'morning' | 'midday' | 'afternoon' | 'evening' | 'any'; icon?: string; label?: string; do?: Call; undo?: Call; own_skip?: Call;
}
/** A call of the module the step belongs to. */
export interface Call { method: string; path: string; body?: unknown }
/** A fact without a time, from one area. */
export interface TodayFact { module: string; area: string; icon: string; text: string; tone?: string; }
/** Something an area offers in the evening: a tool to open or a call of its module. */
export interface TodayOffer { module: string; area: string; label: string; command?: string; service?: string; method?: string; path?: string; body?: unknown; }
export interface TodayView {
  date: string; part: 'night' | 'morning' | 'afternoon' | 'evening';
  timeline: TodayItem[]; loose: TodayFact[]; done: TodayFact[]; handled: TodayFact[]; offers: TodayOffer[];
  headline: { text: string; written: boolean };
}

const COPY = 'hestia_today_copy';
/** The day as it was at the last reading, if it is still that day. */
function kept(): TodayView | null {
  try {
    const v = JSON.parse(localStorage.getItem(COPY) || 'null') as TodayView | null, d = new Date();
    const today = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    return v?.timeline && v.date === today ? { ...v, headline: v.headline ?? { text: nextWords(v.timeline), written: true } } : null;
  } catch { return null; }
}
/** What comes next, in fixed words: the copy of this device has no sentence of hers (it could tell an expense). */
function nextWords(items: TodayItem[]): string {
  const n = items.find(i => i.state === 'next');
  if (!n) return items.some(i => !i.all_day) ? tr('Nothing else planned for today.') : '';
  return n.at ? tr('Next, at {0}: {1}.', n.at.slice(11, 16), n.title) : tr('Next: {0}.', n.title);
}
/** One «next» only: the first thing still open. */
function next(items: TodayItem[]): TodayItem[] {
  let found = false;
  return items.map(i => i.state !== 'next' && i.state !== 'later' ? i : { ...i, state: found ? 'later' : (found = true, 'next') } as TodayItem);
}

/**
 * The «Today» page's data (docs/work/2026-12-22-today-page): the facts at once, then the assistant's own sentence when
 * the day changed since the last one (the model may take seconds: the page never waits for it).
 */
@Injectable({ providedIn: 'root' })
export class TodayService {
  private plugins = inject(PluginsService);
  readonly view = signal<TodayView | null>(kept());
  readonly failed = signal(false);
  readonly writing = signal(false);
  private loading = false;
  /** Steps on their way to be done or taken back (their `ref`). */
  readonly busy = signal('');
  private again = false;

  constructor() {
    // The page opens with what this device keeps; the true day comes right after.
    for (const ev of ['refresh', 'online'] as const) this.plugins.on('athena', ev, () => { if (this.view()) void this.load(); });
  }

  async load(): Promise<void> {
    if (this.loading) { this.again = true; return; }
    this.loading = true;
    try {
      const r = await this.plugins.call<TodayView>('athena', 'GET', '/api/athena/today');
      this.failed.set(!r.ok);
      if (!r.ok || !r.data?.timeline) return;
      // Without network the copy can be of yesterday: its steps, already done, are not today's.
      const now = new Date(), day = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
      if (r.data.date < day && !this.plugins.online()) { this.failed.set(true); return; }
      // Until the new sentence is there, the one on screen for the same day stays: no flicker of the fixed one.
      const old = this.view();
      // The copy of this device has no sentence: the one on screen, or what comes next.
      r.data.headline ??= { text: (old?.date === r.data.date && old.headline.text) || nextWords(r.data.timeline), written: true };
      const keep = !r.data.headline.written && old?.date === r.data.date && old.part === r.data.part && old.headline.written;
      this.show(keep ? { ...r.data, headline: old!.headline } : r.data);
      if (!r.data.headline.written) void this.write(r.data.headline.text);
    } finally {
      this.loading = false;
      if (this.again) { this.again = false; void this.load(); }
    }
  }

  /** On screen, and in this browser: the next opening draws the day at once, also without a connection. */
  private show(v: TodayView): void {
    this.view.set(v);
    try { localStorage.setItem(COPY, JSON.stringify(this.plugins.forDevice('athena', { ...v, loose: [], handled: [], done: [], offers: [] }))); } catch { /* private mode */ }
  }

  /** One tap on a step: done, taken back, or «not today». Drawn at once, put back when it did not work. `open` = it is done on
   *  its own page (a workout to tell). */
  async act(what: 'do' | 'undo' | 'skip', it: TodayItem): Promise<{ error?: string; back?: boolean; open?: { module: string; page: string } }> {
    const before = this.view();
    if (!before) return {};
    this.busy.set(it.ref);
    const now = new Date().toISOString();
    const items = before.timeline.filter(i => what !== 'skip' || i.ref !== it.ref)
      .map(i => i.ref !== it.ref ? i : what === 'do' ? { ...i, state: 'done' as const, at: now } : { ...i, state: 'later' as const });
    this.view.set({ ...before, timeline: next(items) });
    let r = await this.plugins.call<{ day?: TodayView; can_undo?: boolean; open?: { module: string; page: string } }>('athena', 'POST', `/api/athena/day/${what}`, { body: { id: it.ref, day: before.date } });
    // Nobody answers: the module's own call waits on this device, with the time of the tap.
    const own = what === 'skip' ? it.own_skip : it[what];
    if (r.status === 0 && own) r = await this.plugins.call(it.module, own.method, own.path, { body: own.body ?? {} });
    this.busy.set('');
    if (r.status === 202) { this.show(this.view()!); return {}; }
    if (r.ok && r.data?.day?.timeline) {
      this.show(r.data.day);
      if (!r.data.day.headline.written) void this.write(r.data.day.headline.text);
      return { back: r.data.can_undo };
    }
    this.view.set(before);
    return r.ok && r.data?.open ? { open: r.data.open } : { error: r.error || tr('Did not work, try again') };
  }

  private async write(fixed: string): Promise<void> {
    if (this.writing()) return;
    this.writing.set(true);
    const r = await this.plugins.call<{ text: string; written: boolean }>('athena', 'POST', '/api/athena/today/headline', { body: {} });
    this.writing.set(false);
    const text = r.ok && r.data?.text ? r.data.text : fixed;
    this.view.update(v => v && { ...v, headline: { text, written: !!(r.ok && r.data?.written) } });
  }
}
