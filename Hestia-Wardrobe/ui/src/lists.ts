/** The two lists of the wardrobe with their filters. Without network (or while the module does not answer) the filters
 *  work on the whole list this device keeps (`ready` in the plugin declaration), so no filter tells an empty wardrobe. */
import type { ApiResult, HestiaHost } from '@hestia/webui-sdk';
import { API, named, norm } from './util';

const HERE = 'active,laundry,lent,stored,to_repair';
const WHOLE: Record<'pieces' | 'outfits', Record<string, any>> = {
  pieces: { status: HERE, limit: 1000, sort: 'name' }, outfits: { limit: 1000, sort: 'favorites' } };

export async function listed(host: HestiaHost, what: 'pieces' | 'outfits', query: Record<string, any>): Promise<ApiResult> {
  const live = await host.api('GET', `${API}/${what}`, { query, optional: true });
  if (live.ok || (live.status !== 0 && live.status < 500)) return live;
  const r = await host.api('GET', `${API}/${what}`, { query: WHOLE[what] });
  // «To give away», «wished for» are not in the list kept here: said as missing, not as none.
  if (!r.ok || (what === 'pieces' && query.status && !String(query.status).split(',').every(s => s === 'to_wash' || HERE.split(',').includes(s)))) return live;
  const items = filtered(r.data.items, query);
  return { ...r, data: { total: items.length, items } };
}

export function filtered(all: any[], q: Record<string, any>): any[] {
  const some = (v: unknown, list: string[]) => !v || String(v).split(',').some(x => list.includes(x));
  const words = norm(q.q || '').split(/\s+/).filter(Boolean);
  const text = (x: any) => norm([x.name, x.notes, x.brand, x.category_label, x.subcategory_label, ...(x.colors || []).map((c: any) => c.name), ...(x.pieces || []).flatMap((p: any) => [p, ...(p.alternatives || [])]).map(named)].filter(Boolean).join(' '));
  const out = all.filter(x => some(q.kind, [x.kind]) && some(q.status, [x.status || 'active', ...(x.wash?.state === 'to_wash' && x.status === 'active' ? ['to_wash'] : [])]) && some(q.category, [x.category, x.subcategory])
    && some(q.season, x.seasons || []) && some(q.occasion, x.occasions || []) && some(q.style, x.styles || [])
    && some(q.color, (x.colors || []).map((c: any) => c.key)) && (!q.favorite || !!x.favorite === (String(q.favorite) === 'true'))
    && words.every(w => text(x).includes(w)));
  const by: Record<string, (a: any, b: any) => number> = {
    name: (a, b) => Number(!a.brand) - Number(!b.brand) || named(a).localeCompare(named(b)), recent: (a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')),
    worn: (a, b) => (b.wear_count || 0) - (a.wear_count || 0), least_recent: (a, b) => String(a.last_worn || '').localeCompare(String(b.last_worn || '')),
    rating: (a, b) => (b.rating || 0) - (a.rating || 0), favorites: (a, b) => Number(!!b.favorite) - Number(!!a.favorite) };
  return by[q.sort] ? [...out].sort(by[q.sort]) : out;
}
