/**
 * <iris-email> — the emails of today, <iris-box> — everything, sent, archived, bin (docs/work/2027-01-01-mail-and-expenses §3.6): one long
 * list; the email opens over it, or stays beside it while its pin is on; on the phone it covers the screen. The list and the email
 * scroll on their own and nothing covers them.
 */
import { HestiaElement, css, html, nothing, plural, repeat, tr } from '@hestia/webui-sdk';
import { API, Group, Mail, Today, change, face, mailSide, mailStyles, narrow, theirs, trouble, troubleLine, when } from './util';

const TITLES: Record<string, [string, string]> = { all: ['All your emails.', 'Search for a name, a word, a shop.'], sent: ['What you wrote.', 'Newest first.'], archive: ['What you put away.', 'Out of the inbox, never lost.'], trash: ['What you threw away.', 'Gmail empties it after 30 days.'] };

export class IrisEmail extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true }, items: { state: true }, problem: { state: true }, fix: { state: true }, group: { state: true }, picked: { state: true }, q: { state: true }, limit: { state: true }, more: { state: true }, busy: { state: true }, pinned: { state: true }, wide: { state: true }, writing: { state: true } };
  declare d: Today | undefined; declare items: Mail[] | undefined; declare problem: string; declare fix: string; declare group: string; declare picked: Set<string>; declare q: string; declare limit: number; declare more: boolean;
  declare busy: boolean; declare pinned: boolean; declare wide: boolean; declare writing: boolean;
  private timer = 0; private looks = 0; private turn = 0; private last = '';
  static styles = [...HestiaElement.styles, mailStyles, css`
    .both { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); gap: 14px; } .both.pin { grid-template-columns: minmax(300px, 1fr) minmax(0, 1.75fr); }
    .scr { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 5px 6px 12px; } .pane:not(.mail) .scr { padding-bottom: 76px; }
    .tb { flex: none; display: flex; align-items: center; gap: 8px; padding: 7px 12px; border-bottom: 1px solid var(--border); min-height: 38px; font-size: 14px; } .tb.on { background: var(--accent-soft); font-weight: 600; } .tb .g { flex: 1; } .tb input[type=search] { flex: 1; min-width: 0; height: 36px; border: 0; background: none; font-size: 15px; }
    .m { display: flex; align-items: center; gap: 10px; padding: 0 8px 0 10px; border-radius: 14px; cursor: pointer; position: relative; content-visibility: auto; contain-intrinsic-size: auto 46px; } .m:hover { background: var(--surface-2); } .m.new { background: color-mix(in srgb, var(--accent) 6%, transparent); } .m[aria-current=true] { background: var(--accent-soft); }
    input[type=checkbox] { width: 19px; height: 19px; flex: none; margin: 0; accent-color: var(--accent); cursor: pointer; } .pick { display: grid; place-items: center; padding: 12px 2px; cursor: pointer; }
    .dot { width: 9px; height: 9px; flex: none; border-radius: 50%; } .new .dot { background: var(--accent); }
    .o { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; border: 0; background: none; color: var(--text-2); font: inherit; font-size: 14.5px; text-align: left; cursor: pointer; padding: 7px 0; min-height: 44px; }
    .o b { flex: 0 0 190px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .o .s { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .o .s i { font-style: normal; color: var(--text-3); } .o time { flex: none; color: var(--text-3); font-size: 13px; }
    .new .o b, .new .o .s em { font-weight: 700; color: var(--text); } .o .s em { font-style: normal; color: var(--text); }
    .q { display: none; } @media (hover: hover) { .m:hover .q, .m:focus-within .q { display: flex; } .m:hover time { display: none; } }
    .pin .o, .slim .o { flex-wrap: wrap; column-gap: 8px; row-gap: 0; } .pin .o b { flex: 1 1 0; min-width: 0; } .pin .o .s { order: 3; flex: 1 0 100%; } .pin .o .s i { display: none; }
    .over { --bar-end: 34px; position: absolute; top: 12px; right: 16px; bottom: 16px; width: min(900px, 64%); z-index: 4; box-shadow: var(--shadow-3); background: linear-gradient(var(--surface), var(--surface)), var(--bg); animation: in .18s var(--ease, ease-out); } .over.wide { width: calc(100% - 32px); }
    @keyframes in { from { transform: translateX(30px); opacity: 0; } } @keyframes up { from { transform: translateY(100%); } }
    dialog { position: fixed; inset: 0; width: 100%; height: 100dvh; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; background: linear-gradient(var(--surface), var(--surface)), var(--bg); } dialog[open] { display: flex; flex-direction: column; animation: up .24s var(--ease, ease-out); } dialog::backdrop { background: none; }
    iris-mail { flex: 1; min-height: 0; }
    @media (max-width: 860px) { .o { flex-wrap: wrap; column-gap: 8px; row-gap: 0; } .o b { flex: 1 1 0; min-width: 0; } .o .s { order: 3; flex: 1 0 100%; } .o .s i { display: none; } .m { padding: 0 8px 0 6px; } .tb .desk { display: none; } }
    @media (prefers-reduced-motion: reduce) { .over, dialog[open] { animation: none; } }`];
  constructor() { super(); this.d = undefined; this.items = undefined; this.problem = ''; this.fix = ''; this.group = ''; this.picked = new Set(); this.q = ''; this.limit = 50; this.more = false; this.busy = false; this.pinned = false; this.wide = false; this.writing = false; }
  private get box() { const id = this.ctx?.id || ''; return id in TITLES ? id : 'email'; }
  private get open() { return String(this.ctx?.query?.id ?? ''); }
  private esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && this.open && !this.writing && !narrow()) this.show(''); };
  connectedCallback() {
    this.pinned = this.host.config.get('pinned', false); this.q = this.ctx?.query?.q ?? '';
    super.connectedCallback(); document.addEventListener('keydown', this.esc);
    mailSide(this.host, this.box); void this.load();
    for (const e of ['refresh', 'visible'] as const) this.onHost(e, () => void this.load());
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); document.removeEventListener('keydown', this.esc); }
  willUpdate(ch: Map<string, unknown>) {
    const old = ch.get('ctx') as this['ctx'] | undefined;
    if (old && old.id !== this.ctx?.id) { this.items = undefined; this.group = ''; this.picked = new Set(); this.q = ''; this.limit = 50; mailSide(this.host, this.box); void this.load(); }
  }
  updated() { const d = this.renderRoot.querySelector('dialog'); if (d && !d.open) d.showModal(); }

  private async load() {
    const turn = ++this.turn, box = this.box;
    clearTimeout(this.timer);
    if (box !== 'email') {
      this.busy = true;
      const r = await this.host.api('GET', `${API}/box`, { query: { box, q: this.q.trim(), limit: this.limit } });
      if (turn !== this.turn) return;
      this.busy = false; this.problem = r.ok ? r.data.problem : 'offline'; this.fix = r.ok ? r.data.fix_url || '' : '';
      if (this.problem && this.isConnected) this.timer = window.setTimeout(() => void this.load(), 15000);
      if (r.ok) { this.items = r.data.items; this.more = !!r.data.more && this.limit < 120; } else this.items ??= [];
      return;
    }
    const r = await this.host.api<Today>('GET', `${API}/today`);
    if (turn !== this.turn) return;
    if (!r.ok) { this.problem = 'offline'; this.items ??= []; return; }
    this.d = r.data; this.problem = r.data.problem; this.fix = r.data.fix_url || ''; mailSide(this.host, 'email', r.data.unread);
    this.items = [...r.data.waiting, ...r.data.groups.flatMap(g => g.items)].sort((a, b) => (b.at || '').localeCompare(a.at || ''));
    if (this.group && this.group !== 'waiting' && !r.data.groups.some(g => g.id === this.group)) this.group = '';
    // The mailbox is being looked at behind: come back for what it finds, a few times and no more. While the owner solves something on
    // Google's page, for as long as this page is looked at.
    if (r.data.problem) this.timer = window.setTimeout(() => void (document.hidden ? this.wait() : this.load()), theirs(r.data.problem) ? 8000 : 30000);
    else if ((r.data.looking || r.data.unsorted) && this.looks++ < 8) this.timer = window.setTimeout(() => void this.load(), 3500); else this.looks = 0;
  }
  private wait() { this.timer = window.setTimeout(() => void (document.hidden ? this.wait() : this.load()), 8000); }
  private show(id: string) { this.last = id || this.last; if (!id) this.wide = false; this.host.navigate(this.box, { ...(id ? { id } : {}), ...(this.q ? { q: this.q } : {}) }); }
  private search(v: string) { this.q = v; this.limit = 50; clearTimeout(this.timer); this.timer = window.setTimeout(() => void this.load(), 450); }
  private pin() { this.pinned = !this.pinned; this.wide = false; void this.host.config.set('pinned', this.pinned); }

  /** What was just done is seen at once, before the mailbox is read again. */
  private local(ids: string[], what: string) {
    const leaves = ['archive', 'trash', 'untrash', 'inbox'].includes(what) && !(what === 'archive' && this.box === 'all');
    this.items = leaves ? this.items?.filter(m => !ids.includes(m.id)) : this.items?.map(m => ids.includes(m.id) ? { ...m, unread: what === 'unread' } : m);
  }
  private async act(ids: string[], what: string) {
    if (await change(this.host, ids, what, () => void this.load())) { this.local(ids, what); this.picked = new Set(); if (ids.includes(this.open) && what !== 'read') this.show(''); }
  }
  private did(what: string) {
    if (what === 'read') { const m = this.items?.find(x => x.id === this.open); if (!m?.unread) return; this.local([this.open], 'read'); if (this.d) mailSide(this.host, this.box, this.d.unread = Math.max(0, this.d.unread - 1)); return; }
    void this.load();
  }

  private heading(): [string, string] {
    if (this.box !== 'email') return [tr(TITLES[this.box][0]), tr(TITLES[this.box][1])];
    const d = this.d;
    if (!d) return [tr('Email'), ''];
    if (theirs(d.problem) && !d.arrived) return [tr('I cannot see your emails yet.'), ''];
    if (!d.synced_at && !d.arrived) return [tr('I am looking at your mailbox…'), ''];
    const n = d.waiting.length, mine = d.groups.filter(g => g.done).reduce((a, g) => a + g.items.filter(m => m.mine).length, 0);
    const all = d.arrived ? tr('Since yesterday {0} arrived.', plural(d.arrived, 'email', 'emails')) : tr('Nothing arrived since yesterday.');
    return [n ? n === 1 ? tr('{0} waits for your answer.', d.waiting[0].who) : tr('{0} emails wait for your answer.', n) : tr('Nobody waits for your answer.'),
      mine ? `${all} ${mine === 1 ? tr('I took care of one.') : tr('I took care of {0}.', mine)}` : all];
  }
  private seen(): Mail[] {
    const d = this.d, all = this.items ?? [];
    if (this.box !== 'email' || !this.group || !d) return all;
    const ids = new Set((this.group === 'unread' ? all.filter(m => m.unread) : this.group === 'waiting' ? d.waiting : d.groups.find(g => g.id === this.group)?.items ?? []).map(m => m.id));
    return all.filter(m => ids.has(m.id));
  }
  private chips() {
    const d = this.d;
    if (!d || this.box !== 'email' || !this.items?.length) return nothing;
    const unread = this.items.filter(m => m.unread).length, chip = (id: string, label: string, n: number) => html`<button aria-pressed=${this.group === id} @click=${() => { this.group = this.group === id ? '' : id; this.picked = new Set(); }}>${label} <i>${n}</i></button>`;
    return html`<div class="chips" role="group" aria-label=${tr('Which emails')}>${chip('', tr('pl.f::All'), this.items.length)}${unread ? chip('unread', tr('To read'), unread) : nothing}${d.waiting.length ? chip('waiting', tr('They wait for you'), d.waiting.length) : nothing}${d.groups.map((g: Group) => chip(g.id, g.label, g.items.length))}</div>`;
  }
  private bar(list: Mail[]) {
    const ids = [...this.picked], n = ids.length, all = n > 0 && n >= list.length;
    const tool = (icon: string, label: string, what: string) => html`<hxk-button size="sm" variant="ghost" icon=${icon} title=${label} @click=${() => void this.act(ids, what)}><span class="desk">${label}</span></hxk-button>`;
    const box = html`<input type="checkbox" aria-label=${tr('Choose all')} .checked=${all} .indeterminate=${n > 0 && !all} @change=${() => (this.picked = new Set(all ? [] : list.map(m => m.id)))}>`;
    if (n) return html`<div class="tb on">${box}<span>${n === 1 ? tr('One chosen') : tr('{0} chosen', n)}</span><span class="g"></span>
      ${this.box === 'sent' ? nothing : this.items!.some(m => this.picked.has(m.id) && m.unread) ? tool('mail-open', tr('Mark as read'), 'read') : tool('mail', tr('Mark as unread'), 'unread')}
      ${this.box === 'trash' ? tool('undo', tr('Out of the bin'), 'untrash') : html`${this.box === 'archive' ? tool('mail', tr('Back in the inbox'), 'inbox') : this.box === 'sent' ? nothing : tool('archive', tr('v::Archive'), 'archive')}${tool('trash', tr('To the bin'), 'trash')}`}</div>`;
    return html`<div class="tb">${list.length ? box : nothing}${this.box === 'email' ? html`<span class="muted">${tr('Choose more than one to put them away together')}</span>`
      : html`<input type="search" placeholder=${tr('Search the emails')} aria-label=${tr('Search the emails')} .value=${this.q} @input=${(e: any) => this.search(e.target.value)}>`}</div>`;
  }
  private row(m: Mail) {
    const on = this.picked.has(m.id), quick = (icon: string, label: string, what: string) => html`<hxk-button size="sm" variant="ghost" icon=${icon} title=${label} @click=${() => void this.act([m.id], what)}></hxk-button>`;
    return html`<div class="m ${m.unread ? 'new' : ''}" aria-current=${m.id === this.open}><label class="pick"><input type="checkbox" aria-label=${tr('Choose {0}', m.who)} .checked=${on} @change=${() => { const s = new Set(this.picked); on ? s.delete(m.id) : s.add(m.id); this.picked = s; }}></label>
      <span class="dot" title=${m.unread ? tr('To read') : nothing}></span><button class="o" @click=${() => this.show(m.id)}>${face(m.who)}<b>${m.who}</b><span class="s"><em>${m.line || m.subject || m.words}</em>${m.words && m.words !== m.subject ? html` <i>${m.words}</i>` : nothing}</span><time>${when(m.at)}</time></button>
      ${this.box === 'email' || this.box === 'all' ? html`<span class="q">${m.unread ? quick('mail-open', tr('Mark as read'), 'read') : quick('mail', tr('Mark as unread'), 'unread')}${quick('archive', tr('v::Archive'), 'archive')}${quick('trash', tr('To the bin'), 'trash')}</span>` : nothing}</div>`;
  }
  private reader(phone: boolean) {
    const id = this.open;
    if (!id) return this.pinned && !phone ? html`<div class="pane mail" data-perch="read"><hxk-empty icon="mail" heading=${tr('Choose an email')}>${tr('It opens here and stays beside the list.')}</hxk-empty></div>` : nothing;
    const mail = html`<iris-mail .host=${this.host} .ctx=${this.ctx} mail=${id} box=${this.box} ?pinned=${this.pinned} ?wide=${this.wide} @close=${() => this.show('')} @pin=${() => this.pin()} @wide=${() => (this.wide = !this.wide)} @changed=${(e: CustomEvent) => this.did(e.detail)}></iris-mail>`;
    return phone ? html`<dialog aria-label=${tr('The email')} @cancel=${(e: Event) => { e.preventDefault(); this.show(''); }}>${mail}</dialog>`
      : html`<section class="pane mail ${this.pinned ? '' : `over ${this.wide ? 'wide' : ''}`}" data-perch="read" aria-label=${tr('The email')}>${mail}</section>`;
  }
  render() {
    const [title, sub] = this.heading(), list = this.seen(), phone = narrow(), people = [...new Map((this.items ?? []).filter(m => m.address).map(m => [m.address, m])).values()];
    return html`<div class="wrapper"><div class="top"><h1>${title}${sub && !(phone && this.box !== 'email') ? html`<small>${sub}</small>` : nothing}</h1>${theirs(this.problem) ? nothing : html`<hxk-button variant="primary" icon="edit" @click=${() => (this.writing = true)}>${tr('v::Write')}</hxk-button>`}</div>
      ${this.problem && this.items && !this.items.length ? trouble(this.host, this.problem, () => void this.load(), this.fix) : html`${troubleLine(this.host, this.problem, this.fix)}${this.d && !this.d.may_change && this.box === 'email' ? html`<div class="card warn"><hxk-icon name="info" size="18"></hxk-icon><span>${tr('I can read your emails but not change them: what you mark as read here stays unread in Gmail.')}</span><hxk-button size="sm" @click=${() => this.host.openConnection('hecate.google', true)}>${tr('Link Google again')}</hxk-button></div>` : nothing}${this.chips()}
      <div class="both ${this.pinned && !phone ? 'pin' : ''}"><div class="pane" data-perch="read">${this.bar(list)}<div class="scr">${this.items === undefined ? html`<hxk-state kind="loading"></hxk-state>`
        : list.length ? repeat(list, m => m.id, m => this.row(m)) : html`<hxk-state kind="empty" text=${this.q ? tr('No email with these words') : tr('Nothing here.')}></hxk-state>`}
        ${this.more ? html`<div style="text-align:center;margin-top:8px"><hxk-button variant="ghost" ?loading=${this.busy} @click=${() => { this.limit += 50; void this.load(); }}>${tr('Show more')}</hxk-button></div>` : nothing}</div></div>${this.pinned || phone ? this.reader(phone) : nothing}</div>
        ${this.pinned || phone ? nothing : this.reader(false)}`}
      ${this.writing ? html`<iris-write .host=${this.host} .people=${people} @close=${() => (this.writing = false)}></iris-write>` : nothing}</div>`;
  }
}

export class IrisBox extends IrisEmail {}
