/** <chronos-thing-form> — add or change a commitment or a reminder. `seed` opens it; events `save` (body), `close`. */
import { LitElement, css, html, nothing, tokens, kitStyles, tr } from '@hestia/webui-sdk';
import { formStyles } from '../cal/editor';
import { calStyles, segmented, toggle } from '../cal/ui';
import { type Thing, between, clock, hhmm, plus } from './model';

const wall = (v: string) => Number(v.slice(0, 2)) * 60 + Number(v.slice(3, 5));

export interface Seed { day: string; from?: number; thing?: Thing; }

export class ChronosThingForm extends LitElement {
  static properties = { seed: { attribute: false }, busy: { type: Boolean }, f: { state: true }, error: { state: true } };
  declare seed: Seed | null; declare busy: boolean; declare f: Record<string, any>; declare error: string;
  static styles = [tokens, kitStyles, calStyles, formStyles, css`
    .big { font-size: 17px !important; padding: 11px 13px !important; }
    .row3 { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 12px; } .row3.two { grid-template-columns: 1fr 1fr; }
    @media (max-width: 640px) { .row3 { grid-template-columns: 1fr 1fr; } .row3:not(.two) label:first-child { grid-column: 1 / -1; } }
  `];
  constructor() { super(); this.seed = null; this.busy = false; this.f = {}; this.error = ''; }
  willUpdate(ch: Map<string, unknown>) {
    if (!ch.has('seed') || !this.seed) return;
    const { day, from = 9 * 60, thing: t } = this.seed;
    this.error = '';
    this.f = t ? { title: t.title, kind: t.layer === 'reminders' ? 'reminder' : 'commitment', all_day: t.all_day, day: t.first, last: t.last,
                   from: hhmm(t.start) || '09:00', to: hhmm(t.end), location: t.detail, note: t.note }
      : { title: '', kind: 'commitment', all_day: false, day, last: day, from: clock(from), to: clock(Math.min(from + 60, 1439)), location: '', note: '' };
  }
  updated(ch: Map<string, unknown>) { if (ch.has('seed') && this.seed) void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>('.big')?.focus()); }
  private set(k: string, v: unknown) {
    const f = { ...this.f, [k]: v };
    if (k === 'from' && v && this.f.from && this.f.to) f.to = clock(Math.min(wall(String(v)) + Math.max(15, wall(this.f.to) - wall(this.f.from)), 1439));     // the length stays
    if (k === 'day' && f.last < f.day) f.last = f.day;
    this.f = f;
  }
  private save(e?: Event) {
    e?.preventDefault();
    if (this.busy) return;
    const t = this.seed?.thing, f = this.f, reminder = f.kind === 'reminder';
    const over = t && !t.all_day && !f.all_day ? between(t.first, t.last) : 0;      // one that ends another day keeps its days
    if (!f.title.trim()) { this.error = tr('Write what it is.'); return; }
    if (!f.day || (!f.all_day && !f.from)) { this.error = tr('The date is not valid.'); return; }
    const nextDay = !f.all_day && !over && f.to && f.to <= f.from;
    if (nextDay) { this.error = tr('The end comes before the start.'); return; }
    const when = f.all_day ? { all_day: true, start: f.day, end: reminder ? f.day : f.last }
      : { all_day: false, start: `${f.day}T${f.from}`, ...(reminder || !f.to ? {} : { end: `${plus(f.day, over)}T${f.to}` }) };
    this.dispatchEvent(new CustomEvent('save', { detail: { title: f.title.trim(), kind: f.kind, ...when, location: reminder ? '' : f.location, note: f.note } }));
  }
  private input(k: string, type: string, label: string) {
    return html`<label class="f"><span>${label}</span><input type=${type} .value=${this.f[k] ?? ''} @input=${(e: any) => this.set(k, e.target.value)}></label>`;
  }
  render() {
    if (!this.seed) return nothing;
    const f = this.f, edit = !!this.seed.thing, reminder = f.kind === 'reminder';
    return html`<chronos-dialog open heading=${edit ? tr('Change it') : tr('Add to the calendar')} @close=${(e: Event) => { e.stopPropagation(); this.dispatchEvent(new CustomEvent('close')); }}>
      <form class="form" @submit=${(e: Event) => this.save(e)}>
        ${edit ? nothing : segmented([{ value: 'commitment', label: tr('Commitment') }, { value: 'reminder', label: tr('Reminder') }], f.kind, v => this.set('kind', v))}
        <input class="big" placeholder=${reminder ? tr('Call the plumber') : tr('Dinner with Anna')} aria-label=${tr('What')} .value=${f.title} @input=${(e: any) => this.set('title', e.target.value)}>
        ${toggle(reminder ? tr('In the morning, no exact time') : tr('All day'), f.all_day, v => this.set('all_day', v))}
        ${f.all_day ? html`<div class="row3 two">${this.input('day', 'date', reminder ? tr('Day') : tr('alt::From'))}${reminder ? nothing : this.input('last', 'date', tr('To the day'))}</div>`
          : html`<div class="row3 ${reminder ? 'two' : ''}">${this.input('day', 'date', tr('Day'))}${this.input('from', 'time', reminder ? tr('At') : tr('alt::From'))}${reminder ? nothing : this.input('to', 'time', tr('At'))}</div>`}
        ${reminder ? nothing : this.input('location', 'text', tr('Where'))}
        <label class="f"><span>${tr('Notes')}</span><textarea rows="2" .value=${f.note} @input=${(e: any) => this.set('note', e.target.value)}></textarea></label>
        ${this.error ? html`<div class="f"><span class="er" role="alert">${this.error}</span></div>` : nothing}
        <button hidden></button>
      </form>
      <hxk-button slot="footer" variant="ghost" @click=${() => this.dispatchEvent(new CustomEvent('close'))}>${tr('Cancel')}</hxk-button>
      <hxk-button slot="footer" variant="primary" ?loading=${this.busy} @click=${() => this.save()}>${edit ? tr('Save') : tr('Add')}</hxk-button>
    </chronos-dialog>`;
  }
}
