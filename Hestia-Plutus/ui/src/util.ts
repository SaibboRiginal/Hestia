/** Plutus UI helpers: API calls, money and dates, category chips, shared styles of pages and widgets. */
import { css, html, nothing, locale, tr } from '@hestia/webui-sdk';
import type { ApiResult, HestiaHost, HttpMethod, SideItem } from '@hestia/webui-sdk';

export const API = '/api/finance';

/** Call the module; a failed write shows a toast with the module's message. */
export async function call<T = any>(host: HestiaHost, method: HttpMethod, path: string,
                                    opts?: { query?: Record<string, any>; body?: unknown; quiet?: boolean }): Promise<ApiResult<T>> {
  const r = await host.api<T>(method, path.startsWith('/') ? path : `${API}/${path}`, opts);
  if (!r.ok && !opts?.quiet && method !== 'GET') {
    const msg = r.status === 0 ? tr('Not reachable, try again') : r.error || tr('Error');
    host.toast(msg, 'warning');
  }
  return r;
}

let metaCache: { at: number; data: any } | null = null;
/** Categories, accounts, currency: cached for 5 minutes per page load. */
export async function meta(host: HestiaHost, fresh = false): Promise<any> {
  if (!fresh && metaCache && Date.now() - metaCache.at < 300000) return metaCache.data;
  const r = await host.api('GET', `${API}/meta`);
  if (r.ok) metaCache = { at: Date.now(), data: r.data };
  return metaCache?.data ?? null;
}
export const dropMeta = () => { metaCache = null; };

