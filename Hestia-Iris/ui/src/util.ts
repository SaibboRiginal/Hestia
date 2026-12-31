/** Email plugin helpers: types, dates, the one side bar of the space, a row of the list. */
import { css, html, nothing, locale, tr } from '@hestia/webui-sdk';
import type { HestiaHost } from '@hestia/webui-sdk';

export const API = '/api/email';
export interface Mail { id: string; who: string; address: string; subject: string; words: string; line?: string; at: string; unread: boolean; mine?: boolean }
export interface Group { id: string; label: string; icon: string; color: string; done: string; page: string; items: Mail[] }
export interface Today { waiting: Mail[]; groups: Group[]; arrived: number; unsorted: number; problem: string; fix_url?: string; synced_at: string; looking: boolean }

const HUE: Record<string, number> = { blue: 2, green: 3, purple: 4, amber: 5, teal: 6, pink: 7 };
export const hue = (c: string) => `var(--cal-${HUE[c] ?? 8})`;
const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
/** Today «10:42», then «yesterday», then «18 Dec». */
export function when(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso), gap = Math.round((day(new Date()) - day(d)) / 86400000);
  return gap <= 0 ? d.toLocaleTimeString(locale(), { hour: 'numeric', minute: '2-digit' }) : gap === 1 ? tr('Yesterday').toLowerCase() : d.toLocaleDateString(locale(), { day: 'numeric', month: 'short' });
}
export const fullWhen = (iso?: string | null) => iso ? new Date(iso).toLocaleString(locale(), { weekday: 'long', day: 'numeric', month: 'long', hour: 'numeric', minute: '2-digit' }) : '';

let waiting: number | undefined;
export function mailSide(host: HestiaHost, here: string, count?: number) {
  if (count !== undefined) waiting = count;
  const item = (page: string, label: string, icon: string, n?: number) => ({ page, label, icon, count: n, active: here === page });
  host.side?.([{ items: [item('email', tr('Today'), 'mail', waiting), item('all', tr('All the emails'), 'folder'), item('sent', tr('pl.f::Sent'), 'send')] },
    { label: tr('Rules'), items: [item('rules', tr('What I check for you'), 'eye')] }]);
  if (waiting === undefined) { waiting = 0; void host.api('GET', `${API}/count`).then(r => { if (r.ok) mailSide(host, here, r.data.waiting); }); }
}

/** Only the owner can solve these, on Google's side; anything else passes by itself. */
export const theirs = (problem: string) => ['not_linked', 'scope', 'api_off'].includes(problem);
const words = (problem: string): [string, string, string] => problem === 'api_off'
  ? [tr('Gmail is switched off in your Google project'), tr('Google is linked. Switch Gmail on in the page that opens: I notice by myself and your emails arrive here.'), tr('Switch on Gmail')]
  : problem === 'scope' ? [tr('Google does not let me read your emails'), tr('The calendar is linked, the emails were not allowed. Link Google again and allow reading your email too.'), tr('Link Google again')]
  : [tr('I cannot see your emails yet'), tr('Link Google once and they arrive here by themselves.'), tr('Link Google')];
const solve = (host: HestiaHost, problem: string, fix: string) => problem === 'api_off' && fix ? window.open(fix, '_blank', 'noopener') : host.openConnection('hecate.google', problem !== 'api_off');

/** Why the emails are not there and the button that solves it: Gmail switched off, not allowed, not linked, not reachable. */
export function trouble(host: HestiaHost, problem: string, again: () => void, fix = '') {
  if (!theirs(problem)) return html`<hxk-state kind="offline" text=${tr('I cannot reach the mailbox right now')} @retry=${again}></hxk-state>`;
  const [heading, text, button] = words(problem);
  return html`<hxk-empty icon="mail" heading=${heading}>${text}<hxk-button slot="action" variant="primary" @click=${() => solve(host, problem, fix)}>${button}</hxk-button></hxk-empty>`;
}
/** The same in one line, over the emails read before. */
export function troubleLine(host: HestiaHost, problem: string, fix = '') {
  if (!theirs(problem)) return nothing;
  const [heading, , button] = words(problem);
  return html`<div class="card warn"><hxk-icon name="alert" size="18" tone="warning"></hxk-icon><span>${heading}</span><hxk-button size="sm" @click=${() => solve(host, problem, fix)}>${button}</hxk-button></div>`;
}

