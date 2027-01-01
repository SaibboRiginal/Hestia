/**
 * <hygieia-products>     — the cabinet: what is in use, in stock, wanted, finished; search and filters.
 * <hygieia-product>      — one product: life of the bottle (opened, level, expiry), uses, routines, history, repurchases.
 * <hygieia-product-form> — add / edit sheet (only the name is required; the rest when you want).
 */
import { HestiaElement, LitElement, bought, html, css, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import type { Upload } from '@hestia/webui-sdk';
import { bar, careSide, careStyles, expiresIn, howLong, lasting, picture, refreshSide } from './care';
import { API, call, dayLabel, dropMeta, eventIcon, hygieiaStyles, icon, inDays, label, meta, money, productName, relDays, search } from './util';

const EMPTY = { name: '', brand: '', line: '', category: '', areas: [] as string[], actives: [] as any[], size: null, unit: 'ml', price: null,
  shop: '', url: '', status: 'in_use', purchased_at: '', opened_at: '', pao_months: null, expires_at: '', level: '', rating: null, verdict: '',
  favorite: false, role: 'main', links: [] as any[], tags: [] as string[], notes: '', inci: '' };

export class HygieiaProductForm extends LitElement {
  static properties = { host: { attribute: false }, product: { attribute: false }, m: { state: true }, v: { state: true },
    more: { state: true }, activeQ: { state: true }, saving: { state: true }, shot: { state: true }, reading: { state: true } };
  declare host: any;
  declare product: any;
  declare m: any;
  declare v: any;
  declare more: boolean;
  declare activeQ: string;
  declare saving: boolean;
  declare shot: Upload | null;
  declare reading: boolean;
  static styles = [...HestiaElement.styles, hygieiaStyles, careStyles, css`.form { grid-template-columns: repeat(auto-fill, minmax(min(200px, 100%), 1fr)); } .shot { display: flex; align-items: center; gap: 14px; } .shot .pic { width: 92px; flex: none; }`];
  constructor() { super(); this.product = null; this.m = null; this.v = { ...EMPTY }; this.more = false; this.activeQ = ''; this.saving = false; this.shot = null; this.reading = false; }
  async connectedCallback() {
    super.connectedCallback();
    this.v = this.product ? { ...EMPTY, ...this.product } : { ...EMPTY };
    this.more = !!this.product?.id;
    this.m = await meta(this.host);
  }
  private set(k: string, val: any) { this.v = { ...this.v, [k]: val }; }
  private close(saved: any = null) { this.dispatchEvent(new CustomEvent('close', { detail: saved, bubbles: true, composed: true })); }
  /** A photo of the pack: kept as the picture of the product; for a new one what is written on it fills the empty fields. */
  private async take() {
    const [up] = await this.host.upload({ accept: 'image/*' });
    if (!up) return;
    this.shot = up;
    if (this.product?.id) return;
    this.reading = true;
    const r = await this.host.api('POST', `${API}/read-photo`, { body: { photo: up } });
    this.reading = false;
    if (!r.ok || !r.data.fields?.name) { this.host.toast(tr("I couldn't read the pack: write the name, the photo stays."), 'info'); return; }
    const f = r.data.fields, v: any = { ...this.v };
    for (const k of Object.keys(f)) if (v[k] === '' || v[k] === null || v[k] === undefined || (Array.isArray(v[k]) && !v[k].length) || k === 'unit') v[k] = k === 'actives' ? f[k].map((name: string) => ({ name })) : f[k];
    this.v = v;
  }
  private async addActive() {
    const name = this.activeQ.trim();
    if (!name) return;
    const known = (this.m?.actives || []).find((a: any) => a.label.toLowerCase() === name.toLowerCase() || a.value === name.toLowerCase());
    if (!known) {
      const r = await call(this.host, 'POST', `${API}/options/actives`, { body: { label: name } });
      if (!r.ok) return;
      dropMeta();
      this.m = await meta(this.host, true);
      this.set('actives', [...this.v.actives, { name: r.data.value }]);
    } else if (!this.v.actives.some((a: any) => a.name === known.value)) {
      this.set('actives', [...this.v.actives, { name: known.value }]);
    }
    this.activeQ = '';
  }
  private async save() {
    if (!this.v.name.trim()) { this.host.toast(tr('The name is required'), 'warning'); return; }
    this.saving = true;
    const body: any = {};
    for (const k of Object.keys(EMPTY)) body[k] = this.v[k] === '' ? null : this.v[k];
    body.name = this.v.name.trim();
    const r = this.product?.id ? await call(this.host, 'PUT', `${API}/products/${this.product.id}`, { body })
      : await call(this.host, 'POST', `${API}/products`, { body });
    if (r.ok && this.shot) await call(this.host, 'POST', `${API}/products/${r.data.id}/photo`, { body: { photo: this.shot } });
    this.saving = false;
    if (r.ok) { this.host.toast(this.product?.id ? tr('Product updated') : tr('{0} added', r.data.name), 'success'); this.close(r.data); }
  }
  render() {
    const v = this.v, m = this.m;
    const cats = (m?.categories || []).filter((c: any) => !v.areas.length || !c.area || v.areas.includes(c.area) || c.value === v.category);
    const activeOpts = (m?.actives || []).filter((a: any) => this.activeQ && a.label.toLowerCase().includes(this.activeQ.toLowerCase())
      && !v.actives.some((x: any) => x.name === a.value)).slice(0, 8);
    return html`<hxk-dialog open size="lg" heading=${this.product?.id ? tr('Edit product') : tr('New product')} @close=${() => this.close()}><div class="col">
      <div class="shot"><span class="pic">${this.shot ? html`<img alt="" src="data:${this.shot.mime};base64,${this.shot.data_b64}">` : this.product?.photo ? html`<img alt="" src=${this.host.image(`${API}/products/${this.product.id}/photo?v=${this.product.photo}`)}>` : html`<hxk-icon name="camera" size="24" tone="muted"></hxk-icon>`}</span>
        <div><hxk-button icon="camera" ?loading=${this.reading} @click=${() => this.take()}>${this.shot || this.product?.photo ? tr('Change the photo') : tr('Take a photo')}</hxk-button>
          <div class="small muted" style="margin-top:6px">${this.reading ? tr("I'm reading the pack…") : this.product?.id ? '' : tr('I read name, brand and size from the pack.')}</div></div></div>
      <div class="form">
        <hxk-field label=${tr("Name *")} placeholder=${tr("e.g. Retinol 0.2% in Squalane")} .value=${v.name} @change=${(e: CustomEvent) => this.set('name', e.detail)}></hxk-field>
        <hxk-field label=${tr("Brand")} placeholder=${tr("e.g. The Ordinary")} .value=${v.brand} @change=${(e: CustomEvent) => this.set('brand', e.detail)}></hxk-field>
      </div>
      <h3>${tr("Zones")}</h3>
      <div class="chips">${(m?.areas || []).map((a: any) => html`<button class="chip" aria-pressed=${v.areas.includes(a.value)}
        @click=${() => this.set('areas', v.areas.includes(a.value) ? v.areas.filter((x: string) => x !== a.value) : [...v.areas, a.value])}>${a.label}</button>`)}</div>
      <div class="form">
        <hxk-field label=${tr("Type")} type="enum" .options=${[{ value: '', label: '—' }, ...cats.map((c: any) => ({ value: c.value, label: c.label }))]} .value=${v.category || ''}
          @change=${(e: CustomEvent) => this.set('category', e.detail)}></hxk-field>
        <hxk-field label=${tr("Status")} type="enum" .options=${Object.entries(m?.statuses || {}).map(([value, l]) => ({ value, label: l as string }))} .value=${v.status}
          @change=${(e: CustomEvent) => this.set('status', e.detail)}></hxk-field>
        <hxk-field label=${tr("Main or spare")} type="enum" .options=${Object.entries(m?.roles || {}).map(([value, l]) => ({ value, label: tr(l as string) }))} .value=${v.role || 'main'}
          @change=${(e: CustomEvent) => this.set('role', e.detail)}></hxk-field>
      </div>
      <h3>${tr("pl::Active")}</h3>
      <div class="chips">${v.actives.map((a: any) => html`<button class="chip" aria-pressed="true" title=${tr("Remove")}
        @click=${() => this.set('actives', v.actives.filter((x: any) => x.name !== a.name))}>${label(m?.actives, a.name)}${a.percent ? ` ${a.percent}%` : ''} ${icon('x', 12)}</button>`)}</div>
      <div class="row"><input class="in grow" placeholder=${tr("Add an active ingredient (retinol, niacinamide…)")} .value=${this.activeQ}
        @input=${(e: any) => (this.activeQ = e.target.value)} @keydown=${(e: KeyboardEvent) => e.key === 'Enter' && this.addActive()}>
        <hxk-button size="sm" icon="plus" @click=${() => this.addActive()}>${tr("Add")}</hxk-button></div>
      ${activeOpts.length ? html`<div class="chips">${activeOpts.map((a: any) => html`<button class="chip"
        @click=${() => { this.set('actives', [...v.actives, { name: a.value }]); this.activeQ = ''; }}>${a.label}</button>`)}</div>` : nothing}
      <div class="row"><hxk-field label=${tr("alt::Favourite (in Home)")} type="bool" .value=${!!v.favorite} @change=${(e: CustomEvent) => this.set('favorite', e.detail)}></hxk-field></div>
      <button class="link small" @click=${() => (this.more = !this.more)}>${this.more ? tr('Fewer details') : tr('More details: price, dates, expiry, rating…')}</button>
      ${this.more ? html`<div class="form">
        <hxk-field label=${tr("Line")} .value=${v.line || ''} @change=${(e: CustomEvent) => this.set('line', e.detail)}></hxk-field>
        <hxk-field label=${tr("Format")} type="float" .value=${v.size} unit=${v.unit || 'ml'} @change=${(e: CustomEvent) => this.set('size', e.detail)}></hxk-field>
        <hxk-field label=${tr("Unit")} type="enum" .options=${(m?.units || ['ml', 'g']).map((u: string) => ({ value: u, label: tr(u) }))} .value=${v.unit || 'ml'} @change=${(e: CustomEvent) => this.set('unit', e.detail)}></hxk-field>
        <hxk-field label=${tr("Price")} type="float" unit=${m?.currency || 'EUR'} .value=${v.price} @change=${(e: CustomEvent) => this.set('price', e.detail)}></hxk-field>
        <hxk-field label=${tr("Shop")} .value=${v.shop || ''} @change=${(e: CustomEvent) => this.set('shop', e.detail)}></hxk-field>
        <hxk-field label=${tr("Link")} .value=${v.url || ''} @change=${(e: CustomEvent) => this.set('url', e.detail)}></hxk-field>
        <hxk-field label=${tr("Other shops (links)")} type="list" .value=${(v.links || []).map((l: any) => l.url || l)} @change=${(e: CustomEvent) => this.set('links', e.detail)}></hxk-field>
        <hxk-field label=${tr("Bought on")} type="date" .value=${v.purchased_at || ''} @change=${(e: CustomEvent) => this.set('purchased_at', e.detail)}></hxk-field>
        <hxk-field label=${tr("Opened on")} type="date" .value=${v.opened_at || ''} @change=${(e: CustomEvent) => this.set('opened_at', e.detail)}></hxk-field>
        <hxk-field label=${tr("After opening (PAO)")} type="int" unit=${tr("months")} .value=${v.pao_months} @change=${(e: CustomEvent) => this.set('pao_months', e.detail)}></hxk-field>
        <hxk-field label=${tr("Deadline")} type="date" .value=${v.expires_at || ''} @change=${(e: CustomEvent) => this.set('expires_at', e.detail)}></hxk-field>
        <hxk-field label=${tr("Level")} type="enum" .options=${[{ value: '', label: '—' }, ...Object.entries(m?.levels || {}).map(([value, l]) => ({ value, label: l as string }))]}
          .value=${v.level || ''} @change=${(e: CustomEvent) => this.set('level', e.detail)}></hxk-field>
        <hxk-field label=${tr("Rating (1–5)")} type="int" .value=${v.rating} @change=${(e: CustomEvent) => this.set('rating', e.detail)}></hxk-field>
        <hxk-field label=${tr("Would you buy it again?")} type="enum" .options=${[{ value: '', label: '—' }, ...Object.entries(m?.verdicts || {}).map(([value, l]) => ({ value, label: l as string }))]}
          .value=${v.verdict || ''} @change=${(e: CustomEvent) => this.set('verdict', e.detail)}></hxk-field>
        <hxk-field label=${tr("Labels")} type="list" .value=${v.tags || []} @change=${(e: CustomEvent) => this.set('tags', e.detail)}></hxk-field>
        <hxk-field class="full" label=${tr("Notes")} type="textarea" .value=${v.notes || ''} @change=${(e: CustomEvent) => this.set('notes', e.detail)}></hxk-field>
        <hxk-field class="full" label=${tr("INCI (ingredients)")} type="textarea" .value=${v.inci || ''} @change=${(e: CustomEvent) => this.set('inci', e.detail)}></hxk-field>
      </div>` : nothing}
    </div><hxk-button slot="footer" variant="ghost" @click=${() => this.close()}>${tr("Cancel")}</hxk-button>
      <hxk-button slot="footer" variant="primary" ?loading=${this.saving} @click=${() => this.save()}>${tr("Save")}</hxk-button></hxk-dialog>`;
  }
}

const VIEWS: Array<[string, string, string[]]> = [['in_use', tr('In use'), ['in_use', 'paused']], ['stock', tr('pl::In stock'), ['stock']], ['finished', tr('pl::Finished'), ['finished', 'discarded', 'returned']]];

export class HygieiaProducts extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, view: { state: true }, q: { state: true }, m: { state: true }, form: { state: true } };
  declare items: any[] | null | undefined; declare view: string; declare q: string; declare m: any; declare form: boolean;
  static styles = [...HestiaElement.styles, talkStyles, hygieiaStyles, careStyles, css`
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 14px; margin-top: 10px; } .g h2 { font-size: 16px; margin: 0; } .g h2 small { font-weight: 400; color: var(--text-3); margin-left: 6px; }
    .p { display: flex; flex-direction: column; padding: 9px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--surface); color: inherit; font: inherit; text-align: left; cursor: pointer; min-width: 0; box-shadow: var(--shadow-1); } .p:hover { border-color: var(--accent); }
    .p b { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; margin: 9px 4px 1px; line-height: 1.25; font-size: 14.5px; overflow-wrap: anywhere; } .p small { display: block; margin: 0 4px 3px; color: var(--text-2); font-size: 13px; } .p small.soon { color: var(--warning); }
    @media (max-width: 480px) { .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; } .p { padding: 6px; } .p b { font-size: 13px; margin: 7px 3px 1px; } .p small { font-size: 12px; margin: 0 3px 3px; } }`];
  constructor() { super(); this.items = undefined; this.view = 'in_use'; this.q = ''; this.m = null; this.form = false; }
  connectedCallback() {
    super.connectedCallback();
    careSide(this.host, 'products');
    if (this.ctx?.query?.new) this.form = true;
    if (VIEWS.some(v => v[0] === this.ctx?.query?.view)) this.view = this.ctx.query.view;
    void this.load(); this.onHost('refresh', () => this.load());
  }
  private async load() {
    const [r, m] = await Promise.all([this.host.api('GET', `${API}/products`), meta(this.host)]);
    this.m = m;
    if (r.ok) this.items = r.data.items; else this.items ??= null;
  }
  private tile(p: any) {
    const l = lasting(p);
    return html`<button class="p" title=${productName(p)} @click=${() => this.host.navigate('products/' + p.id)}>${picture(this.host, p)}<b>${p.name}</b><small class=${l.soon ? 'soon' : ''}>${p.role === 'spare' ? tr('Spare') + ' · ' : ''}${l.text}</small></button>`;
  }
  private group(heading: string, items: any[]) {
    return items.length ? html`<div class="g"><h2>${heading}<small>${plural(items.length, 'product', 'products')}</small></h2><div class="grid">${items.map(p => this.tile(p))}</div></div>` : nothing;
  }
  render() {
    const all = this.items;
    if (all === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (all === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const used = all.filter(p => VIEWS[0][2].includes(p.status)), first = (p: any) => Math.min(p.finish_estimate?.days_left ?? 9999, p.expires_in ?? 9999);
    const ends = used.filter(p => p.status === 'in_use' && lasting(p).soon).sort((a, b) => first(a) - first(b));
    const shown = search(all.filter(p => this.q ? p.status !== 'wishlist' : VIEWS.find(v => v[0] === this.view)![2].includes(p.status)), this.q, p => `${p.brand} ${p.name} ${label(this.m?.categories, p.category)}`);
    const face = (p: any) => (p.areas || []).some((a: string) => ['face', 'eyes', 'lips'].includes(a)) || (!(p.areas || []).length && ['face', 'eyes', 'lips'].includes((this.m?.categories || []).find((c: any) => c.value === p.category)?.area));
    const f = shown.filter(face), rest = shown.filter(p => !face(p));
    const heading = !all.length ? tr('What is on your shelf?') : ends.length === 1 ? (first(ends[0]) === ends[0].expires_in ? tr('{0} is about to expire.', ends[0].name) : tr('{0} is about to end.', ends[0].name)) : ends.length ? tr('{0} products are about to end.', ends.length) : tr('Nothing is running out.');
    return html`<div class="page">
      <hxk-hero kicker=${tr('Self care')} heading=${heading} sub=${used.length ? tr('Under each product, how long it still lasts you.') : all.length ? '' : tr('Take a photo of the pack: I read the rest.')}>
        <div class="seg" role="group" aria-label=${tr('Which ones')}>${VIEWS.map(([k, l]) => html`<button aria-pressed=${this.view === k && !this.q} @click=${() => { this.view = k; this.q = ''; }}>${l}</button>`)}</div>
        <hxk-button variant="primary" @click=${() => (this.form = true)}>${tr('Add')}</hxk-button></hxk-hero>
      ${all.length > 12 ? html`<input class="in" style="max-width:340px;width:100%;box-sizing:border-box" placeholder=${tr('Search among your products…')} .value=${this.q} @input=${(e: any) => (this.q = e.target.value)}>` : nothing}
      ${shown.length ? f.length && rest.length ? html`${this.group(tr('Face'), f)}${this.group(tr('Everything else'), rest)}` : this.group(f.length ? tr('Face') : tr('Hair, body and the rest'), shown)
        : html`<div class="card muted">${this.q ? tr('No product with this name.') : tr('No product here yet.')}</div>`}
      <hxk-say placeholder=${tr("I've finished the shampoo…")} .hints=${{ page: 'selfcare products' }}></hxk-say>
      ${this.form ? html`<hygieia-product-form .host=${this.host} @close=${(e: CustomEvent) => { this.form = false; if (e.detail) { void refreshSide(this.host, 'products'); this.host.navigate('products/' + e.detail.id); } }}></hygieia-product-form>` : nothing}
    </div>`;
  }
}

export class HygieiaProduct extends HestiaElement {
  static properties = { ...HestiaElement.properties, p: { state: true }, m: { state: true }, form: { state: true } };
  declare p: any;
  declare m: any;
  declare form: boolean;
  static styles = [...HestiaElement.styles, talkStyles, hygieiaStyles, careStyles, css`
    .top { display: grid; grid-template-columns: minmax(0, 260px) minmax(0, 1fr); gap: 18px; align-items: start; } .top .pic { border: 0; padding: 0; width: 100%; cursor: pointer; font: inherit; color: var(--text-3); } .wear { height: 9px; border-radius: 5px; left: 12px; right: 12px; bottom: 12px; } .big { font-size: 26px; letter-spacing: -.02em; } .cut { display: flex; flex-wrap: wrap; gap: 16px; align-items: start; } .cut > .card { flex: 1 1 300px; min-width: 0; box-sizing: border-box; }
    @media (max-width: 700px) { .top { grid-template-columns: 112px minmax(0, 1fr); gap: 12px; } .top .card { padding: 14px; } .big { font-size: 20px; } }
    .sec { display: flex; flex-direction: column; gap: 10px; }
    .ev { display: flex; gap: 10px; padding: 6px 0; font-size: 13px; }
    .lvls { display: flex; gap: 4px; flex-wrap: wrap; }
  `];
  constructor() { super(); this.p = undefined; this.m = null; this.form = false; }
  private get rid() { return this.ctx?.params?.id || ''; }
  connectedCallback() { super.connectedCallback(); careSide(this.host, 'products'); this.load(); this.onHost('refresh', () => this.load()); }
  private async load() {
    const [r, m] = await Promise.all([this.host.api('GET', `${API}/products/${this.rid}`), meta(this.host)]);
    this.p = r.ok ? r.data : r.status === 404 ? 'missing' : null;
    this.m = m;
  }
  private async act(path: string, body: any = {}, msg = '') {
    const r = await call(this.host, 'POST', `${API}/products/${this.rid}/${path}`, { body });
    if (r.ok) { if (msg || r.data.label) this.host.toast(msg || r.data.label, 'success'); void refreshSide(this.host, 'products'); if (path === 'repurchase') this.host.navigate('products/' + r.data.id); else this.load(); }
  }
  private async photo() {
    const [up] = await this.host.upload({ accept: 'image/*' });
    if (!up) return;
    const r = await call(this.host, 'POST', `${API}/products/${this.rid}/photo`, { body: { photo: up } });
    if (r.ok) this.p = r.data;
  }
  private async unphoto() { const r = await call(this.host, 'DELETE', `${API}/products/${this.rid}/photo`); if (r.ok) this.p = r.data; }
  /** What the bar says, in one line. */
  private much(p: any): string {
    const e = p.finish_estimate;
    if (p.status !== 'in_use') return lasting(p).text;
    if (e?.days_left == null) return e ? tr("I don't know how long it lasts yet") : tr('Tell me how much is left');
    return e.days_left <= 0 ? tr('It should be finished by now') : e.guess ? tr('About {0} left', howLong(e.days_left)) : tr('alt::{0} left', howLong(e.days_left));
  }
  private async use() {
    const r = await call(this.host, 'POST', `${API}/products/${this.rid}/use`, { body: {} });
    if (r.ok) this.host.toast(tr('Usage recorded'), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `${API}/products/${this.rid}/use`); this.load(); } });
    this.load();
  }
  private async drop() {
    if (!await this.host.confirm(tr('Delete product'), tr('You remove it from the list. If you finished it or threw it away, better mark it so: it stays in the history.'), { label: tr('Delete'), danger: true })) return;
    const r = await call(this.host, 'DELETE', `${API}/products/${this.rid}`);
    if (r.ok) this.host.navigate('products');
  }
  render() {
    const back = html`<hxk-button icon="chevron-left" @click=${() => this.host.navigate('products')}>${tr('My products')}</hxk-button>`;
    if (this.p === undefined) return html`<div class="page">${back}<hxk-state kind="loading"></hxk-state></div>`;
    if (this.p === 'missing') return html`<div class="page">${back}<hxk-state kind="empty" text=${tr("Product not found")}></hxk-state></div>`;
    if (this.p === null) return html`<div class="page">${back}<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const p = this.p, m = this.m;
    const fe = p.finish_estimate;
    const current = ['in_use', 'stock', 'paused'].includes(p.status);
    return html`<div class="page">
      <hxk-hero kicker=${[p.brand, p.line, label(m?.categories, p.category)].filter(Boolean).join(' · ')} heading=${p.name} sub=${[p.status_label, p.role === 'spare' ? tr('Spare') : '', (p.areas || []).map((x: string) => label(m?.areas, x)).join(', '), p.uses ? tr('used {0} times', p.uses) : ''].filter(Boolean).join(' · ')}>
        ${back}<hxk-button @click=${() => (this.form = true)}>${tr("Edit")}</hxk-button></hxk-hero>
      <div class="top"><button class="pic" title=${tr('Change the photo')} @click=${() => this.photo()}>${p.photo ? html`<img alt=${p.name} src=${this.host.image(`${API}/products/${p.id}/photo?size=medium&v=${p.photo}`)}>` : html`<span style="display:grid;justify-items:center;gap:6px"><hxk-icon name="camera" size="26"></hxk-icon><span class="small">${tr('Take a photo')}</span></span>`}${bar(p)}</button>
        <div class="card sec"><div class="big">${this.much(p)}</div>
          <div class="muted small">${[fe?.basis, p.expiry ? expiresIn(p.expires_in) : '', p.last_used ? tr('last {0}', relDays(p.last_used)) : ''].filter(Boolean).join(' · ')}</div>
          ${p.status === 'in_use' ? html`<div class="chips">${Object.entries(m?.levels || {}).map(([k, l]) => html`<button class="chip" aria-pressed=${p.level === k} @click=${() => this.act('level', { level: k }, tr('Level updated'))}>${l}</button>`)}</div>` : nothing}
          ${p.photo ? html`<div><button class="link small" @click=${() => this.unphoto()}>${tr('Remove the photo')}</button></div>` : nothing}</div></div>
      <div class="row wrap">
        ${current ? html`<hxk-button variant="primary" @click=${() => this.use()}>${tr("Used today")}</hxk-button>` : nothing}
        ${p.status === 'stock' || p.status === 'paused' || p.status === 'wishlist' ? html`<hxk-button @click=${() => this.act('status', { status: 'in_use' })}>${p.status === 'wishlist' ? tr('Bought, in use') : tr('Start using it')}</hxk-button>` : nothing}
        ${p.status === 'wishlist' ? html`<hxk-button @click=${() => this.act('status', { status: 'stock' })}>${tr("Bought, in stock")}</hxk-button>` : nothing}
        ${p.status === 'in_use' ? html`<hxk-button @click=${() => this.act('status', { status: 'paused' })}>${tr("Pause")}</hxk-button>
          <hxk-button @click=${() => this.act('status', { status: 'finished' })}>${tr("Finished")}</hxk-button>` : nothing}
        ${current ? html`<hxk-button variant="ghost" icon="trash" @click=${() => this.act('status', { status: 'discarded' })}>${tr("Thrown away")}</hxk-button>
          <hxk-button variant="ghost" icon="undo" @click=${() => this.act('status', { status: 'returned' })}>${tr("Returned")}</hxk-button>` : nothing}
        <hxk-button @click=${() => this.act('repurchase')}>${tr("Bought again")}</hxk-button>
        <hxk-button variant="ghost" icon="star" @click=${() => call(this.host, 'PUT', `${API}/products/${this.rid}`, { body: { favorite: !p.favorite } }).then(() => this.load())}>${p.favorite ? tr('Remove from favorites') : tr('Favourite')}</hxk-button>
      </div>
      <hxk-stat .items=${[{ label: tr('Uses'), value: p.uses || 0, hint: p.last_used ? tr('last {0}', relDays(p.last_used)) : '' },
        { label: tr('Open for'), value: p.days_open ?? '–', unit: p.days_open !== null && p.days_open !== undefined ? tr('days') : '' },
        { label: tr('Deadline'), value: p.expiry ? dayLabel(p.expiry, false) : '–', hint: inDays(p.expires_in), tone: p.expires_in !== null && p.expires_in < 0 ? 'danger' : p.expires_in !== null && p.expires_in <= 30 ? 'warning' : '' },
        ...(p.price ? [{ label: tr('Price'), value: money(p.price, p.currency), hint: p.price_per_use ? tr("{0} per use", money(p.price_per_use, p.currency)) : '' }] : [])]}></hxk-stat>
      <div class="cut">${(p.actives || []).length ? html`<div class="card sec"><h2>${tr("pl::Active")}</h2><div class="chips">${p.actives.map((a: any) => html`<span class="pill">${label(m?.actives, a.name)}${a.percent ? ` ${a.percent}%` : ''}</span>`)}</div></div>` : nothing}
      <div class="card sec"><h2>${tr("In the routines")}</h2>
        ${(p.routines || []).length ? html`<div class="list">${p.routines.map((r: any) => html`<div class="li" @click=${() => this.host.navigate('routine/' + r.id)}><span class="grow">${r.name}</span><hxk-icon name="chevron-right"></hxk-icon></div>`)}</div>`
          : html`<div class="empty">${tr("In no routine: mark it with «Used today» or add it to a routine.")}</div>`}</div>
      ${(p.usage_weeks || []).length > 1 ? html`<div class="card sec"><h2>${tr("Usage per week")}</h2>
        <hxk-chart type="bar" height="120" .labels=${p.usage_weeks.map((w: any) => dayLabel(w.week, false))} .series=${[{ name: tr('Uses'), values: p.usage_weeks.map((w: any) => w.uses) }]}></hxk-chart></div>` : nothing}
      ${p.rating || p.verdict || p.notes ? html`<div class="card sec"><h2>${tr("alt::Rating")}</h2>
        ${p.rating ? html`<div class="row" style="gap:2px" title=${`${p.rating}/5`}>${[1, 2, 3, 4, 5].map(i => icon('star', 16, i <= Math.round(p.rating) ? 'warning' : 'muted'))}</div>` : nothing}
        ${p.verdict ? html`<div>${m?.verdicts?.[p.verdict] || p.verdict}</div>` : nothing}
        ${p.notes ? html`<div class="small" style="white-space:pre-wrap">${p.notes}</div>` : nothing}</div>` : nothing}
      ${(p.siblings || []).length ? html`<div class="card sec"><h2>${tr("Other packs")}</h2><div class="list">${p.siblings.map((s: any) => html`
        <div class="li" @click=${() => this.host.navigate('products/' + s.id)}><div class="grow"><div>${s.status_label}${s.purchased_at ? tr(' · bought {0}', dayLabel(s.purchased_at, false)) : ''}</div>
          <div class="small muted">${s.days_open !== null && s.days_open !== undefined ? tr("lasted {0} days", s.days_open) : ''}${s.price ? ` · ${money(s.price, s.currency)}` : ''}</div></div></div>`)}</div></div>` : nothing}
      ${p.url || (p.links || []).length || (p.prices || []).length ? html`<div class="card sec"><h2>${tr('Where and how much')}</h2>
        ${bought(p)}</div>` : nothing}
      <div class="card sec"><h2>${tr("alt::History")}</h2>
        ${(p.events || []).map((e: any) => html`<div class="ev"><span>${eventIcon(e.type)}</span><span class="muted tnum" style="min-width:70px">${dayLabel(e.date, false)}</span><span>${e.text}</span></div>`)}
        ${p.inci ? html`<details><summary class="small muted">${tr("INCI")}</summary><div class="small" style="white-space:pre-wrap">${p.inci}</div></details>` : nothing}
      </div>
      </div><div><hxk-button variant="ghost" icon="trash" @click=${() => this.drop()}>${tr("Delete")}</hxk-button></div>
      <hxk-say about=${p.name} placeholder=${tr('How do I use it with the retinol?')} .hints=${{ page: 'selfcare product', product: p.name, product_id: p.id }}></hxk-say>
      ${this.form ? html`<hygieia-product-form .host=${this.host} .product=${p} @close=${(e: CustomEvent) => { this.form = false; if (e.detail) this.load(); }}></hygieia-product-form>` : nothing}
    </div>`;
  }
}
