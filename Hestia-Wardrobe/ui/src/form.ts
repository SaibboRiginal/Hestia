/**
 * <wardrobe-piece-form> — add / edit one piece: photo (with «Recognise with AI»), the few fields that matter first,
 * the rest under «More details». Emits `save` (detail {data, photo, again}) and `cancel`.
 */
import { HestiaElement, css, html, nothing, tr } from '@hestia/webui-sdk';
import type { HestiaHost, Upload } from '@hestia/webui-sdk';
import { API, Meta, seasonIcon, vocabOptions, wardrobeStyles } from './util';

export class WardrobePieceForm extends HestiaElement {
  static properties = { ...HestiaElement.properties, meta: { attribute: false }, value: { attribute: false }, kind: {},
                        d: { state: true }, upload: { state: true }, more: { state: true }, busy: { state: true }, aiMsg: { state: true }, editing: { type: Boolean } };
  declare meta: Meta | null; declare value: any; declare kind: string; declare editing: boolean;
  declare d: any; declare upload: Upload[]; declare more: boolean; declare busy: string; declare aiMsg: string;
  static styles = [...HestiaElement.styles, wardrobeStyles, css`
    :host { display: block; }
    .top { display: flex; gap: 14px; flex-wrap: wrap; align-items: flex-start; }
    .fields { flex: 1; min-width: 240px; display: flex; flex-direction: column; gap: 10px; }
    label.f { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--text-2); font-weight: 500; }
    .sw { width: 26px; height: 26px; border-radius: 50%; border: 2px solid transparent; cursor: pointer; padding: 0; outline: 1px solid var(--border-strong); }
    .sw[aria-pressed=true] { border-color: var(--surface); outline: 2px solid var(--accent); }
    .scale { display: flex; gap: 4px; } .scale .chip { min-width: 34px; justify-content: center; padding: 4px 8px; }
  `];
  constructor() { super(); this.value = null; this.kind = ''; this.editing = false; this.d = null; this.upload = []; this.more = false; this.busy = ''; this.aiMsg = ''; }

