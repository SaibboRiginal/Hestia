import { LitElement, css, html, nothing } from 'lit';
import { kitStyles, tokens } from '../styles';
import { tr } from '../i18n';
import { Reads, hostOf, notRead } from './basics';

/** Asks the assistant from inside a page: HestiaElement catches it and opens the assistant with the page as context. */
export function askEvent(detail: { label?: string; prompt?: string; suggestions?: string[] }): CustomEvent {
  return new CustomEvent('hxk-ask', { detail, bubbles: true, composed: true });
}

/**
 * The one page header (docs/work/2026-11-27-webui-rethink §3, piece 2): title, one line of context, the page's ONE
 * primary action (default slot; a second action goes in the page, not here) and «Ask» (opens the assistant on this
 * page). The page settings gear is the shell's, top right.
 *
 *   <hxk-page-head heading=${tr('Expenses')} sub=${tr('November: 412 € of 900 €')} ask=${tr('Expenses')}>
 *     <hxk-button variant="primary" icon="plus" @click=…>${tr('New expense')}</hxk-button>
 *   </hxk-page-head>
 */
export class HxkPageHead extends LitElement {
  static properties = { heading: {}, sub: {}, ask: {}, suggestions: { attribute: false } };
  declare heading: string;
  declare sub: string;
  /** Label of the assistant chip; empty = no «Ask» button. */
  declare ask: string;
  declare suggestions: string[];
  static styles = [tokens, kitStyles, css`
    :host { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; min-height: 40px; }
    .t { flex: 1; min-width: 180px; display: flex; flex-direction: column; gap: 2px; }
    h1 { font-size: 24px; line-height: 1.2; }
    .s { color: var(--text-3); font-size: 13.5px; }
    .a { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
    @media (max-width: 860px) { h1 { font-size: 21px; } .ask-l { display: none; } }
  `];
  constructor() { super(); this.heading = ''; this.sub = ''; this.ask = ''; this.suggestions = []; }
  render() {
    return html`<div class="t"><h1>${this.heading}</h1>${this.sub ? html`<span class="s">${this.sub}</span>` : nothing}</div>
      <div class="a"><slot></slot>
        ${this.ask ? html`<hxk-button variant="ghost" icon="sparkle" title=${tr('Ask the assistant about this page')}
          @click=${() => this.dispatchEvent(askEvent({ label: this.ask, suggestions: this.suggestions }))}><span class="ask-l">${tr('Ask')}</span></hxk-button>` : nothing}
      </div>`;
  }
}

/**
 * The one empty state: icon, a sentence, the start button (slot «action») and «or say it in chat» with an example
 * the owner can tap (it opens the assistant with that text).
 *
 *   <hxk-empty icon="wallet" heading=${tr('No expense yet')} example=${tr('I spent 12 € on lunch')}>
 *     ${tr('Add the first one, or import your bank statement.')}
 *     <hxk-button slot="action" variant="primary" icon="plus" …>${tr('New expense')}</hxk-button>
 *   </hxk-empty>
 */
export class HxkEmpty extends LitElement {
  private reads = new Reads(this);
  static properties = { icon: {}, heading: {}, example: {} };
  declare icon: string;
  declare heading: string;
  declare example: string;
  static styles = [tokens, kitStyles, css`
    :host { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 10px; padding: 32px 16px;
      border: 1px dashed var(--border-strong); border-radius: var(--radius-lg); }
    .ic { width: 52px; height: 52px; border-radius: 16px; display: grid; place-items: center; color: var(--accent); background: var(--accent-soft); }
    h3 { font-size: 16px; }
    .x { color: var(--text-2); font-size: 14px; max-width: 46ch; }
    .x:empty { display: none; }
    .say { background: none; border: 0; padding: 4px; font: inherit; font-size: 13px; color: var(--text-3); cursor: pointer; }
    .say b { color: var(--accent); font-weight: 500; }
    .say:hover b { text-decoration: underline; }
  `];
  constructor() { super(); this.icon = 'sparkle'; this.heading = ''; this.example = ''; }
  render() {
    const lost = notRead(this);
    if (lost) return html`<span class="ic"><hxk-icon name="offline" size="24"></hxk-icon></span><h3>${lost.heading}</h3><div class="x">${lost.text}</div>
      <hxk-button icon="refresh" @click=${() => hostOf(this)?.readAgain?.()}>${tr('Try again')}</hxk-button>`;
    return html`<span class="ic"><hxk-icon name=${this.icon} size="24"></hxk-icon></span>
      ${this.heading ? html`<h3>${this.heading}</h3>` : nothing}
      <div class="x"><slot></slot></div>
      <slot name="action"></slot>
      ${this.example ? html`<button class="say" @click=${() => this.dispatchEvent(askEvent({ prompt: this.example }))}>
        ${tr('or say it in chat:')} <b>«${this.example}»</b></button>` : nothing}`;
  }
}

