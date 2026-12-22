/**
 * <iris-mail>  — one email: what they want in a sentence, the text, the answer already prepared. Event `changed`, `back`.
 * <iris-write> — a new email. Event `close` (detail = sent).
 */
import { HestiaElement, css, html, nothing, tr } from '@hestia/webui-sdk';
import { API, fullWhen, mailStyles } from './util';

/** Long addresses of the links become the name of the site: the text stays readable. */
const text = (body: string) => body.replace(/\n{3,}/g, '\n\n').trim().split(/(https?:\/\/[^\s<>()\]]+)/).map((p, i) => {
  if (i % 2 === 0) return p;
  let site = p; try { site = new URL(p).hostname.replace(/^www\./, ''); } catch { return p; }
  return html`<a href=${p} title=${p} target="_blank" rel="noopener noreferrer">${site}</a>`;
});

export class IrisMail extends HestiaElement {
  static properties = { ...HestiaElement.properties, mail: {}, d: { state: true }, text: { state: true }, picked: { state: true }, writing: { state: true }, thinking: { state: true }, sending: { state: true }, whole: { state: true } };
  declare mail: string; declare d: any; declare text: string; declare picked: number; declare writing: boolean; declare thinking: boolean; declare sending: boolean; declare whole: boolean;
  static styles = [...HestiaElement.styles, mailStyles, css`
    .h { display: flex; gap: 10px; align-items: flex-start; } .h > div { flex: 1; min-width: 0; } .who { color: var(--text-3); font-size: 14px; margin-top: 4px; overflow-wrap: anywhere; }
    .brief { margin: 14px 0 0; padding: 13px 16px; border-radius: 16px; background: var(--accent-soft); font-size: 15px; }
    .body { margin: 16px 0 0; font-size: 15px; line-height: 1.6; color: var(--text-2); white-space: pre-wrap; overflow-wrap: anywhere; } .body.cut { max-height: 320px; overflow: hidden; mask-image: linear-gradient(#000 78%, transparent); }
    .ans { margin-top: 18px; padding: 13px 15px; border-radius: 16px; background: var(--surface-2); } .ans label { display: block; color: var(--text-3); font-size: 13.5px; margin-bottom: 5px; }
    textarea { width: 100%; box-sizing: border-box; border: 0; background: none; padding: 0; font-size: 15px; line-height: 1.55; resize: none; field-sizing: content; min-height: 78px; max-height: 50dvh; } textarea:focus { box-shadow: none; } .ans:focus-within { box-shadow: 0 0 0 3px var(--focus-ring); }
    .b { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 13px; } .b .end { margin-left: auto; } .back { display: none; } @media (max-width: 1000px) { .back { display: inline-flex; } }
  `];
  constructor() { super(); this.mail = ''; this.d = undefined; this.text = ''; this.picked = 0; this.writing = false; this.thinking = false; this.sending = false; this.whole = false; }
  willUpdate(ch: Map<string, unknown>) { if (ch.has('mail') && this.mail) void this.load(); }
  private async load() {
    const id = this.mail;
    this.d = undefined; this.text = ''; this.picked = 0; this.writing = false; this.whole = false; this.thinking = false;
    const r = await this.host.api('GET', `${API}/letters/${encodeURIComponent(id)}`);
    if (id !== this.mail) return;
    this.d = r.ok ? r.data : null;
    if (!r.ok) return;
    if (this.d.waits) { this.writing = true; if (this.d.replies.length) this.pick(0); else void this.prepare(id); }
  }
  private async prepare(id: string) {
    this.thinking = true;
    const r = await this.host.api('POST', `${API}/letters/${encodeURIComponent(id)}/help`, { body: {} });
    if (id !== this.mail) return;
    this.thinking = false;
    if (!r.ok) return;                                   // no answer prepared: the owner writes it, nothing else changes
    this.d = { ...this.d, brief: r.data.brief, replies: r.data.replies };
    if (!this.text && r.data.replies.length) this.pick(0);
  }
  private pick(n: number) { this.picked = n; this.text = this.d.replies[n].text; }
  private tell() { this.dispatchEvent(new CustomEvent('changed')); }
  private async send() {
    if (!this.text.trim()) return;
    this.sending = true;
    const r = await this.host.api('POST', `${API}/send`, { body: { reply_to: this.d.id, body: this.text.trim() } });
    this.sending = false;
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t send it, try again'), 'danger'); return; }
    this.host.toast(tr('Sent to {0}.', this.d.who), 'success');
    this.d = { ...this.d, waits: false, answered: true }; this.writing = false; this.tell();
  }
  private async settle(done: boolean) {
    const r = await this.host.api('POST', `${API}/letters/done`, { body: { id: this.d.id, done } });
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t save'), 'danger'); return; }
    if (done) this.host.toast(tr('All right, no answer.'), 'success', { label: tr('Undo'), run: () => void this.settle(false) });
    this.tell();
  }
  private answer() {
    const d = this.d;
    if (!this.writing) return d.sent || !d.address ? nothing : html`<div class="b"><hxk-button icon="edit" @click=${() => (this.writing = true)}>${d.answered ? tr('Write again') : tr('Answer')}</hxk-button></div>`;
    return html`<div class="ans"><label for="t">${this.thinking ? tr('I am preparing an answer…') : d.replies.length ? tr('I prepared the answer: change what you like') : tr('Your answer to {0}', d.who)}</label>
        <textarea id="t" .value=${this.text} placeholder=${tr('Write here…')} @input=${(e: any) => (this.text = e.target.value)}></textarea></div>
      <div class="b"><hxk-button variant="primary" ?loading=${this.sending} ?disabled=${!this.text.trim()} @click=${() => this.send()}>${tr('Send')}</hxk-button>
        ${d.replies.map((x: any, i: number) => i === this.picked ? nothing : html`<hxk-button @click=${() => this.pick(i)}>${x.label || tr('Another answer')}</hxk-button>`)}
        ${d.waits ? html`<hxk-button class="end" variant="ghost" @click=${() => this.settle(true)}>${tr('No answer needed')}</hxk-button>` : html`<hxk-button class="end" variant="ghost" @click=${() => (this.writing = false)}>${tr('Cancel')}</hxk-button>`}</div>`;
  }
  render() {
    const d = this.d;
    const back = html`<hxk-button class="back" size="sm" variant="ghost" icon="chevron-left" title=${tr('Back to the list')} @click=${() => this.dispatchEvent(new CustomEvent('back'))}></hxk-button>`;
    if (d === undefined) return html`<div class="card">${back}<hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="card">${back}<hxk-state kind="offline" text=${tr("I can't read this email right now")} @retry=${() => this.load()}></hxk-state></div>`;
    const long = d.body.length > 1400;
    return html`<article class="card"><div class="h">${back}<div><h2>${d.subject || tr('No subject')}</h2><div class="who">${d.sent ? tr('to {0}', d.to) : html`${d.who}${d.address && d.address !== d.who ? html` · ${d.address}` : nothing}`} · ${fullWhen(d.at)}</div></div></div>
      ${d.brief ? html`<div class="brief"><b>${tr('In short:')}</b> ${d.brief}</div>` : nothing}
      <div class="body ${long && !this.whole ? 'cut' : ''}">${text(d.body)}</div>
      ${long ? html`<hxk-button size="sm" variant="ghost" @click=${() => (this.whole = !this.whole)}>${this.whole ? tr('Show less') : tr('Read it all')}</hxk-button>` : nothing}
      ${this.answer()}</article>`;
  }
}

