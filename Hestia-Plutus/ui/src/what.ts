/**
 * <plutus-what>    — «What was it?»: one touch on the right category; «always so» teaches the merchant. Event `done`.
 * <plutus-envelope> — how much to put in an envelope (or in the whole month). Event `done`.
 */
import { HestiaElement, css, html, nothing, tr } from '@hestia/webui-sdk';
import { API, call, catIcon, dayLabel, meta, money, plutusStyles } from './util';

const done = (el: HTMLElement, saved: any = null) => el.dispatchEvent(new CustomEvent('done', { detail: saved }));

export class PlutusWhat extends HestiaElement {
  static properties = { ...HestiaElement.properties, tx: { attribute: false }, cats: { state: true }, always: { state: true }, busy: { state: true } };
  declare tx: any; declare cats: any[]; declare always: boolean; declare busy: boolean;
  static styles = [...HestiaElement.styles, plutusStyles, css`
    p { margin: 0 0 14px; color: var(--text-2); font-size: 15px; }
    .cs { display: grid; grid-template-columns: repeat(auto-fill, minmax(158px, 1fr)); gap: 8px; }
    .cs button { display: flex; align-items: center; gap: 10px; min-height: 54px; padding: 7px 12px 7px 8px; border-radius: 14px; border: 1px solid var(--border); background: var(--surface); color: var(--text); font: 500 14px/1.25 var(--font-sans); text-align: left; cursor: pointer; }
    .cs button:hover, .cs button[aria-pressed=true] { border-color: var(--accent); }
    .al { display: flex; align-items: center; gap: 9px; margin-top: 16px; font-size: 14.5px; cursor: pointer; } .al input { width: 19px; height: 19px; accent-color: var(--accent); }
  `];
  constructor() { super(); this.tx = null; this.cats = []; this.always = true; this.busy = false; }
  async connectedCallback() { super.connectedCallback(); this.cats = (await meta(this.host))?.categories ?? []; }
  private async pick(c: any) {
    if (this.busy) return;
    this.busy = true;
    const learn = this.always && !!this.tx.merchant;
    const r = await call(this.host, 'PUT', `${API}/transactions/${this.tx.id}`, { body: { category: c.id, learn } });
    this.busy = false;
    if (!r.ok) return;
    this.host.toast(learn ? tr('{0}: from now on I put it in «{1}» by myself', this.tx.merchant, c.label) : tr('Put in «{0}»', c.label), 'success');
    done(this, r.data);
  }
  render() {
    const t = this.tx;
    if (!t) return nothing;
    return html`<hxk-dialog open heading=${tr('What was it?')} @close=${() => done(this)}>
      <p><b>${t.merchant || t.description || tr('Transaction')}</b>, ${money(Math.abs(t.amount), t.currency)} · ${dayLabel(t.date)}</p>
      <div class="cs">${this.cats.filter(c => t.amount > 0 ? c.kind !== 'expense' : c.kind !== 'income').map(c => html`<button aria-pressed=${t.status !== 'to_review' && c.id === t.category} @click=${() => this.pick(c)}>${catIcon(c.icon, c.color)}${c.label}</button>`)}</div>
      ${t.merchant ? html`<label class="al"><input type="checkbox" .checked=${this.always} @change=${(e: any) => (this.always = e.target.checked)}>${tr('Always so for {0}', t.merchant)}</label>` : nothing}
    </hxk-dialog>`;
  }
}

export class PlutusEnvelope extends HestiaElement {
  static properties = { ...HestiaElement.properties, category: { attribute: false }, text: { state: true }, busy: { state: true } };
  /** {id, label, budget, spent, currency}; id `total` = the whole month. */
  declare category: any; declare text: string; declare busy: boolean;
  static styles = [...HestiaElement.styles, plutusStyles, css`
    label { display: grid; gap: 8px; font-size: 15px; color: var(--text-2); } input { font-size: 26px; font-weight: 700; height: 58px; border-radius: 14px; width: 100%; } p { margin: 12px 0 0; color: var(--text-3); }`];
  constructor() { super(); this.category = null; this.text = ''; this.busy = false; }
  connectedCallback() { super.connectedCallback(); this.text = this.category?.budget ? String(this.category.budget).replace('.', ',') : ''; }
  firstUpdated() { setTimeout(() => this.renderRoot.querySelector('input')?.focus(), 60); }
  private async save(value: string) {
    this.busy = true;
    const r = await call(this.host, 'PUT', `${API}/budgets/${this.category.id}`, { body: { amount: value.trim() || 0 } });
    this.busy = false;
    if (r.ok) done(this, r.data);
  }
  render() {
    const c = this.category;
    if (!c) return nothing;
    return html`<hxk-dialog open heading=${c.id === 'total' ? tr('The whole month') : c.label} @close=${() => done(this)}>
      <label>${tr('How much do you want to spend in a month?')}<input inputmode="decimal" placeholder="0" .value=${this.text} @input=${(e: any) => (this.text = e.target.value)}
        @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter') void this.save(this.text); }}></label>
      ${c.spent ? html`<p>${tr('You spent {0} so far.', money(c.spent, c.currency))}</p>` : nothing}
      ${c.budget ? html`<hxk-button slot="footer" variant="ghost" @click=${() => this.save('0')}>${tr('Take the amount away')}</hxk-button>` : nothing}
      <hxk-button slot="footer" variant="primary" ?loading=${this.busy} @click=${() => this.save(this.text)}>${tr('Save')}</hxk-button></hxk-dialog>`;
  }
}