/**
 * The head of a page that speaks (docs/work/2026-12-22-pages-redesign §3): the assistant's figure next to a short
 * sentence about what is on the page, one line under it, one action on the right (default slot). The sentence is a
 * fixed text built from the facts, never a model call. The figure comes by itself: the element tells the site where
 * its seat is; with the figure hidden there is no empty place.
 *
 *   <hxk-hero kicker=${tr('Wardrobe')} heading=${tr('With «{0}» you have {1}.', …)} sub=${tr('Touch an item…')}></hxk-hero>
 */
export class HxkHero extends LitElement {
  static properties = { kicker: {}, heading: {}, sub: {} };
  declare kicker: string;
  declare heading: string;
  declare sub: string;
  static styles = [tokens, kitStyles, css`
    :host { display: flex; align-items: center; gap: 16px; min-height: 96px; }
    .seat { display: var(--assistant-seat, none); width: 74px; height: 104px; flex: none; }
    .t { flex: 1; min-width: 0; }
    .k { color: var(--text-3); font-size: 13.5px; margin-bottom: 3px; } .k:empty { display: none; }
    h1 { font: 700 clamp(20px, 2.1vw, 28px)/1.22 var(--font-display, var(--font-sans)); letter-spacing: -.02em; text-wrap: balance; overflow-wrap: anywhere; }
    p { margin: 5px 0 0; color: var(--text-2); font-size: 14.5px; } p:empty { display: none; }
    .a { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
    @media (max-width: 860px) { :host { gap: 10px; min-height: 74px; flex-wrap: wrap; } .seat { width: 52px; height: 74px; } .t { flex-basis: 60%; } }
    @media (max-width: 480px) { :host { min-height: 62px; } .seat { width: 44px; height: 62px; } .a { flex: 1 0 calc(100% + var(--head-inset, 0px) + var(--head-inset-end, 0px)); justify-content: space-between; gap: 4px;
      margin: 0 calc(-1 * var(--head-inset-end, 0px)) 0 calc(-1 * var(--head-inset, 0px)); } }
  `];
  constructor() { super(); this.kicker = ''; this.heading = ''; this.sub = ''; }
  firstUpdated() {
    this.dispatchEvent(new CustomEvent('hxk-seat', { detail: this.renderRoot.querySelector('.seat'), bubbles: true, composed: true }));
  }
  render() {
    return html`<div class="seat" aria-hidden="true"></div>
      <div class="t"><div class="k">${this.kicker}</div><h1>${this.heading}</h1><p>${this.sub}</p></div>
      <div class="a"><slot></slot></div>`;
  }
}

/**
 * The box at the bottom of a page: what the owner writes goes to the assistant with the page as context and the
 * answer opens next to it, without leaving the page. `hints` = what is on screen (ids, filters), compact; `about` = the
 * name of the one thing open, as the owner reads it: the chat opened from this page has both attached.
 *
 *   <hxk-say placeholder=${tr('Tonight I eat out and it is 6 degrees…')} .hints=${{ piece: this.piece }}></hxk-say>
 */
export class HxkSay extends LitElement {
  static properties = { placeholder: {}, hints: { attribute: false }, about: {}, text: { state: true } };
  declare placeholder: string;
  declare hints: Record<string, string | number>;
  declare about: string;
  declare text: string;
  static styles = [tokens, kitStyles, css`
    :host { display: block; position: sticky; bottom: 12px; z-index: 3; margin: auto var(--say-inset, 0px) 0 0; }   /* its send button clear of the shell's round button */
    form { display: flex; align-items: center; gap: 6px; padding: 5px 6px 5px 18px; background: linear-gradient(var(--surface), var(--surface)), var(--bg);
      border: 1px solid var(--border); border-radius: var(--radius-xl); box-shadow: var(--shadow-2); }
    form:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
    input { flex: 1; min-width: 0; height: 40px; border: 0; background: none; padding: 0; font-size: 15px; }
    input:focus { box-shadow: none; }
    button { width: 40px; height: 40px; display: grid; place-items: center; border: 0; border-radius: 50%; cursor: pointer; flex: none;
      background: var(--accent); color: var(--accent-contrast); } button:disabled { opacity: .4; cursor: default; }
  `];
  constructor() { super(); this.placeholder = ''; this.hints = {}; this.about = ''; this.text = ''; }
  firstUpdated() { this.dispatchEvent(new CustomEvent('hxk-box', { bubbles: true, composed: true })); }
  updated(changed: Map<string, unknown>) {
    if (changed.has('hints') || changed.has('about')) this.dispatchEvent(new CustomEvent('hxk-here', { detail: { about: this.about || this.hints['title'] || '', hints: this.hints }, bubbles: true, composed: true }));
  }
  private send(e: Event) {
    e.preventDefault();
    const text = this.text.trim();
    if (!text) return;
    this.dispatchEvent(new CustomEvent('hxk-say', { detail: { text, hints: this.hints }, bubbles: true, composed: true }));
    this.text = '';
  }
  render() {
    return html`<form @submit=${(e: Event) => this.send(e)}>
      <input .value=${this.text} placeholder=${this.placeholder} aria-label=${tr('Message')} autocomplete="off" @input=${(e: any) => (this.text = e.target.value)}>
      <button type="submit" ?disabled=${!this.text.trim()} aria-label=${tr('Send')}><hxk-icon name="send" size="17"></hxk-icon></button></form>`;
  }
}
