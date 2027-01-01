/**
 * The two windows of the space (docs/work/2026-12-22-pages-redesign §3.11):
 * <demeter-meal> — write or correct what was eaten; <demeter-dish> — decide what to eat at a meal, with ideas on request.
 * Both say `done` with true when something changed.
 */
import { HestiaElement, css, html, nothing, tr } from '@hestia/webui-sdk';
import { SLOTS, amounts, call, dayName, foodStyles, localDay } from './util';

const done = (el: HTMLElement, changed: boolean) => el.dispatchEvent(new CustomEvent('done', { detail: changed }));

export class DemeterMeal extends HestiaElement {
  static properties = { ...HestiaElement.properties, meal: { attribute: false }, day: {}, d: { state: true }, busy: { state: true } };
  declare meal: any; declare day: string; declare d: any; declare busy: boolean;
  static styles = [...HestiaElement.styles, foodStyles];
  constructor() { super(); this.meal = null; this.day = localDay(); this.d = null; this.busy = false; }
  connectedCallback() { super.connectedCallback(); this.d = { text: '', slot: '', kcal: null, protein: null, ...(this.meal || {}) }; }
  private set(k: string, v: any) { this.d = { ...this.d, [k]: v }; }
  private async save() {
    const { text, slot, kcal, protein } = this.d, m = this.meal;
    if (!text.trim() || this.busy) return;
    this.busy = true;
    const numbers = m && kcal === m.kcal && protein === m.protein ? {} : { kcal, protein };      // the owner's numbers win only when they wrote them
    const r = m?.id ? await call(this.host, 'PUT', `/meals/${m.id}`, { text, slot, ...numbers }) : await call(this.host, 'POST', '/meals', { text, slot, kcal, protein, date: this.day });
    this.busy = false;
    if (r.status === 202) return done(this, true);        // no network: it waits on the device
    if (!r.ok) return;
    if (!m?.id) this.host.toast(r.data.kcal === null ? tr("Written. I'm working out the calories.") : tr('Written'), 'success',
      { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `/meals/${r.data.id}`); done(this, true); } });
    done(this, true);
  }
  private async drop() {
    const m = this.meal, r = await call(this.host, 'DELETE', `/meals/${m.id}`);
    if (!r.ok) return;
    this.host.toast(tr('Deleted'), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'POST', '/meals', { text: m.text, slot: m.slot, kcal: m.kcal, protein: m.protein, date: m.date }); done(this, true); } });
    done(this, true);
  }
  render() {
    const d = this.d;
    return html`<hxk-dialog open heading=${this.meal?.id ? tr('Correct the meal') : tr('What did you eat?')} @close=${() => done(this, false)}>
      <div class="form" @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter') void this.save(); }}>
        ${this.day !== localDay() ? html`<span class="muted small">${dayName(this.day)}</span>` : nothing}
        <hxk-field label=${tr('What')} placeholder=${tr('E.g. pasta with tomato and salad')} .value=${d.text} @change=${(e: any) => this.set('text', e.detail)}></hxk-field>
        <div class="chips">${Object.entries(SLOTS).map(([k, v]) => html`<button class="chip" aria-pressed=${d.slot === k} @click=${() => this.set('slot', d.slot === k && !this.meal?.id ? '' : k)}>${v}</button>`)}</div>
        <div class="pair"><hxk-field label=${tr('Calories')} type="int" .value=${d.kcal ?? ''} @change=${(e: any) => this.set('kcal', e.detail)}></hxk-field>
          <hxk-field label=${tr('Protein')} type="int" unit="g" .value=${d.protein ?? ''} @change=${(e: any) => this.set('protein', e.detail)}></hxk-field></div>
        <span class="muted small">${tr("If you don't know the numbers leave them empty: I estimate them.")}</span></div>
      <div slot="footer" class="acts" style="margin:0">${this.meal?.id ? html`<hxk-button variant="ghost" @click=${() => this.drop()}>${tr('Delete')}</hxk-button>` : nothing}
        <hxk-button variant="primary" ?disabled=${!d.text.trim() || this.busy} @click=${() => this.save()}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }
}

export class DemeterDish extends HestiaElement {
  static properties = { ...HestiaElement.properties, day: {}, slotName: {}, plan: { attribute: false }, proposed: {}, text: { state: true }, people: { state: true }, ideas: { state: true }, busy: { state: true } };
  declare day: string; declare slotName: string; declare plan: any; declare proposed: string; declare text: string; declare people: number | null; declare ideas: any[] | null | undefined; declare busy: string;
  static styles = [...HestiaElement.styles, foodStyles, css`.opts { display: grid; gap: 8px; }`];
  constructor() { super(); this.day = localDay(); this.slotName = 'dinner'; this.plan = null; this.proposed = ''; this.text = ''; this.people = null; this.ideas = undefined; this.busy = ''; }
  connectedCallback() { super.connectedCallback(); this.text = this.plan?.text ?? this.proposed; this.people = this.plan?.people ?? null; }
  private async put(body: any) {
    if (this.busy) return;
    this.busy = 'save';
    const r = await call(this.host, 'PUT', '/plan', { date: this.day, slot: this.slotName, people: this.people, ...body });
    this.busy = '';
    if (r.ok || r.status === 202) done(this, true);
  }
  private async empty() {
    const old = this.plan, r = await call(this.host, 'DELETE', '/plan', undefined, { date: this.day, slot: this.slotName });
    if (!r.ok) return;
    this.host.toast(tr('Removed'), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'PUT', '/plan', old); done(this, true); } });
    done(this, true);
  }
  private async ask() {
    this.busy = 'ideas';
    const again = !!this.ideas?.length, r = await call(this.host, 'POST', '/ideas', { date: this.day, slot: this.slotName, wish: again ? tr('Something different') : this.text !== (this.plan?.text ?? this.proposed) ? this.text : '' });
    this.busy = '';
    if (r.ok) this.ideas = r.data.options;
  }
  render() {
    const text = this.text.trim();
    return html`<hxk-dialog open heading=${`${SLOTS[this.slotName]} · ${dayName(this.day)}`} @close=${() => done(this, false)}>
      <div class="form"><hxk-field label=${tr('What do you want to eat?')} placeholder=${tr('E.g. salmon and potatoes')} .value=${this.text} @change=${(e: any) => (this.text = e.detail)}
          @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter' && text) void this.put({ text }); }}></hxk-field>
        <hxk-field label=${tr('How many at the table')} type="int" .value=${this.people ?? ''} placeholder="1" @change=${(e: any) => (this.people = e.detail)}></hxk-field>
        ${this.ideas === undefined ? nothing : this.ideas?.length ? html`<div class="opts">${this.ideas.map(o => html`<button class="opt" @click=${() => this.put(o)}><b>${o.text}</b><small>${amounts(o)}</small></button>`)}</div>`
          : html`<span class="muted small">${tr('No idea came this time: ask again, maybe with a wish (fish, quick, something light).')}</span>`}
        <div class="acts" style="margin:0"><hxk-button size="sm" icon="sparkle" ?disabled=${!!this.busy} @click=${() => this.ask()}>${this.busy === 'ideas' ? tr("I'm thinking…") : this.ideas?.length ? tr('Other ideas') : tr('Give me some ideas')}</hxk-button>
          <hxk-button size="sm" ?disabled=${!!this.busy} @click=${() => this.put({ text: '', out: true })}>${tr("I'm eating out")}</hxk-button></div></div>
      <div slot="footer" class="acts" style="margin:0">${this.plan ? html`<hxk-button variant="ghost" @click=${() => this.empty()}>${tr('Leave it empty')}</hxk-button>` : nothing}
        <hxk-button variant="primary" ?disabled=${!text || !!this.busy} @click=${() => this.put({ text })}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }
}
