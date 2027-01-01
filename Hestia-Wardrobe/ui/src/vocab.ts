/**
 * <wardrobe-vocab> — the user's own lists (categories, styles, occasions, colours, patterns, fits, places):
 * rename, hide, reorder, add. Keys stay stable so pieces never lose their values.
 */
import { css, html, nothing, tr } from '@hestia/webui-sdk';
import { API, WardrobeElement, branded, call, img, meta, picture, wardrobeStyles } from './util';

const NAMES: Record<string, string> = { category: tr('Categories'), style: tr('Styles'), occasion: tr('Occasions'), color: tr('Colours'), pattern: tr('Patterns'), fit: tr('Fit'), location: tr('Places') };

export class WardrobeVocab extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, tab: { state: true }, rows: { state: true }, dirty: { state: true }, busy: { state: true }, pieces: { state: true }, pick: { state: true } };
  declare tab: string; declare rows: any[]; declare dirty: boolean; declare busy: boolean;
  /** `pick`: the row whose picture is being chosen. */
  declare pieces: any[] | undefined; declare pick: number;
  static styles = [...WardrobeElement.styles, wardrobeStyles, css`
    .r { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; padding: 6px 0; border-bottom: 1px solid var(--border); }
    .r.sub { padding-left: 26px; } .r.hidden input.in { opacity: .5; }
    .r input.lab { flex: 1 1 160px; min-width: 0; }   /* phone: the name keeps its room, the rest wraps (2026-11-28) */
    .pic { width: 44px; height: 44px; border-radius: 50%; overflow: hidden; padding: 0; border: 0; background: var(--surface-2); color: var(--text-3); cursor: pointer; display: grid; place-items: center; flex: none; }
    .pic:hover { box-shadow: 0 0 0 2px var(--accent); } .pic img { width: 100%; height: 100%; object-fit: cover; }
    input[type=color] { width: 32px; height: 28px; border: none; background: none; padding: 0; cursor: pointer; }
  `];
  constructor() { super(); this.tab = 'category'; this.rows = []; this.dirty = false; this.busy = false; this.pieces = undefined; this.pick = -1; }
  protected async load() {
    if (!this.dirty) this.rows = (this.m?.vocabularies?.[this.tab] || []).map(v => ({ ...v }));
    if (!this.pieces) { const r = await this.host.api('GET', `${API}/pieces`, { query: { limit: 1000, sort: 'name' } }); if (r.ok) this.pieces = r.data.items; }
  }
  /** Any photo of the wardrobe can stand for a category; those of its own items come first. */
  private pictures() {
    const c = this.rows[this.pick];
    if (!c) return nothing;
    const mine = (p: any) => Number(!!c.key && [p.category, p.subcategory].includes(c.key)), now = picture(c, this.pieces || []);
    const set = (id: string) => { this.edit(this.pick, 'picture', id); this.pick = -1; };
    return html`<div class="col" style="gap:12px">${c.picture ? html`<div class="row"><hxk-button size="sm" icon="refresh" @click=${() => set('')}>${tr('Choose it for me')}</hxk-button></div>` : nothing}
      <div class="tiles" style="--tile:104px">${(this.pieces || []).filter(p => p.photos?.length).sort((a, b) => mine(b) - mine(a)).map(p => html`<button class="tile" style="padding:0;font:inherit;color:inherit;text-align:left" data-sel=${p.photos[0] === now} @click=${() => set(p.id)}>
        <div class="ph">${img(this.host, p.photos[0], '')}</div><div class="tx">${branded(p)}</div></button>`)}</div></div>`;
  }
  private async setTab(t: string) {
    if (this.dirty && !(await this.host.confirm(tr('Unsaved changes'), tr('Changing list you lose them.'), { label: tr('Change list') }))) return;
    this.tab = t; this.dirty = false; this.load();
  }
  private edit(i: number, k: string, v: any) { this.rows = this.rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)); this.dirty = true; }
  private move(i: number, d: number) {
    const j = i + d;
    if (j < 0 || j >= this.rows.length) return;
    const rows = [...this.rows];
    [rows[i], rows[j]] = [rows[j], rows[i]];
    this.rows = rows; this.dirty = true;
  }
  private add(parent = '') {
    const base: any = { key: '', label: '', hidden: false };
    if (this.tab === 'category') {
      const p = this.rows.find(r => r.key === parent);
      Object.assign(base, { parent, kind: p?.kind || 'garment', slot: p?.slot || 'top' });
    }
    if (this.tab === 'color') base.hex = '#888888';
    const at = parent ? this.rows.findIndex(r => r.key === parent) + 1 + this.rows.filter(r => r.parent === parent).length : this.rows.length;
    const rows = [...this.rows]; rows.splice(at, 0, base); this.rows = rows; this.dirty = true;
  }
  private async save() {
    this.busy = true;
    const values = this.rows.filter(r => (r.label || '').trim()).map((r, i) => ({ ...r, order: i }));
    const r = await call(this.host, 'PUT', `/vocabularies/${this.tab}`, { values });
    this.busy = false;
    if (r.ok) { this.dirty = false; this.m = await meta(this.host, true); this.load(); this.host.toast(tr('Saved'), 'success'); }
  }
  render() {
    const m = this.m;
    const rows = this.rows;
    const isCat = this.tab === 'category';
    return html`<div class="page">
      <hxk-page-head heading=${tr("Categories, colours and more")} sub=${tr("The words your clothes are sorted with: rename them, hide them or add your own.")} ask=${tr("Categories, colours and more")}>
        <hxk-button variant="ghost" icon="chevron-left" @click=${() => this.host.navigate('pieces')}>${tr("All items")}</hxk-button></hxk-page-head>
      <div class="tabs">${Object.entries(NAMES).map(([k, v]) => html`<button class="chip soft" aria-pressed=${this.tab === k} @click=${() => this.setTab(k)}>${v}</button>`)}</div>
      <div class="card col">
        ${rows.map((r, i) => html`<div class="r ${isCat && r.parent ? 'sub' : ''} ${r.hidden ? 'hidden' : ''}">
          ${this.tab === 'color' ? html`<input type="color" .value=${r.hex || '#888888'} @input=${(e: any) => this.edit(i, 'hex', e.target.value)}>` : nothing}
          ${isCat ? html`<button class="pic" title=${tr('Choose the picture')} aria-label=${tr('Choose the picture')} @click=${() => (this.pick = i)}>${img(this.host, picture(r, this.pieces || []), '')}</button>` : nothing}
          <input class="in lab" placeholder=${tr("Name")} .value=${r.label} @input=${(e: any) => this.edit(i, 'label', e.target.value)}>
          ${isCat && !r.parent ? html`<select class="in" @change=${(e: any) => this.edit(i, 'kind', e.target.value)}>${Object.entries(m?.kinds || {}).map(([k, v]) => html`<option value=${k} ?selected=${r.kind === k}>${v}</option>`)}</select>` : nothing}
          ${isCat ? html`<select class="in" title=${tr("Position in the outfit")} @change=${(e: any) => this.edit(i, 'slot', e.target.value)}>${Object.entries(m?.slots || {}).map(([k, v]) => html`<option value=${k} ?selected=${r.slot === k}>${v}</option>`)}</select>` : nothing}
          ${isCat ? html`<label class="small muted row" style="gap:5px">${tr("to wash after")}<select class="in" @change=${(e: any) => this.edit(i, 'wash_after', e.target.value)}>
            <option value="" ?selected=${r.wash_after == null || r.wash_after === ''}>${tr('usual: {0}', m?.wash_times?.[r.key] ?? m?.wash_times?.[r.parent] ?? tr('never'))}</option><option value="0" ?selected=${String(r.wash_after) === '0'}>${tr("never")}</option>${[1, 2, 3, 4, 5, 6, 8, 10].map(n => html`<option value=${n} ?selected=${Number(r.wash_after) === n}>${n}</option>`)}</select></label>` : nothing}
          <hxk-button size="sm" variant="ghost" title=${tr("Move up")} @click=${() => this.move(i, -1)}>↑</hxk-button>
          <hxk-button size="sm" variant="ghost" title=${r.hidden ? tr('Show') : tr('Hide')} @click=${() => this.edit(i, 'hidden', !r.hidden)}>${r.hidden ? tr('Show') : tr('Hide')}</hxk-button>
          ${isCat && !r.parent ? html`<hxk-button size="sm" variant="ghost" icon="plus" title=${tr("Subcategory")} @click=${() => this.add(r.key)}></hxk-button>` : nothing}
          ${!r.key ? html`<hxk-button size="sm" variant="ghost" icon="x" @click=${() => { this.rows = rows.filter((_, j) => j !== i); }}></hxk-button>` : nothing}
        </div>`)}
        <div class="row"><hxk-button size="sm" icon="plus" @click=${() => this.add()}>${tr("Add")}</hxk-button><span class="grow"></span>
          ${this.dirty ? html`<hxk-button size="sm" variant="ghost" @click=${() => { this.dirty = false; this.load(); }}>${tr("Cancel")}</hxk-button>` : nothing}
          <hxk-button size="sm" variant="primary" ?disabled=${!this.dirty} ?loading=${this.busy} @click=${() => this.save()}>${tr("Save")}</hxk-button></div>
        <span class="small muted">${tr("Items used by clothes can't be removed: hide them.")}${isCat ? tr(' The position says where the item goes in an outfit (top, bottom, outerwear…).') : ''}</span>
      </div>
      <hxk-dialog size="lg" ?open=${this.pick >= 0} heading=${tr('The picture of «{0}»', rows[this.pick]?.label || tr('Name'))} @close=${() => (this.pick = -1)}>${this.pictures()}</hxk-dialog>
      <span class="small muted">${tr("Export / import the whole wardrobe:")} <button class="link" @click=${() => this.host.navigate('stats')}>${tr("Statistics")}</button>${' · '}
        <button class="link" @click=${() => this.importFile()}>${tr("Import JSON")}</button></span>
    </div>`;
  }
  private async importFile() {
    const input = document.createElement('input');
    input.type = 'file'; input.accept = 'application/json,.json';
    input.onchange = async () => {
      const f = input.files?.[0]; if (!f) return;
      if (!(await this.host.confirm(tr('Import'), tr("I'm merging «{0}» into the wardrobe (same ids = replaced).", f.name), { label: tr('Import') }))) return;
      const r = await call(this.host, 'POST', '/import', { text: await f.text() });
      if (r.ok) { this.host.toast(tr('Imported'), 'success'); this.m = await meta(this.host, true); this.load(); }
    };
    input.click();
  }
}

