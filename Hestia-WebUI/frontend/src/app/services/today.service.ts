import { Injectable, inject, signal } from '@angular/core';
import { tr } from '../core/i18n';
import { PluginsService } from '../features/plugins/plugins.service';

/** One line of the day (Chronos `GET /api/agenda/day`, completed by Athena). */
export interface TodayItem {
  ref: string; at: string | null; end: string | null; all_day: boolean; title: string; detail: string;
  kind: 'event' | 'reminder' | 'plan' | 'special'; module: string; page: string;
  state: 'done' | 'skipped' | 'past' | 'next' | 'later' | '';
}
/** A fact without a time, from one area. */
export interface TodayFact { module: string; area: string; icon: string; text: string; tone?: string; }
/** Something an area offers in the evening: a tool to open or a call of its module. */
export interface TodayOffer { module: string; area: string; label: string; command?: string; service?: string; method?: string; path?: string; body?: unknown; }
export interface TodayView {
  date: string; part: 'night' | 'morning' | 'afternoon' | 'evening';
  timeline: TodayItem[]; loose: TodayFact[]; done: TodayFact[]; handled: TodayFact[]; offers: TodayOffer[];
  headline: { text: string; written: boolean };
}

/**
 * The «Today» page's data (docs/work/2026-12-22-today-page): the facts at once, then the assistant's own sentence when
 * the day changed since the last one (the model may take seconds: the page never waits for it).
 */
@Injectable({ providedIn: 'root' })
export class TodayService {
  private plugins = inject(PluginsService);
  readonly view = signal<TodayView | null>(null);
  readonly failed = signal(false);
  readonly writing = signal(false);
  private loading = false;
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
      // Until the new sentence is there, the one on screen for the same day stays: no flicker of the fixed one.
      const old = this.view();
      // The copy of this device has no sentence (it could tell an expense): the one on screen, or none.
      r.data.headline ??= { text: (old?.date === r.data.date && old.headline.text) || tr('Today'), written: true };
      const keep = !r.data.headline.written && old?.date === r.data.date && old.part === r.data.part && old.headline.written;
      this.view.set(keep ? { ...r.data, headline: old!.headline } : r.data);
      if (!r.data.headline.written) void this.write(r.data.headline.text);
    } finally {
      this.loading = false;
      if (this.again) { this.again = false; void this.load(); }
    }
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
