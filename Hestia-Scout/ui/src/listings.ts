/**
 * <scout-listings> — the house hunt (docs/work/2026-12-22-pages-redesign §3.7): the houses as pictures or on the map,
 * two modes of the same page; the ones that look like what the owner wants first, the others kept apart in the side
 * bar. The sentence says what they look for: a touch on a coloured word changes it.
 */
import { HestiaElement, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { Listing, Overview, Pin, Roads, TONE, money, noWays, num, past, photo, siteLink, visitDay, wayTime, where } from './shared';
import { houseSide, isSet, overview, spoken } from './wish';

const PAGE = 60, ON_MAP = 200;
const SORTS: [string, string][] = [['best', tr('The right ones first')], ['new', tr('Most recent')], ['price_asc', tr('Price ↑')], ['price_desc', tr('Price ↓')], ['ppm2', tr('lower €/m²')], ['surface', tr('Largest')]];

/** Mark/unmark a listing with optimistic update + Undo. Shared by the list and the detail page. */
export async function setFlag(el: HestiaElement, l: Listing, flag: Listing['flag'], done: (l: Listing) => void) {
  const before = l.flag, next = l.flag === flag ? '' : flag;
  const send = (value: string) => el.host.api<Listing>('PATCH', `/api/ui/listings/${l.id}`, { body: { flag: value } });
  done({ ...l, flag: next });
  const r = await send(next);
  if (!r.ok) {
    done(l);
    el.host.toast(r.status === 0 ? tr('You are offline: try again when the network is back') : tr('I couldn\'t save'), 'danger');
    return;
  }
  done({ ...l, ...r.data });
  const text = next === 'favorite' ? tr('Added to favourites') : next === 'discarded' ? tr('House hidden') : tr('Mark removed');
  el.host.toast(text, 'success', { label: tr('Undo'), run: async () => { const u = await send(before); if (u.ok) done({ ...l, ...u.data }); } });
}

export class ScoutListings extends HestiaElement {
  static properties = { ...HestiaElement.properties, pinning: { state: true }, placing: { state: true }, spot: { state: true }, items: { state: true }, total: { state: true }, o: { state: true }, q: { state: true }, sort: { state: true }, map: { state: true },
    loading: { state: true }, error: { state: true }, picked: { state: true }, over: { state: true }, ways: { state: true }, wishing: { state: true }, cycling: { state: true } };
  declare items: Listing[]; declare total: number; declare o: Overview | null; declare q: string; declare sort: string; declare map: boolean;
  declare loading: boolean; declare error: string; declare picked: string; declare over: string; declare wishing: boolean; declare cycling: boolean;
  declare pinning: boolean; declare placing: boolean; declare spot: { lat: number; lon: number } | null;
  /** The ways of the houses touched so far on the map. */
  declare ways: Record<string, Roads>;
  private timer = 0;
  private turn = 0;

  static styles = [...HestiaElement.styles, talkStyles, css`
    .seg { display: flex; flex: none; padding: 3px; border-radius: 13px; background: var(--surface-2); } .seg button { border: 0; background: none; font: inherit; font-size: 14px; color: var(--text-2); height: 34px; padding: 0 15px; border-radius: 10px; cursor: pointer; }
    .seg [aria-pressed=true] { background: var(--surface); color: var(--text); font-weight: 600; box-shadow: var(--shadow-1); } button:focus-visible, .lc:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 1px; }
    .want { font-size: 16px; line-height: 2; } .want button { border: 0; font: inherit; font-weight: 600; color: var(--accent); background: var(--accent-soft); border-radius: 9px; padding: 2px 9px; line-height: 1.45; cursor: pointer; margin-right: 5px; } .want button:hover { box-shadow: 0 0 0 1.5px var(--accent); }
    .bar { display: flex; gap: 8px; align-items: center; } .bar input { flex: 0 1 300px; min-width: 0; height: 38px; border-radius: 13px; } .bar select { height: 38px; border-radius: 13px; } .bar .away { margin-left: auto; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 268px), 1fr)); gap: 16px; }
    .lc { padding: 11px; border-radius: var(--radius-xl); cursor: pointer; min-width: 0; } .lc:hover { border-color: var(--border-strong); } .lc.discarded, .lc.sold { opacity: .72; }
    .ph { width: 100%; aspect-ratio: 8 / 5; object-fit: cover; display: block; border-radius: calc(var(--radius-xl) - 8px); background: var(--surface-2); }
    .tx { padding: 11px 9px 5px; } .top { display: flex; align-items: center; gap: 7px; } .price { flex: 1; font-size: 21px; font-weight: 700; letter-spacing: -.01em; }
    .rb { width: 36px; height: 36px; display: grid; place-items: center; border: 0; border-radius: 50%; background: var(--surface-2); color: var(--text-2); cursor: pointer; } .rb:hover { color: var(--accent); } .rb[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); }
    .ft { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: auto; padding-top: 7px; } .lc:not(.row1), .lc:not(.row1) .tx { display: flex; flex-direction: column; } .lc:not(.row1) .tx { flex: 1; } .hide { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; padding: 0 11px; margin-right: -4px; border: 1px solid var(--border-strong); border-radius: 99px; background: none; color: var(--text-2); font: 500 13px/1 var(--font-sans); cursor: pointer; } .hide:hover { background: var(--surface-2); color: var(--text); }
    .tt { font-weight: 600; margin-top: 5px; } .fa { color: var(--text-3); font-size: 13.5px; margin-top: 3px; } .no { font-size: 13.5px; margin-top: 7px; }
    .split { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 16px; --tall: max(440px, calc(100dvh - 380px)); } scout-map, .list { height: var(--tall); } .list { overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; padding: 1px 6px 1px 1px; }
    .rows { display: grid; gap: 11px; } .row1 { display: grid; grid-template-columns: 124px minmax(0, 1fr) auto; gap: 13px; align-items: center; padding: 10px; } .row1 .ph { aspect-ratio: 4 / 3; border-radius: 13px; } .row1 .price { font-size: 17px; } .row1 .tt { margin-top: 2px; font-weight: 500; font-size: 14px; } .row1 .no { margin-top: 4px; }
    .row1 .bt { align-self: start; padding: 4px 4px 0 0; } .out { min-width: 0; font-size: 13.5px; font-weight: 600; color: var(--accent); }
    .row1[data-on=true] { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); } .ar { grid-column: 1 / -1; display: grid; gap: 10px; justify-items: start; padding: 2px 4px 4px; } .bits { display: flex; flex-wrap: wrap; gap: 6px; } .bits > span { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 99px; background: var(--surface-2); font-size: 13.5px; } .bits b { white-space: nowrap; } .lost { color: var(--text-3); font-size: 13.5px; margin: 10px 4px 0; } .more { align-self: center; }
    @media (max-width: 1000px) { .split { grid-template-columns: minmax(0, 1fr); gap: 12px; } scout-map { height: 46dvh; } .list { height: auto; overflow: visible; padding: 0; } .row1[data-on=true] { order: -1; } }
    @media (max-width: 480px) { .seg button { flex: 1; } .want { line-height: 1.95; } .row1 { grid-template-columns: 104px minmax(0, 1fr) auto; } .bar input { flex: 1; } }
  `];

  constructor() {
    super();
    this.items = []; this.total = 0; this.o = null; this.q = ''; this.sort = 'best'; this.map = false; this.loading = true; this.error = ''; this.picked = ''; this.over = ''; this.ways = {}; this.wishing = false; this.cycling = false;
    this.pinning = false; this.placing = false; this.spot = null;
  }
  private get flag() { return this.ctx?.query?.flag ?? ''; }

  connectedCallback() {
    this.map = this.host.config.get('map', false); this.sort = this.ctx.query?.sort ?? this.host.config.get('sort', 'best'); this.q = this.ctx.query?.city ?? '';
    super.connectedCallback();
    if (this.ctx.query?.wish) this.wishing = true;
    if (this.ctx.query?.pins) { this.map = true; this.pinning = true; }
    for (const e of ['refresh', 'online', 'visible'] as const) this.onHost(e, () => void this.load());
  }
  willUpdate(ch: Map<string, unknown>) {
    if (!ch.has('ctx')) return;
    const old = ch.get('ctx') as this['ctx'] | undefined;
    if (!old || old.query?.flag !== this.ctx.query?.flag || old.query?.city !== this.ctx.query?.city) { if (old) { this.q = this.ctx.query?.city ?? ''; this.items = []; } void this.load(); }
    if (old && this.ctx.query?.wish && !old.query?.wish) this.wishing = true;
  }

  async load(more = false) {
    const turn = ++this.turn;
    this.loading = true;
    const query: Record<string, string | number> = { sort: this.sort, offset: more ? this.items.length : 0, limit: this.map ? ON_MAP : PAGE };
    if (this.flag) query.flag = this.flag;
    if (this.q.trim()) query.q = this.q.trim();
    const [r, o] = await Promise.all([this.host.api<{ total: number; items: Listing[] }>('GET', '/api/ui/listings', { query }), overview(this)]);
    if (turn !== this.turn) return;
    this.loading = false;
    if (o) this.setOverview(o);
    if (!r.ok) { this.error = r.status === 0 ? 'offline' : 'error'; return; }
    this.error = ''; this.total = r.data.total;
    this.items = more ? [...this.items, ...r.data.items] : r.data.items;
  }
  private setOverview(o: Overview) { this.o = { ...this.o, ...o }; houseSide(this.host, this.o, this.flag || 'todo', () => (this.wishing = true)); }
  private setMap(on: boolean) { this.map = on; void this.host.config.set('map', on); if (on && this.items.length < Math.min(this.total, ON_MAP)) void this.load(); }
  private search(q: string) { this.q = q; clearTimeout(this.timer); this.timer = window.setTimeout(() => void this.load(), 300); }

  private replace(l: Listing) {
    const here = this.flag === 'favorite' || this.flag === 'discarded' ? l.flag === this.flag : l.flag !== 'discarded';
    const had = this.items.some(i => i.id === l.id);
    if (here && !had) { void this.load(); return; }                       // «Undo» after it left the list
    this.items = here ? this.items.map(i => i.id === l.id ? l : i) : this.items.filter(i => i.id !== l.id);
    if (!here && had) this.total--;
    void overview(this).then(o => o && this.setOverview(o));
  }
  private async cycle() {
    this.cycling = true;
    const r = await this.host.api<{ status: string }>('POST', '/api/ui/cycle');
    this.cycling = false;
    if (!r.ok) { this.host.toast(r.error || tr('Error'), 'danger'); return; }
    void this.renderRoot.querySelector<any>('hxk-job')?.again();
  }

  // ── words ───────────────────────────────────────────────────────────
  private heading(): string {
    const o = this.o!, n = (k: number) => plural(k, 'house', 'houses');
    if (this.flag === 'favorite') return o.favorite ? tr('You like {0}.', n(o.favorite)) : tr('No favourite house yet.');
    if (this.flag === 'visit') {
      const ahead = this.items.filter(l => l.visit_at && !past(l.visit_at)).length;
      return ahead ? tr('You go and see {0}.', n(ahead)) : o.visit ? tr('No visit ahead.') : tr('No visit arranged yet.');
    }
    if (this.flag === 'discarded') return o.discarded ? tr('You hid {0}.', n(o.discarded)) : tr('You hid none.');
    if (this.flag === 'outside') return o.outside ? tr('I kept {0} apart.', n(o.outside)) : tr('I kept none apart.');
    if (this.flag === 'to_complete') return o.to_complete ? tr('{0} to complete.', n(o.to_complete)) : tr('Every house is complete.');
    if (!o.todo) return tr('No house to evaluate now.');
    return o.just_right ? tr('{0} to evaluate, {1}.', n(o.todo), plural(o.just_right, 'is just what you look for', 'are just what you look for')) : tr('{0} to evaluate.', n(o.todo));
  }
  private under(): string {
    const o = this.o!;
    if (this.flag === 'favorite') return tr('The heart on a house brings it here.');
    if (this.flag === 'visit') return tr('Open a house and say when you go: it goes in your calendar too.');
    if (this.flag === 'discarded') return o.keep_days ? tr('You can put them back. {0} days after you hid them I delete them.', o.keep_days) : tr('I never show them again, unless you put them back.');
    if (this.flag === 'outside') return tr('Something important is not as you want it: the reason is on each one.');
    if (this.flag === 'to_complete') return tr('The email said only a little of them. On the computer with my extension, a touch opens the listing and I read it while you look at it.');
    if (!o.today) return isSet(o.wish) ? tr("When one like this comes out, I'll tell you.") : tr('They come from the alert emails of the property sites.');
    const seen = plural(o.today, 'house arrived today', 'houses arrived today');
    return o.today > o.today_kept ? tr('{0}, I set {1} aside for you.', seen, o.today - o.today_kept) : `${seen}.`;
  }
  private want() {
    const w = this.o!.wish;
    if (!isSet(w)) return html`<div class="want">${tr('Tell me what you look for:')} <button @click=${() => (this.wishing = true)}>${tr('where, how much, how large')}</button></div>`;
    return html`<div class="want">${tr('You look for a house')} ${spoken(w).map(x => html`<button aria-haspopup="dialog" @click=${() => (this.wishing = true)}>${x}</button>`)}</div>`;
  }

  // ── houses ──────────────────────────────────────────────────────────
  /** Among the houses to complete a touch opens the listing itself: that is all the owner has to do. */
  private open(l: Listing) { if (this.flag === 'to_complete') window.open(l.url, '_blank', 'noopener'); else this.host.navigate('houses/' + l.id); }
  private note(l: Listing) {
    if (l.status === 'sold') return html`<div class="no" style="color:var(--danger)">${tr('It has been sold')}</div>`;
    if (l.visit_at) return html`<div class="no" style="color:var(--accent)">${tr('Visit: {0}', visitDay(l.visit_at))}</div>`;
    return l.note ? html`<div class="no" style="color:${TONE[l.note.tone] ?? 'inherit'}">${l.note.text}</div>` : nothing;
  }
  private mark(e: Event, l: Listing, f: Listing['flag']) { e.stopPropagation(); void setFlag(this, l, f, x => this.replace(x)); }
  private heart(l: Listing) {
    const on = l.flag === 'favorite';
    return html`<button class="rb" aria-pressed=${on} title=${on ? tr('alt::Remove from favorites') : tr('I like it')} aria-label=${tr('I like it')} @click=${(e: Event) => this.mark(e, l, 'favorite')}><hxk-icon name="heart" size="17"></hxk-icon></button>`;
  }
  /** Last line of a house: its listing on the site, and out of the way with a word that says so. */
  private foot(l: Listing) {
    const hidden = l.flag === 'discarded';
    return html`<div class="ft"><a class="out truncate" href=${l.url} target="_blank" rel="noopener" @click=${(e: Event) => e.stopPropagation()}>${siteLink(l)}</a>
      <button class="hide" @click=${(e: Event) => this.mark(e, l, 'discarded')}><hxk-icon name=${hidden ? 'undo' : 'eye-off'} size="15"></hxk-icon>${hidden ? tr('house::Put it back') : tr('Hide')}</button></div>`;
  }
  private keys(l: Listing, run = () => this.open(l)) { return (e: KeyboardEvent) => { if (e.key === 'Enter' && e.target === e.currentTarget) run(); }; }
  private card(l: Listing) {
    return html`<article class="card lc ${l.flag} ${l.status}" tabindex="0" aria-label=${l.title} @click=${() => this.open(l)} @keydown=${this.keys(l)}>${photo(l.image)}
      <div class="tx"><div class="top"><span class="price">${l.price ? money(l.price) : tr('Price on request')}</span>${this.heart(l)}</div>
        <div class="tt truncate" title=${l.title}>${l.title}</div><div class="fa truncate">${where(l)}</div>${this.note(l)}${this.foot(l)}</div></article>`;
  }
  private line(l: Listing) {
    return html`<article class="card lc row1 ${l.flag} ${l.status}" id="h-${l.id}" data-on=${l.id === this.picked} tabindex="0" aria-label=${l.title} aria-current=${l.id === this.picked} @click=${() => this.touch(l)} @keydown=${this.keys(l, () => this.touch(l))}
        @pointerenter=${(e: PointerEvent) => { if (e.pointerType === 'mouse') this.over = l.id; }} @pointerleave=${() => (this.over = '')}>${photo(l.image)}
      <div><div class="price">${l.price ? money(l.price) : tr('Price on request')}</div><div class="tt truncate">${l.title}</div><div class="fa truncate">${where(l)}</div>${this.note(l)}${this.foot(l)}</div><div class="bt">${this.heart(l)}</div>${l.id === this.picked ? this.around(l) : nothing}</article>`;
  }
  /** A house touched on the map or in the list beside it: its pins and the nearest places come out. */
  private async pick(id: string) {
    this.picked = id;
    const small = matchMedia('(max-width: 1000px)').matches;                 // there the house comes first, right under the map
    const show = async () => { await this.updateComplete; if (this.picked === id) this.renderRoot.querySelector(small ? 'scout-map' : `#h-${id}`)?.scrollIntoView({ block: small ? 'start' : 'nearest', behavior: 'smooth' }); };
    await show();
    if (this.ways[id]?.complete) return;
    const r = await this.host.api<Roads>('GET', `/api/ui/listings/${encodeURIComponent(id)}/roads`);
    this.ways = { ...this.ways, [id]: r.ok ? r.data : { state: 'error' } };
    if (!small) await show();                                                // the row has grown with what is around
  }
  /** On the map the first touch shows what is around, the second opens the house. */
  private touch(l: Listing) { if (this.picked === l.id || this.flag === 'to_complete') this.open(l); else void this.pick(l.id); }
  private around(l: Listing) {
    const r = this.ways[l.id], rows = [...(r?.places ?? []), ...(r?.services ?? [])].map(p => ({ ...p, way: wayTime(p) })).filter(p => p.way);
    return html`<div class="ar">${rows.length ? html`<div class="bits">${rows.map(p => html`<span><span aria-hidden="true">${p.icon}</span>${p.name} <b>${p.way}</b></span>`)}</div>` : html`<div class="fa">${noWays(r) || tr('I found nothing near it.')}</div>`}
      <hxk-button size="sm" variant="primary" @click=${(e: Event) => { e.stopPropagation(); this.open(l); }}>${tr('Open the house')}</hxk-button></div>`;
  }
  private near: { of: string; at: { lat: number; lon: number }[] } = { of: '', at: [] };
  /** The house picked and its nearest places: the same array until they change, so the map closes in once. */
  private closeIn() {
    const l = this.items.find(i => i.id === this.picked), found = (l && this.ways[l.id]?.services) || [], of = l && l.lat != null && found.length ? `${l.id}:${found.length}` : '';
    if (of !== this.near.of) this.near = { of, at: of ? [{ lat: l!.lat!, lon: l!.lon! }, ...found] : [] };
    return this.near.at;
  }
  private onMap() {
    const placed = this.items.filter(l => l.lat != null && l.lon != null), lost = this.items.length - placed.length;
    const short = (p: number | null) => p ? (p >= 1000 ? tr('{0}k', num(Math.round(p / 1000))) : num(p)) : '?';
    return html`<div class="bar pins">${this.placing ? html`<b>${tr('Touch the point on the map')}</b><hxk-button @click=${() => { this.placing = false; this.pinning = true; }}>${tr('Cancel')}</hxk-button>`
        : html`<hxk-button icon="map-pin" @click=${() => { this.spot = null; this.pinning = true; }}>${tr('My pins')}</hxk-button>${this.picked ? html`<hxk-button icon="home" @click=${() => (this.picked = '')}>${tr('See all the houses')}</hxk-button>` : nothing}`}</div>
      <div class="split">
      ${placed.length ? html`<scout-map ?dark=${this.ctx.theme === 'dark'} .points=${placed.map(l => ({ id: l.id, lat: l.lat!, lon: l.lon!, label: short(l.price), title: l.title, fav: l.flag === 'favorite' }))} .places=${[...(this.o?.places ?? []), ...(this.ways[this.picked]?.services ?? [])]} .near=${this.closeIn()} active=${this.over || this.picked} ?placing=${this.placing} @pick=${(e: CustomEvent) => void this.pick(e.detail)}
          @spot=${(e: CustomEvent) => { this.spot = e.detail; this.placing = false; this.pinning = true; }}></scout-map>` : html`<hxk-state kind="empty" text=${tr('I do not know where these houses are.')}></hxk-state>`}
      <div class="list"><div class="rows">${this.items.map(l => this.line(l))}</div>${lost && placed.length ? html`<div class="lost">${tr('{0} without a place on the map: the listing does not say the address.', plural(lost, 'house', 'houses'))}</div>` : nothing}</div></div>`;
  }
  private body() {
    if (this.items.length) return html`${this.map ? this.onMap() : html`<div class="grid">${this.items.map(l => this.card(l))}</div>`}
      ${this.items.length < this.total ? html`<hxk-button class="more" ?loading=${this.loading} @click=${() => this.load(true)}>${tr('Show more')}</hxk-button>` : nothing}`;
    if (this.loading) return html`<hxk-state kind="loading"></hxk-state>`;
    if (this.q) return html`<hxk-state kind="empty" text=${tr('No house with these words')}></hxk-state>`;
    const o = this.o!;
    if (this.flag) return nothing;
    return html`<hxk-empty icon="home">${o.outside ? tr('The ones that arrived are not what you look for: they are in the side bar.') : tr('Turn on the alerts by email on the property sites: the houses arrive here by themselves.')}
      <hxk-button slot="action" icon="refresh" ?loading=${this.cycling} @click=${() => this.cycle()}>${tr('Check emails')}</hxk-button></hxk-empty>`;
  }

  render() {
    if (this.error && !this.items.length) return html`<div class="page"><hxk-state kind=${this.error === 'offline' ? 'offline' : 'error'} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.o) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const many = this.total > 8 || !!this.q, hidden = this.flag === '' ? this.o.discarded : 0;
    return html`<div class="page">
      <hxk-hero kicker=${tr('House hunting')} heading=${this.heading()} sub=${this.under()}>
        <div class="seg" role="group" aria-label=${tr('How to see them')}><button aria-pressed=${!this.map} @click=${() => this.setMap(false)}>${tr('Grid')}</button><button aria-pressed=${this.map} @click=${() => this.setMap(true)}>${tr('Map')}</button></div></hxk-hero>
      ${this.flag === '' || this.flag === 'outside' ? this.want() : nothing}
      ${this.flag ? nothing : html`<hxk-job path="/api/ui/cycle" hint=${tr('New ones arrive by themselves, with the emails of the sites.')} @finished=${() => this.load()}>
        ${this.items.length ? html`<hxk-button size="sm" variant="ghost" icon="refresh" ?loading=${this.cycling} @click=${() => this.cycle()}>${tr('Check emails')}</hxk-button>` : nothing}</hxk-job>`}
      ${many || hidden ? html`<div class="bar">${many ? html`<input type="search" placeholder=${tr('Search by street, area, title…')} aria-label=${tr('Search')} .value=${this.q} @input=${(e: any) => this.search(e.target.value)}>
        <select aria-label=${tr('Sort')} @change=${(e: any) => { this.sort = e.target.value; void this.host.config.set('sort', this.sort); void this.load(); }}>${SORTS.map(([v, l]) => html`<option value=${v} ?selected=${v === this.sort}>${l}</option>`)}</select>` : nothing}
        ${hidden ? html`<hxk-button class="away" size="sm" variant="ghost" icon="eye-off" @click=${() => this.host.navigate('houses', { flag: 'discarded' })}>${tr('Hidden houses ({0})', hidden)}</hxk-button>` : nothing}</div>` : nothing}
      ${this.body()}
      <hxk-say about=${this.picked && this.map ? this.items.find(l => l.id === this.picked)?.title ?? '' : ''} placeholder=${tr('Show me only the ones with a garage…')} .hints=${{ page: 'houses', ...(this.flag ? { list: this.flag } : {}), ...(this.picked && this.map ? { house: this.items.find(l => l.id === this.picked)?.url ?? '' } : {}) }}></hxk-say>
      <scout-pins .host=${this.host} .pins=${this.o.places ?? []} .icons=${this.o.pin_icons ?? []} .open=${this.pinning} .spot=${this.spot} @close=${() => (this.pinning = false)}
        @touch-map=${() => { this.pinning = false; this.placing = true; }} @saved=${(e: CustomEvent<Pin[]>) => { this.o = { ...this.o!, places: e.detail }; }}></scout-pins>
      <scout-wish .host=${this.host} .wish=${this.o.wish} .open=${this.wishing} @close=${() => (this.wishing = false)}
        @saved=${(e: CustomEvent) => { this.wishing = false; this.setOverview(e.detail); window.setTimeout(() => void this.load(), 600); }}></scout-wish>
    </div>`;
  }
}
