/**
 * <demeter-week> — «The week at the table» (docs/work/2026-12-22-pages-redesign §3.11): lunch and dinner of seven days, the empty
 * ones filled with proposals only when asked, and the shopping list that comes out of the dishes.
 */
import { HestiaElement, css, html, locale, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { SLOTS, call, dayName, foodSide, foodStyles, localDay, noon, num, shift, weekday } from './util';

export class DemeterWeek extends HestiaElement {
  static properties = { ...HestiaElement.properties, w: { state: true }, shop: { state: true }, now: { state: true }, dish: { state: true }, thinking: { state: true }, add: { state: true } };
  declare w: any; declare shop: any; declare now: any; declare dish: any; declare thinking: boolean; declare add: string;
  private start = ''; private later?: ReturnType<typeof setTimeout>;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, css`
    .wk { display: grid; grid-template-columns: 64px repeat(7, minmax(0, 1fr)); grid-template-rows: auto repeat(var(--n), minmax(86px, auto)); grid-auto-flow: column; gap: 8px; margin-bottom: 18px; } .wk > section { display: contents; }
    .h { text-align: center; font-weight: 600; font-size: 14px; color: var(--text-2); padding-bottom: 3px; } .now .h { color: var(--accent); } .s { align-self: center; color: var(--text-2); font-size: 14px; }
    .c { border-radius: var(--radius-lg); border: 1.5px solid transparent; background: var(--surface-2); padding: 10px 11px; color: var(--text); font: inherit; font-size: 14px; line-height: 1.3; text-align: left; vertical-align: top; cursor: pointer; display: flex; flex-direction: column; gap: 3px; overflow-wrap: anywhere; hyphens: auto; }
    .c .tx { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; } .c small { color: var(--text-2); } .c:hover { border-color: var(--border-strong); } .now .c { border-color: var(--accent); background: var(--surface); } .c.ate { color: var(--text-2); } .past .c { opacity: .75; }
    .c.none, .now .c.none { border: 1.5px dashed var(--border-strong); background: none; color: var(--text-3); align-items: center; justify-content: center; } .c.none:hover { border-color: var(--accent); color: var(--accent); } .past .c.none { border-color: transparent; }
    .c.idea, .now .c.idea { border: 1.5px dashed var(--accent); background: var(--accent-soft); }
    .ask { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; background: var(--accent-soft); border-radius: var(--radius-lg); padding: 12px 15px; margin-bottom: 16px; } .ask span { flex: 1; min-width: 180px; }
    .buy { columns: 2; column-gap: 28px; } .b { display: flex; align-items: center; break-inside: avoid; } .b .tick { padding: 6px 0; } .b .o { width: 22px; height: 22px; border-radius: 7px; } .b [aria-checked=true] { color: var(--text-3); }
    .it::first-letter { text-transform: uppercase; } form { display: flex; gap: 8px; margin-top: 12px; } form input { flex: 1; min-width: 0; }
    @media (max-width: 760px) { .wk { display: block; margin-bottom: 14px; } .wk > .s, .wk > .corner { display: none; } .wk > section { display: grid; grid-template-columns: 58px minmax(0, 1fr); gap: 6px 10px; padding: 10px 0; border-bottom: 1px solid var(--border); } .wk > section:last-child { border: 0; }
      .wk.cur > .past { display: none; } .h { grid-row: 1 / span var(--n); text-align: left; } .c { grid-column: 2; flex-direction: row; align-items: center; gap: 8px; padding: 8px 12px; min-height: 40px; } .c::before { content: attr(data-slot); color: var(--text-3); font-size: 13px; flex: none; width: 68px; hyphens: none; overflow-wrap: normal; } .c.none, .now .c.none { justify-content: flex-start; } .buy { columns: 1; } }`];
  constructor() { super(); this.w = undefined; this.shop = null; this.now = null; this.dish = null; this.thinking = false; this.add = ''; }
  connectedCallback() { super.connectedCallback(); foodSide(this.host, 'week'); this.start = this.ctx?.query?.week ?? ''; void this.load(); this.onHost('refresh', () => this.load()); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.later); }
  private async load(tries = 0) {
    const [w, s, t] = await Promise.all([call(this.host, 'GET', '/week', undefined, { start: this.start }), call(this.host, 'GET', '/shopping'), call(this.host, 'GET', '/today')]);
    if (!w.ok) { this.w ??= null; return; }
    this.w = w.data; this.shop = s.ok ? s.data : this.shop; this.now = t.ok ? t.data : null;
    clearTimeout(this.later);                                               // what to buy for a dish just written arrives a moment later
    if (tries < 3 && w.data.days.some((d: any) => Object.values(d.cells).some((c: any) => c.plan && !c.plan.out && !c.plan.buy.length && Date.now() - Date.parse(c.plan.at) < 60000))) this.later = setTimeout(() => this.load(tries + 1), 4000);
  }
  private go(n: number) { this.start = shift(this.w.from, 7 * n); void this.load(); }
  private async fill() {
    this.thinking = true;
    const r = await call(this.host, 'POST', '/week/ideas', { start: this.start });
    this.thinking = false;
    if (!r.ok) return;
    this.w = r.data;
    if (!r.data.ideas) this.host.toast(tr('No idea came this time: ask again, maybe with a wish (fish, quick, something light).'), 'warning');
  }
  private async answer(yes: boolean) { const r = await call(this.host, 'POST', '/week/answer', { start: this.start, yes }); if (r.ok) await this.load(); }
  private async buy(x: any) {
    this.shop = { ...this.shop, items: this.shop.items.map((i: any) => i.id === x.id ? { ...i, done: !x.done } : i) };
    const r = await call(this.host, 'PUT', `/shopping/${x.id}`, { done: !x.done });
    if (!r.ok && r.status !== 202) await this.load();
  }
  private async put(e: Event) { e.preventDefault(); const r = await call(this.host, 'POST', '/shopping', { text: this.add }); if (r.ok || r.status === 202) this.add = ''; if (r.ok) this.shop = r.data; }
  private async drop(x: any) { const r = await call(this.host, 'DELETE', `/shopping/${x.id}`); if (r.ok) await this.load(); }

  // ── words ───────────────────────────────────────────────────────────
  private get past() { return shift(this.w.from, 6) < localDay(); }
  private heading(): string {
    const n = this.w.holes.length;
    return this.past ? tr('What you ate that week.') : !n ? tr('The week at the table is ready.') : n <= 3 ? tr('The week at the table is almost ready.') : tr('What do we eat this week?');
  }
  private under(): string {
    const h = this.w.holes;
    if (this.past || !h.length) return '';
    if (h.length > 1) return tr('{0} meals are still to be decided.', h.length);
    return h[0].slot === 'dinner' ? tr("Only {0}'s dinner is missing.", weekday(h[0].date)) : tr("Only {0}'s lunch is missing.", weekday(h[0].date));
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private cell(d: any, slot: string) {
    const c = d.cells[slot] ?? { eaten: [], plan: null, idea: null }, ate = c.eaten.length, p = c.plan, x = c.idea;
    const text = ate ? c.eaten.join(', ') : p ? p.out ? tr('Out') : p.text : x ? x.text : '';
    const old = d.date < localDay();
    return html`<button class="c ${ate ? 'ate' : p ? '' : x ? 'idea' : 'none'}" data-slot=${SLOTS[slot]} aria-label=${`${SLOTS[slot]}, ${dayName(d.date)}: ${text || tr('empty')}`}
      title=${text} @click=${() => ate || old ? this.host.navigate('today', { day: d.date }) : (this.dish = { date: d.date, slot, plan: p, text: x?.text })}>${text && c.icon ? html`<hxk-icon name=${c.icon} size="18" tone="muted"></hxk-icon>` : nothing}${text ? html`<span class="tx">${text}</span>` : (old ? '' : html`<hxk-icon name="plus" size="18"></hxk-icon>`)}${!ate && p?.people > 1 ? html`<small>${tr('{0} people', p.people)}</small>` : nothing}</button>`;
  }
  private shopping() {
    const s = this.shop;
    if (!s) return nothing;
    const near = s.until && s.until > localDay() && s.until < shift(localDay(), 7);
    return html`<div class="card"><h2>${near ? tr('To buy to get to {0}', weekday(s.until)) : tr('Shopping list')}</h2>
      ${s.items.length ? html`<div class="buy">${s.items.map((x: any) => html`<div class="b"><button class="tick" role="checkbox" aria-checked=${x.done} title=${x.for.join(', ')} @click=${() => this.buy(x)}><span class="o"><hxk-icon name="check" size="13"></hxk-icon></span><span class="it">${x.text}</span></button>
        ${x.mine && !x.for.length ? html`<hxk-button size="sm" variant="ghost" icon="x" title=${tr('Take it off')} @click=${() => this.drop(x)}></hxk-button>` : nothing}</div>`)}</div>`
        : html`<p class="muted" style="margin:0">${tr('Choose the dishes above and I write here what is needed.')}</p>`}
      <form @submit=${(e: Event) => this.put(e)}><input placeholder=${tr('Milk, eggs…')} aria-label=${tr('Add to the shopping list')} .value=${this.add} @input=${(e: any) => (this.add = e.target.value)}><hxk-button ?disabled=${!this.add.trim()} @click=${(e: Event) => this.put(e)}>${tr('Add')}</hxk-button></form></div>`;
  }
  private today() {
    const t = this.now;
    if (!t) return nothing;
    const text = t.left === null ? tr('So far {0} calories.', num(t.kcal)) : t.left < 0 ? tr('Today you are {0} calories over.', num(-t.left)) : t.protein_left > 0 ? tr('You have {0} calories and {1} grams of protein left.', num(t.left), num(t.protein_left)) : tr('You have {0} calories left today.', num(t.left));
    return html`<div class="card"><h2>${tr('Today')}</h2>${text}<div class="acts"><hxk-button @click=${() => this.host.navigate('today', { new: '1' })}>${tr('Write a meal')}</hxk-button></div></div>`;
  }
  render() {
    const w = this.w;
    if (w === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (w === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const wide = w.holes.length > 0 && !w.ideas;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Nutrition')} heading=${this.heading()} sub=${this.under()}>
        <div class="row"><hxk-button variant="ghost" icon="chevron-left" title=${tr('Week before')} @click=${() => this.go(-1)}></hxk-button><hxk-button variant="ghost" icon="chevron-right" title=${tr('Week after')} @click=${() => this.go(1)}></hxk-button></div>
        ${wide ? html`<hxk-button variant="primary" ?disabled=${this.thinking} @click=${() => this.fill()}>${this.thinking ? tr("I'm thinking…") : tr('Fill the empty ones')}</hxk-button>` : nothing}</hxk-hero>
      ${w.ideas ? html`<div class="ask"><span>${tr('The dashed ones are my ideas. Touch one to change it.')}</span><hxk-button variant="primary" @click=${() => this.answer(true)}>${tr("They're fine")}</hxk-button>
        <hxk-button ?disabled=${this.thinking} @click=${() => this.fill()}>${this.thinking ? tr("I'm thinking…") : tr('Other ideas')}</hxk-button><hxk-button variant="ghost" @click=${() => this.answer(false)}>${tr('No, thanks')}</hxk-button></div>` : nothing}
      <div class="card" style="margin-bottom:18px"><div class="wk ${this.past ? '' : 'cur'}" style="--n:${w.slots.length};margin:0"><span class="corner"></span>${w.slots.map((s: string) => html`<span class="s">${SLOTS[s]}</span>`)}
        ${w.days.map((d: any) => html`<section class="${d.date === w.today ? 'now' : d.date < w.today ? 'past' : ''}"><span class="h">${noon(d.date).toLocaleDateString(locale(), { weekday: 'short', day: 'numeric' })}</span>${w.slots.map((s: string) => this.cell(d, s))}</section>`)}</div></div>
      <div class="split">${this.shopping()}<div class="r">${this.today()}</div></div>
      <hxk-say placeholder=${tr('Thursday evening we are four…')} .hints=${{ page: 'food_week', week: w.from }}></hxk-say>
      ${this.dish ? html`<demeter-dish .host=${this.host} .day=${this.dish.date} .slotName=${this.dish.slot} .plan=${this.dish.plan} .proposed=${this.dish.text ?? ''} @done=${(e: CustomEvent) => { this.dish = null; if (e.detail) void this.load(); }}></demeter-dish>` : nothing}
    </div>`;
  }
}
