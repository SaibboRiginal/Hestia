/** <iris-purchases> — what was bought, put together from its emails: where it is, what was in it, the space it concerns. */
import { HestiaElement, css, html, locale, nothing, tr } from '@hestia/webui-sdk';
import { API, hue, mailSide, mailStyles, when } from './util';

/** space: name, icon, colour, where it is kept (module, page) */
const SPACE: Record<string, [string, string, string, string, string]> = {
  wardrobe: ['Wardrobe', 'shirt', 'purple', 'wardrobe', 'start'], selfcare: ['Self care', 'sparkle', 'pink', 'hygieia', 'today'], supplements: ['Supplements', 'droplet', 'teal', 'demeter', 'supplements'],
  food: ['Food', 'apple', 'green', 'demeter', 'today'], gym: ['Training', 'dumbbell', 'blue', 'hercules', 'training'], home: ['Home', 'home', 'amber', '', ''], other: ['Everything else', 'bag', 'gray', '', ''] };

export class IrisPurchases extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, space: { state: true }, opened: { state: true }, reading: { state: true } };
  declare items: any[] | null | undefined; declare space: string; declare opened: string; declare reading: boolean;
  private timer = 0; private looks = 0;
  static styles = [...HestiaElement.styles, mailStyles, css`
    .scr { flex: 1; min-height: 0; overflow: auto; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 380px), 1fr)); gap: 12px; align-content: start; padding: 2px 2px 76px; }
    .c { background: var(--surface); border: 1px solid var(--border); border-radius: 20px; padding: 14px 15px; display: flex; flex-direction: column; gap: 11px; } .h { display: flex; gap: 11px; align-items: center; } .h > div { flex: 1; min-width: 0; } .h b { display: block; font-size: 15.5px; overflow-wrap: anywhere; } .h small { color: var(--text-3); font-size: 13.5px; }
    .st { flex: none; font-size: 13px; font-weight: 600; padding: 4px 10px; border-radius: 10px; background: var(--surface-2); color: var(--text-2); } .st.on { background: var(--accent-soft); color: var(--text); }
    .l { display: flex; gap: 9px; align-items: baseline; width: 100%; border: 0; background: none; font: inherit; font-size: 14px; color: var(--text-2); text-align: left; padding: 6px 0; cursor: pointer; } .l:hover { color: var(--text); text-decoration: underline; } .l span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .l time { color: var(--text-3); font-size: 13px; }
    .b { display: flex; gap: 8px; flex-wrap: wrap; }`];
  constructor() { super(); this.items = undefined; this.space = ''; this.opened = ''; this.reading = false; }
  connectedCallback() { super.connectedCallback(); this.space = this.ctx?.query?.space ?? ''; mailSide(this.host, 'purchases'); void this.load(); for (const e of ['refresh', 'visible'] as const) this.onHost(e, () => void this.load()); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); }
  private async load() {
    const r = await this.host.api('GET', `${API}/things`, { query: { days: 120 } });
    this.items = r.ok ? r.data.items : this.items ?? null; this.reading = !!(r.ok && r.data.reading);
    clearTimeout(this.timer);
    if (this.reading && this.looks++ < 20) this.timer = window.setTimeout(() => void this.load(), 6000);
  }
  private card(t: any) {
    const [name, icon, color, module, page] = SPACE[t.space] ?? SPACE['other'], on = this.opened === t.id, waits = ['ordered', 'shipped', 'arriving'].includes(t.state);
    const states: Record<string, string> = { ordered: tr('Ordered'), paid: tr('Paid'), shipped: tr('On its way'), arriving: tr('Arriving'), delivered: tr('Delivered'), returned: tr('Sent back'), refunded: tr('Refunded') };
    const money = t.amount ? new Intl.NumberFormat(locale(), { style: 'currency', currency: t.currency || 'EUR' }).format(t.amount) : '';
    const expected = waits && t.expected ? tr('expected {0}', new Date(t.expected + 'T12:00:00').toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })) : '';
    return html`<article class="c"><div class="h"><span class="ic" style="--c:${hue(color)}" title=${tr(name)}><hxk-icon name=${icon} size="17"></hxk-icon></span><div><b>${t.items.join(', ') || t.mails[t.mails.length - 1].subject}</b><small>${[t.shop || t.mails[0].who, money, expected].filter(Boolean).join(' · ')}</small></div><span class="st ${waits ? 'on' : ''}">${states[t.state]}</span></div>
      ${t.path.length ? html`<hxk-path .steps=${t.path}></hxk-path>` : nothing}
      <div class="b"><hxk-button size="sm" variant="ghost" icon="mail" aria-expanded=${on} @click=${() => (this.opened = on ? '' : t.id)}>${t.mails.length === 1 ? tr('The email') : tr('The {0} emails', t.mails.length)}</hxk-button>
        ${module ? html`<hxk-button size="sm" variant="ghost" icon=${icon} @click=${() => this.host.navigate(page, {}, module)}>${tr(name)}</hxk-button>` : nothing}</div>
      ${on ? html`<div>${[...t.mails].reverse().map((m: any) => html`<button class="l" @click=${() => this.host.navigate('all', { id: m.id })}><b>${m.who}</b><span>${m.subject}</span><time>${when(m.at)}</time></button>`)}</div>` : nothing}</article>`;
  }
  render() {
    const all = this.items ?? [], here = all.filter(t => !this.space || t.space === this.space), coming = all.filter(t => ['ordered', 'shipped', 'arriving'].includes(t.state)).length;
    const title = coming ? coming === 1 ? tr('One parcel is on its way.') : tr('{0} parcels are on their way.', coming) : tr('Purchases and parcels');
    return html`<div class="wrapper"><div class="top" data-perch="off"><h1>${title}<small>${this.reading ? tr('I am still reading your emails…') : tr('I put together the emails that speak of the same purchase.')}</small></h1></div>
      ${all.length ? html`<div class="chips" role="group" aria-label=${tr('Which space')}><button aria-pressed=${!this.space} @click=${() => (this.space = '')}>${tr('pl.m::All')} <i>${all.length}</i></button>${Object.keys(SPACE).map(s => { const n = all.filter(t => t.space === s).length; return n ? html`<button aria-pressed=${this.space === s} @click=${() => (this.space = this.space === s ? '' : s)}>${tr(SPACE[s][0])} <i>${n}</i></button>` : nothing; })}</div>` : nothing}
      ${this.items === undefined ? html`<hxk-state kind="loading"></hxk-state>` : this.items === null ? html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`
        : here.length ? html`<div class="scr">${here.map(t => this.card(t))}</div>` : html`<hxk-empty icon="bag" heading=${tr('No purchases in your emails.')}>${tr('When a shop or a courier writes to you, the order and its parcel appear here.')}</hxk-empty>`}</div>`;
  }
}
