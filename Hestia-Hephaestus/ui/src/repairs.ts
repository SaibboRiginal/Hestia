/**
 * <hephaestus-repairs> — "Repairs": the remediation tasks of Hephaestus (runbook, consent, dry-run,
 * outcome, whether it can be undone, notes). Read only: approving or undoing a repair keeps its consent path
 * (chat / Telegram tools). SPEC docs/work/2026-10-18-core-modules-and-external-mcp §A2.
 */
import { HestiaElement, html, css, nothing, tr, moduleLabel } from '@hestia/webui-sdk';
import { API, STATE, CONSENT, when, short } from './util';

const FILTERS = [
  { value: '', label: tr('All') }, { value: 'pending_approval', label: tr('To approve') }, { value: 'failed', label: tr('f.pl::Failed') },
  { value: 'succeeded', label: tr('Succeeded') }, { value: 'rolled_back', label: tr('f.pl::Cancelled') }, { value: 'escalated', label: tr('Passed to Forge') },
];
const UNDO: Record<string, string> = {
  restored: tr('data restored'), cancelled: tr('stopped before changing anything'),
  nothing_to_undo: tr('nothing to restore'), failed: tr('restore failed, you can retry'),
};

/** What was wrong, in words (`service_down` → «does not answer»). */
const PROBLEM: Record<string, string> = { service_down: tr('does not answer'), service_degraded: tr('works badly') };
const problem = (issue: string) => PROBLEM[issue] || String(issue || '').replace(/_/g, ' ');

export class HephaestusRepairs extends HestiaElement {
  static properties = { ...HestiaElement.properties, tasks: { state: true }, runbooks: { state: true }, info: { state: true },
                        error: { state: true }, filter: { state: true }, open: { state: true } };
  declare tasks: any[] | null; declare runbooks: Record<string, any>; declare info: any; declare error: string;
  declare filter: string; declare open: string;
  static styles = [...HestiaElement.styles, css`
    .head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    h1 { font-size: 20px; margin: 0; } .sub { color: var(--text-3); font-size: 13px; }
    .t { padding: 12px 0; border-top: 1px solid var(--border); cursor: pointer; }
    .t:first-child { border-top: 0; }
    .top { display: flex; gap: 8px; align-items: flex-start; }
    .meta { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-top: 2px; }
    .det { display: flex; flex-direction: column; gap: 10px; margin-top: 10px; cursor: default; }
    .kv { display: grid; grid-template-columns: max-content 1fr; gap: 4px 12px; font-size: 13px; }
    .kv span:nth-child(odd) { color: var(--text-3); }
    ol { margin: 0; padding-left: 20px; font-size: 13px; } li { margin: 2px 0; }
    .notes { font-size: 13px; display: flex; flex-direction: column; gap: 2px; }
    pre { white-space: pre-wrap; word-break: break-word; background: var(--surface-2); border-radius: var(--radius-sm);
      padding: 8px 10px; font-size: 12px; margin: 0; max-height: 220px; overflow: auto; }
    .note { font-size: 12px; color: var(--text-3); }
    .filter { min-width: 180px; }
    code { font-size: 12px; word-break: break-all; }
  `];
  constructor() { super(); this.tasks = null; this.runbooks = {}; this.info = null; this.error = ''; this.filter = ''; this.open = ''; }

  connectedCallback() { super.connectedCallback(); this.load(); this.onHost('refresh', () => this.load()); }

  /** Approve or undo a repair with a button (never a command to type). */
  private async act(t: any, verb: 'approve' | 'rollback') {
    const body = verb === 'approve' ? { approved_by: 'owner' } : { requested_by: 'owner' };
    const r = await this.host.api('POST', `${API}/remediate/${t.task_id}/${verb}`, { body });
    if (!r.ok) this.host.toast(tr("It didn't work: try again in a moment."), 'warning');
    this.load();
  }

  private async load() {
    const [t, r, s] = await Promise.all([
      this.host.api('GET', `${API}/tasks`, { query: { limit: 200 } }),
      this.host.api('GET', `${API}/runbooks`),
      this.host.api('GET', `${API}/status`),
    ]);
    if (!t.ok) { this.error = t.status === 0 || !t.error ? tr('Not available') : t.error; return; }
    this.error = '';
    this.tasks = t.data?.tasks || [];
    this.runbooks = Object.fromEntries((r.ok ? r.data?.runbooks || [] : []).map((b: any) => [b.runbook_id, b]));
    this.info = s.ok ? s.data : null;
  }

  private stats() {
    const n = (st: string) => (this.tasks || []).filter(t => t.state === st).length;
    return [
      { label: tr('To approve'), value: n('pending_approval'), tone: n('pending_approval') ? 'warning' : 'neutral' },
      { label: tr('Succeeded'), value: n('succeeded'), tone: 'success' },
      { label: tr('f.pl::Failed'), value: n('failed'), tone: n('failed') ? 'danger' : 'neutral' },
      { label: tr('f.pl::Cancelled'), value: n('rolled_back') },
    ];
  }

