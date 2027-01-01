/**
 * <wardrobe-pieces>      — every piece as photo tiles: search, filters, quick add, multi-select (laundry, outfit, archive).
 * <wardrobe-accessories> — the same page limited to accessories.
 * <wardrobe-piece>       — one piece: photos, details, status in one tap, outfits, «Worn», edit, archive/delete.
 */
import { css, html, nothing, plural, tr } from '@hestia/webui-sdk';
import { API, STATUS_TONE, branded, seasonIcon, WardrobeElement, call, washed, washing, dayLabel, dots, img, label, money, named, open, photo, relDays, vocabOptions, wardrobeStyles } from './util';
import { fabric } from './form';
import { listed } from './lists';

const SORTS: Record<string, string> = { recent: tr('Recently added'), name: tr('Brand'), least_worn: tr('Least used'), last_worn: tr('Recently used'), worn: tr('Most used') };
/** What is to wash, and what is being washed. */
const WASH = 'to_wash,laundry';
const QUICK_STATUS = ['active', 'laundry', 'lent', 'to_repair', 'stored', 'to_donate'];

export class WardrobePieces extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, items: { state: true }, total: { state: true }, q: { state: true }, f: { state: true },
                        adding: { state: true }, links: { state: true }, sel: { state: true }, selecting: { state: true } };
  declare items: any[] | undefined; declare total: number; declare q: string; declare f: Record<string, string>;
  declare adding: boolean; declare sel: string[]; declare selecting: boolean; declare links: any;
  protected fixedKind = '';
  private _t: any = null;
  private asked = false;
  static styles = [...WardrobeElement.styles, wardrobeStyles, css`
    .filters { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .filters select.in { padding: 5px 8px; }
  `];
  constructor() { super(); this.items = undefined; this.total = 0; this.q = ''; this.f = { sort: 'recent' }; this.adding = false; this.sel = []; this.selecting = false; this.links = null; }

  connectedCallback() {
    if (this.ctx?.query?.new !== undefined) this.adding = true;
    if (this.ctx?.query?.status) this.f = { ...this.f, status: this.ctx.query.status };
    super.connectedCallback();
  }

  protected async load() {
    const query: Record<string, any> = { q: this.q, limit: 600, ...this.f };
    if (this.fixedKind) query.kind = this.fixedKind;
    else if (!query.kind) query.kind = 'garment,shoes';
    if (query.favorite === '') delete query.favorite;
    const r = await listed(this.host, 'pieces', query);
    if (r.ok || !this.items) { this.items = r.ok ? r.data.items : []; this.total = this.items!.length && r.ok ? r.data.total : 0; }
    const l = await this.host.api('GET', `${API}/links`, { optional: true });
    if (l.ok) this.links = l.data;
  }
  private async readLinks() {
    const r = await call(this.host, 'POST', '/links/read', {});
    if (!r.ok) return;
    this.asked = true;
    this.links = { ...this.links, running: true };
    await this.updateComplete;
    void this.renderRoot.querySelector<any>('hxk-job')?.again();
  }
  private filter(k: string, v: string) { this.f = { ...this.f, [k]: this.f[k] === v ? '' : v }; this.load(); }
  private search(v: string) { this.q = v; clearTimeout(this._t); this._t = setTimeout(() => this.load(), 220); }

  private async onSave(e: CustomEvent) {
    const { data, photo: up, again } = e.detail;
    if (this.fixedKind && !data.kind) data.kind = this.fixedKind;
    const r = await call(this.host, 'POST', '/pieces', { ...data, ...(up ? { photo: up } : {}) });
    if (!r.ok) return;
    this.host.toast(tr('«{0}» added', named(r.data)), 'success', { label: tr('Open'), run: () => this.host.navigate('items/' + r.data.id) });
    if (again) (this.renderRoot.querySelector('wardrobe-piece-form') as any)?.reset();
    else this.adding = false;
    this.load();
  }

  private toggleSel(id: string) { this.sel = this.sel.includes(id) ? this.sel.filter(x => x !== id) : [...this.sel, id]; }
  private async bulk(changes: any, text: string) {
    const r = await call(this.host, 'POST', '/pieces/bulk', { ids: this.sel, changes });
    if (r.ok) { this.host.toast(`${r.data.updated} ${text}`, 'success'); this.sel = []; this.selecting = false; this.load(); }
  }
  private async outfitFromSel() {
    const r = await call(this.host, 'POST', '/outfits', { piece_ids: this.sel });
    if (r.ok) { this.sel = []; this.selecting = false; this.host.navigate('outfit/' + r.data.id); }
  }

  private async allWashed(all: any[]) {
    await washed(this.host, all.map(p => p.id), () => { this.sel = []; this.selecting = false; this.load(); });
  }

  protected heading() { return tr('All items'); }

  render() {
    const m = this.m;
    const items = this.items;
    const kindCats = vocabOptions(m, 'category').filter(c => !c.parent && (this.fixedKind ? c.kind === this.fixedKind : c.kind !== 'accessory'));
    const colors = vocabOptions(m, 'color');
    return html`<div class="page">
      <hxk-page-head heading=${this.heading()} sub=${items ? this.total : ''} ask=${this.heading()}>
        ${this.fixedKind ? nothing : html`<hxk-button variant="ghost" icon="settings" @click=${() => this.host.navigate('vocabularies')}>${tr("Categories and colours")}</hxk-button>`}
        <hxk-button variant=${this.selecting ? 'primary' : 'ghost'} icon="check" @click=${() => { this.selecting = !this.selecting; this.sel = []; }}>${this.selecting ? tr('End') : tr('Select')}</hxk-button>
        <hxk-button variant="primary" icon="plus" @click=${() => (this.adding = !this.adding)}>${tr("Add")}</hxk-button></hxk-page-head>
      ${this.adding ? html`<div class="card"><wardrobe-piece-form .host=${this.host} .ctx=${this.ctx} .meta=${m} kind=${this.fixedKind || 'garment'}
          @save=${this.onSave} @cancel=${() => (this.adding = false)}></wardrobe-piece-form></div>` : nothing}
      ${this.links?.waiting && !this.links.running ? html`<div class="row wrap small">${plural(this.links.waiting, 'shop page to read', 'shop pages to read')}
        <hxk-button size="sm" icon="link" @click=${() => this.readLinks()}>${tr("Read the shop pages")}</hxk-button></div>` : nothing}
      ${this.links?.waiting || this.links?.running || this.asked ? html`<hxk-job path="${API}/links" @finished=${() => this.load()}></hxk-job>` : nothing}
      <input class="in" placeholder=${tr("Search: «light blue shirt», «linen», «Uniqlo»…")} .value=${this.q} @input=${(e: any) => this.search(e.target.value)}>
      <div class="filters">
        ${this.fixedKind ? nothing : html`<button class="chip soft" aria-pressed=${!this.f.kind} @click=${() => { this.f = { ...this.f, kind: '' }; this.load(); }}>${tr("Everything")}</button>
          <button class="chip soft" aria-pressed=${this.f.kind === 'garment'} @click=${() => this.filter('kind', 'garment')}>${tr("Items")}</button>
          <button class="chip soft" aria-pressed=${this.f.kind === 'shoes'} @click=${() => this.filter('kind', 'shoes')}>${tr("Shoes")}</button>
          <button class="chip soft" aria-pressed=${this.f.status === WASH} @click=${() => this.filter('status', WASH)}><hxk-icon name="refresh" size=${14} tone="info"></hxk-icon>${tr("To wash")}</button>`}
        <button class="chip soft" aria-pressed=${this.f.favorite === 'true'} title=${tr("pl::Favourites")} @click=${() => this.filter('favorite', 'true')}><hxk-icon name="star" size=${14} tone="warning"></hxk-icon></button>
        ${m ? Object.entries(m.seasons).map(([k, v]) => html`<button class="chip soft" title=${v} aria-pressed=${this.f.season === k} @click=${() => this.filter('season', k)}>${seasonIcon(k)}</button>`) : nothing}
        <select class="in" @change=${(e: any) => { this.f = { ...this.f, category: e.target.value }; this.load(); }}>
          <option value="">${tr("Any category")}</option>${kindCats.map(c => html`<option value=${c.key} ?selected=${this.f.category === c.key}>${c.label}</option>`)}</select>
        <select class="in" @change=${(e: any) => { this.f = { ...this.f, color: e.target.value }; this.load(); }}>
          <option value="">${tr("Any colour")}</option>${colors.map(c => html`<option value=${c.key} ?selected=${this.f.color === c.key}>${c.label}</option>`)}</select>
        <select class="in" @change=${(e: any) => { this.f = { ...this.f, status: e.target.value }; this.load(); }}>
          <option value="">${tr("In the wardrobe and more")}</option>${m ? Object.entries(m.statuses).map(([k, v]) => html`<option value=${k} ?selected=${this.f.status === k}>${v}</option>`) : nothing}</select>
        <select class="in" @change=${(e: any) => { this.f = { ...this.f, sort: e.target.value }; this.load(); }}>
          ${Object.entries(SORTS).map(([k, v]) => html`<option value=${k} ?selected=${this.f.sort === k}>${v}</option>`)}</select>
      </div>
      ${items === undefined ? html`<hxk-state kind="loading"></hxk-state>` : !items.length ? (this.q || Object.values(this.f).some(v => v && v !== 'recent') ? html`<hxk-state kind="empty" text=${tr('No item with these filters.')}></hxk-state>` : html`<hxk-empty icon="shirt" heading=${tr("Still empty")} example=${tr("I bought a blue linen shirt")}>${tr("«Add» and take a photo, it takes a few seconds.")}</hxk-empty>`) : html`
        ${this.f.status === WASH ? html`<div class="row"><hxk-button size="sm" variant="primary" icon="check" @click=${() => this.allWashed(items)}>${tr("All washed")}</hxk-button></div>` : nothing}
        <div class="tiles">${items.map(p => html`<a class="tile" data-sel=${this.sel.includes(p.id)} href=${this.host.link('items/' + p.id)}
            @click=${(e: MouseEvent) => { if (this.selecting) { e.preventDefault(); this.toggleSel(p.id); } else open(this.host, 'items/' + p.id)(e); }}>
          <div class="ph">${img(this.host, p.photos?.[0], named(p))}</div>
          ${p.status !== 'active' ? html`<hxk-badge class="badge" tone=${STATUS_TONE[p.status] || 'neutral'}>${p.status_label}</hxk-badge>` : p.wash?.state === 'to_wash' ? html`<hxk-badge class="badge" tone="info">${tr("To wash")}</hxk-badge>` : nothing}
          ${this.selecting && this.sel.includes(p.id) ? html`<span class="check"><hxk-icon name="check" size="14"></hxk-icon></span>` : p.favorite ? html`<span class="fav"><hxk-icon name="star" size=${13} tone="warning"></hxk-icon></span>` : nothing}
          <div class="tx">${branded(p)}
            <span class="small muted row" style="gap:6px">${dots(p.colors, 10)}<span class="truncate">${p.subcategory_label || p.category_label}</span></span></div>
        </a>`)}</div>`}
      ${this.selecting && this.sel.length ? html`<div class="bar"><b>${this.sel.length}</b> ${tr("selected")}<span class="grow"></span>
        <hxk-button size="sm" icon="refresh" @click=${() => this.bulk({ status: 'laundry' }, tr('in the laundry'))}>${tr("In the laundry")}</hxk-button>
        <hxk-button size="sm" icon="check" @click=${() => this.allWashed(items!.filter(p => this.sel.includes(p.id)))}>${tr("Washed")}</hxk-button>
        <hxk-button size="sm" icon="home" @click=${() => this.bulk({ status: 'active' }, tr('back in the wardrobe'))}>${tr("In the wardrobe")}</hxk-button>
        ${this.fixedKind ? nothing : html`<hxk-button size="sm" variant="primary" icon="plus" @click=${() => this.outfitFromSel()}>${tr("Create outfit")}</hxk-button>`}
        <select class="in" aria-label=${tr('Move to a category')} @change=${(e: any) => { const c = e.target.value; e.target.value = ''; if (c) void this.bulk({ category: c }, tr('moved to «{0}»', label(m, 'category', c))); }}>
          <option value="">${tr('Move to a category')}</option>${vocabOptions(m, 'category').map(c => html`<option value=${c.key}>${c.label}</option>`)}</select>
        <hxk-button size="sm" variant="ghost" @click=${() => this.bulk({ status: 'to_donate' }, tr('to donate'))}>${tr("To donate")}</hxk-button>
      </div>` : nothing}
    </div>`;
  }
}

