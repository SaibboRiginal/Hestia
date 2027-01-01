/**
 * <iris-email> — the mail of today (docs/work/2026-12-22-pages-redesign §3.9): list on the left, the open email on the
 * right. The list by groups (who waits first, the others closed) or by date, remembered; under the email what was
 * already taken care of.
 */
import { HestiaElement, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, Group, Mail, Today, hue, mailSide, mailStyles, narrow, row, theirs, trouble, troubleLine } from './util';

export class IrisEmail extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true }, byDate: { state: true }, opened: { state: true }, writing: { state: true } };
  declare d: Today | null | undefined; declare byDate: boolean; declare opened: Set<string>; declare writing: boolean;
  private timer = 0; private looks = 0; private shown = ""; private shut = new Set<string>();
  static styles = [...HestiaElement.styles, talkStyles, mailStyles, css`
    .mine h2 { font-size: 16px; margin-bottom: 11px; } .did { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 230px), 1fr)); gap: 4px 14px; } .did button { display: flex; gap: 12px; align-items: center; padding: 8px; margin: 0 -8px; border: 0; border-radius: 14px; background: none; font: inherit; color: var(--text); text-align: left; cursor: pointer; } .did button:hover { background: var(--surface-2); } .did small { display: block; color: var(--text-3); font-size: 13.5px; }
    .none { padding: 6px 11px 14px; color: var(--text-3); }`];
  constructor() { super(); this.d = undefined; this.byDate = false; this.opened = new Set(); this.writing = false; }
  connectedCallback() {
    this.byDate = this.host.config.get('by_date', false);
    super.connectedCallback();
    mailSide(this.host, 'email'); void this.load();
    for (const e of ['refresh', 'visible'] as const) this.onHost(e, () => void this.load());
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); }
  private async load() {
    const r = await this.host.api<Today>('GET', `${API}/today`);
    if (!r.ok) { this.d ??= null; return; }
    this.d = r.data; mailSide(this.host, 'email', r.data.waiting.length);
    // The mailbox is being looked at behind: come back for what it finds, a few times and no more.
    clearTimeout(this.timer);
    // While the owner solves it on Google's page, for as long as this page is looked at.
    if (r.data.problem) this.timer = window.setTimeout(() => void (document.hidden ? this.wait() : this.load()), theirs(r.data.problem) ? 8000 : 30000);
    else if ((r.data.looking || r.data.unsorted) && this.looks++ < 5) this.timer = window.setTimeout(() => void this.load(), 3500); else this.looks = 0;
  }
  private wait() { this.timer = window.setTimeout(() => void (document.hidden ? this.wait() : this.load()), 8000); }
  private get here(): string {
    const id = this.ctx?.query?.id;
    if (id || narrow()) return id || '';
    // The one already open stays open when another arrives: an answer may be half written in it.
    const all = [...(this.d?.waiting ?? []), ...(this.d?.groups ?? []).flatMap(g => g.items)];
    if (!all.some(m => m.id === this.shown)) this.shown = this.d?.waiting[0]?.id ?? this.d?.groups[0]?.items[0]?.id ?? '';
    return this.shown;
  }
  private open = (m: Mail) => this.host.navigate('email', { id: m.id });
  private mode(on: boolean) { this.byDate = on; void this.host.config.set('by_date', on); }

  private heading(d: Today): string {
    const n = d.waiting.length;
    if (!d.synced_at && !d.arrived) return tr('I am looking at your mailbox…');
    return n ? n === 1 ? tr('{0} waits for your answer.', d.waiting[0].who) : tr('{0} emails wait for your answer.', n) : tr('Nobody waits for your answer.');
  }
  private under(d: Today): string {
    if (!d.arrived) return d.synced_at ? tr('Nothing arrived since yesterday.') : '';
    const mine = d.groups.filter(g => g.done).reduce((a, g) => a + g.items.filter(m => m.mine).length, 0), all = tr('Since yesterday {0} arrived.', plural(d.arrived, 'email', 'emails'));
    return mine ? `${all} ${mine === 1 ? tr('I took care of one.') : tr('I took care of {0}.', mine)}` : all;
  }
  private group(g: Group, here: string) {
    const on = !this.shut.has(g.id) && (this.opened.has(g.id) || g.items.some(m => m.id === here));
    const hint = g.items.length === 1 ? g.items[0].line || g.items[0].subject : g.done;
    return html`<div class="gs"><button class="g" aria-expanded=${on} @click=${() => { const s = new Set(this.opened); on ? (s.delete(g.id), this.shut.add(g.id)) : (s.add(g.id), this.shut.delete(g.id)); this.opened = s; if (on && g.items.some(m => m.id === here)) this.host.navigate('email'); }}>
      <span class="ic" style="--c:${hue(g.color)}"><hxk-icon name=${g.icon} size="17"></hxk-icon></span><span class="t"><b>${g.label}</b>${on ? '' : hint}</span><span class="n">${g.items.length}<hxk-icon name="chevron-right" size="15"></hxk-icon></span></button>
      ${on ? g.items.map(m => row(m, m.id === here, this.open)) : nothing}</div>`;
  }
  private list(d: Today, here: string) {
    const all = [...d.waiting, ...d.groups.flatMap(g => g.items)].sort((a, b) => (b.at || '').localeCompare(a.at || ''));
    return html`<div class="card list"><div class="seg" role="group" aria-label=${tr('How to see them')}><button aria-pressed=${!this.byDate} @click=${() => this.mode(false)}>${tr('By group')}</button><button aria-pressed=${this.byDate} @click=${() => this.mode(true)}>${tr('By date')}</button></div>
      ${this.byDate ? all.map(m => row(m, m.id === here, this.open)) : html`
        <div class="gs"><div class="g"><span class="ic" style="--c:var(--accent)"><hxk-icon name="mail" size="17"></hxk-icon></span><span class="t"><b>${tr('They wait for you')}</b></span><span class="n">${d.waiting.length}</span></div>
          ${d.waiting.length ? d.waiting.map(m => row(m, m.id === here, this.open, m.line)) : html`<div class="none">${tr('Nobody, for now.')}</div>`}</div>
        ${d.groups.map(g => this.group(g, here))}`}</div>`;
  }
  /** Only what a module really did: its own words. */
  private mine(d: Today) {
    const did = d.groups.filter(g => g.done && g.items.some(m => m.mine));
    return did.length ? html`<div class="card mine"><h2>${tr('I took care of these')}</h2><div class="did">${did.map(g => { const n = g.items.filter(m => m.mine).length; const [module, page] = g.page.split(':');
      return html`<button @click=${() => g.page ? this.host.navigate(page, {}, module) : this.opened = new Set([...this.opened, g.id])}><span class="ic" style="--c:${hue(g.color)}"><hxk-icon name=${g.icon} size="17"></hxk-icon></span><span>${g.label}: ${plural(n, 'email', 'emails')}<small>${g.done}</small></span></button>`; })}</div></div>` : nothing;
  }
  render() {
    const d = this.d;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const here = this.here, empty = !d.arrived && !d.waiting.length, reading = !!this.ctx?.query?.id;
    const mail = [...d.waiting, ...d.groups.flatMap(g => g.items)].find(m => m.id === here);
    return html`<div class="page">
      <hxk-hero kicker=${tr('Email')} heading=${theirs(d.problem) && !d.arrived ? tr('I cannot see your emails yet.') : this.heading(d)} sub=${d.problem ? '' : this.under(d)}>
        ${theirs(d.problem) ? nothing : html`<hxk-button variant="primary" @click=${() => (this.writing = true)}>${tr('v::Write')}</hxk-button>`}</hxk-hero>
      ${d.problem && empty ? trouble(this.host, d.problem, () => void this.load(), d.fix_url) : html`${troubleLine(this.host, d.problem, d.fix_url)}<div class="split" ?data-open=${reading}>${this.list(d, here)}
        <div class="r">${here ? html`<iris-mail class="reader" .host=${this.host} .ctx=${this.ctx} mail=${here} @changed=${() => { this.shown = ''; void this.load(); }} @back=${() => this.host.navigate('email')}></iris-mail>` : nothing}${reading && narrow() ? nothing : this.mine(d)}</div></div>`}
      <hxk-say about=${mail?.subject || ''} placeholder=${mail ? tr('Answer {0} that…', mail.who.split(' ')[0]) : tr('Write to the plumber that…')} .hints=${{ page: 'email', ...(mail ? { email_id: mail.id, from: mail.who, subject: mail.subject } : {}) }}></hxk-say>
      ${this.writing ? html`<iris-write .host=${this.host} .people=${[...new Map([...d.waiting, ...(d.groups.find(g => g.id === 'person')?.items ?? [])].map(m => [m.address, m])).values()]} @close=${() => (this.writing = false)}></iris-write>` : nothing}
    </div>`;
  }
}
