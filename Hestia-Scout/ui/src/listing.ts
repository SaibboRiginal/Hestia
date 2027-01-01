/**
 * <scout-listing> — one house (docs/work/2026-12-31-all-listing-data §8): on top the facts every house has, then
 * everything the listing says with the real way to the owner's pins and to the services, then the opinion with the
 * reasons for and against, last what to ask. The visit button only prepares a text: nothing is sent from here.
 */
import { HestiaElement, css, html, locale, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { setFlag } from './listings';
import { ListingDetail, MAPS, Opinion, Overview, Reason, Roads, Side, Tastes, Way, ago, euro, money, num, past, photo, siteLink, visitDay } from './shared';
import { houseSide, overview } from './wish';

const STATUSES: [string, string][] = [
  ['available', tr('Available')], ['in_negotiation', tr('Under negotiation')], ['investment_occupied', tr('Taken (investment)')],
  ['sold', tr('Sold')], ['unknown', tr('To check')],
];
const ROUTE = 'https://www.google.com/maps/dir/?api=1';
const SERVICE: Record<string, string> = { supermarket: tr('Supermarket'), pharmacy: tr('Pharmacy'), station: tr('Station'), gym: tr('Gym'), hospital: tr('Hospital') };
const MARK: Record<string, [string, string]> = { yes: ['var(--success)', 'check'], no: ['var(--danger)', 'x'], ask: ['var(--warning)', 'info'] };

export class ScoutListing extends HestiaElement {
  static properties = { ...HestiaElement.properties, l: { state: true }, error: { state: true }, shot: { state: true }, visiting: { state: true }, when: { state: true }, o: { state: true }, roads: { state: true }, view: { state: true }, large: { state: true }, message: { state: true }, busy: { state: true }, shut: { state: true }, liking: { state: true } };
  declare shut: string[]; declare liking: boolean;
  declare l: ListingDetail | null; declare error: string; declare shot: number; declare visiting: boolean; declare when: string; declare message: string; declare busy: boolean;
  declare o: Overview | null; declare roads: Roads | null; declare view: Opinion | null; declare large: boolean;

  static styles = [...HestiaElement.styles, talkStyles, css`
    .main { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 26px; padding: 18px; border-radius: var(--radius-xl); align-items: center; }
    .ph { width: 100%; aspect-ratio: 8 / 5; object-fit: cover; border-radius: calc(var(--radius-xl) - 8px); background: var(--surface-2); display: block; }
    .big { position: relative; display: block; width: 100%; padding: 0; border: 0; background: none; cursor: zoom-in; border-radius: calc(var(--radius-xl) - 8px); } .big span { position: absolute; right: 12px; bottom: 12px; padding: 6px 12px; border-radius: 99px; background: rgba(0,0,0,.66); color: #fff; font: 600 13.5px/1.2 var(--font-sans); } .big:focus-visible { outline: 3px solid var(--focus-ring); }
    .lg { position: relative; display: grid; place-items: center; } .lg img { max-width: 100%; max-height: calc(100dvh - 130px); min-width: min(100%, 60vw); object-fit: contain; border-radius: 10px; } .lg button { position: absolute; top: 50%; translate: 0 -50%; width: 48px; height: 48px; border: 0; border-radius: 50%; background: rgba(0,0,0,.6); color: #fff; display: grid; place-items: center; cursor: pointer; } .lg button:nth-of-type(1) { left: 8px; } .lg button:nth-of-type(2) { right: 8px; } .lg button:focus-visible { outline: 3px solid var(--focus-ring); }
    .text { padding: 18px 22px; } .text h2 { margin: 0 0 8px; } .text > p { margin: 0 0 12px; font-size: 16px; line-height: 1.6; } .text details { padding: 0; } .text details summary { color: var(--accent); font-size: 14.5px; } .text h3 { margin: 18px 0 0; color: var(--text-2); font-size: 14px; } .text h2 + h3 { margin-top: 6px; } .text dl { margin: 10px 0 0; }
    .th { display: flex; gap: 7px; overflow-x: auto; margin-top: 9px; scrollbar-width: thin; } .th button { flex: none; padding: 0; border: 2px solid transparent; border-radius: 11px; overflow: hidden; cursor: pointer; background: none; opacity: .75; } .th button[aria-pressed=true] { border-color: var(--accent); opacity: 1; } .th img { width: 74px; height: 54px; object-fit: cover; display: block; aspect-ratio: auto; border-radius: 0; }
    .price { font-size: 27px; font-weight: 700; letter-spacing: -.02em; } .price small { font-size: 14px; font-weight: 400; color: var(--text-3); letter-spacing: 0; margin-left: 6px; } .price s { font-size: 15px; font-weight: 400; color: var(--text-3); margin-left: 6px; }
    h2 { font-size: 20px; margin: 9px 0 5px; } .ad { color: var(--text-2); font-size: 14.5px; }
    ul { list-style: none; margin: 16px 0 18px; padding: 0; display: grid; gap: 10px; } li { display: flex; gap: 11px; align-items: flex-start; font-size: 15px; line-height: 1.45; } li i { flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; color: #fff; font: 700 13px/1 var(--font-sans); }
    .key { display: flex; flex-wrap: wrap; gap: 12px 30px; margin: 18px 0 20px; } .key b { display: block; font-size: 18px; } .key small, .soft { color: var(--text-3); font-size: 13.5px; } .soft { margin: 8px 0; line-height: 1.55; }
    .ws { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 330px), 1fr)); gap: 12px 26px; margin: 12px 0 16px; }
    .w { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; gap: 9px; align-items: center; font-weight: 500; } .w > span { font-size: 20px; } .w small { display: block; font-weight: 400; color: var(--text-2); font-size: 13.5px; } .w a { font-size: 13.5px; } .near { height: 340px; margin: 14px 0 10px; }
    .said { font-size: 16px; line-height: 1.6; margin: 6px 0 14px; } .sides { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr)); gap: 8px 30px; } .sides ul { margin: 10px 0 8px; }
    .sec > summary { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; list-style: none; } .sec > summary::-webkit-details-marker { display: none; } .sec > summary h2 { margin: 0; flex: 1; } .sec > summary::after { content: ''; order: 1; flex: none; margin-right: 4px; width: 9px; height: 9px; border: solid var(--text-3); border-width: 0 2px 2px 0; transform: rotate(45deg); } .sec[open] > summary::after { transform: rotate(-135deg); }
    .sec > summary:focus-visible, .me summary:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 3px; border-radius: 8px; } .glance { order: 2; } .sec[open] > summary { margin-bottom: 10px; } .sec > p { margin: 0 0 12px; font-size: 16px; line-height: 1.6; } .sec > .soft { font-size: 13.5px; margin: 8px 0; }
    .secs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-flow: dense; gap: 16px; } .sec[open] { grid-column: 1 / -1; } .sec { --c: var(--accent); }
    .sec > summary .ic, .talk .ic { flex: none; width: 38px; height: 38px; display: grid; place-items: center; border-radius: 12px; color: var(--c); background: color-mix(in srgb, var(--c) 14%, transparent); }
    .sec:not([open]) { transition: border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease); } .sec:not([open]):hover { border-color: var(--c); box-shadow: var(--shadow-2); } .sec:not([open]) > summary { min-height: 100%; align-content: start; }
    .glance { flex-basis: 100%; font-weight: 400; font-size: 15px; line-height: 1.5; color: var(--text-2); } .sec[open] > summary .glance { display: none; }
    .bits { display: flex; flex-wrap: wrap; gap: 7px; } .bits > span { display: inline-flex; align-items: center; gap: 7px; padding: 5px 11px; border-radius: 99px; background: var(--surface-2); color: var(--text); font-size: 14px; } .bits b { font-weight: 650; } .cls { width: 22px; height: 22px; display: grid; place-items: center; margin-left: -4px; border-radius: 6px; color: #fff; font-size: 13px; }
    .weigh { display: flex; gap: 4px; height: 10px; margin: 3px 0 9px; } .weigh i { flex: var(--n) 1 0; border-radius: 99px; } .pro { color: var(--success); font-weight: 650; } .con { color: var(--danger); font-weight: 650; }
    .scale { position: relative; height: 10px; margin: 14px 0 12px; border-radius: 99px; background: linear-gradient(90deg, var(--success), var(--warning), var(--danger)); } .scale::before { content: ''; position: absolute; left: 50%; top: -4px; bottom: -4px; width: 2px; background: var(--text-3); } .scale i { position: absolute; top: 50%; width: 20px; height: 20px; border: 4px solid var(--surface); border-radius: 50%; background: var(--text); box-shadow: var(--shadow-1); translate: -50% -50%; }
    .talk { display: grid; gap: 14px; --c: var(--accent); scroll-margin-top: 16px; } .talk header { display: flex; align-items: center; gap: 12px; } .talk h2 { margin: 0; } .talk header p { margin: 2px 0 0; color: var(--text-2); font-size: 14px; } .mine { display: flex; gap: 10px; align-items: flex-start; padding: 12px 14px; border-radius: 14px; background: var(--accent-soft); font-size: 15px; line-height: 1.5; } .mine div { flex: 1; white-space: pre-line; } .mine b { display: block; font-size: 13px; color: var(--accent); }
    @media (max-width: 760px) { .secs { grid-template-columns: minmax(0, 1fr); gap: 12px; } }
    .fold { display: flex; justify-content: flex-end; gap: 9px; flex-wrap: wrap; } .where { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; } .shots { position: relative; min-width: 0; } .mind { position: absolute; z-index: 1; top: 12px; right: 12px; display: flex; gap: 8px; } .mind button { display: inline-flex; align-items: center; gap: 7px; min-height: 40px; padding: 0 15px; border: 0; border-radius: 99px; background: #fff; color: #13212b; box-shadow: 0 3px 12px rgba(20, 40, 60, .3); font: 600 14px/1 var(--font-sans); cursor: pointer; } .mind .love[aria-pressed=true] { background: #d92d3a; color: #fff; } .mind button:hover { background: #eef2f4; } .mind .love[aria-pressed=true]:hover { background: #b9232f; } .mind button:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; } dd small { display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 99px; background: var(--accent-soft); color: var(--accent); font-weight: 500; font-size: 11.5px; cursor: help; }
    .me { padding: 0; margin-top: 3px; } .me summary { width: max-content; color: var(--accent); font-weight: 400; font-size: 13px; } .me div { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 7px; } .chips { display: flex; flex-wrap: wrap; gap: 7px; } .chips button { display: inline-flex; gap: 6px; align-items: center; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); border-radius: 99px; padding: 6px 12px; font: inherit; font-size: 14px; cursor: pointer; } .chips button:focus-visible { outline: 3px solid var(--focus-ring); }
    .acts { display: flex; gap: 9px; flex-wrap: wrap; } h3 { font-size: 15.5px; margin: 0 0 6px; }
    details { padding: 15px 20px; } summary { cursor: pointer; font-weight: 600; font-size: 15.5px; } .sum { white-space: pre-line; color: var(--text-2); line-height: 1.6; }
    dl { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(150px, 42%), 1fr)); gap: 12px 18px; margin: 16px 0; } dt { font-size: 12.5px; color: var(--text-3); } .long { grid-column: 1 / -1; } dd { margin: 0; font-weight: 500; overflow-wrap: anywhere; } .st { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; color: var(--text-2); font-size: 14px; margin-top: 14px; }
    a { color: var(--accent); } .v { display: grid; gap: 9px; } .v + .v { margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--border); } .v textarea { min-height: 128px; width: 100%; box-sizing: border-box; font-size: 15px; } .v input { height: 42px; font-size: 16px; max-width: 260px; } .v p { margin: 0; color: var(--text-2); font-size: 14px; }
    @media (max-width: 900px) { .main { grid-template-columns: minmax(0, 1fr); gap: 16px; padding: 12px; } .tx { padding: 0 6px 6px; } }
  `];

  constructor() { super(); this.l = null; this.error = ''; this.shot = 0; this.visiting = false; this.when = ''; this.message = ''; this.busy = false; this.o = null; this.roads = null; this.view = null; this.large = false; this.shut = []; this.liking = false; }
  private get key() { return this.ctx.params?.id || this.ctx.query?.id || ''; }
  connectedCallback() { super.connectedCallback(); this.shut = this.host.config.get<string[]>('shut', []); void this.load(); this.onHost('refresh', () => this.load()); }
  willUpdate(ch: Map<string, unknown>) { const old = ch.get('ctx') as this['ctx'] | undefined; if (old && old.params?.id !== this.ctx.params?.id) { this.l = null; void this.load(); } }

  async load() {
    const key = this.key;
    const [r, o] = await Promise.all([this.host.api<ListingDetail>('GET', `/api/ui/listings/${encodeURIComponent(this.key)}`), overview(this)]);
    if (key !== this.key) return;                                          // another house was opened meanwhile
    if (!r.ok) { this.error = r.status === 404 ? 'missing' : r.status === 0 ? 'offline' : 'error'; return; }
    this.error = ''; this.l = r.data; this.shot = 0; this.large = false; this.o = o;
    this.view = null; void this.measure(); void this.think();
    if (o) houseSide(this.host, o, this.list, () => this.host.navigate('houses', { wish: '1' }));
  }
  // ── the ways and the opinion come after the page: they take some seconds ─
  private async measure() {
    const key = this.key;
    this.roads = null;
    const r = await this.host.api<Roads>('GET', `/api/ui/listings/${encodeURIComponent(key)}/roads`);
    if (key === this.key) this.roads = r.ok ? r.data : { state: 'error' };
  }
  private async think() {
    const key = this.key;
    const r = await this.host.api<Opinion>('GET', `/api/ui/listings/${encodeURIComponent(key)}/opinion`);
    if (key !== this.key || !this.isConnected) return;
    if (r.ok && r.data.state === 'thinking') { this.view = r.data; clearTimeout(this.later); this.later = window.setTimeout(() => { if (key === this.key && this.isConnected) void this.think(); }, 5000); return; }
    this.view = r.ok ? r.data : { state: 'error' };
  }
  private later = 0;

  // ── the conversation on this house: the site's own chat, in the slot of the page ─
  private talk: { key: string; end: () => void } | null = null;
  updated() {
    const l = this.l;
    if (!l || !this.host.chat || this.talk?.key === l.id) return;
    this.talk?.end();
    this.talk = { key: l.id, end: this.host.chat(this, { session: `house-${l.id}`, placeholder: tr('Tell me what you think of it…'), answered: () => void this.again(),
      hints: { listing: l.url, title: l.title, price: l.price ?? '', city: l.city, m2: l.surface_m2 ?? '' } }) };
  }
  disconnectedCallback() { super.disconnectedCallback(); this.talk?.end(); this.talk = null; clearTimeout(this.later); }
  /** The assistant answered: it may have written down their opinion, hidden the house, arranged the visit. */
  private async again() {
    const key = this.key, r = await this.host.api<ListingDetail>('GET', `/api/ui/listings/${encodeURIComponent(key)}`);
    if (!r.ok || key !== this.key) return;
    const before = this.l;
    this.l = r.data;
    if (before?.note_mine !== r.data.note_mine || JSON.stringify(before?.tastes) !== JSON.stringify(r.data.tastes)) void this.think();
  }
  private async setNote(note: string) {
    const l = this.l!, before = l.note_mine, r = await this.host.api<ListingDetail>('PATCH', `/api/ui/listings/${l.id}`, { body: { note } });
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t save'), 'danger'); return; }
    this.l = { ...this.l!, note_mine: note };
    this.host.toast(note ? tr('Saved') : tr('Removed'), 'success', { label: tr('Undo'), run: () => this.setNote(before) });
    void this.think();
  }
  private async allow() {
    const r = await this.host.api('PUT', '/api/ui/roads', { body: { on: true } });
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t save'), 'danger'); return; }
    void this.measure(); void this.think();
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
    this.when = d ? new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16) : ''; this.message = this.view?.message || l.message; this.visiting = true;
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
      <div class="v"><h3>${tr('Ask the agency')}</h3><p>${tr('The message is ready: copy it, then paste it in the contact form of the listing. I do not send anything myself.')}</p>
        <textarea aria-label=${tr('Message')} .value=${this.message} @input=${(e: any) => (this.message = e.target.value)}></textarea>
        <div class="acts"><hxk-button icon="copy" @click=${() => this.copy()}>${tr('Copy')}</hxk-button><a href=${l.url} target="_blank" rel="noopener"><hxk-button icon="external">${tr('Open listing')}</hxk-button></a></div></div>
      <div class="v"><h3>${tr('When do you go?')}</h3><input type="datetime-local" aria-label=${tr('When do you go?')} .value=${this.when} @input=${(e: any) => (this.when = e.target.value)}>
        <div class="acts"><hxk-button variant="primary" ?disabled=${!this.when} ?loading=${this.busy} @click=${() => this.saveVisit(this.when)}>${tr('Put it in the calendar')}</hxk-button>
          ${l.visit_at ? html`<hxk-button @click=${() => this.saveVisit('')}>${tr('Remove the visit')}</hxk-button>` : nothing}</div></div></hxk-dialog>`;
  }

  // ── the photos, large ───────────────────────────────────────────────
  private turn(by: number, n: number) { this.shot = (this.shot + by + n) % n; }
  private gallery(imgs: string[], title: string) {
    const n = imgs.length;
    return html`<hxk-dialog size="photo" ?open=${this.large} heading=${tr('Photo {0} of {1}', this.shot + 1, n)} @close=${() => (this.large = false)}
        @keydown=${(e: KeyboardEvent) => { if (e.key === 'ArrowRight') this.turn(1, n); else if (e.key === 'ArrowLeft') this.turn(-1, n); }}>
      <div class="lg"><img src=${imgs[this.shot] ?? ''} alt=${title} referrerpolicy="no-referrer">
        ${n > 1 ? html`<button aria-label=${tr('Previous photo')} @click=${() => this.turn(-1, n)}><hxk-icon name="chevron-left" size="26"></hxk-icon></button><button aria-label=${tr('Next photo')} @click=${() => this.turn(1, n)}><hxk-icon name="chevron-right" size="26"></hxk-icon></button>` : nothing}</div></hxk-dialog>`;
  }
  /** The first sentences of the listing, until the assistant's own summary is there. */
  private start(text: string) { const cut = text.slice(0, 260), end = cut.lastIndexOf('. '); return text.length <= 260 ? text : end > 80 ? cut.slice(0, end + 1) : `${cut.trim()}…`; }

  // ── sections that fold: each stays as the owner left it, for every house ─
  private static ALL = ['short', 'facts', 'ways', 'opinion', 'price', 'ask'];
  private fold(shut: string[]) { this.shut = shut; void this.host.config.set('shut', shut); }
  private section(id: string, title: string, icon: string, colour: string, glance: unknown, body: unknown) {
    const open = !this.shut.includes(id);
    return html`<details class="card text sec" style="--c:${colour}" ?open=${open} @toggle=${(e: Event) => { const now = (e.currentTarget as HTMLDetailsElement).open; if (e.target === e.currentTarget && now === this.shut.includes(id)) this.fold(now ? this.shut.filter(x => x !== id) : [...this.shut, id]); }}>
      <summary><span class="ic"><hxk-icon name=${icon} size="20"></hxk-icon></span><h2>${title}</h2><div class="glance">${glance}</div></summary>${body}</details>`;
  }

  // ── what counts for the owner ───────────────────────────────────────
  private async taste(about: string, side: Side | '') {
    const l = this.l!, before = (['plus', 'minus', 'neutral'] as Side[]).find(s => l.tastes[s].some(t => t.toLowerCase() === about.toLowerCase())) ?? '';
    const r = await this.host.api<Tastes>('PUT', '/api/ui/tastes', { body: { about, side } });
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t save'), 'danger'); return; }
    this.l = { ...this.l!, tastes: r.data };
    this.host.toast(side ? tr('«{0}»: I will keep it in mind for every house', about) : tr('«{0}»: forgotten', about), 'success', { label: tr('Undo'), run: () => this.taste(about, before) });
    void this.think();
  }
  private tastes(t: Tastes) {
    const side = (title: string, rows: string[]) => rows.length ? html`<div class="v"><h3>${title}</h3><div class="chips">${rows.map(x => html`<button aria-label=${tr('Forget «{0}»', x)} @click=${() => this.taste(x, '')}>${x}<hxk-icon name="x" size="13"></hxk-icon></button>`)}</div></div>` : nothing;
    return html`<hxk-dialog ?open=${this.liking} heading=${tr('My tastes')} @close=${() => (this.liking = false)}>
      ${t.plus.length + t.minus.length + t.neutral.length ? html`${side(tr('A plus for you'), t.plus)}${side(tr('A minus for you'), t.minus)}${side(tr('It does not count for you'), t.neutral)}<p class="soft">${tr('Touch one and I forget it.')}</p>`
        : html`<p class="soft">${tr('You have not told me anything yet: do it under each reason, or just tell me in the chat.')}</p>`}</hxk-dialog>`;
  }

  // ── how to go there ─────────────────────────────────────────────────
  private way(name: string, icon: string, to: { lat: number; lon: number }, car: Way | null, foot: Way | null) {
    const l = this.l!, walk = !!foot && foot.min <= 30, said = [walk ? tr('{0} min on foot', foot!.min) : '', car && (!walk || car.min > 3) ? tr('{0} min by car ({1} km)', car.min, num(car.km)) : ''].filter(Boolean).join(' · ');
    return html`<div class="w"><span aria-hidden="true">${icon}</span><div>${name}<small>${said || tr('no road found')}</small></div>
      <a href="${ROUTE}&origin=${l.lat},${l.lon}&destination=${to.lat},${to.lon}&travelmode=${walk ? 'walking' : 'driving'}" target="_blank" rel="noopener" aria-label=${tr('The way to {0} in Google Maps', name)}><hxk-button size="sm" icon="external">Google Maps</hxk-button></a></div>`;
  }
  private ways(l: ListingDetail) {
    const r = this.roads, pins = r?.places ?? [], near = r?.services ?? [], unsure = (this.o?.places ?? []).filter(p => !p.exact);
    if (!r) return html`<p class="soft">${tr('I am measuring the roads…')}</p>`;
    if (r.state === 'no_position') return html`<p class="soft">${tr('The listing does not say the street: I cannot measure the way.')}</p>`;
    if (r.state === 'error') return html`<p class="soft">${tr('The map services do not answer now.')} <hxk-button @click=${() => this.measure()}>${tr('Try again')}</hxk-button></p>`;
    if (r.state === 'off') return html`<p class="soft">${tr('I can measure the real way, along the streets, to your pins and to the nearest supermarket, pharmacy, station, gym and hospital. It is free, with no card.')}</p>
      <p class="soft">${tr('To do it I send the position of the house and of your pins, without names and rounded to about 100 metres for the pins, to routing.openstreetmap.de; the position of the house also to overpass-api.de. They keep a log of the requests. You can turn it off in Settings.')}</p>
      <hxk-button variant="primary" @click=${() => this.allow()}>${tr('All right, measure the ways')}</hxk-button>`;
    return html`<div class="ws">${pins.map(p => this.way(p.name, p.icon, p, p.car, p.foot))}${near.map(s => this.way(s.name || SERVICE[s.kind] || '', s.icon, s, s.car, s.foot))}</div>
      ${unsure.length ? html`<p class="soft">${tr('Of {0} I know only the town: add the street and I measure that too.', unsure.map(p => p.name).join(', '))}</p>` : nothing}
      ${r.complete === false ? html`<p class="soft">${tr('Something did not answer: I will ask again when you open this page.')}</p>` : nothing}
      <div class="acts"><hxk-button icon="map-pin" @click=${() => this.host.navigate('houses', { pins: '1' })}>${tr('My pins')}</hxk-button></div>
      <scout-map class="near" ?dark=${this.ctx.theme === 'dark'} .points=${[{ id: l.id, lat: l.lat!, lon: l.lon!, label: l.price ? money(l.price) : tr('The house'), fav: l.flag === 'favorite' }]} .places=${[...pins, ...near].map(p => ({ name: p.name, icon: p.icon, lat: p.lat, lon: p.lon, id: 'id' in p ? p.id : undefined }))}></scout-map>
      <p class="soft">${tr('Times without traffic.')} <a href="https://routing.openstreetmap.de/about.html" target="_blank" rel="noopener">© OpenStreetMap, FOSSGIS</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener">${tr('Report a mistake on the map')}</a></p>`;
  }

  // ── the opinion ─────────────────────────────────────────────────────
  private opinion(l: ListingDetail) {
    const v = this.view, of = (s: string) => l.points.filter(p => p.state === s).map(p => p.text);
    const mine = (r: Reason, state: string) => r.about ? html`<details class="me"><summary>${tr('For me…')}</summary><div><hxk-button size="sm" @click=${() => this.taste(r.about, 'neutral')}>${tr('it does not count')}</hxk-button>
      <hxk-button size="sm" @click=${() => this.taste(r.about, state === 'yes' ? 'minus' : 'plus')}>${state === 'yes' ? tr('it is a minus') : tr('it is a plus')}</hxk-button></div></details>` : nothing;
    const side = (title: string, state: string, rows: (string | Reason)[]) => rows.length ? html`<div><h3>${title}</h3><ul>${rows.map(r => html`<li><i style="background:${MARK[state][0]}"><hxk-icon name=${MARK[state][1]} size="13"></hxk-icon></i><div>${typeof r === 'string' ? r : html`${r.text}${mine(r, state)}`}</div></li>`)}</ul></div>` : nothing;
    return html`${v?.opinion ? html`<p class="said">${v.opinion}</p>` : v && v.state !== 'thinking' ? (v.state === 'error' ? html`<p class="soft">${tr('I could not write my opinion now: here is what the facts say.')}</p>` : nothing) : html`<p class="soft">${tr('I am thinking about it: it takes a minute or two, only the first time.')}</p>`}
      <div class="sides">${side(tr('In favour'), 'yes', [...of('yes'), ...(v?.for ?? [])])}${side(tr('Against'), 'no', [...of('no'), ...(v?.against ?? [])])}${side(tr('To clear up'), 'ask', [...(v?.doubts ?? []), ...of('ask')])}</div>
      ${v?.opinion && v.state === 'thinking' ? html`<p class="soft">${tr('Something changed: I am thinking about it again.')}</p>` : nothing}
      <hxk-button icon="heart" @click=${() => (this.liking = true)}>${tr('My tastes')}</hxk-button>`;
  }

  // ── view ────────────────────────────────────────────────────────────
  private heading(l: ListingDetail): string {
    if (l.status === 'sold') return tr('This one has been sold.');
    if (l.flag === 'discarded') return tr('You hid this house.');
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
    return l.area ? `${was} ${tr('In {0} similar homes cost {1} per m² on average ({2} seen).', l.area.city, money(l.area.ppm2), l.area.count)}` : was;
  }

  /** Their own words on this house, as the assistant wrote them down. */
  private said(l: ListingDetail) {
    return l.note_mine ? html`<div class="mine"><div><b>${tr('You say')}</b>${l.note_mine}</div><hxk-button size="sm" variant="ghost" icon="x" aria-label=${tr('Remove what you said')} @click=${() => this.setNote('')}></hxk-button></div>` : nothing;
  }
  /** Where its price per m² stands between half and one and a half times the one of similar homes. */
  private scale(l: ListingDetail) {
    if (!l.area || !l.price_per_m2) return nothing;
    const of = l.price_per_m2 / l.area.ppm2;
    return html`<div class="scale" role="img" aria-label=${this.against(l)}><i style="left:${Math.min(97, Math.max(3, (of - .5) * 100))}%"></i></div>`;
  }
  private against(l: ListingDetail): string {
    const by = Math.round((l.price_per_m2! / l.area!.ppm2 - 1) * 100);
    return Math.abs(by) < 3 ? tr('Like similar homes in {0}', l.area!.city) : by < 0 ? tr('{0}% less than similar homes in {1}', -by, l.area!.city) : tr('{0}% more than similar homes in {1}', by, l.area!.city);
  }

  render() {
    const back = html`<hxk-button icon="chevron-left" @click=${() => this.host.navigate('houses')}>${tr('All houses')}</hxk-button>`;
    if (this.error === 'missing') return html`<div class="page"><hxk-hero kicker=${tr('House hunting')} heading=${tr('This house is no longer here.')} sub=${tr('Its listing may have been removed.')}>${back}</hxk-hero></div>`;
    if (this.error) return html`<div class="page"><hxk-state kind=${this.error === 'offline' ? 'offline' : 'error'} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.l) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const l = this.l, imgs = l.images.length ? [...l.images, ...l.plans] : l.image ? [l.image] : [];
    const m2 = (n: number | null) => n ? `${num(n)} m²` : '', yes = (v: unknown) => v === true ? tr('Yes') : v === false ? tr('No') : v;
    type Row = [string, unknown, string?];                                 // name, value, field (its mark «from the text»)
    const row = (rows: Row[]) => rows.filter(([, v]) => v);
    const f = (field: keyof ListingDetail & string, name: string, value: unknown = l[field]): Row => [name, yes(value), field];
    // Each value once: what stands on top (price, surface, rooms, town) is not said again here.
    const groups: [string, Row[]][] = [
      [tr('Contract and availability'), row([[tr('Contract'), l.contract], f('ownership', tr('Ownership')), f('occupancy', tr('Free or rented')), f('availability', tr('Available'))])],
      [tr('The home'), row([[tr('Type'), l.property_type], f('property_state', tr('State, says the listing')), f('works_done', tr('Works done')), f('year_built', tr('Year')), f('floor', tr('Floor')), f('total_floors', tr('Floors of the building')),
        f('lift', tr('Lift'), l.lift == null ? '' : l.lift ? tr('Yes') : tr('No')), f('bedrooms', tr('Bedrooms')), f('bathrooms', tr('Bathrooms')), f('kitchen', tr('Kitchen')), f('furnished', tr('Furnished')), f('windows', tr('Windows')), f('exposure', tr('Exposure'))]),],
      [tr('Outside and spaces'), row([f('balconies', tr('Balcony')), f('terrace', tr('Terrace')), [tr('Balcony or terrace'), l.balcony && !l.balconies && !l.terrace ? tr('Yes') : ''], f('garden', tr('Garden')), f('garage', tr('Garage or parking space'), l.garage ?? (l.parking || '')),
        f('cellar', tr('Cellar')), [tr('It also has'), l.features.join(', ')]])],
      [tr('Surface, part by part'), row([[tr('Whole home'), m2(l.surface_m2)], [tr('Usable surface'), m2(l.usable_surface_m2)], [tr('Land'), m2(l.land_m2)], ...l.surfaces.map(s => [s.name, [m2(s.surface_m2), /^-?\d+$/.test(s.floor ?? '') ? tr('floor {0}', s.floor!) : s.floor].filter(Boolean).join(' · '), l.read.surfaces ? 'surfaces' : undefined] as Row)])],
      [tr('Energy and costs'), row([[tr('Energy class'), l.energy_class || l.certificate], [tr('Consumption'), l.consumption_kwh_m2 ? tr('{0} kWh/m² a year', num(l.consumption_kwh_m2)) : ''], f('heating', tr('Heating')), f('climatization', tr('Air conditioning')),
        f('condo_fees', tr('Condominium fees'), typeof l.condo_fees === 'number' ? tr('{0}/month', euro(l.condo_fees)) : l.condo_fees), [tr('Heating costs'), l.heating_expenses], [tr('Highest price'), l.price_max ? money(l.price_max) : '']])],
      [tr('Who sells it'), row([[tr('Agency'), l.agency], [tr('Agent'), l.agent], [tr('Phone'), l.phone], [tr('Reference'), l.reference], [tr('Updated'), l.updated_text]])],
      [tr('The listing also says'), row(Object.entries(l.characteristics))]];
    // What a closed section already says.
    const bit = (v: unknown, icon: unknown = nothing) => html`<span>${icon}${v}</span>`, bits = (rows: unknown[]) => rows.length ? html`<div class="bits">${rows}</div>` : nothing;
    const asks = this.view?.ask?.length ? this.view.ask : l.ask, letter = /^[A-G]/i.exec(l.energy_class ?? '')?.[0].toUpperCase();
    const count = (s: string) => l.points.filter(p => p.state === s).length, pro = count('yes') + (this.view?.for?.length ?? 0), con = count('no') + (this.view?.against?.length ?? 0);
    const near = [...(this.roads?.places ?? []), ...(this.roads?.services ?? [])].map(p => ({ ...p, way: p.foot && p.foot.min <= 30 ? tr('{0} min on foot', p.foot.min) : p.car ? tr('{0} min by car', p.car.min) : '' })).filter(p => p.way);
    const glance = {
      facts: bits([l.property_type, l.floor ? (/^-?\d+\W?$/.test(l.floor) ? tr('floor {0}', parseInt(l.floor, 10)) : l.floor) : '', l.lift == null ? '' : l.lift ? tr('with a lift') : tr('no lift'),
        l.bathrooms ? (l.bathrooms === 1 ? tr('1 bathroom') : tr('{0} bathrooms', l.bathrooms)) : '', l.bedrooms ? plural(l.bedrooms, 'bedroom', 'bedrooms') : '', l.parking ? tr('Garage or parking space') : '', l.balcony ? tr('Balcony or terrace') : '', l.garden === true ? tr('Garden') : l.garden ? `${tr('Garden')}: ${l.garden}` : '', l.year_built ? tr('built in {0}', l.year_built) : '', l.occupancy].filter(Boolean).map(v => bit(v)).concat(letter ? [bit(tr('energy class'), html`<b class="cls" style="background:var(--${letter < 'C' ? 'success' : letter < 'E' ? 'warning' : 'danger'})">${letter}</b>`)] : [])),
      ways: near.length ? bits(near.slice(0, 5).map(p => bit(html`${p.name} <b>${p.way}</b>`, html`<span aria-hidden="true">${p.icon}</span>`))) : !this.roads ? tr('I am measuring the roads…') : this.roads.state === 'off' ? tr('Open it to let me measure the ways.') : this.roads.state === 'no_position' ? tr('The listing does not say the street: I cannot measure the way.') : tr('The map services do not answer now.'),
      opinion: pro + con ? html`<div class="weigh" aria-hidden="true">${pro ? html`<i style="--n:${pro};background:var(--success)"></i>` : nothing}${con ? html`<i style="--n:${con};background:var(--danger)"></i>` : nothing}</div><span class="pro">${tr('{0} in favour', pro)}</span> · <span class="con">${tr('{0} against', con)}</span>${this.view?.opinion ? html`<br>${this.view.opinion}` : nothing}` : tr('I am thinking about it: it takes a minute or two, only the first time.'),
      price: l.price_per_m2 ? html`<b>${num(l.price_per_m2)} €/m²</b>${l.area ? html` · ${this.against(l)}${this.scale(l)}` : html`<br>${this.prices(l)}`}` : tr('Price on request'),
      ask: bits(asks.slice(0, 4).map(a => bit(a))) };
    const rest = l.address.split(', ').filter(p => p && p !== l.city && !l.title.includes(p)).join(', ');
    const map = l.lat != null && l.lon != null ? `${MAPS}${l.lat},${l.lon}` : l.address ? `${MAPS}${encodeURIComponent(l.address)}` : '';
    return html`<div class="page">
      <hxk-hero kicker=${tr('House hunting')} heading=${this.heading(l)} sub=${this.under(l)}>${back}</hxk-hero>
      <section class="card main"><div class="shots"><div class="mind"><button class="love" aria-pressed=${l.flag === 'favorite'} @click=${() => this.mark('favorite')}><hxk-icon name="heart" size="17"></hxk-icon>${l.flag === 'favorite' ? tr('You like it') : tr('I like it')}</button><button @click=${() => this.mark('discarded')}><hxk-icon name=${l.flag === 'discarded' ? 'undo' : 'eye-off'} size="17"></hxk-icon>${l.flag === 'discarded' ? tr('house::Put it back') : tr('Hide')}</button></div><button class="big" ?disabled=${!imgs.length} aria-label=${tr('Open the photos large')} @click=${() => (this.large = true)}>${photo(imgs[this.shot] ?? '')}${imgs.length > 1 ? html`<span>${tr('{0} photos', imgs.length)}</span>` : nothing}</button>
          ${imgs.length > 1 ? html`<div class="th">${imgs.map((src, i) => html`<button aria-pressed=${i === this.shot} aria-label=${tr('Photo {0}', i + 1)} @click=${() => (this.shot = i)}>${photo(src, '')}</button>`)}</div>` : nothing}</div>
        <div class="tx"><div class="price">${l.price ? money(l.price) : tr('Price on request')}${l.was && l.was.price > (l.price ?? 0) ? html`<s>${money(l.was.price)}</s>` : nothing}${l.price_per_m2 ? html`<small>${num(l.price_per_m2)} €/m²</small>` : nothing}</div>
          <h2>${l.title}</h2><div class="ad where">${rest ? html`<span>${rest}</span>` : nothing}${map ? html`<a href=${map} target="_blank" rel="noopener"><hxk-button size="sm" icon="map-pin">${tr('Open in Google Maps')}</hxk-button></a>` : nothing}</div>
          <div class="key">${([[tr('Surface'), m2(l.surface_m2)], [tr('Rooms'), l.rooms], [tr('Town'), l.city]] as [string, unknown][]).filter(([, v]) => v).map(([k, v]) => html`<div><b>${v}</b><small>${k}</small></div>`)}</div>
          <div class="acts"><hxk-button variant="primary" @click=${() => this.arrange()}>${l.visit_at && !past(l.visit_at) ? tr('Change the visit') : tr('Prepare the visit request')}</hxk-button>
            <a href=${l.url} target="_blank" rel="noopener"><hxk-button icon="external">${siteLink(l)}</hxk-button></a></div></div></section>
      ${l.page_read ? nothing : html`<p class="ad">${tr('These are the facts of the email only: I have not been able to open the page of the listing yet.')}</p>`}
      <div class="fold">${this.host.chat ? html`<hxk-button icon="chat" @click=${() => this.renderRoot.querySelector('.talk')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>${tr('house::Talk about it')}</hxk-button>` : nothing}<hxk-button @click=${() => this.fold(this.shut.length ? [] : ScoutListing.ALL)}>${this.shut.length ? tr('Open everything') : tr('Close everything')}</hxk-button></div>
      <div class="secs">
      ${l.summary ? this.section('short', tr('In short'), 'home', 'var(--accent)', this.view?.short || this.start(l.summary), html`<p>${this.view?.short || this.start(l.summary)}</p>
        <details><summary>${tr('Read the whole text of the listing')}</summary><p class="sum">${l.summary}</p></details>`) : nothing}
      ${this.section('facts', tr('The facts'), 'list', 'var(--cal-2, var(--info))', glance.facts, html`
        ${groups.filter(([, rows]) => rows.length).map(([name, rows]) => html`<h3>${name}</h3><dl>${rows.map(([k, v, field]) => html`<div class=${String(v).length > 70 ? 'long' : ''}><dt>${k}</dt><dd>${v}${field && l.read[field] ? html`<small title=${tr('From the text: «{0}»', l.read[field])}>${tr('from the text')}</small>` : nothing}</dd></div>`)}</dl>`)}
        ${l.text_read ? nothing : html`<p class="soft">${tr('I have not read the text for the missing facts yet.')}</p>`}
        ${l.videos.length ? html`<p>${l.videos.map((v, i) => html`<a href=${v} target="_blank" rel="noopener">${tr('Video or virtual tour {0}', i + 1)}</a> `)}</p>` : nothing}`)}
      ${this.section('ways', tr('How far it really is'), 'map-pin', 'var(--cal-3, var(--success))', glance.ways, this.ways(l))}
      ${this.section('opinion', tr('What I think of it'), 'brain', 'var(--cal-4, var(--accent))', glance.opinion, this.opinion(l))}
      ${this.section('price', tr('The price'), 'wallet', 'var(--cal-5, var(--warning))', glance.price, html`${this.scale(l)}<p>${this.prices(l)}</p>`)}
      ${this.section('ask', tr('To ask'), 'info', 'var(--cal-6, var(--info))', glance.ask, html`<p>${asks.join(', ').replace(/^./, c => c.toUpperCase())}.</p>`)}
      </div>
      <div class="st"><label>${tr('State of the listing')} <select @change=${(e: any) => this.setStatus(e.target.value)}>${STATUSES.map(([v, t]) => html`<option value=${v} ?selected=${v === l.status}>${t}</option>`)}</select></label></div>
      ${this.host.chat ? html`<section class="card text talk"><header><span class="ic"><hxk-icon name="chat" size="20"></hxk-icon></span><div><h2>${tr('Let us talk about this house')}</h2><p>${tr('Write or dictate what you think of it: I keep it on this house, and I tell you if I agree.')}</p></div></header>
        ${this.said(l)}<slot name="chat"></slot></section>` : html`${this.said(l)}<hxk-say placeholder=${tr('Ask me something about this house…')} .hints=${{ listing: l.url, title: l.title, price: l.price ?? '', city: l.city, m2: l.surface_m2 ?? '' }}></hxk-say>`}
      ${this.window(l)}${this.gallery(imgs, l.title)}${this.tastes(l.tastes)}
    </div>`;
  }
}
