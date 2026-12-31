/** What the owner looks for: the sentence with the coloured words, the window that changes it, the side bar of the space. */
import { HestiaElement, LitElement, css, html, kitStyles, plural, tokens, tr } from '@hestia/webui-sdk';
import type { HestiaHost, SideItem } from '@hestia/webui-sdk';
import { Overview, Wish, money } from './shared';

export const MUST: [string, string, string][] = [       // value, on the button, in the sentence
  ['balcony', tr('Balcony or terrace'), tr('with a balcony')], ['lift', tr('Lift'), tr('with a lift')],
  ['parking', tr('Garage or parking space'), tr('with a place for the car')], ['upstairs', tr('Not on the ground floor'), tr('not on the ground floor')],
];
export const isSet = (w: Wish) => !!(w.towns.length || w.price_max || w.rooms_min || w.surface_min || w.must.length);

/** The coloured words of the sentence, in the order one says them. */
export function spoken(w: Wish): string[] {
  const towns = w.towns.length > 1 ? tr('{0} or {1}', w.towns.slice(0, -1).join(', '), w.towns.at(-1)!) : w.towns[0];
  return [w.rooms_min ? tr('at least {0}', plural(w.rooms_min, 'room', 'rooms')) : '', w.price_max ? tr('up to {0}', money(w.price_max)) : '', towns ? tr('house::in {0}', towns) : '',
    w.surface_min ? tr('at least {0}', `${w.surface_min} m²`) : '', ...MUST.filter(([k]) => w.must.includes(k)).map(([, , words]) => words)].filter(Boolean);
}

/** The side bar of the space, the same on every page of it. */
export function houseSide(host: HestiaHost, o: Overview, here: string, changeWish: () => void) {
  const item = (label: string, icon: string, flag: string, count: number): SideItem => ({ label, icon, count, page: 'houses', query: flag ? { flag } : {}, active: here === (flag || 'todo') });
  host.side?.([
    { items: [item(tr('To evaluate'), 'home', '', o.todo), item(tr('Favourites'), 'heart', 'favorite', o.favorite), item(tr('Visits'), 'calendar', 'visit', o.visit),
      ...(o.outside || here === 'outside' ? [item(tr('Not what you look for'), 'filter', 'outside', o.outside)] : []), item(tr('f.pl::Discarded'), 'eye-off', 'discarded', o.discarded),
      ...(o.to_complete || here === 'to_complete' ? [item(tr('To complete'), 'edit', 'to_complete', o.to_complete)] : [])] },
    { label: tr('To decide'), items: [{ label: tr('Prices of the area'), icon: 'chart', page: 'stats', active: here === 'stats' }, { label: tr('What you look for'), icon: 'edit', run: changeWish }] },
  ]);
}

