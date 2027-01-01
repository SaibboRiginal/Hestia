/**
 * <hercules-progress> — "Progress": workouts and volume per week/month, sets per muscle group, year heatmap,
 * recent records and goals. <hercules-body> — "Body": bodyweight trend and body measurements (offline logging).
 */
import { HestiaElement, html, css, nothing, locale, plural, talkStyles, tr } from '@hestia/webui-sdk';
import { API, nowIso, uuid } from './data';
import { LocalPage } from './templates';
import { GROUP_LABEL, LIMIT_LEVEL, MEASURES, MUSCLES, PAIN_AREAS, MEASURE_UNIT, dayLabel, herculesStyles, kg, minutes, num, parseNum } from './util';

function periodLabel(start: string, per: string): string {
  return per === 'month' ? new Date(start + 'T12:00:00').toLocaleDateString(locale(), { month: 'short' }) : dayLabel(start, false);
}

export class HerculesProgress extends LocalPage {
  protected place = 'progress';
  static properties = { ...HestiaElement.properties, per: { state: true }, stats: { state: true }, goals: { state: true }, fresh: { state: true } };
  declare per: 'week' | 'month'; declare stats: any; declare goals: any[] | null; declare fresh: boolean;
  static styles = [...HestiaElement.styles, talkStyles, herculesStyles, css`
    .heat { display: grid; grid-auto-flow: column; grid-template-rows: repeat(7, 11px); gap: 3px; overflow-x: auto; padding-bottom: 4px; }
    .heat i { width: 11px; height: 11px; border-radius: 2px; background: var(--surface-3); display: block; }
    .heat i.l1 { background: color-mix(in srgb, var(--accent) 45%, var(--surface-3)); }
    .heat i.l2 { background: var(--accent); }
    .bars { display: flex; flex-direction: column; gap: 6px; }
    .bar { display: grid; grid-template-columns: 80px 1fr 60px; gap: 8px; align-items: center; font-size: 13px; }
    .bar .t { height: 10px; border-radius: 5px; background: var(--surface-3); overflow: hidden; }
    .bar .t i { display: block; height: 100%; background: var(--accent); }
    .bar .t i.low { background: var(--warning); }
  `];
  constructor() { super(); this.per = 'week'; this.stats = undefined; this.goals = null; this.fresh = true; }

  protected async loaded() {
    const [s, g] = await Promise.all([this.L.cached(`${API}/stats`, { per: this.per, count: 12 }), this.L.cached(`${API}/goals`)]);
    this.stats = s.data; this.fresh = s.fresh; this.goals = g.data?.items ?? [];
  }
  updated() { const h = this.renderRoot.querySelector('.heat'); if (h) h.scrollLeft = h.scrollWidth; }   // newest weeks in view
  private words(cur: any, prev: any): string {
    const n = plural(cur.sessions ?? 0, 'workout', 'workouts');
    if (this.per === 'month') return cur.sessions ? tr('{0} this month.', n) : tr('No workout yet this month.');
    return cur.sessions ? cur.sessions > (prev.sessions || 0) ? tr('{0} this week, more than the one before.', n) : tr('{0} this week.', n) : tr('No workout yet this week.');
  }
  private setPer(p: 'week' | 'month') { this.per = p; this.stats = undefined; this.loaded(); }