export class WardrobeAccessories extends WardrobePieces {
  protected fixedKind = 'accessory';
  protected heading() { return tr('Accessories'); }
}

export class WardrobePiece extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, p: { state: true }, editing: { state: true }, cover: { state: true }, busy: { state: true } };
  declare p: any; declare editing: boolean; declare cover: string; declare busy: string;
  static styles = [...WardrobeElement.styles, wardrobeStyles, css`
    .layout { display: grid; grid-template-columns: minmax(240px, 380px) 1fr; gap: 18px; align-items: start; }
    .gallery { display: flex; flex-direction: column; gap: 8px; }
    .main { aspect-ratio: 1; border-radius: var(--radius-lg); background: var(--surface-2); overflow: hidden; display: grid; place-items: center; color: var(--text-3); }
    .main img { width: 100%; height: 100%; object-fit: contain; }
    .thumbs { display: flex; gap: 6px; flex-wrap: wrap; }
    .thumbs button { width: 56px; height: 56px; border-radius: var(--radius-sm); overflow: hidden; border: 2px solid transparent; padding: 0; cursor: pointer; background: var(--surface-2); }
    .thumbs button[aria-pressed=true] { border-color: var(--accent); }
    .thumbs img { width: 100%; height: 100%; object-fit: cover; }
    h1 { font-size: 26px; } h1 small { display: block; font-size: 17px; font-weight: 450; color: var(--text-2); letter-spacing: 0; }
    .dirty { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 10px 14px; }
    dl { display: grid; grid-template-columns: max-content 1fr; gap: 6px 14px; margin: 0; font-size: 13.5px; }
    dt { color: var(--text-3); } dd { margin: 0; }
    @media (max-width: 860px) { .layout { grid-template-columns: 1fr; } }
  `];
  constructor() { super(); this.p = undefined; this.editing = false; this.cover = ''; this.busy = ''; }

  protected async load() {
    const id = this.ctx?.params?.id;
    if (!id) return;
    const r = await this.host.api('GET', `${API}/pieces/${id}`);
    this.p = r.ok ? r.data : r.status === 404 ? null : this.p ?? null;
    if (this.p) this.host.here?.(named(this.p), { piece_id: this.p.id, piece: named(this.p) });
    if (this.p && !this.p.photos?.includes(this.cover)) this.cover = this.p.photos?.[0] || '';
  }
  private async patch(changes: any, msg = '') {
    const r = await call(this.host, 'PATCH', `/pieces/${this.p.id}`, changes);
    if (r.ok) { this.p = r.data; if (msg) this.host.toast(msg, 'success'); }
    return r.ok;
  }
  private async addPhoto() {
    const files = await this.host.upload({ accept: 'image/*', multiple: true, maxSide: 2000 });
    for (const f of files) {
      this.busy = 'photo';
      const r = await call(this.host, 'POST', `/pieces/${this.p.id}/photos`, { photo: f });
      if (r.ok) this.p = r.data.item;
    }
    this.busy = '';
    if (this.p) this.cover = this.p.photos?.[0] || '';
  }
  private async removePhoto(id: string) {
    if (!(await this.host.confirm(tr('Remove photo'), tr('The photo is deleted.'), { label: tr('Delete'), danger: true }))) return;
    const r = await call(this.host, 'DELETE', `/pieces/${this.p.id}/photos/${id}`);
    if (r.ok) { this.p = r.data.item; this.cover = this.p.photos?.[0] || ''; }
  }
  private async setCover(id: string) {
    const r = await call(this.host, 'POST', `/pieces/${this.p.id}/photos/${id}/cover`);
    if (r.ok) { this.p = r.data; this.cover = id; this.host.toast(tr('Main photo changed'), 'success'); }
  }
  private async worn() {
    const r = await call(this.host, 'POST', '/wears', { piece_ids: [this.p.id] });
    if (r.ok) {
      const w = r.data;
      this.host.toast(w.already ? tr('Already marked today') : tr('Marked worn today'), 'success', w.already ? undefined : { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `/wears/${w.id}`); this.load(); } });
      this.load();
    }
  }
  private other(x: any) { return html`<a class="link" href=${this.host.link('items/' + x.id)} @click=${open(this.host, 'items/' + x.id)}>${named(x)}</a> `; }
  /** Its shop page: fills only what is missing. */
  private async readLink() {
    this.busy = 'link';
    const r = await call(this.host, 'POST', `/pieces/${this.p.id}/read-link`, {});
    this.busy = '';
    if (r.ok) { this.p = r.data.item; this.cover ||= this.p.photos?.[0] || ''; this.host.toast(r.data.message, 'success'); }
  }
  /** The outfits of the same model in another colour: this one goes there too, in its place. */
  private async join(o: any, twin: any) {
    const r = await call(this.host, 'POST', `/outfits/${o.id}/alternatives`, { for: twin.id, piece_id: this.p.id });
    if (r.ok) { this.host.toast(tr('Now it is in «{0}» too', o.name), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'POST', `/outfits/${o.id}/alternatives`, { for: twin.id, piece_id: this.p.id, remove: true }); this.load(); } }); this.load(); }
  }
  private outfitTile(o: any, extra: any = nothing) {
    return html`<a class="tile" href=${this.host.link('outfit/' + o.id)} @click=${open(this.host, 'outfit/' + o.id)}><div class="ph" style="aspect-ratio:3/4">${img(this.host, o.photo, o.name, 'medium')}</div>
      ${o.favorite ? html`<span class="fav"><hxk-icon name="star" size=${13} tone="warning"></hxk-icon></span>` : nothing}<div class="tx"><span class="nm">${o.name}</span>${extra}</div></a>`;
  }
  private async onSave(e: CustomEvent) {
    if (await this.patch(e.detail.data, tr('Saved'))) this.editing = false;
  }
  private async drop(hard: boolean) {
    const ok = await this.host.confirm(hard ? tr('Delete permanently') : tr('f::Archive'), hard
      ? tr("«{0}» and its photos are deleted forever. Outfits that use it will need a review.", named(this.p))
      : tr("«{0}» leaves the wardrobe but stays in the history. You can restore it.", named(this.p)), { label: hard ? tr('Delete') : tr('f::Archive'), danger: hard });
    if (!ok) return;
    const r = await call(this.host, 'DELETE', `/pieces/${this.p.id}`, undefined, hard ? { hard: true } : undefined);
    if (r.ok) { this.host.toast(hard ? tr('Deleted') : tr('Archived'), 'success'); this.host.navigate(this.p.kind === 'accessory' ? 'accessories' : 'pieces'); }
  }

  updated() { if (this.p?.name) this.host.here?.(this.p.name, { piece: this.p.name }); }
  render() {
    const p = this.p, m = this.m;
    if (p === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (p === null) return html`<div class="page"><hxk-state kind="empty" text=${tr("Item not found.")}></hxk-state></div>`;
    const back = p.kind === 'accessory' ? 'accessories' : 'pieces';
    const cur = m?.currency || 'EUR';
    const info: Array<[string, any]> = [
      [tr('Brand'), p.brand], [tr('Model'), p.model], [tr('Category'), p.subcategory_label || p.category_label], [tr('Size'), p.size],
      [tr('Colours'), p.colors?.length ? html`${dots(p.colors)} ${p.colors.map((c: any) => c.name).join(', ')}` : ''],
      [tr('Pattern'), p.pattern && p.pattern !== 'plain' ? label(m, 'pattern', p.pattern) : ''],
      [tr('Materials'), fabric(p.materials)],
      [tr('Measurements'), (p.measures || []).map((x: any) => `${x.name} ${x.cm} cm`).join(' · ')],
      [tr('Fit'), p.fit ? label(m, 'fit', p.fit) : ''],
      [tr('Seasons'), (p.seasons || []).length === 4 ? tr('f::all') : html`${(p.seasons || []).map((s: string) => html`${seasonIcon(s, 13)} ${m?.seasons[s] || s} `)}`],
      [tr('Style'), (p.styles || []).map((s: string) => label(m, 'style', s)).join(', ')],
      [tr('Occasions'), (p.occasions || []).map((s: string) => label(m, 'occasion', s)).join(', ')],
      [tr('Warmth · formality'), `${p.warmth}/5 · ${p.formality}/5`],
      [tr('Where it is'), p.location ? label(m, 'location', p.location) : ''], [tr('Condition'), m?.conditions?.[p.condition] || ''],
      [tr('Purchase'), [p.purchase?.price != null ? money(p.purchase.price, p.purchase.currency || cur) : '', p.purchase?.date ? dayLabel(p.purchase.date) : '', p.purchase?.store, p.purchase?.gift ? tr('gift') : ''].filter(Boolean).join(' · ')],
      [tr('Care'), [p.care?.wash_c ? `${p.care.wash_c}°` : '', p.care?.notes].filter(Boolean).join(' · ')],
      [tr('To wash after'), p.wash?.limit ? plural(p.wash.limit, 'time worn', 'times worn') : tr('not asked')],
      [tr('Shop page'), p.purchase?.link ? html`<a class="link" href=${p.purchase.link} target="_blank" rel="noopener noreferrer">${p.purchase.store || new URL(p.purchase.link).hostname.replace(/^www\./, '')} ›</a>` : ''],
      [tr('Price in the shop'), (p.prices || []).slice(-4).map((x: any) => `${money(x.price, x.currency || cur)} (${dayLabel(x.date)})`).join(' → ')],
      [tr('Sent back'), p.purchase?.returned_at ? dayLabel(p.purchase.returned_at) : ''],
      [tr('It takes the place of'), p.replaces_piece ? this.other(p.replaces_piece) : ''],
      [tr('Replaced by'), p.replaced_by?.length ? p.replaced_by.map((x: any) => this.other(x)) : ''],
      [tr('Notes'), p.notes],
    ];
    return html`<div class="page">
      <div class="head"><hxk-button variant="ghost" size="sm" @click=${() => this.host.navigate(back)}>‹ ${back === 'pieces' ? tr('Wardrobe') : tr('Accessories')}</hxk-button></div>
      <div class="layout">
        <div class="gallery">
          <div class="main">${this.cover ? html`<img src=${photo(this.host, this.cover, 'medium')} alt=${named(p)}>` : html`<hxk-icon name="shirt" size="64"></hxk-icon>`}</div>
          <div class="thumbs">${(p.photos || []).map((id: string) => html`<button aria-pressed=${id === this.cover} @click=${() => (this.cover = id)}><img src=${photo(this.host, id)} alt=""></button>`)}
            <hxk-button size="sm" icon="camera" ?loading=${this.busy === 'photo'} @click=${() => this.addPhoto()}>${p.photos?.length ? tr('Another photo') : tr('Add photo')}</hxk-button></div>
          ${this.cover && p.photos?.length > 1 ? html`<div class="row small">${this.cover !== p.photos[0] ? html`<button class="link" @click=${() => this.setCover(this.cover)}>${tr("Use as main")}</button>` : html`<span class="muted">${tr("Main photo")}</span>`}
            <span class="grow"></span><button class="link" @click=${() => this.removePhoto(this.cover)}>${tr("Remove")}</button></div>`
          : this.cover ? html`<div class="row small"><span class="grow"></span><button class="link" @click=${() => this.removePhoto(this.cover)}>${tr("Remove photo")}</button></div>` : nothing}
        </div>
        <div class="col" style="gap:14px">
          <div class="between"><div><h1>${p.brand ? html`${p.brand}<small>${branded({ name: named(p).slice(p.brand.length).trim() || p.name })}</small>` : p.name}</h1><div class="small muted">${p.subcategory_label || p.category_label}</div></div>
            <button class="chip" title=${tr("Favourite")} aria-pressed=${!!p.favorite} @click=${() => this.patch({ favorite: !p.favorite })}><hxk-icon name="star" size=${14}></hxk-icon></button></div>
          <div class="chips">${QUICK_STATUS.map(s => html`<button class="chip soft" aria-pressed=${p.status === s} @click=${() => p.status !== s && this.patch({ status: s }, m?.statuses[s])}>${m?.statuses[s] || s}</button>`)}
            ${QUICK_STATUS.includes(p.status) ? nothing : html`<hxk-badge tone="neutral">${p.status_label}</hxk-badge>`}</div>
          ${washing(p) || p.status === 'laundry' ? html`<div class="card dirty"><hxk-icon name="refresh" size="17" tone="info"></hxk-icon><span class="grow">${washing(p) || tr('In the laundry')}</span>
            <hxk-button size="sm" variant=${p.wash?.state === 'worn' ? 'default' : 'primary'} icon="check" @click=${() => washed(this.host, [p.id], () => this.load())}>${tr("Washed")}</hxk-button></div>` : nothing}
          <hxk-stat .items=${[
            { label: tr('Marked worn'), value: p.wear_count || 0, unit: p.wear_count === 1 ? tr('alt::time') : tr('times'), hint: p.last_worn ? relDays(p.last_worn) : tr('optional') },
            ...(p.cost_per_wear ? [{ label: tr('Cost per use'), value: money(p.cost_per_wear, cur) }] : []),
            { label: tr('Outfit'), value: p.outfits?.length || 0 },
          ]}></hxk-stat>
          <div class="row wrap">
            <hxk-button icon="check" @click=${() => this.worn()}>${tr("Worn today")}</hxk-button>
            ${p.kind !== 'accessory' ? html`<hxk-button icon="plus" @click=${() => this.host.navigate('outfit', { con: p.id })}>${tr("Create an outfit with this")}</hxk-button>` : nothing}
            <hxk-button icon="sparkle" variant="ghost" @click=${() => this.host.assistant({ label: named(p), hints: { piece_id: p.id }, prompt: tr("What do I pair «{0}» with?", named(p)), suggestions: [tr('What do I pair it with?'), tr('How do I wash it?'), tr('Is it worth keeping?')] })}>${tr("Ask")}</hxk-button>
          </div>
          ${this.editing ? html`<div class="card"><wardrobe-piece-form .host=${this.host} .ctx=${this.ctx} .meta=${m} .value=${p} editing kind=${p.kind}
              @save=${this.onSave} @cancel=${() => (this.editing = false)}></wardrobe-piece-form></div>` : html`
            <div class="card col"><div class="between"><h3>${tr("Details")}</h3><span class="grow"></span>
                ${p.purchase?.link ? html`<hxk-button size="sm" variant="ghost" icon="link" ?loading=${this.busy === 'link'} title=${tr("Opens the page of the shop and fills only what is missing")} @click=${() => this.readLink()}>${tr("Read the shop page")}</hxk-button>` : nothing}<hxk-button size="sm" variant="ghost" icon="edit" @click=${() => (this.editing = true)}>${tr("Edit")}</hxk-button></div>
              <dl>${info.filter(([, v]) => v).map(([k, v]) => html`<dt>${k}</dt><dd>${v}</dd>`)}</dl></div>`}
          ${p.outfits?.length ? html`<div class="card col"><h3>${tr("In the outfits")}</h3><div class="tiles" style="--tile:140px">${p.outfits.map((o: any) =>
              this.outfitTile(o, o.instead_of ? html`<span class="small muted">${tr('instead of {0}', o.instead_of)}</span>` : nothing))}</div></div>` : nothing}
          ${(p.twins || []).filter((t: any) => t.outfits.length).map((t: any) => html`<div class="card col"><h3>${tr('The same model in another colour')}</h3>
            <span class="small">${tr('«{0}» is in these outfits. This one can go there too.', named(t))}</span>
            <div class="tiles" style="--tile:140px">${t.outfits.map((o: any) => html`<div class="col" style="gap:6px">${this.outfitTile(o)}
              <hxk-button size="sm" icon="plus" @click=${() => this.join(o, t)}>${tr('Put it here too')}</hxk-button></div>`)}</div></div>`)}
          ${p.wears?.length ? html`<div class="card col"><h3>${tr("Marked worn")}</h3><div class="chips">${p.wears.map((w: any) => html`<span class="pill">${dayLabel(w.date)}</span>`)}</div></div>` : nothing}
          <div class="row wrap"><span class="grow"></span>
            ${p.status === 'archived' ? html`<hxk-button size="sm" @click=${() => this.patch({ status: 'active' }, tr('Restored'))}>${tr("f::Restore")}</hxk-button>`
              : html`<hxk-button size="sm" variant="ghost" @click=${() => this.drop(false)}>${tr("f::Archive")}</hxk-button>`}
            <hxk-button size="sm" variant="danger" icon="trash" @click=${() => this.drop(true)}>${tr("Delete")}</hxk-button></div>
        </div>
      </div>
    </div>`;
  }
}

