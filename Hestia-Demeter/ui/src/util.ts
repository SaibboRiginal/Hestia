/** Demeter UI helpers: API calls, days, words of the meals, the one side bar of the space, shared styles. */
import { css, html, locale, nothing, tr } from '@hestia/webui-sdk';
import type { ApiResult, HestiaHost, HttpMethod, SideItem } from '@hestia/webui-sdk';

export const API = '/api/food';
export const SLOTS: Record<string, string> = { breakfast: tr('Breakfast'), lunch: tr('Lunch'), dinner: tr('Dinner'), snack: tr('Snack') };
const LOOK: Record<string, [string, number]> = { breakfast: ['cup', 5], lunch: ['bowl', 6], dinner: ['moon', 2], snack: ['apple', 7] };
export const TIMES: Record<string, string> = { morning: tr('Morning'), midday: tr('Lunch'), afternoon: tr('Afternoon'), evening: tr('Evening'), any: tr('Whenever you want') };
export const WEEK = [tr('Mon'), tr('Tue'), tr('Wed'), tr('Thu'), tr('Fri'), tr('Sat'), tr('Sun')];

export async function call<T = any>(host: HestiaHost, method: HttpMethod, path: string, body?: unknown, query?: Record<string, any>): Promise<ApiResult<T>> {
  const r = await host.api<T>(method, `${API}${path}`, { body, query });
  if (!r.ok && method !== 'GET') host.toast(r.error || tr('Error'), r.status === 202 ? 'info' : 'warning');
  return r;
}
/** The meals of a day with those that wait for the network; `name(dish id)` and `plan(slot)` say what a tap meant. */
export function withWaiting(host: HestiaHost, day: string, meals: any[], known: { dish?(id: string): any; plan?(slot: string): any } = {}): any[] {
  let out = [...meals];
  for (const w of host.waiting?.() ?? []) {
    const p = w.path.slice(API.length), b = w.body ?? {}, id = /^\/meals\/([^/]+)$/.exec(p)?.[1];
    if (id && w.method === 'DELETE') out = out.filter(m => m.id !== decodeURIComponent(id));
    else if (id && w.method === 'PUT') out = out.map(m => (m.id === decodeURIComponent(id) ? { ...m, ...b } : m));
    else if (w.method === 'POST' && ['/eat', '/meals', '/plan/eaten'].includes(p) && (b.date || localDay(new Date(b.at || w.at))) === day) {
      const d = p === '/plan/eaten' ? known.plan?.(b.slot) : b.dish ? known.dish?.(b.dish) : null;
      const text = d?.name || d?.text || b.text;
      if (text && !out.some(m => b.id && m.id === b.id)) out.push({ id: b.id || '', slot: b.slot || 'snack', text, kcal: b.kcal ?? d?.kcal ?? null, protein: b.protein ?? d?.protein ?? null, date: day, waits: true });
    }
  }
  return out;
}
export const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const noon = (iso: string) => new Date(iso + 'T12:00:00');
export const shift = (iso: string, n: number) => { const d = noon(iso); d.setDate(d.getDate() + n); return localDay(d); };
export const weekday = (iso: string) => noon(iso).toLocaleDateString(locale(), { weekday: 'long' });
export const dayName = (iso: string) => iso === localDay() ? tr('Today') : iso === shift(localDay(), -1) ? tr('Yesterday')
  : noon(iso).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' });
