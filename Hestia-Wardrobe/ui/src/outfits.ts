/**
 * <wardrobe-outfits>        — saved outfits as tiles: search, filters, «today» (check) in one tap, new outfit builder.
 * <wardrobe-outfit>         — one outfit: pieces by slot, «Worn» (today or another day), rating, tags, photos, history.
 * <wardrobe-outfit-builder> — pick pieces (tap = added in its usual slot), change slot, name it, save.
 */
import { HestiaElement, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, Meta, branded, named, open, seasonIcon, WardrobeElement, call, dayLabel, dots, img, localDay, norm, photo, relDays, vocabOptions, wardrobeStyles } from './util';
import { listed } from './lists';

/** 2×2 collage of the pieces when the outfit has no photo of its own. */
function collage(host: any, o: any, size: 'thumb' | 'medium' = 'thumb') {
  if (o.photos?.length) return img(host, o.photos[0], o.name, size);
  const ps = (o.pieces || []).filter((p: any) => p.photo).slice(0, 4);
  if (!ps.length) return html`<hxk-icon name="shirt" size="28"></hxk-icon>`;
  if (ps.length === 1) return img(host, ps[0].photo, o.name);
  return html`<div style="display:grid;grid-template-columns:1fr 1fr;width:100%;height:100%;gap:1px">${ps.map((p: any) =>
    html`<img loading="lazy" style="width:100%;height:100%;object-fit:cover;aspect-ratio:1" src=${photo(host, p.photo)} alt="">`)}</div>`;
}

/** «4/14°» of an outfit's weather range, '' when it has none. */
function range(w: any): string {
  const lo = w?.min_c, hi = w?.max_c;
  return lo != null && hi != null ? `${lo}/${hi}°` : hi != null ? tr('up to {0}°', hi) : lo != null ? tr('from {0}°', lo) : '';
}

