/**
 * <plutus-overview> — this month (docs/work/2026-12-22-pages-redesign §3.8): the sentence says how much can still be
 * spent once the payments to come are taken off; the diary on the left, one envelope per category on the right (first,
 * on the phone). A touch on an envelope leaves only its expenses in the diary.
 */
import { HestiaElement, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, about, addMonths, catIcon, dayLabel, diary, hue, meta, money, moneySide, plutusStyles } from './util';

const DAYS = 8;                                        // days of the diary shown before «Show more»

export class PlutusOverview extends HestiaElement {
  static properties = { ...HestiaElement.properties, s: { state: true }, items: { state: true }, m: { state: true }, month: { state: true }, only: { state: true },
    form: { state: true }, asked: { state: true }, envelope: { state: true }, days: { state: true } };
  declare s: any; declare items: any[]; declare m: any; declare month: string; declare only: string; declare form: boolean; declare asked: any; declare envelope: any; declare days: number;
  static styles = [...HestiaElement.styles, talkStyles, plutusStyles, css`
    .env { display: grid; grid-template-columns: repeat(auto-fill, minmax(158px, 1fr)); gap: 14px; }
    .e { position: relative; overflow: hidden; min-height: 124px; padding: 14px 15px; border-radius: var(--radius-xl); border: 1px solid var(--border); background: var(--surface); color: var(--text); font: inherit; text-align: left; cursor: pointer; display: flex; flex-direction: column; align-items: stretch; }
    .e:hover { border-color: var(--border-strong); } .e[aria-pressed=true] { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
    .e > * { position: relative; } .e .fill { position: absolute; left: 0; right: 0; bottom: 0; background: color-mix(in srgb, var(--c) 22%, transparent); transition: height .5s ease; }
    .e .n { display: flex; align-items: center; gap: 9px; font-weight: 600; line-height: 1.2; } .e .ic { width: 31px; height: 31px; border-radius: 10px; } .e .n span:last-child { min-width: 0; overflow-wrap: anywhere; hyphens: auto; }
    .e .q { font-size: 22px; font-weight: 700; letter-spacing: -.01em; margin-top: auto; padding-top: 8px; } .e .q small { font-size: 14px; font-weight: 400; letter-spacing: 0; color: var(--text-2); } .e.over .q, .e.over .q small { color: var(--warning); }
    .e .u { font-size: 13.5px; color: var(--text-2); } .e.new { border-style: dashed; background: none; color: var(--text-2); align-items: center; justify-content: center; gap: 8px; font-weight: 600; grid-column: 1 / -1; min-height: 54px; flex-direction: row; }
    .only { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; } .only b { flex: 1; font-size: 16px; }
    .cm { display: flex; gap: 10px; align-items: baseline; padding: 6px 0; } .cm span:first-child { flex: 1; min-width: 0; } .cm .d { color: var(--text-3); font-size: 13.5px; } .more { justify-self: center; margin-top: 12px; }
    @media (max-width: 480px) { .env { grid-template-columns: 1fr 1fr; gap: 10px; } .e { min-height: 112px; padding: 11px 12px; } .e .n { font-size: 14px; gap: 7px; } .e .ic { width: 28px; height: 28px; } .e .q { font-size: 20px; } }
    @media (prefers-reduced-motion: reduce) { .e .fill { transition: none; } }
  `];
  constructor() { super(); this.s = undefined; this.items = []; this.m = null; this.month = ''; this.only = ''; this.form = false; this.asked = null; this.envelope = null; this.days = DAYS; }
  connectedCallback() {
    super.connectedCallback();
    moneySide(this.host, 'overview');
    this.month = this.ctx?.query?.month ?? ''; this.only = this.ctx?.query?.category ?? ''; if (this.ctx?.query?.new === '1') this.form = true;
    void this.load(); this.onHost('refresh', () => this.load());
  }
  private async load() {
    const [m, s] = await Promise.all([meta(this.host), this.host.api('GET', `${API}/summary`, { query: this.month ? { month: this.month } : {} })]);
    this.m = m;
    if (!s.ok) { this.s ??= null; return; }
    const t = await this.host.api('GET', `${API}/transactions`, { query: { month: s.data.month, limit: 2000 } });
    this.items = t.ok ? t.data.items : [];
    this.s = s.data; this.month = s.data.month;
    this.tellOverBudget(s.data);
  }
  /** Once a month, when the month in course goes over a budget, the assistant says it (one nudge, never more). */
  private tellOverBudget(s: any) {
    if (!s.days_left) return;
    const over = (s.categories || []).find((c: any) => c.budget && c.spent > c.budget);
    if (!over && !(s.budget && s.spent > s.budget)) return;
    const key = 'hx.plutus.over_budget_told';
    try { if (localStorage.getItem(key) === s.month) return; localStorage.setItem(key, s.month); } catch { /* private window: the throttle still applies */ }
    this.host.event?.('budget_over', over ? { category: over.label } : {});
  }
  private shift(n: number) { this.month = addMonths(this.month, n); this.days = DAYS; void this.load(); }
  private get name() { return String(this.s.label).replace(` ${new Date().getFullYear()}`, ''); }