export const dayShort = (iso: string) => noon(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' });
export const hhmm = (at: string) => new Date(at).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
export const num = (n: number) => Math.round(n).toLocaleString(locale());

/** The dish has its own picture; without one, the meal's. */
export const slotIcon = (slot: string, icon = '') => html`<span class="k" style="--c:var(--cal-${LOOK[slot]?.[1] ?? 8})"><hxk-icon name=${icon || (LOOK[slot]?.[0] ?? 'leaf')} size="20"></hxk-icon></span>`;
/** «690 calories and 46 grams of protein», with what is known. */
export const amounts = (d: any) => d.kcal && d.protein ? tr('{0} calories and {1} grams of protein.', num(d.kcal), num(d.protein)) : d.kcal ? tr('{0} calories.', num(d.kcal)) : '';

/** What is left of a goal: the level goes down as the day goes on. */
export function envelope(name: string, eaten: number, target: number | null, unit: string, colour: number, choose?: () => void) {
  const left = target === null ? 0 : target - eaten, u = unit ? ` ${unit}` : '';
  return html`<div class="card eb" style="--c:var(--cal-${colour})">${target && left > 0 ? html`<span class="fill" style="height:${Math.min(100, Math.round(100 * left / target))}%"></span>` : nothing}
    <span class="t">${name}</span><span class="n">${num(target === null ? eaten : Math.abs(left))}${u} <small>${target === null ? tr('eaten') : left < 0 ? tr('over') : tr('left::remain')}</small></span>
    <span class="m">${target === null ? choose ? html`<button class="link" @click=${choose}>${tr('Set a goal')}</button>` : tr('no goal set') : tr('goal::{0} of {1}', num(eaten), num(target) + u)}</span></div>`;
}

let toTake: number | undefined;
/** The one menu of the space, on every page of it. */
export function foodSide(host: HestiaHost, here: string, count?: number) {
  if (count !== undefined) toTake = count;
  const item = (page: string, label: string, icon: string, n?: number): SideItem => ({ page, label, icon, count: n, active: here === page });
  host.side?.([
    { items: [item('today', tr('Today'), 'leaf'), item('eat', tr('What did you eat?'), 'bowl'), item('week', tr('The week at the table'), 'calendar'), item('supplements', tr('Supplements'), 'pill', toTake)] },
    { label: tr('To understand'), items: [item('diet', tr('My diet'), 'target'), item('history', tr("How I'm eating"), 'chart')] }]);
  if (toTake === undefined) { toTake = 0; void host.api('GET', `${API}/today`).then(r => { if (r.ok) foodSide(host, here, r.data.groups.filter((g: any) => !g.done).length); }); }
}

export const foodStyles = css`
  .card h2 { font-size: 18px; margin: 0 0 10px; }
  .split { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 18px; align-items: start; } .r { display: grid; gap: 16px; }
  .k { width: 40px; height: 40px; flex: none; border-radius: 13px; display: grid; place-items: center; color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent); }
  .acts { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 13px; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .eb { position: relative; overflow: hidden; display: flex; flex-direction: column; min-height: 124px; } .eb > * { position: relative; } .eb .fill { position: absolute; left: 0; right: 0; bottom: 0; background: color-mix(in srgb, var(--c) 22%, transparent); transition: height .5s ease; }
  .eb .t { font-weight: 600; } .eb .n { font-size: 28px; font-weight: 700; letter-spacing: -.02em; margin-top: auto; padding-top: 10px; } .eb .n small { font-size: 14px; font-weight: 400; letter-spacing: 0; color: var(--text-2); } .eb .m { font-size: 13.5px; color: var(--text-2); }
  .tick { display: flex; align-items: center; gap: 12px; padding: 8px 0; width: 100%; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; } .tick > span:last-child { min-width: 0; } .tick small { display: block; color: var(--text-3); }
  .o { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; border: 2px solid var(--border-strong); flex: none; color: transparent; } [aria-checked=true] .o { background: var(--success); border-color: var(--success); color: #fff; }
  .form { display: grid; gap: 12px; } .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 7px; } .chip { border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); border-radius: var(--radius-full); padding: 7px 14px; font: inherit; font-size: 14px; cursor: pointer; min-height: 36px; }
  .chip[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
  .opt { display: block; width: 100%; padding: 11px 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); color: inherit; font: inherit; text-align: left; cursor: pointer; } .opt:hover { border-color: var(--accent); } .opt b { display: block; } .opt small { color: var(--text-2); }
  @media (max-width: 1000px) { .split { grid-template-columns: minmax(0, 1fr); } }
  @media (max-width: 480px) { .two { gap: 10px; } .eb { min-height: 100px; padding: 12px 14px; } .eb .n { font-size: 23px; } }
  @media (prefers-reduced-motion: reduce) { .eb .fill { transition: none; } }
`;
