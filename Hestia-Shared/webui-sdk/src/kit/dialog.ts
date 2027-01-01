import { LitElement, css, html, nothing } from 'lit';
import { kitStyles, tokens } from '../styles';
import { tr } from '../i18n';

/**
 * The one window over a page: modal on the computer, the whole screen on the phone. Event `close` (✕, Esc, a click
 * outside); the page sets `open`; `size` = lg, or photo for one picture as large as the screen. Buttons go in the slot «footer».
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
    header { display: flex; align-items: center; gap: 8px; padding: 14px 16px 10px 20px; }
    header h2 { flex: 1; font-size: 18px; }
    .x { background: none; border: 0; color: var(--text-3); cursor: pointer; border-radius: var(--radius-sm); padding: 4px; line-height: 0; }
    .x:hover { background: var(--surface-2); color: var(--text); }
    .body { padding: 4px 20px 16px; overflow: auto; flex: 1; min-height: 0; }
    footer { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; padding: 12px 16px; border-top: 1px solid var(--border); }
    @media (max-width: 600px) { .bd { padding: 0; } .dlg { width: 100% !important; height: 100dvh; max-height: none; border-radius: 0; } }
  `];
  constructor() { super(); this.open = false; this.heading = ''; this.size = 'md'; }
  private esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && this.open && !document.querySelector('hx-modal dialog[open]')) { e.stopPropagation(); this.close(); } };
  connectedCallback() { super.connectedCallback(); document.addEventListener('keydown', this.esc, true); }
  disconnectedCallback() { super.disconnectedCallback(); document.removeEventListener('keydown', this.esc, true); }
  private close() { this.dispatchEvent(new CustomEvent('close')); }
  render() {
    if (!this.open) return nothing;
    return html`<dialog class="bd" aria-label=${this.heading} @cancel=${(e: Event) => { e.preventDefault(); this.close(); }}
        @mousedown=${(e: Event) => { if (e.target === e.currentTarget) this.close(); }}>
      <div class="dlg" aria-label=${this.heading}>
        <header><h2>${this.heading}</h2><button class="x" aria-label=${tr("Close")} @click=${this.close}><hxk-icon name="x" size="18"></hxk-icon></button></header>
        <div class="body"><slot></slot></div>
        ${this.querySelector('[slot=footer]') ? html`<footer><slot name="footer"></slot></footer>` : nothing}
      </div></dialog>`;
  }
  updated() { const d = this.renderRoot.querySelector('dialog'); if (d && !d.open) d.showModal(); }
}
