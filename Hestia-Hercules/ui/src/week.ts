/**
 * <hercules-week> — «Training» (docs/work/2026-12-22-pages-redesign §3.10): the seven days on top, the workout of the chosen
 * day below with what can be done with it, how the loads go beside. «Start» opens the live page.
 */
import { HestiaElement, css, html, locale, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { API, uuid } from './data';
import { planFor, start, working } from './session';
import { LocalPage } from './templates';
import { amount, herculesStyles, kg, localDay, minutes, timeLabel, today } from './util';

const noon = (d: string) => new Date(d + 'T12:00:00');
const first = (s: string) => s.charAt(0).toLocaleUpperCase(locale()) + s.slice(1);
const weekday = (d: string) => noon(d).toLocaleDateString(locale(), { weekday: 'long' });

/** The heaviest set of each session, as a small line. */
function line(points: number[]) {
  const lo = Math.min(...points), hi = Math.max(...points), x = (i: number) => 4 + i * 112 / (points.length - 1), y = (v: number) => hi === lo ? 15 : 25 - (v - lo) / (hi - lo) * 20;
  return html`<svg viewBox="0 0 120 30" aria-hidden="true"><polyline points=${points.map((v, i) => `${x(i)},${y(v)}`).join(' ')}></polyline><circle cx=${x(points.length - 1)} cy=${y(points[points.length - 1])} r="3.4"></circle></svg>`;
}

export class HerculesWeek extends LocalPage {
  static properties = { ...HestiaElement.properties, w: { state: true }, day: { state: true }, moving: { state: true }, adapting: { state: true }, other: { state: true }, busy: { state: true } };
  declare w: any; declare day: string; declare moving: string; declare adapting: any; declare other: boolean; declare busy: string;
  static styles = [...HestiaElement.styles, talkStyles, herculesStyles, css`
    .card h2 { font-size: 18px; margin: 0 0 10px; }
    .days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 10px; margin-bottom: 18px; }
    .d { min-height: 116px; padding: 13px 14px; border-radius: var(--radius-xl); border: 1.5px solid transparent; background: var(--surface); color: var(--text); font: inherit; text-align: left; cursor: pointer; display: flex; flex-direction: column; justify-content: space-between; gap: 8px; }
    .d .t { display: flex; align-items: center; justify-content: space-between; gap: 6px; color: var(--text-2); font-size: 14px; } .d .n { font-weight: 600; font-size: 15px; line-height: 1.25; overflow-wrap: anywhere; } .d .n small { display: block; font-weight: 400; font-size: 13px; color: var(--text-2); }
    .d.rest { background: color-mix(in srgb, var(--surface) 55%, transparent); } .d.rest .n, .d.skipped .n { color: var(--text-3); font-weight: 500; }
    .d:hover { border-color: var(--border-strong); } .d[aria-pressed=true] { border-color: var(--accent); } .d.now .t { color: var(--text); font-weight: 600; } .d.to { border: 1.5px dashed var(--accent); }
    .dot { width: 24px; height: 24px; flex: none; border-radius: 50%; display: grid; place-items: center; background: var(--surface-3); color: transparent; } .done .dot { background: var(--success); color: #fff; } .now.planned .dot { background: var(--accent); color: var(--accent-contrast); } .rest .dot, .skipped .dot { opacity: .45; }
    .split { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 18px; align-items: start; } .r { display: grid; gap: 16px; }
    .x { display: flex; gap: 14px; padding: 9px 0; align-items: baseline; } .x > :first-child { flex: 1; min-width: 0; } .x .v { color: var(--text-2); text-align: right; } .x button.nm { border: 0; background: none; padding: 0; color: inherit; font: inherit; text-align: left; cursor: pointer; } .x button.nm:hover { color: var(--accent); }
    .up { font-size: 13px; color: var(--success); display: block; } .acts { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 14px; } .pick { background: var(--accent-soft); border-radius: var(--radius-lg); padding: 12px 15px; margin-top: 12px; display: flex; gap: 10px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
    .out { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; padding: 10px 0; } .out b { flex: 1; min-width: 120px; } .out + .x, .x + .out { border-top: 1px solid var(--border); }
    .ld { display: grid; grid-template-columns: minmax(0, 1fr) 120px 92px; gap: 12px; align-items: center; padding: 11px 0; border: 0; background: none; width: 100%; font: inherit; color: inherit; text-align: left; cursor: pointer; } .ld:hover span:first-child { color: var(--accent); } .ld .v { text-align: right; } .ld .v b { display: block; }
    svg { width: 120px; height: 30px; overflow: visible; } polyline { fill: none; stroke: var(--success); stroke-width: 2.2; stroke-linejoin: round; stroke-linecap: round; } circle { fill: var(--success); } .flat polyline { stroke: var(--text-3); } .flat circle { fill: var(--text-3); }
    .why { margin: -4px 0 10px; color: var(--text-2); } .tpl small.tired { color: var(--warning); }
    .tpl { display: flex; align-items: center; gap: 12px; width: 100%; padding: 11px 4px; border: 0; border-bottom: 1px solid var(--border); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; } .tpl:last-child { border: 0; } .tpl span:first-child { flex: 1; min-width: 0; } .tpl small { display: block; color: var(--text-3); }
    @media (max-width: 1000px) { .split { grid-template-columns: minmax(0, 1fr); } }
    @media (max-width: 700px) { .days { gap: 5px; margin-bottom: 14px; } .d { min-height: 74px; padding: 8px 2px; align-items: center; justify-content: flex-start; border-radius: 15px; } .d .t { flex-direction: column; font-size: 12.5px; gap: 7px; } .d .t .wd { text-align: center; } .d .t .wd span { display: block; line-height: 1.25; } .d .n { display: none; } .ld { grid-template-columns: minmax(0, 1fr) 84px 84px; } .ld svg { width: 84px; } }`];
  constructor() { super(); this.w = undefined; this.day = today(); this.moving = ''; this.adapting = null; this.other = false; this.busy = ''; }

  protected place = 'training';
  connectedCallback() { super.connectedCallback(); this.onHost('online', () => void this.loaded()); }
  protected async loaded() {
    const card = this.ctx?.query?.card, t = card && !this.L.activeSession() ? this.L.get('template', card) : null;
    if (t) { start(this.host, this.L, t); return; }                 // «Start now» of a plan or of the home widget
    this.w = (await this.L.cached(`${API}/week`)).data;
  }

  /** The days as the module sees them, plus what was finished on this device and has not left it yet. */
  private get days(): any[] {
    const mine = new Map<string, any[]>();
    for (const s of this.L.doneSessions()) { const d = localDay(s.started_at); mine.set(d, [...(mine.get(d) ?? []), s]); }
    return (this.w?.days || []).map((d: any) => {
      const done = mine.get(d.date);
      return done && d.status !== 'done' ? { ...d, status: 'done', name: done[done.length - 1].name, sessions: done } : d;
    });
  }

  /** No fixed plan: what the last days advise for today, until something is done (null = nothing to say). */
  private get advice(): any { return this.w?.advice?.choices?.length && !this.L.activeSession() && this.days.find(d => d.date === today())?.status !== 'done' ? this.w.advice : null; }

  // ── words ───────────────────────────────────────────────────────────
  private heading(now: any, act: any): string {
    if (act) return tr('{0} is in progress.', act.name);
    if (!now) return tr('Training');
    if (now.status === 'done') return tr('Today you did {0}.', now.name);
    const went = now.activities.find((a: any) => a.status === 'done');
    if (went) return tr('Today you did {0}.', went.name);
    if (this.advice && now.status === 'planned') return tr('If you train today: {0}.', now.name);
    if (now.status === 'planned') return now.minutes ? tr('Today {0}, {1}.', now.name, minutes(now.minutes)) : tr('Today {0}.', now.name);
    const out = now.activities.find((a: any) => a.status === 'planned');
    return out ? tr('Today {0}, at {1}.', out.name, timeLabel(out.at)) : now.status === 'skipped' ? tr('No workout today.') : tr('Today you rest.');
  }
  private under(days: any[], now: any): string {
    const done = days.filter(d => d.status === 'done').length, left = days.filter(d => d.status === 'planned' && !(this.advice && d.date === today())).length, g = this.w?.goal;
    const next = now?.status !== 'planned' && days.find(d => d.date > today() && d.status === 'planned');
    const score = !this.w?.fixed && g ? `${g.hint}.` : left && done ? tr('This week: {0} done, {1} to do.', done, left) : left ? tr('This week: {0} to do.', left) : done ? tr('This week: {0} done.', done) : '';
    return [next ? tr('Next: {0} {1}.', weekday(next.date), next.name) : '', score].filter(Boolean).join(' ');
  }

  // ── what can be done with a day ─────────────────────────────────────
  private async call(method: 'POST' | 'DELETE', path: string, body: any, said: string, undo?: () => Promise<any>) {
    this.busy = path;
    const r = await this.host.api(method, `${API}${path}`, method === 'DELETE' ? undefined : { body });
    this.busy = '';
    if (!r.ok) { this.host.toast(r.status === 0 ? tr('A connection is needed') : r.error || tr('alt::Failed'), 'warning'); return; }
    this.host.toast(said || r.data?.label || tr('Done'), 'success', undo ? { label: tr('Undo'), run: async () => { await undo(); await this.again(); } } : undefined);
    await this.again();
  }
  private async again() { await this.L.sync(); await this.loaded(); }
  private move(from: string, to: string) {
    this.moving = '';
    if (from === to) return;
    this.day = to;
    void this.call('POST', '/days/postpone', { from, to }, to === today() ? tr('Moved to today') : tr('Moved to {0}', weekday(to)), () => this.host.api('POST', `${API}/days/postpone`, { body: { from: to, to: from } }));
  }
  private async did(d: any) {
    const t = this.L.get('template', d.template_id);
    if (!t) return;
    if (this.host.online) { await this.call('POST', `/quick/${t.id}`, { date: d.date }, '', () => this.host.api('DELETE', `${API}/quick/${t.id}`, { query: { date: d.date } })); return; }
    const end = d.date === today() ? new Date() : noon(d.date), at = new Date(end.getTime() - 45 * 60000).toISOString(), sid = uuid(), plan = planFor(this.L, t);   // offline: the planned values
    this.L.put('session', sid, { name: t.name, status: 'done', started_at: at, ended_at: end.toISOString(), template_id: t.id, source: 'quick', exercises: plan, readiness: {} });
    plan.forEach((b: any) => (b.planned || []).forEach((p: any, i: number) => this.L.put('set', uuid(), { session_id: sid, session_exercise_id: b.id, exercise_id: b.exercise_id, session_at: at,
      position: i, type: p.type, weight_kg: p.weight_kg, reps: p.reps_target ?? p.reps_max, completed: true, completed_at: at })));
    this.host.toast(tr('{0} marked done', t.name), 'success', { label: tr('Undo'), run: () => { for (const s of this.L.setsOf(sid)) this.L.remove('set', s.id); this.L.remove('session', sid); } });
  }
  private actions(d: any) {
    const t = this.L.get('template', d.template_id), now = d.date === today(), act = this.L.activeSession();
    const move = html`<hxk-button @click=${() => (this.moving = this.moving ? '' : d.date)}>${tr('Move')}</hxk-button>`;
    if (act && now) return html`<hxk-button variant="primary" @click=${() => this.host.navigate('live')}>${tr('alt::Resume')}</hxk-button>`;
    if (d.status === 'planned' && now) return html`<hxk-button variant="primary" ?disabled=${!t?.items?.length} @click=${() => start(this.host, this.L, t)}>${tr('f::Start')}</hxk-button>
      <hxk-button @click=${() => (this.adapting = { time: 30 })}>${tr('I have little time')}</hxk-button><hxk-button @click=${() => (this.adapting = {})}>${tr("I'm not in shape")}</hxk-button>${this.advice ? nothing : move}
      <hxk-button variant="ghost" @click=${() => this.did(d)}>${tr('I already did it')}</hxk-button>
      ${this.advice ? nothing : html`<hxk-button variant="ghost" @click=${() => this.call('POST', '/days/skip', {}, tr('Skipped today'), () => this.host.api('DELETE', `${API}/days/skip`))}>${tr('Skip')}</hxk-button>`}`;
    if (d.status === 'planned') return html`${act ? nothing : html`<hxk-button @click=${() => this.move(d.date, today())}>${tr('Do it today')}</hxk-button>`}${move}`;
    if (d.status === 'skipped') return html`<hxk-button @click=${() => this.call('DELETE', `/days/skip?date=${d.date}`, null, tr('Back in the week'))}>${tr('Put it back')}</hxk-button>`;
    if (d.status === 'done') return d.sessions.map((s: any) => html`<hxk-button @click=${() => this.host.navigate('history/' + s.id)}>${d.sessions.length > 1 ? s.name : tr('See how it went')}</hxk-button>`);
    return nothing;
  }
  private exercises(d: any) {
    const exs = this.L.exercises();
    if (d.status === 'done') {
      const sets = d.sessions.flatMap((s: any) => this.L.setsOf(s.id)).filter((s: any) => s.type !== 'warmup' && s.completed !== false);
      return [...new Set(sets.map((s: any) => s.exercise_id))].map(id => {
        const mine = sets.filter((s: any) => s.exercise_id === id), top = mine.reduce((a: any, b: any) => (b.weight_kg || 0) > (a.weight_kg || 0) ? b : a), x = exs.get(id as string);
        return html`<div class="x"><button class="nm" @click=${() => this.host.navigate('exercises/' + id)}>${x?.name || '?'}</button><span class="v">${amount(mine.length, top, x?.kind)}</span></div>`;
      });
    }
    const t = this.L.get('template', d.template_id);
    return (t?.items || []).map((it: any) => {
      const x = exs.get(it.exercise_id), sug = this.L.suggestions[it.id], sets = working(sug?.sets ? sug : it);
      return html`<div class="x"><button class="nm" @click=${() => this.host.navigate('exercises/' + it.exercise_id)}>${x?.name || '?'}</button>
        <span class="v">${amount(sets.length, sets[0] || {}, x?.kind)}${sug?.action === 'increase' ? html`<span class="up">${tr('more than last time')}</span>` : nothing}</span></div>`;
    });
  }
  private outdoors(d: any) {
    return d.activities.map((a: any) => html`<div class="out"><hxk-icon name=${a.kind === 'run' ? 'run' : 'sun'} size="20"></hxk-icon>
      <b>${a.name}${a.at ? ` ${timeLabel(a.at)}` : ''}${a.km ? ` · ${kg(a.km)} km` : ''}${a.minutes ? ` · ${minutes(a.minutes)}` : ''}${a.pace ? ` · ${tr('{0} per km', a.pace)}` : ''}${a.hr_avg ? ` · ${tr('{0} beats', a.hr_avg)}` : ''}</b>
      ${a.status === 'planned' && d.date <= today() ? html`<hxk-button size="sm" @click=${() => this.call('POST', `/activities/${a.plan_id}/slots/${a.slot_id}/done`, {}, tr('Well done!'))}>${tr('alt::I did it')}</hxk-button>` : nothing}
      ${a.status === 'planned' ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.call('POST', `/activities/${a.plan_id}/slots/${a.slot_id}/moved`, {}, '')}>${tr('Move')}</hxk-button>` : a.status === 'done' ? html`<hxk-icon name="check" size="18" tone="success"></hxk-icon>` : nothing}</div>`);
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private box(day: any) {
    // Only advice, and he already went out: the day shows what he did.
    const ran = this.advice && day.date === today() && day.status === 'planned' && day.activities.some((a: any) => a.status === 'done');
    const d = ran ? { ...day, status: 'rest', name: '', activities: day.activities.filter((a: any) => a.status === 'done') } : day;
    const now = d.date === today(), to = this.moving && d.date !== this.moving && d.date >= today() && d.status !== 'done', out = d.activities[0];
    const name = d.name || out?.name || (d.status === 'skipped' ? tr('m::Skipped') : tr('Rest'));
    const quiet = d.status === 'rest' && !out;
    return html`<button class="d ${quiet ? 'rest' : d.status === 'rest' ? (out.status === 'done' ? 'done' : 'planned') : d.status} ${now ? 'now' : ''} ${to ? 'to' : ''}" aria-pressed=${this.day === d.date} title=${name}
        draggable=${d.status === 'planned' ? 'true' : 'false'} @dragstart=${() => { this.moving = d.date; }} @dragend=${() => { this.moving = ''; }}
        @dragover=${(e: DragEvent) => to && e.preventDefault()} @drop=${(e: DragEvent) => { e.preventDefault(); this.move(this.moving, d.date); }}
        @click=${() => { if (to) this.move(this.moving, d.date); else { this.day = d.date; this.moving = ''; } }}>
      <span class="t"><span class="wd"><span>${noon(d.date).toLocaleDateString(locale(), { weekday: 'short' })}</span> <span>${Number(d.date.slice(8))}</span></span><span class="dot"><hxk-icon name=${d.status === 'missed' ? 'minus' : now && d.status === 'planned' ? 'play' : 'check'} size="13"></hxk-icon></span></span>
      <span class="n">${name}${d.name && out ? html`<small>+ ${out.name}</small>` : nothing}</span></button>`;
  }
  private chosen(d: any) {
    const when = d.date === today() ? tr('Today') : first(weekday(d.date));
    const title = this.advice && d.date === today() && d.status === 'planned' ? tr('I would do {0}', d.name) : d.name ? `${when}: ${d.name}` : d.status === 'skipped' ? tr('{0}: skipped', when) : d.activities.length ? when : tr('{0}: rest', when);
    return html`<div class="card"><h2>${title}</h2>${d.date === today() && this.advice ? html`<p class="why">${this.advice.reason}</p>` : nothing}${this.outdoors(d)}${this.exercises(d)}
      ${!d.name && !d.activities.length ? html`<p class="muted" style="margin:0">${d.date < today() ? tr('Nothing written on this day.') : tr('Nothing planned: resting counts too.')}</p>` : nothing}
      <div class="acts">${this.actions(d)}${d.date === today() && !this.L.activeSession() && !this.advice ? html`<hxk-button variant="ghost" @click=${() => (this.other = true)}>${tr('Another workout')}</hxk-button>` : nothing}</div>
      ${this.moving === d.date ? html`<div class="pick"><span>${tr('Touch the day above where you want it.')}</span><hxk-button size="sm" variant="ghost" @click=${() => (this.moving = '')}>${tr('Leave it here')}</hxk-button></div>` : nothing}</div>`;
  }
  /** The workouts he can pick from today, the best first, each with its reason. One tap starts it. */
  private choices(d: any) {
    const a = this.advice;
    if (!a || d?.date !== today()) return nothing;
    const rest = a.choices.filter((c: any) => a.rest_day || c.id !== d.template_id);
    return html`<div class="card"><h2>${a.rest_day ? tr('If you feel like it anyway') : tr('Or you can do')}</h2>${rest.map((c: any) => html`<button class="tpl" @click=${() => start(this.host, this.L, this.L.get('template', c.id))}>
        <span>${c.name}<small class=${c.ok ? '' : 'tired'}>${c.why}</small></span><hxk-icon name="play"></hxk-icon></button>`)}
      <button class="tpl" @click=${() => start(this.host, this.L, null)}><span>${tr('Free workout')}<small>${tr('You add the exercises as you go')}</small></span><hxk-icon name="play"></hxk-icon></button></div>`;
  }
  private loads() {
    const rows = this.w?.loads || [], exs = this.L.exercises();
    if (!rows.length) return nothing;
    return html`<div class="card"><h2>${rows.some((r: any) => r.gain > 0) ? tr('You are getting stronger') : tr('Your loads')}</h2>${rows.map((r: any) => html`<button class="ld ${r.gain > 0 ? '' : 'flat'}" @click=${() => this.host.navigate('exercises/' + r.exercise_id)}>
      <span>${exs.get(r.exercise_id)?.name || r.name}</span>${line(r.points)}<span class="v"><b>${kg(r.value)} kg</b>${r.gain ? html`<span class="up" style=${r.gain < 0 ? 'color:var(--text-3)' : ''}>${r.gain > 0 ? '+' : ''}${tr('{0} since {1}', kg(r.gain), noon(r.since).toLocaleDateString(locale(), { day: 'numeric', month: 'short' }))}</span>` : html`<span class="muted small">${tr('steady')}</span>`}</span></button>`)}</div>`;
  }
  render() {
    const nr = this.notReady(); if (nr) return nr;
    if (!this.L || this.w === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (this.w === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.loaded()}></hxk-state></div>`;
    const L = this.L, act = L.activeSession(), days = this.days, now = days.find(d => d.date === today()), d = days.find(x => x.date === this.day) || now, tpls = L.templates();
    if (!tpls.length && !act && !days.some(x => x.status === 'done' || x.activities.length)) return html`<div class="page">
      <hxk-hero kicker=${tr('Training')} heading=${tr("Let's prepare your first plan.")} sub=${tr('Tell me how many days and how much time you have, or write it yourself.')}>
        <hxk-button variant="primary" @click=${() => this.host.navigate('plans')}>${tr('Create a plan')}</hxk-button><hxk-button @click=${() => start(this.host, L, null)}>${tr('Free workout')}</hxk-button></hxk-hero>
      <hxk-say placeholder=${tr('Three days a week, 45 minutes, at the gym…')} .hints=${{ page: 'training' }}></hxk-say></div>`;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Training')} heading=${this.heading(now, act)} sub=${this.under(days, now)}>${act ? html`<hxk-button variant="primary" @click=${() => this.host.navigate('live')}>${tr('alt::Resume')}</hxk-button>` : nothing}</hxk-hero>
      <div class="days">${days.map(x => this.box(x))}</div>
      <div class="split">${d ? this.chosen(d) : nothing}<div class="r">${this.choices(d)}${this.loads()}</div></div>
      <hxk-say placeholder=${tr('Move the run to Sunday…')} .hints=${{ page: 'training', day: this.day, template_id: d?.template_id || '' }}></hxk-say>
      ${this.adapting ? html`<hercules-adapt .host=${this.host} .template=${now?.template_id || ''} .preset=${this.adapting} @done=${(e: CustomEvent) => { this.adapting = null; if (e.detail) this.host.navigate('live'); }}></hercules-adapt>` : nothing}
      ${this.other ? html`<hxk-dialog open heading=${tr('Another workout')} @close=${() => (this.other = false)}>
        ${tpls.map(t => html`<button class="tpl" ?disabled=${!t.items?.length} @click=${() => start(this.host, L, t)}><span>${t.name}<small class="truncate">${(t.items || []).map((i: any) => L.exercises().get(i.exercise_id)?.name).filter(Boolean).join(', ')}</small></span><hxk-icon name="play"></hxk-icon></button>`)}
        <button class="tpl" @click=${() => start(this.host, L, null)}><span>${tr('Free workout')}<small>${tr('You add the exercises as you go')}</small></span><hxk-icon name="play"></hxk-icon></button></hxk-dialog>` : nothing}
    </div>`;
  }
}
