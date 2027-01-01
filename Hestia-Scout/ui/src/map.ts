/**
 * <scout-map> — the houses on a street map (docs/work/2026-12-22-pages-redesign §3.7): a price for every house, the
 * owner's places as dark labels with their icon, the favourites in red with a heart. Drag, wheel, pinch, + and −, arrow keys. The pictures of the map come from
 * OpenStreetMap, straight to the browser; nothing about the houses is sent there.
 */
import { LitElement, css, html, nothing, plural, tokens, tr } from '@hestia/webui-sdk';
import { MAPS, placeOnMaps } from './shared';

export interface MapPoint { id: string; lat: number; lon: number; label: string; title?: string; fav?: boolean }
/** `id` = a pin of the owner. A touch on a place opens it in Google Maps. */
export interface MapPlace { id?: string; name: string; icon?: string; lat: number; lon: number }

const TILE = 256, MIN = 5, MAX = 18;
const TILES = 'https://tile.openstreetmap.org';       // external-name: the site's own address
const world = (z: number) => TILE * 2 ** z;
const toX = (lon: number, z: number) => (lon + 180) / 360 * world(z);
const middle = (g: { lat: number; lon: number }[]) => ({ lat: g.reduce((a, p) => a + p.lat, 0) / g.length, lon: g.reduce((a, p) => a + p.lon, 0) / g.length });
const toY = (lat: number, z: number) => { const s = Math.sin(lat * Math.PI / 180); return (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * world(z); };

export class ScoutMap extends LitElement {
  static properties = { points: { attribute: false }, near: { attribute: false }, places: { attribute: false }, active: {}, placing: { type: Boolean, reflect: true }, z: { state: true }, x: { state: true }, y: { state: true }, size: { state: true } };
  declare points: MapPoint[]; declare places: MapPlace[]; declare active: string;
  /** What the map closes in on, until it is empty again: then every house. */
  declare near: { lat: number; lon: number }[];
  /** The next touch on the map is a point: it is told with `spot`. */
  declare placing: boolean;
  /** Centre of the map in pixels of the whole world at zoom `z`. */
  declare z: number; declare x: number; declare y: number; declare size: [number, number];
  private fitted = '';
  private fingers = new Map<number, [number, number]>();
  private spread = 0;
  private moved = false;
  private watch?: ResizeObserver;

  static styles = [tokens, css`
    :host { display: block; position: relative; overflow: hidden; border-radius: var(--radius-xl); background: var(--surface-2); touch-action: none; user-select: none; -webkit-user-select: none; isolation: isolate; }
    .all { position: absolute; inset: 0; cursor: grab; outline: none; } .all:active { cursor: grabbing; } .all:focus-visible { box-shadow: inset 0 0 0 3px var(--focus-ring); }
    .tiles { position: absolute; inset: 0; } .tiles img { position: absolute; width: 256px; height: 256px; pointer-events: none; }
    .tiles { filter: saturate(.6) brightness(1.04); } :host([dark]) .tiles { filter: saturate(.6) invert(1) hue-rotate(180deg) brightness(.92) contrast(.9); }
    .m { position: absolute; transform: translate(-50%, calc(-100% - 7px)); border: 0; font: 600 13.5px/1 var(--font-sans); padding: 9px 12px; border-radius: 12px; white-space: nowrap; }
    .m::after { content: ''; position: absolute; left: 50%; bottom: -5px; width: 12px; height: 12px; margin-left: -6px; background: inherit; transform: rotate(45deg); border-radius: 2px; }
    .m.under { transform: translate(-50%, 7px); } .m.under::after { bottom: auto; top: -5px; } .m.behind { z-index: 1; }
    .h { background: #fff; color: #13212b; box-shadow: 0 3px 12px rgba(20, 40, 60, .3); cursor: pointer; } .h:hover { z-index: 3; } .h:focus-visible { outline: 3px solid var(--focus-ring); }
    .h[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); z-index: 4; }
    .p { background: #13212b; color: #fff; z-index: 2; cursor: pointer; text-decoration: none; } .p:hover { z-index: 4; background: #2a3d4b; } .p:focus-visible { outline: 3px solid var(--focus-ring); }
    .h.fav { background: #d92d3a; color: #fff; z-index: 3; } .h.fav[aria-pressed=true] { box-shadow: 0 0 0 3px #fff, 0 0 0 6px #d92d3a; }
    :host([placing]) .all { cursor: crosshair; } :host([placing]) .m { pointer-events: none; opacity: .55; }
    .zoom { position: absolute; right: 12px; top: 12px; z-index: 5; display: grid; border-radius: 13px; overflow: hidden; background: #fff; box-shadow: 0 3px 12px rgba(20, 40, 60, .22); }
    .zoom button { width: 38px; height: 38px; border: 0; background: none; color: #13212b; font: 500 20px/1 var(--font-sans); cursor: pointer; } .zoom button:hover { background: #eef2f4; } .zoom button + button { border-top: 1px solid #e3e8eb; }
    .go { position: absolute; left: 12px; bottom: 12px; z-index: 5; display: inline-flex; align-items: center; gap: 8px; min-height: 40px; padding: 0 15px; border-radius: 13px; background: #fff; color: #13212b; box-shadow: 0 3px 12px rgba(20, 40, 60, .3); font: 600 14px/1 var(--font-sans); text-decoration: none; } .go:hover { background: #eef2f4; } .go:focus-visible { outline: 3px solid var(--focus-ring); }
    .by { position: absolute; right: 0; bottom: 0; z-index: 5; font-size: 11px; padding: 3px 8px; background: rgba(255, 255, 255, .82); color: #44525c; border-radius: 9px 0 0; text-decoration: none; }
  `];
  constructor() { super(); this.points = []; this.places = []; this.active = ''; this.near = []; this.placing = false; this.z = 12; this.x = 0; this.y = 0; this.size = [0, 0]; }

  connectedCallback() {
    super.connectedCallback();
    this.watch = new ResizeObserver(([e]) => { this.size = [e.contentRect.width, e.contentRect.height]; });
    this.watch.observe(this);
  }
  disconnectedCallback() { super.disconnectedCallback(); this.watch?.disconnect(); }

  willUpdate(ch: Map<string, unknown>) {
    const key = this.points.map(p => p.id).join();
    if (this.size[0] && this.size[1] && this.points.length && key !== this.fitted) { this.fitted = key; this.fit(); }
    if (ch.has('near') && this.fitted) { if (this.near.length) this.fit(this.near); else if ((ch.get('near') as unknown[] | undefined)?.length) this.fit(); }
  }
  /** Every house on the map, as close as they allow (a place of the owner far away does not count). */
  private fit(points: { lat: number; lon: number }[] = this.points, closest = 15) {
    const lats = points.map(p => p.lat), lons = points.map(p => p.lon);
    const [n, s, e, w] = [Math.max(...lats), Math.min(...lats), Math.max(...lons), Math.min(...lons)];
    let z = closest;
    while (z > MIN && (toX(e, z) - toX(w, z) > this.size[0] - 110 || toY(s, z) - toY(n, z) > this.size[1] - 110)) z--;
    this.z = z; this.x = (toX(e, z) + toX(w, z)) / 2; this.y = (toY(n, z) + toY(s, z)) / 2 - 14;
  }

  /** Labels that would cover each other are one: «6 houses». */
  private groups(): MapPoint[][] {
    const out: { x: number; y: number; points: MapPoint[] }[] = [];
    for (const p of this.points.filter(q => !q.fav)) {
      const x = toX(p.lon, this.z), y = toY(p.lat, this.z), near = out.find(g => Math.abs(g.x - x) < 76 && Math.abs(g.y - y) < 36);
      if (near) near.points.push(p); else out.push({ x, y, points: [p] });
    }
    return [...out.map(g => g.points), ...this.points.filter(q => q.fav).map(q => [q])];          // a favourite is never inside a group
  }
  /** Where each place writes its name, so that it covers neither the houses nor another place: above its point or below it,
   *  with the name or with its picture only. */
  private labels(groups: MapPoint[][]): { place: MapPlace; cls: string; named: boolean }[] {
    type Box = [number, number, number, number];
    const box = (p: { lat: number; lon: number }, w: number, under: boolean): Box => { const x = toX(p.lon, this.z), y = toY(p.lat, this.z) + (under ? 7 : -40); return [x - w / 2 - 2, y, x + w / 2 + 2, y + 33]; };
    const wide = (text: string) => 26 + text.length * 7.4;
    const taken: Box[] = groups.map(g => box(middle(g), g.length > 1 ? 74 : wide(g[0].label), false));
    return this.places.map(place => {
      const named = wide(place.name) + 22, ways: [number, boolean][] = [[named, false], [named, true], [44, false], [44, true]];
      const free = ways.find(([w, under]) => { const b = box(place, w, under); return !taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]); });
      if (!free) return { place, cls: 'under behind', named: false };            // no room: its picture, behind the others
      taken.push(box(place, ...free));
      return { place, cls: free[1] ? 'under' : '', named: free[0] === named };
    });
  }
  /** Closer, until they part; houses at the same address: one after the other. */
  private spreadOut(g: MapPoint[]) {
    if (this.moved) return;
    const before = this.z;
    if (before < MAX) this.fit(g, MAX);
    if (this.z <= before) { this.z = before; const now = g.findIndex(p => p.id === this.active); this.tell(g[(now + 1) % g.length].id); }
  }
  private tell(id: string) { this.dispatchEvent(new CustomEvent('pick', { detail: id })); }

  private zoom(by: number, at: [number, number] = [this.size[0] / 2, this.size[1] / 2]) {
    const z = Math.min(MAX, Math.max(MIN, this.z + by)), k = 2 ** (z - this.z);
    if (z === this.z) return;
    const dx = at[0] - this.size[0] / 2, dy = at[1] - this.size[1] / 2;
    this.x = (this.x + dx) * k - dx; this.y = (this.y + dy) * k - dy; this.z = z;
  }
  private spot(e: MouseEvent) {
    if (!this.placing || this.moved) return;
    const [x, y] = this.at(e), n = world(this.z), px = this.x - this.size[0] / 2 + x, py = this.y - this.size[1] / 2 + y;
    this.dispatchEvent(new CustomEvent('spot', { detail: { lat: Math.atan(Math.sinh(Math.PI * (1 - 2 * py / n))) * 180 / Math.PI, lon: ((px / n * 360) % 360 + 360) % 360 - 180 } }));
  }
  private at(e: MouseEvent): [number, number] { const r = this.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  private wheeled = 0;
  private wheel(e: WheelEvent) {
    e.preventDefault();
    this.wheeled += e.deltaY;
    if (Math.abs(this.wheeled) < 60) return;
    this.zoom(this.wheeled < 0 ? 1 : -1, this.at(e)); this.wheeled = 0;
  }
  private gap() { const [a, b] = [...this.fingers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); }
  private down(e: PointerEvent) {
    this.fingers.set(e.pointerId, this.at(e)); this.moved = false;
    if (this.fingers.size === 2) this.spread = this.gap();
  }
  private move(e: PointerEvent) {
    const old = this.fingers.get(e.pointerId);
    if (!old) return;
    const now = this.at(e);
    if (!this.moved && this.fingers.size === 1 && Math.hypot(now[0] - old[0], now[1] - old[1]) < 4) return;
    if (!this.moved) { this.moved = true; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); }
    this.fingers.set(e.pointerId, now);
    if (this.fingers.size === 1) { this.x -= now[0] - old[0]; this.y -= now[1] - old[1]; return; }
    const k = this.gap() / this.spread;
    if (k > 1.6 || k < 0.62) { const [a, b] = [...this.fingers.values()]; this.zoom(k > 1 ? 1 : -1, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]); this.spread = this.gap(); }
  }
  private up(e: PointerEvent) { this.fingers.delete(e.pointerId); if (!this.fingers.size) setTimeout(() => (this.moved = false)); }  // after the click that ends a drag
  private key(e: KeyboardEvent) {
    const step: Record<string, [number, number]> = { ArrowLeft: [-80, 0], ArrowRight: [80, 0], ArrowUp: [0, -80], ArrowDown: [0, 80] };
    if (step[e.key]) { this.x += step[e.key][0]; this.y += step[e.key][1]; } else if (e.key === '+') this.zoom(1); else if (e.key === '-') this.zoom(-1); else return;
    e.preventDefault();
  }

  render() {
    const [w, h] = this.size, left = this.x - w / 2, top = this.y - h / 2, n = 2 ** this.z;
    const tiles = [];
    if (w && this.fitted) for (let i = Math.floor(left / TILE); i * TILE < left + w; i++) for (let j = Math.max(0, Math.floor(top / TILE)); j < n && j * TILE < top + h; j++) tiles.push([i, j]);
    const house = this.points.length === 1 ? this.points[0] : this.points.find(p => p.id === this.active);
    const groups = this.fitted ? this.groups() : [];
    const put = (p: { lat: number; lon: number }) => `left:${Math.round(toX(p.lon, this.z) - left)}px;top:${Math.round(toY(p.lat, this.z) - top)}px`;
    return html`<div class="all" tabindex="0" role="group" aria-label=${tr('Map')} @wheel=${this.wheel} @pointerdown=${this.down} @pointermove=${this.move} @pointerup=${this.up} @pointercancel=${this.up}
        @keydown=${this.key} @click=${this.spot} @dblclick=${(e: any) => this.zoom(1, this.at(e))}>
        <div class="tiles">${tiles.map(([i, j]) => html`<img src="${TILES}/${this.z}/${((i % n) + n) % n}/${j}.png" alt="" draggable="false" referrerpolicy="origin"
          style="left:${Math.round(i * TILE - left)}px;top:${Math.round(j * TILE - top)}px">`)}</div>
        ${this.fitted ? html`${this.labels(groups).map(({ place: p, cls, named }) => html`<a class="m p ${cls}" style=${put(p)} href=${placeOnMaps(p)} target="_blank" rel="noopener" draggable="false" title=${named ? tr('Open in Google Maps') : p.name} aria-label=${tr('{0}: open in Google Maps', p.name)}
            @click=${(e: Event) => { if (this.moved) e.preventDefault(); }}>${p.icon}${named ? ` ${p.name}` : ''}</a>`)}
          ${groups.map(g => g.length === 1 ? html`<button class="m h ${g[0].fav ? 'fav' : ''}" style=${put(g[0])} title=${g[0].title ?? nothing} aria-pressed=${g[0].id === this.active} @click=${() => { if (!this.moved) this.tell(g[0].id); }}>${g[0].fav ? html`<hxk-icon name="heart" size="13"></hxk-icon> ` : nothing}${g[0].label}</button>`
            : html`<button class="m h many" style=${put(middle(g))} aria-pressed=${g.some(p => p.id === this.active)} @click=${() => this.spreadOut(g)}>${plural(g.length, 'house', 'houses')}</button>`)}` : nothing}</div>
      <div class="zoom"><button aria-label=${tr('Closer')} @click=${() => this.zoom(1)}>+</button><button aria-label=${tr('Farther')} @click=${() => this.zoom(-1)}>−</button></div>
      ${house && !this.placing ? html`<a class="go" href="${MAPS}${house.lat},${house.lon}" target="_blank" rel="noopener"><hxk-icon name="external" size="16"></hxk-icon>${this.points.length > 1 ? tr('Open {0} in Google Maps', house.label) : tr('Open in Google Maps')}</a>` : nothing}
      <a class="by" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>`;
  }
}
