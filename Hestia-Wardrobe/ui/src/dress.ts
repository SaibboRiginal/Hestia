/**
 * <wardrobe-dress> — «Get dressed» (docs/work/2026-12-24-day-in-one-tap §3.4): three ideas for the weather of today, one scrolls
 * sideways and says «I wear this». Already dressed: what is on, and the way back.
 */
import { css, html, nothing, talkStyles, tapStyles, tr } from '@hestia/webui-sdk';
import { API, WardrobeElement, call, img, localDay, photo, wardrobeStyles } from './util';

export class WardrobeDress extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, d: { state: true }, busy: { state: true }, other: { state: true } };
  declare d: any; declare busy: string; declare other: boolean;
  static styles = [...WardrobeElement.styles, wardrobeStyles, talkStyles, tapStyles, css`
    .row3 { display: flex; gap: 14px; overflow-x: auto; scroll-snap-type: x mandatory; scrollbar-width: none; margin: 0 -24px; padding: 2px 24px 8px; } .row3::-webkit-scrollbar { display: none; }
    .idea { flex: 0 0 min(76%, 330px); scroll-snap-align: center; display: flex; flex-direction: column; border-radius: 26px; overflow: hidden; background: var(--surface); border: 1px solid var(--border); box-shadow: var(--shadow-1); }
    @media (min-width: 720px) { .idea { flex-basis: calc((100% - 28px) / 3); } }
    .ph { position: relative; aspect-ratio: 3 / 4; max-height: 54dvh; background: var(--surface-2); color: var(--text-3); display: grid; border: 0; padding: 0; cursor: pointer; width: 100%; } .ph > img { width: 100%; height: 100%; object-fit: cover; position: absolute; inset: 0; }
    .mix { position: absolute; inset: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 3px; } .mix > span { display: grid; place-items: center; overflow: hidden; position: relative; background: var(--surface-2); } .mix img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
    .in2 { padding: 13px 15px 15px; display: flex; flex-direction: column; gap: 10px; flex: 1; } .in2 b { font-size: 16.5px; line-height: 1.25; } .in2 small { display: block; color: var(--text-2); font-size: 14px; margin-top: 2px; } .in2 .tap { margin-top: auto; }
    .on { display: grid; grid-template-columns: minmax(0, 300px) minmax(0, 1fr); gap: 22px; align-items: center; } .on .ph { border-radius: 26px; overflow: hidden; } .on .ok { display: inline-flex; align-items: center; gap: 8px; color: var(--success); font-weight: 600; font-size: 16px; } .on b { display: block; font-size: 21px; margin: 6px 0 16px; line-height: 1.25; } .on .col { gap: 10px; }
    @media (max-width: 860px) { .row3 { margin: 0 -12px; padding: 2px 12px 8px; } } @media (max-width: 560px) { .on { grid-template-columns: minmax(0, 1fr); gap: 14px; } .on .ph { aspect-ratio: 1; } .on b { margin-bottom: 10px; } }`];
  constructor() { super(); this.d = undefined; this.busy = ''; this.other = false; }
  protected async load() {
    const r = await this.host.api('GET', `${API}/dress`);
    if (r.ok) this.d = r.data; else this.d ??= null;
  }
  /** The day with what he put on, or took off, without network. */
  private get seen(): any {
    if (!this.d) return this.d;
    let worn = this.d.date && this.d.date !== localDay() ? null : this.d.worn;                 // the copy of yesterday
    for (const w of this.host.waiting?.() ?? []) {
      const b = w.body ?? {}, gone = w.method === 'DELETE' && /\/wears\/([^/]+)$/.exec(w.path)?.[1];
      if (gone) { if (worn && String(worn.id) === decodeURIComponent(gone)) worn = null; continue; }
      if (w.method !== 'POST' || !w.path.endsWith('/wears') || new Date(w.at).toDateString() !== new Date().toDateString()) continue;
      const i = this.d.items.find((x: any) => b.outfit_id ? x.outfit_id === b.outfit_id : b.piece_ids && !x.outfit_id && x.slots.map((s: any) => s.piece_id).join() === b.piece_ids.join());
      if (i) worn = { photo: i.photo, pieces: i.pieces, outfit_id: i.outfit_id, outfit_name: i.saved ? i.name : '', label: (i.pieces ?? []).map((p: any) => p.name).join(', ') };
    }
    return { ...this.d, worn };
  }
  private async wear(i: any) {
    this.busy = i.key;
    const r = await call(this.host, 'POST', '/wears', i.outfit_id ? { outfit_id: i.outfit_id } : { piece_ids: i.slots.map((s: any) => s.piece_id) });
    if (r.ok) { this.other = false; await this.load(); this.host.toast(r.data.label || tr('Marked'), 'success', { label: tr('Undo'), run: () => this.off(r.data.id) }); }
    if (r.status === 202) this.other = false;                               // it waits on the device: `seen` has it on
    this.busy = '';
  }
  private async off(id: string) { const r = await call(this.host, 'DELETE', `/wears/${id}`); if (r.ok) await this.load(); else this.requestUpdate(); }
  private picture(i: any) {
    if (i.photo) return html`<img src=${photo(this.host, i.photo, 'medium')} alt="" @error=${(e: Event) => ((e.target as HTMLElement).hidden = true)} @load=${(e: Event) => ((e.target as HTMLElement).hidden = false)}>`;
    return html`<span class="mix">${(i.pieces ?? []).slice(0, 4).map((p: any) => html`<span>${img(this.host, p.photo, '')}</span>`)}</span>`;
  }
  private open(i: any) { if (i.outfit_id) this.host.navigate('outfit/' + i.outfit_id); else if (i.pieces?.[0]) this.host.navigate('items/' + i.pieces[0].id); }
  private ways() {
    return html`<div class="picks" role="group"><button class="pickb" aria-pressed="true">${tr('My ideas for you')}</button>
      <button class="pickb" @click=${() => this.host.navigate('start')}>${tr('I start from an item')}</button><button class="pickb" @click=${() => this.host.navigate('outfit')}>${tr('All outfits')}</button></div>`;
  }
  render() {
    const d = this.seen;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const on = d.worn && !this.other ? d.worn : null, n = d.items.length;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Get dressed')} heading=${on ? tr("You're all set.") : n ? (d.degrees ? tr('{0}. What do you put on?', d.degrees) : tr('What do you put on?')) : tr('No idea with what is clean.')} sub=${on || n ? '' : d.hint || ''}></hxk-hero>
      ${on ? html`<div class="on"><button class="ph" @click=${() => on.outfit_id && this.host.navigate('outfit/' + on.outfit_id)}>${this.picture(on)}</button>
          <div class="col"><div><span class="ok"><hxk-icon name="check-circle" size="20"></hxk-icon>${tr('Today you wear')}</span><b>${on.outfit_name || String(on.label || '')}</b></div>
            <button class="tap" @click=${() => (this.other = true)}>${tr('I changed')}</button><button class="tap" ?hidden=${!on.id} @click=${() => this.off(on.id)}>${tr('I am not wearing it')}</button></div></div>`
        : html`${this.ways()}${n ? html`<div class="row3">${d.items.map((i: any, k: number) => html`<article class="idea"><button class="ph" aria-label=${tr('Open')} @click=${() => this.open(i)}>${this.picture(i)}</button>
            <div class="in2"><span><b>${i.saved ? i.name : tr('Idea {0}', k + 1)}</b><small>${i.saved ? (i.reasons ?? []).slice(0, 2).join(' · ') : i.pieces.map((p: any) => p.name).join(', ')}</small></span>
              <button class="tap main" ?disabled=${!!this.busy} @click=${() => this.wear(i)}>${this.busy === i.key ? tr('One moment…') : tr('I wear this')}</button></div></article>`)}</div>`
          : html`<div class="big"><button class="tap main" @click=${() => this.host.navigate('pieces', { new: '1' })}>${tr('Add items')}</button><button class="tap" @click=${() => this.host.navigate('what-to-wear')}>${tr('Choose the occasion')}</button></div>`}`}
      <hxk-say placeholder=${tr('Tonight I eat out and it is 6 degrees…')} .hints=${{ page: 'get dressed' }}></hxk-say></div>`;
  }
}
