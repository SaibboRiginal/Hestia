/**
 * <scout-listing> — one house (docs/work/2026-12-22-pages-redesign §3.7): its photos, how it compares with what the
 * owner wants, the price in time, where it is, what to ask. «Ask for a visit» prepares the message; the day of the
 * visit goes on the house and in the calendar.
 */
import { HestiaElement, css, html, locale, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { setFlag } from './listings';
import { ListingDetail, ago, euro, money, num, past, photo, siteLink, visitDay, where } from './shared';
import { houseSide, overview } from './wish';

const STATUSES: [string, string][] = [
  ['available', tr('Available')], ['in_negotiation', tr('Under negotiation')], ['investment_occupied', tr('Taken (investment)')],
  ['sold', tr('Sold')], ['unknown', tr('To check')],
];
const MAPS = 'https://www.google.com/maps/search/?api=1&query=';
const MARK: Record<string, [string, string]> = { yes: ['var(--success)', 'check'], no: ['var(--danger)', 'x'], ask: ['var(--warning)', 'help'] };

export class ScoutListing extends HestiaElement {
  static properties = { ...HestiaElement.properties, l: { state: true }, error: { state: true }, shot: { state: true }, visiting: { state: true }, when: { state: true }, message: { state: true }, busy: { state: true } };
  declare l: ListingDetail | null; declare error: string; declare shot: number; declare visiting: boolean; declare when: string; declare message: string; declare busy: boolean;

  static styles = [...HestiaElement.styles, talkStyles, css`
    .main { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 26px; padding: 18px; border-radius: var(--radius-xl); align-items: center; }
    .ph { width: 100%; aspect-ratio: 8 / 5; object-fit: cover; border-radius: calc(var(--radius-xl) - 8px); background: var(--surface-2); display: block; }
    .th { display: flex; gap: 7px; overflow-x: auto; margin-top: 9px; scrollbar-width: thin; } .th button { flex: none; padding: 0; border: 2px solid transparent; border-radius: 11px; overflow: hidden; cursor: pointer; background: none; opacity: .75; } .th button[aria-pressed=true] { border-color: var(--accent); opacity: 1; } .th img { width: 74px; height: 54px; object-fit: cover; display: block; aspect-ratio: auto; border-radius: 0; }
    .price { font-size: 27px; font-weight: 700; letter-spacing: -.02em; } .price small { font-size: 14px; font-weight: 400; color: var(--text-3); letter-spacing: 0; margin-left: 6px; } .price s { font-size: 15px; font-weight: 400; color: var(--text-3); margin-left: 6px; }
    h2 { font-size: 20px; margin: 9px 0 5px; } .ad { color: var(--text-2); font-size: 14.5px; }
    ul { list-style: none; margin: 16px 0 18px; padding: 0; display: grid; gap: 10px; } li { display: flex; gap: 11px; align-items: flex-start; font-size: 15px; line-height: 1.45; } li i { flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; color: #fff; font: 700 13px/1 var(--font-sans); }
    .acts { display: flex; gap: 9px; flex-wrap: wrap; } .three { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr)); gap: 16px; } .three .card { padding: 17px 20px; } h3 { font-size: 15.5px; margin: 0 0 6px; } .three p { margin: 0; color: var(--text-2); line-height: 1.55; font-size: 14.5px; }
    details { padding: 15px 20px; } summary { cursor: pointer; font-weight: 600; font-size: 15.5px; } .sum { white-space: pre-line; color: var(--text-2); line-height: 1.6; }
    dl { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(150px, 42%), 1fr)); gap: 12px 18px; margin: 16px 0; } dt { font-size: 12.5px; color: var(--text-3); } dd { margin: 0; font-weight: 500; overflow-wrap: anywhere; } .st { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; color: var(--text-2); font-size: 14px; margin-top: 14px; }
    a { color: var(--accent); } .v { display: grid; gap: 9px; } .v + .v { margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--border); } .v textarea { min-height: 128px; width: 100%; box-sizing: border-box; font-size: 15px; } .v input { height: 42px; font-size: 16px; max-width: 260px; } .v p { margin: 0; color: var(--text-2); font-size: 14px; }
    @media (max-width: 900px) { .main { grid-template-columns: minmax(0, 1fr); gap: 16px; padding: 12px; } .tx { padding: 0 6px 6px; } }
  `];

  constructor() { super(); this.l = null; this.error = ''; this.shot = 0; this.visiting = false; this.when = ''; this.message = ''; this.busy = false; }
  private get key() { return this.ctx.params?.id || this.ctx.query?.id || ''; }
  connectedCallback() { super.connectedCallback(); void this.load(); this.onHost('refresh', () => this.load()); }
  willUpdate(ch: Map<string, unknown>) { const old = ch.get('ctx') as this['ctx'] | undefined; if (old && old.params?.id !== this.ctx.params?.id) { this.l = null; void this.load(); } }

  async load() {
    const key = this.key;
    const [r, o] = await Promise.all([this.host.api<ListingDetail>('GET', `/api/ui/listings/${encodeURIComponent(this.key)}`), overview(this)]);
    if (key !== this.key) return;                                          // another house was opened meanwhile
    if (!r.ok) { this.error = r.status === 404 ? 'missing' : r.status === 0 ? 'offline' : 'error'; return; }
    this.error = ''; this.l = r.data; this.shot = 0;
    if (o) houseSide(this.host, o, this.list, () => this.host.navigate('houses', { wish: '1' }));
  }
  /** The list this house is in, lit in the side bar. */
  private get list() { const l = this.l!; return l.flag || (l.visit_at ? 'visit' : l.fits ? 'todo' : 'outside'); }
  private mark(flag: 'favorite' | 'discarded') { void setFlag(this, this.l!, flag, x => { this.l = { ...this.l!, ...x }; void overview(this).then(o => o && houseSide(this.host, o, this.list, () => this.host.navigate('houses', { wish: '1' }))); }); }

  private async setStatus(status: string) {
    const l = this.l!, before = l.status;
    const r = await this.host.api<ListingDetail>('PATCH', `/api/ui/listings/${l.id}`, { body: { status } });
    if (!r.ok) { this.host.toast(tr('I couldn\'t save the state'), 'danger'); return; }
    void this.load();
    this.host.toast(tr('State updated'), 'success', status === before ? undefined : { label: tr('Undo'), run: () => this.setStatus(before) });
  }

  // ── the visit ───────────────────────────────────────────────────────
  private arrange() {
    const l = this.l!, d = l.visit_at ? new Date(l.visit_at) : null;
    this.when = d ? new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16) : ''; this.message = l.message; this.visiting = true;
  }
  private async copy() {
    try { await navigator.clipboard.writeText(this.message); this.host.toast(tr('Copied: paste it in the listing'), 'success'); }
    catch { const t = this.renderRoot.querySelector('textarea'); t?.select(); this.host.toast(document.execCommand('copy') ? tr('Copied: paste it in the listing') : tr('Select the text and copy it'), 'info'); }
  }
  private async saveVisit(at: string) {
    this.busy = true;
    const path = `/api/ui/listings/${this.l!.id}/visit`;
    const r = at ? await this.host.api('POST', path, { body: { at: new Date(at).toISOString() } }) : await this.host.api('DELETE', path);
    this.busy = false;
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t save'), 'danger'); return; }
    this.visiting = false;
    this.host.toast(at ? tr('The visit is in your calendar') : tr('Visit removed'), 'success');
    void this.load();
  }
  private window(l: ListingDetail) {
    return html`<hxk-dialog ?open=${this.visiting} heading=${tr('The visit')} @close=${() => (this.visiting = false)}>
      <div class="v"><h3>${tr('Ask the agency')}</h3><p>${tr('The message is ready: copy it, then paste it in the contact form of the listing.')}</p>
        <textarea aria-label=${tr('Message')} .value=${this.message} @input=${(e: any) => (this.message = e.target.value)}></textarea>
        <div class="acts"><hxk-button icon="copy" @click=${() => this.copy()}>${tr('Copy')}</hxk-button><a href=${l.url} target="_blank" rel="noopener"><hxk-button icon="external">${tr('Open listing')}</hxk-button></a></div></div>
      <div class="v"><h3>${tr('When do you go?')}</h3><input type="datetime-local" aria-label=${tr('When do you go?')} .value=${this.when} @input=${(e: any) => (this.when = e.target.value)}>
        <div class="acts"><hxk-button variant="primary" ?disabled=${!this.when} ?loading=${this.busy} @click=${() => this.saveVisit(this.when)}>${tr('Put it in the calendar')}</hxk-button>
          ${l.visit_at ? html`<hxk-button @click=${() => this.saveVisit('')}>${tr('Remove the visit')}</hxk-button>` : nothing}</div></div></hxk-dialog>`;
  }

  // ── view ────────────────────────────────────────────────────────────
  private heading(l: ListingDetail): string {
    if (l.status === 'sold') return tr('This one has been sold.');
    if (l.just_right) return tr('This is just what you look for.');
    if (!l.fits) return tr('This is not quite what you look for.');
    return l.checks.length ? tr('This looks like what you want.') : tr('Have a look at this one.');
  }
  private under(l: ListingDetail): string {
    const yes = l.checks.filter(c => c.state === 'yes').length, all = l.checks.length;
    return l.visit_at ? (past(l.visit_at) ? tr('The visit was on {0}.', visitDay(l.visit_at)) : tr('You go and see it on {0}.', visitDay(l.visit_at))) : all && yes < all ? tr('Of the {1} things you want it has {0}.', yes, all) : tr('It arrived {0}.', ago(l.created_at));
  }
  private prices(l: ListingDetail) {
    const was = l.was ? (l.was.at ? tr('It was {0} before ({1}).', money(l.was.price), new Date(l.was.at).toLocaleDateString(locale(), { day: 'numeric', month: 'long' })) : tr('It was {0} before.', money(l.was.price))) : tr('It never changed since I have seen it.');
    return l.area ? `${was} ${tr('In {0} the houses I have seen cost {1} per m² on average.', l.area.city, money(l.area.ppm2))}` : was;
  }

  render() {
    const back = html`<hxk-button icon="chevron-left" @click=${() => this.host.navigate('houses')}>${tr('All houses')}</hxk-button>`;
    if (this.error === 'missing') return html`<div class="page"><hxk-hero kicker=${tr('House hunting')} heading=${tr('This house is no longer here.')} sub=${tr('Its listing may have been removed.')}>${back}</hxk-hero></div>`;
    if (this.error) return html`<div class="page"><hxk-state kind=${this.error === 'offline' ? 'offline' : 'error'} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.l) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const l = this.l, imgs = l.images.length ? [...l.images, ...l.plans] : l.image ? [l.image] : [];
    const m2 = (n: number | null) => n ? `${num(n)} m²` : '';
    const facts = ([[tr('Energy class'), l.energy_class || l.certificate], [tr('Consumption'), l.consumption_kwh_m2 ? `${num(l.consumption_kwh_m2)} kWh/m²` : ''],
      [tr('Type'), l.property_type], [tr('Surface'), m2(l.surface_m2)], [tr('Usable surface'), m2(l.usable_surface_m2)], [tr('Land'), m2(l.land_m2)],
      [tr('Rooms'), l.rooms], [tr('Bedrooms'), l.bedrooms], [tr('Bathrooms'), l.bathrooms], [tr('Kitchen'), l.kitchen], [tr('Floor'), l.floor], [tr('Floors of the building'), l.total_floors],
      [tr('Lift'), l.elevator ? tr('Yes') : ''], [tr('Exposure'), l.exposure], [tr('Furnished'), l.furnished], [tr('Available'), l.availability], [tr('Year'), l.year_built],
      [tr('Highest price'), l.price_max ? money(l.price_max) : ''], [tr('Heating costs'), l.heating_expenses], [tr('Air conditioning'), l.climatization],
      [tr('Condominium fees'), typeof l.condo_fees === 'number' ? tr('{0}/month', euro(l.condo_fees)) : l.condo_fees], [tr('Heating'), l.heating], [tr('Property state'), l.property_state], [tr('Agency'), l.agency], [tr('Agent'), l.agent], [tr('Phone'), l.phone], [tr('Reference'), l.reference],
      ...l.surfaces.map(s => [s.name, [m2(s.surface_m2), s.floor].filter(Boolean).join(' · ')]),
      ...Object.entries(l.characteristics)] as [string, unknown][]).filter(([, v]) => v);
    const map = l.lat != null && l.lon != null ? `${MAPS}${l.lat},${l.lon}` : l.address ? `${MAPS}${encodeURIComponent(l.address)}` : '';
    return html`<div class="page">
      <hxk-hero kicker=${tr('House hunting')} heading=${this.heading(l)} sub=${this.under(l)}>${back}</hxk-hero>
      <section class="card main"><div>${photo(imgs[this.shot] ?? '')}
          ${imgs.length > 1 ? html`<div class="th">${imgs.map((src, i) => html`<button aria-pressed=${i === this.shot} aria-label=${tr('Photo {0}', i + 1)} @click=${() => (this.shot = i)}>${photo(src, '')}</button>`)}</div>` : nothing}</div>
        <div class="tx"><div class="price">${l.price ? money(l.price) : tr('Price on request')}${l.was && l.was.price > (l.price ?? 0) ? html`<s>${money(l.was.price)}</s>` : nothing}${l.price_per_m2 ? html`<small>${num(l.price_per_m2)} €/m²</small>` : nothing}</div>
          <h2>${l.title}</h2><div class="ad">${where(l)}</div>
          ${l.points.length ? html`<ul>${l.points.map(c => html`<li><i style="background:${MARK[c.state][0]}">${c.state === 'ask' ? '!' : html`<hxk-icon name=${MARK[c.state][1]} size="13"></hxk-icon>`}</i>${c.text}</li>`)}</ul>` : html`<p></p>`}
          <div class="acts"><a href=${l.url} target="_blank" rel="noopener"><hxk-button icon="external">${siteLink(l)}</hxk-button></a>
            <hxk-button variant="primary" @click=${() => this.arrange()}>${l.visit_at && !past(l.visit_at) ? tr('Change the visit') : tr('Ask for a visit')}</hxk-button>
            <hxk-button aria-pressed=${l.flag === 'favorite'} icon=${l.flag === 'favorite' ? 'heart' : ''} @click=${() => this.mark('favorite')}>${l.flag === 'favorite' ? tr('You like it') : tr('I like it')}</hxk-button>
            <hxk-button @click=${() => this.mark('discarded')}>${l.flag === 'discarded' ? tr('Put it back') : tr('Discard')}</hxk-button></div></div></section>
      <div class="three"><section class="card"><h3>${tr('The price')}</h3><p>${this.prices(l)}</p></section>
        <section class="card"><h3>${tr('Where it is')}</h3><p>${l.places.length ? `${l.places.join(', ')}. ` : l.address ? `${l.address}. ` : tr('The listing does not say the address. ')}${map ? html`<a href=${map} target="_blank" rel="noopener">${tr('Open in Google Maps')}</a>` : nothing}</p></section>
        <section class="card"><h3>${tr('To ask')}</h3><p>${l.ask.join(', ').replace(/^./, c => c.toUpperCase())}.</p></section></div>
      ${l.page_read ? nothing : html`<p class="ad">${tr('These are the facts of the email only: I have not been able to open the page of the listing yet.')}</p>`}
      <details class="card" open><summary>${tr('Everything the listing says')}</summary>
        ${facts.length ? html`<dl>${facts.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}</dl>` : nothing}
        ${l.features.length ? html`<p>${l.features.join(' · ')}</p>` : nothing}${l.summary ? html`<p class="sum">${l.summary}</p>` : nothing}
        ${l.videos.length ? html`<p>${l.videos.map((v, i) => html`<a href=${v} target="_blank" rel="noopener">${tr('Video or virtual tour {0}', i + 1)}</a> `)}</p>` : nothing}
        ${l.updated_text ? html`<p>${l.updated_text}</p>` : nothing}
        <div class="st"><label>${tr('State of the listing')} <select @change=${(e: any) => this.setStatus(e.target.value)}>${STATUSES.map(([v, t]) => html`<option value=${v} ?selected=${v === l.status}>${t}</option>`)}</select></label></div></details>
      <hxk-say placeholder=${tr('Ask me something about this house…')} .hints=${{ listing: l.url, title: l.title, price: l.price ?? '', city: l.city, m2: l.surface_m2 ?? '' }}></hxk-say>
      ${this.window(l)}
    </div>`;
  }
}
