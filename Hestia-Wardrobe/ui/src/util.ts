/** Wardrobe UI helpers: API calls, meta cache, labels, photo URLs and shared styles. */
import { HestiaElement, css, html, nothing, locale, tr } from '@hestia/webui-sdk';
import type { ApiResult, HestiaHost, HttpMethod } from '@hestia/webui-sdk';

export const API = '/api/wardrobe';

export interface Vocab { key: string; label: string; hidden?: boolean; order?: number; kind?: string; slot?: string; parent?: string; hex?: string; warmth?: number; formality?: number }
export interface Meta {
  kinds: Record<string, string>; seasons: Record<string, string>; statuses: Record<string, string>;
  conditions: Record<string, string>; slots: Record<string, string>; look: Record<string, string>; collection_types: Record<string, string>;
  vocabularies: Record<string, Vocab[]>; today: string; season: string; currency: string; goal: any; wash_times?: Record<string, number>;
}

let _meta: Promise<Meta | null> | null = null;
let _metaAt = 0;
/** Meta (labels + vocabularies) shared by every element, refreshed every 5 minutes or on demand. */
export function meta(host: HestiaHost, force = false): Promise<Meta | null> {
  if (!_meta || force || Date.now() - _metaAt > 300_000) {
    _metaAt = Date.now();
    _meta = host.api<Meta>('GET', `${API}/meta`).then(r => (r.ok ? r.data : null));
  }
  return _meta;
}
export function resetMeta() { _meta = null; }

export async function call<T = any>(host: HestiaHost, method: HttpMethod, path: string, body?: unknown, query?: Record<string, any>): Promise<ApiResult<T>> {
  const r = await host.api<T>(method, `${API}${path}`, { body, query });
  if (!r.ok) host.toast(r.status === 0 ? tr('You are offline: try again when you are back online') : (r.error || (r.data as any)?.detail || tr("Error {0}", r.status)), r.status === 202 ? 'info' : 'danger');
  return r;
}

export const photo = (host: HestiaHost, id: string | null | undefined, size: 'thumb' | 'medium' | 'original' = 'thumb') =>
  id ? host.image(`${API}/files/${id}?size=${size}`) : '';

export const vocabOptions = (m: Meta | null, name: string, withHidden = false) =>
  (m?.vocabularies?.[name] || []).filter(v => withHidden || !v.hidden);
export const label = (m: Meta | null, name: string, key: string) =>
  (m?.vocabularies?.[name] || []).find(v => v.key === key)?.label || key;

export const SEASON_ICON: Record<string, [string, string]> = { spring: ['leaf', 'success'], summer: ['sun', 'warning'], autumn: ['leaf', 'warning'], winter: ['snowflake', 'info'] };
/** Season as a stroke icon coloured by season (spring green, summer/autumn amber, winter blue). */
export const seasonIcon = (k: string, size = 14) => SEASON_ICON[k] ? html`<hxk-icon name=${SEASON_ICON[k][0]} size=${size} tone=${SEASON_ICON[k][1]}></hxk-icon>` : nothing;
export const STATUS_TONE: Record<string, string> = { active: 'success', laundry: 'info', lent: 'warning', stored: 'neutral', to_repair: 'warning', to_donate: 'neutral', wishlist: 'accent' };