  willUpdate(ch: Map<string, unknown>) {
    if (ch.has('value') || this.d === null) {
      const v = this.value || {};
      this.d = {
        name: v.name || '', category: v.subcategory || v.category || '', colors: (v.colors || []).map((c: any) => c.key),
        brand: v.brand || '', size: v.size || '', seasons: v.seasons || [], styles: v.styles || [], occasions: v.occasions || [],
        pattern: v.pattern || '', fit: v.fit || '', materials: (v.materials || []).map((m: any) => m.name).join(', '),
        warmth: v.warmth || null, formality: v.formality || null, status: v.status || (this.kind === 'wishlist' ? 'wishlist' : 'active'),
        condition: v.condition || 'good', location: v.location || '', notes: v.notes || '', favorite: !!v.favorite,
        price: v.purchase?.price ?? null, date: v.purchase?.date || '', store: v.purchase?.store || '', gift: !!v.purchase?.gift,
        rain_ok: v.weather?.rain_ok ?? null, wash_c: v.care?.wash_c ?? null, care_notes: v.care?.notes || '',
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
    const f = r.data?.fields || {};
    const next = { ...this.d };
    if (f.name && !next.name) next.name = f.name;
    if (f.subcategory || f.category) next.category = f.subcategory || f.category;
    for (const k of ['colors', 'styles', 'seasons']) if (f[k]?.length) next[k] = f[k];
    for (const k of ['pattern', 'fit', 'brand', 'warmth', 'formality']) if (f[k] && !next[k]) next[k] = f[k];
    if (f.materials?.length && !next.materials) next.materials = f.materials.map((m: any) => m.name).join(', ');
    this.d = next;
    this.aiMsg = r.data?.message || '';
  }

  private emitSave(again = false) {
    const d = this.d;
    if (!d.name.trim()) { this.host.toast(tr('Name the item'), 'warning'); return; }
    if (!d.category) { this.host.toast(tr('Choose the category'), 'warning'); return; }
    const v = this.value || {};                        // what the form does not show stays as it is
    const { wash_c: _w, notes: _n, ...care } = v.care || {};
    const { rain_ok: _r, ...weather } = v.weather || {};
    const known = new Map((v.materials || []).map((m: any) => [m.name, m]));
    const data: any = {
      name: d.name.trim(), category: d.category, colors: d.colors.map((k: string) => (v.colors || []).find((c: any) => c.key === k) || k), brand: d.brand, size: d.size, seasons: d.seasons, styles: d.styles,
      occasions: d.occasions, pattern: d.pattern, fit: d.fit, status: d.status, condition: d.condition, location: d.location,
      notes: d.notes, favorite: d.favorite,
      materials: String(d.materials || '').split(',').map((s: string) => s.trim()).filter(Boolean).map((s: string) => known.get(s) || s),
      purchase: { price: d.price === '' ? null : d.price, date: d.date || null, store: d.store, gift: d.gift },
      weather: d.rain_ok === null ? weather : { ...weather, rain_ok: d.rain_ok },
      care: { ...care, ...(d.wash_c ? { wash_c: d.wash_c } : {}), ...(d.care_notes ? { notes: d.care_notes } : {}) },
    };
    if (d.warmth) data.warmth = d.warmth;
    if (d.formality) data.formality = d.formality;
    if (this.editing) data.subcategory = '';           // category picker already gives the most specific key
    this.dispatchEvent(new CustomEvent('save', { detail: { data, photo: this.upload[0] || null, again }, bubbles: true, composed: true }));
  }

  /** Clears the form after «Save and add another» (keeps category, season and status: often the same). */
  reset() {
    this.d = { ...this.d, name: '', colors: [], brand: '', size: '', notes: '', price: null, date: '', materials: '' };
    this.upload = []; this.aiMsg = '';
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
      <div class="top">
        ${this.editing ? nothing : html`<div class="col" style="gap:6px;align-items:flex-start">
          <hxk-image-picker .host=${this.host} .value=${this.upload} label=${tr("Photo")} @change=${(e: CustomEvent) => { e.stopPropagation(); this.upload = e.detail; }}></hxk-image-picker>
          ${this.upload.length ? html`<hxk-button size="sm" icon="sparkle" ?loading=${this.busy === 'ai'} @click=${() => this.recognise()}>${tr("Recognise with AI")}</hxk-button>` : nothing}
          ${this.aiMsg ? html`<span class="small muted" style="max-width:180px">${this.aiMsg}</span>` : nothing}
        </div>`}
        <div class="fields">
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
        <label class="f">${tr("Brand")}<input class="in" .value=${d.brand} @input=${(e: any) => this.set('brand', e.target.value)}></label>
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
          <label class="f">${tr("Materials")}<input class="in" placeholder=${tr("cotton, linen")} .value=${d.materials} @input=${(e: any) => this.set('materials', e.target.value)}></label>
          <label class="f">${tr("Where it is")}<select class="in" @change=${(e: any) => this.set('location', e.target.value)}><option value="">–</option>${vocabOptions(m, 'location').map(o => html`<option value=${o.key} ?selected=${d.location === o.key}>${o.label}</option>`)}</select></label>
          <label class="f">${tr("Condition")}<select class="in" @change=${(e: any) => this.set('condition', e.target.value)}>${Object.entries(m.conditions).map(([k, v]) => html`<option value=${k} ?selected=${d.condition === k}>${v}</option>`)}</select></label>
          <label class="f">${tr("alt::Bought on")}<input class="in" type="date" .value=${d.date} @change=${(e: any) => this.set('date', e.target.value)}></label>
          <label class="f">${tr("Shop")}<input class="in" .value=${d.store} @input=${(e: any) => this.set('store', e.target.value)}></label>
          <label class="f">${tr("Wash °C")}<input class="in" inputmode="numeric" .value=${d.wash_c ?? ''} @input=${(e: any) => this.set('wash_c', e.target.value ? Number(e.target.value) : null)}></label>
        </div>
        <label class="row small"><input type="checkbox" .checked=${d.gift} @change=${(e: any) => this.set('gift', e.target.checked)}> ${tr("gift")}</label>
        <label class="f">${tr("Care")}<input class="in" placeholder=${tr("e.g. hand wash only, no dryer")} .value=${d.care_notes} @input=${(e: any) => this.set('care_notes', e.target.value)}></label>
        <label class="f">${tr("Notes")}<textarea class="in" rows="2" .value=${d.notes} @input=${(e: any) => this.set('notes', e.target.value)}></textarea></label>
      ` : html`<button class="link small" style="align-self:flex-start" @click=${() => (this.more = true)}>${tr("More details (occasions, warmth, materials, purchase, care…)")}</button>`}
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