export class WardrobeOutfitBuilder extends HestiaElement {
  static properties = { ...HestiaElement.properties, meta: { attribute: false }, value: { attribute: false }, name: {},
                        pieces: { state: true }, slots: { state: true }, q: { state: true }, slotTab: { state: true }, nm: { state: true } };
  declare meta: Meta | null; declare value: any[]; declare name: string;
  declare pieces: any[] | undefined; declare slots: Array<{ slot: string; piece_id: string }>; declare q: string; declare slotTab: string; declare nm: string;
  static styles = [...HestiaElement.styles, wardrobeStyles, css`
    :host { display: block; }
    .sel { display: flex; flex-direction: column; gap: 6px; }
    .srow { display: flex; align-items: center; gap: 8px; }
    .srow select.in { padding: 4px 6px; font-size: 12.5px; }
    .tiles { --tile: 110px; max-height: 420px; overflow: auto; padding: 2px; }
  `];
  constructor() { super(); this.value = []; this.name = ''; this.pieces = undefined; this.slots = []; this.q = ''; this.slotTab = ''; this.nm = ''; }
  connectedCallback() {
    super.connectedCallback();
    this.slots = [...(this.value || [])];
    this.nm = this.name || '';
    listed(this.host, 'pieces', { status: 'active,laundry,lent,stored', limit: 1000, sort: 'name' })
      .then(r => { this.pieces = r.ok ? r.data.items : []; });
  }
  private add(p: any) {
    if (this.slots.some(s => s.piece_id === p.id)) { this.slots = this.slots.filter(s => s.piece_id !== p.id); return; }
    const slot = p.kind === 'accessory' ? 'accessory' : p.kind === 'shoes' ? 'shoes' : p.slot || 'top';
    this.slots = [...this.slots, { slot, piece_id: p.id }];
  }
  private save() {
    if (!this.slots.length) { this.host.toast(tr('Choose at least one item'), 'warning'); return; }
    this.dispatchEvent(new CustomEvent('save', { detail: { slots: this.slots, name: this.nm.trim() }, bubbles: true, composed: true }));
  }
  render() {
    const m = this.meta;
    const byId = new Map((this.pieces || []).map(p => [p.id, p]));
    const order = Object.keys(m?.slots || {});
    const sel = [...this.slots].sort((a, b) => order.indexOf(a.slot) - order.indexOf(b.slot));
    let list = this.pieces || [];
    if (this.slotTab) list = list.filter(p => (p.kind === 'accessory' ? 'accessory' : p.kind === 'shoes' ? 'shoes' : p.slot) === this.slotTab);
    if (this.q) { const w = norm(this.q).split(/\s+/).filter(Boolean); list = list.filter(p => w.every(x => norm(`${named(p)} ${p.category_label} ${p.subcategory_label} ${(p.colors || []).map((c: any) => c.name).join(' ')}`).includes(x))); }
    return html`<div class="col" style="gap:12px">
      <input class="in" placeholder=${tr("Name (empty = from the items)")} .value=${this.nm} @input=${(e: any) => (this.nm = e.target.value)}>
      <div class="sel">${sel.length ? sel.map(s => { const p = byId.get(s.piece_id); return html`<div class="srow">
          <span class="thumb">${img(this.host, p?.photos?.[0], p?.name || '')}</span>
          <span class="grow truncate">${p ? branded(p) : '…'}</span>
          <select class="in" @change=${(e: any) => (this.slots = this.slots.map(x => x.piece_id === s.piece_id ? { ...x, slot: e.target.value } : x))}>
            ${Object.entries(m?.slots || {}).map(([k, v]) => html`<option value=${k} ?selected=${s.slot === k}>${v}</option>`)}</select>
          <hxk-button size="sm" variant="ghost" icon="x" @click=${() => (this.slots = this.slots.filter(x => x.piece_id !== s.piece_id))}></hxk-button></div>`; })
        : html`<div class="empty">${tr("Tap the items below: they go in the right place (top, bottom, shoes…).")}</div>`}</div>
      <div class="row wrap" style="gap:6px">
        <button class="chip soft" aria-pressed=${!this.slotTab} @click=${() => (this.slotTab = '')}>${tr("pl::All")}</button>
        ${Object.entries(m?.slots || {}).map(([k, v]) => html`<button class="chip soft" aria-pressed=${this.slotTab === k} @click=${() => (this.slotTab = this.slotTab === k ? '' : k)}>${v}</button>`)}
        <input class="in grow" style="min-width:140px" placeholder=${tr("Search…")} .value=${this.q} @input=${(e: any) => (this.q = e.target.value)}></div>
      ${this.pieces === undefined ? html`<hxk-state kind="loading"></hxk-state>` : html`<div class="tiles">${list.map(p => html`
        <div class="tile" data-sel=${this.slots.some(s => s.piece_id === p.id)} @click=${() => this.add(p)}>
          <div class="ph">${img(this.host, p.photos?.[0], p.name)}</div>
          ${this.slots.some(s => s.piece_id === p.id) ? html`<span class="check"><hxk-icon name="check" size="14"></hxk-icon></span>` : nothing}
          ${p.status !== 'active' ? html`<hxk-badge class="badge" tone="info">${p.status_label}</hxk-badge>` : nothing}
          <div class="tx">${branded(p)}</div></div>`)}
        ${list.length ? nothing : html`<div class="empty">${tr("No item here.")}</div>`}</div>`}
      <div class="row"><hxk-button variant="primary" icon="check" @click=${() => this.save()}>${tr("Save outfit")}</hxk-button>
        <hxk-button variant="ghost" @click=${() => this.dispatchEvent(new CustomEvent('cancel', { bubbles: true, composed: true }))}>${tr("Cancel")}</hxk-button></div>
    </div>`;
  }
}

async function markWorn(host: any, o: any, day = '', after?: () => void, pieces?: string[]) {
  const r = await call(host, 'POST', `/outfits/${o.id}/worn`, { ...(day ? { date: day } : {}), ...(pieces ? { piece_ids: pieces } : {}) });
  if (!r.ok) return;
  const w = r.data;
  if (w.already) { host.toast(tr("«{0}» is already recorded {1}", o.name, day ? tr('that day') : tr('today')), 'info'); return; }
  host.toast(w.label || tr('Marked'), 'success', { label: tr('Undo'), run: async () => { await call(host, 'DELETE', `/wears/${w.id}`); after?.(); } });
  after?.();
}

