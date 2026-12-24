import { css } from 'lit';

/**
 * Shared kit styles. Every value is a WebUI design token (CSS custom properties set on <html> by the
 * WebUI ThemeService); custom properties inherit into shadow DOM, so plugins follow every theme.
 * Token list: Hestia-WebUI/frontend/DESIGN-SYSTEM.md § Tokens.
 */
export const tokens = css`
  :host {
    font-family: var(--font-sans);
    color: var(--text);
    font-size: 14px;
    line-height: 1.45;
    box-sizing: border-box;
  }
  *, *::before, *::after { box-sizing: inherit; }
  /* scrollbar-color inherits from the WebUI <html>; scrollbar-width does not cross the shadow root */
  * { scrollbar-width: thin; }
  /* An iPhone zooms the page when a field with a text below 16 px is touched (same rule as the WebUI styles.scss). */
  @supports (-webkit-touch-callout: none) { input, select, textarea { font-size: 16px !important; } }
`;

/** Utility classes mirroring the WebUI helpers (.hx-row, .hx-card…), usable inside any plugin shadow root. */
export const kitStyles = css`
  .row { display: flex; align-items: center; gap: 8px; }
  .col { display: flex; flex-direction: column; gap: 8px; }
  .grow { flex: 1; min-width: 0; }
  .wrap { flex-wrap: wrap; }
  .muted { color: var(--text-3); }
  .small { font-size: 12px; }
  .truncate { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 14px 16px; }
  .grid { display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(var(--min, 220px), 1fr)); }
  .page { display: flex; flex-direction: column; gap: 16px; padding: 18px 24px var(--foot-inset, 18px); max-width: 1200px; margin: 0 auto; width: 100%; }
  h1, h2, h3 { font-family: var(--font-serif); font-weight: 500; margin: 0; color: var(--text); }
  h1 { font-size: 24px; } h2 { font-size: 18px; } h3 { font-size: 15px; }
  a { color: var(--accent); text-decoration: none; } a:hover { text-decoration: underline; }
  input, select, textarea {
    font: inherit; color: var(--text); background: var(--surface-2); border: 1px solid var(--border-strong);
    border-radius: var(--radius-sm); padding: 7px 10px; outline: none; min-width: 0;
  }
  input:focus, select:focus, textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
  /* Touch screens: at least --tap high (44px, WebUI styles.scss); data-dense opts out. Only there: elsewhere the min-height of a page counts. */
  @media (pointer: coarse) { button:not([data-dense]), select, input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]) { min-height: var(--tap, 44px); } }
  @media (max-width: 860px) { .page { padding: 14px 12px var(--foot-inset, 14px); } }
  /* --foot-inset: room under the last control for the shell's round button. */
  /* Phone: the WebUI shell's menu button is on the first line (its height, 44px, set as --head-inset). */
  .page > :first-child { margin-left: var(--head-inset, 0px); min-height: min(var(--head-inset, 0px), 40px);
    padding-right: var(--head-inset-end, 0px); }   /* room for the shell's settings gear, top right */
`;

/** A page with a head that speaks and a box at the bottom: it fills the height, so the box stays down. */
export const talkStyles = css`
  :host { display: flex; flex-direction: column; flex: 1 0 auto; }
  .page { flex: 1 0 auto; }
  .page:has(> hxk-say) { padding-bottom: 14px; }   /* the box itself is clear of the round button */
`;

/** A page made to be done in a few taps, first of all on a phone: large choices, one or two buttons as wide as the page
 *  (docs/work/2026-12-24-day-in-one-tap §3.4). Same look in every module. */
export const tapStyles = css`
  .page { max-width: 860px; }
  .picks { display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; margin: 0 -24px; padding: 2px 24px; } .picks::-webkit-scrollbar { display: none; }
  .pickb { flex: none; display: inline-flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 18px; border-radius: 999px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); font: 550 15px var(--font-sans); cursor: pointer; }
  .pickb[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
  .big { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 10px; }
  .tap { display: flex; align-items: center; justify-content: center; gap: 9px; min-height: 56px; padding: 8px 14px; border-radius: 18px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); font: 600 16px/1.2 var(--font-sans); cursor: pointer; transition: transform var(--dur-fast) var(--ease); }
  .tap:active { transform: scale(.97); } .tap:disabled { opacity: .5; cursor: default; } .tap.main { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
  .pickb:focus-visible, .tap:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; }
  .sheet { border-radius: 24px; padding: 8px 18px; }
  @media (max-width: 860px) { .picks { margin: 0 -12px; padding: 2px 12px; } }
  @media (prefers-reduced-motion: reduce) { .tap { transition: none; } }
`;

export const toneColor = (tone?: string) => {
  switch (tone) {
    case 'success': return ['var(--success)', 'var(--success-soft)'];
    case 'warning': return ['var(--warning)', 'var(--warning-soft)'];
    case 'danger': return ['var(--danger)', 'var(--danger-soft)'];
    case 'info': return ['var(--info)', 'var(--info-soft)'];
    case 'accent': return ['var(--accent)', 'var(--accent-soft)'];
    default: return ['var(--text-2)', 'var(--surface-2)'];
  }
};