const face = (who: string) => {
  const w = who.replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/), n = [...who].reduce((a, c) => a + c.charCodeAt(0), 0);
  return html`<span class="av" style="--c:var(--cal-${[2, 3, 4, 5, 6, 7][n % 6]})" aria-hidden="true">${((w[0]?.[0] ?? '?') + (w[1]?.[0] ?? '')).toUpperCase()}</span>`;
};
export const row = (m: Mail, on: boolean, open: (m: Mail) => void, says = '') => html`<button class="m" aria-current=${on ? 'true' : nothing} @click=${() => open(m)}>${face(m.who)}
  <span class="x"><span class="w"><b class=${m.unread ? 'new' : ''}>${m.who}</b>${m.unread ? html`<i title=${tr('To read')}></i>` : nothing}<time>${when(m.at)}</time></span><span class="s">${says || m.subject || m.words}</span></span></button>`;

export const mailStyles = css`
  h2 { font: 700 19px/1.3 var(--font-sans); margin: 0; overflow-wrap: anywhere; } .card { border-radius: var(--radius-xl); padding: 18px 20px; }
  .warn { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 16px; } .warn span { flex: 1; min-width: 180px; }
  .split { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.45fr); gap: 18px; align-items: start; } .list { padding: 12px; } .r { display: grid; gap: 16px; min-width: 0; }
  .seg { display: inline-flex; padding: 3px; border-radius: 13px; background: var(--surface-2); margin: 2px 4px 8px; } .seg button { border: 0; background: none; font: inherit; font-size: 14px; color: var(--text-2); min-height: 34px; padding: 0 14px; border-radius: 10px; cursor: pointer; } .seg [aria-pressed=true] { background: var(--surface); color: var(--text); font-weight: 600; box-shadow: var(--shadow-1); }
  .m { width: 100%; display: flex; gap: 12px; align-items: center; padding: 9px 11px; border: 0; border-radius: 16px; background: none; color: var(--text); font: inherit; text-align: left; cursor: pointer; } .m:hover { background: var(--surface-2); } .m[aria-current] { background: var(--accent-soft); }
  .av { width: 40px; height: 40px; flex: none; border-radius: 50%; display: grid; place-items: center; font-weight: 700; font-size: 14px; color: var(--c); background: color-mix(in srgb, var(--c) 18%, transparent); }
  .x { flex: 1; min-width: 0; } .w { display: flex; align-items: center; gap: 7px; } .w b { font-weight: 500; font-size: 15px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .w b.new { font-weight: 700; } .w i { width: 8px; height: 8px; flex: none; border-radius: 50%; background: var(--accent); } .w time { margin-left: auto; flex: none; color: var(--text-3); font-size: 13px; }
  .s { display: block; color: var(--text-2); font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .g { width: 100%; display: flex; align-items: center; gap: 12px; padding: 11px; border: 0; background: none; color: var(--text); font: inherit; text-align: left; } button.g { cursor: pointer; border-radius: 14px; } button.g:hover { background: var(--surface-2); } .gs + .gs { border-top: 1px solid var(--border); }
  .ic { width: 32px; height: 32px; flex: none; display: grid; place-items: center; border-radius: 11px; color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent); } .g .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-3); font-size: 14px; } .g .t b { color: var(--text); font-size: 15px; font-weight: 600; margin-right: 5px; } .g .n { color: var(--text-3); font-variant-numeric: tabular-nums; display: flex; align-items: center; gap: 5px; } .g[aria-expanded=true] .n hxk-icon { transform: rotate(90deg); }
  button:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 1px; }
  @media (max-width: 1000px) { .split { grid-template-columns: minmax(0, 1fr); } .split[data-open] .list, .split:not([data-open]) .r .reader { display: none; } }
  @media (max-width: 480px) { .card { padding: 15px 14px; } .list { padding: 9px 6px; } }
`;
/** One column: the mail opens over the list. */
export const narrow = () => matchMedia('(max-width: 1000px)').matches;