export class IrisWrite extends HestiaElement {
  static properties = { ...HestiaElement.properties, people: { attribute: false }, f: { state: true }, busy: { state: true } };
  declare people: { who: string; address: string }[]; declare f: { to: string; subject: string; body: string }; declare busy: boolean;
  static styles = [...HestiaElement.styles, css`label { display: grid; gap: 6px; font-size: 14px; color: var(--text-2); margin-bottom: 13px; } input, textarea { font-size: 15px; border-radius: 13px; } input { height: 42px; } textarea { min-height: 200px; resize: vertical; line-height: 1.55; }`];
  constructor() { super(); this.people = []; this.f = { to: '', subject: '', body: '' }; this.busy = false; }
  private close(sent = false) { this.dispatchEvent(new CustomEvent('close', { detail: sent })); }
  private async send() {
    this.busy = true;
    const r = await this.host.api('POST', `${API}/send`, { body: this.f });
    this.busy = false;
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t send it, try again'), 'danger'); return; }
    this.host.toast(tr('Sent to {0}.', this.f.to), 'success'); this.close(true);
  }
  render() {
    const f = this.f, set = (k: string) => (e: any) => (this.f = { ...this.f, [k]: e.target.value });
    return html`<hxk-dialog open size="lg" heading=${tr('Write an email')} @close=${(e: Event) => { e.stopPropagation(); this.close(); }}>
      <label>${tr('To')}<input type="email" list="p" autocomplete="off" .value=${f.to} @input=${set('to')}></label><datalist id="p">${this.people.map(p => html`<option value=${p.address}>${p.who}</option>`)}</datalist>
      <label>${tr('Subject')}<input .value=${f.subject} @input=${set('subject')}></label>
      <label>${tr('Text')}<textarea .value=${f.body} @input=${set('body')}></textarea></label>
      <hxk-button slot="footer" variant="primary" ?loading=${this.busy} ?disabled=${!f.to.includes('@') || !f.body.trim()} @click=${() => this.send()}>${tr('Send')}</hxk-button></hxk-dialog>`;
  }
}
