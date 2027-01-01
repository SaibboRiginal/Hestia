/**
 * <plutus-transactions> — search among all the expenses: words, category, account, month or the last year.
 * <plutus-transaction>  — one movement: edit, change category (and «always for this merchant»), links, delete.
 * <plutus-tx-form>      — add / edit window (event 'close', detail = saved row or null); `preset` = category chosen already.
 */
import { HestiaElement, css, html, nothing, locale, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, SOURCE, addMonths, call, catIcon, dayLabel, diary, meta, money, moneySide, plutusStyles, spentText, today, txRow } from './util';

export class PlutusTxForm extends HestiaElement {
  static properties = { ...HestiaElement.properties, tx: { attribute: false }, preset: {}, m: { state: true }, f: { state: true }, busy: { state: true } };
  declare tx: any;
  declare preset: string;
  declare m: any;
  declare f: any;
  declare busy: boolean;
  static styles = [...HestiaElement.styles, plutusStyles, css`.hm { font-size: 26px; font-weight: 700; height: 58px; } .form input:not([type=checkbox]), .form select { min-height: 42px; border-radius: 12px; width: 100%; font-size: 15px; } .form label { font-size: 13.5px; } .hm.hm { font-size: 26px; }`];
  constructor() { super(); this.tx = null; this.preset = ''; this.m = null; this.f = {}; this.busy = false; }
  async connectedCallback() {
    super.connectedCallback();
    const t = this.tx || {};
    this.f = { type: t.amount > 0 ? 'income' : 'expense', amount: t.amount ? String(Math.abs(t.amount)).replace('.', ',') : '',
      merchant: t.merchant || '', category: t.category || this.preset || '', date: t.date || today(), account: t.account || 'cash',
      notes: t.notes || '', learn: false };
    this.m = await meta(this.host);
  }
  private set(k: string, v: any) { this.f = { ...this.f, [k]: v }; }
  private async save() {
    const f = this.f;
    if (!String(f.amount).trim()) { this.host.toast(tr('The amount is missing'), 'warning'); return; }
    this.busy = true;
    const body: any = { amount: f.amount, type: f.type, merchant: f.merchant, date: f.date, account: f.account, notes: f.notes };
    if (f.category) body.category = f.category;
    const r = this.tx?.id ? await call(this.host, 'PUT', `${API}/transactions/${this.tx.id}`, { body: { ...body, learn: f.learn } })
      : await call(this.host, 'POST', `${API}/transactions`, { body: { ...body, source: 'manual' } });
    this.busy = false;
    if (r.ok) { this.host.toast(this.tx?.id ? tr('Saved') : tr('Recorded: {0}', money(r.data.amount, r.data.currency, true)), 'success'); this.close(r.data); }
  }
  private close(saved: any = null) { this.dispatchEvent(new CustomEvent('close', { detail: saved, bubbles: true, composed: true })); }
  render() {
    const f = this.f;
    const cats = (this.m?.categories || []).filter((c: any) => f.type === 'income' ? c.kind !== 'expense' : c.kind !== 'income');
    return html`<hxk-dialog open heading=${this.tx?.id ? tr('Edit the expense') : f.type === 'income' ? tr('Write an income') : tr('Write an expense')} @close=${(e: Event) => { e.stopPropagation(); this.close(); }}>
      <div class="form">
        <label class="full">${tr("How much")}<input class="hm" inputmode="decimal" placeholder="0,00" .value=${f.amount} @input=${(e: any) => this.set('amount', e.target.value)}></label>
        <label class="full">${tr("Where / what")}<input placeholder=${tr("e.g. supermarket, bar, rent")} .value=${f.merchant} @input=${(e: any) => this.set('merchant', e.target.value)}></label>
        <label>${tr("Date")}<input type="date" .value=${f.date} @change=${(e: any) => this.set('date', e.target.value)}></label>
        <label>${tr("Category")}<select @change=${(e: any) => this.set('category', e.target.value)}>
          <option value="" ?selected=${!f.category}>${tr("You choose")}</option>
          ${cats.map((c: any) => html`<option value=${c.id} ?selected=${c.id === f.category}>${c.label}</option>`)}</select></label>
        <label>${tr("Paid with")}<select @change=${(e: any) => this.set('account', e.target.value)}>
          ${(this.m?.accounts || []).map((a: any) => html`<option value=${a.id} ?selected=${a.id === f.account}>${a.name}</option>`)}</select></label>
        <label>${tr("Money")}<select @change=${(e: any) => this.set('type', e.target.value)}>
          <option value="expense" ?selected=${f.type === 'expense'}>${tr('going out')}</option><option value="income" ?selected=${f.type === 'income'}>${tr('coming in')}</option></select></label>
        <label class="full">${tr("Notes")}<input .value=${f.notes} @input=${(e: any) => this.set('notes', e.target.value)}></label>
        ${this.tx?.id && f.merchant ? html`<label class="full" style="display:flex;align-items:center;gap:9px">
          <input type="checkbox" .checked=${f.learn} @change=${(e: any) => this.set('learn', e.target.checked)}>${tr('Always so for {0}', f.merchant)}</label>` : nothing}
      </div>
      <hxk-button slot="footer" variant="primary" ?loading=${this.busy} @click=${() => this.save()}>${tr("Save")}</hxk-button></hxk-dialog>`;
  }
}

