import { Injectable, computed, effect, inject, signal, untracked } from '@angular/core';
import { ThemeService } from '../core/theme/theme.service';
import { PluginsService } from '../features/plugins/plugins.service';
import type { Character } from '../layout/characters/sprite';
import type { Moment, Stage, StageOrder } from './mascot.service';

export interface AppearanceNow {
  auto: boolean;
  profile: { key: string; name: string; palette: Record<string, string>; effect: string; background?: string | null };
  why: string;
  /** What the look hangs on the home, and how she greets on such a day ('' = by the hour). */
  decor?: { garland: string; topping: string };
  greeting?: string;
  /** Who lives on the site: the assistant's figure and the pet, null = nobody (`<hx-characters>`). */
  assistant: Character | null;
  pet: Character | null;
}

const REFRESH_MS = 30 * 60_000;

/**
 * What the site looks like now (dossier 2026-10-24-whole-cindy-brainstorm A2 Aphrodite, W7): one call,
 * `GET /api/appearance/now?client=webui` through the Aphrodite plugin door; the profile's accents go over the
 * user's own light/dark theme, the light effect and the characters are drawn by `<hx-appearance-layer>`. Read again when
 * the tab comes back after a while (a new day can bring a new profile). No Aphrodite = the standard look.
 */
@Injectable({ providedIn: 'root' })
export class AppearanceService {
  private plugins = inject(PluginsService);
  private theme = inject(ThemeService);
  readonly now = signal<AppearanceNow | null>(null);
  private at = 0;
  private started = false;

  readonly lightEffect = computed(() => this.now()?.profile.effect || 'none');
  readonly pet = computed(() => this.now()?.pet ?? null);
  readonly assistant = computed(() => this.now()?.assistant ?? null);
  private readonly hasModule = computed(() => this.plugins.modules().has('aphrodite'));

  constructor() {
    // The catalog arrives after the first paint, and the module can come and go.
    effect(() => { this.hasModule(); if (this.started) untracked(() => void this.load()); });
    // Changed in the page «Look» or by a drawing that arrived there: the site shows it at once.
    effect(() => { if (this.plugins.changed().module === 'aphrodite' && this.started) untracked(() => void this.load()); });
  }

  start(): void {
    if (this.started) return;
    this.started = true;
    void this.load();
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible' && Date.now() - this.at > REFRESH_MS) void this.load();
    });
  }

  async load(): Promise<void> {
    this.at = Date.now();
    if (!this.plugins.modules().has('aphrodite')) { this.apply(null); return; }
    const r = await this.plugins.call<AppearanceNow>('aphrodite', 'GET', '/api/appearance/now', { query: { client: 'webui' } });
    if (r.ok && r.data?.profile) this.apply(r.data);
  }

  private apply(now: AppearanceNow | null): void {
    this.now.set(now);
    this.theme.setPalette(now?.profile.palette ?? {});
  }

  /** Everyone who can live here (ready-made ones first), for Settings → Personal. */
  readonly characters = signal<Character[]>([]);
  readonly hasLook = this.hasModule;

  async loadCharacters(): Promise<void> {
    if (!this.plugins.modules().has('aphrodite')) { this.characters.set([]); return; }
    const r = await this.plugins.call<{ items?: Character[] }>('aphrodite', 'GET', '/api/appearance/characters');
    if (r.ok) this.characters.set(r.data?.items ?? []);
  }

  /** Who is on this site for a role ('none' = nobody); it shows at once (`changed`). */
  async choose(role: Character['role'], id: string): Promise<boolean> {
    const r = await this.plugins.call('aphrodite', 'PUT', '/api/appearance/choice/webui', { body: { [role]: id } });
    return r.ok;
  }

  /** A few orders for the characters after something happened; none when the day's limit is reached. */
  async direct(stage: Stage, moment: Moment, page: string): Promise<StageOrder[]> {
    const r = await this.plugins.call<{ orders?: StageOrder[] }>('aphrodite', 'POST', '/api/appearance/direct',
      { body: { client: 'webui', stage, page, ...moment } });
    return r.ok ? r.data?.orders ?? [] : [];
  }

  /** URL of a character's sprite sheet (served by the look module through the plugin image door). */
  sheetUrl(c: Character): string {
    const host = this.plugins.host('aphrodite') as { image: (path: string) => string };
    return host.image(`/api/appearance/image/${encodeURIComponent(c.sheet)}`);
  }
}
