/**
 * <oracle-doing> — «What I'm doing» (docs/work/2027-01-01-what-i-am-doing §3.4): what the assistant does by itself. On top the
 * day, one line per subject and one colour per model; below the jobs on the left and the conversation of the chosen one on
 * the right. On the phone the list, then the conversation full page (the back button of the phone returns to the list).
 * Reads GET /api/ui/doing?day= and, while it is on screen, /api/ui/doing/now; the words come from <hxk-doing>.
 */
import { DoingNow, HestiaElement, clockTime, css, html, lasted, locale, nothing, tr, type DoingJob } from '@hestia/webui-sdk';
import { API } from './util';

const COLORS = ['var(--cal-1)', 'var(--cal-2)', 'var(--cal-4)', 'var(--cal-3)', 'var(--cal-6)', 'var(--cal-8)'];
const WIDTH = 'hestia.oracle.doing-list', FIRST = 40;
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const near = (day: string, n: number) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() + n); return iso(d); };
const savedWidth = () => { try { return Number(localStorage.getItem(WIDTH)) || 330; } catch { return 330; } };
interface Bar { from: number; to: number; job: DoingJob; color: string; n: number }

export class OracleDoing extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true }, error: { state: true }, day: { state: true }, job: { state: true }, all: { state: true }, width: { state: true } };
  declare data: any; declare error: string; declare day: string; declare job: string; declare all: boolean; declare width: number;
  private now = new DoingNow(this, `${API}/doing`, () => { if (this.today) void this.load(); });

  static styles = [...HestiaElement.styles, css`
    .days { display: flex; align-items: center; gap: 2px; font-size: 14px; color: var(--text-2); } .days b { min-width: 74px; text-align: center; font-weight: 550; color: var(--text); }
    .chart { padding: 14px 18px 12px; } .key { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-bottom: 10px; font-size: 13.5px; color: var(--text-2); } .key span { display: inline-flex; align-items: center; gap: 7px; } .key i { width: 11px; height: 11px; border-radius: 4px; background: var(--c); }
    .lane { display: grid; grid-template-columns: var(--names) minmax(0, 1fr); gap: 10px; align-items: center; height: 31px; font-size: 13.5px; color: var(--text-2); } .lane > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .line { position: relative; height: 18px; border-radius: 6px; background: color-mix(in srgb, var(--text-3) 11%, transparent); }
    .line button { position: absolute; top: 0; bottom: 0; min-height: 0 !important; min-width: 6px; padding: 0; border: 0; border-radius: 5px; background: var(--c); opacity: .78; cursor: pointer; } .line button::after { content: ''; position: absolute; inset: -6px -4px; } .line button:hover { opacity: 1; }
    .line .on { opacity: 1; z-index: 1; box-shadow: 0 0 0 2px var(--surface), 0 0 0 4px var(--text); } .line .run { animation: breathe 1.6s infinite; } @keyframes breathe { 50% { opacity: .4; } }
    .axis { display: flex; justify-content: space-between; margin: 3px 0 0 calc(var(--names) + 10px); font-size: 12.5px; color: var(--text-3); font-variant-numeric: tabular-nums; }
    .chart { --names: 124px; } .j + .j { margin-top: 3px; }
    .two { display: grid; grid-template-columns: var(--list) 14px minmax(0, 1fr); align-items: start; }
    .list { position: sticky; top: 12px; max-height: calc(100dvh - 24px); overflow: auto; padding: 8px; } .talk { padding: 18px 20px; min-width: 0; }
    .grip { align-self: stretch; cursor: col-resize; border: 0; background: none; padding: 0; touch-action: none; position: relative; } .grip::after { content: ''; position: absolute; left: 5px; top: 0; bottom: 0; width: 3px; border-radius: 3px; } .grip:hover::after, .grip:focus-visible::after { background: var(--accent); } .grip:focus-visible { outline: none; }
    .cap { margin: 12px 10px 4px; font-size: 13px; color: var(--text-3); } .cap:first-child { margin-top: 6px; }
    .j { display: flex; gap: 10px; width: 100%; padding: 10px; border: 1px solid transparent; border-radius: var(--radius-lg); background: none; color: inherit; font: inherit; line-height: 1.35; text-align: left; cursor: pointer; } .j:hover { background: var(--surface-2); } .j[aria-current=true] { background: var(--surface-2); }
    .j:focus-visible { outline: 3px solid var(--focus-ring); } .j > hxk-icon { margin-top: 2px; color: var(--c); flex: none; } .j > div { flex: 1; min-width: 0; } .j b { display: block; font-weight: 600; font-size: 14.5px; overflow-wrap: anywhere; } .j small { display: block; font-size: 13px; color: var(--text-3); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .j small.bad { color: var(--danger); } .j time { font-size: 13px; color: var(--text-3); flex: none; }
    .j.now { background: var(--accent-soft); border-color: color-mix(in srgb, var(--accent) 35%, transparent); } .dot { width: 9px; height: 9px; margin-top: 6px; border-radius: 50%; background: var(--accent); flex: none; animation: breathe 1.6s infinite; }
    .back { align-self: flex-start; display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 10px 0 2px; border: 0; background: none; color: var(--text-2); font: inherit; cursor: pointer; }
    .more { width: 100%; margin-top: 4px; }
    @media (max-width: 860px) { .two { grid-template-columns: minmax(0, 1fr); } .grip { display: none; } .list { position: static; max-height: none; } .chart { --names: 98px; padding: 12px; } .talk { padding: 14px; } }
    @media (prefers-reduced-motion: reduce) { .dot, .line .run { animation: none; } }
  `];

  constructor() { super(); this.data = null; this.error = ''; this.day = ''; this.job = ''; this.all = false; this.width = savedWidth(); }

  connectedCallback() {
    super.connectedCallback();
    this.day = String(this.ctx?.query?.day || '');
    this.job = String(this.ctx?.query?.job || '');
    void this.load();
    for (const e of ['refresh', 'visible', 'online'] as const) this.onHost(e, () => void this.load());
  }

  private get today() { return !this.day || this.day === iso(new Date()); }
  /** On the phone the chosen job is in the address: the phone's own «back» closes it. */
  private get inside() { return String(this.ctx?.query?.job || ''); }

  protected willUpdate(changed: Map<string, unknown>) {
    if (changed.has('ctx') && this.inside) this.job = this.inside;
    const id = this.shown?.id ?? '';
    this.now.watch(this.ctx?.phone && !this.inside ? '' : id);
  }

  private async load() {
    const day = this.day;
    const r = await this.host.api('GET', `${API}/doing`, { query: day ? { day } : {} });
    if (day !== this.day) return;
    if (r.ok) { this.data = r.data; this.error = ''; } else if (!this.data) this.error = r.error || tr('Not available');
  }

  private go(day: string) { this.day = day === iso(new Date()) ? '' : day; this.job = ''; this.all = false; this.data = null; void this.load(); }

  /** The jobs of the day, those running now as they are in this moment. */
  private get jobs(): DoingJob[] {
    const jobs: DoingJob[] = this.data?.jobs ?? [];
    if (!this.today) return jobs;
    const live = new Map(this.now.running.map(j => [j.id, j]));
    const ended = (j: DoingJob) => j.ended_at === null && !live.has(j.id) ? { ...j, ended_at: Date.now() / 1000, status: 'done' as const } : j;
    return [...[...live.values()].filter(j => !jobs.some(x => x.id === j.id)), ...jobs.map(j => live.get(j.id) ?? ended(j))];
  }
  private get shown(): DoingJob | undefined {
    const jobs = this.jobs;
    return jobs.find(j => j.id === this.job) ?? (this.job ? ({ id: this.job } as DoingJob) : jobs.find(j => j.status === 'running') ?? jobs.find(j => j.ended_at === null) ?? jobs[0]);
  }

  private pick(id: string) {
    if (this.ctx?.phone) this.host.navigate('doing', { job: id, ...(this.day ? { day: this.day } : {}) });
    else this.job = id;
  }

  private grip(e: PointerEvent) {
    e.preventDefault();
    const el = e.currentTarget as HTMLElement, x = e.clientX, w = this.width;
    el.setPointerCapture(e.pointerId);
    const move = (v: PointerEvent) => this.resize(w + v.clientX - x);
    const up = () => { el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up); };
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', up);
  }
  private resize(w: number) { this.width = Math.min(560, Math.max(240, w)); try { localStorage.setItem(WIDTH, String(Math.round(this.width))); } catch { /* private mode */ } }

  /** Model → colour: the most used first, the same order all day. */
  private colors(jobs: DoingJob[]) {
    const n = new Map<string, { label: string; n: number }>();
    for (const j of jobs) if (j.model) n.set(j.model, { label: j.model_label, n: (n.get(j.model)?.n ?? 0) + j.calls });
    return new Map([...n].sort((a, b) => b[1].n - a[1].n).map(([m, v], i) => [m, { label: v.label, color: COLORS[Math.min(i, COLORS.length - 1)] }]));
  }

  private chart(jobs: DoingJob[], colors: Map<string, { label: string; color: string }>) {
    const hour = 3600, end = (j: DoingJob) => j.ended_at ?? Date.now() / 1000;
    let from = Math.floor(Math.min(...jobs.map(j => j.at)) / hour) * hour, to = Math.ceil(Math.max(...jobs.map(end)) / hour) * hour;
    if (to - from < 4 * hour) from = to - 4 * hour;
    const pc = (s: number) => (s - from) / (to - from) * 100, tint = (j: DoingJob) => j.status === 'failed' ? 'var(--danger)' : colors.get(j.model)?.color ?? 'var(--text-3)';
    const lanes = new Map<string, Bar[]>();
    for (const j of [...jobs].sort((a, b) => a.at - b.at)) {
      const bars = lanes.get(j.subject) ?? [], last = bars[bars.length - 1], b = { from: pc(j.at), to: pc(end(j)), job: j, color: tint(j), n: 1 };
      // jobs so near that they would be drawn one over the other are one mark, which opens the latest
      if (last && last.color === b.color && b.from - last.to < 0.5 && last.job.id !== this.shown?.id && j.id !== this.shown?.id) Object.assign(last, { to: Math.max(last.to, b.to), job: j, n: last.n + 1 });
      else bars.push(b);
      lanes.set(j.subject, bars);
    }
    const ticks = this.ctx?.phone ? 3 : 5, label = (s: number) => clockTime(s);
    return html`<section class="card chart" aria-label=${tr('The day, one line per subject')}>
      <div class="key">${[...colors.values()].map(c => html`<span><i style="--c:${c.color}"></i>${c.label}</span>`)}${jobs.some(j => j.status === 'failed') ? html`<span><i style="--c:var(--danger)"></i>${tr('alt::Failed')}</span>` : nothing}</div>
      ${[...lanes].map(([name, bars]) => html`<div class="lane"><span title=${name}>${name}</span><div class="line">${bars.map(b => html`<button tabindex="-1" class="${!this.ctx?.phone && b.job.id === this.shown?.id ? 'on' : ''} ${b.job.ended_at === null ? 'run' : ''}"
        style="--c:${b.color};left:min(${b.from}%, calc(100% - 6px));width:${Math.max(0, b.to - b.from)}%" title=${`${clockTime(b.job.at)} · ${b.job.name}${b.n > 1 ? ` (${b.n})` : ''} · ${b.job.model_label || tr('no model')}`} aria-label=${b.job.name} @click=${() => this.pick(b.job.id)}></button>`)}</div></div>`)}
      <div class="axis" aria-hidden="true">${Array.from({ length: ticks }, (_, i) => html`<span>${label(from + (to - from) * i / (ticks - 1))}</span>`)}</div></section>`;
  }

  private row(j: DoingJob, color: string) {
    const on = j.ended_at === null;
    const line = j.status === 'failed' ? tr('alt::Failed') : j.status === 'waiting' ? tr('waiting for the model') : on ? tr('for {0}', lasted(j)) : j.calls > 1 ? tr('{0} questions, {1}', j.calls, lasted(j)) : lasted(j);
    return html`<button class="j ${on ? 'now' : ''}" style="--c:${j.status === 'failed' ? 'var(--danger)' : color}" aria-current=${!(this.ctx?.phone) && j.id === this.shown?.id} @click=${() => this.pick(j.id)}>
      <hxk-icon name=${j.icon} size="17"></hxk-icon><div><b>${j.name}</b><small>${[j.subject === j.name ? '' : j.subject, j.model_label].filter(Boolean).join(' · ')}</small><small class=${j.status === 'failed' ? 'bad' : ''}>${line}</small></div>
      ${on ? html`<i class="dot"></i>` : html`<time>${clockTime(j.at)}</time>`}</button>`;
  }

  private talk() {
    const j = this.shown;
    return j ? html`<section class="card talk"><hxk-doing base=${`${API}/doing`} job=${j.id} .live=${this.now.job === j.id ? this.now.open : null}></hxk-doing></section>` : nothing;
  }

  render() {
    if (this.ctx?.phone && this.inside) return html`<div class="page"><button class="back" @click=${() => history.length > 1 ? history.back() : this.host.navigate('doing')}><hxk-icon name="chevron-left" size="18"></hxk-icon>${tr("What I'm doing")}</button>${this.talk()}</div>`;
    const jobs = this.jobs, colors = this.colors(jobs), on = jobs.filter(j => j.ended_at === null).sort((x, y) => Number(y.status === 'running') - Number(x.status === 'running')), rest = jobs.filter(j => j.ended_at !== null);
    const day = this.day || iso(new Date()), name = this.today ? tr('Today') : day === near(iso(new Date()), -1) ? tr('Yesterday') : new Date(`${day}T12:00:00`).toLocaleDateString(locale(), { day: 'numeric', month: 'long' });
    const color = (j: DoingJob) => colors.get(j.model)?.color ?? 'var(--text-3)';
    const sub = !this.data ? '' : on.length ? tr('Now: {0}', on.map(j => j.name).join(', ')) : this.today ? tr('Nothing right now. These are the jobs I did by myself.') : tr('The jobs I did by myself.');
    return html`<div class="page"><hxk-page-head heading=${tr("What I'm doing")} sub=${sub} ask=${tr("What I'm doing")}>
        <div class="days"><hxk-button variant="ghost" icon="chevron-left" title=${tr('The day before')} @click=${() => this.go(near(day, -1))}></hxk-button><b>${name}</b>
          <hxk-button variant="ghost" icon="chevron-right" title=${tr('The day after')} ?disabled=${this.today} @click=${() => this.go(near(day, 1))}></hxk-button></div></hxk-page-head>
      ${this.error ? html`<hxk-state kind="offline" text=${this.error} @retry=${() => this.load()}></hxk-state>` : !this.data ? html`<hxk-state kind="loading"></hxk-state>` : html`
        ${this.data.missing ? html`<p class="muted" style="margin:0">${tr('The archive does not answer: you see only the latest jobs.')}</p>` : nothing}
        ${!jobs.length ? html`<hxk-empty icon="pulse" heading=${this.today ? tr('Nothing yet today') : tr('Nothing on this day')}>${tr('The jobs I do by myself appear here, with the model I used and what we said to each other.')}</hxk-empty>` : html`
        ${this.chart(jobs, colors)}
        <div class="two" style="--list:${this.width}px"><section class="card list">
            ${on.length ? html`<p class="cap">${tr('Now')}</p>${on.map(j => this.row(j, color(j)))}` : nothing}
            ${rest.length ? html`<p class="cap">${name}</p>${(this.all ? rest : rest.slice(0, FIRST)).map(j => this.row(j, color(j)))}` : nothing}
            ${!this.all && rest.length > FIRST ? html`<hxk-button class="more" variant="ghost" @click=${() => (this.all = true)}>${tr('Show the other {0}', rest.length - FIRST)}</hxk-button>` : nothing}</section>
          <button class="grip" role="separator" aria-orientation="vertical" aria-label=${tr('Width of the list')} aria-valuenow=${Math.round(this.width)} @pointerdown=${this.grip} @dblclick=${() => this.resize(330)}
            @keydown=${(e: KeyboardEvent) => { const d = e.key === 'ArrowLeft' ? -20 : e.key === 'ArrowRight' ? 20 : 0; if (d) { e.preventDefault(); this.resize(this.width + d); } }}></button>
          ${this.ctx?.phone ? nothing : this.talk()}</div>`}`}</div>`;
  }
}