export class PlutusTransactions extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, m: { state: true }, month: { state: true }, cat: { state: true }, account: { state: true },
    q: { state: true }, review: { state: true }, asked: { state: true }, limit: { state: true } };
  declare items: any[] | null | undefined; declare m: any; declare month: string; declare cat: string; declare account: string; declare q: string;
  declare review: boolean; declare asked: any; declare limit: number;
  private timer = 0;
  private turn = 0;
  static styles = [...HestiaElement.styles, talkStyles, plutusStyles, css`
    .f { display: flex; gap: 9px; flex-wrap: wrap; } .f input { flex: 1 1 240px; } .f input, .f select { min-height: 42px; border-radius: 13px; font-size: 15px; } .f select { flex: 0 1 auto; max-width: 100%; }
    @media (max-width: 480px) { .f input { flex-basis: 100%; } .f select { flex: 1 1 46%; } }`];
  constructor() { super(); this.items = undefined; this.m = null; this.month = ''; this.cat = ''; this.account = ''; this.q = ''; this.review = false; this.asked = null; this.limit = 200; }
  connectedCallback() {
    super.connectedCallback();
    moneySide(this.host, 'transactions');
    const q = this.ctx?.query || {};
    this.cat = q.category || ''; this.q = q.q || ''; this.review = q.review === '1'; this.month = q.month || ''; this.account = q.account || '';
    void this.load();
    this.onHost('refresh', () => this.load());
  }
  private async load() {
    const turn = ++this.turn;
    this.m = await meta(this.host);
    const query: any = { limit: 3000 };
    if (this.review) query.status = 'to_review'; else if (this.month) query.month = this.month;
    if (this.cat) query.category = this.cat;
    if (this.account) query.account = this.account;
    if (this.q.trim()) query.q = this.q.trim();
    const r = await this.host.api('GET', `${API}/transactions`, { query });
    if (turn === this.turn) this.items = r.ok ? r.data.items : null;
  }
  private search(v: string) { this.q = v; clearTimeout(this.timer); this.timer = window.setTimeout(() => this.load(), 300); }
  private months() {
    const now = this.m?.month || today();
    return Array.from({ length: 13 }, (_, n) => addMonths(now, -n)).map(d => [d, new Date(d + 'T12:00:00').toLocaleDateString(locale(), { month: 'long', year: 'numeric' })]);
  }
  render() {
    const cur = this.m?.currency || 'EUR', items = this.items || [];
    const count = plural(items.length, 'transaction', 'transactions');
    return html`<div class="page">
      <hxk-hero kicker=${tr('All the expenses')} heading=${this.items === undefined ? tr('Just a moment…') : this.review ? items.length ? tr('{0}: tell me what they were.', count) : tr('Nothing to ask you.') : items.length ? tr('{0}, {1} spent.', count, spentText(items, cur) || money(0, cur)) : tr('No expense like this.')}
        sub=${tr('Look for a shop, a note or a category.')}></hxk-hero>
      <div class="f"><input type="search" aria-label=${tr('Search')} placeholder=${tr("Search merchant or note")} .value=${this.q} @input=${(e: any) => this.search(e.target.value)}>
        <select aria-label=${tr('When')} @change=${(e: any) => { this.review = e.target.value === 'ask'; this.month = this.review ? '' : e.target.value; void this.load(); }}>
          <option value="">${tr('Always, any month')}</option><option value="ask" ?selected=${this.review}>${tr('Only what I have to tell you')}</option>${this.months().map(([v, l]) => html`<option value=${v} ?selected=${!!this.month && v.slice(0, 7) === this.month.slice(0, 7)}>${l}</option>`)}</select>
        <select aria-label=${tr('Category')} @change=${(e: any) => { this.cat = e.target.value; void this.load(); }}><option value="">${tr("All categories")}</option>
          ${(this.m?.categories || []).map((c: any) => html`<option value=${c.id} ?selected=${c.id === this.cat}>${c.label}</option>`)}</select>
        <select aria-label=${tr('Paid with')} @change=${(e: any) => { this.account = e.target.value; void this.load(); }}><option value="">${tr("All accounts")}</option>
          ${(this.m?.accounts || []).map((a: any) => html`<option value=${a.id} ?selected=${a.id === this.account}>${a.name}</option>`)}</select></div>
      ${this.items === undefined ? html`<hxk-state kind="loading"></hxk-state>` : this.items === null ? html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`
        : items.length ? html`<div class="card">${diary(this.host, items.slice(0, this.limit), cur, t => (this.asked = t))}
          ${items.length > this.limit ? html`<div style="text-align:center;margin-top:12px"><hxk-button variant="ghost" @click=${() => (this.limit += 300)}>${tr('Show more')}</hxk-button></div>` : nothing}</div>` : nothing}
      <hxk-say placeholder=${tr('How much did I spend at restaurants since summer?')} .hints=${{ page: 'expenses', ...(this.q ? { search: this.q } : {}), ...(this.cat ? { category: this.cat } : {}) }}></hxk-say>
      ${this.asked ? html`<plutus-what .host=${this.host} .tx=${this.asked} @done=${(e: CustomEvent) => { this.asked = null; if (e.detail) void this.load(); }}></plutus-what>` : nothing}
    </div>`;
  }
}

export class PlutusTransaction extends HestiaElement {
  static properties = { ...HestiaElement.properties, t: { state: true }, m: { state: true }, edit: { state: true }, asked: { state: true }, letter: { state: true } };
  declare t: any;
  declare m: any;
  declare letter: any;
  declare edit: boolean;
  declare asked: boolean;
  static styles = [...HestiaElement.styles, talkStyles, plutusStyles, css`dl { display: grid; grid-template-columns: auto 1fr; gap: 9px 18px; margin: 0; font-size: 15px; } dt { color: var(--text-3); } dt, dd { align-self: center; } dd { margin: 0; overflow-wrap: anywhere; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; } .cat { display: inline-flex; align-items: center; gap: 9px; }
    .mail { display: flex; flex-direction: column; gap: 12px; } .from { display: flex; gap: 11px; align-items: center; } .from h2 { margin: 0; } .from small { color: var(--text-3); font-size: 14px; } .which { display: flex; gap: 6px; flex-wrap: wrap; } .in { max-height: 520px; overflow: auto; }`];
  constructor() { super(); this.t = undefined; this.m = null; this.edit = false; this.asked = false; this.letter = undefined; }
  connectedCallback() { super.connectedCallback(); moneySide(this.host, 'overview'); this.load(); this.onHost('refresh', () => this.load()); }
  private get txId() { return this.ctx?.params?.id || ''; }
  willUpdate(ch: Map<string, unknown>) { const old = ch.get('ctx') as this['ctx'] | undefined; if (old && old.params?.id !== this.ctx?.params?.id) void this.load(); }
  private async load() {
    this.m = await meta(this.host);
    const r = await this.host.api('GET', `${API}/transactions/${this.txId}`);
    this.t = r.ok ? r.data : r.status === 404 ? false : null;
    if (r.ok && (this.t.mails?.length || this.t.mail_ref)) void this.read(); else this.letter = undefined;
  }
  /** The email the expense comes from; `mail` = another one about the same purchase. */
  private async read(mail = '', pictures = false) {
    const id = this.txId, r = await this.host.api('GET', `${API}/transactions/${id}/mail`, { query: { mail, pictures } });
    if (id === this.txId) this.letter = r.ok ? r.data : { error: r.error || tr("I can't read this email right now") };
  }
  /** Where it comes from, first of all: the email itself, and the other ones about the same purchase. */
  private origin() {
    const t = this.t, d = this.letter, mails: any[] = t.mails || [];
    if (!mails.length && !t.mail_ref) return nothing;
    if (!d) return html`<div class="card"><hxk-state kind="loading"></hxk-state></div>`;
    if (d.error) return html`<div class="card"><h2>${tr('It comes from an email')}</h2><p class="muted">${d.error}</p></div>`;
    const names: Record<string, string> = { payment: tr('Payment'), refund: tr('Refund'), received: tr('Money received'), shipped: tr('Shipping'), delivered: tr('Delivery') };
    return html`<div class="card mail"><div class="from"><hxk-icon name="mail" size="18"></hxk-icon><div><h2>${tr('From an email of {0}', d.who)}</h2><small>${d.subject} · ${dayLabel(String(d.at || '').slice(0, 10))}</small></div></div>
      ${d.thing?.path?.length > 1 ? html`<hxk-path .steps=${d.thing.path}></hxk-path>` : nothing}
      ${mails.length > 1 ? html`<div class="which" role="group" aria-label=${tr('The emails of this purchase')}>${mails.map(x => html`<hxk-button size="sm" variant=${x.id === d.id ? 'primary' : 'ghost'} @click=${() => this.read(x.id)}>${names[x.kind] || tr('Email')}</hxk-button>`)}</div>` : nothing}
      <div class="in"><hxk-mail .mail=${{ ...d, who: '' }} @pictures=${() => this.read(d.id, true)}></hxk-mail></div></div>`;
  }
  private async confirmOk() { await call(this.host, 'PUT', `${API}/transactions/${this.t.id}`, { body: { status: 'confirmed' } }); this.load(); }
  private async unlink() { await call(this.host, 'PUT', `${API}/transactions/${this.t.id}`, { body: { linked_to: null } }); this.load(); }
  /** The photographed receipt, as it was sent. */
  private async receipt() {
    const r = await this.host.api('GET', `${API}/transactions/${this.t.id}/receipt`);
    if (!r.ok) { this.host.toast(tr("I can't open the receipt now"), 'warning'); return; }
    const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(r.data.data_b64), c => c.charCodeAt(0))], { type: r.data.mime }));
    const a = document.createElement('a');
    a.href = url; a.download = r.data.name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  private async deleteTx() {
    if (!(await this.host.confirm(tr('Delete the transaction?'), `${this.t.merchant || tr('Transaction')} ${money(this.t.amount, this.t.currency, true)}`, { label: tr('Delete'), danger: true }))) return;
    const r = await call(this.host, 'DELETE', `${API}/transactions/${this.t.id}`);
    if (r.ok) { this.host.toast(r.data.label, 'success'); this.host.navigate('overview'); }
  }
  render() {
    const t = this.t;
    if (t === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (t === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    if (t === false) return html`<div class="page"><hxk-state kind="empty" text=${tr("Transaction not found")}></hxk-state></div>`;
    const cur = t.currency || this.m?.currency || 'EUR';
    const accounts: Record<string, string> = Object.fromEntries((this.m?.accounts || []).map((a: any) => [a.id, a.name]));
    const others = (t.similar || []).filter((x: any) => x.id !== t.id), when = dayLabel(t.date);
    const same = others.filter((x: any) => x.amount < 0 && x.counted);
    return html`<div class="page">
      <hxk-hero kicker=${t.merchant || tr('Transaction')} heading=${t.amount > 0 ? tr('{0} came in.', money(t.amount, cur)) : tr('You spent {0}.', money(-t.amount, cur))}
        sub=${same.length > 1 ? tr('{0}. You usually spend about {1} here.', when, money(-same.reduce((a: number, x: any) => a + x.amount, 0) / same.length, cur)) : when}>
        <hxk-button variant="ghost" icon="trash" title=${tr('Delete')} @click=${() => this.deleteTx()}></hxk-button><hxk-button icon="edit" @click=${() => (this.edit = true)}>${tr("Edit")}</hxk-button></hxk-hero>
      ${this.origin()}
      <div class="card"><dl>
        <dt>${tr('Category')}</dt><dd>${t.status === 'to_review' ? html`<button class="tag ask" @click=${() => (this.asked = true)}>${tr('What was it?')}</button> <hxk-button size="sm" variant="ghost" @click=${() => this.confirmOk()}>${tr('Leave it in «{0}»', t.category_label)}</hxk-button>`
          : html`<span class="cat">${catIcon(t.category_icon, t.category_color)}${t.category_label}</span> ${t.guessed ? html`<small class="muted">${tr('I understood it by myself')}</small>` : nothing} <button class="link" @click=${() => (this.asked = true)}>${tr('Change')}</button>`}</dd>
        ${t.items?.length ? html`<dt>${tr('What you bought')}</dt><dd>${t.items.join(', ')}</dd>` : nothing}
        <dt>${tr('Paid with')}</dt><dd>${accounts[t.account] || t.account}</dd><dt>${tr('How I know')}</dt><dd>${SOURCE[t.source] || t.source}</dd>${t.receipt ? html`<dt>${tr('Receipt')}</dt><dd><button class="link" @click=${() => this.receipt()}>${tr('Download')}</button></dd>` : nothing}
        ${t.description && t.description !== t.merchant && t.description !== (t.items || []).join(', ') ? html`<dt>${tr('It says')}</dt><dd>${t.description}</dd>` : nothing}${t.notes ? html`<dt>${tr('Notes')}</dt><dd>${t.notes}</dd>` : nothing}</dl>
        ${!t.counted && t.linked_to ? html`<div class="note" style="margin-top:14px">${tr("It's the same money seen twice: it counts only once.")}
          <button class="link" @click=${() => this.unlink()}>${tr("Unlink")}</button></div>` : nothing}</div>
      ${(t.linked || []).length ? html`<div class="card"><h2>${tr("The same money, seen twice")}</h2>${t.linked.map((x: any) => txRow(this.host, x, cur, { dated: true }))}</div>` : nothing}
      ${others.length ? html`<div class="card"><h2>${tr("The other times")}</h2>${others.map((x: any) => txRow(this.host, x, cur, { dated: true }))}</div>` : nothing}
      <hxk-say about=${t.merchant || t.description || ''} placeholder=${tr('This was a birthday present…')} .hints=${{ page: 'expenses', transaction: t.id }}></hxk-say>
      ${this.asked ? html`<plutus-what .host=${this.host} .tx=${t} @done=${() => { this.asked = false; void this.load(); }}></plutus-what>` : nothing}
      ${this.edit ? html`<plutus-tx-form .host=${this.host} .tx=${t} @close=${() => { this.edit = false; void this.load(); }}></plutus-tx-form>` : nothing}
    </div>`;
  }
}
