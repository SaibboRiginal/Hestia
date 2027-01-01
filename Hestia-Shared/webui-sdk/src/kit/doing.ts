import { LitElement, css, html, nothing, type ReactiveController, type ReactiveControllerHost } from 'lit';
import { locale, tr } from '../i18n';
import { kitStyles, tokens } from '../styles';
import { hostOf } from './basics';

/** What the assistant does in the background (docs/work/2027-01-01-what-i-am-doing): its jobs as the modules serve them. */
export interface DoingJob {
  id: string; subject: string; name: string; icon: string; model: string; model_label: string;
  status: 'waiting' | 'running' | 'done' | 'failed'; calls: number; at: number; ended_at: number | null;
  said: string; detail: string; again?: { id: string; at: number };
}
interface Exchange {
  id: string; at: number; ms: number; model_label: string; status: DoingJob['status']; asked: string; thought: string;
  steps: Array<{ kind: 'tool' | 'failed'; text: string; more: string }>; answer: string; detail: string; kept: boolean;
}
type Level = 0 | 1 | 2;
const LEVEL = 'hestia.doing.level';
const savedLevel = (): Level => { try { const v = Number(localStorage.getItem(LEVEL) ?? 1); return v === 0 || v === 2 ? v : 1; } catch { return 1; } };

export const clockTime = (s: number) => new Date(s * 1000).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
/** How long a job has been going on, or took. */
export function lasted(j: { at: number; ended_at: number | null }): string {
  const s = Math.max(0, Math.round((j.ended_at ?? Date.now() / 1000) - j.at));
  return s < 60 ? `${Math.max(1, s)} s` : s < 3600 ? tr('{0} min', Math.round(s / 60)) : tr('{0} h {1} min', Math.floor(s / 3600), Math.round((s % 3600) / 60));
}

/** What runs now, read while the element is on screen: often while something runs, seldom otherwise. `ended` is called when
 *  a job has finished (the day must be read again). `base` = where the module serves it («/api/ui/doing»). */
export class DoingNow implements ReactiveController {
  running: DoingJob[] = [];
  open: Exchange[] | null = null;
  /** The job whose words are wanted too. */
  job = '';
  private rev = -1;
  private clock?: ReturnType<typeof setTimeout>;
  private live = false;
  private seen = () => { if (!document.hidden && this.live) void this.read(); };
  constructor(private el: ReactiveControllerHost & Element, private base: string, private ended: () => void) { el.addController(this); }
  hostConnected() { this.live = true; document.addEventListener('visibilitychange', this.seen); void this.read(); }
  hostDisconnected() { this.live = false; document.removeEventListener('visibilitychange', this.seen); clearTimeout(this.clock); }
  watch(job: string) { if (job !== this.job) { this.job = job; this.open = null; if (this.live) void this.read(); } }
  async read(): Promise<void> {
    clearTimeout(this.clock);
    const wanted = this.job;
    const r = await hostOf(this.el)?.api('GET', `${this.base}/now`, { query: wanted ? { job: wanted } : {}, optional: true });
    if (!this.live) return;
    clearTimeout(this.clock);                                  // two reads at once leave one clock
    if (r?.ok && r.data) {
      this.running = r.data.running ?? [];
      if (wanted === this.job) this.open = r.data.open ?? null;
      if (this.rev >= 0 && r.data.rev !== this.rev) this.ended();
      this.rev = r.data.rev;
      this.el.requestUpdate();
    }
    if (!document.hidden) this.clock = setTimeout(() => void this.read(), this.running.length ? 1500 : 8000);
  }
}

