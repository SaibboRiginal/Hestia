import { Injectable, inject, signal } from '@angular/core';
import { ThemeService } from '../../core/theme/theme.service';
import { MascotService, PACE_CHOICES } from '../../services/mascot.service';
import { NoticePrefsService } from '../../services/notice-prefs.service';
import { SettingsService, THINKING_DISPLAY_OPTIONS } from '../../services/settings.service';
import { ToastService } from '../../ui';
import { PluginsService } from '../plugins/plugins.service';
import { CentralSettingsApi, LocalChoice, SettingItem, apiError } from './central-settings.api';
import { CentralSettingsStore } from './central-settings.store';
import { showValue } from './setting-row.component';
import { tr } from '../../core/i18n';

/** One thing she would change: what it is, how it is now, how it would be, and what the yes does. */
export interface Change { label: string; before: string; after: string; apply: () => Promise<unknown> | void; }
interface Local extends LocalChoice { set: (v: any) => unknown; }
interface Planned { kind: 'new' | 'change' | 'once'; key?: string; changes?: Record<string, unknown>; before?: string; on?: boolean; was_on?: boolean; pieces?: { text: string }[]; }

const PLANNED = '/api/agenda/planned';

/**
 * «Ask for it in words» of the Settings page (docs/work/2026-12-22-pages-redesign §3.6): the words go to the settings;
 * when it is a matter of hours or of what she tells by herself, to the notices of the agenda. Either way the owner
 * sees old and new and says yes; nothing changes before.
 */
@Injectable({ providedIn: 'root' })
export class WishService {
  private api = inject(CentralSettingsApi);
  private store = inject(CentralSettingsStore);
  private plugins = inject(PluginsService);
  private theme = inject(ThemeService);
  private notices = inject(NoticePrefsService);
  private mascot = inject(MascotService);
  private settings = inject(SettingsService);
  private toast = inject(ToastService);

  readonly thinking = signal(false);
  readonly saving = signal(false);
  readonly changes = signal<Change[]>([]);
  /** Why there is nothing to say yes to; `planned` = it is a new thing to do, its page knows how. */
  readonly answer = signal<{ text: string; planned?: string } | null>(null);

  clear(): void { this.changes.set([]); this.answer.set(null); }

  async ask(text: string): Promise<void> {
    this.clear();
    this.thinking.set(true);
    try {
      if (!this.store.items().length) await this.store.loadItems();
      const local = this.local();
      const wish = await this.api.understand(text, local.map(({ set: _, ...row }) => row));
      if (wish.kind === 'agenda') await this.agenda(text);
      else {
        const found = (wish.changes ?? []).map(c => this.change(c.key, c.value, local)).filter(c => !!c);
        if (found.length) this.changes.set(found); else this.nothing();
      }
    } catch (e) {
      this.answer.set({ text: apiError(e, tr("I can't think about it right now: try again shortly, or look for it here below.")) });
    } finally { this.thinking.set(false); }
  }

  async yes(): Promise<void> {
    this.saving.set(true);
    try {
      for (const c of this.changes()) await c.apply();    // a central setting says by itself how it went, with «undo»
      this.clear();
    } catch (e) {
      this.toast.error(apiError(e, tr('Saving failed')));
    } finally { this.saving.set(false); }
  }

  private nothing(): void { this.answer.set({ text: tr("I found nothing here that does this: try other words, or look for it here below.") }); }

  private change(key: string, value: unknown, local: Local[]): Change | null {
    const mine = local.find(l => l.key === key);
    if (mine) {
      const name = (v: unknown) => mine.options.find(o => o.value === v)?.label ?? String(v ?? ''), old = mine.value;
      return { label: mine.label, before: name(old), after: name(value), apply: async () => {
        await mine.set(value);
        this.toast.show(tr('{0}: saved', mine.label), 'success', { label: tr('Undo'), run: () => void Promise.resolve(mine.set(old)).catch(e => this.toast.error(apiError(e, tr('Saving failed')))) });
      } };
    }
    const item: SettingItem | undefined = this.store.items().find(i => i.key === key);
    return item ? { label: item.label, before: showValue(item, item.value), after: showValue(item, value), apply: () => this.store.set(item, value) } : null;
  }

  private async agenda(text: string): Promise<void> {
    const r = await this.plugins.call<Planned>('chronos', 'POST', `${PLANNED}/understand`, { body: { text } });
    if (!r.ok) { this.answer.set({ text: r.error || tr('Not available right now') }); return; }
    const p = r.data;
    if (p.kind !== 'change') { this.answer.set({ text: tr('This is something new for me to do: I set it up in «Notices and planned things».'), planned: text }); return; }
    const sentence = (p.pieces ?? []).map(x => x.text).join(''), off = p.on === false;
    if (!off && p.on === p.was_on && sentence === p.before) { this.nothing(); return; }
    this.changes.set([{ label: tr('What I do on my own'), before: p.before ?? '', after: off ? tr("I'll stop doing it") : sentence, apply: async () => {
      const done = await this.plugins.call('chronos', 'PATCH', `${PLANNED}/${encodeURIComponent(p.key!)}`, { body: { changes: p.changes } });
      if (done.ok) this.toast.success(tr('Changed')); else this.toast.error(done.error || tr('Saving failed'));
    } }]);
  }

  /** The choices that live in this browser: the model may pick them like any other setting. */
  private local(): Local[] {
    const t = this.theme, n = this.notices, s = this.settings;
    return [
      { key: 'client.theme', label: tr('Colours'), value: t.selected(), set: v => t.set(v),
        options: [{ value: 'auto', label: tr('Automatic (system)') }, ...t.themes.map(x => ({ value: x.id, label: x.label }))] },
      { key: 'client.style', label: tr('Style'), value: t.style().id, options: t.styles.map(x => ({ value: x.id, label: x.label })), set: v => t.setStyle(v) },
      { key: 'client.notice_mode', label: tr('Where to show them'), help: tr('Notices separate from the answer: memory saved, actions run, notifications turned on, errors. On this browser.'),
        value: n.prefs().mode, set: v => n.update({ mode: v }),
        options: [{ value: 'inline', label: tr('Under the answer') }, { value: 'toast', label: tr('Popup') }, { value: 'both', label: tr('Both') },
          { value: 'important', label: tr('Only important ones') }, { value: 'hidden', label: tr('pl::Hidden') }] },
      { key: 'client.thinking', label: tr('Reasoning in the answers'), value: s.settings().thinkingDisplay, options: THINKING_DISPLAY_OPTIONS.map(({ value, label }) => ({ value, label })),
        set: v => s.update({ thinkingDisplay: v }) },
      { key: 'client.pet_pace', label: tr('How lively the pet is'), value: this.mascot.pace(), options: PACE_CHOICES.map(({ value, label }) => ({ value, label })), set: v => this.mascot.setPace(v) },
      { key: 'client.characters_size', label: tr('Size of the characters'), value: String(this.mascot.size()), set: v => this.mascot.setSize(Number(v)),
        options: [{ value: '0.75', label: tr('Small') }, { value: '1', label: tr('Normal') }, { value: '1.5', label: tr('Large') }] },
    ];
  }
}
