/**
 * <hercules-adapt> — «How is the day?»: little time, little energy, something hurts → the workout as it would become, at every
 * touch. `template` = the plan to start; without it, what is left of the workout in progress. Event `done` (detail true = applied).
 */
import { HestiaElement, css, html, nothing, tr } from '@hestia/webui-sdk';
import { API, Local, local, nowIso, uuid } from './data';
import { working } from './session';
import { PAIN_AREAS, amount, herculesStyles, minutes } from './util';

export class HerculesAdapt extends HestiaElement {
  static properties = { ...HestiaElement.properties, template: {}, preset: { attribute: false }, c: { state: true }, plan: { state: true }, busy: { state: true } };
  declare template: string; declare preset: any; declare c: { energy: number | null; time: number | null; pain: string[] }; declare plan: any; declare busy: string;
  private L!: Local; private turn = 0;
  static styles = [...HestiaElement.styles, herculesStyles, css`
    .q { display: grid; gap: 8px; margin-bottom: 16px; } .q > span { font-weight: 600; } .chip { min-height: 40px; padding: 8px 14px; font-size: 14px; }
    .was { background: var(--accent-soft); border-radius: var(--radius-lg); padding: 12px 15px; margin-bottom: 10px; } .was ul { margin: 6px 0 0; padding-left: 18px; font-size: 14px; }
    .e { display: flex; gap: 12px; padding: 7px 0; } .e span:first-child { flex: 1; min-width: 0; } .e span + span { color: var(--text-2); white-space: nowrap; } .e.off { opacity: .55; text-decoration: line-through; } .warn { color: var(--warning); font-size: 14px; }`];
  constructor() { super(); this.template = ''; this.preset = {}; this.c = { energy: null, time: null, pain: [] }; this.plan = null; this.busy = ''; }
  connectedCallback() { super.connectedCallback(); this.L = local(this.host); this.c = { ...this.c, ...this.preset }; if (this.asked) void this.look(); }
  private get asked() { return !!(this.c.energy || this.c.time || this.c.pain.length); }
  private set(p: Partial<typeof this.c>) { this.c = { ...this.c, ...p }; if (this.asked) void this.look(); else this.plan = null; }
  private async look() {
    const turn = ++this.turn;
    this.busy = 'look';
    await this.L.sync();
    const r = await this.host.api('POST', `${API}/adapt`, { body: { energy: this.c.energy, time_minutes: this.c.time, pain_areas: this.c.pain, template_id: this.template || null } });
    if (turn !== this.turn) return;
    this.busy = '';
    if (r.ok) this.plan = r.data; else { this.plan = null; this.host.toast(r.status === 0 ? tr('To adapt a connection is needed: you can still start the plan') : r.error || tr('Adaptation failed'), 'warning'); }
  }
  private async apply() {
    this.busy = 'apply';
    this.L.put('checkin', uuid(), { at: nowIso(), energy: this.c.energy, time_minutes: this.c.time, pain_areas: this.c.pain, free_text: '' });
    const r = await this.host.api('POST', `${API}/adapt/${this.plan.adaptation_id}/apply`);
    this.busy = '';
    if (!r.ok) { this.host.toast(r.error || tr('alt::Failed'), 'danger'); return; }
    await this.L.sync();
    this.close(true);
  }
  private close(ok = false) { this.dispatchEvent(new CustomEvent('done', { detail: ok })); }
  render() {
    const c = this.c, a = this.plan, exs = this.L?.exercises();
    return html`<hxk-dialog open heading=${tr('How is the day?')} @close=${() => this.close()}>
      <div class="q"><span>${tr('I have')}</span><div class="chips">${[20, 30, 45, 60].map(v => html`<button class="chip" aria-pressed=${c.time === v} @click=${() => this.set({ time: c.time === v ? null : v })}>${minutes(v)}</button>`)}</div></div>
      <div class="q"><span>${tr('Energy')}</span><div class="chips">${[[1, tr('f::Very little')], [2, tr('f::Little')], [3, tr('f::Normal')], [5, tr('f::Plenty')]].map(([v, l]) => html`<button class="chip" aria-pressed=${c.energy === v} @click=${() => this.set({ energy: c.energy === v ? null : v as number })}>${l}</button>`)}</div></div>
      <div class="q"><span>${tr('It hurts here')}</span><div class="chips">${PAIN_AREAS.map(([p, l]) => html`<button class="chip warn" aria-pressed=${c.pain.includes(p)} @click=${() => this.set({ pain: c.pain.includes(p) ? c.pain.filter(x => x !== p) : [...c.pain, p] })}>${tr(l)}</button>`)}</div></div>
      ${a ? html`<div class="was"><b>${a.minutes_before === a.minutes_after ? tr('It stays about {0}.', minutes(a.minutes_after)) : tr('From {0} to {1}.', minutes(a.minutes_before), minutes(a.minutes_after))}</b>
          ${a.trace?.length ? html`<ul>${a.trace.map((x: string) => html`<li>${x}</li>`)}</ul>` : nothing}</div>
        ${(a.warnings || []).map((w: string) => html`<p class="warn">${w}</p>`)}
        ${(a.exercises || []).map((e: any) => { const x = exs.get(e.exercise_id), w = working(e); return html`<div class="e ${e.skipped ? 'off' : ''}"><span>${x?.name || '?'}</span><span>${amount(w.length, w[0] || {}, x?.kind)}</span></div>`; })}`
        : html`<p class="muted">${this.busy ? tr('I am working it out…') : tr('Touch what is true today: I show you the workout as it would become.')}</p>`}
      <hxk-button slot="footer" variant="primary" ?disabled=${!a} ?loading=${!!this.busy} @click=${() => this.apply()}>${this.template ? tr('Start like this') : tr('Go on like this')}</hxk-button>
    </hxk-dialog>`;
  }
}