/** A model often answers a module with data: written as lines of words, not as code. Half an answer stays as it is. */
function readable(text: string): string {
  const body = text.trim().replace(/^```\w*\s*/, '').replace(/\s*```$/, '');
  if (!/^[[{]/.test(body)) return text;
  let data: unknown;
  try { data = JSON.parse(body); } catch { return text; }
  const lines: string[] = [];
  const walk = (v: unknown, name: string, depth: number) => {
    const pad = '  '.repeat(depth), label = name.replace(/_/g, ' ');
    if (v === null || v === '' || (Array.isArray(v) && !v.length)) return;
    if (Array.isArray(v) && v.every(x => typeof x !== 'object')) lines.push(`${pad}${label ? `${label}: ` : ''}${v.join(', ')}`);
    else if (typeof v === 'object') {
      if (label) lines.push(`${pad}${label}`);
      for (const [k, x] of Object.entries(v as object)) walk(x, Array.isArray(v) ? '' : k, depth + (label ? 1 : 0));
      if (!label && lines.length && lines[lines.length - 1]) lines.push('');
    } else lines.push(`${pad}${label ? `${label}: ` : ''}${v === true ? tr('alt::yes') : v === false ? tr('alt::no') : v}`);
  };
  walk(data, '', 0);
  return lines.join('\n').trim() || tr('Nothing to report.');
}
const short = (text: string, n = 260) => { const t = text.replace(/\s+/g, ' ').trim(); return t.length > n ? `${t.slice(0, n).replace(/\s\S*$/, '')}…` : t; };

/**
 * `<hxk-doing base="/api/ui/doing" job=${id} .live=${now.open}>`: the conversation of one background job, what was asked to the
 * model and what it answered, in three levels (simple, with the steps, everything; the last one chosen is remembered). While
 * the job runs the page gives its words with `live` (see `DoingNow`). `plain` leaves the name out, where the page has it.
 */
export class HxkDoing extends LitElement {
  static properties = { base: {}, job: {}, live: { attribute: false }, plain: { type: Boolean }, data: { state: true }, error: { state: true }, level: { state: true } };
  declare base: string; declare job: string; declare live: Exchange[] | null; declare plain: boolean;
  declare data: (DoingJob & { exchanges: Exchange[]; hidden: number; words_days: number }) | null; declare error: string; declare level: Level;
  constructor() { super(); this.base = ''; this.job = ''; this.live = null; this.plain = false; this.data = null; this.error = ''; this.level = savedLevel(); }

  static styles = [tokens, kitStyles, css`
    :host { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    h2 { font: 650 18px/1.3 var(--font-display, var(--font-sans)); letter-spacing: -.01em; overflow-wrap: anywhere; } .sub { margin: 3px 0 0; color: var(--text-3); font-size: 13.5px; }
    .seg { display: flex; align-self: flex-start; max-width: 100%; padding: 3px; border-radius: var(--radius-full); background: var(--surface-2); }
    .seg button { border: 0; background: none; font: inherit; font-size: 13.5px; color: var(--text-2); min-height: 32px; padding: 0 13px; border-radius: var(--radius-full); cursor: pointer; white-space: nowrap; }
    .seg [aria-pressed=true] { background: var(--surface); color: var(--text); font-weight: 600; box-shadow: var(--shadow-1); }
    .x { display: flex; flex-direction: column; gap: 10px; min-width: 0; } .x + .x { padding-top: 14px; border-top: 1px solid var(--border); }
    .q { align-self: flex-end; max-width: 88%; padding: 9px 14px; border-radius: 18px 18px 5px 18px; background: var(--surface-2); font-size: 14.5px; line-height: 1.45; }
    .q small, .by { display: block; color: var(--text-3); font-size: 12.5px; margin-bottom: 2px; }
    .t { white-space: pre-wrap; overflow-wrap: anywhere; } .long { max-height: 340px; overflow: auto; }
    .s { display: flex; gap: 9px; color: var(--text-2); font-size: 14px; line-height: 1.45; } .s hxk-icon { margin-top: 2px; color: var(--text-3); flex: none; } .s.bad hxk-icon { color: var(--warning); } .s > div { min-width: 0; overflow-wrap: anywhere; }
    .s code { display: block; font: 12.5px/1.45 var(--font-mono, ui-monospace, monospace); color: var(--text-3); overflow-wrap: anywhere; }
    .a { display: flex; gap: 10px; padding: 11px 14px; border-radius: 16px; background: var(--accent-soft); font-size: 14.5px; line-height: 1.5; } .a > hxk-icon { margin-top: 3px; color: var(--accent); flex: none; } .a > div { min-width: 0; flex: 1; }
    .a.bad { background: var(--danger-soft); } .a.bad > hxk-icon { color: var(--danger); }
    .cur::after { content: ''; display: inline-block; width: 7px; height: 15px; margin-left: 3px; border-radius: 2px; background: var(--accent); vertical-align: -2px; animation: blink 1s infinite; } @keyframes blink { 50% { opacity: .25; } }
    .note { margin: 0; color: var(--text-3); font-size: 13.5px; } .link { border: 0; background: none; padding: 0; font: inherit; color: var(--accent); cursor: pointer; }
    @media (prefers-reduced-motion: reduce) { .cur::after { animation: none; } }
    @media (pointer: coarse) { .link { min-height: 0 !important; } .seg button { min-height: 40px !important; } } @media (max-width: 480px) { .seg button { padding: 0 11px; } }`];

  protected willUpdate(changed: Map<string, unknown>) {
    if (changed.has('job') && this.job) { if (this.data?.id !== this.job) { this.data = null; this.error = ''; } void this.load(); }
    else if (changed.has('live') && changed.get('live') && !this.live) void this.load();      // it has just ended
  }

  private async load() {
    const job = this.job, r = await hostOf(this)?.api('GET', `${this.base}/${encodeURIComponent(job)}`, { optional: true });
    if (job !== this.job || !r) return;
    if (r.ok) { this.data = r.data; this.error = ''; } else if (!this.data) this.error = r.error || tr('Not available');
  }

  private pick(l: Level) { this.level = l; try { localStorage.setItem(LEVEL, String(l)); } catch { /* private mode */ } }

  private exchange(x: Exchange, many: boolean) {
    const l = this.level, on = x.status === 'running' || x.status === 'waiting', bad = x.status === 'failed';
    const ask = x.asked && l ? html`<div class="q"><small>${tr('What I asked')}</small><div class="t ${l === 2 ? 'long' : ''}" tabindex=${l === 2 ? 0 : nothing}>${l === 2 ? x.asked : short(x.asked)}</div></div>` : nothing;
    const steps = l ? x.steps.map(s => html`<div class="s ${s.kind === 'failed' ? 'bad' : ''}"><hxk-icon name=${s.kind === 'failed' ? 'alert' : 'zap'} size="15"></hxk-icon><div>${s.text}${l === 2 && s.more ? html`<code>${s.more}</code>` : nothing}</div></div>`) : nothing;
    const thought = l === 2 && x.thought ? html`<div class="s"><hxk-icon name="brain" size="15"></hxk-icon><div class="t long" tabindex="0">${x.thought}</div></div>` : nothing;
    const wait = x.status === 'waiting' ? tr('I am waiting for the model to be free') : !x.answer && x.thought ? tr('It is thinking') : tr('It is answering');
    const answer = on ? html`<div class="a"><hxk-icon name="sparkle" size="16"></hxk-icon><div><span class="by">${wait}</span><span class="t cur">${x.answer}</span></div></div>`
      : bad ? html`<div class="a bad"><hxk-icon name="alert" size="16"></hxk-icon><div class="t">${x.detail || tr('It did not work.')}</div></div>`
      : x.answer ? html`<div class="a"><hxk-icon name="check" size="16"></hxk-icon><div class="t ${l === 2 ? 'long' : ''}">${l === 2 ? x.answer : readable(x.answer)}</div></div>`
      : !x.kept || l ? nothing : x.steps.length ? html`<div class="s"><hxk-icon name="zap" size="15"></hxk-icon><div>${x.steps[x.steps.length - 1].text}</div></div>` : nothing;
    return html`<div class="x">${many ? html`<span class="by">${clockTime(x.at)}${x.model_label ? ` · ${x.model_label}` : ''}</span>` : nothing}${ask}${steps}${thought}${answer}</div>`;
  }

  render() {
    const d = this.data;
    if (this.error) return html`<hxk-state kind="error" text=${this.error} @retry=${() => this.load()}></hxk-state>`;
    if (!d) return html`<hxk-state kind="loading"></hxk-state>`;
    const live = new Map((this.live ?? []).map(x => [x.id, x]));
    const all = [...d.exchanges.map(x => live.get(x.id) ?? x), ...[...live.values()].filter(x => !d.exchanges.some(y => y.id === x.id))];
    const on = !!this.live, gone = all.length > 0 && all.every(x => !x.kept), last = all[all.length - 1];
    const model = (on && last?.model_label) || d.model_label;
    const sub = [model, on ? tr('started at {0}', clockTime(d.at)) : tr('at {0}', clockTime(d.at)), on ? '' : lasted(d)].filter(Boolean).join(' · ');
    return html`${this.plain ? html`<p class="sub" style="margin:0">${sub}</p>` : html`<div><h2>${d.name}</h2><p class="sub">${sub}</p></div>`}
      ${gone ? nothing : html`<div class="seg" role="group" aria-label=${tr('Level of detail')}>${[tr('Simple'), tr('With the steps'), tr('Everything')].map((t, i) => html`<button aria-pressed=${this.level === i} @click=${() => this.pick(i as Level)}>${t}</button>`)}</div>`}
      ${d.hidden ? html`<p class="note">${tr('The first {0} questions are not shown.', d.hidden)}</p>` : nothing}
      ${all.filter(x => !gone || x.status === 'failed').map(x => this.exchange(x, all.length > 1))}
      ${gone ? html`<p class="note">${tr('I keep the words for {0} days: of this job only the fact remains.', d.words_days)} <button class="link" @click=${() => hostOf(this)?.openSetting('oracle.background.words_days')}>${tr('Change the days')}</button></p>` : nothing}
      ${d.again ? html`<p class="note">${tr('At {0} I tried again and it went well.', clockTime(d.again.at))}</p>` : nothing}`;
  }
}