export function localDay(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
export function dayLabel(iso?: string | null): string {
  if (!iso) return '';
  const t = localDay(), y = localDay(new Date(Date.now() - 86400000));
  if (iso.slice(0, 10) === t) return tr('Today');
  if (iso.slice(0, 10) === y) return tr('Yesterday');
  return new Date(iso.slice(0, 10) + 'T12:00:00').toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' });
}
export function relDays(iso?: string | null): string {
  if (!iso) return tr('never recorded');
  const days = Math.round((Date.parse(localDay() + 'T12:00:00') - Date.parse(iso.slice(0, 10) + 'T12:00:00')) / 86400000);
  return days <= 0 ? tr('today') : days === 1 ? tr('yesterday') : days < 14 ? tr("{0} days ago", days) : days < 60 ? tr('{0} weeks ago', Math.round(days / 7)) : tr('{0} months ago', Math.round(days / 30));
}
export const money = (v: number | null | undefined, cur = 'EUR') =>
  v === null || v === undefined ? '–' : new Intl.NumberFormat(locale(), { style: 'currency', currency: cur || 'EUR', maximumFractionDigits: v % 1 ? 2 : 0 }).format(v);

export const norm = (s: string) => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

/** «Felix Hardy Polo nero»: the brand is how the owner knows his clothes, so it always comes first. */
export function named(p: any): string {
  const brand = (p?.brand || '').trim(), name = p?.name || '';
  return brand && !norm(name).startsWith(norm(brand)) ? `${brand} ${name}` : name;
}
/** Where an item is on the first page: clothes by their own kind (shirts, T-shirts…), shoes and accessories all together. */
export const group = (p: any): string => (p.kind === 'garment' && p.subcategory) || p.category;
/** The photo of a category: of the item the owner chose, else of the one whose name says the category best («T-shirt» → a T-shirt). */
export function picture(c: any, pieces: any[]): string {
  const own = pieces.find(p => p.id === c.picture && p.photos?.length);
  const words = norm(c.label).split(/[^a-z0-9]+/).filter(w => w.length > 2).map(w => w.slice(0, 5));
  const fits = (p: any) => words.filter(w => norm(p.name).includes(w)).length;
  const list = pieces.filter(p => p.photos?.length && [p.category, p.subcategory, group(p)].includes(c.key));
  return (own ?? list.reduce((a: any, b: any) => (!a || fits(b) > fits(a) ? b : a), undefined))?.photos[0] || '';
}
/** The same for a card: the brand on its line, then what it is. */
export function branded(p: any) {
  const brand = (p?.brand || '').trim(), name = p?.name || '';
  return html`${brand ? html`<b class="br">${brand}</b>` : nothing}<span class="nm">${brand && norm(name).startsWith(norm(brand)) ? name.slice(brand.length).replace(/^[\s·-]+/, '') || name : name}</span>`;
}

/** The click of a real link (`href=${host.link(page)}`): here a touch moves inside the site, while a long press, the middle button or
 *  Ctrl keep what the browser does with a link (another tab). */
export const open = (host: HestiaHost, page: string, params?: Record<string, string>) => (e: MouseEvent) => {
  if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  host.navigate(page, params);
};

/** «To wash» and «worn 2 of 3»: what the item needs, nothing while it is clean. */
export function washing(p: any): string {
  const w = p?.wash;
  return w?.state === 'to_wash' ? tr('To wash') : w?.state === 'worn' ? tr('Worn {0} of {1} before washing', w.uses, w.limit) : '';
}
/** These items are clean again; «Undo» puts back what there was. */
export async function washed(host: HestiaHost, ids: string[], after: () => void): Promise<void> {
  const r = await call(host, 'POST', '/pieces/washed', { ids });
  if (!r.ok) return;
  host.toast(ids.length === 1 ? tr('Clean again') : tr('{0} items clean again', r.data.updated), 'success',
    { label: tr('Undo'), run: async () => { await call(host, 'POST', '/pieces/washed', { undo: r.data.undo }); after(); } });
  after();
}

/** Colour dots of a piece (primary first). */
export function dots(colors: any[] | undefined, size = 12) {
  if (!colors?.length) return nothing;
  return html`<span class="dots">${colors.slice(0, 4).map(c => html`<span class="dot" title=${c.name || c.key}
    style="width:${size}px;height:${size}px;background:${c.hex || 'var(--surface-3)'}"></span>`)}</span>`;
}

/** Page/widget base: loads on connect, on ctx change and on host refresh. */
export abstract class WardrobeElement extends HestiaElement {
  protected m: Meta | null = null;
  connectedCallback() {
    super.connectedCallback();
    this.onHost('refresh', () => this.reload());
    this.onHost('visible', () => this.reload());
    this.reload();
  }
  willUpdate(ch: Map<string, unknown>) {
    if (ch.has('ctx') && ch.get('ctx') !== undefined) this.reload();
  }
  protected async reload(force = false) {
    if (!this.host) return;
    this.m = await meta(this.host, force);
    await this.load();
    this.requestUpdate();
  }
  protected async load(): Promise<void> { /* element specific */ }
}

export const wardrobeStyles = css`
  h1 { font-size: 22px; font-weight: 650; margin: 0; letter-spacing: -.01em; }
  h2 { font-size: 15px; font-weight: 600; margin: 0; }
  h3 { font-size: 12px; font-weight: 600; margin: 0; color: var(--text-2); text-transform: uppercase; letter-spacing: .04em; }
  .head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .head .sub { color: var(--text-3); font-size: 13px; }
  .tabs, .chips { display: flex; gap: 6px; flex-wrap: wrap; }
  .chip { border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); border-radius: var(--radius-full);
    padding: 5px 12px; font: inherit; font-size: 13px; cursor: pointer; min-height: 32px; display: inline-flex; align-items: center; gap: 6px; }
  .chip:hover { background: var(--surface-2); }
  .chip[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
  .chip.soft[aria-pressed=true] { background: var(--accent-soft); color: var(--accent); border-color: transparent; font-weight: 600; }
  input.in, select.in, textarea.in { font: inherit; color: var(--text); background: var(--surface-2); border: 1px solid var(--border-strong);
    border-radius: var(--radius-sm); padding: 7px 10px; outline: none; min-width: 0; }
  input.in:focus, select.in:focus, textarea.in:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
  input.num { width: 84px; }
  .between { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .link { color: var(--accent); cursor: pointer; background: none; border: none; font: inherit; padding: 0; }
  .empty { color: var(--text-3); font-size: 13px; padding: 8px 0; }
  .pill { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--text-2); background: var(--surface-2);
    border-radius: var(--radius-full); padding: 2px 8px; }
  .dots { display: inline-flex; gap: 3px; vertical-align: middle; }
  .dot { border-radius: 50%; border: 1px solid var(--border-strong); display: inline-block; }
  .tiles { display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(var(--tile, 160px), 1fr)); }
  .tile { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-lg); overflow: hidden; cursor: pointer;
    display: flex; flex-direction: column; position: relative; transition: border-color var(--dur-fast) var(--ease); }
  a.tile, a.li, a.need1 { color: inherit; text-decoration: none; }
  .tile .br { font-weight: 700; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tile .br + .nm { font-weight: 450; color: var(--text-2); font-size: 13px; }
  .grow .br { font-weight: 700; margin-right: .35em; }
  .tile:hover { border-color: var(--border-strong); }
  .tile[data-sel=true] { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
  .tile .ph { aspect-ratio: 1; background: var(--surface-2); display: grid; place-items: center; color: var(--text-3); overflow: hidden; }
  .tile .ph img { width: 100%; height: 100%; object-fit: cover; }
  .tile .tx { padding: 8px 10px; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .tile .nm { font-weight: 550; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tile .fav { position: absolute; top: 6px; right: 6px; width: 22px; height: 22px; border-radius: 50%; background: var(--surface);
    box-shadow: 0 1px 3px rgba(0,0,0,.25); display: grid; place-items: center; }
  .tile .badge { position: absolute; top: 6px; left: 6px; }
  .tile .check { position: absolute; top: 6px; right: 6px; width: 22px; height: 22px; border-radius: 50%; background: var(--accent);
    color: var(--accent-contrast); display: grid; place-items: center; }
  .thumb { width: 44px; height: 44px; border-radius: var(--radius-sm); background: var(--surface-2); object-fit: cover; flex: none;
    display: grid; place-items: center; color: var(--text-3); overflow: hidden; }
  .thumb img { width: 100%; height: 100%; object-fit: cover; }
  .list { display: flex; flex-direction: column; }
  .li { display: flex; align-items: center; gap: 10px; padding: 8px 4px; border-bottom: 1px solid var(--border); cursor: pointer; }
  .li:last-child { border-bottom: none; }
  .li:hover { background: var(--surface-2); }
  .form { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; }
  .bar { position: sticky; bottom: 0; z-index: 2; background: var(--surface); border: 1px solid var(--border-strong); border-radius: var(--radius-lg);
    padding: 8px 12px; box-shadow: var(--shadow-2); display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .big { font-size: 22px; font-weight: 650; line-height: 1.15; }
  .reasons { display: flex; gap: 4px; flex-wrap: wrap; }
  @media (max-width: 860px) { .page { padding: 12px 12px 90px; } .tiles { --tile: 130px; gap: 8px; } }
`;

/** One photo or the category initial when there is no photo. */
export function img(host: HestiaHost, id: string | null | undefined, alt: string, size: 'thumb' | 'medium' = 'thumb') {
  return id ? html`<img loading="lazy" src=${photo(host, id, size)} alt=${alt}>` : html`<hxk-icon name="shirt" size="28"></hxk-icon>`;
}
