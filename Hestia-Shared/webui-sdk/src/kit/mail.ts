import { LitElement, css, html, nothing } from 'lit';
import { locale, tr } from '../i18n';
import { kitStyles, tokens } from '../styles';
import type { HestiaHost } from '../types';

/** Long addresses of the links become the name of the site: the text stays readable. */
const words = (body: string) => body.replace(/\n{3,}/g, '\n\n').trim().split(/(https?:\/\/[^\s<>()\]]+)/).map((p, i) => {
  if (i % 2 === 0) return p;
  let site = p; try { site = new URL(p).hostname.replace(/^www\./, ''); } catch { return p; }
  return html`<a href=${p} title=${p} target="_blank" rel="noopener noreferrer">${site}</a>`;
});

export interface MailLook { body?: string; page?: string; blocked?: number; pictures?: boolean; who?: string; address?: string }

/**
 * `<hxk-mail .mail=${letter}>`: an email as its sender made it (`page` of Iris, `GET /api/email/letters/<id>?look=true`, already cleaned), or its
 * text when there is no drawing. The frame runs no script and asks nothing outside: no `allow-scripts`, ever. As high as the mail: what
 * holds it scrolls. Pictures kept on the sender's site are off: event `pictures` (detail = always) asks for them.
 */
export class HxkMail extends LitElement {
  static properties = { mail: { attribute: false } };
  declare mail: MailLook | null;
  private sizer?: ResizeObserver;
  static styles = [tokens, kitStyles, css`
    :host { display: block; min-width: 0; }
    iframe { display: block; width: 100%; height: 240px; border: 0; background: #fff; border-radius: var(--radius-lg); }
    .t { font-size: 15px; line-height: 1.6; color: var(--text); white-space: pre-wrap; overflow-wrap: anywhere; }
    .p { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 13.5px; color: var(--text-2); margin-bottom: 10px; } .p span { flex: 1 1 200px; }
  `];
  constructor() { super(); this.mail = null; }
  /** The characters of the site keep off what is being read. */
  connectedCallback() { super.connectedCallback(); this.dataset.perch = 'read'; }
  disconnectedCallback() { super.disconnectedCallback(); this.sizer?.disconnect(); }
  private ask(always: boolean) { this.dispatchEvent(new CustomEvent('pictures', { detail: always })); }
  /** A mail drawn for a larger screen is made smaller, never cut; then the frame takes its height. */
  private fit = (e: Event) => {
    const frame = e.target as HTMLIFrameElement, doc = frame.contentDocument;
    if (!doc?.body) return;
    const size = () => {
      const root = doc.documentElement, width = frame.clientWidth;
      if (!width) return;
      root.style.zoom = '1';
      const wide = Math.max(root.scrollWidth, doc.body.scrollWidth);
      if (wide > width + 2) root.style.zoom = String(Math.max(.4, width / wide));
      frame.style.height = '40px';
      frame.style.height = `${Math.ceil(Math.max(doc.body.getBoundingClientRect().bottom, root.scrollHeight)) + 2}px`;
    };
    size();
    doc.querySelectorAll('img').forEach(i => i.addEventListener('load', size));
    this.sizer?.disconnect();
    let last = frame.clientWidth;
    this.sizer = new ResizeObserver(() => { if (frame.clientWidth !== last) { last = frame.clientWidth; size(); } });
    this.sizer.observe(this);
  };
  render() {
    const m = this.mail;
    if (!m) return nothing;
    return html`${m.page && m.blocked ? html`<div class="p"><hxk-icon name="image" size="17"></hxk-icon><span>${tr('The pictures are off: opening them would tell the sender that you read it.')}</span>
        <hxk-button size="sm" @click=${() => this.ask(false)}>${tr('Show them')}</hxk-button>${m.who ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.ask(true)}>${tr('Always from {0}', m.who)}</hxk-button>` : nothing}</div>` : nothing}
      ${m.page ? html`<iframe title=${tr('The email')} sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox" referrerpolicy="no-referrer" .srcdoc=${m.page} @load=${this.fit}></iframe>`
        : html`<div class="t">${words(m.body || '')}</div>`}`;
  }
}

/** «Where do I know it from»: opens the email something was read in. `ref` = its id, also in the long form `mail:<domain>:<id>`. */
export const fromMail = (host: HestiaHost, ref?: string) => ref ? html`<hxk-button size="sm" variant="ghost" icon="mail" @click=${() => host.navigate('all', { id: ref.split(':').pop()! }, 'iris')}>${tr('The email I read it in')}</hxk-button>` : nothing;

/** The steps of a purchase, as Iris tells them (`path` of a thing). */
export interface Step { stage: string; on: string }

/** `<hxk-path .steps=${thing.path}>`: ordered, paid, shipped, delivered, each with its day. */
export class HxkPath extends LitElement {
  static properties = { steps: { attribute: false } };
  declare steps: Step[];
  static styles = [tokens, css`
    :host { display: block; } ol { display: flex; margin: 0; padding: 10px 14px; list-style: none; border-radius: 16px; background: var(--surface-2); overflow-x: auto; }
    li { flex: 1 0 70px; position: relative; font-size: 13px; line-height: 1.35; color: var(--text-3); padding-right: 8px; } b { display: block; color: var(--text); font-weight: 600; }
    li::before { content: ''; display: block; width: 11px; height: 11px; border-radius: 50%; background: var(--accent); margin-bottom: 6px; }
    li.next::before { background: none; box-shadow: inset 0 0 0 2px var(--accent); }
    li:not(:last-child)::after { content: ''; position: absolute; left: 14px; right: 3px; top: 4.5px; height: 2px; background: var(--accent); opacity: .5; }
  `];
  constructor() { super(); this.steps = []; }
  render() {
    const names: Record<string, string> = { ordered: tr('Ordered'), paid: tr('Paid'), shipped: tr('Shipped'), arriving: tr('Arriving'), delivered: tr('Delivered'), returned: tr('Sent back'), refunded: tr('Refunded') };
    return this.steps?.length ? html`<ol>${this.steps.map(s => html`<li class=${s.stage === 'arriving' ? 'next' : nothing}><b>${names[s.stage] ?? s.stage}</b>${new Date(s.on + 'T12:00:00').toLocaleDateString(locale(), { day: 'numeric', month: 'short' })}</li>`)}</ol>` : nothing;
  }
}
