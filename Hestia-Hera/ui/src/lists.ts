/** <hera-dates> — every date of the year, the nearest first; <hera-gifts> — every gift: to get, ideas, already given. */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { call, cap, face, giftState, inDays, longDay, monthOf, peopleSide, peopleStyles, weekDay } from './util';

abstract class HeraList extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, adding: { state: true }, gift: { state: true } };
  declare items: any[] | null | undefined; declare adding: boolean; declare gift: any;
  static styles = [...HestiaElement.styles, talkStyles, peopleStyles, css`.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 18px; align-items: start; } .card h2 { margin-bottom: 8px; } .who small { white-space: normal; }`];
  protected abstract here: string; protected abstract kind: string;
  constructor() { super(); this.items = undefined; this.adding = false; this.gift = null; }
  connectedCallback() { super.connectedCallback(); peopleSide(this.host, this.here); void this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load()); }
  protected async load() {
    const r = await call(this.host, 'GET', '');
    if (!r.ok) { this.items ??= null; return; }
    this.items = r.data.items; peopleSide(this.host, this.here, this.items!);
  }
  protected closed(e: CustomEvent) { this.adding = false; this.gift = null; if (e.detail) void this.load(); }
  protected abstract words(): [string, string];
  protected abstract cards(): unknown;
  render() {
    if (this.items === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (this.items === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const [heading, sub] = this.words();
    return html`<div class="page"><hxk-hero kicker=${tr('People')} heading=${heading} sub=${sub}>${this.items.length ? html`<hxk-button variant="primary" @click=${() => (this.adding = true)}>${tr('Add')}</hxk-button>` : html`<hxk-button @click=${() => this.host.navigate('people')}>${tr('Who I care about')}</hxk-button>`}</hxk-hero>
      <div class="cols">${this.cards()}</div>
      <hxk-say placeholder=${this.kind === 'gift' ? tr('For Luca a jazz record…') : tr("Anna's name day is on 26 July…")} .hints=${{ page: 'people', list: this.here }}></hxk-say>
      ${this.adding ? html`<hera-thing .host=${this.host} .people=${this.items} kind=${this.kind} @done=${this.closed}></hera-thing>` : nothing}
      ${this.gift ? html`<hera-gift .host=${this.host} .person=${this.gift.p} .gift=${this.gift.g} @done=${this.closed}></hera-gift>` : nothing}</div>`;
  }
}

export class HeraDates extends HeraList {
  protected here = 'dates'; protected kind = 'date';
  private get rows() { return (this.items || []).flatMap(p => p.dates.map((d: any) => ({ p, d }))).sort((a, b) => a.d.in_days - b.d.in_days); }
  protected words(): [string, string] {
    const x = this.rows[0];
    return x ? [tr('{0}, {1}.', cap(longDay(x.d.next)), x.p.name), tr('{0} {1}. I tell you in time for each of them.', x.d.label, inDays(x.d.in_days))] : [tr('No date to remember yet.'), tr('Birthdays, anniversaries, name days: I put them in the calendar and tell you in time.')];
  }
  protected cards() {
    const months = [...new Set(this.rows.map(x => monthOf(x.d.next)))];
    return months.map(m => html`<div class="card"><h2>${m}</h2>${this.rows.filter(x => monthOf(x.d.next) === m).map(({ p, d }) => html`<button class="who" @click=${() => this.host.navigate('person/' + p.id)}>${face(p)}
      <span><b>${p.name}</b><small>${d.label}${d.turns && d.kind === 'birthday' ? `, ${tr('turns {0}', d.turns)}` : ''}</small></span><span class="at">${weekDay(d.next)}</span></button>`)}</div>`);
  }
}

export class HeraGifts extends HeraList {
  protected here = 'gifts'; protected kind = 'gift';
  private rows(state: string) { return (this.items || []).flatMap(p => p.gifts.filter((g: any) => g.state === state).map((g: any) => ({ p, g }))); }
  protected words(): [string, string] {
    const get = this.rows('planned').length, ideas = this.rows('idea').length;
    return [get ? get === 1 ? tr('One gift to get.') : tr('{0} gifts to get.', get) : ideas ? ideas === 1 ? tr('One idea set aside.') : tr('{0} ideas set aside.', ideas) : tr('No gift idea yet.'),
      get || ideas ? tr('Press one to get a reminder, or to mark it as given.') : tr('When you tell me that someone would like something, I write it here.')];
  }
  protected cards() {
    return ([['planned', tr('To get')], ['idea', tr('Ideas')], ['given', tr('Already given')]] as const).map(([state, name]) => { const rows = this.rows(state); return rows.length ? html`<div class="card"><h2>${name}</h2>${rows.map(x => html`<button class="who" @click=${() => (this.gift = x)}>${face(x.p)}
      <span><b>${x.g.text}</b><small>${x.p.name}</small></span>${state === 'idea' ? nothing : html`<span class="at">${giftState(x.g)}</span>`}</button>`)}</div>` : nothing; });
  }
}
