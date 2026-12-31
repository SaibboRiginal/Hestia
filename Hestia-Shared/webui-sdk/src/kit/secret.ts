import { LitElement, css, html, nothing } from 'lit';
import { tokens } from '../styles';
import { tr } from '../i18n';

/**
 * <hxk-secret> — the one field for a password, a key or a token, on every page (Marko 2026-12-25: a secret never
 * disappears from its field; gate `tools/governance/check_secret_fields.py`).
 *
 * What was typed stays as dots, whatever the answer was: only «Remove» empties it, and only its owner (the page) may
 * set `value`. The eye shows what was typed here. `saved` = what the server tells of one saved before
 * (`hestia_common.secret_hint`): the last four characters, or «•» when nothing more is told; the field shows it as
 * dots until something new is typed. `result` + `note` = how it went, beside the field.
 * Emits `change` (detail = text), `enter`, `remove` (with `removable`).
 */
export class HxkSecret extends LitElement {
  static properties = { label: {}, value: { attribute: false }, saved: {}, placeholder: {}, result: {}, note: {}, removable: { type: Boolean },
                        disabled: { type: Boolean }, autocomplete: {}, inputmode: {}, shown: { state: true } };
  declare label: string; declare value: string; declare saved: string; declare placeholder: string;
  declare result: '' | 'busy' | 'ok' | 'bad'; declare note: string; declare removable: boolean; declare disabled: boolean;
  declare autocomplete: string; declare inputmode: string; declare shown: boolean;
  constructor() {
    super(); this.label = ''; this.value = ''; this.saved = ''; this.placeholder = ''; this.result = ''; this.note = ''; this.removable = false;
    this.disabled = false; this.autocomplete = 'off'; this.inputmode = ''; this.shown = false;
  }
  static shadowRootOptions = { ...LitElement.shadowRootOptions, delegatesFocus: true };
  static styles = [tokens, css`
    :host { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
    label { font-size: 12px; color: var(--text-2); font-weight: 500; }
    .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .box { position: relative; flex: 1 1 200px; min-width: 0; }
    input { font: inherit; color: var(--text); background: var(--surface-2); border: 1px solid var(--border-strong); box-sizing: border-box;
      border-radius: var(--radius-sm); padding: 7px 42px 7px 10px; outline: none; width: 100%; min-width: 0; min-height: var(--tap, 0px); }
    input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
    input.kept::placeholder { color: var(--text-2); opacity: 1; letter-spacing: .06em; }
    .eye { position: absolute; right: 2px; top: 50%; transform: translateY(-50%); display: grid; place-items: center; width: 36px; height: 32px;
      border: 0; background: none; color: var(--text-3); cursor: pointer; border-radius: var(--radius-sm); }
    .eye:hover { color: var(--text); } .eye:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
    .res { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; line-height: 1.4; color: var(--text-2); overflow-wrap: anywhere; min-width: 0; }
    .res.ok { color: var(--success); } .res.bad { color: var(--danger); }
    .spin { animation: spin 1s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
  `];
  private send(type: string, detail?: unknown) { this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true })); }
  private type(e: Event) { this.value = (e.target as HTMLInputElement).value; this.send('change', this.value); }

  render() {
    const kept = !this.value && !!this.saved;
    const dots = '••••••••' + (this.saved === '•' ? '' : ` ${this.saved}`);
    return html`${this.label ? html`<label for="c">${this.label}</label>` : nothing}
      <div class="row"><div class="box">
        <input id="c" class=${kept ? 'kept' : ''} type=${this.shown ? 'text' : 'password'} autocomplete=${this.autocomplete} autocapitalize="off" spellcheck="false"
          inputmode=${this.inputmode || nothing} ?disabled=${this.disabled} aria-label=${this.label ? nothing : this.placeholder || tr('Secret')}
          placeholder=${kept ? dots : this.placeholder} .value=${this.value} @input=${this.type}
          @change=${(e: Event) => e.stopPropagation()} @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter') this.send('enter'); }}>
        ${this.value ? html`<button class="eye" type="button" aria-pressed=${this.shown} aria-label=${this.shown ? tr('Hide') : tr('Show')} title=${this.shown ? tr('Hide') : tr('Show')}
          @click=${() => { this.shown = !this.shown; }}><hxk-icon name=${this.shown ? 'eye-off' : 'eye'} size="17"></hxk-icon></button>` : nothing}</div>
        <slot></slot>
        ${this.removable && (this.saved || this.value) ? html`<hxk-button size="sm" variant="ghost" icon="trash" @click=${() => this.send('remove')}>${tr('alt::Remove')}</hxk-button>` : nothing}
        ${this.result ? html`<span class="res ${this.result}" role="status"><hxk-icon class=${this.result === 'busy' ? 'spin' : ''} size="16"
            name=${{ busy: 'refresh', ok: 'check', bad: 'alert' }[this.result]}></hxk-icon>${this.note || (this.result === 'ok' ? tr('Saved') : '')}</span>`
          : kept ? html`<span class="res"><hxk-icon name="check" size="16" tone="success"></hxk-icon>${tr('Saved')}</span>` : nothing}
      </div>`;
  }
}

/** <hxk-copy> — a value to copy somewhere else, with its button and, when it helps, why it is that one. */
export class HxkCopy extends LitElement {
  static properties = { label: {}, value: {}, why: {}, done: { state: true } };
  declare label: string; declare value: string; declare why: string; declare done: boolean;
  constructor() { super(); this.label = ''; this.value = ''; this.why = ''; this.done = false; }
  static styles = [tokens, css`
    :host { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
    span { font-size: 12px; color: var(--text-2); font-weight: 500; }
    div { display: flex; gap: 8px; align-items: center; padding: 6px 6px 6px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--surface-2); }
    code { flex: 1; min-width: 0; font: 13px/1.45 var(--font-mono, monospace); color: var(--text); overflow-wrap: anywhere; user-select: all; }
    small { font-size: 12px; color: var(--text-3); line-height: 1.45; }
  `];
  private async copy() {
    try { await navigator.clipboard.writeText(this.value); } catch {      // over http in the house the clipboard is closed
      const area = document.createElement('textarea');
      area.value = this.value; document.body.append(area); area.select(); document.execCommand('copy'); area.remove();
    }
    this.done = true; setTimeout(() => { this.done = false; }, 2000);
  }
  render() {
    return html`${this.label ? html`<span>${this.label}</span>` : nothing}
      <div><code>${this.value}</code><hxk-button size="sm" icon=${this.done ? 'check' : 'copy'} @click=${this.copy}>${this.done ? tr('Copied') : tr('Copy')}</hxk-button></div>
      ${this.why ? html`<small>${this.why}</small>` : nothing}`;
  }
}
