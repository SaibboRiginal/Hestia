/**
 * <iris-mail>  — one email: what can be done with it, its path when it is a purchase, the mail as it was made, the answer. Events `changed`
 *                (detail = what), `close`, `pin`, `wide`.
 * <iris-write> — a new email. Event `close` (detail = sent).
 */
import { HestiaElement, bytes, css, html, nothing, tr } from '@hestia/webui-sdk';
import { API, change, face, fullWhen, narrow } from './util';

export class IrisMail extends HestiaElement {
  static properties = { ...HestiaElement.properties, mail: {}, box: {}, pinned: { type: Boolean }, wide: { type: Boolean }, d: { state: true }, text: { state: true }, writing: { state: true }, thinking: { state: true }, sending: { state: true } };
  declare mail: string; declare box: string; declare pinned: boolean; declare wide: boolean; declare d: any; declare text: string; declare writing: boolean; declare thinking: boolean; declare sending: boolean;
  static styles = [...HestiaElement.styles, css`
    :host { display: flex; flex-direction: column; min-height: 0; height: 100%; color: var(--text); }
    .tb { flex: none; display: flex; align-items: center; gap: 4px; padding: 8px var(--bar-end, 10px) 8px 10px; border-bottom: 1px solid var(--border); } .tb .g { flex: 1; }
    .scr { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 15px 18px 20px; display: flex; flex-direction: column; gap: 13px; }
    h2 { font: 700 19px/1.3 var(--font-sans); margin: 0; overflow-wrap: anywhere; }
    .fr { display: flex; align-items: center; gap: 10px; font-size: 14px; color: var(--text-3); flex-wrap: wrap; } .fr > span:not(.av) { flex: 1 1 180px; min-width: 0; overflow-wrap: anywhere; } .fr b { color: var(--text); } .av { width: 32px; height: 32px; flex: none; border-radius: 50%; display: grid; place-items: center; font-weight: 700; font-size: 12.5px; color: var(--c); background: color-mix(in srgb, var(--c) 18%, transparent); }
    .brief { padding: 11px 15px; border-radius: 16px; background: var(--accent-soft); font-size: 15px; } .why { padding: 11px 15px; border-radius: 16px; background: color-mix(in srgb, var(--warning) 14%, transparent); font-size: 14px; }
    .files { display: flex; gap: 8px; flex-wrap: wrap; }
    .an { flex: none; border-top: 1px solid var(--border); padding: 10px 12px; display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-end; } .an label { flex: 1 0 100%; color: var(--text-3); font-size: 13.5px; }
    textarea { flex: 1 1 220px; box-sizing: border-box; border: 0; border-radius: 14px; background: var(--surface-2); padding: 10px 14px; font-size: 15px; line-height: 1.5; resize: none; field-sizing: content; min-height: 42px; max-height: 34dvh; } .an.on textarea { flex-basis: 100%; min-height: 84px; }
    @media (max-width: 860px) { .desk { display: none; } .tb { padding-top: max(8px, env(safe-area-inset-top)); } .an { padding-bottom: max(10px, env(safe-area-inset-bottom)); } .scr { padding: 13px 13px 18px; } }
  `];
  constructor() { super(); this.mail = ''; this.box = 'email'; this.pinned = false; this.wide = false; this.d = undefined; this.text = ''; this.writing = false; this.thinking = false; this.sending = false; }
  willUpdate(ch: Map<string, unknown>) { if (ch.has('mail') && this.mail) void this.load(); }
  private url(rest = '') { return `${API}/letters/${encodeURIComponent(this.mail)}${rest}`; }
  private async load() {
    const id = this.mail;
    this.d = undefined; this.text = ''; this.writing = false; this.thinking = false;
    const r = await this.host.api('GET', this.url(), { query: { look: true } });
    if (id !== this.mail) return;
    this.d = r.ok ? r.data : null;
    if (!r.ok) return;
    this.tell('read');
    if (this.d.waits) { if (this.d.replies.length) this.take(this.d.replies[0].text); else void this.prepare(); }
  }
  private take(text: string) { this.text = text; this.writing = true; }
  /** An answer prepared: the first one, or the one the owner asks for in the box. */
  private async prepare(wish = '') {
    const id = this.mail;
    this.thinking = true;
    const r = await this.host.api('POST', this.url('/help'), { body: { wish } });
    if (id !== this.mail) return;
    this.thinking = false;
    if (!r.ok) { if (wish) this.host.toast(r.error || tr("I couldn't prepare an answer, write it yourself"), 'danger'); return; }
    this.d = { ...this.d, brief: r.data.brief || this.d.brief, replies: wish ? this.d.replies : r.data.replies };
    if (r.data.replies.length && (wish || !this.text)) this.take(r.data.replies[0].text);
  }
  private async pictures(always: boolean) {
    const id = this.mail;
    if (always && !(await this.host.api('POST', `${API}/pictures`, { body: { address: this.d.address, always: true } })).ok) { this.host.toast(tr("I couldn't save"), 'danger'); return; }
    const r = await this.host.api('GET', this.url(), { query: { look: true, pictures: true } });
    if (r.ok && id === this.mail) this.d = { ...this.d, page: r.data.page, blocked: 0 };
  }
  private tell(what: string) { this.dispatchEvent(new CustomEvent('changed', { detail: what })); }
  private say(name: string) { this.dispatchEvent(new CustomEvent(name)); }
  private async act(what: string) { if (await change(this.host, [this.mail], what, () => this.tell(what))) this.say('close'); }
  private async send() {
    this.sending = true;
    const r = await this.host.api('POST', `${API}/send`, { body: { reply_to: this.d.id, body: this.text.trim() } });
    this.sending = false;
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t prepare it, try again'), 'danger'); return; }
    this.host.toast(r.data.message, 'success');
    this.writing = false;                                // the text stays here until the card is tapped
  }
  private async settle(done: boolean) {
    const r = await this.host.api('POST', `${API}/letters/done`, { body: { id: this.d.id, done } });
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t save'), 'danger'); return; }
    this.d = { ...this.d, waits: !done }; if (done) { this.writing = false; this.text = ''; }
    if (done) this.host.toast(tr('All right, no answer.'), 'success', { label: tr('Undo'), run: () => void this.settle(false) });
    this.tell('done');
  }
  private async file(f: any) {
    const r = await this.host.api('GET', this.url(`/files/${encodeURIComponent(f.id)}`));
    if (!r.ok) { this.host.toast(r.error || tr("I can't open this file now"), 'danger'); return; }
    const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(r.data.data_b64), c => c.charCodeAt(0))], { type: 'application/octet-stream' }));
    const a = document.createElement('a'); a.href = url; a.download = f.name || tr('file'); a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  private answer() {
    const d = this.d;
    if (d.sent || !d.address) return nothing;
    const on = this.writing, others = (d.replies || []).filter((x: any) => x.text !== this.text);
    return html`<div class="an ${on ? 'on' : ''}">${on && d.waits ? html`<label for="t">${tr('I prepared the answer: change what you like')}</label>` : nothing}
      <textarea id="t" rows="1" .value=${this.text} aria-label=${tr('Your answer to {0}', d.who)} placeholder=${this.thinking ? tr('I am preparing an answer…') : tr('Answer {0}, or tell me what to write…', d.who)} @focus=${() => (this.writing = true)} @input=${(e: any) => (this.text = e.target.value)}></textarea>
      ${on ? html`${others.map((x: any) => html`<hxk-button size="sm" @click=${() => (this.text = x.text)}>${x.label || tr('Another answer')}</hxk-button>`)}
        <hxk-button size="sm" icon="sparkle" ?loading=${this.thinking} ?disabled=${!this.text.trim()} @click=${() => this.prepare(this.text.trim())}>${tr('Write it well for me')}</hxk-button>
        ${d.waits ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.settle(true)}>${tr('No answer needed')}</hxk-button>` : nothing}<span style="flex:1"></span>
        <hxk-button variant="ghost" @click=${() => (this.writing = false)}>${tr('Close')}</hxk-button>` : nothing}
      <hxk-button variant="primary" ?loading=${this.sending} ?disabled=${!this.text.trim()} @click=${() => this.send()}>${tr('Send')}</hxk-button></div>`;
  }
  private tools() {
    const tool = (icon: string, label: string, run: () => void) => html`<hxk-button size="sm" variant="ghost" icon=${icon} title=${label} @click=${run}><span class="desk">${label}</span></hxk-button>`;
    return html`<div class="tb"><hxk-button size="sm" variant="ghost" icon="x" title=${tr('Close')} @click=${() => this.say('close')}></hxk-button>
      ${this.d && !this.d.sent ? html`${tool('mail', tr('Mark as unread'), () => void this.act('unread'))}
        ${this.box === 'trash' ? tool('undo', tr('Out of the bin'), () => void this.act('untrash')) : html`${this.box === 'archive' ? tool('mail', tr('Back in the inbox'), () => void this.act('inbox')) : tool('archive', tr('v::Archive'), () => void this.act('archive'))}${tool('trash', tr('To the bin'), () => void this.act('trash'))}`}` : nothing}
      <span class="g"></span>${narrow() ? nothing : html`${this.pinned ? nothing : html`<hxk-button size="sm" variant="ghost" icon="expand" title=${this.wide ? tr('Smaller') : tr('As wide as the page')} @click=${() => this.say('wide')}></hxk-button>`}
        <hxk-button size="sm" variant=${this.pinned ? 'primary' : 'ghost'} icon="pushpin" aria-pressed=${this.pinned} title=${this.pinned ? tr('Let it go: it opens over the list') : tr('Keep it beside the list')} @click=${() => this.say('pin')}></hxk-button>`}</div>`;
  }
  render() {
    const d = this.d;
    if (!d) return html`${this.tools()}<div class="scr">${d === null ? html`<hxk-state kind="offline" text=${tr("I can't read this email right now")} @retry=${() => this.load()}></hxk-state>` : html`<hxk-state kind="loading"></hxk-state>`}</div>`;
    return html`${this.tools()}<article class="scr"><h2>${d.subject || tr('No subject')}</h2>
      <div class="fr">${face(d.who || '?')}<span>${d.sent ? tr('to {0}', d.to) : html`<b>${d.who}</b>${d.address && d.address !== d.who ? html` · ${d.address}` : nothing}`}</span><time>${fullWhen(d.at)}</time></div>
      ${d.unread_why ? html`<div class="why">${tr('I could not take anything from this email, so it stayed unread: {0}', d.unread_why)}</div>` : nothing}
      ${d.brief ? html`<div class="brief"><b>${tr('In short:')}</b> ${d.brief}</div>` : nothing}
      ${d.thing?.path?.length > 1 ? html`<hxk-path .steps=${d.thing.path}></hxk-path>` : nothing}
      ${d.files?.length ? html`<div class="files">${d.files.map((f: any) => html`<hxk-button size="sm" icon="file" @click=${() => this.file(f)}>${f.name || tr('file')} · ${bytes(f.size)}</hxk-button>`)}</div>` : nothing}
      <hxk-mail .mail=${d} @pictures=${(e: CustomEvent) => this.pictures(e.detail)}></hxk-mail></article>${this.answer()}`;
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
    if (!r.ok) { this.host.toast(r.error || tr('I couldn\'t prepare it, try again'), 'danger'); return; }
    this.host.toast(r.data.message, 'success'); this.close(true);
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
