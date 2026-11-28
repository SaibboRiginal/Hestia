/**
 * <iris-email> — «Email»: one look at the mailbox for all of Hestia (Hecate), Iris hands each module the mails it
 * subscribed to. Shows the watcher (last check, Gmail push), the subscriptions per module and the last deliveries.
 */
import { HestiaElement, html, css, nothing, locale, tr, moduleLabel } from '@hestia/webui-sdk';

const API = '/api/email';

function when(iso?: string | null): string {
  if (!iso) return '–';
  const d = new Date(iso);
  return d.toDateString() === new Date().toDateString()
    ? d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

function every(seconds?: number): string {
  if (!seconds) return '–';
  return seconds < 3600 ? tr("every {0} min", Math.round(seconds / 60)) : tr("every {0} h", Math.round(seconds / 3600));
}

function rule(s: any): string {
  const parts: string[] = [];
  if (s.senders?.length) parts.push(`da ${s.senders.join(', ')}`);
  if (s.subject_contains?.length) parts.push(tr("subject with {0}", s.subject_contains.join(' / ')));
  if (s.labels?.length) parts.push(tr('label {0}', s.labels.join(', ')));
  if (s.queries?.length) parts.push(tr('searches: {0}', s.queries.join(' · ')));
  return parts.join(' · ') || tr('no rule');
}

/** «Subscribed modules» opens them: each with what it asks for (dossier 2026-11-18-real-test-problems D). */
function owners(subs: any[]): { title: string; subtitle: string }[] {
  const by = new Map<string, string[]>();
  for (const s of subs) by.set(s.owner, [...(by.get(s.owner) || []), s.title || s.key]);
  return [...by].map(([owner, what]) => ({ title: owner, subtitle: what.join(' · ') }));
}

export class IrisEmail extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true }, error: { state: true }, busy: { state: true } };
  declare data: any; declare error: string; declare busy: string;
  static styles = [...HestiaElement.styles, css`
    .head { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
    .sub { color: var(--text-3); font-size: 13px; }
    .r { display: flex; gap: 10px; align-items: flex-start; padding: 10px 0; border-top: 1px solid var(--border); }
    .r:first-child { border-top: 0; }
    .t { font-weight: 550; overflow-wrap: anywhere; }
    .det { font-size: 12px; color: var(--text-2); overflow-wrap: anywhere; }
    .tnum { font-variant-numeric: tabular-nums; }
    code { font-size: 12px; background: var(--surface-2); padding: 0 4px; border-radius: 4px; }
  `];

  constructor() { super(); this.data = null; this.error = ''; this.busy = ''; }

  connectedCallback() {
    super.connectedCallback();
    this.load();
    this.onHost('refresh', () => this.load());
  }

  private async load() {
    const r = await this.host.api('GET', `${API}/dispatch`);
    if (!r.ok) { this.error = r.status === 0 ? tr('Not available') : r.error || tr('Not available'); return; }
    this.error = ''; this.data = r.data;
  }

  private async check() {
    this.busy = 'check';
    const r = await this.host.api('POST', `${API}/check`);
    this.busy = '';
    if (!r.ok) { this.host.toast(r.error || tr('Check not started'), 'danger'); return; }
    const d = r.data || {};
    const text = d.status === 'ok' ? (d.new ? tr("{0} new emails passed to the modules", d.new) : tr('No new email'))
      : d.status === 'skipped' ? tr('Gmail not linked: link Google again') : d.status === 'busy' ? tr('Check already running')
      : d.status === 'initialized' ? tr('Check started: from now on I see the new emails') : d.error || tr('Check failed');
    this.host.toast(text, d.status === 'ok' || d.status === 'initialized' || d.status === 'busy' ? 'success' : 'warning');
    this.load();
  }

  private async backfill(s: any) {
    this.busy = s.id;
    const r = await this.host.api('POST', `${API}/subscriptions/${encodeURIComponent(s.owner)}/${encodeURIComponent(s.key)}/backfill`, { body: {} });
    this.busy = '';
    if (!r.ok || r.data?.status === 'error') { this.host.toast(r.data?.error || r.error || tr('alt::Failed'), 'danger'); return; }
    this.host.toast(tr("{0}: {1} emails found in the last {2} days", s.title || s.key, r.data.found, r.data.days), 'success');
    this.load();
  }

  private renderWatcher(w: any) {
    if (!w) return html`<hxk-card heading=${tr("Mailbox check")}><hxk-state kind="offline" text=${tr("Accounts not reachable")}></hxk-state></hxk-card>`;
    const st = w.watcher || {};
    const push = w.push || {};
    const auth = st.last_error === 'gmail_not_authorized' || String(st.last_error || '').includes('Re-authorize');
    return html`<hxk-card heading=${tr("Mailbox check")} subtitle=${tr("Just one for all of {assistant}")}>
      <div class="col" style="gap:6px">
        <div class="row wrap">
          ${push.active ? html`<hxk-badge tone="success">${tr("Gmail push active")}</hxk-badge>`
            : push.configured ? html`<hxk-badge tone="warning" title=${push.error || ''}>${tr("Gmail push configured, not connected")}</hxk-badge>`
            : html`<hxk-badge tone="neutral" title=${tr("It turns on with the Gmail push setup (see the documentation)")}>${tr("Gmail push off")}</hxk-badge>`}
          <hxk-badge tone="info">${every(w.interval_seconds)}</hxk-badge>
          ${auth ? html`<hxk-badge tone="danger">${tr("Link Google again")}</hxk-badge>` : st.last_error ? html`<hxk-badge tone="danger" title=${st.last_error}>${tr("error")}</hxk-badge>` : nothing}
        </div>
        <div class="small muted tnum">${tr("Last check")} ${when(st.last_check)} · ${tr("succeeded")} ${when(st.last_ok)} · ${st.last_new ?? 0} ${tr("new ·")} ${st.pushed_total ?? 0} ${tr("in total")}</div>
        ${st.last_error && !auth ? html`<div class="det">${st.last_error}</div>` : nothing}
      </div>
    </hxk-card>`;
  }

  private renderSubs(subs: any[]) {
    return html`<hxk-card heading=${tr("Who receives what")} subtitle=${tr("Each module asks for its emails with its own rules")}>
      ${!subs.length ? html`<hxk-state kind="empty" text=${tr("No subscribed module")}></hxk-state>` : subs.map(s => html`<div class="r">
        <div class="grow col" style="gap:3px">
          <div class="row wrap"><span class="t">${s.title || s.key}</span><hxk-badge tone="accent">${moduleLabel(s.owner)}</hxk-badge>
            ${s.last_ring === 'failed' ? html`<hxk-badge tone="warning" title=${tr("The module didn't answer: the emails wait for it in the archive")}>${tr("waiting")}</hxk-badge>` : nothing}</div>
          <div class="det">${rule(s)}</div>
          <div class="small muted tnum">${s.delivered_total || 0} ${tr("delivered · last")} ${when(s.last_delivery_at)}</div>
        </div>
        <hxk-button size="sm" variant="ghost" icon="refresh" ?loading=${this.busy === s.id} @click=${() => this.backfill(s)}
          title=${tr("Pass the emails of the last days to the module again")}>${tr("Go over")}</hxk-button>
      </div>`)}
    </hxk-card>`;
  }

  private renderLog(rows: any[]) {
    return html`<hxk-card heading=${tr("Latest deliveries")}>
      ${!rows.length ? html`<hxk-state kind="empty" text=${tr("No delivery since the last start")}></hxk-state>` : rows.map(d => html`<div class="r">
        <div class="grow col" style="gap:3px">
          <div class="row wrap"><span class="t">${d.count} → ${moduleLabel(d.owner)}</span>
            ${d.ring_ok === false ? html`<hxk-badge tone="warning">${tr("module unreachable")}</hxk-badge>` : nothing}
            ${d.source === 'backfill' ? html`<hxk-badge tone="neutral">${tr("reviewed")}</hxk-badge>` : nothing}</div>
          ${d.subjects?.length ? html`<div class="det">${d.subjects.join(' · ')}</div>` : nothing}
        </div>
        <span class="small muted tnum">${when(d.at)}</span>
      </div>`)}
    </hxk-card>`;
  }

  render() {
    if (this.error) return html`<div class="page"><hxk-page-head heading=${tr("Email")}></hxk-page-head><hxk-state kind="offline" text=${this.error}></hxk-state></div>`;
    const d = this.data;
    return html`<div class="page">
      <hxk-page-head heading=${tr("Email")} sub=${tr("Emails reach the modules by themselves: no checks per module")} ask=${tr("Email")}>
        
        <hxk-button variant="primary" icon="refresh" ?loading=${this.busy === 'check'} @click=${() => this.check()}>${tr("alt2::Check now")}</hxk-button></hxk-page-head>
      ${!d ? html`<hxk-state kind="loading"></hxk-state>` : html`
        <hxk-stat .items=${[
          { label: tr('Subscribed modules'), value: new Set((d.subscriptions || []).map((s: any) => s.owner)).size,
            list: owners(d.subscriptions || []) },
          { label: tr('Emails seen'), value: d.stats?.incoming_messages ?? 0,
            list: (d.deliveries || []).flatMap((x: any) => (x.subjects || []).map((t: string) => ({ title: t, subtitle: when(x.at) }))) },
          { label: tr('Not for anyone'), value: d.stats?.unmatched ?? 0 },
        ]}></hxk-stat>
        ${this.renderWatcher(d.watcher)}
        ${this.renderSubs(d.subscriptions || [])}
        ${this.renderLog(d.deliveries || [])}`}
    </div>`;
  }
}
