/**
 * <wardrobe-piece-form> — add / edit one piece: from the link of a shop, or a photo (with «Recognise with AI»), the few fields that matter first,
 * the rest under «More details». Emits `save` (detail {data, photo, again}) and `cancel`.
 */
import { HestiaElement, css, html, nothing, plural, tr } from '@hestia/webui-sdk';
import type { HestiaHost, Upload } from '@hestia/webui-sdk';
import { API, Meta, named, seasonIcon, vocabOptions, wardrobeStyles } from './util';

/** «cotton 95%, elastane 5%», as it is read and as it is written. */
export const fabric = (list: any[] | undefined) => (list || []).map(x => x.percent ? `${x.name} ${x.percent}%` : x.name).join(', ');
const m0 = (m: Meta | null) => m?.today || new Date().toISOString().slice(0, 10);

export class WardrobePieceForm extends HestiaElement {
  static properties = { ...HestiaElement.properties, meta: { attribute: false }, value: { attribute: false }, kind: {},
                        d: { state: true }, upload: { state: true }, more: { state: true }, busy: { state: true }, aiMsg: { state: true }, linkMsg: { state: true }, all: { state: true }, editing: { type: Boolean } };
  declare meta: Meta | null; declare value: any; declare kind: string; declare editing: boolean;
  declare d: any; declare upload: Upload[]; declare more: boolean; declare busy: string; declare aiMsg: string; declare linkMsg: string; declare all: any[] | undefined;
  /** What the shop page said, kept beside the fields until the item is saved. */
  private read: any = null;
  static styles = [...HestiaElement.styles, wardrobeStyles, css`
    :host { display: block; }
    .top { display: flex; gap: 14px; flex-wrap: wrap; align-items: flex-start; }
    .fields { flex: 1; min-width: 240px; display: flex; flex-direction: column; gap: 10px; }
    label.f { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--text-2); font-weight: 500; }
    .sw { width: 26px; height: 26px; border-radius: 50%; border: 2px solid transparent; cursor: pointer; padding: 0; outline: 1px solid var(--border-strong); }
    .sw[aria-pressed=true] { border-color: var(--surface); outline: 2px solid var(--accent); }
    .scale { display: flex; gap: 4px; } .scale .chip { min-width: 34px; justify-content: center; padding: 4px 8px; }
    .shop { display: flex; flex-direction: column; gap: 6px; padding: 12px; border-radius: var(--radius-md); background: var(--surface-2); } .shop .row { gap: 8px; } .shop .in { flex: 1 1 220px; background: var(--surface); }
    .ms { display: flex; flex-wrap: wrap; gap: 8px; } .ms > span { display: inline-flex; align-items: center; gap: 4px; } .ms .in { width: 110px; } .ms .in.num { width: 64px; }
  `];
  constructor() { super(); this.value = null; this.kind = ''; this.editing = false; this.d = null; this.upload = []; this.more = false; this.busy = ''; this.aiMsg = ''; this.linkMsg = ''; this.all = undefined; }

  willUpdate(ch: Map<string, unknown>) {
    if (ch.has('value') || this.d === null) {
      const v = this.value || {};
      this.d = {
        name: v.name || '', category: v.subcategory || v.category || '', colors: (v.colors || []).map((c: any) => c.key),
        brand: v.brand || '', model: v.model || '', size: v.size || '', seasons: v.seasons || [], styles: v.styles || [], occasions: v.occasions || [],
        pattern: v.pattern || '', fit: v.fit || '', materials: fabric(v.materials), measures: (v.measures || []).map((x: any) => ({ ...x })), link: v.purchase?.link || '', replaces: v.replaces || '',
        warmth: v.warmth || null, formality: v.formality || null, status: v.status || (this.kind === 'wishlist' ? 'wishlist' : 'active'),
        condition: v.condition || 'good', location: v.location || '', notes: v.notes || '', favorite: !!v.favorite,
        price: v.purchase?.price ?? null, date: v.purchase?.date || '', store: v.purchase?.store || '', gift: !!v.purchase?.gift,
        rain_ok: v.weather?.rain_ok ?? null, wash_c: v.care?.wash_c ?? null, care_notes: v.care?.notes || '', wash_after: v.wash_after ?? '',
      };
      if (!this.editing) this.more = false;
    }
  }

