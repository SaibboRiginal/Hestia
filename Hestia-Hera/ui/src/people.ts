/**
 * <hera-people> / <hera-person> — «People» (docs/work/2026-12-22-pages-redesign §3.13): who matters, one person at a time. On a computer the
 * list stays beside the person; on a phone the person has a page. Everything here was told by the owner: no messages are read.
 */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { GROUPS, call, face, giftState, line, longDay, peopleSide, peopleStyles, shortDay, whenStart } from './util';

let last = '';                                                            // who was open, when one comes back to the page
const asked = new Set<string>();                                          // a gift is thought of on its own once per visit
const NEAR = 45;

export class HeraPeople extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, sel: { state: true }, q: { state: true }, open: { state: true }, thinking: { state: true }, gift: { state: true } };
  declare items: any[] | null | undefined; declare sel: string; declare q: string; declare open: string; declare thinking: string; declare gift: any;
  protected single = false;
  static styles = [...HestiaElement.styles, talkStyles, peopleStyles, css`
    .two { display: grid; grid-template-columns: minmax(260px, 2fr) minmax(0, 3fr); gap: 18px; align-items: start; } .two.single { grid-template-columns: minmax(0, 1fr); }
    .one { display: grid; gap: 16px; min-width: 0; } .pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 16px; align-items: start; }
    .top { display: flex; align-items: center; gap: 17px; } .top h2 { font-size: 24px; overflow-wrap: anywhere; } .top > div { flex: 1; min-width: 0; }
    .said { margin-top: 16px; padding: 14px 16px; border-radius: var(--radius-lg); background: var(--accent-soft); overflow-wrap: anywhere; } .said b { display: block; }
    .row2 { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 44px; padding: 4px 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; } button.row2 { cursor: pointer; } button.row2:hover > span:first-child { color: var(--accent); }
    .row2 > span:first-child { flex: 1; min-width: 0; overflow-wrap: anywhere; } .row2 .muted { font-size: 13.5px; text-align: right; max-width: 55%; }
    .find { width: 100%; margin-bottom: 8px; }
    @media (max-width: 900px) { .two { grid-template-columns: minmax(0, 1fr); } .two:not(.single) > .one { display: none; } }`];
  constructor() { super(); this.items = undefined; this.sel = ''; this.q = ''; this.open = ''; this.thinking = ''; this.gift = null; }
  connectedCallback() {
    super.connectedCallback();
    peopleSide(this.host, 'people');
    this.sel = this.ctx?.params?.id || last;
    void this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load());
  }
  private async load() {
    const r = await call(this.host, 'GET', '');
    if (!r.ok) { this.items ??= null; return; }
    this.items = r.data.items;
    this.settle();
  }
  private get p() { return this.items?.find(p => p.id === this.sel); }
  private get wide() { return !matchMedia('(max-width: 900px)').matches; }
  /** Who to show: the one chosen, else the one with the nearest date. */
  private settle() {
    const items = this.items || [];
    peopleSide(this.host, 'people', items);
    if (!this.single && !this.p) this.sel = [...items].sort((a, b) => (a.dates[0]?.in_days ?? 999) - (b.dates[0]?.in_days ?? 999))[0]?.id || '';
    void this.idea();
  }
  private pick(id: string) { last = id; if (this.wide) { this.sel = id; void this.idea(); } else this.host.navigate('person/' + id); }
  private put(p: any) { this.items = (this.items || []).some(x => x.id === p.id) ? this.items!.map(x => x.id === p.id ? p : x) : [...(this.items || []), p]; peopleSide(this.host, 'people', this.items); }

  // ── what one can do ─────────────────────────────────────────────────
  /** A date is near and there is no gift yet: think of one, once. */
  private async idea() {
    const p = this.p;
    if (!p || (!this.wide && !this.single) || !p.known || p.gift_ideas.length || p.suggestion || !(p.dates[0]?.in_days <= NEAR) || p.dates[0].kind === 'memorial' || asked.has(p.id) || p.gifts.some((g: any) => g.given_on?.slice(0, 4) === p.dates[0].next.slice(0, 4))) return;
    await this.think(p, false);
  }
  private async think(p: any, again: boolean) {
    asked.add(p.id); this.thinking = p.id;
    const r = await call(this.host, 'POST', `/${p.id}/suggest`, { again });
    this.thinking = '';
    if (!r.ok) return;
    this.put(r.data);
    if (r.data.failed && again) this.host.toast(tr('Nothing comes to mind right now.'), 'info');
  }
  private async plan(p: any, g?: any) {
    const r = g ? await call(this.host, 'PUT', `/${p.id}/gift/${g.id}`, { state: 'planned' }) : await call(this.host, 'POST', `/${p.id}/suggest/take`);
    if (!r.ok) return;
    this.put(r.data);
    const made = r.data.gifts.find((x: any) => x.state === 'planned' && (g ? x.id === g.id : x.text === p.suggestion.idea));
    this.host.toast(made?.remind_on ? tr('I remind you on {0}', longDay(made.remind_on)) : tr('Saved among the gifts'), 'success', made ? { label: tr('Undo'), run: async () => { const b = await call(this.host, 'PUT', `/${p.id}/gift/${made.id}`, { state: 'idea' }); if (b.ok) this.put(b.data); } } : undefined);
  }
  private async drop(p: any, kind: string, ref: string, text: string, back: () => Promise<any>) {
    const r = await call(this.host, 'DELETE', `/${p.id}/item/${kind}`, undefined, { ref });
    if (!r.ok) return;
    this.put(r.data);
    this.host.toast(tr('Removed: {0}', text), 'neutral', { label: tr('Undo'), run: async () => { const b = await back(); if (b.ok) this.put(b.data); } });
  }
  private async met(p: any) { const r = await call(this.host, 'POST', `/${p.id}/contact`); if (r.ok) { this.put(r.data); this.host.toast(tr('Noted for today'), 'success'); } }
  private closed(e: CustomEvent) {
    const p = e.detail; this.open = ''; this.gift = null;
    if (!p) return;
    if (p.gone) { last = ''; this.items = this.items!.filter(x => x.id !== p.gone); if (this.single) this.host.navigate('people'); else { this.sel = ''; this.settle(); } return; }
    const fresh = !this.items?.some(x => x.id === p.id);
    this.put(p);
    if (fresh) this.pick(p.id); else void this.idea();
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private words(): [string, string] {
    const next = [...(this.items || [])].filter(p => p.dates.length).sort((a, b) => a.dates[0].in_days - b.dates[0].in_days)[0], d = next?.dates[0];
    if (!this.items?.length) return [tr('Who matters to you?'), tr('Tell me who they are, what they like, which dates count. I only know what you tell me.')];
    if (!d || d.in_days > NEAR) return [this.items.length === 1 ? tr('One person you care about.') : tr('{0} people you care about.', this.items.length), d ? tr('The next date is {0}: {1}, {2}.', longDay(d.next), d.label.toLocaleLowerCase(), next.name) : tr('No date to remember yet.')];
    const planned = next.gifts.some((g: any) => g.state === 'planned');
    return [d.kind === 'birthday' ? tr("{0} is {1}'s birthday.", whenStart(d), next.name) : tr('{0}: {1}, {2}.', whenStart(d), d.label.toLocaleLowerCase(), next.name),
      planned ? tr('The gift is already among the things to do.') : next.suggestion || next.gift_ideas.length ? tr('There is already an idea for the gift.') : next.known ? '' : tr("I don't know yet what {0} likes: tell me something.", next.name)];
  }
  private list() {
    const q = this.q.trim().toLocaleLowerCase(), items = this.items!.filter(p => !q || `${p.name} ${p.detail}`.toLocaleLowerCase().includes(q));
    return html`<div class="card">${this.items!.length > 8 ? html`<input class="find" placeholder=${tr('Search')} .value=${this.q} @input=${(e: any) => (this.q = e.target.value)}>` : nothing}
      ${GROUPS.map(([name, kinds]) => { const g = items.filter(p => kinds.includes(p.relation) || (kinds[0] === 'other' && !GROUPS.some(x => x[1].includes(p.relation)))); return g.length ? html`<h3>${name}</h3>${g.map(p => html`<button class="who" aria-current=${this.wide && p.id === this.sel} @click=${() => this.pick(p.id)}>
        ${face(p)}<span><b>${p.name}</b><small>${line(p)}</small></span>${p.dates[0] ? html`<span class="at">${shortDay(p.dates[0])}</span>` : nothing}</button>`)}` : nothing; })}
      ${items.length ? nothing : html`<p class="muted">${tr('No person with this name.')}</p>`}</div>`;
  }
  private proposal(p: any) {
    const idea = p.gift_ideas.filter((g: any) => g.state === 'idea').pop(), planned = p.gift_ideas.find((g: any) => g.state === 'planned'), s = p.suggestion;
    if (this.thinking === p.id) return html`<div class="said"><hxk-state kind="loading" text=${tr("I'm thinking of a gift…")}></hxk-state></div>`;
    if (!s && !(idea && !planned && p.dates[0]?.in_days <= NEAR)) return p.known && !planned && p.dates[0]?.kind !== 'memorial' ? html`<div class="acts"><hxk-button @click=${() => this.think(p, false)}>${tr('Think of a gift')}</hxk-button></div>` : nothing;
    return html`<div class="said">${s ? html`<b>${s.idea}</b>${s.why}` : tr('For the gift there is this idea of yours: {0}.', idea.text)}</div>
      <div class="acts"><hxk-button variant="primary" @click=${() => this.plan(p, s ? undefined : idea)}>${tr('Put the gift among the things to do')}</hxk-button><hxk-button @click=${() => this.think(p, true)}>${tr('Another idea')}</hxk-button></div>`;
  }
  private more = (kind: string) => html`<hxk-button size="sm" variant="ghost" icon="plus" title=${tr('Add')} @click=${() => (this.open = kind)}></hxk-button>`;
  /** Who they are and their next date, in one line. */
  private about(p: any) {
    const d = p.dates[0];
    return [p.detail, d?.turns && d.kind === 'birthday' ? tr('turns {0} on {1}', d.turns, longDay(d.next)) : d ? `${d.label.toLocaleLowerCase()} ${longDay(d.next)}` : ''].filter(Boolean).join(', ');
  }
  private person(p: any) {
    const taste = (kind: 'like' | 'dislike', t: string) => html`<button class="chip" title=${tr('Remove')} @click=${() => this.drop(p, kind, t, t, () => call(this.host, 'POST', `/${p.id}/like`, { text: t, dislike: kind === 'dislike' }))}>${t}</button>`;
    return html`<div class="one">
      <div class="card"><div class="top">${face(p, true)}<div>${this.single ? nothing : html`<h2>${p.name}</h2><span class="muted">${this.about(p)}</span>`}</div><hxk-button size="sm" @click=${() => (this.open = 'edit')}>${tr('Edit')}</hxk-button></div>
        ${this.proposal(p)}</div>
      ${p.contact_every_days && (p.contact_due_in ?? 0) <= 0 ? html`<div class="card row2"><span>${p.last_contact ? tr('You have not been in touch since {0}.', longDay(p.last_contact.slice(0, 10))) : tr('Have you been in touch lately?')}</span><hxk-button size="sm" @click=${() => this.met(p)}>${tr('We talked')}</hxk-button></div>` : nothing}
      <div class="pair">
        <div class="card"><div class="head"><h2>${tr('Tastes')}</h2>${this.more('like')}</div>
          ${p.likes?.length ? html`<div class="chips">${p.likes.map((t: string) => taste('like', t))}</div>` : html`<span class="muted">${tr('Nothing yet.')}</span>`}
          <div class="head" style="margin:16px 0 8px"><b>${tr('Better to avoid')}</b>${this.more('dislike')}</div>${p.dislikes?.length ? html`<div class="chips">${p.dislikes.map((t: string) => taste('dislike', t))}</div>` : nothing}</div>
        <div class="card"><div class="head"><h2>${tr('Gifts')}</h2>${this.more('gift')}</div>
          ${p.gifts.length ? p.gifts.map((g: any) => html`<button class="row2" @click=${() => (this.gift = g)}><span>${g.text}</span><span class="muted">${giftState(g)}</span></button>`) : html`<span class="muted">${tr('No idea yet.')}</span>`}</div></div>
      <div class="card"><div class="head"><h2>${tr('To remember')}</h2>${this.more('fact')}</div>
        ${p.facts.map((f: any) => html`<div class="row2"><span>${f.text}</span><hxk-button size="sm" @click=${() => this.drop(p, 'fact', f.id, f.text, () => call(this.host, 'POST', `/${p.id}/fact`, { text: f.text }))}>${tr('No longer needed')}</hxk-button></div>`)}
        ${p.notes ? html`<p style="white-space:pre-wrap;margin:6px 0">${p.notes}</p>` : nothing}${p.facts.length || p.notes ? nothing : html`<span class="muted">${tr('A new job, an exam, what to ask next time.')}</span>`}</div>
      <div class="card"><div class="head"><h2>${tr('Dates')}</h2>${this.more('date')}</div>
        ${p.dates.length ? p.dates.map((x: any) => html`<div class="row2"><span>${x.label}</span><span class="muted">${longDay(x.next)}</span><hxk-button size="sm" variant="ghost" icon="trash" title=${tr('Delete')} @click=${() => this.drop(p, 'date', x.id, x.label,
          () => call(this.host, 'PUT', `/${p.id}`, x.kind === 'birthday' ? { birthday: x.day, lead_days: x.lead_days } : { dates: [{ label: x.label, day: x.day, kind: x.kind, lead_days: x.lead_days }] }))}></hxk-button></div>`) : html`<span class="muted">${tr('No dates.')}</span>`}</div></div>`;
  }
  render() {
    if (this.items === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (this.items === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const p = this.p, [heading, sub] = this.words();
    if (this.single && !p) return html`<div class="page"><hxk-state kind="error" text=${tr('Person not found.')} @retry=${() => this.load()}></hxk-state></div>`;
    return html`<div class="page">
      ${this.single ? html`<hxk-hero kicker=${tr('People')} heading=${p.name} sub=${this.about(p)}><hxk-button variant="ghost" icon="chevron-left" @click=${() => this.host.navigate('people')}>${tr('All')}</hxk-button></hxk-hero>`
        : html`<hxk-hero kicker=${tr('People')} heading=${heading} sub=${sub}><hxk-button variant="primary" @click=${() => (this.open = 'new')}>${tr('Add')}</hxk-button></hxk-hero>`}
      ${this.items.length ? html`<div class="two ${this.single ? 'single' : ''}">${this.single ? nothing : this.list()}${p ? this.person(p) : nothing}</div>`
        : html`<div class="card"><h2>${tr('Begin with one person')}</h2><p class="muted">${tr('For example: «Anna is my sister, her birthday is on 27 December and she loves painting». I write everything in its place.')}</p></div>`}
      <hxk-say about=${p && (this.single || this.wide) ? p.name : ''} placeholder=${tr('Luca likes jazz…')} .hints=${{ page: 'people', ...(p && (this.single || this.wide) ? { person_id: p.id, person: p.name } : {}) }}></hxk-say>
      ${this.open === 'new' || this.open === 'edit' ? html`<hera-card .host=${this.host} .person=${this.open === 'edit' ? p : null} @done=${this.closed}></hera-card>` : this.open ? html`<hera-thing .host=${this.host} .person=${p} kind=${this.open} @done=${this.closed}></hera-thing>` : nothing}
      ${this.gift ? html`<hera-gift .host=${this.host} .person=${p} .gift=${this.gift} @done=${this.closed}></hera-gift>` : nothing}
    </div>`;
  }
}

export class HeraPerson extends HeraPeople {
  constructor() { super(); this.single = true; }
}
