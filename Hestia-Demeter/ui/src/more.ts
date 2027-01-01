/** The other pages of the space: the diet, how the owner is eating; and the widget of Home. */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { call, dayName, foodSide, foodStyles, localDay, num } from './util';

const SUITS: [string, string, string, string][] = [['yes', tr('food::Fine'), 'check-circle', 'success'], ['careful', tr('With care'), 'alert', 'warning'], ['no', tr('food::Never'), 'x', 'danger']];

export class DemeterDiet extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true }, food: { state: true } };
  declare d: any; declare food: string;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, css`.fl { display: grid; gap: 7px; } .fl b { display: flex; gap: 8px; align-items: center; } .chip hxk-icon { vertical-align: -2px; margin-left: 5px; }`];
  constructor() { super(); this.d = undefined; this.food = ''; }
  connectedCallback() { super.connectedCallback(); foodSide(this.host, 'diet'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/diet'); this.d = r.ok ? { ...r.data, rules: (r.data.rules || []).join('\n'), intolerances: (r.data.intolerances || []).join(', ') } : null; }
  private async save() { const r = await call(this.host, 'PUT', '/diet', this.d); if (r.ok) { this.host.toast(tr('Saved'), 'success'); void this.load(); } }
  private suits(k: string) {
    const x = this.food.trim(), foods = Object.fromEntries(SUITS.map(([j]) => [j, [...(this.d.foods?.[j] || []).filter((y: string) => y.toLowerCase() !== x.toLowerCase()), ...(j === k ? [x] : [])]]));
    this.d = { ...this.d, foods }; this.food = '';
  }
  render() {
    const d = this.d;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const set = (k: string) => (e: any) => { this.d = { ...this.d, [k]: e.detail }; };
    return html`<div class="page">
      <hxk-hero kicker=${tr('Nutrition')} heading=${d.kcal ? tr('Your goal is {0} calories a day.', num(d.kcal)) : tr('How much would you like to eat?')} sub=${tr('I follow it when I count what is left and when I give you ideas.')}></hxk-hero>
      <div class="card form" style="max-width:720px"><div class="pair"><hxk-field label=${tr('Calories per day')} type="int" .value=${d.kcal ?? ''} @change=${set('kcal')}></hxk-field>
          <hxk-field label=${tr('Protein per day')} type="int" unit="g" .value=${d.protein ?? ''} @change=${set('protein')}></hxk-field></div>
        <hxk-field label=${tr('The weight I want')} type="float" unit="kg" .value=${d.target_weight ?? ''} @change=${set('target_weight')}></hxk-field>
        <hxk-field label=${tr('Intolerances and allergies')} placeholder=${tr('E.g. lactose, peanuts')} .value=${d.intolerances} @change=${set('intolerances')}></hxk-field>
        <div class="fl"><hxk-field label=${tr('How a food suits you')} placeholder=${tr('Write a food, then choose')} .value=${this.food} @change=${(e: any) => (this.food = e.detail)}></hxk-field>
          ${SUITS.map(([k, label, icon, tone]) => html`<div><button class="chip" ?disabled=${!this.food.trim()} @click=${() => this.suits(k)}><hxk-icon name=${icon} size="15" tone=${tone} style="margin:0 5px 0 0"></hxk-icon>${label}</button>
            <span class="chips" style="display:inline-flex;margin-left:6px">${(d.foods?.[k] || []).map((x: string) => html`<button class="chip" title=${tr('Remove')} @click=${() => { this.d = { ...this.d, foods: { ...this.d.foods, [k]: this.d.foods[k].filter((y: string) => y !== x) } }; }}>${x}<hxk-icon name="x" size="12"></hxk-icon></button>`)}</span></div>`)}</div>
        <hxk-field label=${tr('Rules (one per line)')} type="textarea" placeholder=${tr('E.g. no sugar in the evening')} .value=${d.rules} @change=${set('rules')}></hxk-field>
        <hxk-field label=${tr('What you like and what you never want')} type="textarea" .value=${d.notes || ''} @change=${set('notes')}></hxk-field>
        <div><hxk-button variant="primary" @click=${() => this.save()}>${tr('Save')}</hxk-button></div></div>
      <hxk-say placeholder=${tr("I don't like fennel and I want to eat less meat…")} .hints=${{ page: 'food_diet' }}></hxk-say></div>`;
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
    const next = s.planned.find((p: any) => p.slot === s.slot && !p.out), todo = s.groups.filter((g: any) => !g.done).map((g: any) => g.title).join(', ');
    return html`<button @click=${() => this.host.navigate('today')}><b>${num(s.left === null ? s.kcal : Math.abs(s.left))} <small>${s.left === null ? tr('calories eaten') : s.left < 0 ? tr('calories over') : tr('calories left')}</small></b>
      ${s.kcal_target ? html`<span class="l"><i style="width:${Math.min(100, 100 * s.kcal / s.kcal_target)}%"></i></span>` : nothing}
      ${this.ctx?.size === 's' ? nothing : html`${next ? html`<span class="small">${next.text}</span>` : nothing}${todo ? html`<span class="small muted">${tr('To take: {0}', todo)}</span>` : nothing}`}</button>`;
  }
}