  render() {
    const nr = this.notReady(); if (nr) return nr;
    const st = this.stats;
    if (st === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (st === null) return html`<div class="page"><hxk-state kind="offline" text=${tr("Progress is computed when you are online.")} @retry=${() => this.loaded()}></hxk-state></div>`;
    const periods = st.periods || [];
    const cur = periods[periods.length - 1] || {}, prev = periods[periods.length - 2] || {};
    const label = (p: any) => periodLabel(p.start, this.per);
    const delta = (a: number, b: number) => (b ? `${a >= b ? '+' : ''}${Math.round(((a - b) / b) * 100)}%` : '');
    const groups = cur.groups || {};
    const maxG = Math.max(10, ...Object.values(groups).map(Number));
    const target = this.per === 'week' ? 10 : 40;
    const heat = (st.heatmap || []) as any[];
    const hm = new Map(heat.map(h => [h.date, h.count]));
    const days: string[] = [];
    const end = new Date(); const start = new Date(end.getTime() - 52 * 7 * 86400000);
    start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
    for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) days.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`);
    const prs = (st.recent_prs || []) as any[];
    return html`<div class="page">
      <hxk-hero kicker=${tr('Progress')} heading=${this.words(cur, prev)} sub=${this.fresh ? cur.volume ? tr('You lifted {0} kg in all.', num(cur.volume)) : '' : tr('data from the last connection')}>
        <div class="tabs"><button class="tab" aria-pressed=${this.per === 'week'} @click=${() => this.setPer('week')}>${tr("Weeks")}</button>
          <button class="tab" aria-pressed=${this.per === 'month'} @click=${() => this.setPer('month')}>${tr("Months")}</button></div></hxk-hero>
      <hxk-stat .items=${[
        { label: this.per === 'week' ? tr('Workouts this week') : tr('Workouts this month'), value: cur.sessions ?? 0, delta: delta(cur.sessions || 0, prev.sessions || 0) },
        { label: tr('Volume'), value: num(cur.volume), unit: 'kg', delta: delta(cur.volume || 0, prev.volume || 0) },
        { label: tr('pl::Sets'), value: cur.sets ?? 0, delta: delta(cur.sets || 0, prev.sets || 0) },
        { label: tr('Time'), value: minutes(cur.duration_min) },
        { label: tr('Total'), value: st.totals?.sessions ?? 0, hint: st.totals?.since ? tr('since {0}', dayLabel(st.totals.since, false)) : '' },
      ]}></hxk-stat>

      <hx-board key="hercules/progress" arrange>
      ${this.goals?.length ? html`<div class="card col" data-block="goals" data-name=${tr("Goals")} data-cells="12 1"><h3>${tr("Goals")}</h3>${this.goals.map(g => html`<div class="between">
          <div><div>${g.progress.label}</div><div class="small muted">${g.progress.hint}${g.progress.streak ? html` · <hxk-icon name="flame" size=${12} tone="warning"></hxk-icon> ${g.progress.streak} ${tr("in a row")}` : ''}</div></div>
          ${g.progress.met ? html`<hxk-badge tone="success">${tr("Done")}</hxk-badge>` : g.progress.behind ? html`<hxk-badge tone="warning">${tr("Behind")}</hxk-badge>` : html`<hxk-badge>${tr("In progress")}</hxk-badge>`}</div>
          <hxk-chart type="bar" height="90" .labels=${(g.progress.history || []).map((h: any) => periodLabel(h.start, g.per))} .series=${[{ name: tr('pl::Done'), values: (g.progress.history || []).map((h: any) => h.done) }]}></hxk-chart>`)}</div>` : nothing}

        <div class="card col" data-block="workouts" data-name=${tr("Workouts")} data-cells="6 1"><h3>${tr("Workouts")}</h3>
          <hxk-chart type="bar" height="180" .labels=${periods.map(label)} .series=${[{ name: tr('Workouts'), values: periods.map((p: any) => p.sessions) }]}></hxk-chart></div>
        <div class="card col" data-block="volume" data-name=${tr("Volume")} data-cells="6 1"><h3>${tr("Volume")}</h3>
          <hxk-chart type="line" height="180" unit="kg" .labels=${periods.map(label)} .series=${[{ name: tr('Volume'), values: periods.map((p: any) => p.volume) }]}></hxk-chart></div>

      <div class="card col" data-block="groups" data-name=${tr("Sets per group ·")} data-cells="12 1"><div class="between"><h3>${tr("Sets per group ·")} ${this.per === 'week' ? tr('this week') : tr('this month')}</h3>
        <span class="small muted">${tr("working sets (secondary ½)")}</span></div>
        <div class="bars">${Object.entries(GROUP_LABEL).map(([g, l]) => {
          const v = Number(groups[g] || 0);
          return html`<div class="bar"><span>${l}</span><span class="t"><i class=${v < target / 2 ? 'low' : ''} style="width:${Math.min(100, (v / maxG) * 100)}%"></i></span><span class="tnum muted">${num(v, 1)}</span></div>`;
        })}</div></div>

      <div class="card col" data-block="year" data-name=${tr("Last year")} data-cells="6 1"><h3>${tr("Last year")}</h3>
        <div class="heat">${days.map(d => { const c = hm.get(d) || 0; return html`<i class=${c >= 2 ? 'l2' : c ? 'l1' : ''} title=${`${dayLabel(d, false)}${c ? ` · ${c}` : ''}`}></i>`; })}</div></div>

      <div class="card col" data-block="records" data-name=${tr("Recent records")} data-cells="6 1"><h3>${tr("Recent records")}</h3>
        ${prs.length ? html`<div class="list">${prs.map(p => html`<div class="li" @click=${() => p.exercise_id && this.host.navigate('exercises/' + p.exercise_id)}>
          <hxk-badge tone="success">PR</hxk-badge><div class="grow"><div class="truncate">${p.exercise}</div><div class="small muted">${p.label} · ${dayLabel(p.date || '', false)}</div></div>
          <div class="tnum">${kg(p.value)}${p.previous ? html`<div class="small muted">${tr("before")} ${kg(p.previous)}</div>` : nothing}</div></div>`)}</div>`
          : html`<div class="empty">${tr("No record in the last 30 days. Keep going and they'll come.")}</div>`}</div>
      </hx-board>
      <hxk-say placeholder=${tr("Am I improving on the bench…")} .hints=${{ page: 'training progress' }}></hxk-say>
    </div>`;
  }
}

export class HerculesBody extends LocalPage {
  protected place = 'body';
  static properties = { ...HestiaElement.properties, kind: { state: true }, value: { state: true }, range: { state: true }, limit: { state: true } };
  declare limit: any; declare kind: string; declare value: string; declare range: number;
  static styles = [...HestiaElement.styles, talkStyles, herculesStyles];
  constructor() { super(); this.kind = 'bodyweight'; this.value = ''; this.range = 90; this.limit = null; }

  private areaName(a: string) { return tr(PAIN_AREAS.find(x => x[0] === a)?.[1] || '') || MUSCLES[a] || GROUP_LABEL[a] || a; }
  private keepLimit() {
    const { id, ...x } = this.limit;
    this.L.put('limit', id || this.L.list('limit').find((y: any) => y.area === x.area)?.id || uuid(), { ...x, note: x.note || '', until: x.until || null, from: x.from || null });
    this.limit = null; this.host.toast(tr('Saved: I keep it in mind'), 'success');
  }
  /** What his body cannot do, or only with care: every suggestion minds it. */
  private limits() {
    const rows = this.L.list('limit'), d = this.limit, set = (k: string) => (e: any) => (this.limit = { ...this.limit, [k]: e.target.value });
    return html`<div class="card col"><div class="between"><h2>${tr('My limits')}</h2><hxk-button size="sm" icon="plus" @click=${() => (this.limit = { area: 'shoulder', level: 'careful', note: '' })}>${tr('Add')}</hxk-button></div>
      ${rows.map((x: any) => html`<div class="li" @click=${() => (this.limit = { ...x })}><hxk-icon name="alert" size="17" tone=${x.level === 'avoid' ? 'danger' : 'warning'}></hxk-icon><span class="grow"><b>${this.areaName(x.area)}</b><div class="small muted">${[LIMIT_LEVEL[x.level], x.note, x.until ? tr('until {0}', dayLabel(x.until, false)) : ''].filter(Boolean).join(' · ')}</div></span>
        <hxk-button size="sm" variant="ghost" icon="trash" title=${tr('Delete')} @click=${(e: Event) => { e.stopPropagation(); this.L.remove('limit', x.id); }}></hxk-button></div>`)}
      ${rows.length ? nothing : html`<p class="muted">${tr('Something that hurts, or that you must not do? Write it once: I keep it in mind in every workout.')}</p>`}
      ${d ? html`<hxk-dialog open heading=${tr('What must I keep in mind?')} @close=${() => (this.limit = null)}><div class="col">
        <select class="in" aria-label=${tr('Where')} @change=${set('area')}>${[...PAIN_AREAS.map(([k, l]) => [k, tr(l)]), ...Object.entries(MUSCLES).filter(([k]) => !PAIN_AREAS.some(p => p[0] === k))].map(([k, l]) => html`<option value=${k} ?selected=${d.area === k}>${l}</option>`)}</select>
        <div class="tabs">${Object.entries(LIMIT_LEVEL).map(([k, l]) => html`<button class="tab" aria-pressed=${d.level === k} @click=${() => (this.limit = { ...d, level: k })}>${l}</button>`)}</div>
        <input class="in" placeholder=${tr('In your words (e.g. no press behind the neck)')} .value=${d.note || ''} @input=${set('note')}>
        <label class="small row">${tr('Until (empty = always)')}<input class="in" type="date" .value=${d.until || ''} @change=${set('until')}></label></div>
        <hxk-button slot="footer" variant="primary" @click=${() => this.keepLimit()}>${tr('Save')}</hxk-button></hxk-dialog>` : nothing}</div>`;
  }

  private log() {
    const v = parseNum(this.value);
    if (v === null || v <= 0) { this.host.toast(tr('Invalid value'), 'warning'); return; }
    this.L.put('measurement', uuid(), { kind: this.kind, value: v, taken_at: nowIso(), unit: MEASURE_UNIT[this.kind] || 'cm', notes: '' });
    this.value = '';
    this.host.toast(`${MEASURES[this.kind]}: ${kg(v)} ${MEASURE_UNIT[this.kind] || 'cm'}`, 'success');
  }

  render() {
    const nr = this.notReady(); if (nr) return nr;
    const all = this.L.list('measurement').sort((a, b) => (a.taken_at || '').localeCompare(b.taken_at || ''));
    const since = new Date(Date.now() - this.range * 86400000).toISOString();
    const pts = all.filter(m => m.kind === this.kind && (this.range === 0 || m.taken_at >= since));
    const unit = MEASURE_UNIT[this.kind] || 'cm';
    const last = pts[pts.length - 1], first = pts[0];
    const avg7 = (() => {
      const w = all.filter(m => m.kind === this.kind && m.taken_at >= new Date(Date.now() - 7 * 86400000).toISOString());
      return w.length ? w.reduce((s, m) => s + m.value, 0) / w.length : null;
    })();
    const kinds = Object.keys(MEASURES).filter(k => k === 'bodyweight' || all.some(m => m.kind === k));
    return html`<div class="page">
      <hxk-hero kicker=${tr('Weight and measurements')} heading=${last ? `${MEASURES[this.kind]}: ${kg(last.value)} ${unit}.` : tr('Nothing measured yet.')} sub=${last && last.value !== first.value ? tr('{0} since {1}', `${last.value >= first.value ? '+' : ''}${kg(Math.round((last.value - first.value) * 10) / 10)} ${unit}`, new Date(first.taken_at).toLocaleDateString(locale(), { day: 'numeric', month: 'short' })) : last ? '' : tr('Write the first number below, or tell me.')}></hxk-hero>
      <div class="card col"><h2>${tr("f::Log")}</h2><div class="row wrap">
        <select class="in" .value=${this.kind} @change=${(e: any) => (this.kind = e.target.value)}>${Object.entries(MEASURES).map(([k, v]) => html`<option value=${k} ?selected=${this.kind === k}>${v}</option>`)}</select>
        <input class="in num" style="width:100px" inputmode="decimal" placeholder=${last ? kg(last.value) : unit} .value=${this.value}
          @input=${(e: any) => (this.value = e.target.value)} @keydown=${(e: KeyboardEvent) => e.key === 'Enter' && this.log()}>
        <span class="muted">${unit}</span>
        <hxk-button variant="primary" icon="plus" @click=${() => this.log()}>${tr("Save")}</hxk-button></div></div>
      <div class="tabs">${kinds.map(k => html`<button class="tab" aria-pressed=${this.kind === k} @click=${() => (this.kind = k)}>${MEASURES[k]}</button>`)}</div>
      ${last ? html`<hxk-stat .items=${[
          { label: tr('Last'), value: kg(last.value), unit, hint: dayLabel(last.taken_at) },
          ...(avg7 !== null ? [{ label: tr('7-day average'), value: kg(Math.round(avg7 * 10) / 10), unit }] : []),
          ...(first && first !== last ? [{ label: tr('alt::Change'), value: `${last.value - first.value >= 0 ? '+' : ''}${kg(Math.round((last.value - first.value) * 10) / 10)}`, unit, hint: tr('since {0}', dayLabel(first.taken_at, false)) }] : []),
        ]}></hxk-stat>` : nothing}
      <div class="card col"><div class="between"><h3>${MEASURES[this.kind]}</h3>
        <div class="tabs">${[[30, tr('1 month')], [90, tr('3 months')], [365, tr('1 year')], [0, tr('Everything')]].map(([d, l]) => html`<button class="tab" aria-pressed=${this.range === d} @click=${() => (this.range = d as number)}>${l}</button>`)}</div></div>
        ${pts.length > 1 ? html`<hxk-chart type="line" height="220" unit=${unit} .labels=${pts.map(m => dayLabel(m.taken_at, false))} .series=${[{ name: MEASURES[this.kind], values: pts.map(m => m.value) }]}></hxk-chart>`
          : html`<div class="empty">${tr("Log at least two values to see the trend.")}</div>`}</div>
      ${pts.length ? html`<div class="card list">${[...pts].reverse().slice(0, 30).map(m => html`<div class="li" style="cursor:default">
          <span class="grow">${dayLabel(m.taken_at)}</span><span class="tnum">${kg(m.value)} ${m.unit || unit}</span>
          <hxk-button size="sm" variant="ghost" icon="trash" @click=${() => this.L.remove('measurement', m.id)}></hxk-button></div>`)}</div>` : nothing}
      ${this.limits()}
      <hxk-say placeholder=${tr("Today I weigh 78 kilos…")} .hints=${{ page: 'weight and measurements' }}></hxk-say>
    </div>`;
  }
}
