/**
 * <wardrobe-start> — the wardrobe's first page (docs/work/2026-12-22-pages-redesign §3.1): touch an item and see every
 * outfit that uses it, each as its whole picture. Season and occasion are optional; the season filters, the occasion
 * only puts first the outfits made for it: the others stay below, he may wear them all the same.
 */
import { css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, WardrobeElement, img, label, named, norm, vocabOptions, wardrobeStyles } from './util';
import { collage, range } from './outfits';

/** The groups of the picker: the slots worn on the upper body are one group. */
const GROUPS: Array<[string, string[]]> = [['top', ['base', 'top', 'mid', 'onepiece']], ['bottom', ['bottom']], ['shoes', ['shoes']], ['outer', ['outer']], ['accessory', ['accessory']]];

/** The item is in the outfit, or can be worn in the place of one of its items. */
const goes = (o: any, p: any) => o.slots.some((s: any) => s.piece_id === p.id) || (o.alternatives || []).some((a: any) => a.piece_id === p.id);

export class WardrobeStart extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, pieces: { state: true }, outfits: { state: true } };
  declare pieces: any[] | undefined; declare outfits: any[] | undefined;
  static styles = [...WardrobeElement.styles, wardrobeStyles, talkStyles, css`
    .split { display: grid; grid-template-columns: 246px minmax(0, 1fr); gap: 18px; align-items: start; }
    .pick { padding: 12px; } .pick h2 { font-size: 13px; color: var(--text-2); margin: 14px 2px 7px; } .pick h2:first-child { margin-top: 0; }
    .g { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }
    .p { padding: 0; border: 0; border-radius: 12px; overflow: hidden; aspect-ratio: 1; cursor: pointer; background: var(--surface-2); color: var(--text-3); display: grid; place-items: center; }
    .p img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .p:hover { box-shadow: 0 0 0 2px var(--border-strong); } .p[aria-pressed=true] { box-shadow: 0 0 0 3px var(--accent); } .p.off { opacity: .5; }
    .p:focus-visible, .o:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; }
    .f { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 9px; } .f span { width: 74px; color: var(--text-3); font-size: 13px; }
    .os { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 13px; margin-top: 14px; }
    .o { padding: 7px 7px 11px; text-align: left; font: inherit; color: inherit; cursor: pointer; border-radius: var(--radius-xl); }
    .o:hover { border-color: var(--border-strong); }
    .o .ph { aspect-ratio: 3 / 4; border-radius: calc(var(--radius-xl) - 6px); overflow: hidden; background: var(--surface-2); display: grid; place-items: center; color: var(--text-3); }
    .o .ph > img { width: 100%; height: 100%; object-fit: cover; }
    .o b { display: block; margin: 9px 6px 1px; font-size: 14.5px; font-weight: 600; } .o small { display: block; margin: 0 6px; color: var(--text-3); font-size: 12.5px; }
    .also { margin: 22px 2px 0; font-size: 15px; font-weight: 600; }
    @media (max-width: 860px) {
      .split { grid-template-columns: minmax(0, 1fr); gap: 12px; }
      .pick { display: flex; gap: 7px; overflow-x: auto; padding: 4px; margin: 0 -4px; background: none; border: 0; scrollbar-width: none; }
      .pick h2 { display: none; } .g { display: contents; } .p { width: 58px; flex: none; }
      .f { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin: 0 -12px 8px; padding: 0 12px; } .f span { display: none; } .f .chip { flex: none; }
    }
    @media (max-width: 560px) { .os { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; margin-top: 8px; } }
  `];
  constructor() { super(); this.pieces = undefined; this.outfits = undefined; }

  /** Choosing changes only the address: what is loaded stays, and «back» from an outfit finds the same choice. */
  willUpdate() { /* the lists do not depend on the address */ }
  protected async load() {
    const [p, o] = await Promise.all([
      this.host.api('GET', `${API}/pieces`, { query: { status: 'active,laundry,lent,stored,to_repair', limit: 1000, sort: 'name' } }),
      this.host.api('GET', `${API}/outfits`, { query: { limit: 1000, sort: 'favorites' } })]);
    this.pieces = p.ok ? p.data.items : this.pieces ?? [];
    this.outfits = o.ok ? o.data.items : this.outfits ?? [];
  }
  private choose(k: 'piece' | 'season' | 'occasion', v: string) {
    const q: Record<string, string> = { ...(this.ctx?.query ?? {}) };
    if (!v || q[k] === v) delete q[k]; else q[k] = v;
    this.host.navigate('start', q);
  }

  private card(o: any) {
    const sub = !o.complete ? tr('to review') : !o.available ? tr('not available') : range(o.weather);
    return html`<button class="card o" @click=${() => this.host.navigate('outfit/' + o.id)}>
      <span class="ph">${collage(this.host, o, 'medium')}</span><b class="truncate">${o.name}</b><small>${sub || plural(o.pieces.length, 'garment', 'garments')}</small></button>`;
  }

  render() {
    const m = this.m, { piece = '', season = '', occasion = '' } = this.ctx?.query ?? {};
    if (!this.pieces || !this.outfits) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (!this.pieces.length && this.host.missing?.()) return html`<div class="page"><hxk-state kind="empty"></hxk-state></div>`;
    if (!this.pieces.length) return html`<div class="page"><hxk-hero kicker=${tr('Wardrobe')} heading=${tr('The wardrobe is still empty.')}></hxk-hero>
      <hxk-empty icon="shirt" example=${tr('I bought a blue linen shirt')}>${tr('«Add» and take a photo, it takes a few seconds.')}
        <hxk-button slot="action" variant="primary" icon="plus" @click=${() => this.host.navigate('pieces', { new: '1' })}>${tr('Add items')}</hxk-button></hxk-empty></div>`;
    const p = this.pieces.find(x => x.id === piece);
    const found = this.outfits.filter(o => (!p || goes(o, p)) && (!season || o.seasons?.includes(season)));
    const made = occasion ? found.filter(o => o.occasions?.includes(occasion)) : found;
    const also = occasion ? found.filter(o => !o.occasions?.includes(occasion)) : [];
    const key = (x: any) => norm(`${x.brand || ''}|${x.model}`);
    const twins = p?.model && !found.length ? this.pieces.filter(x => x.id !== p.id && x.model && key(x) === key(p)) : [];
    const same = this.outfits.filter(o => twins.some(x => goes(o, x)) && (!season || o.seasons?.includes(season)));
    const count = plural(found.length, 'outfit', 'outfits');
    const heading = !this.outfits.length && this.host.missing?.() ? tr('Your outfits are not on this device yet.') : !this.outfits.length ? tr('No outfit saved yet.') : !p ? tr('Which item do you start from?')
      : found.length ? tr('With «{0}» you have {1}.', named(p), count) : season ? tr('With «{0}» there is nothing for this season.', named(p)) : tr('No outfit uses «{0}» yet.', named(p));
    const sub = occasion && found.length ? (made.length ? tr('{0} made for «{1}», the others you can wear all the same.', made.length, label(m, 'occasion', occasion)) : tr('None was made for «{0}», but you can wear them all the same.', label(m, 'occasion', occasion)))
      : p ? tr('Touch it again to see them all.') : tr('Touch it and I show you every outfit that uses it.');
    const bySlot = (slots: string[]) => this.pieces!.filter(x => slots.includes(x.kind === 'accessory' ? 'accessory' : x.kind === 'shoes' ? 'shoes' : x.slot));
    return html`<div class="page">
      <hxk-hero kicker=${tr('Wardrobe')} heading=${heading} sub=${sub}>
        ${p && !found.length ? html`<hxk-button variant="primary" icon="plus" @click=${() => this.host.navigate('outfit', { con: p.id })}>${tr('Create one')}</hxk-button>` : nothing}</hxk-hero>
      <div class="split">
        <div class="card pick" role="group" aria-label=${tr('Items')}>${GROUPS.map(([key, slots]) => { const list = bySlot(slots); return list.length ? html`
          <h2>${m?.slots[key]}</h2><div class="g">${list.map(x => html`<button class="p ${x.status === 'active' ? '' : 'off'}" aria-pressed=${x.id === piece} aria-label=${named(x)}
            title=${x.status === 'active' ? named(x) : `${named(x)} · ${x.status_label}`} @click=${() => this.choose('piece', x.id)}>${img(this.host, x.photos?.[0], '')}</button>`)}</div>` : nothing; })}</div>
        <div>
          <div class="f"><span>${tr('Season')}</span>
            <button class="chip" aria-pressed=${!season} @click=${() => this.choose('season', '')}>${tr('All')}</button>
            ${Object.entries(m?.seasons ?? {}).map(([k, v]) => html`<button class="chip" aria-pressed=${season === k} @click=${() => this.choose('season', k)}>${v}</button>`)}</div>
          <div class="f"><span>${tr('Occasion')}</span>
            <button class="chip" aria-pressed=${!occasion} @click=${() => this.choose('occasion', '')}>${tr('alt::Any')}</button>
            ${vocabOptions(m, 'occasion').filter(v => v.key === occasion || this.outfits!.some(o => o.occasions?.includes(v.key))).map(v => html`<button class="chip" aria-pressed=${occasion === v.key} @click=${() => this.choose('occasion', v.key)}>${v.label}</button>`)}</div>
          <div class="os">${made.map(o => this.card(o))}</div>
          ${same.length ? html`<h2 class="also">${tr('The same model in another colour goes with these: put yours there too')}</h2><div class="os">${same.map(o => this.card(o))}</div>` : nothing}
          ${also.length ? html`<h2 class="also">${tr('Made for something else, but you can wear them all the same')}</h2><div class="os">${also.map(o => this.card(o))}</div>` : nothing}
        </div>
      </div>
<<<<<<< HEAD
      <hxk-say placeholder=${tr('Tonight I eat out and it is 6 degrees…')} .hints=${{ ...(p ? { piece: named(p) } : {}), ...(season ? { season } : {}), ...(occasion ? { occasion } : {}) }}></hxk-say>
=======
      <hxk-say about=${p?.name || ''} placeholder=${tr('Tonight I eat out and it is 6 degrees…')} .hints=${{ ...(p ? { piece: p.name } : {}), ...(season ? { season } : {}), ...(occasion ? { occasion } : {}) }}></hxk-say>
>>>>>>> 6bbdb30676b23fb9d877d0d6812d69c067663134
    </div>`;
  }
}