export class WardrobeOutfits extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, items: { state: true }, q: { state: true }, f: { state: true }, building: { state: true }, seed: { state: true } };
  declare items: any[] | undefined; declare q: string; declare f: Record<string, string>; declare building: boolean; declare seed: any[];
  private _t: any = null;
  static styles = [...WardrobeElement.styles, wardrobeStyles, css`
    .today { position: absolute; bottom: 52px; right: 6px; }
    .tiles { --tile: 178px; } .tile .ph { aspect-ratio: 3 / 4; }
  `];
  constructor() { super(); this.items = undefined; this.q = ''; this.f = { sort: 'favorites' }; this.building = false; this.seed = []; }
  connectedCallback() {
    const con = this.ctx?.query?.con;
    if (con) this.seed = [{ slot: '', piece_id: con }];      // the builder opens once the item says where it goes
    super.connectedCallback();
  }
  protected async load() {
    const query: Record<string, any> = { q: this.q, ...this.f, limit: 400 };
    if (!query.favorite) delete query.favorite;
    if (this.seed.length && !this.seed[0].slot) {
      const r = await this.host.api('GET', `${API}/pieces/${this.seed[0].piece_id}`);
      if (r.ok) this.seed = [{ slot: r.data.kind === 'shoes' ? 'shoes' : r.data.kind === 'accessory' ? 'accessory' : r.data.slot, piece_id: r.data.id }]; else this.seed = [];
      this.building = true;
    }
    const r = await listed(this.host, 'outfits', query);
    if (r.ok || !this.items) this.items = r.ok ? r.data.items : [];
  }
  private filter(k: string, v: string) { this.f = { ...this.f, [k]: this.f[k] === v ? '' : v }; this.load(); }
  private async create(e: CustomEvent) {
    const r = await call(this.host, 'POST', '/outfits', e.detail);
    if (r.ok) { this.building = false; this.seed = []; this.host.navigate('outfit/' + r.data.id); }
  }
  render() {
    const m = this.m, items = this.items, today = localDay();
    return html`<div class="page">
      <hxk-page-head heading=${tr("My outfits")} sub=${items?.length ?? ''} ask=${tr("My outfits")}>
        <hxk-button variant="ghost" icon="sparkle" @click=${() => this.host.navigate('what-to-wear')}>${tr("What should I wear")}</hxk-button>
        <hxk-button variant="primary" icon="plus" @click=${() => { this.building = !this.building; this.seed = []; }}>${tr("New outfit")}</hxk-button></hxk-page-head>
      ${this.building ? html`<div class="card"><wardrobe-outfit-builder .host=${this.host} .ctx=${this.ctx} .meta=${m} .value=${this.seed}
          @save=${this.create} @cancel=${() => { this.building = false; this.seed = []; }}></wardrobe-outfit-builder></div>` : nothing}
      <input class="in" placeholder=${tr("Search by name or item…")} .value=${this.q} @input=${(e: any) => { this.q = e.target.value; clearTimeout(this._t); this._t = setTimeout(() => this.load(), 220); }}>
      <div class="chips">
        <button class="chip soft" aria-pressed=${this.f.favorite === 'true'} @click=${() => this.filter('favorite', 'true')}><hxk-icon name="star" size=${14} tone="warning"></hxk-icon> ${tr("pl::Favourites")}</button>
        ${m ? Object.entries(m.seasons).map(([k, v]) => html`<button class="chip soft" title=${v} aria-pressed=${this.f.season === k} @click=${() => this.filter('season', k)}>${seasonIcon(k)}</button>`) : nothing}
        <select class="in" @change=${(e: any) => { this.f = { ...this.f, occasion: e.target.value }; this.load(); }}>
          <option value="">${tr("Any occasion")}</option>${vocabOptions(m, 'occasion').map(o => html`<option value=${o.key} ?selected=${this.f.occasion === o.key}>${o.label}</option>`)}</select>
        <select class="in" @change=${(e: any) => { this.f = { ...this.f, sort: e.target.value }; this.load(); }}>
          ${Object.entries({ favorites: tr('Favourites first'), recent: tr('Recently created'), least_recent: tr('Least recently worn'), worn: tr('Most worn'), rating: tr('Rating'), name: tr('Name') })
            .map(([k, v]) => html`<option value=${k} ?selected=${this.f.sort === k}>${v}</option>`)}</select>
      </div>
      ${items === undefined ? html`<hxk-state kind="loading"></hxk-state>` : !items.length ? html`<hxk-empty icon="shirt" heading=${tr("No outfit yet")} example=${tr("Put together an outfit for a dinner out")}>${tr("Create one from «New outfit», from «What should I wear» or by selecting items in the Wardrobe.")}</hxk-empty>` : html`
        <div class="tiles">${items.map(o => html`<a class="tile" href=${this.host.link('outfit/' + o.id)} @click=${open(this.host, 'outfit/' + o.id)}>
          <div class="ph">${collage(this.host, o, 'medium')}</div>
          ${o.favorite ? html`<span class="fav"><hxk-icon name="star" size=${13} tone="warning"></hxk-icon></span>` : nothing}
          ${!o.complete ? html`<hxk-badge class="badge" tone="warning">${tr("to review")}</hxk-badge>` : !o.available ? html`<hxk-badge class="badge" tone="info">${tr("not available")}</hxk-badge>` : nothing}
          <hxk-button class="today" size="sm" variant=${o.last_worn === today ? 'primary' : 'default'} icon="check" title=${tr("Worn today")}
            @click=${(e: Event) => { e.stopPropagation(); e.preventDefault(); markWorn(this.host, o, '', () => this.load()); }}>${o.last_worn === today ? tr('Today') : ''}</hxk-button>
          <div class="tx"><span class="nm">${o.name}</span><span class="small muted truncate">${plural(o.pieces.length, 'garment', 'garments')}${o.last_worn ? ' · ' + relDays(o.last_worn) : ''}</span></div>
        </a>`)}</div>`}
    </div>`;
  }
}

