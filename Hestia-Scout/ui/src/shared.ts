import { css, html, locale, tr } from '@hestia/webui-sdk';

export interface Listing {
  id: string; url: string; title: string; address: string; city: string;
  price: number | null; price_per_m2: number | null; surface_m2: number | null;
  rooms: number | string | null; bedrooms: number | null; bathrooms: number | null; floor: string | null;
  elevator: boolean; balcony: boolean; parking: boolean;
  image: string; status: string; status_label: string; flag: '' | 'favorite' | 'discarded';
  source: string; from_mail?: string; created_at: string | null; updated_at: string | null;
  lat: number | null; lon: number | null; visit_at: string; was: { price: number; at: string } | null;
  page_read: boolean; fits: boolean; just_right: boolean; checks: Check[]; note: { tone: string; text: string } | null;
  area: { city: string; count: number; ppm2: number } | null;
}
export interface Check { state: 'yes' | 'no' | 'ask'; text: string }
export interface Wish { towns: string[]; price_max: number; rooms_min: number; surface_min: number; must: string[] }
export interface Overview {
  todo: number; just_right: number; favorite: number; visit: number; outside: number; discarded: number; to_complete: number;
  today: number; today_kept: number; keep_days?: number; wish: Wish; places?: Pin[]; pin_icons?: string[]; roads?: boolean;
}
/** A place of the owner on the map. `exact` false: only its town is known, so no way is measured to it. */
export interface Pin { id: string; name: string; icon: string; kind: string; address: string; lat: number; lon: number; exact: boolean }
export interface Way { km: number; min: number }
export interface Roads {
  state: 'ok' | 'off' | 'no_position' | 'error'; complete?: boolean;
  places?: (Pin & { car: Way | null; foot: Way | null })[];
  services?: { kind: string; name: string; icon: string; lat: number; lon: number; car: Way | null; foot: Way | null }[];
}
/** «11 min on foot», by car when it is far; empty when the way is not known. */
export const wayTime = (p: { car: Way | null; foot: Way | null }) => p.foot && p.foot.min <= 30 ? tr('{0} min on foot', p.foot.min) : p.car ? tr('{0} min by car', p.car.min) : '';
/** Why there are no ways (empty: there are). */
export const noWays = (r: Roads | null | undefined) => !r ? tr('I am measuring the roads…') : r.state === 'off' ? tr('Open it to let me measure the ways.')
  : r.state === 'no_position' ? tr('The listing does not say the street: I cannot measure the way.') : r.state === 'error' ? tr('The map services do not answer now.') : '';
/** A reason of the opinion and its general topic: the owner says on the topic if it counts for them. */
export interface Reason { text: string; about: string }
export type Side = 'plus' | 'minus' | 'neutral';
export type Tastes = Record<Side, string[]>;
export interface Opinion { state: 'ok' | 'thinking' | 'error'; short?: string; for?: Reason[]; against?: Reason[]; doubts?: string[]; ask?: string[]; opinion?: string; message?: string }
export interface ListingDetail extends Listing {
  summary: string; images: string[]; features: string[];
  characteristics: Record<string, string>; heating: string | null; year_built: number | null;
  property_state: string | null; condo_fees: number | string | null; agency: string;
  agent: string; phone: string; reference: string; updated_text: string;
  energy_class: string | null; consumption_kwh_m2: number | null; certificate: string | null; climatization: string | null;
  property_type: string | null; total_floors: number | null; kitchen: string | null; furnished: string | null; exposure: string | null;
  availability: string | null; usable_surface_m2: number | null; land_m2: number | null; price_max: number | null; heating_expenses: string | null;
  plans: string[]; videos: string[]; surfaces: { name: string; surface_m2: number | null; floor: string | null }[];
  lift: boolean | null; points: Check[]; ask: string[]; message: string;
  contract: string | null; ownership: string | null; occupancy: string | null; garage: string | boolean | null; balconies: string | boolean | null;
  terrace: string | boolean | null; garden: string | boolean | null; cellar: string | boolean | null; windows?: string; works_done?: string;
  /** What comes from the text of the listing, not from its data: field → the words it was read from. */
  read: Record<string, string>; text_read: boolean; tastes: Tastes;
  /** What the owner said of this house, written down by the assistant. */
  note_mine: string;
}
export interface Stats {
  total: number; new: number; favorites: number; discarded: number; available: number;
  avg_price: number | null; avg_ppm2: number | null;
  by_status: { status: string; label: string; count: number }[];
  weeks: { week: string; label: string; count: number }[];
  price_by_city: { city: string; count: number; avg_price: number | null; avg_ppm2: number | null }[];
  cities: string[];
}

