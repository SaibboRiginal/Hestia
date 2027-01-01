/** Email plugin helpers: types, dates, the one side bar of the space, a row of the list. */
import { css, html, nothing, locale, tr } from '@hestia/webui-sdk';
import type { HestiaHost } from '@hestia/webui-sdk';

export const API = '/api/email';
export interface Mail { id: string; who: string; address: string; subject: string; words: string; line?: string; at: string; unread: boolean; unread_why?: string; mine?: boolean }
export interface Group { id: string; label: string; icon: string; color: string; done: string; page: string; items: Mail[] }
export interface Today { waiting: Mail[]; groups: Group[]; arrived: number; unsorted: number; unread: number; may_change: boolean; problem: string; fix_url?: string; synced_at: string; looking: boolean }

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

let unread: number | undefined;
export function mailSide(host: HestiaHost, here: string, count?: number) {
  if (count !== undefined) unread = count;
  const item = (page: string, label: string, icon: string, n?: number) => ({ page, label, icon, count: n, active: here === page });
  host.side?.([{ items: [item('email', tr('Today'), 'mail', unread), item('all', tr('All the emails'), 'folder'), item('sent', tr('pl.f::Sent'), 'send'), item('archive', tr('pl.f::Archived'), 'archive'), item('trash', tr('Bin'), 'trash')] },
    { label: tr('From your emails'), items: [item('purchases', tr('Purchases and parcels'), 'bag')] },
    { label: tr('Rules'), items: [item('rules', tr('What I check for you'), 'eye')] }]);
  if (unread === undefined) { unread = 0; void host.api('GET', `${API}/count`).then(r => { if (r.ok) mailSide(host, here, r.data.unread); }); }
}

/** The owner's press on one or more mails; «Undo» puts them back. Resolves true when it was done. */
export async function change(host: HestiaHost, ids: string[], what: string, after: () => void): Promise<boolean> {
  const r = await host.api('POST', `${API}/letters/change`, { body: { ids, what } });
  if (!r.ok) {
    const link = r.status === 409 ? { label: tr('Link Google again'), run: () => host.openConnection('hecate.google', true) } : undefined;
    host.toast(r.error || tr("I couldn't do it"), 'danger', link);
    return false;
  }
  const one = ids.length === 1, said: Record<string, string> = {
    archive: one ? tr('Email archived.') : tr('{0} emails archived.', ids.length), trash: one ? tr('Email in the bin: it stays there for 30 days.') : tr('{0} emails in the bin: they stay there for 30 days.', ids.length),
    read: one ? '' : tr('{0} emails marked as read.', ids.length), unread: one ? '' : tr('{0} emails marked as unread.', ids.length), inbox: tr('Back in your inbox.'), untrash: tr('Out of the bin.') };
  if (said[what]) host.toast(said[what], 'success', { label: tr('Undo'), run: () => void change(host, ids, r.data.back, after) });
  after();
  return true;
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
export { face };
export const mailStyles = css`
  :host { display: flex; flex-direction: column; flex: 1 1 0; min-height: 0; }
  .wrapper { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 12px; padding: 16px 20px 18px; position: relative; max-width: 1500px; width: 100%; margin: 0 auto; box-sizing: border-box; }
  .top { display: flex; align-items: center; gap: 12px; min-height: 40px; margin-left: var(--head-inset, 0px); padding-right: var(--head-inset-end, 0px); } .top h1 { flex: 1; min-width: 0; font: 650 22px/1.25 var(--font-serif); overflow-wrap: anywhere; } .top small { display: block; font: 400 14px/1.4 var(--font-sans); color: var(--text-2); margin-top: 2px; }
  .warn { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 10px 16px; } .warn span { flex: 1; min-width: 180px; }
  .av { width: 32px; height: 32px; flex: none; border-radius: 50%; display: grid; place-items: center; font-weight: 700; font-size: 12.5px; color: var(--c); background: color-mix(in srgb, var(--c) 18%, transparent); }
  .ic { width: 32px; height: 32px; flex: none; display: grid; place-items: center; border-radius: 11px; color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent); }
  .chips { display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; flex: none; padding: 2px; } .chips::-webkit-scrollbar { display: none; }
  .chips button { flex: none; display: inline-flex; gap: 7px; align-items: center; min-height: 36px; padding: 0 14px; border: 1px solid var(--border); border-radius: 13px; background: var(--surface); color: var(--text-2); font: 500 14px var(--font-sans); cursor: pointer; } .chips button[aria-pressed=true] { background: var(--accent-soft); color: var(--text); border-color: transparent; font-weight: 650; } .chips i { font-style: normal; color: var(--text-3); }
  .pane { background: var(--surface); border: 1px solid var(--border); border-radius: 22px; display: flex; flex-direction: column; min-height: 0; overflow: hidden; }
  button:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: -2px; }
  @media (max-width: 860px) { .wrapper { padding: 14px 10px 0; gap: 9px; } .top { padding-left: 8px; } .top h1 { font-size: 18px; } .pane { border-radius: 18px 18px 0 0; border-bottom: 0; } }
`;
/** The phone: the mail covers the whole screen. */
export const narrow = () => matchMedia('(max-width: 860px)').matches;
