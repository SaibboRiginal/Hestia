import { LitElement, css, html, nothing } from 'lit';
import { kitStyles, tokens } from '../styles';
import { tr } from '../i18n';

/**
 * The one window over a page: modal on the computer, on the phone it comes up from below and covers the whole screen. Event `close` (✕, Esc, a click
 * outside, on the phone a pull down or Back); the page sets `open`; `size` = lg, photo for one picture as large as the
 * screen, or screen for a page of its own over the whole screen (an email on the phone): no heading, what is inside fills it, scrolls and brings its ✕. Buttons go in the slot «footer».
 *
 *   <hxk-dialog ?open=${this.asking} heading=${tr('What I look for')} @close=${() => (this.asking = false)}>
 *     … <hxk-button slot="footer" variant="primary" …>${tr('Save')}</hxk-button>
 *   </hxk-dialog>
 */
export class HxkDialog extends LitElement {
  static properties = { open: { type: Boolean, reflect: true }, heading: {}, size: { reflect: true } };
  declare open: boolean; declare heading: string; declare size: string;
  static styles = [tokens, kitStyles, css`
    :host { display: contents; }
    /* A native dialog: it stands over everything of the site, the phone's bar and the assistant's figure too. */
    .bd { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; border: 0; box-sizing: border-box; background: var(--overlay);
      color: var(--text); place-items: center; padding: 16px; } .bd[open] { display: grid; } .bd::backdrop { background: none; }
    .dlg { background: var(--surface-float, var(--surface)); border: 1px solid var(--border); border-radius: var(--radius-lg); box-shadow: var(--shadow-3);
      width: min(560px, 100%); max-height: calc(100dvh - 32px); display: flex; flex-direction: column; }
    :host([size=lg]) .dlg { width: min(720px, 100%); }
    :host([size=photo]) .dlg { width: min(1280px, 100%); }
    :host([size=screen]) .bd { padding: 0; } :host([size=screen]) .dlg { width: 100%; height: 100dvh; max-height: none; border: 0; border-radius: 0; animation: up .24s cubic-bezier(.2,.8,.2,1); background: linear-gradient(var(--surface), var(--surface)), var(--bg); }
    :host([size=screen]) .body { padding: 0; overflow: hidden; display: flex; flex-direction: column; } :host([size=screen]) header { display: none; }
    header { display: flex; align-items: center; gap: 8px; padding: 14px 16px 10px 20px; }
    header h2 { flex: 1; font-size: 18px; }
    .x { background: none; border: 0; color: var(--text-3); cursor: pointer; border-radius: var(--radius-sm); padding: 4px; line-height: 0; }
    .x:hover { background: var(--surface-2); color: var(--text); }
    .body { padding: 4px 20px 16px; overflow: auto; flex: 1; min-height: 0; }
    footer { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; padding: 12px 16px; border-top: 1px solid var(--border); }
    @media (max-width: 600px) { .bd { padding: 0; } .dlg { width: 100% !important; height: 100dvh; max-height: none; border-radius: 0; animation: up .24s cubic-bezier(.2,.8,.2,1); }
      .dlg.back { transition: transform .2s ease-out; } .body { overscroll-behavior: contain; }
      .dlg::before { content: ''; flex: none; width: 40px; height: 4px; margin: 8px auto -4px; border-radius: 2px; background: var(--border-strong); } }
    @keyframes up { from { transform: translateY(100%); } }
    @media (prefers-reduced-motion: reduce) { .dlg { animation: none !important; transition: none !important; } }
  `];
  constructor() { super(); this.open = false; this.heading = ''; this.size = 'md'; }
  private esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && this.open && !document.querySelector('hx-modal dialog[open]')) { e.stopPropagation(); this.close(); } };
  connectedCallback() { super.connectedCallback(); document.addEventListener('keydown', this.esc, true); }
  disconnectedCallback() { super.disconnectedCallback(); document.removeEventListener('keydown', this.esc, true); }
  /** The phone: pulled down from its top, or from content that is not scrolled, the window follows the finger and closes. */
  private pull = { x: 0, y: 0, at: 0, on: false, off: true };
  private start = (e: TouchEvent) => {
    const t = e.touches[0];
    const held = e.composedPath().some(n => n instanceof Element && (n.scrollTop > 0 || n.matches('input[type=range], canvas, [data-drag]')));
    this.pull = { x: t.clientX, y: t.clientY, at: e.timeStamp, on: false, off: held || e.touches.length > 1 || !matchMedia('(max-width: 600px)').matches };
  };
  private move = (e: TouchEvent) => {
    const p = this.pull, t = e.touches[0], down = t.clientY - p.y;
    if (p.off) return;
    if (!p.on) {
      if (Math.abs(t.clientX - p.x) > 8 || down < -4 || e.touches.length > 1) { p.off = true; return; }
      if (down < 8) return;
      p.on = true;
    }
    if (e.cancelable) e.preventDefault();
    const d = e.currentTarget as HTMLElement; d.classList.remove('back'); d.style.transform = `translateY(${Math.max(0, down)}px)`;
  };
  private end = (e: TouchEvent) => {
    const p = this.pull, d = e.currentTarget as HTMLElement;
    if (!p.on) return;
    p.on = false;
    const down = e.changedTouches[0].clientY - p.y, shut = e.type === 'touchend' && (down > 140 || (down > 40 && down / (e.timeStamp - p.at) > .6));
    d.classList.add('back'); d.style.transform = shut ? 'translateY(100%)' : '';
    // The page may keep it open (something not saved): then it comes back up.
    if (shut) setTimeout(() => { this.close(); setTimeout(() => { if (this.open) d.style.transform = ''; }, 60); }, 180);
  };
  private close() { this.dispatchEvent(new CustomEvent('close')); }
  render() {
    if (!this.open) return nothing;
    return html`<dialog class="bd" aria-label=${this.heading} @cancel=${(e: Event) => { e.preventDefault(); this.close(); }} @close=${(e: Event) => { if (e.target === e.currentTarget && this.open) this.close(); }}
        @mousedown=${(e: Event) => { if (e.target === e.currentTarget) this.close(); }}>
      <div class="dlg" aria-label=${this.heading} @touchstart=${this.start} @touchmove=${this.move} @touchend=${this.end} @touchcancel=${this.end}>
        <header><h2>${this.heading}</h2><button class="x" aria-label=${tr("Close")} @click=${this.close}><hxk-icon name="x" size="18"></hxk-icon></button></header>
        <div class="body"><slot></slot></div>
        ${this.querySelector('[slot=footer]') ? html`<footer><slot name="footer"></slot></footer>` : nothing}
      </div></dialog>`;
  }
  updated() { const d = this.renderRoot.querySelector('dialog'); if (d && !d.open) d.showModal(); }
}
