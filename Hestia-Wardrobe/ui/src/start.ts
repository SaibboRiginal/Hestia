/**
 * <wardrobe-start> — the wardrobe's first page (docs/work/2027-01-01-wardrobe-items-and-links §3.6): touch an item and see every
 * outfit it goes in, each as its whole picture. On the computer and the tablet two rows always in sight below the items: the
 * outfits of the chosen item, and the other ones by season. On the phone the outfits come up over the whole screen.
 */
import { css, html, nothing, plural, tr } from '@hestia/webui-sdk';
import { API, WardrobeElement, branded, group, img, named, norm, open, picture, wardrobeStyles } from './util';
import { collage, range } from './outfits';

/** The item is in the outfit, or can be worn in the place of one of its items. */
const goes = (o: any, p: any) => o.slots.some((s: any) => s.piece_id === p.id) || (o.alternatives || []).some((a: any) => a.piece_id === p.id);
const phone = matchMedia('(max-width: 600px)');

export class WardrobeStart extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, pieces: { state: true }, outfits: { state: true }, cat: { state: true }, season: { state: true }, q: { state: true }, find: { state: true } };
  declare pieces: any[] | undefined; declare outfits: any[] | undefined; declare cat: string; declare season: string; declare q: string; declare find: boolean;
  static styles = [...WardrobeElement.styles, wardrobeStyles, css`
    button { font: inherit; color: inherit; } button:focus-visible, a:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; }
    .page { gap: 10px; } input.q { width: 260px; border-radius: var(--radius-full); padding: 9px 16px; }
    .line { display: flex; gap: 14px; overflow-x: auto; scrollbar-width: none; padding: 4px; margin: 0 -4px; overscroll-behavior-x: contain; }
    .cats { gap: 9px; flex: none; }
    .cat { flex: none; display: flex; align-items: center; gap: 9px; border: 0; cursor: pointer; padding: 5px 15px 5px 5px; border-radius: 28px; background: var(--surface); font-size: 14px; font-weight: 600; }
    .cat i { width: 42px; height: 42px; border-radius: 50%; overflow: hidden; background: var(--surface-2); display: grid; place-items: center; color: var(--text-3); }
    .cat img, .ph img { width: 100%; height: 100%; object-fit: cover; display: block; } .cat em { font-style: normal; font-weight: 450; opacity: .7; }
    .cat[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); }
    .k { flex: none; padding: 0; border: 0; background: none; text-align: left; text-decoration: none; color: inherit; cursor: pointer; align-self: start; width: clamp(104px, 12.4vh, 166px); }
    .k .ph { border-radius: var(--radius-lg); overflow: hidden; background: var(--surface-2); color: var(--text-3); display: grid; place-items: center; aspect-ratio: 1; }
    .k .br, .k .nm { display: block; margin: 0 3px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .k .br { margin-top: 6px; font-weight: 700; font-size: 14px; }
    .k .nm { font-size: 13px; color: var(--text-2); } .k .ph + .nm { margin-top: 6px; } .k.off .ph { opacity: .5; }
    .k[aria-pressed=true] .ph { box-shadow: 0 0 0 3px var(--accent); } .k[aria-pressed=true] .br { color: var(--accent); }
    .o { width: clamp(122px, 14.4vh, 250px); } .o .ph { aspect-ratio: 3 / 4; }
    /* A mouse cannot slide a row: two arrows, only where something is out of sight. */
    .rw { position: relative; min-width: 0; } .rw > .go { display: none; position: absolute; z-index: 1; top: 50%; translate: 0 -50%; width: 40px; height: 40px; border-radius: 50%; border: 1px solid var(--border); background: var(--surface-float, var(--surface)); box-shadow: var(--shadow-2); cursor: pointer; place-items: center; }
    .go.l { left: -8px; } .go.r { right: -8px; } @media (hover: hover) and (min-width: 601px) { .rw[data-l] > .l, .rw[data-r] > .r { display: grid; } }
    .hd { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; min-height: 38px; } .hd h2 { font-size: 17px; } .hd h2 span { font-weight: 450; }
    .more { color: var(--accent); font-size: 13.5px; font-weight: 600; }
    .note { margin: 0; color: var(--text-2); font-size: 14px; }
    @media (max-width: 600px) {
      input.q { width: 100%; box-sizing: border-box; font-size: 16px; }
      .rw:has(> .cats) { position: sticky; top: 0; z-index: 2; } .cats { gap: 4px; background: linear-gradient(var(--bg) 75%, transparent); margin: 0 -12px; padding: 8px 12px; }
      .cat { flex-direction: column; gap: 5px; width: 76px; padding: 0; background: none; font-size: 12.5px; line-height: 1.2; text-align: center; }
      .cat i { width: 60px; height: 60px; border-radius: 20px; } .cat[aria-pressed=true] { background: none; color: var(--accent); } .cat[aria-pressed=true] i { box-shadow: 0 0 0 3px var(--accent); }
      .items, .outs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 12px; }
      .k { width: auto; } .k .ph { aspect-ratio: 4 / 5; } .o .ph { aspect-ratio: 3 / 4; } .k .nm { white-space: normal; }
      .outs .k:only-child { grid-column: 1 / -1; }
    }
  `];
  private small = () => this.requestUpdate();
  constructor() { super(); this.pieces = undefined; this.outfits = undefined; this.cat = ''; this.season = ''; this.q = ''; this.find = false; }
  connectedCallback() { super.connectedCallback(); phone.addEventListener('change', this.small); }
  disconnectedCallback() { super.disconnectedCallback(); phone.removeEventListener('change', this.small); }

  /** Choosing changes only the address: what is loaded stays, and «back» from an outfit finds the same choice. */
  willUpdate() { /* the lists do not depend on the address */ }
  protected async load() {
    const [p, o] = await Promise.all([
      this.host.api('GET', `${API}/pieces`, { query: { status: 'active,laundry,lent,stored,to_repair', limit: 1000, sort: 'name' } }),
      this.host.api('GET', `${API}/outfits`, { query: { limit: 1000, sort: 'favorites' } })]);
    this.pieces = p.ok ? p.data.items : this.pieces ?? [];
    this.outfits = o.ok ? o.data.items : this.outfits ?? [];
    const at = this.pieces!.find(x => x.id === this.ctx?.query?.piece);
    if (at && !this.cat) this.cat = group(at);
    if (at) this.host.here?.(named(at), { piece_id: at.id, piece: named(at) });
  }
  private choose(p?: any) {
    this.host.navigate('start', p ? { piece: p.id } : {});
    if (p) this.host.here?.(named(p), { piece_id: p.id, piece: named(p) });
  }

  private row(kind: string, body: unknown) {
    const go = (d: number) => (e: Event) => { const l = (e.currentTarget as HTMLElement).parentElement!.querySelector('.line')!; l.scrollBy({ left: d * l.clientWidth * .8, behavior: 'smooth' }); };
    return html`<div class="rw"><div class="line ${kind}" @scroll=${(e: Event) => this.edges(e.currentTarget as HTMLElement)}>${body}</div>
      <button class="go l" tabindex="-1" aria-label=${tr('Previous')} @click=${go(-1)}><hxk-icon name="chevron-left" size="18"></hxk-icon></button>
      <button class="go r" tabindex="-1" aria-label=${tr('Next')} @click=${go(1)}><hxk-icon name="chevron-right" size="18"></hxk-icon></button></div>`;
  }
  private edges(l: HTMLElement) {
    l.parentElement!.toggleAttribute('data-l', l.scrollLeft > 4); l.parentElement!.toggleAttribute('data-r', l.scrollLeft + l.clientWidth < l.scrollWidth - 4);
  }
  updated() { this.renderRoot.querySelectorAll<HTMLElement>('.rw > .line').forEach(l => this.edges(l)); }

  private card(o: any) {
    const sub = !o.complete ? tr('to review') : !o.available ? tr('not available') : range(o.weather);
    return html`<a class="k o" href=${this.host.link('outfit/' + o.id)} @click=${open(this.host, 'outfit/' + o.id)}>
      <div class="ph">${collage(this.host, o, 'medium')}</div><span class="br">${o.name}</span><span class="nm">${sub || plural(o.pieces.length, 'garment', 'garments')}</span></a>`;
  }
  /** The outfits of an item; for an item in none, those of the same model in another colour, and why. */
  private of(p: any) {
    const own = this.outfits!.filter(o => goes(o, p));
    const key = (x: any) => norm(`${x.brand || ''}|${x.model}`);
    const twins = p.model && !own.length ? this.pieces!.filter(x => x.id !== p.id && x.model && key(x) === key(p)) : [];
    const list = own.length ? own : this.outfits!.filter(o => twins.some(x => goes(o, x)));
    return { list, note: own.length ? nothing : html`<p class="note">${list.length ? tr('The same model in another colour goes with these: put yours there too') : tr('No outfit uses «{0}» yet.', named(p))}
      ${list.length ? nothing : html` <button class="link" @click=${() => this.host.navigate('outfit', { con: p.id })}>${tr('Create one')}</button>`}</p>` };
  }
  private page(p: any) { return html`<a class="more" href=${this.host.link('items/' + p.id)} @click=${open(this.host, 'items/' + p.id)}>${tr('Details of the item')}</a>`; }
  private others(list: any[]) {
    const now = this.season || this.m?.season || '', rest = this.outfits!.filter(o => !list.includes(o) && (!o.seasons?.length || o.seasons.includes(now)));
    return html`<div class="hd"><h2>${tr('Other outfits')}</h2><div class="chips">${Object.entries(this.m?.seasons ?? {}).map(([k, v]) => html`<button class="chip soft" aria-pressed=${now === k} @click=${() => (this.season = k)}>${v}</button>`)}</div></div>
      ${rest.length ? this.row('outs', rest.map(o => this.card(o))) : html`<p class="note">${tr('No outfit here.')}</p>`}`;
  }

  render() {
    if (!this.pieces || !this.outfits) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (!this.pieces.length && this.host.missing?.()) return html`<div class="page"><hxk-state kind="empty"></hxk-state></div>`;
    if (!this.pieces.length) return html`<div class="page"><hxk-hero kicker=${tr('Wardrobe')} heading=${tr('The wardrobe is still empty.')}></hxk-hero>
      <hxk-empty icon="shirt" example=${tr('I bought a blue linen shirt')}>${tr('«Add» and take a photo, it takes a few seconds.')}
        <hxk-button slot="action" variant="primary" icon="plus" @click=${() => this.host.navigate('pieces', { new: '1' })}>${tr('Add items')}</hxk-button></hxk-empty></div>`;
    const cats = (this.m?.vocabularies.category ?? []).map(c => ({ c, in: this.pieces!.filter(x => group(x) === c.key) })).filter(x => x.in.length);
    const words = norm(this.q).split(/\s+/).filter(Boolean);
    const shown = words.length ? this.pieces.filter(x => { const t = norm([named(x), x.model, x.category_label, x.subcategory_label, ...(x.colors || []).map((c: any) => c.name)].join(' ')); return words.every(w => t.includes(w)); })
      : cats.find(x => x.c.key === this.cat)?.in ?? this.pieces;
    const asked = this.pieces.find(x => x.id === this.ctx?.query?.piece);
    const p = asked ?? (phone.matches ? undefined : shown.find(x => this.outfits!.some(o => goes(o, x))) ?? shown[0]);
    const mine = p ? this.of(p) : undefined;
    const input = html`<input class="in q" type="search" aria-label=${tr('Search an item')} placeholder=${tr('Brand, colour or word')} .value=${this.q} @input=${(e: any) => (this.q = e.target.value)}>`;
    const heading = mine && html`${plural(mine.list.length, 'outfit', 'outfits')} <span>${tr('with {0}', named(p))}</span>`;
    return html`<div class="page">
      <hxk-page-head heading=${tr('Which item do you start from?')}>${phone.matches ? html`<hxk-button variant="ghost" icon="search" title=${tr('Search an item')} @click=${() => { this.find = !this.find; this.q = ''; }}></hxk-button>` : input}</hxk-page-head>
      ${phone.matches && this.find ? input : nothing}
      ${this.row('cats', html`
        <button class="cat" aria-pressed=${!this.cat && !this.q} @click=${() => { this.cat = ''; this.q = ''; }}><i><hxk-icon name="grid" size="20"></hxk-icon></i><span>${tr('Everything')} <em>${this.pieces.length}</em></span></button>
        ${cats.map(({ c, in: list }) => html`<button class="cat" aria-pressed=${this.cat === c.key && !this.q} @click=${() => { this.cat = c.key; this.q = ''; }}><i>${img(this.host, picture(c, this.pieces!), '')}</i><span>${c.label} <em>${list.length}</em></span></button>`)}
        <button class="cat" @click=${() => this.host.navigate('vocabularies')}><i><hxk-icon name="edit" size="18"></hxk-icon></i><span>${tr('Edit')}</span></button>`)}
      ${this.row('items', html`${shown.map(x => html`<button class="k ${x.status === 'active' ? '' : 'off'}" aria-pressed=${x.id === p?.id} title=${x.status === 'active' ? named(x) : `${named(x)} · ${x.status_label}`} @click=${() => this.choose(x)}>
        <div class="ph">${img(this.host, x.photos?.[0], '', 'medium')}</div>${branded(x)}</button>`)}${shown.length ? nothing : html`<p class="note">${tr('No item here.')}</p>`}`)}
      ${!mine || phone.matches ? nothing : html`<div class="hd"><h2>${heading}</h2>${this.page(p)}</div>${mine.note}
        ${mine.list.length ? this.row('outs', mine.list.map(o => this.card(o))) : nothing}${this.others(mine.list)}`}
      <hxk-dialog ?open=${!!mine && phone.matches} heading=${p ? named(p) : ''} @close=${() => this.choose()}>${mine && phone.matches ? html`<div class="col" style="gap:12px">
        <div class="hd"><b>${plural(mine.list.length, 'outfit', 'outfits')}</b>${this.page(p)}</div>${mine.note}<div class="outs">${mine.list.map(o => this.card(o))}</div>${this.others(mine.list)}</div>` : nothing}</hxk-dialog>
    </div>`;
  }
}
