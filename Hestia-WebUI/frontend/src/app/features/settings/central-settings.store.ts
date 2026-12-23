import { Injectable, computed, inject, signal } from '@angular/core';
import { ToastService } from '../../ui';
import {
  CentralSettingsApi, ModuleInfo, PresetGroup, Proposal, SettingItem, apiError,
} from './central-settings.api';
import { PluginsService } from '../plugins/plugins.service';
import { SettingsService } from '../../services/settings.service';
import { chapterOfKey, chapterOfModule } from './chapters';
import { tr } from '../../core/i18n';

/** People's names of the modules (mirror of hestia_common.areas.MODULE_LABELS): the owner never reads a module id. */
const MODULE_LABELS: Record<string, string> = {
  hub: tr('System map'), archive: tr('Archive'), argus: tr('System health'), athena: tr('Thoughts'), chronos: tr('Agenda'),
  hecate: tr('Accounts and devices'), hephaestus: tr('Development'), hermes: tr('Notifications'), iris: tr('Email'),
  metis: tr('Improvement'), oracle: tr('Assistant'), themis: tr('Settings'), mcp: tr('Commands'), echo: tr('Voice'),
  atlas: tr('Web search'), scout: tr('House hunting'), hercules: tr('Training'), hygieia: tr('Self care'),
  wardrobe: tr('Wardrobe'), plutus: tr('Expenses'), kairos: tr('Deadlines'), hera: tr('People'), demeter: tr('Nutrition'),
  lares: tr('Home'), apollo: tr('Images'), aphrodite: tr('Look'), calliope: tr('Documents'), psyche: tr('Mood'),
  webui: tr('Site'), telegram: 'Telegram', dummy: tr('alt::Test'),
};

/** People's name of a module (Hub service names are lowercase ids); an unknown one is capitalised. */
export function moduleLabel(id: string): string {
  return MODULE_LABELS[(id || '').toLowerCase()] ?? (id ? id.charAt(0).toUpperCase() + id.slice(1) : id);
}

