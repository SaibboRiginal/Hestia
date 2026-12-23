/** Plutus widgets for Home and dashboards: the month at a glance, the latest movements. */
import { HestiaElement, html, css, nothing, tr } from '@hestia/webui-sdk';
import { API, budgetBar, money, plutusStyles, txRow } from './util';

abstract class Widget extends HestiaElement {
  static styles = [...HestiaElement.styles, plutusStyles, css`
    :host { display: block; height: 100%; }
    .w { display: flex; flex-direction: column; gap: 8px; height: 100%; padding: 2px; }
    .tx { padding: 5px 8px; }
  `];
  connectedCallback() {
    super.connectedCallback();
    this.load();
    this.onHost('refresh', () => this.load());
    this.onHost('visible', () => this.load());
  }
  protected load(): void { /* widget specific */ }
  protected get size() { return this.ctx?.size || 'm'; }
}

export class PlutusMonthWidget extends Widget {
  static properties = { ...HestiaElement.properties, s: { state: true } };
  declare s: any;
  constructor() { super(); this.s = undefined; }
  protected async load() { const r = await this.host.api('GET', `${API}/summary`); this.s = r.ok ? r.data : null; }
  render() {
    const s = this.s;
    if (s === undefined) return html`<hxk-state kind="loading"></hxk-state>`;
    if (s === null) return html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`;
    const pct = s.budget ? Math.round(100 * s.spent / s.budget) : null;
    const big = this.size === 'l' || this.size === 'xl';
    return html`<div class="w click" @click=${() => this.host.navigate('overview')}>
      <div class="between"><span class="small muted">${tr("Expenses of")} ${s.label}</span>${s.to_review ? html`<span class="pill warn">${s.to_review} ${tr("to review")}</span>` : nothing}</div>
      <div class="big">${money(s.spent, s.currency)}</div>
      ${s.budget ? html`${budgetBar(pct)}<div class="small muted">${s.free > 0 ? tr('you can still spend {0}', money(s.free, s.currency)) : s.left >= 0 ? tr('{0} left', money(s.left, s.currency)) : tr("{0} over budget", money(-s.left, s.currency))} · ${pct}%</div>`
        : html`<div class="small muted">${s.days_gone < s.days_total && s.spent ? tr("at this pace {0}", money(s.pace, s.currency)) : tr('income {0}', money(s.income, s.currency))}</div>`}
      ${this.size !== 's' ? html`<div class="col" style="gap:5px">${s.categories.slice(0, big ? 6 : 2).map((c: any) => html`<div class="col" style="gap:2px">
        <div class="between small"><span class="truncate">${c.label}</span><span class="tnum">${money(c.spent, s.currency)}</span></div>
        ${c.budget ? budgetBar(c.pct) : nothing}</div>`)}</div>` : nothing}
      ${big && s.recurring_next.length ? html`<div class="small muted">${tr("Coming:")} ${s.recurring_next.slice(0, 3).map((r: any) => `${r.merchant} ${money(r.amount, s.currency)}`).join(' · ')}</div>` : nothing}
    </div>`;
  }
}

export class PlutusLatestWidget extends Widget {
  static properties = { ...HestiaElement.properties, items: { state: true }, cur: { state: true } };
  declare items: any[] | null | undefined;
  declare cur: string;
  constructor() { super(); this.items = undefined; this.cur = 'EUR'; }
  protected async load() {
    const r = await this.host.api('GET', `${API}/transactions`, { query: { limit: this.size === 'l' || this.size === 'xl' ? 7 : 3 } });
    this.items = r.ok ? r.data.items : null;
  }
  render() {
    if (this.items === undefined) return html`<hxk-state kind="loading"></hxk-state>`;
    if (this.items === null) return html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`;
    return html`<div class="w">
      <div class="between click" @click=${() => this.host.navigate('transactions')}><span class="small muted">${tr("Latest transactions")}</span><span class="link small">${tr("All ›")}</span></div>
      ${this.items.length ? html`<div class="list">${this.items.map(t => txRow(this.host, t, this.cur, { dated: true }))}</div>` : html`<div class="muted small">${tr("No transaction yet.")}</div>`}
    </div>`;
  }
}
