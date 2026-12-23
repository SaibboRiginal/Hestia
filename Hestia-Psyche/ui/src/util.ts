/** What the pages of the space share: the one side bar, the five faces with their colours, how a day is said. */
import { css, html, locale, tr } from '@hestia/webui-sdk';
import type { ApiResult, HestiaHost, HttpMethod, SideItem } from '@hestia/webui-sdk';

export const API = '/api/mood';
export async function call<T = any>(host: HestiaHost, method: HttpMethod, path: string, body?: unknown): Promise<ApiResult<T>> {
  const r = await host.api<T>(method, `${API}${path}`, body === undefined ? undefined : { body });
  if (!r.ok && method !== 'GET') host.toast(r.status === 0 ? tr('Not reachable, try again') : r.error || tr('Error'), 'warning');
  return r;
}
export const cap = (s: string) => s.charAt(0).toLocaleUpperCase() + s.slice(1);
export const LEVELS = [{ v: 1, icon: 'frown', label: cap(tr('mood::very low')) }, { v: 2, icon: 'frown', label: cap(tr('mood::low')) }, { v: 3, icon: 'meh', label: cap(tr('mood::so-so')) },
  { v: 4, icon: 'smile', label: cap(tr('mood::good')) }, { v: 5, icon: 'laugh', label: cap(tr('mood::great')) }];
export const level = (n: number) => LEVELS[Math.min(5, Math.max(1, Math.round(n))) - 1];
export const face = (n: number, size = 24) => html`<span class="fc m${level(n).v}"><hxk-icon name=${level(n).icon} size=${size}></hxk-icon></span>`;

let entries = 0;
/** The one menu of the space, on every page of it. */
export function moodSide(host: HestiaHost, here: string, n?: number) {
  if (n !== undefined) entries = n;
  const item = (page: string, label: string, icon: string, count?: number): SideItem => ({ page, label, icon, count: count || undefined, active: here === page });
  host.side?.([{ items: [item('mood', tr('Today'), 'smile'), item('trend', tr("How I'm doing"), 'chart'), item('diary', tr('My diary'), 'note', entries)] }]);
}

export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const today = () => iso(new Date());
export const at = (day: string) => new Date(day + 'T12:00:00');
export const addDays = (day: string, n: number) => { const d = at(day); d.setDate(d.getDate() + n); return iso(d); };
/** «Today», «Yesterday», «Sunday», «Sunday 6 December». */
export function dayName(day: string): string {
  const back = Math.round((at(today()).getTime() - at(day).getTime()) / 864e5);
  if (back === 0) return tr('Today');
  if (back === 1) return tr('Yesterday');
  return cap(at(day).toLocaleDateString(locale(), back < 7 ? { weekday: 'long' } : { weekday: 'long', day: 'numeric', month: 'long' }));
}
/** The words of a day: what was felt, what it had to do with. */
export const words = (d: any) => [...(d.labels || []).map((l: string) => tr('mood::' + l)), ...(d.causes || []).map((c: string) => tr('cause::' + c))].join(', ');

export const moodStyles = css`
  :host { --m1: #c4473f; --m2: #d9822b; --m3: #c9a227; --m4: #4fa363; --m5: #1f8f88; }
  .m1 { --c: var(--m1); } .m2 { --c: var(--m2); } .m3 { --c: var(--m3); } .m4 { --c: var(--m4); } .m5 { --c: var(--m5); }
  .fc { color: var(--c); display: inline-grid; place-items: center; flex: none; }
  .card h2 { font-size: 18px; margin: 0 0 10px; } .card h3 { font-size: 15px; margin: 18px 0 9px; }
  .acts { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 16px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; } .chip { min-height: 38px; padding: 0 14px; border-radius: 12px; border: 0; background: var(--surface-2); color: inherit; font: inherit; cursor: pointer; }
  .chip[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); font-weight: 600; }
  .faces { display: flex; gap: 10px; } .face { flex: 1 1 0; min-width: 0; display: grid; justify-items: center; align-content: center; gap: 8px; min-height: 100px; padding: 10px 2px; border-radius: var(--radius-lg); border: 3px solid transparent;
    background: var(--surface-2); color: inherit; font: inherit; font-size: 14px; cursor: pointer; } .face:hover { background: color-mix(in srgb, var(--c) 14%, var(--surface-2)); }
  .face[aria-pressed=true] { border-color: var(--c); background: color-mix(in srgb, var(--c) 14%, var(--surface)); font-weight: 650; }
  .day { display: flex; gap: 14px; align-items: center; width: 100%; min-height: 56px; padding: 6px 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; } button.day { cursor: pointer; } button.day:hover b { color: var(--accent); }
  .day > span:nth-child(2) { flex: 1; min-width: 0; overflow-wrap: anywhere; } .day b, .day small { display: block; } .day small { color: var(--text-2); font-size: 13.5px; }
  .cols { display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 4fr); gap: 18px; align-items: start; } .colm { display: grid; gap: 16px; min-width: 0; }
  @media (max-width: 900px) { .cols { grid-template-columns: minmax(0, 1fr); } }
  @media (max-width: 480px) { .faces { gap: 6px; } .face { font-size: 11.5px; min-height: 84px; padding: 10px 0; } }
`;
