/** `<scout-pins>`: the owner's own places on the map (docs/work/2026-12-31-all-listing-data §8). Add, change, take away:
 *  an icon, a name and an address, or a point touched on the map. Events `saved` (the new list), `touch-map`, `close`. */
import { LitElement, css, html, kitStyles, nothing, tokens, tr } from '@hestia/webui-sdk';
import type { HestiaHost } from '@hestia/webui-sdk';
import { Pin } from './shared';

type Draft = { id: string; name: string; icon: string; address: string; lat: number | null; lon: number | null };
const NEW: Draft = { id: '', name: '', icon: '', address: '', lat: null, lon: null };

export class ScoutPins extends LitElement {
  static properties = { host: { attribute: false }, pins: { attribute: false }, icons: { attribute: false }, open: { type: Boolean }, pin: {}, spot: { attribute: false }, d: { state: true }, busy: { state: true } };
  declare host: HestiaHost; declare pins: Pin[]; declare icons: string[]; declare open: boolean;
  /** The pin to open at once (touched on the map) and the point just touched for the one being written. */
  declare pin: string; declare spot: { lat: number; lon: number } | null;
  declare d: Draft | null; declare busy: boolean;
  static styles = [tokens, kitStyles, css`
    .f, .l { display: grid; gap: 14px; } .l { gap: 8px; } p { margin: 0; color: var(--text-2); font-size: 14px; line-height: 1.5; }
    label { display: grid; gap: 6px; font-weight: 600; font-size: 14.5px; } input { height: 42px; font-size: 16px; width: 100%; box-sizing: border-box; }
    .r { display: grid; grid-template-columns: 34px minmax(0, 1fr) auto auto; gap: 8px; align-items: center; } .r > span { font-size: 22px; } .r small { display: block; color: var(--text-3); font-weight: 400; overflow-wrap: anywhere; } .r div { font-weight: 600; }
    .c { display: flex; flex-wrap: wrap; gap: 7px; } .c button { width: 44px; height: 44px; font-size: 21px; border-radius: 13px; border: 1px solid var(--border-strong); background: var(--surface); cursor: pointer; } .c input { width: 92px; height: 44px; }
    .c button[aria-pressed=true] { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent); } .c button:focus-visible { outline: 3px solid var(--focus-ring); } .k { font-weight: 600; font-size: 14.5px; margin-bottom: 7px; }
  `];
  constructor() { super(); this.pins = []; this.icons = []; this.open = false; this.pin = ''; this.spot = null; this.d = null; this.busy = false; }
  willUpdate(ch: Map<string, unknown>) {
    if (!ch.has('open') || !this.open) return;
    if (this.spot) this.d = { ...(this.d ?? NEW), ...this.spot, address: '' };
    else if (this.pin) this.edit(this.pins.find(p => p.id === this.pin));
    else if (!this.d?.name && !this.d?.id) this.d = null;
  }
  private edit(p?: Pin) { this.d = p ? { id: p.id, name: p.name, icon: p.icon, address: p.address, lat: null, lon: null } : { ...NEW, icon: this.icons[0] ?? '' }; }
  private put(p: Partial<Draft>) { this.d = { ...this.d!, ...p }; }
  private close() { this.d = null; this.dispatchEvent(new CustomEvent('close')); }
  private async send(method: 'POST' | 'DELETE', path: string, body?: unknown): Promise<boolean> {
    this.busy = true;
    const r = await this.host.api<{ places: Pin[] }>(method, path, body ? { body } : undefined);
    this.busy = false;
    if (!r.ok) { this.host.toast(r.error || tr("I couldn't save"), 'danger'); return false; }
    this.dispatchEvent(new CustomEvent('saved', { detail: r.data.places }));
    return true;
  }
  private async save() {
    if (!await this.send('POST', '/api/ui/pins', this.d)) return;
    this.d = null; this.host.toast(tr('The pin is on the map'), 'success');
  }
  private async takeOff(p: Pin) {
    if (!await this.send('DELETE', `/api/ui/pins/${encodeURIComponent(p.id)}`)) return;
    this.d = null;
    this.host.toast(tr('{0} is off the map', p.name), 'success', p.exact ? { label: tr('Undo'), run: () => void this.send('POST', '/api/ui/pins', { ...p, id: '' }) } : undefined);
  }
  private form(d: Draft) {
    return html`<div class="f">
      <div><div class="k">${tr('Icon')}</div><div class="c">${this.icons.map(i => html`<button aria-label=${i} aria-pressed=${d.icon === i} @click=${() => this.put({ icon: i })}>${i}</button>`)}
        <input aria-label=${tr('Another icon')} placeholder=${tr('Another')} maxlength="8" .value=${this.icons.includes(d.icon) ? '' : d.icon} @input=${(e: any) => this.put({ icon: e.target.value })}></div></div>
      <label>${tr('Name')}<input maxlength="40" .value=${d.name} placeholder=${tr('Gym')} @input=${(e: any) => this.put({ name: e.target.value })}></label>
      <label>${tr('Address')}<input .value=${d.address} placeholder=${d.lat != null ? tr('The point you touched on the map') : tr('Street, number and town')} @input=${(e: any) => this.put({ address: e.target.value, lat: null, lon: null })}></label>
      <div><hxk-button icon="map-pin" @click=${() => this.dispatchEvent(new CustomEvent('touch-map'))}>${tr('Touch the point on the map')}</hxk-button></div>
      <p>${tr('When you save, the address is looked up on OpenStreetMap. A point touched on the map needs no search.')}</p></div>`;
  }
  render() {
    const d = this.d;
    return html`<hxk-dialog ?open=${this.open} heading=${!d ? tr('My pins') : d.id ? tr('Change the pin') : tr('New pin')} @close=${() => this.close()}>
      ${d ? this.form(d) : html`<div class="l">${this.pins.map(p => html`<div class="r"><span aria-hidden="true">${p.icon}</span><div>${p.name}<small>${p.address || (p.exact ? tr('A point on the map') : '')}${p.exact ? '' : ` · ${tr('only the town: add the street for the distances')}`}</small></div>
          <hxk-button icon="edit" aria-label=${tr('Change the pin {0}', p.name)} @click=${() => this.edit(p)}></hxk-button><hxk-button icon="trash" aria-label=${tr('Take {0} off the map', p.name)} ?disabled=${this.busy} @click=${() => this.takeOff(p)}></hxk-button></div>`)}
        ${this.pins.length ? nothing : html`<p>${tr('Put here the places that matter to you: work, the gym, your parents.')}</p>`}
        <p>${tr('You can also ask me in the chat: «put a pin on the gym, Via Verdi 1, Monza». They are the same places as in Settings.')}</p></div>`}
      ${d ? html`<hxk-button slot="footer" @click=${() => (this.d = null)}>${tr('Back')}</hxk-button><hxk-button slot="footer" variant="primary" ?loading=${this.busy} ?disabled=${!d.name.trim() || (!d.id && !d.address.trim() && d.lat == null)} @click=${() => this.save()}>${tr('Save')}</hxk-button>`
        : html`<hxk-button slot="footer" variant="primary" icon="plus" @click=${() => this.edit()}>${tr('Add a pin')}</hxk-button>`}</hxk-dialog>`;
  }
}
