import { PERSONAL_ROWS, PERSONAL_SECTIONS, personalSectionOf } from './personal-rows';
import { ChangeDetectionStrategy, Component, OnInit, computed, effect, inject, input, signal } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { ThemeService } from '../../core/theme/theme.service';
import { KNOB_OPTIONS, LookKnobs } from '../../core/theme/looks';
import { NoticeGroup, NoticeMode, NoticePrefsService, NoticeStyle } from '../../services/notice-prefs.service';
import { ChatService } from '../../services/chat.service';
import { SessionService } from '../../services/session.service';
import { PushService } from '../../services/push.service';
import { AppearanceService } from '../../services/appearance.service';
import { MascotService, PACE_CHOICES } from '../../services/mascot.service';
import type { Character } from '../../layout/characters/sprite';
import { SettingsService, THINKING_DISPLAY_OPTIONS } from '../../services/settings.service';
import { ButtonComponent, DialogService, IconComponent, SegmentedComponent, SegmentOption, ToastService, ToggleComponent } from '../../ui';
import { CentralSettingsStore, matches } from './central-settings.store';
import { SettingRowComponent } from './setting-row.component';
import { SettingShellComponent } from './setting-shell.component';
import { tr, TrPipe } from '../../core/i18n';

export { PERSONAL_ROWS, PERSONAL_SECTIONS, personalSectionOf } from './personal-rows';
import { SettingItem } from './central-settings.api';
import { whyNot } from '../../core/why';

/** Personal rows matching a search (for the chapter counters); `central` = the owner's data already filtered. */
export function personalHits(query: string, central: SettingItem[] = []): Map<string, number> {
  const out = new Map<string, number>();
  for (const i of central) { const s = personalSectionOf(i.key); out.set(s, (out.get(s) ?? 0) + 1); }
  for (const r of PERSONAL_ROWS) {
    const s = PERSONAL_SECTIONS.find(x => x.id === r.section)!;
    if (matches(query, r.label, r.help, r.keywords, s.label, 'personal')) out.set(r.section, (out.get(r.section) ?? 0) + 1);
  }
  return out;
}

/**
 * The personal settings: this client and your way of using the assistant, in the same rows as the central ones.
 * `sections` = which sections (a chapter's); `query` keeps the matches; `only` = just these rows, `bare` = without the
 * card around them (the cards of the first page of Settings). The cards flow in the columns of the page.
 */
