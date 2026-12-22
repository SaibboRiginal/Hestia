/** The other pages of the space: the supplements, the diet, how the owner is eating; and the widget of Home. */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { TIMES, WEEK, call, dayName, foodSide, foodStyles, localDay, num } from './util';

export class DemeterDiet extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true } };
  declare d: any;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles];
  constructor() { super(); this.d = undefined; }
  connectedCallback() { super.connectedCallback(); foodSide(this.host, 'diet'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/diet'); this.d = r.ok ? { ...r.data, rules: (r.data.rules || []).join('\n') } : null; }
  private async save() { const r = await call(this.host, 'PUT', '/diet', this.d); if (r.ok) { this.host.toast(tr('Saved'), 'success'); void this.load(); } }
  render() {
    const d = this.d;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const set = (k: string) => (e: any) => { this.d = { ...this.d, [k]: e.detail }; };
    return html`<div class="page">
      <hxk-hero kicker=${tr('Nutrition')} heading=${d.kcal ? tr('Your goal is {0} calories a day.', num(d.kcal)) : tr('How much would you like to eat?')} sub=${tr('I follow it when I count what is left and when I give you ideas.')}></hxk-hero>
      <div class="card form" style="max-width:720px"><div class="pair"><hxk-field label=${tr('Calories per day')} type="int" .value=${d.kcal ?? ''} @change=${set('kcal')}></hxk-field>
          <hxk-field label=${tr('Protein per day')} type="int" unit="g" .value=${d.protein ?? ''} @change=${set('protein')}></hxk-field></div>
        <hxk-field label=${tr('Rules (one per line)')} type="textarea" placeholder=${tr('E.g. no sugar in the evening')} .value=${d.rules} @change=${set('rules')}></hxk-field>
        <hxk-field label=${tr('What you like and what you never want')} type="textarea" .value=${d.notes || ''} @change=${set('notes')}></hxk-field>
        <div><hxk-button variant="primary" @click=${() => this.save()}>${tr('Save')}</hxk-button></div></div>
      <hxk-say placeholder=${tr("I don't like fennel and I want to eat less meat…")} .hints=${{ page: 'food_diet' }}></hxk-say></div>`;
  }
}

export class DemeterSupplements extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, draft: { state: true } };
  declare items: any[] | null | undefined; declare draft: any;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, css`.sp { display: flex; gap: 10px; align-items: center; padding: 11px 0; border-bottom: 1px solid var(--border); flex-wrap: wrap; } .sp:last-child { border: 0; } .sp .w { flex: 1; min-width: 170px; } .sp small { display: block; color: var(--text-2); } .off .w { opacity: .55; }`];
  constructor() { super(); this.items = undefined; this.draft = null; }
  connectedCallback() { super.connectedCallback(); foodSide(this.host, 'supplements'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/supplements', undefined, { all: true }); this.items = r.ok ? r.data.items : null; }
  private async save() {
    const d = this.draft, r = d.id ? await call(this.host, 'PUT', `/supplements/${d.id}`, d) : await call(this.host, 'POST', '/supplements', d);
    if (r.ok) { this.draft = null; this.host.toast(tr("Saved: it's in the week plan"), 'success'); void this.load(); }
  }
  private async erase(s: any) { if (await this.host.confirm(tr('Delete?'), s.name, { label: tr('Delete'), danger: true })) { await call(this.host, 'DELETE', `/supplements/${s.id}`); void this.load(); } }
  private editor() {
    const d = this.draft, set = (k: string, v: any) => { this.draft = { ...this.draft, [k]: v }; }, days: number[] = d.days || [];
    return html`<hxk-dialog open heading=${d.id ? d.name : tr('New supplement')} @close=${() => (this.draft = null)}><div class="form">
      <div class="pair"><hxk-field label=${tr('Name')} .value=${d.name || ''} @change=${(e: any) => set('name', e.detail)}></hxk-field>
        <hxk-field label=${tr('Dose')} placeholder=${tr('E.g. 1 tablet')} .value=${d.dose || ''} @change=${(e: any) => set('dose', e.detail)}></hxk-field></div>
      <div class="chips">${Object.entries(TIMES).map(([k, v]) => html`<button class="chip" aria-pressed=${(d.time_of_day || 'morning') === k} @click=${() => set('time_of_day', k)}>${v}</button>`)}</div>
      <span class="small muted">${tr('Days (none = every day)')}</span>
      <div class="chips">${WEEK.map((w, i) => html`<button class="chip" aria-pressed=${days.includes(i)} @click=${() => set('days', days.includes(i) ? days.filter(x => x !== i) : [...days, i])}>${w}</button>`)}</div>
      <div class="chips"><button class="chip" aria-pressed=${!!d.training_days_only} @click=${() => set('training_days_only', !d.training_days_only)}>${tr('Only on workout days')}</button>
        <button class="chip" aria-pressed=${!!d.with_food} @click=${() => set('with_food', !d.with_food)}>${tr('With food')}</button></div></div>
      <div slot="footer" class="acts" style="margin:0">${d.id ? html`<hxk-button variant="ghost" @click=${() => { this.draft = null; void this.erase(d); }}>${tr('Delete')}</hxk-button>` : nothing}
        <hxk-button variant="primary" ?disabled=${!d.name?.trim()} @click=${() => this.save()}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }
  render() {
    const all = this.items;
    if (all === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (all === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const on = all.filter(s => s.status === 'active').length;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Supplements')} heading=${!on ? tr('You take no supplement now.') : on === 1 ? tr('You take one supplement.') : tr('You take {0} supplements.', on)} sub=${tr('Tell me what and when: I remind you at the right moment of the day.')}>
        <hxk-button variant="primary" @click=${() => { this.draft = { time_of_day: 'morning', days: [] }; }}>${tr('Add')}</hxk-button></hxk-hero>
      ${all.length ? html`<div class="card">${all.map(s => html`<div class="sp ${s.status === 'paused' ? 'off' : ''}"><div class="w"><b>${s.name}</b>
          <small>${[s.dose, TIMES[s.time_of_day].toLowerCase(), s.days?.length ? s.days.map((i: number) => WEEK[i]).join(' ') : s.training_days_only ? '' : tr('every day'), s.training_days_only ? tr('on workout days') : '', s.with_food ? tr('with food') : '', s.status === 'paused' ? tr('paused') : ''].filter(Boolean).join(', ')}</small></div>
          <hxk-button size="sm" @click=${() => { this.draft = { ...s }; }}>${tr('Change')}</hxk-button>
          <hxk-button size="sm" variant="ghost" @click=${async () => { await call(this.host, 'PUT', `/supplements/${s.id}`, { status: s.status === 'paused' ? 'active' : 'paused' }); void this.load(); }}>${s.status === 'paused' ? tr('Resume') : tr('Pause')}</hxk-button></div>`)}</div>` : nothing}
      <hxk-say placeholder=${tr('I take vitamin D every morning')} .hints=${{ page: 'food_supplements' }}></hxk-say>${this.draft ? this.editor() : nothing}</div>`;
  }
}

export class DemeterHistory extends HestiaElement {
  static properties = { ...HestiaElement.properties, h: { state: true } };
  declare h: any;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, css`
    .bars { position: relative; display: flex; align-items: flex-end; gap: 3px; height: 190px; margin-top: 6px; } .bars button { flex: 1; min-width: 0; height: 100%; padding: 0; border: 0; background: none; cursor: pointer; display: flex; align-items: flex-end; } .bars i { display: block; width: 100%; min-height: 3px; border-radius: 6px 6px 2px 2px; background: var(--cal-5); opacity: .75; } .bars .part i { opacity: .35; } .bars .none i { background: var(--surface-3); opacity: 1; } .bars button:hover i { opacity: 1; }
    .goal { position: absolute; left: 0; right: 0; border-top: 1.5px dashed var(--text-3); pointer-events: none; } .goal span { position: absolute; right: 0; top: -20px; font-size: 12.5px; color: var(--text-2); } .ax { display: flex; justify-content: space-between; color: var(--text-3); font-size: 13px; margin-top: 7px; }
    .of { display: flex; justify-content: space-between; gap: 12px; padding: 7px 0; } .of span:last-child { color: var(--text-2); white-space: nowrap; }`];
  constructor() { super(); this.h = undefined; }
  connectedCallback() { super.connectedCallback(); foodSide(this.host, 'history'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/history', undefined, { days: 30 }); if (r.ok) this.h = r.data; else this.h ??= null; }
  render() {
    const h = this.h;
    if (h === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (h === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const top = Math.max(h.kcal_target ?? 0, ...h.days.map((d: any) => d.kcal), 1) * 1.08, gap = h.kcal !== null && h.kcal_target ? h.kcal - h.kcal_target : null;
    const sub = h.kcal === null ? tr('Write at least two meals a day and I can tell you.') : gap === null ? tr('Counting the {0} days you wrote in full.', h.whole)
      : Math.abs(gap) <= h.kcal_target * .05 ? tr('Right on your goal, over the {0} days you wrote in full.', h.whole) : gap > 0 ? tr('{0} more than your goal, over the {1} days you wrote in full.', num(gap), h.whole) : tr('{0} less than your goal, over the {1} days you wrote in full.', num(-gap), h.whole);
    return html`<div class="page">
      <hxk-hero kicker=${tr("How I'm eating")} heading=${h.kcal === null ? tr("I don't know yet how you are eating.") : tr('You eat about {0} calories a day.', num(h.kcal))} sub=${sub}></hxk-hero>
      <div class="card" style="margin-bottom:18px"><h2>${tr('The last 30 days')}</h2><div class="bars">${h.kcal_target ? html`<div class="goal" style="bottom:${100 * h.kcal_target / top}%"><span>${tr('goal {0}', num(h.kcal_target))}</span></div>` : nothing}
          ${h.days.map((d: any) => html`<button class=${!d.meals ? 'none' : d.meals < 2 || d.unknown ? 'part' : ''} title=${`${dayName(d.date)}: ${d.meals ? `${num(d.kcal)} kcal · ${d.what.join(', ')}` : tr('nothing written')}`} aria-label=${`${dayName(d.date)}: ${num(d.kcal)}`} @click=${() => this.host.navigate('today', d.date === localDay() ? {} : { day: d.date })}><i style="height:${100 * d.kcal / top}%"></i></button>`)}</div>
        <div class="ax"><span>${dayName(h.days[0].date)}</span><span>${tr('Today')}</span></div></div>
      <div class="split">${h.often.length ? html`<div class="card"><h2>${tr('What you eat most often')}</h2>${h.often.map((o: any) => html`<div class="of"><span>${o.text}</span><span>${tr('{0} times', o.times)}</span></div>`)}</div>` : nothing}
        ${h.protein !== null ? html`<div class="card"><h2>${tr('Protein')}</h2>${h.protein_target ? tr('About {0} grams a day, the goal is {1}.', num(h.protein), num(h.protein_target)) : tr('About {0} grams a day.', num(h.protein))}</div>` : nothing}</div>
      <hxk-say placeholder=${tr('Am I eating enough protein?')} .hints=${{ page: 'food_history' }}></hxk-say></div>`;
  }
}

export class DemeterWidget extends HestiaElement {
  static properties = { ...HestiaElement.properties, s: { state: true } };
  declare s: any;
  static styles = [...HestiaElement.styles, css`:host { display: block; height: 100%; } button { display: grid; gap: 3px; width: 100%; border: 0; background: none; color: inherit; font: inherit; text-align: left; padding: 0; cursor: pointer; } b { font-size: 24px; letter-spacing: -.01em; } b small { font-size: 14px; font-weight: 400; color: var(--text-2); } .l { height: 8px; border-radius: 99px; background: var(--surface-3); overflow: hidden; margin: 5px 0; } .l i { display: block; height: 100%; background: var(--cal-5); border-radius: 99px; }`];
  constructor() { super(); this.s = undefined; }
  connectedCallback() { super.connectedCallback(); void this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/today'); if (r.ok) this.s = r.data; else this.s ??= null; }
  render() {
    const s = this.s;
    if (s === undefined) return html`<hxk-state kind="loading"></hxk-state>`;
    if (s === null) return html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`;
    const next = s.planned.find((p: any) => p.slot === s.slot && !p.out), todo = s.supplements.filter((x: any) => !x.taken).map((x: any) => x.name).join(', ');
    return html`<button @click=${() => this.host.navigate('today')}><b>${num(s.left === null ? s.kcal : Math.abs(s.left))} <small>${s.left === null ? tr('calories eaten') : s.left < 0 ? tr('calories over') : tr('calories left')}</small></b>
      ${s.kcal_target ? html`<span class="l"><i style="width:${Math.min(100, 100 * s.kcal / s.kcal_target)}%"></i></span>` : nothing}
      ${this.ctx?.size === 's' ? nothing : html`${next ? html`<span class="small">${next.text}</span>` : nothing}${todo ? html`<span class="small muted">${tr('To take: {0}', todo)}</span>` : nothing}`}</button>`;
  }
}
