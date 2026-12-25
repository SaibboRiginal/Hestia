import { Injectable, computed, effect, inject, signal, untracked } from '@angular/core';
import { PluginsService } from '../features/plugins/plugins.service';
import type { PluginPage } from '../features/plugins/plugins.types';
import { OwnerPrefsService } from '../core/prefs/owner-prefs.service';

/** What a page says about itself on the home (hestia_common.tiles). */
export interface TileView {
  value: string; text: string; done: boolean; keep: boolean; updated_at: string; photo?: string;
  figure?: { kind: 'ring' | 'fill' | 'dots'; at: number; of: number }; rows?: { value: string; text: string }[];
}

/** The card the site draws itself: the next hours of the day. */
export const DAY_CARD = 'app.day';
const DAY_RANK = 50;
const COPY = 'hestia_tiles_copy';
const EVERY_MS = 5 * 60_000;

/**
 * The living cards of the home (docs/work/2026-12-24-day-in-one-tap §3.2): which ones and in which order (the owner's, on every
 * device), and what each says. The last answers are kept in this browser, so the home is there at once and without a connection;
 * a card with `keep` false (money) is never kept.
 */
@Injectable({ providedIn: 'root' })
export class TilesService {
  private plugins = inject(PluginsService);
  private prefs = inject(OwnerPrefsService);
  readonly tiles = signal<Record<string, TileView>>(this.kept());
  private at = 0;

  private readonly pages = computed(() => new Map(this.plugins.navPages().filter(p => !p.parent).map(p => [p.id, p] as [string, PluginPage])));
  /** Page ids and `app.day`: the owner's choice, otherwise the cards the modules propose. */
  readonly favourites = computed<string[]>(() => {
    const mine = this.prefs.get('home')['favourites'];
    if (Array.isArray(mine)) return mine.filter((id): id is string => id === DAY_CARD || this.pages().has(id));
    const ready = [...this.pages().values()].filter(p => (p.tile?.rank ?? 0) > 0).map(p => ({ id: p.id, rank: p.tile!.rank }));
    return [...ready, ...(this.plugins.modules().has('athena') ? [{ id: DAY_CARD, rank: DAY_RANK }] : [])].sort((a, b) => a.rank - b.rank).map(x => x.id);
  });

  constructor() {
    let last = '';
    effect(() => {                                                          // new cards, or the modules just arrived
      const ids = this.favourites().join('|') + [...this.pages().values()].map(p => p.online).join('');
      if (ids !== last) { last = ids; untracked(() => void this.load(true)); }
    });
    effect(() => { const { module } = this.plugins.changed(); if (module) untracked(() => void this.loadOf(module)); });
  }

  save(ids: string[]): void { this.prefs.patch('home', { favourites: ids }); }
  page(id: string): PluginPage | undefined { return this.pages().get(id); }

  async load(force = false): Promise<void> {
    if (!force && Date.now() - this.at < EVERY_MS) return;
    this.at = Date.now();
    await Promise.all(this.favourites().map(id => this.pages().get(id)).map(p => p ? this.read(p) : null));
    this.keep();
  }
  private async loadOf(module: string): Promise<void> {
    await Promise.all(this.favourites().map(id => this.pages().get(id)).filter(p => p?.module === module).map(p => this.read(p!)));
    this.keep();
  }
  private async read(p: PluginPage): Promise<void> {
    if (!p.tile?.source || !p.online) return;
    const r = await this.plugins.call<TileView>(p.module, 'GET', p.tile.source);
    if (r.ok && r.data && typeof r.data === 'object') this.tiles.update(t => ({ ...t, [p.id]: ofToday(r.data) }));
  }

  private keep(): void {
    try { localStorage.setItem(COPY, JSON.stringify(Object.fromEntries(Object.entries(this.tiles()).filter(([, t]) => t.keep)
      .map(([id, t]) => [id, this.plugins.forDevice(id.split('.')[0], t)]).filter(([, t]) => t)))); } catch { /* private mode */ }
  }
  private kept(): Record<string, TileView> {
    try {
      const all = JSON.parse(localStorage.getItem(COPY) || '{}') as Record<string, TileView>;
      return Object.fromEntries(Object.entries(all).map(([id, t]) => [id, ofToday(t)]));
    } catch { return {}; }
  }
}

/** Yesterday's numbers and «done» are not today's: without network the card says only its name, until the true answer. */
function ofToday(t: TileView): TileView {
  if (!t.updated_at || new Date(t.updated_at).toDateString() === new Date().toDateString()) return t;
  return { value: '', text: '', done: false, keep: t.keep, updated_at: t.updated_at, ...(t.done ? {} : { photo: t.photo }) };
}
