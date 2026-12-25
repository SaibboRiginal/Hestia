/**
 * <demeter-today> — «Nutrition» (docs/work/2026-12-22-pages-redesign §3.11): what is left for the next meal, what was eaten, the
 * dish that comes (planned, or an idea to say yes to), the supplements. Also shows a day of the past (`?day=`).
 */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { SLOTS, TIMES, amounts, call, dayName, envelope, foodSide, foodStyles, localDay, num, shift, slotIcon, withWaiting } from './util';

export class DemeterToday extends HestiaElement {
  static properties = { ...HestiaElement.properties, s: { state: true }, day: { state: true }, meal: { state: true }, dish: { state: true }, thinking: { state: true }, noIdea: { state: true } };
  declare s: any; declare day: string; declare meal: any; declare dish: any; declare thinking: boolean; declare noIdea: boolean;
  private asked = ''; private later?: ReturnType<typeof setTimeout>;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, css`
    .me { display: flex; gap: 14px; align-items: center; width: 100%; padding: 12px 0; border: 0; border-bottom: 1px solid var(--border); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
    .me .w { flex: 1; min-width: 0; } .me small { color: var(--text-2); display: block; } .me b { display: block; line-height: 1.3; overflow-wrap: anywhere; } .me:hover b { color: var(--accent); } .me .v { text-align: right; white-space: nowrap; font-weight: 600; } .me .v small { font-weight: 400; }
    .next { background: var(--accent-soft); border-radius: var(--radius-xl); padding: 15px 18px; margin-top: 16px; } .next small { color: var(--text-2); } .next b { display: block; font-size: 17px; margin: 2px 0; } .next + .next { margin-top: 10px; } .list > .next:first-child { margin-top: 0; }
    @media (max-width: 1000px) { .r { display: contents; } .split { display: flex; flex-direction: column; align-items: stretch; gap: 14px; } .two { order: -1; } }`];
  constructor() { super(); this.s = undefined; this.day = localDay(); this.meal = null; this.dish = null; this.thinking = false; this.noIdea = false; }
  connectedCallback() {
    super.connectedCallback();
    foodSide(this.host, 'today');
    if (this.ctx?.query?.day) this.day = this.ctx.query.day;
    if (this.ctx?.query?.new === '1') this.meal = {};
    void this.load(); this.onHost('refresh', () => this.load());
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.later); }
  private get now() { return this.day === localDay(); }
  private async load(tries = 0) {
    const day = this.day, r = await call(this.host, 'GET', '/today', undefined, { day });
    if (day !== this.day) return;
    if (!r.ok) { this.s ??= null; return; }
    this.s = r.data;
    if (this.now) foodSide(this.host, 'today', r.data.supplements.filter((x: any) => !x.taken).length);
    clearTimeout(this.later);
    if (r.data.unknown && tries < 4) this.later = setTimeout(() => this.load(tries + 1), 5000);         // the estimate arrives a moment later
    const key = `${day} ${r.data.slot}`;
    if (this.wants && !r.data.idea && this.asked !== key) { this.asked = key; void this.idea(false); }   // one idea for the meal that comes, by itself
  }
  /** Lunch or dinner of today still to decide. */
  private get wants(): boolean { const s = this.s; return this.now && (s.slot === 'lunch' || s.slot === 'dinner') && !s.planned.some((p: any) => p.slot === s.slot); }
  private async idea(again: boolean) {
    this.thinking = true;
    const r = await this.host.api('POST', '/api/food/ideas', { body: { slot: this.s.slot, again } });
    this.thinking = false; this.noIdea = !r.ok || !r.data.idea;
    if (r.ok) this.s = { ...this.s, idea: r.data.idea };
  }
  private go(n: number) { this.day = shift(this.day, n); this.s = undefined; void this.load(); }
  private async plan(body: any) { const r = await call(this.host, 'PUT', '/plan', { date: this.day, slot: this.s.slot, ...body }); if (r.ok) await this.load(); }
  private async ate(p: any) {
    const r = await call(this.host, 'POST', '/plan/eaten', { date: p.date, slot: p.slot });
    if (!r.ok) { this.requestUpdate(); return; }
    this.host.toast(tr('Written'), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `/meals/${r.data.id}`); await this.load(); } });
    await this.load();
  }
  /** The day with what he marked without network. */
  private get seen(): any {
    const s = this.s, marks = this.host.waiting?.() ?? [];
    if (!s || !marks.length) return s;
    const meals = withWaiting(this.host, this.day, s.meals, { plan: slot => s.planned.find((p: any) => p.slot === slot) });
    const sum = (k: string) => Math.max(0, (s[k] || 0) + meals.reduce((n, m) => n + (m[k] || 0), 0) - s.meals.reduce((n: number, m: any) => n + (m[k] || 0), 0)), kcal = sum('kcal');
    const eaten = (p: any) => marks.some((w: any) => w.path.endsWith('/plan/eaten') && w.body?.date === p.date && w.body?.slot === p.slot);
    const taken = (x: any) => marks.filter((w: any) => w.path.endsWith(`/supplements/${x.id}/take`) && (w.body?.date || w.query.date) === this.day).at(-1);
    return { ...s, meals, kcal, protein: sum('protein'), left: s.left === null ? null : s.left + (s.kcal || 0) - kcal, planned: s.planned.filter((p: any) => !eaten(p)),
      supplements: s.supplements.map((x: any) => { const w = taken(x); return w ? { ...x, taken: w.method === 'POST' } : x; }) };
  }
  private async tick(x: any) {
    const r = x.taken ? await call(this.host, 'DELETE', `/supplements/${x.id}/take`, undefined, { date: this.day }) : await call(this.host, 'POST', `/supplements/${x.id}/take`, { date: this.day });
    if (r.ok) await this.load(); else this.requestUpdate();
  }

  // ── words ───────────────────────────────────────────────────────────
  private heading(): string {
    const s = this.seen;
    if (!this.now) return s.meals.length ? tr('You ate {0} calories.', num(s.kcal)) : tr('Nothing written on this day.');
    if (s.left === null) return s.meals.length ? tr('So far {0} calories.', num(s.kcal)) : tr('What did you eat today?');
    if (s.left < 0) return tr('Today you are {0} calories over.', num(-s.left));
    return s.slot === 'dinner' ? tr('You have {0} calories left for dinner.', num(s.left)) : tr('You have {0} calories left today.', num(s.left));
  }
  private under(): string {
    const s = this.seen;
    if (s.unknown) return s.unknown === 1 ? tr('One meal is still to be counted.') : tr('{0} meals are still to be counted.', s.unknown);
    if (!this.now) return s.left === null || !s.meals.length ? '' : s.left >= 0 ? tr('{0} less than your goal.', num(s.left)) : tr('{0} more than your goal.', num(-s.left));
    if (s.left === null) return tr('Tell me your goal in «My diet» and I will tell you what is left.');
    if (s.training && (s.protein_left ?? 1) > 0) return tr("You train today, so I'd go for protein.");
    return s.protein_left > 0 && s.slot === 'dinner' ? tr('And {0} grams of protein.', num(s.protein_left)) : '';
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private planned(p: any) {
    const name: Record<string, string> = { breakfast: tr('For breakfast'), lunch: tr('For lunch'), dinner: tr('For dinner'), snack: tr('As a snack') };
    return html`<div class="next"><small>${name[p.slot]}${p.people > 1 ? ` · ${tr('{0} people', p.people)}` : ''}</small><b>${p.out ? tr("You're eating out") : p.text}</b>${amounts(p)}
      <div class="acts">${p.out ? html`<hxk-button variant="primary" @click=${() => (this.meal = { slot: p.slot })}>${tr('Write what you ate')}</hxk-button>` : html`<hxk-button variant="primary" @click=${() => this.ate(p)}>${tr('I ate it')}</hxk-button>`}
        <hxk-button @click=${() => (this.dish = p)}>${tr('Change')}</hxk-button>${p.out ? nothing : html`<hxk-button @click=${() => this.plan({ slot: p.slot, out: true })}>${tr("I'm eating out")}</hxk-button>`}</div></div>`;
  }
  private proposal() {
    const s = this.s, i = s.idea;
    if (!this.wants) return nothing;
    return html`<div class="next"><small>${s.slot === 'dinner' ? tr('An idea for dinner') : tr('An idea for lunch')}</small>
      <b>${this.thinking ? tr("I'm thinking…") : i ? i.text : tr('Nothing comes to mind right now.')}</b>${!this.thinking && i ? amounts(i) : nothing}
      <div class="acts">${i && !this.thinking ? html`<hxk-button variant="primary" @click=${() => this.plan(i)}>${tr("That's fine")}</hxk-button>` : nothing}
        <hxk-button ?disabled=${this.thinking} @click=${() => this.idea(!!i)}>${i ? tr('alt::Another one') : tr('Try again')}</hxk-button>
        <hxk-button @click=${() => this.plan({ out: true })}>${tr("I'm eating out")}</hxk-button><hxk-button variant="ghost" @click=${() => (this.dish = { slot: s.slot })}>${tr('I decide')}</hxk-button></div></div>`;
  }
  render() {
    const s = this.seen;
    if (s === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (s === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const any = s.meals.length || s.planned.length || this.wants;
    return html`<div class="page">
      <hxk-hero kicker=${this.now ? tr('Nutrition') : dayName(this.day)} heading=${this.heading()} sub=${this.under()}>
        <div class="row"><hxk-button variant="ghost" icon="chevron-left" title=${tr('Day before')} @click=${() => this.go(-1)}></hxk-button>
          <hxk-button variant="ghost" icon="chevron-right" title=${tr('Day after')} ?disabled=${this.now} @click=${() => this.go(1)}></hxk-button></div>
        <hxk-button variant="primary" @click=${() => (this.meal = {})}>${tr('Write a meal')}</hxk-button></hxk-hero>
      <div class="split">
        <div class="card list">${s.meals.map((m: any) => html`<button class="me" @click=${() => (this.meal = m.id ? m : null)}>${slotIcon(m.slot)}<span class="w"><small>${SLOTS[m.slot]}</small><b>${m.text}</b></span>
            <span class="v" title=${m.estimated ? tr('estimated by me: touch to correct') : ''}>${m.kcal === null ? html`<small>${m.waits ? tr('to send') : tr("I'm counting…")}</small>` : html`${m.estimated ? '~' : ''}${num(m.kcal)}${m.protein === null ? nothing : html`<small>${num(m.protein)} g</small>`}`}</span></button>`)}
          ${s.planned.map((p: any) => this.planned(p))}${this.proposal()}
          ${any ? nothing : html`<p class="muted" style="margin:0">${tr('Nothing yet. You can also say it in chat: «for lunch I ate…».')}</p>`}</div>
        <div class="r"><div class="two">${envelope(tr('Calories'), s.kcal, s.kcal_target, '', 5)}${envelope(tr('Protein'), s.protein, s.protein_target, 'g', 6)}</div>
          ${s.supplements.length ? html`<div class="card"><h2>${tr('Supplements')}</h2>${s.supplements.map((x: any) => html`<button class="tick" role="checkbox" aria-checked=${x.taken} @click=${() => this.tick(x)}>
            <span class="o"><hxk-icon name="check" size="14"></hxk-icon></span><span>${x.name}<small>${[x.dose, TIMES[x.time_of_day]?.toLowerCase()].filter(Boolean).join(', ')}</small></span></button>`)}</div>` : nothing}</div></div>
      <hxk-say placeholder=${tr('For lunch I ate a flatbread…')} .hints=${{ page: 'food', day: this.day }}></hxk-say>
      ${this.meal ? html`<demeter-meal .host=${this.host} .day=${this.day} .meal=${this.meal.id || this.meal.slot ? this.meal : null} @done=${(e: CustomEvent) => { this.meal = null; if (e.detail) void this.load(); }}></demeter-meal>` : nothing}
      ${this.dish ? html`<demeter-dish .host=${this.host} .day=${this.day} .slotName=${this.dish.slot} .plan=${this.dish.id ? this.dish : null} @done=${(e: CustomEvent) => { this.dish = null; if (e.detail) void this.load(); }}></demeter-dish>` : nothing}
    </div>`;
  }
}