  private renderDetail(t: any) {
    const rb = this.runbooks[t.runbook_id];
    const res = t.execution_result;
    return html`<div class="det" @click=${(e: Event) => e.stopPropagation()}>
      <div class="kv">
        <span>${tr("Runbook")}</span><span>${rb ? html`<b>${tr(rb.title)}</b> · ${tr(rb.summary)}` : t.runbook_id || '–'}</span>
        <span>${tr("Consent required")}</span><span>${rb ? CONSENT[rb.consent_tier] || rb.consent_tier : '–'}</span>
        <span>${tr("Try (dry-run)")}</span><span>${t.dry_run ? tr('yes, no real change') : tr('no, real run')}</span>
        <span>${tr("Environment")}</span><span>${t.environment || '–'}</span>
        <span>${tr("Severity")}</span><span>${t.severity || '–'}</span>
        <span>${tr("Origin")}</span><span>${t.source || '–'}${t.auto_approve ? tr(' · auto-approval requested') : ''}</span>
        <span>${tr("Attempts")}</span><span>${t.attempts ?? 1}</span>
        <span>${tr("It can be undone")}</span><span>${t.undoable ? tr('yes, changed data is restored') : tr('no, it did not change data to restore')}</span>
        ${t.rollback_result ? html`<span>${tr("n::Undo")}</span><span>${UNDO[t.rollback_result.status] || t.rollback_result.status}</span>` : nothing}
        <span>${tr("alt::Branch")}</span><span><code>${t.branch || '–'}</code></span>
        ${t.forge_task_id ? html`<span>Forge</span><span>${tr("handed to development:")} <a href=${this.host.link('development', { task: t.forge_task_id })} @click=${(e: Event) => { e.preventDefault(); this.host.navigate('development', { task: t.forge_task_id }); }}>${"task"} <code>${short(t.forge_task_id)}</code> ${tr("in Development")}</a></span>` : nothing}
        <span>Id</span><span><code>${t.task_id}</code></span>
      </div>
      ${rb?.steps?.length ? html`<div><div class="small muted">${tr("Runbook steps")}</div><ol>${rb.steps.map((s: any) => html`<li>${tr(s.title)}
        <span class="small muted">· ${s.read_only ? tr('read only') : tr('alt::change')}${s.rollback_checkpoint ? tr(" · restore point {0}", s.rollback_checkpoint) : ''}</span></li>`)}</ol></div>` : nothing}
      ${(t.notifications || []).length ? html`<div><div class="small muted">${tr("alt2::History")}</div><div class="notes">
        ${t.notifications.map((n: any) => html`<div><span class="muted">${when(n.ts)}</span> · ${n.note}</div>`)}</div></div>` : nothing}
      ${res ? html`<div><div class="small muted">${tr("Outcome")}</div><pre>${JSON.stringify(res, null, 2).slice(0, 4000)}</pre></div>` : nothing}
      ${t.state === 'pending_approval' ? html`<div class="row"><hxk-button variant="primary" icon="check" @click=${() => this.act(t, 'approve')}>${tr("Approve")}</hxk-button></div>`
        : t.state === 'succeeded' && t.undoable ? html`<div class="row"><hxk-button variant="ghost" icon="undo" @click=${() => this.act(t, 'rollback')}>${tr("alt::Undo")}</hxk-button></div>` : nothing}
    </div>`;
  }

  render() {
    if (this.error) return html`<div class="page"><hxk-state kind="offline" text=${this.error}></hxk-state></div>`;
    if (!this.tasks) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const list = this.tasks.filter(t => !this.filter || t.state === this.filter);
    return html`<div class="page">
      <hxk-page-head heading=${tr("Repairs")} sub=${tr("When a service breaks, I repair it: you decide on the real thing")} ask=${tr("Repairs")}>
        <hxk-button variant="ghost" icon="refresh" title=${tr("Refresh")} @click=${() => this.load()}></hxk-button></hxk-page-head>
      <hxk-stat .items=${this.stats()}></hxk-stat>
      ${this.info ? html`<div class="note">${this.info.production_execution_allowed
        ? tr('I know {0} kinds of repair and I can apply them on my own.', this.info.runbook_count)
        : tr('I know {0} kinds of repair: I try them as a test, and for real only with your ok.', this.info.runbook_count)}</div>` : nothing}
      <div class="filter"><hxk-field label=${tr("Show")} type="enum" .options=${FILTERS} .value=${this.filter}
        @change=${(e: any) => (this.filter = e.detail || '')}></hxk-field></div>
      ${list.length ? html`<div class="card">${list.map(t => {
        const st = STATE[t.state] || { label: t.state, tone: 'neutral' };
        const rb = this.runbooks[t.runbook_id];
        return html`<div class="t" @click=${() => (this.open = this.open === t.task_id ? '' : t.task_id)}>
          <div class="top"><div class="grow"><b>${moduleLabel(t.service)}</b> · ${problem(t.issue)}</div><hxk-badge tone=${st.tone}>${st.label}</hxk-badge></div>
          <div class="meta small muted"><span>${rb ? tr(rb.title) : t.runbook_id}</span><span>${t.dry_run ? tr('trial') : tr('real')}</span>
            <span>${when(t.updated_at || t.created_at)}</span>${(t.attempts || 1) > 1 ? html`<span>${t.attempts} ${tr("attempts")}</span>` : nothing}</div>
          ${this.open === t.task_id ? this.renderDetail(t) : nothing}
        </div>`;
      })}</div>`
        : html`<hxk-state kind="empty" text=${this.filter ? tr('No repair in this state.') : tr('No repairs: the services didn\'t need any.')}></hxk-state>`}
    </div>`;
  }
}
