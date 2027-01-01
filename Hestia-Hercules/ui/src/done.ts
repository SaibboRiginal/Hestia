/**
 * <hercules-done> — «How did it go?» (docs/work/2026-12-24-day-in-one-tap §3.5): he trains with the app of his gym; here he says
 * which workout it was, sees the weights of the last time, «all the same» or what changed, then how hard it was. Any workout on
 * any day, or a run, a walk, stretching. No model behind it: fixed steps, that work on the phone with nothing but taps.
 */
import { HestiaElement, css, html, nothing, talkStyles, tapStyles, tr } from '@hestia/webui-sdk';
import { API, uuid } from './data';
import { dayLabel, dur, herculesStyles, kg, localDay, pace, today, trainSide } from './util';

const EFFORT: [string, string, string][] = [['easy', tr('Easy'), 'smile'], ['right', tr('effort::Right'), 'check-circle'], ['hard', tr('Hard'), 'flame']];
const ICON: Record<string, string> = { run: 'run', bike: 'refresh', walk: 'map-pin', swim: 'droplet', stretch: 'smile' };
const FAR = ['run', 'bike', 'walk', 'swim'];

export class HerculesDone extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true }, kind: { state: true }, date: { state: true }, step: { state: true }, out: { state: true }, busy: { state: true }, plan: { state: true }, min: { state: true }, km: { state: true }, hr: { state: true } };
  declare d: any; declare kind: string; declare date: string; declare step: 'look' | 'change' | 'effort' | 'saved'; declare out: any; declare busy: string; declare plan: any; declare min: number; declare km: number; declare hr: number;
  private sending = uuid();
  static styles = [...HestiaElement.styles, talkStyles, herculesStyles, tapStyles, css`
    .ex { display: flex; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid var(--border); min-height: 58px; flex-wrap: wrap; } .ex:first-child { border-top: 0; } .ex .n { flex: 1 1 150px; min-width: 0; font-size: 16px; font-weight: 600; overflow-wrap: anywhere; line-height: 1.25; }
    .ex .v { font-size: 16px; color: var(--text-2); font-variant-numeric: tabular-nums; white-space: nowrap; } .ex .v b { color: var(--text); font-size: 18px; } .ex.edit .n { flex-basis: 100%; }
    .steps { display: flex; gap: 10px; flex-wrap: wrap; } .stp { display: flex; align-items: center; border: 1px solid var(--border-strong); border-radius: 16px; overflow: hidden; background: var(--surface); }
    .stp button { width: 48px; height: 48px; border: 0; background: none; color: var(--accent); display: grid; place-items: center; cursor: pointer; } .stp button:active { background: var(--accent-soft); } .stp span { min-width: 70px; text-align: center; font-weight: 650; font-size: 16px; font-variant-numeric: tabular-nums; } .stp small { display: block; font-weight: 400; color: var(--text-3); font-size: 12px; margin-top: -2px; }
    @media (max-width: 480px) { .steps { display: grid; grid-template-columns: 1fr 1fr; width: 100%; } .stp span { flex: 1; min-width: 0; } .ex.edit { padding: 14px 0; } }
    .q { font: 650 19px var(--font-sans); margin: 4px 2px 0; } .eff .tap { flex-direction: column; min-height: 88px; gap: 6px; }
    .fine { text-align: center; padding: 26px 18px; } .fine .rd { width: 66px; height: 66px; margin: 0 auto 12px; border-radius: 50%; background: var(--success); color: #fff; display: grid; place-items: center; } .fine b { font-size: 21px; display: block; } .fine p { font-size: 16px; color: var(--text-2); margin: 6px auto 0; max-width: 42ch; }
    .was { display: flex; align-items: center; gap: 10px; font-size: 15px; } .was span { flex: 1; min-width: 0; } .was hxk-icon { color: var(--success); }
    .rec { display: flex; align-items: center; gap: 8px; justify-content: center; margin-top: 10px; font-weight: 600; } .rec hxk-icon { color: var(--warning); }
    .oth { position: relative; } .oth[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); } .oth input { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: pointer; } .pl input { flex: 1; min-width: 0; min-height: 44px; } .pl input.s { flex: 0 0 62px; text-align: center; }`];
  constructor() { super(); this.d = undefined; this.kind = ''; this.date = today(); this.step = 'look'; this.out = null; this.busy = ''; this.plan = null; this.min = 30; this.km = 0; this.hr = 0; }
  connectedCallback() {
    super.connectedCallback();
    trainSide(this.host, 'done');
    if (/^\d{4}-\d{2}-\d{2}$/.test(this.ctx?.query?.date || '')) this.date = this.ctx.query.date;
    this.kind = this.ctx?.query?.kind || '';
    void this.load(this.ctx?.query?.plan || '');
  }
  private async call(method: any, path: string, body?: unknown) {
    const r = await this.host.api(method, `${API}${path}`, { body });
    if (!r.ok) this.host.toast(r.error || tr('Error'), r.status === 202 ? 'info' : 'warning');
    return r;
  }
  private async load(id = '') {
    const r = await this.host.api('GET', `${API}/done`, { query: { template_id: id, date: this.date } });
    if (!r.ok) { this.d ??= null; return; }
    this.d = r.data; this.step = 'look';
  }
  /** Every plan is already here with its numbers: at once, also without network. */
  private pick(id: string) {
    this.kind = ''; this.step = 'look';
    const w = this.d.workouts.find((x: any) => x.id === id);
    if (w?.exercises) this.d = { ...this.d, chosen: id, name: w.name, exercises: w.exercises }; else void this.load(id);
  }
  /** Today's list with what he wrote without network. */
  private get written(): any[] {
    let out = this.d.done_today.filter((x: any) => !x.at || localDay(x.at) === today());       // not those of yesterday's copy
    for (const w of this.host.waiting?.() ?? []) {
      const b = w.body ?? {}, gone = w.method === 'DELETE' && /\/done\/([^/]+)$/.exec(w.path)?.[1];
      if (gone) out = out.filter((x: any) => x.id !== decodeURIComponent(gone));
      else if (w.method === 'POST' && w.path === `${API}/done` && (b.date || localDay(new Date(b.at || w.at))) === today() && !out.some((x: any) => x.id === b.id)) {
        const name = (b.kind ? this.d.activities : this.d.workouts).find((x: any) => x.id === (b.kind || b.template_id))?.name;
        if (name) out.push({ id: b.id, name });
      }
    }
    return out;
  }
  private act(k: string) { this.kind = k; this.step = 'look'; this.km = this.hr = 0; this.min = k === 'stretch' ? 10 : 30; }

  // ── what changed ────────────────────────────────────────────────────
  private change(i: number, f: (sets: any[]) => any[]) { this.d = { ...this.d, exercises: this.d.exercises.map((e: any, k: number) => k === i ? { ...e, sets: f(e.sets.length ? e.sets : [{ weight_kg: null, reps: 8, duration_s: null }]) } : e) }; }
  private weight(i: number, by: number) { this.change(i, s => s.map(x => ({ ...x, weight_kg: Math.max(0, Math.round(((x.weight_kg ?? 0) + by) * 100) / 100) }))); }
  private reps(i: number, by: number) { this.change(i, s => s.map(x => x.duration_s && !x.reps ? { ...x, duration_s: Math.max(5, x.duration_s + by * 5) } : { ...x, reps: Math.max(1, (x.reps ?? 8) + by) })); }
  private sets(i: number, by: number) { this.change(i, s => by > 0 ? [...s, { ...s[s.length - 1] }] : s.length > 1 ? s.slice(0, -1) : s); }

  private when() { return this.date === today() ? { at: new Date().toISOString() } : { date: this.date }; }
  private async save(body: any) {
    if (this.busy) return;
    this.busy = body.effort || 'save';
    const r = await this.call('POST', '/done', { id: this.sending, ...this.when(), ...body });
    this.busy = '';
    if (!r.ok && r.status !== 202) return;                                  // the same id again: it can never be written twice
    this.out = r.ok ? r.data : { id: this.sending, name: this.kind ? this.d.activities.find((a: any) => a.id === this.kind)?.name : this.d.name, text: r.error };
    this.sending = uuid(); this.step = 'saved';
    if (r.ok) this.host.event?.('workout_done', { name: r.data.name, records: r.data.records?.length ?? 0 });
  }
  private workout(effort: string) { void this.save({ template_id: this.d.chosen, exercises: this.d.exercises.map((e: any) => ({ exercise_id: e.exercise_id, sets: e.sets })), effort }); }
  private async undo(id: string) { const r = await this.call('DELETE', `/done/${id}`); if (r.ok || r.status === 202) { this.out = null; await this.load(this.d.chosen); } }

  // ── the plan of the gym's app ───────────────────────────────────────
  private async photo() {
    const [f] = await this.host.upload({ accept: 'image/*', maxSide: 1600 });
    if (!f) return;
    this.busy = 'photo';
    const r = await this.call('POST', '/plan-photo', f);
    this.busy = '';
    if (r.ok) { if (r.data.exercises.length) this.plan = r.data; else this.host.toast(tr('I found no exercise in it'), 'info'); }
  }
  private async keep() {
    this.busy = 'plan';
    const r = await this.call('POST', '/plan-photo/save', this.plan);
    this.busy = '';
    if (r.ok) { this.plan = null; this.host.toast(r.data.label, 'success'); this.pick(r.data.id); }
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private stepper(value: unknown, unit: string, less: () => void, more: () => void) {
    return html`<span class="stp"><button data-dense aria-label=${tr('Less')} @click=${less}><hxk-icon name="minus" size="18"></hxk-icon></button><span>${value}<small>${unit}</small></span><button data-dense aria-label=${tr('alt2::More')} @click=${more}><hxk-icon name="plus" size="18"></hxk-icon></button></span>`;
  }
  private row(e: any, i: number) {
    const s = e.sets[0] ?? {}, timed = !!s.duration_s && !s.reps, same = e.sets.every((x: any) => x.weight_kg === s.weight_kg && x.reps === s.reps);
    const reps = timed ? dur(s.duration_s) : same ? s.reps ?? '–' : e.sets.map((x: any) => x.reps ?? '–').join(', ');
    const top = Math.max(...e.sets.map((x: any) => x.weight_kg ?? 0), 0);
    if (this.step !== 'change') return html`<div class="ex"><span class="n">${e.name}</span><span class="v">${e.loaded && top ? html`<b>${kg(top)}</b> kg · ` : nothing}${same || timed ? html`${e.sets.length} × ${reps}` : reps}</span></div>`;
    return html`<div class="ex edit"><span class="n">${e.name}</span><span class="steps">
      ${e.loaded ? this.stepper(s.weight_kg === null || s.weight_kg === undefined ? '–' : kg(s.weight_kg), 'kg', () => this.weight(i, -e.increment), () => this.weight(i, e.increment)) : nothing}
      ${this.stepper(timed ? dur(s.duration_s) : s.reps ?? '–', timed ? tr('time') : tr('reps'), () => this.reps(i, -1), () => this.reps(i, 1))}
      ${this.stepper(e.sets.length, tr('n::sets'), () => this.sets(i, -1), () => this.sets(i, 1))}</span></div>`;
  }
  private days() {
    const y = localDay(new Date(Date.now() - 86400000)), other = this.date !== today() && this.date !== y;
    const day = (v: string) => { this.date = v; };
    return html`<div class="picks" role="group" aria-label=${tr('When')}><button class="pickb" aria-pressed=${this.date === today()} @click=${() => day(today())}>${tr('Today')}</button><button class="pickb" aria-pressed=${this.date === y} @click=${() => day(y)}>${tr('Yesterday')}</button>
      <label class="pickb oth" aria-pressed=${other}>${other ? dayLabel(this.date) : tr('Another day')}<input type="date" aria-label=${tr('Another day')} max=${today()} .value=${other ? this.date : ''} @click=${(e: any) => e.target.showPicker?.()} @change=${(e: any) => { if (e.target.value && e.target.value <= today()) day(e.target.value); }}></label></div>`;
  }
  private saved() {
    const o = this.out;
    return html`<div class="card sheet fine"><div class="rd"><hxk-icon name="check" size="32"></hxk-icon></div><b>${o.name}</b><p>${o.text || tr('Saved.')}</p>
        ${(o.records ?? []).map((r: any) => html`<div class="rec"><hxk-icon name="trophy" size="18"></hxk-icon>${r.name} ${kg(r.value)}</div>`)}${o.unknown?.length ? html`<p>${tr('I did not understand: {0}', o.unknown.join(', '))}</p>` : nothing}</div>
      <div class="big"><button class="tap" @click=${() => this.undo(o.id)}>${tr('Undo')}</button><button class="tap main" @click=${() => this.host.navigate('training')}>${tr('My week')}</button></div>`;
  }
  private activity() {
    return html`<p class="q">${tr('How long?')}</p><div class="picks">${(this.kind === 'stretch' ? [5, 10, 15, 20, 30] : [20, 30, 40, 50, 60, 90]).map(n => html`<button class="pickb" aria-pressed=${this.min === n} @click=${() => (this.min = n)}>${tr('{0} minutes', n)}</button>`)}</div>
      ${FAR.includes(this.kind) ? html`<div class="steps">${this.stepper(this.km ? kg(this.km) : '–', 'km', () => (this.km = Math.max(0, this.km - .5)), () => (this.km += .5))}${this.stepper(this.hr || '–', tr('average beats'), () => (this.hr = this.hr ? Math.max(40, this.hr - 5) : 0), () => (this.hr = this.hr ? Math.min(230, this.hr + 5) : 140))}</div>${this.km && this.min ? html`<p class="q">${tr('{0} per km', pace(this.min, this.km))}</p>` : nothing}` : nothing}
      <div class="big"><button class="tap main" ?disabled=${!!this.busy} @click=${() => this.save({ kind: this.kind, minutes: this.min, km: this.km || null, hr_avg: this.hr || null })}>${tr('f::Done')}</button></div>`;
  }
  private workoutCard() {
    const d = this.d;
    if (!d.chosen) return html`<div class="card sheet" style="padding:18px"><b style="font-size:17px">${tr('Which plan do you follow at the gym?')}</b><p class="muted" style="font-size:15px;margin:6px 0 14px">${tr('Take a screenshot of it in the app of your gym: I read it once and from then on it is here.')}</p>
      <div class="big"><button class="tap main" ?disabled=${!!this.busy} @click=${() => this.photo()}><hxk-icon name="camera" size="20"></hxk-icon>${this.busy === 'photo' ? tr('I am reading it…') : tr('Choose the picture')}</button><button class="tap" @click=${() => this.host.navigate('plans')}>${tr('I write it')}</button></div></div>`;
    return html`<div class="card sheet">${d.exercises.map((e: any, i: number) => this.row(e, i))}</div>
      ${this.step === 'effort' ? html`<p class="q">${tr('How was it?')}</p><div class="big eff">${EFFORT.map(([k, l, i]) => html`<button class="tap" ?disabled=${!!this.busy} @click=${() => this.workout(k)}><hxk-icon name=${i} size="26"></hxk-icon>${this.busy === k ? tr('One moment…') : l}</button>`)}</div>`
        : this.step === 'change' ? html`<div class="big"><button class="tap main" @click=${() => (this.step = 'effort')}>${tr('It is right like this')}</button></div>`
        : html`<div class="big"><button class="tap main" @click=${() => (this.step = 'effort')}>${tr('All the same')}</button><button class="tap" @click=${() => (this.step = 'change')}>${tr('I changed something')}</button></div>`}`;
  }
  private reading() {
    const p = this.plan, set = (i: number, k: string, v: any) => (this.plan = { ...p, exercises: p.exercises.map((e: any, n: number) => n === i ? { ...e, [k]: v, ...(k === 'name' ? { exercise_id: null } : {}) } : e) });
    return html`<hxk-dialog open heading=${tr('Is this your plan?')} @close=${() => (this.plan = null)}><div class="col pl">
        <input .value=${p.name} aria-label=${tr('Name')} @input=${(e: any) => (this.plan = { ...p, name: e.target.value })}>
        ${p.exercises.map((e: any, i: number) => html`<div class="row"><input .value=${e.name} aria-label=${tr('Exercise')} @change=${(x: any) => set(i, 'name', x.target.value)}><input class="s" inputmode="numeric" .value=${String(e.sets)} title=${tr('n::sets')} aria-label=${tr('n::sets')} @change=${(x: any) => set(i, 'sets', Number(x.target.value) || 3)}>×
          <input class="s" inputmode="numeric" .value=${String(e.reps)} title=${tr('reps')} aria-label=${tr('reps')} @change=${(x: any) => set(i, 'reps', Number(x.target.value) || 10)}>
          <hxk-button variant="ghost" icon="x" title=${tr('Take off')} @click=${() => (this.plan = { ...p, exercises: p.exercises.filter((_: any, n: number) => n !== i) })}></hxk-button></div>`)}</div>
      <div slot="footer"><hxk-button variant="primary" ?disabled=${!p.exercises.length || this.busy === 'plan'} @click=${() => this.keep()}>${tr('Yes, keep it')}</hxk-button></div></hxk-dialog>`;
  }
  render() {
    const d = this.d;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const over = this.step === 'saved';
    return html`<div class="page">
      <hxk-hero kicker=${tr('Training')} heading=${over ? tr('Well done!') : tr('How did it go?')} sub=${over ? '' : this.kind || !d.chosen ? '' : d.exercises.some((e: any) => e.seen) ? tr('These are the numbers of the last time.') : tr('These are the numbers of the plan.')}></hxk-hero>
      ${over ? this.saved() : html`
        ${this.written.length && this.date === today() ? html`<div class="card sheet">${this.written.map((x: any) => html`<div class="was"><hxk-icon name="check-circle" size="18"></hxk-icon><span>${tr('Already written today: {0}', x.name)}</span><hxk-button variant="ghost" @click=${() => this.undo(x.id)}>${tr('Undo')}</hxk-button></div>`)}</div>` : nothing}
        <div class="picks" role="group" aria-label=${tr('What did you do?')}>${d.workouts.map((w: any) => html`<button class="pickb" aria-pressed=${!this.kind && w.id === d.chosen} @click=${() => this.pick(w.id)}>${w.name}</button>`)}
          ${d.activities.map((a: any) => html`<button class="pickb" aria-pressed=${this.kind === a.id} @click=${() => this.act(a.id)}><hxk-icon name=${ICON[a.id] ?? 'pulse'} size="17"></hxk-icon>${a.name}</button>`)}</div>
        ${this.days()}${this.kind ? this.activity() : this.workoutCard()}
        ${!this.kind && d.chosen ? html`<div><hxk-button variant="ghost" icon="camera" ?disabled=${!!this.busy} @click=${() => this.photo()}>${this.busy === 'photo' ? tr('I am reading it…') : tr('Another plan, from a screenshot')}</hxk-button></div>` : nothing}`}
      <hxk-say about=${d.name || ''} placeholder=${tr('Bench 62.5, the rest the same, it was hard…')} .hints=${{ page: 'how did it go', date: this.date, ...(d.name ? { workout: d.name } : {}) }}></hxk-say>${this.plan ? this.reading() : nothing}</div>`;
  }
}
