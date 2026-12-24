/**
 * <iris-rules> — «What I check for you»: which emails each module takes by itself, what happened to them, and the one look at
 * the mailbox that serves them all.
 */
import { HestiaElement, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, hue, mailSide, when } from './util';

function every(seconds?: number): string {
  if (!seconds) return '–';
  return seconds < 3600 ? tr("every {0} min", Math.round(seconds / 60)) : tr("every {0} h", Math.round(seconds / 3600));
}

function rule(s: any): string {
  const parts: string[] = [];
  if (s.senders?.length) parts.push(tr('from {0}', s.senders.join(', ')));
  if (s.subject_contains?.length) parts.push(tr("subject with {0}", s.subject_contains.join(' / ')));
  if (s.labels?.length) parts.push(tr('label {0}', s.labels.join(', ')));
  if (s.queries?.length) parts.push(tr('searches: {0}', s.queries.join(' · ')));
  return parts.join(' · ') || tr('no rule');
}

export class IrisRules extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true }, busy: { state: true }, shown: { state: true } };
  declare data: any; declare busy: string; declare shown: string;
  static styles = [...HestiaElement.styles, talkStyles, css`
    .card { border-radius: var(--radius-xl); padding: 16px 20px; } h2 { font: 600 16px/1.3 var(--font-sans); margin: 0 0 4px; }
    .l { display: flex; gap: 14px; align-items: center; padding: 13px 0; } .l + .l { border-top: 1px solid var(--border); } .g { flex: 1; min-width: 0; } .g b { font-size: 15px; font-weight: 600; } .g p { margin: 2px 0 0; color: var(--text-2); font-size: 14px; overflow-wrap: anywhere; } .g .d { color: var(--text-3); font-size: 13.5px; }
    .ic { width: 38px; height: 38px; flex: none; display: grid; place-items: center; border-radius: 12px; color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent); }
    @media (max-width: 480px) { .card { padding: 13px 14px; } .l { align-items: flex-start; gap: 11px; } .l hxk-button { margin-right: -8px; } }`];
  constructor() { super(); this.data = undefined; this.busy = ''; this.shown = ''; }
  connectedCallback() { super.connectedCallback(); mailSide(this.host, 'rules'); void this.load(); this.onHost('refresh', () => void this.load()); }
  private async load() { const r = await this.host.api('GET', `${API}/dispatch`); if (r.ok) this.data = r.data; else this.data ??= null; }
  private async check() {
    this.busy = 'check';
    const r = await this.host.api('POST', `${API}/check`), d = r.data || {};
    this.busy = '';
    if (!r.ok) { this.host.toast(r.error || tr('Check not started'), 'danger'); return; }
    const text = d.status === 'ok' ? d.new ? tr('{0} arrived.', plural(d.new, 'new email', 'new emails')) : tr('No new email') : d.status === 'skipped' ? tr('Gmail not linked: link Google again')
      : d.status === 'busy' ? tr('Check already running') : d.status === 'initialized' ? tr('Check started: from now on I see the new emails') : tr('Check failed');
    this.host.toast(text, ['ok', 'initialized', 'busy'].includes(d.status) ? 'success' : 'warning');
    void this.load();
  }
  private async again(s: any) {
    this.busy = s.id;
    const r = await this.host.api('POST', `${API}/subscriptions/${encodeURIComponent(s.owner)}/${encodeURIComponent(s.key)}/backfill`, { body: {} });
    this.busy = '';
    if (!r.ok || r.data?.status === 'error') { this.host.toast(r.data?.error || r.error || tr('alt::Failed'), 'danger'); return; }
    this.host.toast(tr("{0}: {1} emails found in the last {2} days", s.title || s.key, r.data.found, r.data.days), 'success');
    void this.load();
  }
  private under(w: any): string {
    if (!w) return tr('I cannot reach the mailbox right now');
    const st = w.watcher || {};
    if (st.last_error) return /not_authorized|not authorized|Re-authorize|invalid_grant/.test(String(st.last_error)) ? tr('Gmail is not linked any more: link Google again.') : tr('The last look did not work, I try again by myself.');
    return st.last_ok ? tr('Last look: {0}. {1}.', when(st.last_ok), w.push?.active ? tr('New emails reach me at once') : tr('I look {0}', every(w.interval_seconds))) : '';
  }
  render() {
    const d = this.data;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const subs: any[] = d.subscriptions || [];
    return html`<div class="page">
      <hxk-hero kicker=${tr('What I check for you')} heading=${subs.length ? tr('These emails I handle by myself.') : tr('No email to handle by myself yet.')} sub=${this.under(d.watcher)}>
        <hxk-button icon="refresh" ?loading=${this.busy === 'check'} @click=${() => this.check()}>${tr('alt2::Check now')}</hxk-button></hxk-hero>
      ${subs.length ? html`<div class="card">${subs.map(s => html`<div class="l"><span class="ic" style="--c:${hue(s.color)}"><hxk-icon name=${s.icon || 'mail'} size="18"></hxk-icon></span>
        <div class="g"><b>${s.title || s.key}</b><p>${s.description}</p><div class="d">${s.delivered_total ? tr('{0}, the last {1}', plural(s.delivered_total, 'email', 'emails'), when(s.last_delivery_at)) : tr('none so far')}${s.last_ring === 'failed' ? ` · ${tr('the last ones wait to be read')}` : ''}
          · <button class="link" style="border:0;background:none;padding:0;font:inherit;color:var(--accent);cursor:pointer" aria-expanded=${this.shown === s.id} @click=${() => (this.shown = this.shown === s.id ? '' : s.id)}>${tr('How I recognise them')}</button></div>
          ${this.shown === s.id ? html`<p>${rule(s)}</p>` : nothing}</div>
        <hxk-button size="sm" variant="ghost" ?loading=${this.busy === s.id} title=${tr('Look again at the emails of the last days')} @click=${() => this.again(s)}>${tr('Look again')}</hxk-button></div>`)}</div>` : nothing}
      <hxk-say placeholder=${tr('Tell me when the gym writes…')} .hints=${{ page: 'email rules' }}></hxk-say>
    </div>`;
  }
}
