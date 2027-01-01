/** What the pages of the space share: the one side bar, a product with its real photo and how much is left, the common shapes. */
import { css, html, locale, nothing, tr } from '@hestia/webui-sdk';
import type { HestiaHost, SideItem } from '@hestia/webui-sdk';
import { API } from './util';

let counts: any;
/** The one menu of the space, on every page of it. */
export function careSide(host: HestiaHost, here: string, menu?: any) {
  if (menu) counts = menu;
  const item = (page: string, label: string, icon: string, n?: number): SideItem => ({ page, label, icon, count: n || undefined, active: here === page });
  host.side?.([
    { items: [item('today', tr('Today'), 'sparkle'), item('products', tr('My products'), 'drop', counts?.products), item('routine', tr('Routine'), 'repeat', counts?.routines),
      item('groceries', tr('To buy'), 'cart', counts?.to_buy)] },
    { label: tr('To understand'), items: [item('works', tr('What works on me'), 'check'), item('diary', tr('Diary'), 'note'), item('stats', tr('Statistics and history'), 'chart')] }]);
  if (!counts) { counts = {}; void refreshSide(host, here); }
}
/** After something was added, bought or finished. */
export async function refreshSide(host: HestiaHost, here: string) {
  const r = await host.api('GET', `${API}/today`);
  if (r.ok) careSide(host, here, r.data.menu);
}

/** «about 3 weeks», «2 months»: how long, in the words one would say. */
export function howLong(days: number): string {
  if (days <= 0) return tr('about to end');
  if (days < 14) return days === 1 ? tr('one day') : tr('{0} days', days);
  if (days < 60) return tr('{0} weeks', Math.round(days / 7));
  return days < 700 ? tr('{0} months', Math.round(days / 30)) : tr('more than two years');
}
/** «expires today», «expires in 3 weeks», «expired 4 d ago». */
export const expiresIn = (days: number) => days < 0 ? tr('alt::expired {0} d ago', -days) : days === 0 ? tr('expires today') : tr('alt::expires in {0}', howLong(days));
/** The line under a product: what comes first between its end and its expiry. `soon` = time to act. */
export function lasting(p: any): { text: string; soon: boolean } {
  const e = p.finish_estimate, x = p.expires_in;
  if (p.status === 'finished') return { text: p.days_open ? tr('it lasted {0}', howLong(p.days_open)) : tr('finished'), soon: false };
  if (p.status === 'discarded') return { text: tr('thrown away'), soon: false };
  if (p.status === 'returned') return { text: tr('returned'), soon: false };
  if (p.status === 'paused') return { text: tr('f::on pause'), soon: false };
  if (x !== null && x !== undefined && x < 0) return { text: tr('alt::expired {0} d ago', -x), soon: true };
  if (x !== null && x !== undefined && x <= 120 && (e?.days_left == null || x < e.days_left)) return { text: x > 45 ? tr('expires in {0}', monthName(p.expiry)) : expiresIn(x), soon: x <= 45 };
  if (p.status === 'stock') return { text: tr('never opened'), soon: false };
  if (e?.days_left != null) return { text: (e.guess ? tr('about') + ' ' : '') + howLong(e.days_left), soon: e.days_left <= 14 };
  return { text: p.level === 'almost_empty' ? tr('almost finished') : p.uses ? tr('{0} uses', p.uses) : tr('just opened'), soon: p.level === 'almost_empty' };
}
const monthName = (iso: string) => new Date(iso + 'T12:00:00').toLocaleDateString(locale(), { month: 'long' });

/** Its real photo, or an empty frame that takes one: never a drawing. */
export function picture(host: HestiaHost, p: any, size: 'thumb' | 'medium' = 'thumb') {
  return html`<span class="pic">${p.photo ? html`<img alt="" loading="lazy" src=${host.image(`${API}/products/${p.id}/photo?size=${size}&v=${p.photo}`)}>` : html`<hxk-icon name="camera" size="22" tone="muted"></hxk-icon>`}${bar(p)}</span>`;
}
/** How much is left, as a bar. Nothing when it is not known. */
export function bar(p: any) {
  const left = p.status === 'in_use' ? p.finish_estimate?.left : p.status === 'stock' ? 1 : null;
  if (left === null || left === undefined) return nothing;
  return html`<span class="wear ${left <= .2 || lasting(p).soon ? 'low' : ''}" role="img" aria-label=${tr('{0}% left', Math.round(left * 100))}><i style="width:${Math.max(4, Math.round(left * 100))}%"></i></span>`;
}

export const careStyles = css`
  .card h2 { font-size: 18px; margin: 0; }
  .acts { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 14px; }
  .seg { display: flex; padding: 3px; border-radius: 13px; background: var(--surface-2); } .seg button { border: 0; background: none; font: inherit; color: var(--text-2); min-height: 36px; padding: 0 14px; border-radius: 10px; cursor: pointer; white-space: nowrap; }
  .seg [aria-pressed=true] { background: var(--surface); color: var(--text); font-weight: 600; box-shadow: var(--shadow-1); }
  .k { width: 40px; height: 40px; flex: none; border-radius: 13px; display: grid; place-items: center; color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent); }
  .pic { position: relative; display: grid; place-items: center; aspect-ratio: 1; border-radius: var(--radius-lg); overflow: hidden; background: var(--surface-2); } .pic img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .wear { position: absolute; left: 8px; right: 8px; bottom: 8px; height: 6px; border-radius: 3px; background: color-mix(in srgb, var(--surface) 82%, transparent); box-shadow: 0 0 0 1px color-mix(in srgb, var(--text) 9%, transparent); overflow: hidden; } .wear i { display: block; height: 100%; border-radius: 3px; background: var(--success); } .wear.low i { background: var(--warning); }
  .soon { color: var(--warning); }
  .li:hover { background: none; } .li:hover b { color: var(--accent); }
`;