  private set(k: string, v: any) { this.d = { ...this.d, [k]: v }; }
  private toggle(k: string, v: string) {
    const cur: string[] = this.d[k] || [];
    this.set(k, cur.includes(v) ? cur.filter(x => x !== v) : [...cur, v]);
  }

  private async recognise() {
    if (!this.upload.length) return;
    this.busy = 'ai'; this.aiMsg = '';
    const r = await (this.host as HestiaHost).api('POST', `${API}/describe-photo`, { body: { photo: this.upload[0] } });
    this.busy = '';
    if (!r.ok) { this.aiMsg = tr('Recognition failed: fill in by hand'); return; }
    this.fill(r.data?.fields || {});
    this.aiMsg = r.data?.message || '';
  }

  /** Proposed fields: what the owner already wrote stays. */
  private fill(f: any) {
    const next = { ...this.d };
    for (const k of ['name', 'pattern', 'fit', 'brand', 'model', 'store', 'warmth', 'formality']) if (f[k] && !next[k]) next[k] = f[k];
    if ((f.subcategory || f.category) && !next.category) next.category = f.subcategory || f.category;
    for (const k of ['colors', 'styles', 'seasons']) if (f[k]?.length && !next[k].length) next[k] = f[k];
    if (f.materials?.length && !next.materials) next.materials = fabric(f.materials);
    if (f.care?.wash_c && !next.wash_c) next.wash_c = f.care.wash_c;
    if (f.care?.notes && !next.care_notes) next.care_notes = f.care.notes;
    this.d = next;
  }

  private async readLink() {
    if (!this.d.link.trim()) return;
    this.busy = 'link'; this.linkMsg = '';
    const r = await (this.host as HestiaHost).api('POST', `${API}/from-link`, { body: { link: this.d.link } });
    this.busy = '';
    if (!r.ok) { this.linkMsg = r.error || tr('The page was not read: fill in by hand.'); return; }
    this.set('link', r.data.link);
    this.linkMsg = r.data.message;
    if (!r.data.ok) return;
    this.read = r.data;
    this.fill(r.data.fields);
    if (r.data.price && this.d.price === null && r.data.price.currency === (this.meta?.currency || 'EUR')) this.set('price', r.data.price.price);
    if (!this.upload.length && r.data.pictures?.length) this.upload = r.data.pictures;
    this.more = true;                                        // materials and washing are among the details: to be seen
  }

  private emitSave(again = false) {
    const d = this.d;
    if (!d.name.trim()) { this.host.toast(tr('Name the item'), 'warning'); return; }
    if (!d.category) { this.host.toast(tr('Choose the category'), 'warning'); return; }
    const v = this.value || {};                        // what the form does not show stays as it is
    const { wash_c: _w, notes: _n, ...care } = v.care || {};
    const { rain_ok: _r, ...weather } = v.weather || {};
    const data: any = {
      name: d.name.trim(), category: d.category, colors: d.colors.map((k: string) => (v.colors || []).find((c: any) => c.key === k) || k), brand: d.brand, model: d.model, size: d.size, seasons: d.seasons, styles: d.styles,
      occasions: d.occasions, pattern: d.pattern, fit: d.fit, status: d.status, condition: d.condition, location: d.location,
      notes: d.notes, favorite: d.favorite,
      materials: String(d.materials || '').split(',').map((s: string) => s.trim()).filter(Boolean),
      measures: d.measures.filter((x: any) => x.name?.trim() && x.cm), replaces: d.replaces, wash_after: d.wash_after === '' ? null : Number(d.wash_after),
      purchase: { price: d.price === '' ? null : d.price, date: d.date || null, store: d.store, gift: d.gift, link: d.link.trim() },
      weather: d.rain_ok === null ? weather : { ...weather, rain_ok: d.rain_ok },
      care: { ...care, ...(d.wash_c ? { wash_c: d.wash_c } : {}), ...(d.care_notes ? { notes: d.care_notes } : {}) },
    };
    if (this.read && d.link.trim() === this.read.link) {
      data.link_read = this.read.link_read;
      if (this.read.price) data.prices = [{ date: m0(this.meta), ...this.read.price }];
    }
    if (d.warmth) data.warmth = d.warmth;
    if (d.formality) data.formality = d.formality;
    if (this.editing) data.subcategory = '';           // category picker already gives the most specific key
    this.dispatchEvent(new CustomEvent('save', { detail: { data, photo: this.upload[0] || null, again }, bubbles: true, composed: true }));
  }