@Component({
  selector: 'app-personal-settings',
  imports: [NgTemplateOutlet, TrPipe, FormsModule, RouterLink, SettingShellComponent, SettingRowComponent, ButtonComponent, IconComponent, SegmentedComponent, ToggleComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (s of shown(); track s.section.id) {
      <div class="group" [class.bare]="bare()" [class.wide]="s.section.id === 'look'">
        @if (!bare()) { <div class="gh"><h4><hx-icon [name]="s.section.icon" [size]="16" /> {{ s.section.label }}</h4></div> }
        @for (it of s.central; track it.key) { <hx-setting [item]="it" /> }
        @for (r of s.rows; track r.id) {
          <hx-setting-shell [label]="r.label" [help]="r.help" [brief]="bare()" [wide]="!!r.wide" [attr.data-row]="r.id">
            @switch (r.id) {
              @case ('theme') {
                <div class="themes">
                  <button class="th" [class.on]="theme.selected() === 'auto'" (click)="theme.set('auto')">
                    <span class="pv auto"><i></i><i></i></span><span>{{ "Automatic (system)" | tr }}</span>
                  </button>
                  @for (t of themesSorted; track t.id) {
                    <button class="th" [class.on]="theme.selected() === t.id" (click)="theme.set(t.id)">
                      <span class="pv" [style.background]="t.tokens['--bg']" [style.border-color]="t.tokens['--border']">
                        <i [style.background]="t.tokens['--bg-subtle']"></i>
                        <b [style.background]="t.tokens['--accent']"></b>
                        <u [style.background]="t.tokens['--surface-2']"></u>
                      </span>
                      <span>{{ t.label }}</span>
                    </button>
                  }
                </div>
              }
              @case ('style') {
                <div class="styles">
                  @for (st of theme.styles; track st.id) {
                    <button class="st" [class.on]="theme.style().id === st.id" [attr.data-look]="st.id" (click)="theme.setStyle(st.id)">
                      <span class="spv"><i></i><b></b><u></u></span>
                      <span class="sl">{{ st.label }}</span><span class="sh">{{ st.help }}</span>
                    </button>
                  }
                </div>
              }
              @case ('knobs') {
                <div class="knobs">
                  @for (k of knobRows; track k.key) {
                    <div class="knob"><span class="kl">{{ k.label }}</span>
                      <hx-segmented [options]="k.options" [value]="theme.knobs()[k.key]" (changed)="theme.setKnob(k.key, $any($event))" />
                    </div>
                  }
                  @if (customised()) { <button hx-btn size="sm" variant="ghost" icon="refresh" (click)="theme.setStyle(theme.style().id)">{{ "Back to style" | tr }}</button> }
                </div>
              }
              @case ('look') {
                <div class="look">
                  <span>@if (look.now(); as n) { {{ "Now:" | tr }} <b>{{ n.profile.name }}</b>{{ n.why ? ' (' + n.why + ')' : '' }} } @else { {{ "Standard look" | tr }} }</span>
                  <a hx-btn size="sm" icon="palette" routerLink="/p/aphrodite/look">{{ "Choose" | tr }}</a>
                </div>
              }
              @case ('assistant_figure') { <ng-container *ngTemplateOutlet="character; context: { $implicit: 'assistant' }" /> }
              @case ('pet') { <ng-container *ngTemplateOutlet="character; context: { $implicit: 'pet' }" /> }
              @case ('pet_pace') {
                <hx-segmented [options]="paces" [value]="mascot.pace()" (changed)="mascot.setPace($any($event))" />
              }
              @case ('characters_size') {
                <hx-segmented [options]="sizes" [value]="'' + mascot.size()" (changed)="mascot.setSize(+$any($event))" />
              }
              @case ('push') {
                <div class="look">
                  <span>{{ pushLabel() }}</span>
                  @if (push.state() === 'on') { <button hx-btn size="sm" (click)="push.disable()">{{ "alt::Turn off" | tr }}</button> }
                  @else if (push.state() === 'off' || push.state() === 'busy') {
                    <button hx-btn size="sm" variant="primary" icon="bell" [loading]="push.state() === 'busy'" (click)="enablePush()">{{ "Turn on" | tr }}</button>
                  } @else if (push.state() === 'unavailable') {
                    <button hx-btn size="sm" icon="refresh" (click)="push.refresh()">{{ "Try again" | tr }}</button>
                  }
                </div>
              }
              @case ('tone') {
                <select class="hx-select"  [attr.aria-label]="'Tone' | tr" (change)="save({ tone: $any($event.target).value })">
                  @for (o of tones; track o.value) { <option [value]="o.value" [selected]="settings.settings().tone === o.value">{{ o.label }}</option> }
                </select>
              }
              @case ('thinking') {
                <hx-segmented [options]="thinking" [value]="settings.settings().thinkingDisplay" (changed)="save({ thinkingDisplay: $event })" />
              }
              @case ('instructions') {
                <textarea class="hx-textarea" rows="4" [disabled]="!settings.loaded()" [(ngModel)]="custom" (ngModelChange)="typed()" (blur)="saveInstructions()"
                          [attr.aria-label]="'Personal instructions' | tr"></textarea>
                <span class="saved">{{ instrState() === 'saving' ? ('Saving…' | tr) : instrState() === 'saved' ? ('Saved' | tr) : '' }}</span>
              }
              @case ('notice_mode') {
                <select class="hx-select"  [attr.aria-label]="'Where to show them' | tr" (change)="notices.update({ mode: $any($event.target).value })">
                  @for (o of noticeModes; track o.value) { <option [value]="o.value" [selected]="notices.prefs().mode === o.value">{{ o.label }}</option> }
                </select>
              }
              @case ('notice_style') {
                <hx-segmented [options]="noticeStyles" [value]="notices.prefs().style" (changed)="notices.update({ style: $any($event) })" />
              }
              @case ('notice_groups') {
                <div class="toggles">
                  @for (g of noticeGroups; track g.id) {
                    <hx-toggle [checked]="notices.prefs().groups[g.id]" [label]="g.label" (changed)="setGroup(g.id, $event)" />
                  }
                </div>
              }
              @case ('reminders') {
                <table class="rem">
                  <thead><tr><th>{{ "Space" | tr }}</th><th>{{ "Reminders" | tr }}</th><th>{{ "At most a week" | tr }}</th><th>{{ "By voice too" | tr }}</th></tr></thead>
                  <tbody>
                    @for (row of reminderRows(); track row.module) {
                      <tr>
                        <td class="sp">{{ row.label }}</td>
                        <td>@if (row.enabled; as e) { <hx-toggle [checked]="!!e.value" [name]="('Reminders' | tr) + ' · ' + row.label" [attr.title]="('Reminders' | tr) + ' · ' + row.label" (changed)="store.set(e, $event)" /> }</td>
                        <td>@if (row.perWeek; as w) {
                          <select class="hx-select n" [disabled]="!row.enabled?.value" [attr.aria-label]="('At most a week' | tr) + ' · ' + row.label"
                                  (change)="store.set(w, +$any($event.target).value)">
                            @for (n of weekCounts(w); track n) { <option [value]="n" [selected]="w.value === n">{{ n }}</option> }
                          </select>
                        }</td>
                        <td>@if (row.voice; as v) { <hx-toggle [checked]="!!v.value" [name]="('By voice too' | tr) + ' · ' + row.label" [attr.title]="('By voice too' | tr) + ' · ' + row.label" (changed)="store.set(v, $event)" /> }</td>
                      </tr>
                    }
                  </tbody>
                </table>
              }
              @case ('new_session') { <button hx-btn size="sm" (click)="newSession()">{{ "New session" | tr }}</button> }
              @case ('reset') { <button hx-btn size="sm" icon="refresh" (click)="reset()">{{ "f::Restore" | tr }}</button> }
            }
          </hx-setting-shell>
        }
        @for (it of s.extra; track it.key) { <hx-setting [item]="it" /> }
      </div>
    }
    <ng-template #character let-role>
      <div class="look">
        @if (look.hasLook()) {
          <select class="hx-select" [attr.aria-label]="(role === 'pet' ? 'Pet' : 'Figure') | tr" (focus)="look.loadCharacters()" (change)="look.choose(role, $any($event.target).value)">
            <option value="none" [selected]="!$any(look.now())?.[role]">{{ "None" | tr }}</option>
            @for (p of who(role); track p.id) { <option [value]="p.id" [selected]="$any(look.now())?.[role]?.id === p.id">{{ p.name }}</option> }
          </select>
          <a hx-btn size="sm" variant="ghost" icon="palette" routerLink="/p/aphrodite/look">{{ "Look at them" | tr }}</a>
        } @else { <span>{{ "Not available" | tr }}</span> }
      </div>
    </ng-template>`,
  styles: [`
    :host { display: contents; }
    .bare { display: contents; }
    .hx-select { width: 100%; }
    textarea { width: 100%; }
    .saved { font-size: 12px; color: var(--text-3); min-height: 16px; }
    .look { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 13.5px; color: var(--text-2); }
    .look span { flex: 1; min-width: 180px; }
    .toggles { display: flex; flex-wrap: wrap; gap: 12px 22px; }
    .themes { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; width: 100%; }
    .th { display: flex; flex-direction: column; gap: 6px; padding: 8px; border-radius: var(--radius-lg); border: 2px solid transparent; font-size: 13px; text-align: left; color: var(--text-2); }
    .th:hover { background: var(--surface-2); }
    .th.on { border-color: var(--accent); color: var(--text); }
    .pv { height: 70px; border-radius: var(--radius-md); border: 1px solid var(--border); position: relative; overflow: hidden; display: block; }
    .pv i { position: absolute; inset: 0 auto 0 0; width: 30%; }
    .pv b { position: absolute; right: 10px; bottom: 10px; width: 26px; height: 12px; border-radius: 6px; }
    .pv u { position: absolute; left: 38%; right: 10px; top: 12px; height: 10px; border-radius: 5px; }
    .pv.auto { background: linear-gradient(135deg, #faf9f5 50%, #262624 50%); }
    .styles { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; width: 100%; }
    .st { display: flex; flex-direction: column; gap: 4px; padding: 8px; border-radius: var(--radius-lg); border: 2px solid transparent; text-align: left; color: var(--text-2); }
    .st:hover { background: var(--surface-2); }
    .st.on { border-color: var(--accent); color: var(--text); }
    .sl { font-size: 13.5px; font-weight: 600; } .sh { font-size: 12px; color: var(--text-3); line-height: 1.35; }
    /* Little drawing of each style, with the current colours */
    .spv { height: 64px; position: relative; display: block; border-radius: 12px; overflow: hidden; margin-bottom: 4px; background: var(--bg); border: 1px solid var(--border); }
    .spv i { position: absolute; left: 8px; top: 8px; bottom: 8px; width: 28%; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; }
    .spv b { position: absolute; left: 40%; right: 8px; top: 8px; height: 22px; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; box-shadow: var(--shadow-1); }
    .spv u { position: absolute; right: 8px; bottom: 8px; width: 30px; height: 12px; background: var(--accent); border-radius: 6px; }
    .st[data-look=glass] .spv { border-radius: 16px; background: radial-gradient(ellipse at 15% 10%, var(--accent-soft), transparent 60%), radial-gradient(ellipse at 90% 90%, var(--info-soft), transparent 60%), var(--bg); }
    .st[data-look=glass] .spv i, .st[data-look=glass] .spv b { background: color-mix(in srgb, var(--surface) 60%, transparent); border-color: color-mix(in srgb, var(--border) 50%, transparent); border-radius: 12px; }
    .st[data-look=net] .spv { border-radius: 4px; }
    .st[data-look=net] .spv i, .st[data-look=net] .spv b { border-radius: 2px; border-color: var(--text-3); box-shadow: none; }
    .st[data-look=net] .spv u { border-radius: 1px; }
    .knobs { display: flex; flex-direction: column; gap: 10px; width: 100%; }
    .knob { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .kl { width: 110px; font-size: 13px; color: var(--text-2); }
    .rem { width: 100%; border-collapse: collapse; font-size: 13.5px; }
    .rem th { text-align: left; font-weight: 500; font-size: 12px; color: var(--text-3); padding: 0 8px 6px 0; }
    .rem td { padding: 6px 8px 6px 0; border-top: 1px solid var(--border); vertical-align: middle; }
    .rem .sp { font-weight: 500; }
    .rem .n { width: 72px; }
  `],
})
export class PersonalSettingsComponent implements OnInit {
  readonly store = inject(CentralSettingsStore);
  sections = input<string[]>([]);
  query = input('');
  only = input<string[] | null>(null);
  bare = input(false);

  theme = inject(ThemeService);
  settings = inject(SettingsService);
  notices = inject(NoticePrefsService);
  push = inject(PushService);
  look = inject(AppearanceService);
  readonly mascot = inject(MascotService);
  readonly paces: SegmentOption[] = PACE_CHOICES.map(({ value, label }) => ({ value, label }));
  readonly sizes: SegmentOption[] = [{ value: '0.75', label: tr('Small') }, { value: '1', label: tr('Normal') }, { value: '1.5', label: tr('Large') }];
  /** Who can live on the site for a role; the current one is there even before the list is loaded. */
  who(role: Character['role']): { id: string; name: string }[] {
    const list = this.look.characters().filter(c => c.role === role);
    const cur = this.look.now()?.[role];
    return cur && !list.some(p => p.id === cur.id) ? [cur, ...list] : list;
  }
  private session = inject(SessionService);
  private chat = inject(ChatService);
  private toast = inject(ToastService);
  private dialogs = inject(DialogService);
  readonly custom = signal('');
  /** Typed and not saved yet: what is read again must not take its place. */
  private typing = false;
  private readonly saved = effect(() => { const text = this.settings.settings().customPrompt ?? ''; if (!this.typing) this.custom.set(text); });

  /** Light themes first, then dark (the original order inside each). */
  readonly themesSorted = [...this.theme.themes].sort((a, b) => (a.mode === b.mode ? 0 : a.mode === 'light' ? -1 : 1));
  readonly knobRows: { key: keyof LookKnobs; label: string; options: SegmentOption[] }[] = [
    { key: 'corners', label: tr('Corners'), options: [...KNOB_OPTIONS.corners] },
    { key: 'borders', label: tr('Borders'), options: [...KNOB_OPTIONS.borders] },
    { key: 'glass', label: tr('Transparency'), options: [...KNOB_OPTIONS.glass] },
    { key: 'motion', label: tr('Animations'), options: [...KNOB_OPTIONS.motion] },
  ];
  readonly customised = computed(() => Object.keys(this.theme.look().knobs).length > 0);

  readonly shown = computed(() => {
    const q = this.query().trim(), only = this.only();
    return PERSONAL_SECTIONS.filter(s => this.sections().includes(s.id))
      .map(s => ({ section: s,
        central: only ? [] : this.store.personalCentral().filter(i => personalSectionOf(i.key) === s.id),
        extra: only || s.id !== 'assistant' ? [] : this.store.personalExtra(),
        rows: PERSONAL_ROWS.filter(r => r.section === s.id && (!only || only.includes(r.id)) && (r.id !== 'reminders' || this.reminderRows().length)
          && (!q || matches(q, r.label, r.help, r.keywords, s.label, 'personal'))) }))
      .filter(s => s.rows.length || s.central.length || s.extra.length);
  });

  readonly tones: SegmentOption[] = [
    { value: 'neutral', label: tr('Neutral') }, { value: 'warm', label: tr('Warm') }, { value: 'direct', label: tr('Direct') }, { value: 'formal', label: tr('Formal') },
  ];
  readonly thinking: SegmentOption[] = THINKING_DISPLAY_OPTIONS;
  readonly noticeModes: SegmentOption[] = [
    { value: 'inline', label: tr('Under the answer') }, { value: 'toast', label: tr('Popup') }, { value: 'both', label: tr('Both') },
    { value: 'important', label: tr('Only important ones') }, { value: 'hidden', label: tr('pl::Hidden') },
  ] satisfies { value: NoticeMode; label: string }[];
  readonly noticeStyles: SegmentOption[] = [
    { value: 'compact', label: tr('Compact') }, { value: 'rich', label: tr('Detailed') },
  ] satisfies { value: NoticeStyle; label: string }[];
  readonly noticeGroups: { id: NoticeGroup; label: string }[] = [
    { id: 'memory', label: tr('Memory') }, { id: 'actions', label: tr('Actions') },
    { id: 'subscriptions', label: tr('Notifications') }, { id: 'other', label: tr('More (documents, agenda, development)') },
  ];
  readonly pushLabel = computed(() => ({
    unsupported: tr('This browser doesn\'t receive push notifications.'), unavailable: tr('Not ready on the server yet: it gets ready by itself a few minutes after the first start.'),
    denied: tr('The browser blocks them: allow them from the site settings.'), off: tr('Off on this device.'),
    on: tr('Active on this device.'), busy: tr('alt::One moment…'),
  })[this.push.state()]);

  readonly reminderRows = this.store.reminderRows;
  weekCounts(w: SettingItem): number[] {
    const lo = w.min ?? 1, hi = w.max ?? 7;
    return Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
  }

  ngOnInit(): void { void this.push.refresh(); void this.look.loadCharacters(); }

  async enablePush() {
    if (await this.push.enable()) this.toast.success(tr('Notifications active on this device'));
    else if (this.push.state() === 'off') this.toast.error(tr('The browser did not switch them on: look if it blocks the notifications of this site.'));
  }

  setGroup(id: NoticeGroup, on: boolean) {
    this.notices.update({ groups: { ...this.notices.prefs().groups, [id]: on } });
  }

  /** Personal instructions save by themselves, like every other setting: after a pause in typing or on leaving
   *  the field (2026-12-14 settings review: it was the only row with a «Save» button). */
  readonly instrState = signal<'' | 'saving' | 'saved'>('');
  private instrTimer: ReturnType<typeof setTimeout> | null = null;
  typed() {
    this.typing = true;
    this.instrState.set('');
    if (this.instrTimer) clearTimeout(this.instrTimer);
    this.instrTimer = setTimeout(() => void this.saveInstructions(), 1200);
  }
  async saveInstructions() {
    if (this.instrTimer) { clearTimeout(this.instrTimer); this.instrTimer = null; }
    if (!this.typing) return;
    if (this.custom() === (this.settings.settings().customPrompt ?? '')) { this.typing = false; return; }
    const sent = this.custom();
    this.instrState.set('saving');
    try { await this.settings.update({ customPrompt: sent }); if (this.custom() === sent) this.typing = false; this.instrState.set('saved'); }
    catch { this.instrState.set(''); this.toast.error(tr('Saving failed')); }
  }

  async save(p: Record<string, string>) {
    try { await this.settings.update(p); this.toast.success(tr('Saved')); } catch { this.toast.error(tr('Saving failed')); }
  }
  async newSession() {
    if (await this.dialogs.confirm(tr('New session?'))) {
      try { await this.session.clear(); } catch (e) { this.toast.error(whyNot(e)); return; }
      this.chat.clearMessages();
      this.toast.success(tr('New session'));
    }
  }
  async reset() {
    if (!await this.dialogs.confirm(tr('Restore the personal settings?'))) return;
    this.typing = false;
    try { await this.settings.reset(); } catch (e) { this.toast.error(whyNot(e)); return; }
    this.notices.reset();
    this.toast.success(tr('Settings restored'));
  }
}