const nf = new Intl.NumberFormat(locale());
export const euro = (n: number | null | undefined) => n ? `€ ${nf.format(n)}` : '—';
/** «259.000 €», as it is said; the sign goes where the language puts it. */
export const money = (n: number) => new Intl.NumberFormat(locale(), { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(n);
export const compactEuro = (n: number | null | undefined) =>
  n ? `€ ${new Intl.NumberFormat(locale(), { notation: 'compact', maximumFractionDigits: 1 }).format(n)}` : '—';
export const num = (n: number | null | undefined) => (n || n === 0) ? nf.format(n) : '—';

export const statusTone = (s: string) =>
  ({ available: 'success', in_negotiation: 'warning', investment_occupied: 'info', sold: 'danger' } as Record<string, string>)[s] ?? 'neutral';

export function ago(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso); const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return tr('today'); if (days === 1) return tr('yesterday'); if (days < 7) return tr("{0} days ago", days);
  return d.toLocaleDateString(locale(), { day: 'numeric', month: 'short' });
}

export function facts(l: Listing): string {
  return [l.surface_m2 ? `${num(l.surface_m2)} m²` : '', l.rooms ? (Number(l.rooms) === 1 ? tr('1 room') : tr('{0} rooms', l.rooms)) : '', l.city].filter(Boolean).join(' · ');
}

/** «Via Lecco 9, Monza · 88 m² · floor 3». */
export function where(l: Listing): string {
  const street = l.address.split(',').map(x => x.trim()).filter(Boolean).find(x => x !== l.city && /\d|\s/.test(x));
  const floor = l.floor ? (/^-?\d+$/.test(l.floor) ? tr('floor {0}', l.floor) : l.floor) : '';
  return [[street, l.city].filter(Boolean).join(', '), l.surface_m2 ? `${num(l.surface_m2)} m²` : '', floor].filter(Boolean).join(' · ');
}
/** «Friday 26 at 18:00». */
export const past = (iso: string) => new Date(iso).getTime() < Date.now();
export const visitDay = (iso: string) => { const d = new Date(iso); return tr('{0} at {1}', d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }), d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })); };

export const MAPS = 'https://www.google.com/maps/search/?api=1&query=';
/** A shop is looked for by its name, there; a pin of the owner has a name only they know, so its point is enough. */
export const placeOnMaps = (p: { name: string; lat: number; lon: number; id?: string }) => p.id || !p.name ? `${MAPS}${p.lat},${p.lon}`
  : `https://www.google.com/maps/search/${encodeURIComponent(p.name)}/@${p.lat},${p.lon},17z`;

const SITES: [RegExp, string][] = [[/(^|\.)idealista\.it$/, 'Idealista'], [/(^|\.)immobiliare\.it$/, 'Immobiliare.it']];      // external-name: the sites' own names
/** «Open on Idealista»: the words of the link to the listing. */
export function siteLink(l: Listing): string {
  const host = URL.canParse(l.url) ? new URL(l.url).hostname : '', site = SITES.find(([h]) => h.test(host))?.[1];
  return site ? tr('Open on {0}', site) : tr('Open listing');
}

const NO_PHOTO = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='-36 -24 96 72' fill='none' stroke='%23999' stroke-width='1.5'%3E%3Cpath d='M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z'/%3E%3C/svg%3E";

/** Photo with a calm fallback (listing CDNs block hotlinks now and then). The same <img> stays in the page: replacing
 *  it broke the next draw of the list, that kept the old photos (2026-12-22). */
export const photo = (src: string, cls = 'ph') => html`<img class=${cls} src=${src || NO_PHOTO} alt="" loading="lazy" referrerpolicy="no-referrer"
  @error=${(e: Event) => { const img = e.target as HTMLImageElement; if (img.src !== NO_PHOTO) img.src = NO_PHOTO; }}>`;

export const TONE: Record<string, string> = { success: 'var(--success)', warning: 'var(--warning)', danger: 'var(--danger)' };