export function money(x: number | null | undefined, currency = 'EUR', sign = false): string {
  if (x === null || x === undefined) return '–';
  const s = Number(x).toLocaleString(locale(), { style: 'currency', currency });
  return sign && x > 0 ? '+' + s : s;
}
/** Without cents, for the amounts read at a glance (envelopes, sentences). */
export const about = (x: number, currency = 'EUR') => Number(x).toLocaleString(locale(), { style: 'currency', currency, maximumFractionDigits: 0 });
/** What a list of movements cost: the owner's currency, then the others apart («30,00 € + 12,00 $»). */
export function spentText(items: any[], cur: string): string {
  const sums = new Map<string, number>();
  for (const t of items) if ((t.counted || t.foreign) && t.amount < 0) sums.set(t.foreign ? t.currency : cur, (sums.get(t.foreign ? t.currency : cur) ?? 0) - t.amount);
  return [...sums].sort(([a], [b]) => Number(b === cur) - Number(a === cur)).map(([c, x]) => money(x, c)).join(' + ');
}
export function localDay(d: Date = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
export const today = () => localDay();
export function addDays(iso: string, n: number): string {
  const d = new Date(iso + 'T12:00:00');
  d.setDate(d.getDate() + n);
  return localDay(d);
}
/** First day of the month `n` months away from `iso` (keeps the day: the budget month may start on the 27th). */
export function addMonths(iso: string, n: number): string {
  const d = new Date(iso + 'T12:00:00');
  const day = d.getDate();
  d.setDate(1); d.setMonth(d.getMonth() + n); d.setDate(Math.min(day, 28));
  return localDay(d);
}
export function dayLabel(iso: string | null | undefined): string {
  if (!iso) return '';
  if (iso === today()) return tr('Today');
  if (iso === addDays(today(), -1)) return tr('Yesterday');
  return new Date(iso + 'T12:00:00').toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' });
}
export const SOURCE: Record<string, string> = { manual: tr('by hand'), quick: tr('quick'), chat: 'chat', email: 'email', statement: tr('statement'), phone: tr('phone notice'), receipt: tr('receipt') };
export const PERIOD: Record<string, string> = { weekly: tr('every week'), monthly: tr('every month'), yearly: tr("every year") };

/** Colour of a category → one of the eight colours that follow the theme. */
const HUE: Record<string, number> = { blue: 2, indigo: 2, green: 3, purple: 4, orange: 5, amber: 5, teal: 6, cyan: 6, red: 7, pink: 7, rose: 7 };
export const hue = (color: string | undefined) => `var(--cal-${HUE[color || ''] ?? 8})`;
export const catIcon = (icon: string | undefined, color: string | undefined) => html`<span class="ic" style="--c:${hue(color)}"><hxk-icon name=${icon || 'dots'} size="18"></hxk-icon></span>`;

/** Email and phone movements arrive when the money moves: their hour is true. The others know only the day. */
const hour = (t: any) => t.created_at && (t.source === 'email' || t.source === 'phone') && localDay(new Date(t.created_at)) === t.date
  ? new Date(t.created_at).toLocaleTimeString(locale(), { hour: 'numeric', minute: '2-digit' }) : '';

/** One movement: icon of its category, where, how much. `what` = answers «What was it?»; `dated` = the list is not by day. */
export function txRow(host: HestiaHost, t: any, cur: string, o: { what?: (t: any) => void; dated?: boolean } = {}) {
  const asking = t.status === 'to_review', side = o.dated ? dayLabel(t.date) : hour(t);
  return html`<div class="tx">${asking ? catIcon('dots', 'gray') : catIcon(t.category_icon, t.category_color)}
    <div class="wh"><button class="nm" @click=${() => host.navigate('transactions/' + t.id)}>${t.merchant || t.description || tr('Transaction')}</button>
      ${side ? html`<span class="sd">${side}</span>` : nothing}</div>
    ${!t.counted && !t.foreign ? html`<span class="tag" title=${tr("Linked to another transaction or transfer: it doesn't count in the totals")}>${tr("doesn't count")}</span>`
      : asking ? html`<button class="tag ask" ?disabled=${!o.what} @click=${() => o.what?.(t)}>${tr('What was it?')}</button>` : html`<span class="tag">${t.category_label}</span>`}
    <span class="amt ${t.amount > 0 ? 'in' : ''}">${t.amount > 0 ? money(t.amount, t.currency || cur, true) : money(-t.amount, t.currency || cur)}</span></div>`;
}
/** The movements day by day, with what each day cost. */
export function diary(host: HestiaHost, items: any[], cur: string, what: (t: any) => void) {
  const days = new Map<string, any[]>();
  for (const t of items) days.set(t.date, [...(days.get(t.date) ?? []), t]);
  return [...days].map(([d, list]) => {
    return html`<section class="day"><div class="dh"><h2>${dayLabel(d)}</h2><span>${spentText(list, cur)}</span></div>${list.map(t => txRow(host, t, cur, { what }))}</section>`;
  });
}

let subscriptions: number | undefined;
/** The one menu of the space, on every page of it. */
export function moneySide(host: HestiaHost, here: string, count?: number) {
  if (count !== undefined) subscriptions = count;
  const item = (page: string, label: string, icon: string, n?: number): SideItem => ({ page, label, icon, count: n, active: here === page });
  host.side?.([
    { items: [item('overview', tr('This month'), 'wallet'), item('budget', tr('pl.f::Envelopes'), 'mail'), item('subscriptions', tr('Subscriptions'), 'repeat', subscriptions)] },
    { label: tr('To understand'), items: [item('stats', tr('Month by month'), 'chart'), item('transactions', tr('Search the expenses'), 'search'), item('import', tr('Bank statements'), 'upload'),
      item('categories', tr('What goes where'), 'tag')] }]);
  if (subscriptions === undefined) { subscriptions = 0; void host.api('GET', `${API}/recurring`).then(r => { if (r.ok) moneySide(host, here, r.data.items.filter((x: any) => x.status === 'confirmed').length); }); }
}

/** Shared styles of Plutus pages (on top of the kit). */
export const plutusStyles = css`
  .head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .tabs { display: flex; gap: 4px; flex-wrap: wrap; }
  .tab { border: 1px solid var(--border); background: var(--surface); color: var(--text-2); border-radius: var(--radius-full);
    padding: 6px 12px; font: inherit; font-size: 13px; cursor: pointer; }
  .tab[aria-pressed=true] { background: var(--accent-soft); color: var(--accent); border-color: transparent; font-weight: 600; }
  .chips { display: flex; gap: 6px; flex-wrap: wrap; }
  .chip { border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); border-radius: var(--radius-full);
    padding: 6px 12px; font: inherit; font-size: 13px; cursor: pointer; min-height: 34px; }
  .chip[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
  input.in, select.in, textarea.in { font: inherit; color: var(--text); background: var(--surface-2); border: 1px solid var(--border-strong);
    border-radius: var(--radius-sm); padding: 7px 10px; outline: none; min-width: 0; }
  input.in:focus, select.in:focus, textarea.in:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
  input.money { width: 120px; text-align: right; font-variant-numeric: tabular-nums; }
  .tnum { font-variant-numeric: tabular-nums; }
  .amt { font-weight: 600; white-space: nowrap; } .amt.in { color: var(--success); }
  .pill { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--text-2); background: var(--surface-2);
    border-radius: var(--radius-full); padding: 2px 8px; white-space: nowrap; }
  .pill.warn { color: var(--warning); } .pill.bad { color: var(--danger); } .pill.good { color: var(--success); }
  .between { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .link { color: var(--accent); cursor: pointer; background: none; border: none; font: inherit; padding: 0; }
  .empty { color: var(--text-3); font-size: 13px; padding: 8px 0; }
  .list { display: flex; flex-direction: column; }
  .li { display: flex; align-items: center; gap: 10px; padding: 10px 4px; border-bottom: 1px solid var(--border); cursor: pointer; }
  .li:last-child { border-bottom: none; }
  .li:hover { background: var(--surface-2); }
  .form { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); }
  .form .full { grid-column: 1 / -1; }
  .form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--text-2); }
  .note { font-size: 13px; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-2); }
  .note.warning { color: var(--warning); }
  .big { font-size: 24px; font-weight: 650; line-height: 1.1; font-variant-numeric: tabular-nums; }
  .bar { height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; }
  .bar > span { display: block; height: 100%; border-radius: 4px; background: var(--success); }
  .bar > span.warn { background: var(--warning); } .bar > span.bad { background: var(--danger); }
  .click { cursor: pointer; }
  h2 { font: 600 15px/1.3 var(--font-sans); margin: 0; }
  .card { border-radius: var(--radius-xl); padding: 18px 22px; }
  .ic { width: 38px; height: 38px; flex: none; display: grid; place-items: center; border-radius: 12px; color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent); }
  .day + .day { border-top: 1px solid var(--border); margin-top: 10px; padding-top: 14px; }
  .dh { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 4px; } .dh h2::first-letter { text-transform: uppercase; } .dh span { color: var(--text-2); font-weight: 600; font-variant-numeric: tabular-nums; }
  .tx { position: relative; display: flex; align-items: center; gap: 12px; padding: 8px; margin: 0 -8px; border-radius: 14px; } .tx:hover { background: var(--surface-2); }
  .wh { flex: 1; min-width: 0; display: flex; align-items: baseline; gap: 8px; }
  .nm { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border: 0; background: none; padding: 0; font: 500 15px/1.4 var(--font-sans); color: var(--text); text-align: left; cursor: pointer; }
  .nm::after { content: ''; position: absolute; inset: 0; border-radius: 14px; } .nm:focus-visible { outline: none; } .nm:focus-visible::after { outline: 3px solid var(--focus-ring); }
  .sd { color: var(--text-3); font-size: 13px; white-space: nowrap; flex: none; }
  .tag { flex: none; max-width: 40%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font: 500 13px/1.4 var(--font-sans); color: var(--text-2); background: var(--surface-2); border: 0; border-radius: 9px; padding: 4px 10px; }
  .tag.ask { position: relative; z-index: 1; color: var(--accent); background: var(--accent-soft); font-weight: 600; cursor: pointer; min-height: 30px; } .tag.ask:hover:enabled { box-shadow: 0 0 0 1.5px var(--accent); } .tag.ask:disabled { cursor: default; }
  .tx .amt { font-size: 15px; min-width: 66px; text-align: right; font-variant-numeric: tabular-nums; }
  button:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 1px; }
  @media (max-width: 480px) { .card { padding: 14px 14px; } .tx { gap: 9px; } .tx .amt { min-width: 0; } .tag { max-width: 34%; padding: 4px 8px; font-size: 12.5px; } }
`;

/** Bar of what was spent: green under the alert threshold, amber over it, red over 100 %. */
export function budgetBar(pct: number | null | undefined) {
  if (pct === null || pct === undefined) return nothing;
  const cls = pct >= 100 ? 'bad' : pct >= 80 ? 'warn' : '';
  return html`<div class="bar"><span class=${cls} style="width:${Math.min(100, pct)}%"></span></div>`;
}