  private measure(i: number, k: string, v: string) { this.set('measures', this.d.measures.map((x: any, j: number) => j === i ? { ...x, [k]: v } : x)); }
  /** The other items, asked only when that field is touched. */
  private async others() {
    if (this.all) return;
    const r = await (this.host as HestiaHost).api('GET', `${API}/pieces`, { query: { include_archived: true, limit: 1000, sort: 'name' } });
    if (r.ok) this.all = r.data.items;
  }

  /** Clears the form after «Save and add another» (keeps category, season and status: often the same). */
  reset() {
    this.d = { ...this.d, name: '', colors: [], brand: '', size: '', model: '', notes: '', price: null, date: '', materials: '', measures: [], link: '', store: '', replaces: '', wash_after: '', wash_c: null, care_notes: '', pattern: '', fit: '', warmth: null, formality: null };
    this.upload = []; this.aiMsg = ''; this.linkMsg = ''; this.read = null;
  }

  private categories() {
    const cats = vocabOptions(this.meta, 'category');
    const kinds = this.kind === 'accessory' ? ['accessory'] : this.kind === 'garment' ? ['garment', 'shoes'] : ['garment', 'shoes', 'accessory'];
    const parents = cats.filter(c => !c.parent && kinds.includes(c.kind || 'garment'));
    return parents.map(p => ({ p, subs: cats.filter(c => c.parent === p.key) }));
  }

  private scale(k: string, lo: string, hi: string) {
    return html`<div class="row small muted" style="gap:6px">${lo}<div class="scale">${[1, 2, 3, 4, 5].map(n => html`<button class="chip soft"
      aria-pressed=${this.d[k] === n} @click=${() => this.set(k, this.d[k] === n ? null : n)}>${n}</button>`)}</div>${hi}</div>`;
  }

