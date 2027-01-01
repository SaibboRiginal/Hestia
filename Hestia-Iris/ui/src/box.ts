/** <iris-box> — the whole mailbox, or the sent emails (page `sent`): search, list, the open email beside. */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { API, Mail, mailSide, mailStyles, narrow, row, trouble } from './util';

export class IrisBox extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, q: { state: true }, limit: { state: true }, more: { state: true }, problem: { state: true }, fix: { state: true }, busy: { state: true } };
  declare items: Mail[] | undefined; declare q: string; declare limit: number; declare more: boolean; declare problem: string; declare fix: string; declare busy: boolean;
  private timer = 0; private turn = 0;
  static styles = [...HestiaElement.styles, talkStyles, mailStyles, css`.f { width: 100%; box-sizing: border-box; height: 42px; border-radius: 14px; font-size: 15px; margin-bottom: 8px; }`];
  constructor() { super(); this.items = undefined; this.q = ''; this.limit = 40; this.more = false; this.problem = ''; this.fix = ''; this.busy = false; }
  private get box() { return this.ctx?.id === 'sent' ? 'sent' : 'all'; }
  connectedCallback() { super.connectedCallback(); this.q = this.ctx?.query?.q ?? ''; mailSide(this.host, this.box); void this.load(); this.onHost('refresh', () => void this.load()); }
  private async load() {
    const turn = ++this.turn;
    this.busy = true;
    const r = await this.host.api('GET', `${API}/box`, { query: { box: this.box, q: this.q.trim(), limit: this.limit } });
    if (turn !== this.turn) return;
    this.busy = false;
    this.problem = r.ok ? r.data.problem : 'offline'; this.fix = r.ok ? r.data.fix_url || '' : '';
    if (this.problem && this.isConnected) { clearTimeout(this.timer); this.timer = window.setTimeout(() => void this.load(), 15000); }
    if (r.ok) { this.items = r.data.items; this.more = !!r.data.more && this.limit < 120; } else this.items ??= [];
  }
  private search(v: string) { this.q = v; this.limit = 40; clearTimeout(this.timer); this.timer = window.setTimeout(() => void this.load(), 450); }
  render() {
    const items = this.items ?? [], reading = !!this.ctx?.query?.id, here = this.ctx?.query?.id || (narrow() ? '' : items[0]?.id ?? '');
    const sent = this.box === 'sent';
    return html`<div class="page">
      <hxk-hero kicker=${tr('Email')} heading=${sent ? tr('What you wrote.') : tr('All your emails.')} sub=${sent ? tr('Newest first.') : tr('Search for a name, a word, a shop.')}></hxk-hero>
      ${this.problem && !items.length ? trouble(this.host, this.problem, () => void this.load(), this.fix) : html`<div class="split" ?data-open=${reading}>
        <div class="card list"><input class="f" type="search" placeholder=${tr('Search the emails')} aria-label=${tr('Search the emails')} .value=${this.q} @input=${(e: any) => this.search(e.target.value)}>
          ${this.items === undefined ? html`<hxk-state kind="loading"></hxk-state>` : items.length ? items.map(m => row(m, m.id === here, x => this.host.navigate(this.box, { id: x.id, ...(this.q ? { q: this.q } : {}) }))) : html`<hxk-state kind="empty" text=${tr('No email with these words')}></hxk-state>`}
          ${this.more ? html`<div style="text-align:center;margin-top:8px"><hxk-button variant="ghost" ?loading=${this.busy} @click=${() => { this.limit += 40; void this.load(); }}>${tr('Show more')}</hxk-button></div>` : nothing}</div>
        <div class="r">${here ? html`<iris-mail class="reader" .host=${this.host} .ctx=${this.ctx} mail=${here} @back=${() => this.host.navigate(this.box, this.q ? { q: this.q } : {})}></iris-mail>` : nothing}</div></div>`}
      <hxk-say about=${items.find(m => m.id === here)?.subject || ''} placeholder=${tr('Find me the email with the tickets…')} .hints=${{ page: sent ? 'sent emails' : 'all the emails', ...(here ? { email_id: here } : {}) }}></hxk-say>
    </div>`;
  }
}
