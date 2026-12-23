/** What the pages of the space share: the one side bar, how a person and a date are written, the common shapes. */
import { css, html, locale, tr } from '@hestia/webui-sdk';
import type { ApiResult, HestiaHost, HttpMethod, SideItem } from '@hestia/webui-sdk';

export const API = '/api/people';
export const RELATIONS = [
  { value: 'family', label: tr('Family') }, { value: 'partner', label: tr('Partner') }, { value: 'friend', label: tr('Friend') },
  { value: 'colleague', label: tr('alt::Link') }, { value: 'other', label: tr('Other') }];
export const GROUPS: Array<[string, string[]]> = [[tr('Family'), ['partner', 'family']], [tr('Friends'), ['friend']], [tr('Work'), ['colleague']], [tr('Other people'), ['other']]];

export async function call<T = any>(host: HestiaHost, method: HttpMethod, path: string, body?: unknown, query?: Record<string, string>): Promise<ApiResult<T>> {
  const r = await host.api<T>(method, `${API}${path}`, body === undefined && !query ? undefined : { body, query });
  if (!r.ok && method !== 'GET') host.toast(r.status === 0 ? tr('Not reachable, try again') : r.error || tr('Error'), 'warning');
  return r;
}

let counts: { people?: number; dates?: number; gifts?: number } = {};
/** The one menu of the space, on every page of it. */
export function peopleSide(host: HestiaHost, here: string, items?: any[]) {
  if (items) counts = { people: items.length, dates: items.reduce((n, p) => n + p.dates.length, 0), gifts: items.reduce((n, p) => n + p.gift_ideas.length, 0) };
  const item = (page: string, label: string, icon: string, n?: number): SideItem => ({ page, label, icon, count: n || undefined, active: here === page });
  host.side?.([{ items: [item('people', tr('Who I care about'), 'user', counts.people), item('dates', tr('Special dates'), 'calendar', counts.dates), item('gifts', tr('Gift ideas'), 'sparkle', counts.gifts)] }]);
}

const at = (iso: string) => new Date(iso + 'T12:00:00');
/** «Sun 27» when it is near, «6 Jan» otherwise. */
export const shortDay = (d: any) => at(d.next).toLocaleDateString(locale(), d.in_days < 14 ? { weekday: 'short', day: 'numeric' } : { day: 'numeric', month: 'short' });
export const longDay = (iso: string) => at(iso).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' });
export const monthOf = (iso: string) => cap(at(iso).toLocaleDateString(locale(), { month: 'long', year: 'numeric' }));
export const cap = (s: string) => s.charAt(0).toLocaleUpperCase() + s.slice(1);
export const inDays = (n: number) => n === 0 ? tr('today') : n === 1 ? tr('tomorrow') : tr('in {0} days', n);
export const weekDay = (iso: string) => at(iso).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric' });
/** When, at the beginning of a sentence. */
export const whenStart = (d: any) => d.in_days === 0 ? tr('when::Today') : d.in_days === 1 ? tr('when::Tomorrow') : d.in_days < 7 ? cap(at(d.next).toLocaleDateString(locale(), { weekday: 'long' })) : tr('In {0} days', d.in_days);

/** The line under a name: the near date, else the last thing told, else a taste, else who they are. */
export function line(p: any): string {
  const d = p.dates[0];
  if (d && d.in_days <= 30) return `${d.label.toLocaleLowerCase()} ${inDays(d.in_days)}`;
  if (p.facts[0]) return p.facts[0].text;
  if (p.likes?.length) return tr('likes: {0}', p.likes.slice(0, 2).join(', '));
  if (p.dislikes?.length) return tr('better to avoid: {0}', p.dislikes.slice(0, 2).join(', '));
  return p.detail || (d?.turns ? tr('turns {0}', d.turns) : '');
}
/** What a gift is at now. */
export function giftState(g: any): string {
  if (g.state === 'given') return g.given_on ? (g.given_on.slice(0, 4) === String(new Date().getFullYear()) ? tr('given this year') : tr('given in {0}', g.given_on.slice(0, 4))) : tr('already given');
  if (g.state === 'planned') return g.remind_on ? tr('to get, I remind you on {0}', at(g.remind_on).toLocaleDateString(locale(), { day: 'numeric', month: 'short' })) : tr('to get');
  return tr('idea');
}

export function face(p: { id?: string; name: string }, big = false) {
  const words = p.name.trim().split(/\s+/), two = words.length > 1 ? words[0][0] + words[words.length - 1][0] : p.name.slice(0, 2);
  const n = [...(p.id || p.name)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7) % 8 + 1;
  return html`<span class="face ${big ? 'big' : ''}" aria-hidden="true" style="--c:var(--cal-${n})">${two.toLocaleUpperCase()}</span>`;
}

export const peopleStyles = css`
  .card h2 { font-size: 18px; margin: 0; } .card h3 { font-size: 14px; margin: 14px 0 4px; color: var(--text-2); } .card h3:first-child { margin-top: 0; }
  .acts { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 14px; }
  .face { width: 42px; height: 42px; flex: none; border-radius: 50%; display: grid; place-items: center; font-weight: 650; font-size: 15px; color: #fff; background: color-mix(in srgb, var(--c) 82%, #000); }
  .face.big { width: 68px; height: 68px; font-size: 23px; }
  .who { display: flex; align-items: center; gap: 13px; width: 100%; min-height: 60px; padding: 8px 10px; border: 0; border-radius: var(--radius-lg); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .who:hover { background: var(--surface-2); } .who[aria-current=true] { background: var(--accent-soft); }
  .who > span:nth-child(2) { flex: 1; min-width: 0; } .who b { display: block; overflow-wrap: anywhere; } .who small { display: block; color: var(--text-2); font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .who .at { flex: none; color: var(--text-2); font-size: 13.5px; max-width: 45%; text-align: right; }
  .head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; } .chip { min-height: 38px; padding: 0 13px; border-radius: 12px; border: 0; background: var(--surface-2); color: inherit; font: inherit; cursor: pointer; overflow-wrap: anywhere; } .chip[aria-pressed=true] { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
  .form { display: grid; gap: 13px; }
`;