export class WardrobeOutfit extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, o: { state: true }, editing: { state: true }, day: { state: true }, busy: { state: true },
                        swap: { state: true }, or: { state: true }, all: { state: true } };
  /** `swap`: what is worn today in the place of an item; `or`: the item whose alternatives are being chosen (`*` = still to say which). */
  declare swap: Record<string, string>; declare or: string; declare all: any[] | undefined;
  declare o: any; declare editing: boolean; declare day: string; declare busy: string;
  static styles = [...WardrobeElement.styles, wardrobeStyles, talkStyles, css`
    .split { display: grid; grid-template-columns: minmax(0, .86fr) minmax(0, 1fr); gap: 16px; align-items: start; }
    .big { padding: 10px; border-radius: var(--radius-xl); display: flex; flex-direction: column; gap: 8px; }
    .big > .ph { aspect-ratio: 3 / 4; border-radius: calc(var(--radius-xl) - 8px); overflow: hidden; background: var(--surface-2); display: grid; place-items: center; color: var(--text-3); }
    .big > .ph > img { width: 100%; height: 100%; object-fit: cover; }
    h2 { font-size: 16px; margin-bottom: 11px; }
    .looks { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; font-size: 13px; color: var(--text-2); }
    .bars { display: flex; align-items: flex-end; height: 26px; margin-bottom: 4px; }
    .bars button { padding: 0 2px 0 0; border: 0; background: none; height: 26px; display: flex; align-items: flex-end; cursor: pointer; }
    .bars i { width: 7px; height: calc(6px + var(--n) * 3px); border-radius: 3px; background: var(--surface-3); } .bars [aria-pressed=true] i { background: var(--accent); }
    .deg { display: block; font-size: 19px; line-height: 26px; margin-bottom: 4px; color: var(--text); white-space: nowrap; }
    .need { display: grid; grid-template-columns: repeat(auto-fill, minmax(88px, 1fr)); gap: 10px; margin-bottom: 15px; }
    .need > div { min-width: 0; } .need .need1 { display: block; }
    .ors { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; margin-top: 6px; font-size: 12px; color: var(--text-3); }
    .ors button { width: var(--tap, 38px); height: var(--tap, 38px); padding: 0; border: 2px solid transparent; border-radius: 11px; overflow: hidden; background: var(--surface-2); color: var(--text-2); cursor: pointer; display: grid; place-items: center; }
    .ors button[aria-pressed=true] { border-color: var(--accent); }
    .need .ph { display: grid; place-items: center; aspect-ratio: 1; border-radius: 15px; overflow: hidden; background: var(--surface-2); color: var(--text-3); }
    .need img { width: 100%; height: 100%; object-fit: cover; } .need1:hover .ph { box-shadow: 0 0 0 2px var(--accent); }
    .need .br, .need .nm { display: block; font-size: 13px; line-height: 1.25; margin-top: 7px; overflow-wrap: anywhere; } .need .br { font-weight: 700; } .need .br + .nm { margin-top: 1px; } small { color: var(--text-3); font-size: 12px; }
    .near { display: flex; align-items: center; gap: 13px; padding: 9px 14px 9px 9px; font: inherit; color: inherit; text-align: left; cursor: pointer; } .near:hover { border-color: var(--border-strong); }
    .near .thumb { width: 58px; height: 74px; border-radius: 13px; } .near b, .near small { display: block; } .near b { font-size: 14.5px; font-weight: 600; }
    summary { cursor: pointer; font-weight: 600; } .more { display: flex; flex-direction: column; gap: 14px; padding-top: 14px; }
    .more > * { display: flex; flex-direction: column; gap: 5px; font-size: 13px; color: var(--text-3); } .more > .row { flex-direction: row; } .more .in { color: var(--text); }
    @media (max-width: 640px) { .split { grid-template-columns: minmax(0, 1fr); gap: 12px; } .looks { gap: 6px; font-size: 12px; } }
    .stars button { background: none; border: none; line-height: 0; cursor: pointer; color: var(--border-strong); padding: 0 2px; }
    .stars button[aria-pressed=true] { color: var(--warning); }
    .photos { display: flex; gap: 8px; flex-wrap: wrap; } .photos .ph { width: 120px; height: 150px; border-radius: var(--radius-md); overflow: hidden; position: relative; background: var(--surface-2); }
    .photos img { width: 100%; height: 100%; object-fit: cover; }
    .photos button.x { position: absolute; top: 4px; right: 4px; border: none; border-radius: 50%; width: 22px; height: 22px; background: var(--overlay); color: #fff; cursor: pointer; }
  `];
  constructor() { super(); this.o = undefined; this.editing = false; this.day = ''; this.busy = ''; this.swap = {}; this.or = ''; this.all = undefined; }
  protected async load() {
    const id = this.ctx?.params?.id;
    if (!id) return;
    const r = await this.host.api('GET', `${API}/outfits/${id}`);
    this.o = r.ok ? r.data : r.status === 404 ? null : this.o ?? null;
  }
  private async patch(changes: any, msg = '') {
    const r = await call(this.host, 'PATCH', `/outfits/${this.o.id}`, changes);
    if (r.ok) { this.o = r.data; if (msg) this.host.toast(msg, 'success'); }
    return r.ok;
  }
  private toggle(k: string, v: string) {
    const cur: string[] = this.o[k] || [];
    this.patch({ [k]: cur.includes(v) ? cur.filter(x => x !== v) : [...cur, v] });
  }
  private async addPhoto() {
    const files = await this.host.upload({ accept: 'image/*', maxSide: 2000 });
    if (!files.length) return;
    this.busy = 'photo';
    const r = await call(this.host, 'POST', `/outfits/${this.o.id}/photos`, { photo: files[0] });
    this.busy = '';
    if (r.ok) this.o = { ...this.o, ...r.data.item };
  }
  private async removePhoto(id: string) {
    const r = await call(this.host, 'DELETE', `/outfits/${this.o.id}/photos/${id}`);
    if (r.ok) this.o = { ...this.o, ...r.data.item };
  }
  /** What is on today: the items, each with the one chosen in its place. */
  private get worn(): string[] | undefined {
    return Object.values(this.swap).some(Boolean) ? this.o.pieces.map((p: any) => this.swap[p.id] || p.id) : undefined;
  }
  private async openOr(id: string) {
    this.or = this.or === id ? '' : id;
    if (this.or && !this.all) { const r = await listed(this.host, 'pieces', { status: 'active,laundry,lent,stored', limit: 1000, sort: 'name' }); this.all = r.ok ? r.data.items : []; }
  }
  private async setOr(place: string, piece: any, remove: boolean) {
    const r = await call(this.host, 'POST', `/outfits/${this.o.id}/alternatives`, { for: place, piece_id: piece.id, remove });
    if (r.ok) { this.o = r.data; if (this.swap[place] === piece.id) this.swap = {}; }
  }
  private need(p: any) {
    const on = p.alternatives?.find((a: any) => a.id === this.swap[p.id]) || p;
    const state = !on.available ? this.m?.statuses[on.status] || on.status : on.to_wash ? tr('To wash') : p.slot_label;
    return html`<div><a class="need1" href=${this.host.link('items/' + on.id)} @click=${open(this.host, 'items/' + on.id)}><span class="ph">${img(this.host, on.photo, '')}</span>${branded(on)}<small>${state}</small></a>
      <div class="ors">${p.alternatives?.length ? html`${[p, ...p.alternatives].map((a: any) => html`<button aria-pressed=${a.id === on.id} title=${named(a)} aria-label=${tr('Wear {0}', named(a))}
          @click=${() => (this.swap = { ...this.swap, [p.id]: a.id === p.id ? '' : a.id })}>${img(this.host, a.photo, '')}</button>`)}` : nothing}
        ${this.or ? html`<button title=${tr('What else goes here')} aria-label=${tr('What else goes here')} aria-pressed=${this.or === p.id} @click=${() => this.openOr(p.id)}><hxk-icon name="plus" size="15"></hxk-icon></button>` : nothing}</div></div>`;
  }
  private orList() {
    const p = this.o.pieces.find((x: any) => x.id === this.or);
    if (this.or === '*') return html`<span class="small muted">${tr('Press + under an item and choose what can take its place.')}</span>`;
    if (!p) return nothing;
    const mine = new Set(this.o.pieces.map((x: any) => x.id)), chosen = new Set((p.alternatives || []).map((a: any) => a.id));
    const like = this.all?.find(x => x.id === p.id);
    const list = (this.all || []).filter(x => !mine.has(x.id) && (like ? (x.kind === like.kind && (x.kind === 'accessory' ? x.subcategory === like.subcategory : x.slot === like.slot)) : true))
      .sort((a, b) => Number(chosen.has(b.id)) - Number(chosen.has(a.id)) || Number(b.subcategory === like?.subcategory) - Number(a.subcategory === like?.subcategory));
    return html`<div class="col" style="gap:8px"><div class="between"><b>${tr('Instead of {0}', named(p))}</b><hxk-button size="sm" variant="primary" icon="check" @click=${() => (this.or = '')}>${tr('Done')}</hxk-button></div>
      ${this.all === undefined ? html`<hxk-state kind="loading"></hxk-state>` : html`<div class="tiles" style="--tile:110px;max-height:380px;overflow:auto;padding:2px">${list.map(x => html`
        <button class="tile" style="padding:0;font:inherit;text-align:left" aria-pressed=${chosen.has(x.id)} data-sel=${chosen.has(x.id)} @click=${() => this.setOr(p.id, x, chosen.has(x.id))}><div class="ph">${img(this.host, x.photos?.[0], '')}</div>
          ${chosen.has(x.id) ? html`<span class="check"><hxk-icon name="check" size="14"></hxk-icon></span>` : nothing}<div class="tx">${branded(x)}</div></button>`)}
        ${list.length ? nothing : html`<div class="empty">${tr("No item here.")}</div>`}</div>`}</div>`;
  }
  private async drop(hard: boolean) {
    const ok = await this.host.confirm(hard ? tr('Delete outfit') : tr('Archive outfit'), hard ? tr("alt::«{0}» is deleted (the items stay).", this.o.name) : tr("«{0}» leaves the list but stays in the history.", this.o.name),
      { label: hard ? tr('Delete') : tr('f::Archive'), danger: hard });
    if (!ok) return;
    const r = await call(this.host, 'DELETE', `/outfits/${this.o.id}`, undefined, hard ? { hard: true } : undefined);
    if (r.ok) this.host.navigate('outfit');
  }
  render() {
    const o = this.o, m = this.m;
    if (o === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (o === null) return html`<div class="page"><hxk-state kind="empty" text=${tr("Outfit not found.")}></hxk-state></div>`;
    const wornToday = o.last_worn === localDay(), w = o.weather || {}, look = o.look || {};
    const worn = o.wear_count ? `${plural(o.wear_count, 'time worn', 'times worn')} · ${tr('last {0}', relDays(o.last_worn))}` : '';
    return html`<div class="page">
      <hxk-hero kicker=${[tr('Wardrobe'), ...(o.seasons?.length < 4 ? o.seasons.map((k: string) => m?.seasons[k]) : [])].join(' · ')} heading=${o.name}
        sub=${!o.complete ? tr("Some items are no longer there or were given away: edit the items of the outfit.") : worn}>
        <button class="chip" aria-pressed=${!!o.favorite} title=${tr("Favourite (appears in Home)")} aria-label=${tr("Favourite (appears in Home)")} @click=${() => this.patch({ favorite: !o.favorite }, o.favorite ? '' : tr('In the favourites: you find it in Home'))}><hxk-icon name="star" size=${15}></hxk-icon></button>
        <hxk-button icon="chevron-left" @click=${() => history.length > 1 ? history.back() : this.host.navigate('outfit')}>${tr('Back')}</hxk-button></hxk-hero>
      <div class="split">
        <div class="card big"><div class="ph">${collage(this.host, o, 'medium')}</div>
          ${(o.photos?.length ?? 0) > 1 ? html`<div class="photos">${o.photos.slice(1).map((id: string) => html`<div class="ph"><img src=${photo(this.host, id, 'medium')} alt="">
            <button class="x" title=${tr("Remove")} aria-label=${tr("Remove")} @click=${() => this.removePhoto(id)}>×</button></div>`)}</div>` : nothing}
          <div class="row wrap"><hxk-button size="sm" variant="ghost" icon="camera" ?loading=${this.busy === 'photo'} @click=${() => this.addPhoto()}>${o.photos?.length ? tr("Add a photo") : tr("Add the photo of the whole outfit")}</hxk-button>
            ${o.photos?.length === 1 ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.removePhoto(o.photos[0])}>${tr("Remove the photo")}</hxk-button>` : nothing}</div></div>
        <div class="col" style="gap:14px">
          <div class="card looks">${Object.entries(m?.look ?? {}).map(([k, v]) => html`<div><span class="bars" role="group" aria-label=${v}>${[1, 2, 3, 4, 5].map(n => html`
              <button data-dense aria-pressed=${(look[k] || 0) >= n} aria-label=${`${v} ${n}/5`} style="--n:${n}" @click=${() => this.patch({ look: { ...look, [k]: look[k] === n ? null : n } })}><i></i></button>`)}</span>${v}</div>`)}
            <div><b class="deg">${range(w) || '–'}</b>${w.rain_ok === true ? tr('Fine with the rain') : w.rain_ok === false ? tr('Not with the rain') : tr('Temperature')}</div></div>
          ${this.editing ? html`<div class="card"><wardrobe-outfit-builder .host=${this.host} .ctx=${this.ctx} .meta=${m} .value=${o.slots} name=${o.name}
              @save=${async (e: CustomEvent) => { if (await this.patch(e.detail, tr('Saved'))) this.editing = false; }} @cancel=${() => (this.editing = false)}></wardrobe-outfit-builder></div>` : html`
            <div class="card"><h2>${tr('What you need')}</h2>
              <div class="need">${o.pieces.map((p: any) => this.need(p))}</div>${this.orList()}
              <div class="row wrap"><hxk-button variant=${wornToday ? 'default' : 'primary'} icon="check" @click=${() => markWorn(this.host, o, '', () => this.load(), this.worn)}>${wornToday ? tr('Worn today') : tr("I'll wear this")}</hxk-button>
                <hxk-button @click=${() => (this.editing = true)}>${tr('Change an item')}</hxk-button>
                <hxk-button variant="ghost" icon="plus" @click=${() => (this.or ? (this.or = '') : void this.openOr('*'))}>${tr('Add an alternative')}</hxk-button></div></div>`}
          <div class="card"><h2>${tr('When to wear it')}</h2><div class="chips">${vocabOptions(m, 'occasion').map(v => html`<button class="chip" aria-pressed=${(o.occasions || []).includes(v.key)} @click=${() => this.toggle('occasions', v.key)}>${v.label}</button>`)}</div></div>
          ${(o.near || []).map((n: any) => html`<button class="card near" @click=${() => this.host.navigate('outfit/' + n.id)}>
            <span class="thumb">${n.cover ? html`<img src=${photo(this.host, n.cover)} alt="">` : html`<hxk-icon name="shirt"></hxk-icon>`}</span>
            <span class="grow"><b>${n.name}</b><small>${n.changes.length ? tr('almost the same, with {0}', n.changes.join(', ')) : tr('the same items, one less')}</small></span><hxk-icon name="chevron-right" size="17"></hxk-icon></button>`)}
        </div>
      </div>
      <details class="card"><summary>${tr('Everything else about this outfit')}</summary>
        <div class="more">
          <label>${tr('Name')}<input class="in" .value=${o.name} @change=${(e: any) => e.target.value.trim() && this.patch({ name: e.target.value.trim() })}></label>
          <div>${tr('Temperature')}<span class="row"><input class="in num" type="number" aria-label=${tr('from {0}°', '')} .value=${String(w.min_c ?? '')} @change=${(e: any) => this.patch({ weather: { ...w, min_c: e.target.value } })}>
            / <input class="in num" type="number" aria-label=${tr('up to {0}°', '')} .value=${String(w.max_c ?? '')} @change=${(e: any) => this.patch({ weather: { ...w, max_c: e.target.value } })}> °C
            <button class="chip soft" aria-pressed=${w.rain_ok === true} @click=${() => this.patch({ weather: { ...w, rain_ok: w.rain_ok !== true } })}><hxk-icon name="umbrella" size=${14}></hxk-icon> ${tr('Rain')}</button></span></div>
          <div>${tr("Rating")}<span class="stars">${[1, 2, 3, 4, 5].map(n => html`<button aria-pressed=${(o.rating || 0) >= n} title=${`${n}/5`} aria-label=${`${n}/5`} @click=${() => this.patch({ rating: o.rating === n ? null : n })}><hxk-icon name="star" size=${20}></hxk-icon></button>`)}</span></div>
          <div>${tr("Seasons")}<span class="chips">${Object.entries(m?.seasons || {}).map(([k, v]) => html`<button class="chip soft" aria-pressed=${(o.seasons || []).includes(k)} @click=${() => this.toggle('seasons', k)}>${seasonIcon(k)} ${v}</button>`)}</span></div>
          <div>${tr("Style")}<span class="chips">${vocabOptions(m, 'style').map(v => html`<button class="chip soft" aria-pressed=${(o.styles || []).includes(v.key)} @click=${() => this.toggle('styles', v.key)}>${v.label}</button>`)}</span></div>
          <label>${tr('Notes')}<textarea class="in" rows="2" placeholder=${tr("Notes (e.g. with the brown belt)")} .value=${o.notes || ''} @change=${(e: any) => this.patch({ notes: e.target.value })}></textarea></label>
          <div>${tr('Worn another day')}<span class="row wrap"><input class="in" type="date" aria-label=${tr('Day')} max=${localDay()} .value=${this.day} @change=${(e: any) => (this.day = e.target.value)}>
            ${this.day ? html`<hxk-button size="sm" @click=${() => { markWorn(this.host, o, this.day, () => this.load()); this.day = ''; }}>${tr("Mark")} ${dayLabel(this.day)}</hxk-button>` : nothing}
            ${(o.wears || []).map((x: any) => html`<span class="pill">${dayLabel(x.date)} <button class="link" title=${tr("Remove")} aria-label=${tr("Remove")} @click=${async () => { await call(this.host, 'DELETE', `/wears/${x.id}`); this.load(); }}>×</button></span>`)}</span></div>
          <div class="row"><span class="grow"></span>
            ${o.status === 'archived' ? html`<hxk-button size="sm" @click=${() => this.patch({ status: 'active' }, tr('Restored'))}>${tr("f::Restore")}</hxk-button>`
              : html`<hxk-button size="sm" variant="ghost" @click=${() => this.drop(false)}>${tr("f::Archive")}</hxk-button>`}
            <hxk-button size="sm" variant="danger" icon="trash" @click=${() => this.drop(true)}>${tr("Delete")}</hxk-button></div>
        </div></details>
      <hxk-say about=${o.name} placeholder=${tr('What if I change the shoes…')} .hints=${{ outfit_id: o.id, outfit: o.name }}></hxk-say>
    </div>`;
  }
}

export { collage, markWorn, range };