  // ── words ───────────────────────────────────────────────────────────
  private heading(): string {
    const s = this.s, eur = (x: number) => about(x, s.currency);
    if (!s.days_left) return tr('You spent {0}.', eur(s.spent));
    if (s.free === null) return s.spent ? tr('You spent {0} so far.', eur(s.spent)) : tr('No expense this month yet.');
    return s.free > 0 ? tr('You can still spend {0} until the end of the month.', eur(s.free)) : s.left >= 0 && s.coming_total ? tr('What is left is already taken.') : tr('You are {0} over what you wanted to spend.', eur(-s.left));
  }
  private under(): string {
    const s = this.s, eur = (x: number) => about(x, s.currency);
    if (!s.days_left) return s.budget ? s.left >= 0 ? tr('{0} less than you wanted to spend.', eur(s.left)) : tr('{0} more than you wanted to spend.', eur(-s.left)) : '';
    const taken = s.coming_total ? tr("I've already taken off {0} still to come.", eur(s.coming_total)) : '';
    if (s.per_day) return [tr("That's about {0} a day.", eur(s.per_day)), taken].filter(Boolean).join(' ');
    if (s.free === null) return s.spent && s.days_gone > 4 ? tr('At this pace it will be about {0} at the end of the month.', eur(s.pace)) : tr('PayPal expenses arrive by themselves; tell me the others, or press the button.');
    return s.left >= 0 && s.coming_total ? tr('{0} are left, but {1} still have to go.', eur(s.left), eur(s.coming_total)) : taken;
  }

