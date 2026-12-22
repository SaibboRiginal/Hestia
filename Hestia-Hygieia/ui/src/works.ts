/** <hygieia-works> — «What works on me»: the diary before and after each product, and what the owner would buy again. Facts, no guess. */
import { HestiaElement, css, html, nothing, talkStyles, locale, tr } from '@hestia/webui-sdk';
import { careSide, careStyles, picture } from './care';
import { API, dayLabel, hygieiaStyles } from './util';

const SAID: Record<string, [string, string]> = { better: [tr('f::better'), 'success'], worse: [tr('f::worse'), 'warning'], same: [tr('no difference'), 'neutral'] };

export class HygieiaWorks extends HestiaElement {
  static properties = { ...HestiaElement.properties, w: { state: true } };
  declare w: any;
  static styles = [...HestiaElement.styles, talkStyles, hygieiaStyles, careStyles, css`
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 16px; } .hd { display: flex; align-items: center; gap: 12px; } .hd .pic { width: 52px; flex: none; border-radius: var(--radius-md); } .hd b { font-size: 16.5px; line-height: 1.25; } p { margin: 12px 0 0; } p + p { margin-top: 6px; } .ba strong { grid-column: 1 / -1; font-weight: 600; } .ba { display: grid; grid-template-columns: auto 1fr auto; gap: 6px 10px; align-items: center; margin-top: 12px; font-size: 14px; }
    .t { height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; } .t i { display: block; height: 100%; background: var(--border-strong); } .t i.now { background: var(--success); } .t i.now.worse { background: var(--warning); }
    .said { display: grid; grid-template-columns: repeat(auto-fill, minmax(116px, 1fr)); gap: 12px; margin-top: 12px; } .p { border: 0; background: none; font: inherit; color: inherit; text-align: left; padding: 0; cursor: pointer; } .p b { display: block; margin-top: 7px; font-size: 14.5px; line-height: 1.25; }`];
  constructor() { super(); this.w = undefined; }
  connectedCallback() { super.connectedCallback(); careSide(this.host, 'works'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await this.host.api('GET', `${API}/works`); this.w = r.ok ? r.data : null; }
  private change(c: any) {
    const n = (x: number) => x.toLocaleString(locale(), { maximumFractionDigits: 1 }), [text, tone] = SAID[c.result], moved = c.metrics.filter((m: any) => m.result !== 'same'), same = c.metrics.filter((m: any) => m.result === 'same');
    return html`<div class="card click" @click=${() => this.host.navigate('products/' + c.product_id)}><div class="hd">${picture(this.host, { ...c, id: c.product_id })}<div class="grow"><b>${c.name}</b><div class="muted small">${tr('since {0}', dayLabel(c.since, false))}</div></div><hxk-badge tone=${tone}>${text}</hxk-badge></div>
      ${moved.map((m: any) => html`<div class="ba"><strong>${m.label}</strong><span class="muted">${tr('Before')}</span><span class="t"><i style="width:${m.before * 20}%"></i></span><span class="tnum">${n(m.before)}</span><span class="muted">${tr('After')}</span><span class="t"><i class="now ${m.result}" style="width:${m.after * 20}%"></i></span><span class="tnum">${n(m.after)}</span></div>`)}
      ${same.length ? html`<p class="muted small">${tr('Unchanged: {0}.', same.map((m: any) => m.label.toLowerCase()).join(', '))}</p>` : nothing}
      ${c.together.length ? html`<p class="muted small">${tr('Opened in the same days as {0}: I cannot tell which one it is.', c.together.join(', '))}</p>` : nothing}</div>`;
  }
  private said(heading: string, items: any[]) {
    return items.length ? html`<div class="card"><h2>${heading}</h2><div class="said">${items.map(p => html`<button class="p" @click=${() => this.host.navigate('products/' + p.product_id)}>${picture(this.host, { ...p, id: p.product_id })}<b>${p.name}</b></button>`)}</div></div>` : nothing;
  }
  render() {
    const w = this.w;
    if (w === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (w === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const top = w.changes.find((c: any) => c.result === 'better'), bad = w.changes.find((c: any) => c.result === 'worse');
    return html`<div class="page">
      <hxk-hero kicker=${tr('Self care')} heading=${top ? top.together.length ? tr('Something is doing you good.') : tr('{0} is doing you good.', top.name) : bad ? tr('{0} may not be for you.', bad.name) : w.changes.length ? tr('For now I see no big differences.') : tr("I don't know yet what works on you.")}
        sub=${w.changes.length ? tr('I compare your diary before opening a product and after two weeks of use. It is a clue, not a proof.') : tr('Press how your skin is now and then: with three notes before and three after a new product I can compare.')}></hxk-hero>
      ${w.changes.length ? html`<div class="grid">${w.changes.map((c: any) => this.change(c))}</div>` : html`<div class="card"><div class="acts" style="margin:0"><hxk-button variant="primary" @click=${() => this.host.navigate('today')}>${tr('Say how my skin is')}</hxk-button><hxk-button @click=${() => this.host.navigate('diary')}>${tr('Open the diary')}</hxk-button></div></div>`}
      ${this.said(tr("You'd buy them again"), w.liked)}${this.said(tr('Never again'), w.never)}
      <hxk-say placeholder=${tr('What has changed since I started retinol?')} .hints=${{ page: 'selfcare works' }}></hxk-say></div>`;
  }
}