/** Lowercase, accent-free text for search. */
export function norm(s: string): string {
  return s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

/** VS Code-like search: every word of the query must appear somewhere in the texts. */
export function matches(query: string, ...texts: (string | null | undefined)[]): boolean {
  const words = norm(query).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = norm(texts.filter(Boolean).join(' '));
  return words.every(w => hay.includes(w));
}

/** The owner's own data, declared by Themis: shown in Settings → Personal. */
export function isPersonalKey(key: string): boolean { return key.startsWith('themis.personal.'); }

/** The reminder settings every space declares the same way (`hestia_common.reminders`): on/off, how many a week,
 *  by voice. Personal shows them as one table, a row per space, instead of six copies in six chapters
 *  (2026-12-14 settings cleanup). */
const REMINDER_KEY = /^([a-z0-9_]+)\.(reminder\.enabled|reminder\.max_per_week|notifications\.voice)$/;
export function isReminderKey(key: string): boolean { return REMINDER_KEY.test(key); }
export interface ReminderRow { module: string; label: string; enabled?: SettingItem; perWeek?: SettingItem; voice?: SettingItem; }

export interface ModuleSection { module: string; groups: { group: string; items: SettingItem[]; presets?: PresetGroup }[]; }

/** Personal settings that Personal edits with its own rows (profile values via the WebUI settings API). */
const PERSONAL_COVERED = new Set(['oracle.chat.tone', 'oracle.chat.instructions']);

/** True when the setting differs from its declared default. */
export function isModified(i: SettingItem): boolean {
  return i.source !== 'default' && JSON.stringify(i.value) !== JSON.stringify(i.default);
}

/**
 * Settings state (system part). Themis is the source of truth: every setting is loaded once
 * (a few hundred rows), search and module selection filter locally (instant, VS Code-like); after
 * every change the store reloads what Themis answers (validated value, status), and a cheap
 * revision poll picks up changes made elsewhere (Telegram, an approved proposal, another browser).
 */
@Injectable({ providedIn: 'root' })
export class CentralSettingsStore {
  private api = inject(CentralSettingsApi);
  private toast = inject(ToastService);
  private plugins = inject(PluginsService);
  private personal = inject(SettingsService);

  readonly modules = signal<ModuleInfo[]>([]);
  readonly others = signal<ModuleInfo[]>([]);
  readonly items = signal<SettingItem[]>([]);
  readonly presets = signal<PresetGroup[]>([]);
  readonly proposals = signal<Proposal[]>([]);
  readonly selected = signal<string | null>(null);   // null = overview (dashboard)
  readonly query = signal('');
  readonly onlyModified = signal(false);
  readonly showAdvanced = signal(false);
  readonly loading = signal(false);
  readonly offline = signal(false);
  readonly saving = signal<string | null>(null);
  private revision = '';
  private timer: ReturnType<typeof setInterval> | null = null;

  /** Personal (scope user) settings and the owner's own data (`themis.personal.*`: names, language, places…) live in
   *  Settings → Personal, not in a module chapter (2026-12-14 review: they were hidden under System). */
  readonly systemItems = computed(() => this.items().filter(i => (i.scope !== 'user' || !!i.technical) && !isPersonalKey(i.key)
    && (!!i.technical || !isReminderKey(i.key))
    && !!i.technical === this.technical()));
  /** Technical settings mode (`/settings?level=technical`): only the knobs for whoever develops or debugs Hestia. */
  readonly technical = signal(false);
  readonly technicalCount = computed(() => this.items().filter(i => i.technical).length);
  /** The owner's own data, matching the search; Personal shows them in its sections (`personalSectionOf`). */
  readonly personalCentral = computed(() => this.items().filter(i => isPersonalKey(i.key)
    && matches(this.query(), i.label, i.help, i.key, i.group)).sort((a, b) => a.order - b.order));
  /** One row per space with reminders (Personal → Notifications and reminders), matching the search. */
  readonly reminderRows = computed<ReminderRow[]>(() => {
    const rows = new Map<string, ReminderRow>();
    for (const i of this.items()) {
      const m = REMINDER_KEY.exec(i.key);
      if (!m || i.technical) continue;
      const row = rows.get(m[1]) ?? { module: m[1], label: moduleLabel(i.module || m[1]) };
      if (m[2] === 'reminder.enabled') row.enabled = i;
      else if (m[2] === 'reminder.max_per_week') row.perWeek = i;
      else row.voice = i;
      rows.set(m[1], row);
    }
    return [...rows.values()].sort((a, b) => a.label.localeCompare(b.label));
  });
  /** Personal settings without a dedicated row in Personal (shown there as generic rows). */
  readonly personalExtra = computed(() => this.items().filter(i => i.scope === 'user' && !i.technical && !PERSONAL_COVERED.has(i.key)
    && matches(this.query(), i.label, i.help, i.key, i.group, moduleLabel(i.module))));

  /** Settings matching the search, or every system setting: the page is one list in chapters, like VS Code
   *  (2026-12-14, Marko's choice: chapters, easy to search and filter). */
  readonly scoped = computed(() => {
    const q = this.query().trim();
    return q ? this.systemItems().filter(i => matches(q, i.label, i.help, i.key, i.group, moduleLabel(i.module)))
      : this.systemItems();
  });

  /** Items after the "changed only" / "advanced" filters. */
  readonly visible = computed(() => this.scoped().filter(i =>
    (this.technical() || this.showAdvanced() || !i.advanced || isModified(i)) && (!this.onlyModified() || isModified(i))));

  readonly hiddenAdvanced = computed(() => this.showAdvanced() || this.technical() ? 0 : this.scoped().filter(i => i.advanced && !isModified(i)).length);

  /** Items grouped by module, then by group. */
  sectionsOf(items: SettingItem[]): ModuleSection[] {
    const out: ModuleSection[] = [];
    for (const i of [...items].sort((a, b) => moduleLabel(a.module).localeCompare(moduleLabel(b.module)) || a.order - b.order)) {
      let m = out.find(x => x.module === i.module);
      if (!m) out.push(m = { module: i.module, groups: [] });
      let g = m.groups.find(x => x.group === i.group);
      if (!g) m.groups.push(g = { group: i.group, items: [],
        presets: this.presets().find(p => p.module === i.module && p.group === i.group) });
      g.items.push(i);
    }
    return out;
  }

  private isSpace(module: string): boolean { return (this.plugins.modules().get(module)?.kind ?? 'core') !== 'core'; }
  chapterOf(i: SettingItem): string { return chapterOfKey(i.key, i.module, this.isSpace(i.module)); }
  chapterOfModule(module: string): string { return chapterOfModule(module, this.isSpace(module)); }
  /** How many settings each chapter shows with the present filters (technical ones are a list of their own). */
  readonly byChapter = computed(() => {
    const out = new Map<string, SettingItem[]>();
    for (const i of this.visible()) { const c = this.chapterOf(i); out.set(c, [...(out.get(c) ?? []), i]); }
    return out;
  });

  readonly restartNeeded = computed(() => this.scoped().filter(i => i.status === 'restart_required'));
  readonly modulesById = computed(() => new Map(this.modules().map(m => [m.module, m])));

  /** Value of any loaded setting (for depends_on). */
  value(key: string): unknown { return this.items().find(i => i.key === key)?.value; }

  enabled(i: SettingItem): boolean {
    const d = i.depends_on;
    if (!d) return true;
    const v = this.value(d.key);
    if (v === undefined) return true;                  // dependency not loaded (other module): don't block
    if ('equals' in d) return JSON.stringify(v) === JSON.stringify(d.equals);
    if ('not_equals' in d) return JSON.stringify(v) !== JSON.stringify(d.not_equals);
    return !!v;
  }

  dependencyLabel(i: SettingItem): string {
    const dep = this.items().find(x => x.key === i.depends_on?.key);
    return dep ? tr("Active only with «{0}»", dep.label) : '';
  }

  // ── loading ───────────────────────────────────────────────────────────
  private starting: Promise<void> | null = null;
  async init(): Promise<void> {
    if (this.timer) return;                            // already live (page re-opened)
    this.starting ??= (async () => {
      try {
        await Promise.all([this.loadModules(), this.loadItems(), this.loadProposals()]);
        this.startPolling();
      } finally { this.starting = null; }
    })();
    return this.starting;
  }

  /** Makes one setting visible whatever the filters say (a shortcut from another page points at it). */
  reveal(item: SettingItem): void {
    this.query.set('');
    this.onlyModified.set(false);
    this.technical.set(!!item.technical);
    if (item.advanced && !item.technical) this.showAdvanced.set(true);
  }

  async loadModules(): Promise<void> {
    try {
      const page = await this.api.modules();
      this.modules.set(page.modules ?? []);
      this.others.set(page.other_services ?? []);
      this.revision = page.revision ?? this.revision;
      this.offline.set(false);
    } catch {
      this.offline.set(true);
    }
  }

  /** Changes sent so far: a list read before the last one is old news and must not put the old value back. */
  private writes = 0;

  async loadItems(): Promise<void> {
    this.loading.set(true);
    const writes = this.writes;
    try {
      const page = await this.api.items();
      if (writes !== this.writes) return;      // the change reads the list again by itself
      this.items.set(page.items ?? []);
      this.presets.set(page.presets ?? []);
      this.revision = page.revision ?? this.revision;
      this.offline.set(false);
    } catch {
      this.offline.set(true);
    } finally {
      this.loading.set(false);
    }
  }

  async loadProposals(): Promise<void> {
    try { this.proposals.set(await this.api.proposals()); } catch { /* panel still usable */ }
  }

  async refresh(): Promise<void> {
    await Promise.all([this.loadModules(), this.loadItems(), this.loadProposals()]);
  }

  select(module: string | null): void {
    this.selected.set(module);
    this.query.set('');
  }

  search(q: string): void { this.query.set(q); }

  startPolling(): void {
    if (this.timer) return;
    this.timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        const { revision } = await this.api.revision();
        if (revision && revision !== this.revision) {
          this.revision = revision;
          await this.refresh();
        }
      } catch { /* Themis down: next tick */ }
    }, 15000);
  }

  stopPolling(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  // ── changes (always the user's) ─────────────────────────────────────
  async set(item: SettingItem, value: unknown): Promise<void> {
    if (JSON.stringify(value) === JSON.stringify(item.value)) return;
    const before = item.value;
    this.saving.set(item.key);
    this.writes++;
    try {
      await this.api.set(item.key, value);
      // The new value at once: reading everything again takes a second, and a second tap in the meantime was lost.
      this.items.update(rows => rows.map(r => r.key === item.key ? { ...r, value } : r));
      void this.loadItems();
      void this.loadModules();
      if (item.key.startsWith('oracle.chat.')) void this.personal.load();      // tone and instructions have a row of their own
      const restart = item.apply === 'restart';
      this.toast.show(restart ? tr("{0}: saved, {1} needs a restart", item.label, moduleLabel(item.module)) : tr("{0}: saved", item.label),
        restart ? 'warning' : 'success', { label: tr('Cancel'), run: () => void this.set({ ...item, value }, before) });
    } catch (e) {
      this.toast.error(apiError(e, tr('Saving failed')));
      await this.loadItems();
    } finally {
      this.saving.set(null);
    }
  }

  async reset(item: SettingItem): Promise<void> {
    this.saving.set(item.key);
    try {
      await this.api.reset(item.key);
      await this.loadItems();
      this.toast.success(tr("{0}: default restored", item.label));
    } catch (e) {
      this.toast.error(apiError(e));
    } finally {
      this.saving.set(null);
    }
  }

  async undo(item: SettingItem): Promise<void> {
    try {
      await this.api.undo(item.key);
      await this.loadItems();
      this.toast.success(tr("{0}: change undone", item.label));
    } catch (e) {
      this.toast.error(apiError(e, tr('Nothing to undo')));
    }
  }

  async applyPreset(group: PresetGroup, presetId: string): Promise<void> {
    const preset = group.presets.find(p => p.id === presetId);
    if (!preset) return;
    try {
      await this.api.applyPreset(group.module, presetId);
      await this.loadItems();
      this.toast.success(tr('{0}: preset «{1}» applied', group.group, preset.label));
    } catch (e) {
      this.toast.error(apiError(e));
      await this.loadItems();
    }
  }

  async decide(p: Proposal, approve: boolean): Promise<void> {
    try {
      await this.api.decide(p.proposal_id, approve);
      this.toast.success(approve ? tr('Proposal approved') : tr('Proposal rejected'));
    } catch (e) {
      this.toast.error(apiError(e, tr('Proposal already decided elsewhere')));
    }
    await this.refresh();
  }
}