  // ── envelopes ───────────────────────────────────────────────────────
  private tile(c: any) {
    const cur = this.s.currency, left = c.budget ? c.budget - c.spent : 0, over = c.budget && left < 0;
    return html`<button class="e ${over ? 'over' : ''}" style="--c:${hue(c.color)}" aria-pressed=${this.only === c.id} @click=${() => { this.only = this.only === c.id ? '' : c.id; this.days = DAYS; }}>
      ${c.budget && !over ? html`<span class="fill" style="height:${Math.round(100 * left / c.budget)}%"></span>` : nothing}
      <span class="n">${catIcon(c.icon, c.color)}<span>${c.label}</span></span>
      ${c.budget ? html`<span class="q">${about(Math.abs(left), cur)} <small>${over ? tr('over') : tr('left::remain')}</small></span><span class="u">${tr('spent {0} of {1}', about(c.spent, cur), about(c.budget, cur))}</span>`
        : html`<span class="q">${about(c.spent, cur)} <small>${tr('spent')}</small></span><span class="u">${tr('no amount set')}</span>`}</button>`;
  }
  private envelopes() {
    const s = this.s, rows = [...s.categories].sort((a: any, b: any) => Number(!!b.budget) - Number(!!a.budget));
    return html`<div class="env" data-block="envelopes" data-name=${tr('Budget')} data-cells="5 1">${rows.map((c: any) => this.tile(c))}
      <button class="e new" @click=${() => this.host.navigate('budget')}><hxk-icon name=${s.budget ? 'edit' : 'plus'} size="18"></hxk-icon>${s.budget ? tr('Change the envelopes') : tr('Prepare the envelopes')}</button></div>`;
  }
  private coming() {
    const s = this.s;
    return s.coming.length ? html`<div class="card" data-block="coming" data-name=${tr('Still to come')} data-cells="5 1"><h2 style="margin-bottom:6px">${tr('Still to come')}</h2>${s.coming.map((c: any) => html`<div class="cm"><span class="truncate">${c.merchant}</span><span class="d">${dayLabel(c.date)}</span><span class="amt">${money(c.amount, c.currency || s.currency)}</span></div>`)}</div>` : nothing;
  }
  /** Never added to the month: a dollar is not a euro. */
  private others() {
    const list = this.s.other_currencies || [];
    return list.length ? html`<div class="card" data-block="others" data-name=${tr('In other currencies')} data-cells="5 1"><h2 style="margin-bottom:6px">${tr('In other currencies')}</h2>${list.map((o: any) => html`<div class="cm"><span class="truncate">${plural(o.count, 'transaction', 'transactions')}</span>
      <span class="amt">${[o.spent ? money(o.spent, o.currency) : '', o.income ? money(o.income, o.currency, true) : ''].filter(Boolean).join(' · ')}</span></div>`)}
      <p class="small muted" style="margin:6px 0 0">${tr("I keep them apart: they don't count in the month's total.")}</p></div>` : nothing;
  }
  private list() {
    const s = this.s, c = this.only && (s.categories.find((x: any) => x.id === this.only) ?? this.m?.categories.find((x: any) => x.id === this.only));
    const rows = c ? this.items.filter(t => t.category === c.id) : this.items;
    const dates = [...new Set(rows.map(t => t.date))], shown = rows.filter(t => dates.indexOf(t.date) < this.days);
    return html`<div class="card" data-block="diary" data-name=${tr('Expenses')} data-cells="7 1">
      ${c ? html`<div class="only"><b>${tr('Only «{0}»', c.label)}</b><hxk-button size="sm" @click=${() => (this.envelope = { ...c, currency: s.currency })}>${c.budget ? tr('Change the amount') : tr('Set an amount')}</hxk-button>
        <hxk-button size="sm" variant="ghost" icon="x" @click=${() => (this.only = '')}>${tr('All')}</hxk-button></div>` : nothing}
      ${rows.length ? diary(this.host, shown, s.currency, t => (this.asked = t)) : html`<div class="empty">${c ? tr('Nothing here this month.') : tr('Nothing written this month.')}</div>`}
      ${dates.length > this.days ? html`<div style="text-align:center;margin-top:12px"><hxk-button variant="ghost" @click=${() => (this.days += 20)}>${tr('Show more')}</hxk-button></div>` : nothing}</div>`;
  }

  render() {
    const s = this.s;
    if (s === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (s === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Expenses of {0}', this.name)} heading=${this.heading()} sub=${this.under()}>
        <div class="row"><hxk-button variant="ghost" icon="chevron-left" title=${tr('Month before')} @click=${() => this.shift(-1)}></hxk-button>
          <hxk-button variant="ghost" icon="chevron-right" title=${tr('Month after')} ?disabled=${!!s.days_left} @click=${() => this.shift(1)}></hxk-button></div>
        <hxk-button variant="primary" @click=${() => (this.form = true)}>${tr('Write an expense')}</hxk-button></hxk-hero>
      <hx-board key="plutus/expenses" arrange>${this.envelopes()}${this.list()}${this.coming()}${this.others()}</hx-board>
      <hxk-say placeholder=${tr('I spent 12 euros at the bar…')} .hints=${{ page: 'expenses', month: s.month, ...(this.only ? { category: this.only } : {}) }}></hxk-say>
      ${this.form ? html`<plutus-tx-form .host=${this.host} .preset=${this.only} @close=${(e: CustomEvent) => { this.form = false; if (e.detail) void this.load(); }}></plutus-tx-form>` : nothing}
      ${this.asked ? html`<plutus-what .host=${this.host} .tx=${this.asked} @done=${(e: CustomEvent) => { this.asked = null; if (e.detail) void this.load(); }}></plutus-what>` : nothing}
      ${this.envelope ? html`<plutus-envelope .host=${this.host} .category=${this.envelope} @done=${(e: CustomEvent) => { this.envelope = null; if (e.detail) void this.load(); }}></plutus-envelope>` : nothing}
    </div>`;
  }
}