  render() {
    const d = this.d, m = this.meta;
    if (!d || !m) return html`<hxk-state kind="loading"></hxk-state>`;
    const colors = vocabOptions(m, 'color');
    return html`<div class="col" style="gap:12px">
      ${this.editing ? nothing : html`<div class="shop"><b>${tr("Bought online? Paste the link of the shop")}</b>
        <div class="row wrap"><input class="in" type="url" inputmode="url" aria-label=${tr("Link of the shop page")} placeholder="https://…" .value=${d.link}
            @input=${(e: any) => this.set('link', e.target.value)} @keydown=${(e: KeyboardEvent) => e.key === 'Enter' && this.readLink()}>
          <hxk-button variant="primary" icon="link" ?loading=${this.busy === 'link'} ?disabled=${!d.link.trim()} @click=${() => this.readLink()}>${tr("Read the page")}</hxk-button></div>
        <span class="small muted" role="status">${this.busy === 'link' ? tr("I open the page and read picture, brand, materials and washing: about half a minute.") : this.linkMsg || tr("Any shop: I take picture, brand, materials and washing. Then you check.")}</span></div>`}
      <div class="top">
        ${this.editing ? nothing : html`<div class="col" style="gap:6px;align-items:flex-start">
          <hxk-image-picker .host=${this.host} .value=${this.upload} label=${tr("Photo")} @change=${(e: CustomEvent) => { e.stopPropagation(); this.upload = e.detail; }}></hxk-image-picker>
          ${this.upload.length ? html`<hxk-button size="sm" icon="sparkle" ?loading=${this.busy === 'ai'} @click=${() => this.recognise()}>${tr("Recognise with AI")}</hxk-button>` : nothing}
          ${this.aiMsg ? html`<span class="small muted" style="max-width:180px">${this.aiMsg}</span>` : nothing}
        </div>`}
        <div class="fields">
          <label class="f">${tr("Brand")}<input class="in" .value=${d.brand} @input=${(e: any) => this.set('brand', e.target.value)}></label>
          <label class="f">${tr("Name")}<input class="in" placeholder=${tr("e.g. Light blue Oxford shirt")} .value=${d.name} @input=${(e: any) => this.set('name', e.target.value)}></label>
          <label class="f">${tr("Category")}<select class="in" @change=${(e: any) => this.set('category', e.target.value)}>
            <option value="" ?selected=${!d.category}>${tr("Choose…")}</option>
            ${this.categories().map(({ p, subs }) => html`<optgroup label=${p.label}>
              <option value=${p.key} ?selected=${d.category === p.key}>${tr("{0} (generic)", p.label)}</option>
              ${subs.map(s => html`<option value=${s.key} ?selected=${d.category === s.key}>${s.label}</option>`)}</optgroup>`)}
          </select></label>
          <div class="col" style="gap:4px"><span class="small muted">${tr("Colours (the first is the main one)")}</span>
            <div class="row wrap" style="gap:6px">${colors.map(c => html`<button class="sw" title=${c.label} aria-pressed=${d.colors.includes(c.key)}
              style="background:${c.hex || 'var(--surface-3)'}" @click=${() => this.toggle('colors', c.key)}></button>`)}</div>
            ${d.colors.length ? html`<span class="small">${d.colors.map((k: string) => colors.find(c => c.key === k)?.label || k).join(', ')}</span>` : nothing}</div>
          <div class="col" style="gap:4px"><span class="small muted">${tr("Seasons (none = all)")}</span>
            <div class="chips">${Object.entries(m.seasons).map(([k, v]) => html`<button class="chip soft" aria-pressed=${d.seasons.includes(k)} @click=${() => this.toggle('seasons', k)}>${seasonIcon(k)} ${v}</button>`)}</div></div>
        </div>
      </div>
      <div class="form">
        <label class="f">${tr("Model")}<input class="in" .value=${d.model} @input=${(e: any) => this.set('model', e.target.value)}></label>
        <label class="f">${tr("Size")}<input class="in" .value=${d.size} @input=${(e: any) => this.set('size', e.target.value)}></label>
        <label class="f">${tr("Price (")}${m.currency})<input class="in" inputmode="decimal" .value=${d.price ?? ''} @input=${(e: any) => this.set('price', e.target.value.trim() || null)}></label>
        <label class="f">${tr("Status")}<select class="in" @change=${(e: any) => this.set('status', e.target.value)}>${Object.entries(m.statuses).map(([k, v]) => html`<option value=${k} ?selected=${d.status === k}>${v}</option>`)}</select></label>
      </div>
      <div class="col" style="gap:4px"><span class="small muted">${tr("Style")}</span>
        <div class="chips">${vocabOptions(m, 'style').map(s => html`<button class="chip soft" aria-pressed=${d.styles.includes(s.key)} @click=${() => this.toggle('styles', s.key)}>${s.label}</button>`)}</div></div>
      ${this.more ? html`
        <div class="col" style="gap:4px"><span class="small muted">${tr("Occasions")}</span>
          <div class="chips">${vocabOptions(m, 'occasion').map(s => html`<button class="chip soft" aria-pressed=${d.occasions.includes(s.key)} @click=${() => this.toggle('occasions', s.key)}>${s.label}</button>`)}</div></div>
        <div class="row wrap" style="gap:18px">
          <div class="col" style="gap:4px"><span class="small muted">${tr("Warmth")}</span>${this.scale('warmth', tr('light'), tr('warm'))}</div>
          <div class="col" style="gap:4px"><span class="small muted">${tr("Formality")}</span>${this.scale('formality', tr('sporty'), tr('elegant'))}</div>
          <label class="row small"><input type="checkbox" .checked=${d.rain_ok === true} @change=${(e: any) => this.set('rain_ok', e.target.checked ? true : null)}> ${tr("good with the rain")}</label>
        </div>
        <div class="form">
          <label class="f">${tr("Pattern")}<select class="in" @change=${(e: any) => this.set('pattern', e.target.value)}><option value="">–</option>${vocabOptions(m, 'pattern').map(o => html`<option value=${o.key} ?selected=${d.pattern === o.key}>${o.label}</option>`)}</select></label>
          <label class="f">${tr("Fit")}<select class="in" @change=${(e: any) => this.set('fit', e.target.value)}><option value="">–</option>${vocabOptions(m, 'fit').map(o => html`<option value=${o.key} ?selected=${d.fit === o.key}>${o.label}</option>`)}</select></label>
          <label class="f">${tr("Materials")}<input class="in" placeholder=${tr("cotton 95%, elastane 5%")} .value=${d.materials} @input=${(e: any) => this.set('materials', e.target.value)}></label>
          <label class="f">${tr("Where it is")}<select class="in" @change=${(e: any) => this.set('location', e.target.value)}><option value="">–</option>${vocabOptions(m, 'location').map(o => html`<option value=${o.key} ?selected=${d.location === o.key}>${o.label}</option>`)}</select></label>
          <label class="f">${tr("Condition")}<select class="in" @change=${(e: any) => this.set('condition', e.target.value)}>${Object.entries(m.conditions).map(([k, v]) => html`<option value=${k} ?selected=${d.condition === k}>${v}</option>`)}</select></label>
          <label class="f">${tr("alt::Bought on")}<input class="in" type="date" .value=${d.date} @change=${(e: any) => this.set('date', e.target.value)}></label>
          <label class="f">${tr("Shop")}<input class="in" .value=${d.store} @input=${(e: any) => this.set('store', e.target.value)}></label>
          <label class="f">${tr("Wash °C")}<input class="in" inputmode="numeric" .value=${d.wash_c ?? ''} @input=${(e: any) => this.set('wash_c', e.target.value ? Number(e.target.value) : null)}></label>
          <label class="f">${tr("To wash after")}<select class="in" @change=${(e: any) => this.set('wash_after', e.target.value)}><option value="" ?selected=${d.wash_after === ''}>${tr("as its category")}</option>
            <option value="0" ?selected=${String(d.wash_after) === '0'}>${tr("never")}</option>${[1, 2, 3, 4, 5, 6, 8, 10].map(n => html`<option value=${n} ?selected=${Number(d.wash_after) === n}>${plural(n, 'time worn', 'times worn')}</option>`)}</select></label>
        </div>
        ${this.editing ? html`<label class="f">${tr("Link of the shop page")}<input class="in" type="url" placeholder="https://…" .value=${d.link} @input=${(e: any) => this.set('link', e.target.value)}></label>` : nothing}
        <div class="col" style="gap:4px"><span class="small muted">${tr("Measurements of the item, in cm")}</span>
          <div class="ms">${d.measures.map((x: any, i: number) => html`<span><input class="in" aria-label=${tr("What you measured")} .value=${x.name} @input=${(e: any) => this.measure(i, 'name', e.target.value)}>
              <input class="in num" inputmode="decimal" aria-label="cm" .value=${String(x.cm ?? '')} @input=${(e: any) => this.measure(i, 'cm', e.target.value)}></span>`)}
            ${[tr('Shoulders'), tr('Chest'), tr('Waist'), tr('Length'), tr('Sleeve'), tr('Inseam')].filter(n => !d.measures.some((x: any) => x.name === n)).map(n => html`<button class="chip soft" @click=${() => this.set('measures', [...d.measures, { name: n, cm: '' }])}>+ ${n}</button>`)}</div></div>
        <label class="f">${tr("It takes the place of")}<select class="in" @focus=${() => this.others()} @change=${(e: any) => this.set('replaces', e.target.value)}>
          <option value="" ?selected=${!d.replaces}>${tr("No other item")}</option>
          ${(this.all ?? (this.value?.replaces_piece ? [this.value.replaces_piece] : [])).filter((x: any) => x.id !== this.value?.id).map((x: any) => html`<option value=${x.id} ?selected=${d.replaces === x.id}>${named(x)}</option>`)}</select></label>
        <label class="row small"><input type="checkbox" .checked=${d.gift} @change=${(e: any) => this.set('gift', e.target.checked)}> ${tr("gift")}</label>
        <label class="f">${tr("Care")}<input class="in" placeholder=${tr("e.g. hand wash only, no dryer")} .value=${d.care_notes} @input=${(e: any) => this.set('care_notes', e.target.value)}></label>
        <label class="f">${tr("Notes")}<textarea class="in" rows="2" .value=${d.notes} @input=${(e: any) => this.set('notes', e.target.value)}></textarea></label>
      ` : html`<button class="link small" style="align-self:flex-start" @click=${() => (this.more = true)}>${tr("More details (materials, washing, measurements, purchase, occasions…)")}</button>`}
      <div class="row wrap">
        <hxk-button variant="primary" icon="check" @click=${() => this.emitSave(false)}>${tr("Save")}</hxk-button>
        ${this.editing ? nothing : html`<hxk-button icon="plus" @click=${() => this.emitSave(true)}>${tr("Save and add another")}</hxk-button>`}
        <hxk-button variant="ghost" @click=${() => this.dispatchEvent(new CustomEvent('cancel', { bubbles: true, composed: true }))}>${tr("Cancel")}</hxk-button>
        <span class="grow"></span>
        <label class="row small"><input type="checkbox" .checked=${d.favorite} @change=${(e: any) => this.set('favorite', e.target.checked)}> <hxk-icon name="star" size=${14} tone="warning"></hxk-icon> ${tr("favorite")}</label>
      </div>
    </div>`;
  }
}
