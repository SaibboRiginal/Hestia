/** Where a thing is sold and what it cost over time: the same lines for every module that keeps things bought (`hestia_common.prices`). */
import { html, nothing } from 'lit';
import type { TemplateResult } from 'lit';
import { locale, tr } from '../i18n';

export interface Bought { url?: string; shop?: string; links?: Array<{ url: string; shop?: string }>; prices?: Array<{ date: string; price: number; currency?: string; shop?: string }> }

const money = (x: number, currency = 'EUR') => { try { return x.toLocaleString(locale(), { style: 'currency', currency }); } catch { return `${x.toLocaleString(locale())} ${currency}`; } };
const site = (url: string) => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url; } };
/** Only real web addresses become links. */
const web = (url?: string) => (url && /^https?:\/\//i.test(url) ? url : url && !url.includes(':') ? `https://${url}` : '');

export function bought(p: Bought): TemplateResult {
  const shops = [...(web(p.url) ? [{ url: web(p.url), shop: p.shop || '' }] : []), ...(p.links ?? []).filter(l => web(l.url))], rows = [...(p.prices ?? [])].reverse();
  const line = 'display:flex;gap:12px;align-items:baseline;padding:7px 0;border-top:1px solid var(--border)';
  return html`<div>${shops.map(l => html`<div style="padding:4px 0"><a class="link" href=${web(l.url)} target="_blank" rel="noopener noreferrer">${l.shop || site(l.url)}</a></div>`)}
    ${rows.map((r, i) => { const before = rows[i + 1], less = before && before.currency === r.currency && r.price < before.price, more = before && before.currency === r.currency && r.price > before.price;
      return html`<div style=${line}><b>${money(r.price, r.currency)}</b>${less || more ? html`<hxk-icon name=${less ? 'trend-down' : 'trend-up'} size="15" tone=${less ? 'success' : 'warning'}></hxk-icon>` : nothing}
        <span style="color:var(--text-2);flex:1;min-width:0;overflow-wrap:anywhere">${r.shop || ''}</span><small style="color:var(--text-3)">${new Date(r.date + 'T12:00:00').toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' })}</small></div>`; })}
    ${shops.length || rows.length ? nothing : html`<span style="color:var(--text-2)">${tr('No price written yet.')}</span>`}</div>`;
}
