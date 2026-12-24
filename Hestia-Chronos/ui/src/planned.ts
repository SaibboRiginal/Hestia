/**
 * <chronos-planned> — «Notices and planned things» (docs/work/2026-12-22-pages-redesign §3.5): what the assistant tells
 * and does for the owner by herself, one sentence each. A coloured word is touched to change it, the switch stops the
 * line; the box on top takes a new one, or a change, in words: she shows what she understood and waits for the yes.
 * Reads GET /api/agenda/planned; POST /planned/understand · /planned/draft · /planned/ideas/{id} · /planned;
 * PATCH /planned/{key}; run now and delete are the agenda's.
 */
import { HestiaElement, html, css, nothing, talkStyles, locale, tr } from '@hestia/webui-sdk';
import { calStyles, segmented } from './cal/ui';
import { API, retry } from './util';

interface Piece { text: string; part?: string; kind?: 'days' | 'time' | 'text' | 'long' | 'choice' | 'number'; value?: any; options?: { value: any; label: string }[]; min?: number; max?: number; label?: string }
interface Line { key: string; pieces: Piece[]; text: string; on: boolean; group: 'clock' | 'fact'; module: string; page: string; mine: boolean; can_run: boolean; next: string | null; last: { at: string; ok: boolean; detail: string } | null }
interface Idea { id: string; label: string; help: string; icon: string }
interface Proposal { kind: 'new' | 'change' | 'once'; pieces: Piece[]; draft?: any; fields?: { field: string; label: string; required: boolean; value: string }[]; key?: string; changes?: any; before?: string; on?: boolean; was_on?: boolean; text?: string }

const WEEK: [string, string][] = [['MO', tr('abbr::Mon')], ['TU', tr('abbr::Tue')], ['WE', tr('abbr::Wed')], ['TH', tr('abbr::Thu')], ['FR', tr('abbr::Fri')], ['SA', tr('abbr::Sat')], ['SU', tr('abbr::Sun')]];
const TITLE: Record<string, string> = { days: tr('Which days'), time: tr('What time'), until: tr('Until what time'), says: tr('What I should do'), senders: tr('Whose emails'), deliver: tr('How I tell you') };

/** «today at 21:30», «tomorrow», «Friday 26». */
function day(iso: string, hour = false): string {
  const d = new Date(iso), at = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  const away = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86_400_000);
  const name = away === 0 ? tr('today') : away === 1 ? tr('tomorrow') : away === -1 ? tr('yesterday')
    : d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', ...(Math.abs(away) > 20 ? { month: 'long' } : {}) });
  return hour ? tr('{0} at {1}', name, at) : name;
}

