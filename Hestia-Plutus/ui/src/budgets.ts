/**
 * <plutus-budgets>   — the envelopes: how much to spend in a month, in each category and in all.
 * <plutus-recurring> — subscriptions and fixed payments: what they cost, the ones to confirm.
 */
import { HestiaElement, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, PERIOD, about, budgetBar, call, catIcon, dayLabel, money, moneySide, plutusStyles } from './util';

export class PlutusBudgets extends HestiaElement {
  static properties = { ...HestiaElement.properties, b: { state: true } };
  declare b: any;
  static styles = [...HestiaElement.styles, talkStyles, plutusStyles, css`
    .l { display: flex; align-items: center; gap: 13px; padding: 9px 0; } .l + .l { border-top: 1px solid var(--border); } .l .g { flex: 1; min-width: 0; display: grid; gap: 5px; } .l b { font-weight: 600; }
    .l small { font-size: 13px; color: var(--text-3); } .m { display: flex; align-items: center; gap: 7px; color: var(--text-3); } .m input { width: 104px; text-align: right; font-size: 17px; font-weight: 600; min-height: 42px; border-radius: 12px; }
    .all .m input { width: 132px; font-size: 21px; }`];
  constructor() { super(); this.b = undefined; }
  connectedCallback() { super.connectedCallback(); moneySide(this.host, 'budget'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await this.host.api('GET', `${API}/budgets`); this.b = r.ok ? r.data : null; }
  private async save(category: string, value: string) {
    const r = await call(this.host, 'PUT', `${API}/budgets/${category}`, { body: { amount: value.trim() || 0 } });
    if (r.ok) this.host.toast(r.data.amount ? tr('Saved: {0} a month', money(r.data.amount, this.b.currency)) : tr('Amount taken away'), 'success');
    void this.load();
  }
  private input(id: string, label: string, value: number | undefined) {
    return html`<span class="m"><input inputmode="decimal" placeholder="–" aria-label=${tr('How much a month for {0}', label)} .value=${value ? String(value).replace('.', ',') : ''} @change=${(e: any) => this.save(id, e.target.value)}>${this.b.currency === 'EUR' ? '€' : this.b.currency}</span>`;
  }
  render() {
    const b = this.b;
    if (b === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (b === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const spent: Record<string, any> = Object.fromEntries(b.categories.map((c: any) => [c.id, c]));
    const sum = Object.entries(b.budgets).filter(([k]) => k !== 'total').reduce((a, [, v]) => a + Number(v), 0), total = b.budgets.total;
    const sub = !sum ? tr('Write an amount only where you care: the others stay free.') : !total ? tr('The envelopes together make {0}.', about(sum, b.currency))
      : sum > total ? tr('The envelopes together make {0}: more than the whole month.', about(sum, b.currency)) : tr('The envelopes together make {0}, {1} stay free.', about(sum, b.currency), about(total - sum, b.currency));
    return html`<div class="page">
      <hxk-hero kicker=${tr('pl.f::Envelopes')} heading=${tr('How much do you want to spend in a month?')} sub=${sub}></hxk-hero>
      <div class="card all"><div class="l">${catIcon('wallet', 'gray')}<span class="g"><b>${tr('The whole month')}</b><small>${tr('leave it empty and I add up the envelopes')}</small></span>${this.input('total', tr('The whole month'), total)}</div></div>
      <div class="card">${b.all_categories.map((c: any) => { const s = spent[c.id];
        return html`<div class="l">${catIcon(c.icon, c.color)}<span class="g"><b>${c.label}</b>${s?.budget ? budgetBar(s.pct) : nothing}${s?.spent ? html`<small>${tr('spent {0} this month', money(s.spent, b.currency))}</small>` : nothing}</span>${this.input(c.id, c.label, b.budgets[c.id])}</div>`; })}</div>
      <div class="small muted">${tr('They hold every month. I tell you when one is almost empty and when it runs out.')} <button class="link" @click=${() => this.host.navigate('categories')}>${tr('Change the categories')}</button></div>
      <hxk-say placeholder=${tr('Put 300 euros a month on groceries…')} .hints=${{ page: 'envelopes' }}></hxk-say>
    </div>`;
  }
}

export class PlutusRecurring extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, cur: { state: true } };
  declare items: any[] | null | undefined;
  declare cur: string;
  static styles = [...HestiaElement.styles, talkStyles, plutusStyles, css`
    .l { display: flex; align-items: center; gap: 13px; padding: 11px 0; } .l + .l { border-top: 1px solid var(--border); } .l .g { flex: 1; min-width: 0; } .l .g > * { display: block; } .l small { font-size: 13.5px; color: var(--text-3); } .l .nm { position: static; font-weight: 600; max-width: 100%; } .l .nm::after { content: none; }
    .l .amt { text-align: right; } .q p { margin: 2px 0 8px; color: var(--text-2); } @media (max-width: 480px) { .q .l { flex-wrap: wrap; } .q .l .g { flex-basis: 55%; } }`];
  constructor() { super(); this.items = undefined; this.cur = 'EUR'; }
  connectedCallback() { super.connectedCallback(); moneySide(this.host, 'subscriptions'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() {
    const r = await this.host.api('GET', `${API}/recurring`);
    this.items = r.ok ? r.data.items : null;
    if (r.ok) { this.cur = r.data.currency; moneySide(this.host, 'subscriptions', this.items!.filter(x => x.status === 'confirmed').length); }
  }
  private async set(r: any, status: string) {
    const before = r.status, send = (s: string) => call(this.host, 'POST', `${API}/recurring/${r.id}`, { body: { status: s } });
    const res = await send(status);
    if (res.ok) this.host.toast(status === 'dismissed' ? tr("{0}: I don't count it any more", r.merchant) : tr('{0}: I count it every time', r.merchant), 'success', { label: tr('Undo'), run: async () => { await send(before); void this.load(); } });
    void this.load();
  }
  render() {
    if (this.items === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (this.items === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const sure = this.items.filter(r => r.status === 'confirmed'), guess = this.items.filter(r => r.status === 'suggested');
    const monthly = sure.filter(r => !r.currency || r.currency === this.cur).reduce((a, r) => a + (r.period === 'weekly' ? r.amount * 52 / 12 : r.period === 'yearly' ? r.amount / 12 : r.amount), 0);
    const name = (r: any) => html`<button class="nm" title=${tr('See the payments')} @click=${() => this.host.navigate('transactions', { q: r.merchant })}>${r.merchant}</button>`;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Subscriptions')} heading=${sure.length ? tr('You pay {0} a month without thinking about it.', about(monthly, this.cur)) : tr('No fixed payment yet.')}
        sub=${sure.length ? tr("That's {0} a year, for {1}.", about(monthly * 12, this.cur), plural(sure.length, 'payment', 'payments')) : tr('I recognise them by myself when the same payment comes back three times.')}></hxk-hero>
      ${guess.length ? html`<div class="card q"><h2>${tr('Do these come back every time?')}</h2><p>${tr('If you say yes, I take them off what you can spend before they arrive.')}</p>${guess.map(r => html`<div class="l"><span class="g">${name(r)}<small>${money(r.amount, r.currency || this.cur)} ${PERIOD[r.period] || ''}, ${tr('{0} times so far', r.count)}</small></span>
        <hxk-button size="sm" variant="primary" @click=${() => this.set(r, 'confirmed')}>${tr('Yes')}</hxk-button><hxk-button size="sm" @click=${() => this.set(r, 'dismissed')}>${tr('No')}</hxk-button></div>`)}</div>` : nothing}
      ${sure.length ? html`<div class="card">${sure.map(r => html`<div class="l"><span class="g">${name(r)}<small>${tr('{0}, next {1}', PERIOD[r.period] || '', dayLabel(r.next))}</small></span><span class="amt">${money(r.amount, r.currency || this.cur)}</span>
        <hxk-button size="sm" variant="ghost" icon="x" title=${tr("I don't pay it any more")} @click=${() => this.set(r, 'dismissed')}></hxk-button></div>`)}</div>` : nothing}
      <hxk-say placeholder=${tr('Which ones could I cancel?')} .hints=${{ page: 'subscriptions' }}></hxk-say>
    </div>`;
  }
}
