/**
 * <demeter-eat> — «What did you eat?» (docs/work/2026-12-24-day-in-one-tap §3.5): the dishes he eats are buttons, also per
 * restaurant, with rough calories; one tap writes it. A new dish is a name, said once; a photo only when he wants.
 */
import { HestiaElement, css, html, nothing, talkStyles, tapStyles, tr } from '@hestia/webui-sdk';
import { call, foodSide, foodStyles, localDay, num, slotIcon, withWaiting } from './util';

const fresh = () => crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

export class DemeterEat extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true }, slotName: { state: true }, place: { state: true }, text: { state: true }, kcal: { state: true }, busy: { state: true }, edit: { state: true }, where: { state: true } };
  declare d: any; declare slotName: string; declare place: string; declare text: string; declare kcal: number | null; declare busy: string; declare edit: any; declare where: boolean;
  private sending = fresh(); private protein: number | null = null;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, tapStyles, css`
    .dishes { display: grid; grid-template-columns: repeat(auto-fill, minmax(158px, 1fr)); gap: 11px; }
    .dish { position: relative; display: flex; flex-direction: column; min-height: 104px; padding: 14px 15px; border-radius: 22px; border: 1px solid var(--border); background: var(--surface); color: var(--text); font: inherit; text-align: left; cursor: pointer; box-shadow: var(--shadow-1); -webkit-touch-callout: none; user-select: none; }
    .dish:hover { border-color: var(--accent); } .dish:active { transform: scale(.975); } .dish:disabled { opacity: .55; } .dish b { font-size: 16px; line-height: 1.25; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; padding-right: 22px; } .dish small { margin-top: auto; padding-top: 8px; color: var(--text-2); font-size: 14px; }
    .wrapd { position: relative; display: grid; } .mo { position: absolute; right: 4px; top: 4px; width: 40px; height: 40px; border: 0; background: none; color: var(--text-3); display: grid; place-items: center; cursor: pointer; border-radius: 50%; }
    .plan { border-color: var(--accent); background: var(--accent-soft); }
    .new { display: flex; gap: 8px; align-items: center; padding: 10px; } .new input { flex: 1; min-width: 0; height: 48px; font-size: 16px; border-radius: 14px; } .new .tap { min-height: 48px; }
    .ate { display: flex; align-items: center; gap: 12px; padding: 10px 0; border-top: 1px solid var(--border); } .ate:first-of-type { border-top: 0; } .ate span.g { flex: 1; min-width: 0; overflow-wrap: anywhere; } .ate small { color: var(--text-3); }
    h2 { font: 650 16px var(--font-sans); margin: 6px 2px 0; }`];
  constructor() { super(); this.d = undefined; this.slotName = ''; this.place = ''; this.text = ''; this.kcal = null; this.busy = ''; this.edit = null; this.where = false; }
  connectedCallback() {
    super.connectedCallback();
    foodSide(this.host, 'eat');
    this.slotName = this.ctx?.query?.slot || '';
    void this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load());
  }
  private every: any[] = [];
  private async load() {
    const r = await call(this.host, 'GET', '/usual', undefined, { slot: this.slotName, place: this.place, limit: 24 });
    if (!r.ok) {                                                            // no network: what is already here, by place
      const all = this.every;
      this.d = this.d ? { ...this.d, slot: this.slotName, place: this.place, dishes: this.place ? all.filter((x: any) => x.place === this.place) : all } : null;
      return;
    }
    this.d = r.data; this.slotName = r.data.slot; if (!this.place) this.every = r.data.dishes;
  }
  /** The day as he left it, also what he wrote without network. */
  private get day() {
    const old = this.d.today, own = old.meals.filter((m: any) => !m.date || m.date === localDay()), late = own.length < old.meals.length;   // the copy of yesterday
    const d = { ...this.d, planned: this.d.planned?.date === localDay() ? this.d.planned : null }, t = late ? { ...old, meals: own, kcal: own.reduce((n: number, m: any) => n + (m.kcal || 0), 0) } : old, plan = d.planned && this.host.waiting?.().some((w: any) => w.path.endsWith('/plan/eaten') && w.body?.date === d.planned.date && w.body?.slot === d.planned.slot);
    const meals = withWaiting(this.host, localDay(), t.meals, { dish: id => [...this.every, ...d.dishes].find(x => x.id === id), plan: slot => (d.planned?.slot === slot ? d.planned : null) });
    const more = meals.filter(m => m.waits).reduce((n, m) => n + (m.kcal || 0), 0) - t.meals.filter((m: any) => !meals.some(x => x.id === m.id)).reduce((n: number, m: any) => n + (m.kcal || 0), 0);
    return { ...d, planned: plan ? null : d.planned, today: { ...t, meals, kcal: Math.max(0, (t.kcal || 0) + more) } };
  }
  private pick(k: 'slotName' | 'place', v: string) { this[k] = k === 'place' && this.place === v ? '' : v; void this.load(); }
  private async eat(body: any, key: string) {
    if (this.busy) return;
    this.busy = key;
    const r = await call(this.host, 'POST', '/eat', { id: this.sending, slot: this.slotName, place: this.place, at: new Date().toISOString(), ...body });
    this.busy = '';
    if (r.status === 202) { this.sending = fresh(); this.text = ''; this.kcal = this.protein = null; this.where = false; return; }   // it waits on the device
    if (!r.ok) return;                                                      // the same id again: it can never be written twice
    this.sending = fresh(); this.text = ''; this.kcal = this.protein = null; this.where = false;
    this.host.toast(r.data.kcal === null || r.data.kcal === undefined ? tr("Written. I'm working out the calories.") : tr('Written: {0}', r.data.text), 'success', { label: tr('Undo'), run: () => this.drop(r.data.id) });
    await this.load();
  }
  private async drop(id: string) { const r = await call(this.host, 'DELETE', `/meals/${id}`); if (r.ok) await this.load(); else this.requestUpdate(); }
  private async planned(p: any) {
    this.busy = 'plan';
    const r = await call(this.host, 'POST', '/plan/eaten', { date: p.date, slot: p.slot });
    this.busy = '';
    if (r.ok) { this.host.toast(tr('Written: {0}', p.text), 'success', { label: tr('Undo'), run: () => this.drop(r.data.id) }); await this.load(); }
  }
  private write() { if (this.text.trim()) void this.eat({ text: this.text.trim(), ...(this.kcal ? { kcal: this.kcal, protein: this.protein } : {}) }, 'new'); }
  private async look() {
    const [f] = await this.host.upload({ accept: 'image/*', maxSide: 1280, capture: true });
    if (!f) return;
    this.busy = 'photo';
    const r = await call(this.host, 'POST', '/dish-photo', f);
    this.busy = '';
    if (!r.ok) return;
    if (!r.data.text) { this.host.toast(tr('I cannot tell what it is: write it in two words.'), 'info'); return; }
    this.text = r.data.text; this.kcal = r.data.kcal ?? null; this.protein = r.data.protein ?? null;
  }
  private async keep() {
    const e = this.edit, r = await call(this.host, 'PUT', `/dishes/${e.id}`, { name: e.name, place: e.place || '', kcal: e.kcal || null, protein: e.protein || null });
    if (r.ok || r.status === 202) { this.edit = null; await this.load(); }
  }
  private async forget() { const r = await call(this.host, 'DELETE', `/dishes/${this.edit.id}`); if (r.ok) { this.edit = null; await this.load(); } }
  private about(d: any): string { return [d.kcal ? tr('about {0} calories', num(d.kcal)) : '', !this.place && d.place ? d.place : ''].filter(Boolean).join(' · '); }

  render() {
    if (this.d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (this.d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const d = this.day, t = d.today, set = (k: string) => (e: any) => (this.edit = { ...this.edit, [k]: e.detail });
    return html`<div class="page">
      <hxk-hero kicker=${tr('Nutrition')} heading=${tr('What did you eat?')} sub=${t.kcal_target ? tr('{0} calories so far, out of {1}.', num(t.kcal), num(t.kcal_target)) : t.kcal ? tr('So far {0} calories.', num(t.kcal)) : ''}></hxk-hero>
      <div class="picks" role="group" aria-label=${tr('Meal')}>${d.slots.map((s: any) => html`<button class="pickb" aria-pressed=${s.id === d.slot} @click=${() => this.pick('slotName', s.id)}>${s.name}</button>`)}</div>
      <div class="picks" role="group" aria-label=${tr('Where')}><button class="pickb" aria-pressed=${!this.place} @click=${() => { this.place = ''; this.where = false; void this.load(); }}>${tr('Anywhere')}</button>
        ${[...d.places, ...(this.place && !d.places.includes(this.place) ? [this.place] : [])].map((p: string) => html`<button class="pickb" aria-pressed=${p === this.place} @click=${() => this.pick('place', p)}><hxk-icon name="map-pin" size="16"></hxk-icon>${p}</button>`)}
        <button class="pickb" @click=${() => (this.where = !this.where)}><hxk-icon name="plus" size="16"></hxk-icon>${tr('Another place')}</button></div>
      ${this.where ? html`<div class="card sheet new"><input autofocus placeholder=${tr('Name of the restaurant')} @keydown=${(e: any) => { if (e.key === 'Enter' && e.target.value.trim()) { this.place = e.target.value.trim(); this.where = false; void this.load(); } }}></div>` : nothing}
      <div class="dishes">
        ${d.planned && !this.place ? html`<button class="dish plan" ?disabled=${!!this.busy} @click=${() => this.planned(d.planned)}><b>${d.planned.text}</b><small>${tr('what you had planned')}</small></button>` : nothing}
        ${d.dishes.map((x: any) => html`<span class="wrapd"><button class="dish" ?disabled=${!!this.busy} @click=${() => this.eat({ dish: x.id, text: x.name }, x.id)}
            @contextmenu=${(e: Event) => { e.preventDefault(); this.edit = { ...x }; }}><b>${x.icon ? html`<hxk-icon name=${x.icon} size="19" tone="muted" style="vertical-align:-4px;margin-right:7px"></hxk-icon>` : nothing}${x.name}</b><small>${this.about(x) || tr("I'm counting…")}</small></button>
          <button class="mo" data-dense title=${tr('Correct')} aria-label=${tr('Correct {0}', x.name)} @click=${() => (this.edit = { ...x })}><hxk-icon name="edit" size="16"></hxk-icon></button></span>`)}</div>
      ${d.dishes.length ? nothing : html`<p class="muted" style="margin:0;font-size:15px">${this.place ? tr('Nothing from here yet. Write it once: next time it is a button.') : tr('Write what you ate once: next time it is a button.')}</p>`}
      <div class="card sheet new"><input placeholder=${this.place ? tr('A new dish from {0}', this.place) : tr('A new dish, in two words')} .value=${this.text} @input=${(e: any) => { this.text = e.target.value; }} @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter') this.write(); }}>
        ${this.text.trim() ? html`<button class="tap main" ?disabled=${!!this.busy} @click=${() => this.write()}>${this.kcal ? tr('Write, about {0}', num(this.kcal)) : tr('Write it')}</button>`
          : html`<button class="tap" ?disabled=${!!this.busy} title=${tr('From a photo')} aria-label=${tr('From a photo')} @click=${() => this.look()}><hxk-icon name=${this.busy === 'photo' ? 'hourglass' : 'camera'} size="20"></hxk-icon></button>`}</div>
      ${t.meals.length ? html`<h2>${tr('Written today')}</h2><div class="card sheet">${t.meals.map((m: any) => html`<div class="ate">${slotIcon(m.slot, m.icon)}<span class="g">${m.text}</span><small>${m.kcal !== null ? num(m.kcal) : m.waits ? tr('to send') : tr("I'm counting…")}</small>
          <hxk-button variant="ghost" icon="x" ?hidden=${!m.id} title=${tr('Take it back')} @click=${() => this.drop(m.id)}></hxk-button></div>`)}</div>` : nothing}
      <hxk-say placeholder=${tr('At lunch a carbonara at Gino…')} .hints=${{ page: 'what did you eat', slot: d.slot, ...(this.place ? { place: this.place } : {}) }}></hxk-say>
      ${this.edit ? html`<hxk-dialog open heading=${tr('Correct the dish')} @close=${() => (this.edit = null)}><div class="form">
          <hxk-field label=${tr('What')} .value=${this.edit.name} @change=${set('name')}></hxk-field><hxk-field label=${tr('Restaurant')} .value=${this.edit.place || ''} @change=${set('place')}></hxk-field>
          <div class="pair"><hxk-field label=${tr('Calories')} type="int" .value=${this.edit.kcal ?? ''} @change=${set('kcal')}></hxk-field><hxk-field label=${tr('Protein')} type="int" unit="g" .value=${this.edit.protein ?? ''} @change=${set('protein')}></hxk-field></div>
          <span class="muted">${tr('Rough numbers are fine: from now on this dish has these.')}</span></div>
        <div slot="footer" class="acts" style="margin:0"><hxk-button variant="ghost" @click=${() => this.forget()}>${tr('Forget it')}</hxk-button><hxk-button variant="primary" @click=${() => this.keep()}>${tr('Save')}</hxk-button></div></hxk-dialog>` : nothing}</div>`;
  }
}