export class ChronosPlanned extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, ideas: { state: true }, error: { state: true }, asked: { state: true },
                        thinking: { state: true }, busy: { state: true }, edit: { state: true }, value: { state: true } };
  declare items: Line[] | null; declare ideas: Idea[]; declare error: string; declare asked: Proposal | null; declare thinking: string; declare busy: string;
  /** The part being changed: of a line (`key`) or of the proposal (`key` empty). */
  declare edit: { key: string; piece: Piece; at: DOMRect } | null; declare value: any;

  static styles = [...HestiaElement.styles, calStyles, talkStyles, css`
    .page:has(> hxk-say) { padding-bottom: var(--foot-inset, 14px); }   /* here the box is at the top, the list ends the page */
    hxk-say { position: static; margin: 0; }
    .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; align-items: start; } .two > :only-child { grid-column: 1 / -1; }
    .g { padding: 18px 22px 8px; } .g h2, .asked h2 { font-size: 16.5px; margin: 0; }
    .l { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 14px; align-items: center; padding: 14px 0; border-top: 1px solid var(--border); } .g h2 + .l { border-top: 0; }
    .s { font-size: 16px; line-height: 2; overflow-wrap: anywhere; } .off .s { color: var(--text-2); }
    .w { font-weight: 600; color: var(--accent); background: var(--accent-soft); border-radius: 9px; padding: 2px 9px; line-height: 1.45; cursor: pointer; box-decoration-break: clone; -webkit-box-decoration-break: clone; display: inline; }
    .asked .w:not([role]) { cursor: default; } .w:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); } .w:hover, .w[aria-expanded=true] { box-shadow: 0 0 0 1.5px var(--accent); } .off .w { color: var(--text-2); background: var(--surface-2); }
    .u { display: flex; flex-wrap: wrap; gap: 2px 14px; color: var(--text-3); font-size: 13px; margin-top: 3px; } .u button { color: var(--text-3); text-decoration: underline; text-underline-offset: 3px; text-decoration-color: var(--border-strong); } .u button:hover { color: var(--accent); } .u .bad { color: var(--danger); }
    .sw { position: relative; width: 46px; height: 28px; flex: none; } .sw input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
    .sw i { position: absolute; inset: 0; border-radius: 99px; background: var(--border-strong); pointer-events: none; transition: background var(--dur-fast, .12s); } .sw i::after { content: ''; position: absolute; top: 3px; left: 3px; width: 22px; height: 22px; border-radius: 50%; background: #fff; box-shadow: var(--shadow-1); transition: transform var(--dur-fast, .12s); }
    .sw input:checked + i { background: var(--accent); } .sw input:checked + i::after { transform: translateX(18px); } .sw input:focus-visible + i { box-shadow: 0 0 0 3px var(--focus-ring); }
    .asked { padding: 18px 22px; border: 1.5px dashed var(--accent); display: flex; flex-direction: column; gap: 10px; } .was { color: var(--text-3); text-decoration: line-through; font-size: 14.5px; }
    .fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 10px; } .acts { display: flex; gap: 8px; flex-wrap: wrap; }
    .wait { color: var(--text-2); display: flex; gap: 10px; align-items: center; padding: 16px 22px; }
    .ideas { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; } .ideas > span { color: var(--text-3); font-size: 13.5px; margin-right: 2px; }
    .ideas button { display: inline-flex; align-items: center; gap: 7px; padding: 8px 14px; border-radius: 99px; background: var(--surface); border: 1px solid var(--border); font-size: 14px; } .ideas button:hover { border-color: var(--accent); color: var(--accent); }
    .pop { padding: 16px 18px; display: flex; flex-direction: column; gap: 12px; } .pop h3 { font-size: 15.5px; margin: 0; }
    .pop input, .pop textarea { width: 100%; box-sizing: border-box; font-size: 16px; } .pop textarea { min-height: 96px; } .pop .num { display: flex; align-items: center; gap: 10px; color: var(--text-3); font-size: 13px; } .pop .num input { width: 110px; }
    .dd { display: flex; flex-wrap: wrap; gap: 6px; } .dd.m { display: grid; grid-template-columns: repeat(7, 1fr); }
    .dd button { padding: 7px 10px; border-radius: var(--radius-md); background: var(--surface-2); font-size: 13.5px; text-align: center; } .dd button[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); }
    .ch button { display: block; width: 100%; text-align: left; padding: 10px 12px; border-radius: var(--radius-md); font-size: 15px; } .ch button:hover { background: var(--surface-2); } .ch button[aria-checked=true] { color: var(--accent); font-weight: 600; background: var(--accent-soft); }
    @media (max-width: 1000px) { .two { grid-template-columns: minmax(0, 1fr); } }
    @media (max-width: 600px) { .ideas { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin: 0 -12px; padding: 0 12px; } .ideas > * { flex: none; } .g, .asked { padding-inline: 16px; } .l { gap: 10px; } }
  `];

  constructor() { super(); this.items = null; this.ideas = []; this.error = ''; this.asked = null; this.thinking = ''; this.busy = ''; this.edit = null; this.value = null; }
  connectedCallback() { super.connectedCallback(); void this.load(); if (this.ctx?.query?.say) void this.understand(this.ctx.query.say); for (const e of ['refresh', 'visible'] as const) this.onHost(e, () => void this.load()); }

  private async load() {
    const r = await this.host.api('GET', `${API}/planned`);
    if (!r.ok) { this.error = r.error || tr('Agenda not reachable'); return; }
    this.error = ''; this.items = r.data.items; this.ideas = r.data.ideas || [];
  }
  private failed(r: { error?: string }) { this.host.toast(r.error || tr('Failed, try again'), 'danger'); }
  private put(line: Line) { if (line?.key) this.items = (this.items ?? []).map(l => l.key === line.key ? line : l); else void this.load(); }

  // ── one line ────────────────────────────────────────────────────────
  private async change(key: string, changes: Record<string, unknown>) {
    this.busy = key;
    const r = await this.host.api('PATCH', `${API}/planned/${encodeURIComponent(key)}`, { body: { changes } });
    this.busy = '';
    if (!r.ok) { this.failed(r); void this.load(); return false; }
    this.put(r.data);
    return true;
  }
  private async toggle(l: Line, box: HTMLInputElement) {
    const on = box.checked;
    if (!await this.change(l.key, { on })) { box.checked = l.on; return; }
    this.host.toast(on ? tr("All right, I'll start again.") : tr("All right, I'll stop."), 'success', { label: tr('Undo'), run: () => void this.change(l.key, { on: !on }) });
  }
  private async run(l: Line) { this.busy = l.key; await retry(this.host, l.key, tr('Done now')); this.busy = ''; void this.load(); }
  private async drop(l: Line) {
    if (!await this.host.confirm(tr('Remove it?'), l.text, { label: tr('Remove'), danger: true })) return;
    const r = await this.host.api('DELETE', `${API}/items/${encodeURIComponent(l.key)}`);
    if (!r.ok) { this.failed(r); return; }
    this.items = (this.items ?? []).filter(x => x.key !== l.key);
    this.host.toast(tr('Removed'), 'success');
  }

  // ── the words ───────────────────────────────────────────────────────
  private async said(e: CustomEvent) {
    e.stopPropagation();
    await this.understand(e.detail.text);
  }
  private async understand(text: string) {
    this.asked = null; this.thinking = text;
    const r = await this.host.api<Proposal>('POST', `${API}/planned/understand`, { body: { text } });
    const words = this.thinking; this.thinking = '';
    if (!r.ok) { this.host.toast(r.error || tr('Failed, try again'), 'warning'); return; }
    this.asked = { ...r.data!, text: words };
  }
  private async idea(id: string, values: Record<string, string> = {}, draft: any = {}) {
    const mine = ++this.asks;
    const r = await this.host.api<Proposal>('POST', `${API}/planned/ideas/${id}`, { body: { values, draft } });
    if (mine !== this.asks) return;      // written further, or put aside, meanwhile
    if (r.ok) this.asked = r.data!; else this.failed(r);
  }
  /** Typing in a field: the sentence follows shortly after, the values are kept at once. */
  private fill(values: Record<string, string>) {
    const a = this.asked!;
    a.fields!.forEach(x => { x.value = values[x.field] ?? ''; });
    a.draft = { ...a.draft, values };
    this.requestUpdate();
    clearTimeout(this.typing); this.asks++;
    this.typing = window.setTimeout(() => void this.idea(a.draft.template, values, a.draft), 350);
  }
  private typing = 0;
  private asks = 0;
  private aside() { clearTimeout(this.typing); this.asks++; this.asked = null; }
  private async yes() {
    const a = this.asked!;
    this.busy = 'asked';
    const r = a.kind === 'change' ? await this.host.api('PATCH', `${API}/planned/${encodeURIComponent(a.key!)}`, { body: { changes: a.changes } })
      : await this.host.api('POST', `${API}/planned`, { body: { draft: a.draft } });
    this.busy = '';
    if (!r.ok) { this.failed(r); return; }
    this.aside();
    this.host.toast(a.kind === 'change' ? tr('Changed') : tr("All right, I'll take care of it."), 'success');
    void this.load();
  }

  // ── a coloured word ─────────────────────────────────────────────────
  private touch(e: Event, key: string, piece: Piece) { this.edit = { key, piece, at: (e.currentTarget as HTMLElement).getBoundingClientRect() }; this.value = structuredClone(piece.value); }
  private async save(value = this.value) {
    const { key, piece } = this.edit!;
    this.edit = null;
    if (key) { await this.change(key, { [piece.part!]: value }); return; }
    const r = await this.host.api<Proposal>('POST', `${API}/planned/draft`, { body: { draft: this.asked!.draft, part: piece.part, value } });
    if (r.ok) this.asked = { ...r.data!, text: this.asked?.text }; else this.failed(r);
  }
  private daysEditor() {
    const v = this.value, set = (p: object) => (this.value = { ...v, ...p });
    const flip = (list: any[], x: any) => list.includes(x) ? list.filter(y => y !== x) : [...list, x];
    return html`${segmented([{ value: 'day', label: tr('Every day') }, { value: 'week', label: tr('Some days') }, { value: 'month', label: tr('Of the month') }], v.every, every => set({ every }))}
      ${v.every === 'week' ? html`<div class="dd">${WEEK.map(([d, l]) => html`<button aria-pressed=${v.days.includes(d)} @click=${() => set({ days: flip(v.days, d) })}>${l}</button>`)}</div>` : nothing}
      ${v.every === 'month' ? html`<div class="dd m">${Array.from({ length: 31 }, (_, i) => i + 1).map(d => html`<button aria-pressed=${v.month_days.includes(d)} @click=${() => set({ month_days: flip(v.month_days, d) })}>${d}</button>`)}</div>
        <div class="dd"><button aria-pressed=${v.month_days.includes(-1)} @click=${() => set({ month_days: flip(v.month_days, -1) })}>${tr('The last day')}</button></div>` : nothing}`;
  }
  private editor() {
    const p = this.edit!.piece, enter = (e: KeyboardEvent) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void this.save(); } };
    const title = TITLE[p.part!] ?? p.label ?? '';
    if (p.kind === 'choice') return html`<div class="pop"><h3>${title}</h3><div class="ch" role="radiogroup">${p.options!.map(o => html`<button role="radio" aria-checked=${o.value === p.value} @click=${() => this.save(o.value)}>${o.label}</button>`)}</div></div>`;
    const field = p.kind === 'days' ? this.daysEditor()
      : p.kind === 'time' ? html`<input type="time" aria-label=${title} .value=${this.value} @input=${(e: any) => (this.value = e.target.value)} @keydown=${enter}>`
      : p.kind === 'number' ? html`<div class="num"><input type="number" aria-label=${title} min=${p.min ?? nothing} max=${p.max ?? nothing} .value=${String(this.value)} @input=${(e: any) => (this.value = e.target.valueAsNumber)} @keydown=${enter}>
          ${p.min != null && p.max != null ? tr('from {0} to {1}', p.min, p.max) : nothing}</div>`
      : p.kind === 'long' ? html`<textarea aria-label=${title} .value=${this.value} maxlength="2000" @input=${(e: any) => (this.value = e.target.value)}></textarea>`
      : html`<input type="text" aria-label=${title} .value=${this.value} @input=${(e: any) => (this.value = e.target.value)} @keydown=${enter}>`;
    return html`<div class="pop"><h3>${title}</h3>${field}<div class="acts"><hxk-button variant="primary" size="sm" @click=${() => this.save()}>${tr('Save')}</hxk-button>
      <hxk-button variant="ghost" size="sm" @click=${() => (this.edit = null)}>${tr('Cancel')}</hxk-button></div></div>`;
  }
  private sentence(key: string, pieces: Piece[], still = false) {
    return html`<div class="s">${pieces.map(p => p.part && !still ? html`<span class="w" role="button" tabindex="0" aria-haspopup="dialog" aria-expanded=${this.edit?.key === key && this.edit.piece.part === p.part} @click=${(e: Event) => this.touch(e, key, p)}
        @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this.touch(e, key, p); } }}>${p.text}</span>`
      : p.part ? html`<span class="w">${p.text}</span>` : p.text)}</div>`;
  }

  // ── view ────────────────────────────────────────────────────────────
  private row(l: Line) {
    const [module, page] = l.page.split(':');
    return html`<div class="l ${l.on ? '' : 'off'}"><div>${this.sentence(l.key, l.pieces)}
        <div class="u">${l.next ? html`<span>${tr('next: {0}', day(l.next))}</span>` : nothing}
          ${l.last ? html`<span class=${l.last.ok ? '' : 'bad'} title=${l.last.detail}>${l.last.ok ? tr('last time: {0}', day(l.last.at, true)) : tr('last time it did not work: {0}', day(l.last.at, true))}</span>` : nothing}
          ${l.mine && l.can_run && l.on ? html`<button ?disabled=${this.busy === l.key} @click=${() => this.run(l)}>${tr('Do it now')}</button>` : nothing}
          ${l.mine ? html`<button @click=${() => this.drop(l)}>${tr('Remove')}</button>` : nothing}
          ${page ? html`<button @click=${() => this.host.navigate(page, undefined, module)}>${tr('Open the page')}</button>` : nothing}</div></div>
      <label class="sw"><input type="checkbox" role="switch" aria-label=${l.text} .checked=${l.on} ?disabled=${this.busy === l.key} @change=${(e: any) => this.toggle(l, e.target)}><i></i></label></div>`;
  }
  private group(title: string, rows: Line[]) { return rows.length ? html`<section class="card g"><h2>${title}</h2>${rows.map(l => this.row(l))}</section>` : nothing; }

  private proposal() {
    const a = this.asked!;
    if (a.kind === 'once') return html`<section class="card asked"><h2>${tr('This is for one time only')}</h2><div>${tr('It goes in your calendar, as a reminder.')}</div>
      <div class="acts"><hxk-button variant="primary" @click=${() => { this.host.say?.(a.text || ''); this.asked = null; }}>${tr('Put it in the calendar')}</hxk-button><hxk-button @click=${() => (this.asked = null)}>${tr('Cancel')}</hxk-button></div></section>`;
    const change = a.kind === 'change', none = change && !Object.keys(a.changes || {}).length;
    const missing = a.fields?.some(f => f.required && !f.value);
    return html`<section class="card asked"><h2>${none ? tr('I already do this') : change ? tr('I would change this one') : tr('I understood this')}</h2>
      ${change && !none && a.on === a.was_on ? html`<div class="was">${a.before}</div>` : nothing}
      ${this.sentence('', a.pieces, change)}
      ${change && a.on !== a.was_on ? html`<div class="muted">${a.on ? tr('It is off: I turn it on.') : tr('I stop doing it.')}</div>` : nothing}
      ${a.fields?.length ? html`<div class="fields">${a.fields.map(f => html`<hxk-field label=${f.label + (f.required ? '' : tr(' (optional)'))} .value=${f.value}
        @change=${(e: CustomEvent) => this.fill({ ...a.draft.values, [f.field]: String(e.detail ?? '') })}></hxk-field>`)}</div>` : nothing}
      <div class="acts">${none ? nothing : html`<hxk-button variant="primary" ?loading=${this.busy === 'asked'} ?disabled=${missing} @click=${() => this.yes()}>${change ? tr("That's fine") : tr('Add')}</hxk-button>`}
        <hxk-button @click=${() => this.aside()}>${none ? tr('Close') : tr('Cancel')}</hxk-button></div></section>`;
  }

  render() {
    if (this.error) return html`<div class="page"><hxk-state kind="offline" text=${this.error} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.items) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const on = this.items.filter(l => l.on);
    return html`<div class="page">
      <hxk-hero kicker=${tr('Notices and planned things')} heading=${tr('Here is what I do for you, and when.')} sub=${tr('Touch a coloured word to change it, or tell me in words.')}></hxk-hero>
      <hxk-say placeholder=${tr('on the first of the month tell me how much I spent')} @hxk-say=${(e: CustomEvent) => this.said(e)}></hxk-say>
      ${this.thinking ? html`<div class="card wait"><hxk-icon name="clock" size="16"></hxk-icon>«${this.thinking}»</div>` : this.asked ? this.proposal()
        : this.ideas.length ? html`<div class="ideas"><span>${tr('Some ideas:')}</span>${this.ideas.map(i => html`<button title=${i.help} @click=${() => this.idea(i.id)}><hxk-icon name=${i.icon || 'sparkle'} size="15"></hxk-icon>${i.label}</button>`)}</div>` : nothing}
      <div class="two">${this.group(tr('By the clock'), on.filter(l => l.group === 'clock'))}${this.group(tr('When something happens'), on.filter(l => l.group === 'fact'))}</div>
      ${this.group(tr('Paused'), this.items.filter(l => !l.on))}
      ${this.edit ? html`<chronos-pop open width="330" placement="under" .anchor=${this.edit.at} @close=${() => (this.edit = null)}>${this.editor()}</chronos-pop>` : nothing}
    </div>`;
  }
}