/** `<scout-wish>`: the window with everything the owner can ask of a house. Events `saved` (the new overview), `close`. */
export class ScoutWish extends LitElement {
  static properties = { host: { attribute: false }, open: { type: Boolean }, wish: { attribute: false }, d: { state: true }, busy: { state: true } };
  declare host: HestiaHost; declare open: boolean; declare wish: Wish | null; declare d: { towns: string; price: string; rooms: number; m2: string; must: string[] }; declare busy: boolean;
  static styles = [tokens, kitStyles, css`
    .f { display: grid; gap: 16px; } label { display: grid; gap: 6px; font-weight: 600; font-size: 14.5px; } label small, .k small { font-weight: 400; color: var(--text-3); font-size: 13px; }
    input { height: 42px; font-size: 16px; width: 100%; box-sizing: border-box; } .two { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
    .k { font-weight: 600; font-size: 14.5px; margin-bottom: 7px; } .c { display: flex; flex-wrap: wrap; gap: 7px; }
    .c button { font: inherit; font-size: 14px; min-height: 38px; padding: 0 15px; border-radius: 99px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); cursor: pointer; }
    .c button[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); } .c button:focus-visible { outline: 3px solid var(--focus-ring); }
  `];
  constructor() { super(); this.open = false; this.wish = null; this.busy = false; this.d = { towns: '', price: '', rooms: 0, m2: '', must: [] }; }
  willUpdate(ch: Map<string, unknown>) {
    if (ch.has('open') && this.open && this.wish) { const w = this.wish; this.d = { towns: w.towns.join(', '), price: w.price_max ? String(w.price_max) : '', rooms: w.rooms_min, m2: w.surface_min ? String(w.surface_min) : '', must: [...w.must] }; }
  }
  private put(p: Partial<ScoutWish['d']>) { this.d = { ...this.d, ...p }; }
  /** «270.000 €» or «270 000»: only the digits count. */
  private digits(s: string) { return Number(s.replace(/\D/g, '')) || 0; }
  private async save() {
    const d = this.d;
    this.busy = true;
    const r = await this.host.api<Overview>('PUT', '/api/ui/wish', { body: { towns: d.towns.split(/[,;\n]/).map(x => x.trim()).filter(Boolean), price_max: this.digits(d.price), rooms_min: d.rooms, surface_min: this.digits(d.m2), must: d.must } });
    this.busy = false;
    if (!r.ok) { this.host.toast(r.error || tr("I couldn't save"), 'danger'); return; }
    this.dispatchEvent(new CustomEvent('saved', { detail: r.data }));
    this.host.toast(isSet(r.data.wish) ? tr("All right: when one like this comes out, I'll tell you.") : tr('All right, I show you every house.'), 'success');
  }
  render() {
    const d = this.d, flip = (k: string) => d.must.includes(k) ? d.must.filter(x => x !== k) : [...d.must, k];
    return html`<hxk-dialog ?open=${this.open} heading=${tr('What you look for')} @close=${() => this.dispatchEvent(new CustomEvent('close'))}>
      <div class="f">
        <label>${tr('Where')}<input .value=${d.towns} placeholder=${tr('Milan, Monza')} @input=${(e: any) => this.put({ towns: e.target.value })}><small>${tr('Towns or quarters, with a comma between them. Empty: anywhere.')}</small></label>
        <div class="two"><label>${tr('Up to how much')}<input inputmode="numeric" .value=${d.price ? money(this.digits(d.price)) : ''} placeholder="€" @change=${(e: any) => this.put({ price: e.target.value })}></label>
          <label>${tr('At least how large')}<input inputmode="numeric" .value=${d.m2 ? `${this.digits(d.m2)} m²` : ''} placeholder="m²" @change=${(e: any) => this.put({ m2: e.target.value.replace('m²', '') })}></label></div>
        <div><div class="k">${tr('At least how many rooms')}</div><div class="c">${[0, 1, 2, 3, 4, 5].map(n => html`<button aria-pressed=${d.rooms === n} @click=${() => this.put({ rooms: n })}>${n || tr('house::Any')}</button>`)}</div></div>
        <div><div class="k">${tr('Better if it has')} <small>${tr('these come first, the others are not hidden')}</small></div><div class="c">${MUST.map(([k, l]) => html`<button aria-pressed=${d.must.includes(k)} @click=${() => this.put({ must: flip(k) })}>${l}</button>`)}</div></div>
      </div>
      <hxk-button slot="footer" @click=${() => this.dispatchEvent(new CustomEvent('close'))}>${tr('Cancel')}</hxk-button>
      <hxk-button slot="footer" variant="primary" ?loading=${this.busy} @click=${() => this.save()}>${tr('Save')}</hxk-button></hxk-dialog>`;
  }
}

/** The numbers every page of the space needs; null when the module does not answer. */
export async function overview(el: HestiaElement): Promise<Overview | null> {
  const r = await el.host.api<Overview>('GET', '/api/ui/overview');
  return r.ok ? r.data : null;
}
