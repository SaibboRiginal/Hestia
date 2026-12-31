/**
 * <oracle-models> — page «Models» (dossier 2026-12-24-clear-model-choice part 2): one row per job with its ordered
 * list of models from any service or computer; each model and each service is configured from here. Every change is
 * saved at once (GET/PUT /api/ui/models/choice…, …/services…): the answer is the page as it is after the change.
 *
 * In the guided setup (`ctx.params.place` = setup) the same page without head and box in words, the services first:
 * there the lists nobody touched fill themselves with the models of what gets connected (POST /api/ui/models/start).
 */
import { HestiaElement, canRetry, downloadLine, html, css, nothing, locale, repeat, talkStyles, toneColor, tr } from '@hestia/webui-sdk';
import type { DownloadState } from '@hestia/webui-sdk';
import { API } from './util';

type Step = { provider: string; model: string; thinking: string; model_label: string; provider_label: string; available: boolean; detail: string; exhausted_until: string;
  own_limit?: boolean; busy?: string };
type Use = { id: string; label: string; help: string };
type Row = { id: string; label: string; help: string; icon: string; own: boolean; job: boolean; use: 'chat' | 'embedding'; uses: Use[]; steps: Step[] };
type Service = { name: string; label: string; type: string; local: boolean; saved: boolean; ready: boolean; key_set: boolean; key_hint?: string; needs: string;
  detail: string; url: string; key_link: string; lists: boolean; free: boolean; paused: { kind?: 'busy' | 'limit' | 'quota'; who?: string; back?: string } };
type Limit = { id: string; unit: 'percent' | 'requests' | 'dollars'; label: string; used: number | null; max: number | null; limit: number | null; resets_at: string };
/** How far a service may be used, and what to do when another program holds the graphics card (service_rules.py). */
type Rules = { kind?: 'subscription' | 'free' | 'paid' | 'local'; windows: Limit[]; note: string; balance: string; busy?: string; card_known?: boolean; taken_by?: string };
type Pull = DownloadState & { id: string };
const moving = (p: Pull) => p.state === 'running' || p.state === 'queued';
type Model = { value: string; label: string; note?: string };
type Found = { name: string; label: string; url: string; host: string; type: string; configured: boolean; locked: boolean; models: number };
/** What the window shows: a service's own settings, or the ways to connect a new one. */
type Window = { kind: 'service'; name: string } | { kind: 'connect' } | null;

const TONES: Record<string, string> = { chat: 'accent', strong: 'info', code: 'neutral', vision: 'success', fast: 'warning', embedding: 'info' };
const FEW = 6;

/** «at 14:05» today, «on 19/11 at 09:00» another day. */
function when(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const time = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? tr('at {0}', time)
    : tr('on {0} at {1}', d.toLocaleDateString(locale(), { day: '2-digit', month: '2-digit' }), time);
}

export class OracleModels extends HestiaElement {
  static properties = { ...HestiaElement.properties, rows: { state: true }, pulls: { state: true }, services: { state: true },
    error: { state: true }, open: { state: true }, source: { state: true }, find: { state: true }, all: { state: true },
    tune: { state: true }, models: { state: true }, updating: { state: true }, library: { state: true }, win: { state: true },
    form: { state: true }, busy: { state: true }, said: { state: true }, found: { state: true }, uses: { state: true }, rules: { state: true } };
  declare rows: Row[] | null; declare services: Service[]; declare error: string;
  /** The open job, the service its candidates are taken from ('' = all), the words typed, every candidate shown. */
  declare open: string; declare source: string; declare find: string; declare all: boolean;
  /** The step whose settings are open («provider|model»), the search of new local models open, the uses listed. */
  declare tune: string; declare library: boolean; declare uses: boolean;
  declare models: Record<string, Model[]>; declare updating: string;
  declare win: Window; declare form: { key: string; label: string; url: string; host: string };
  declare busy: string; declare said: { ok: boolean; text: string } | null; declare found: Found[] | null; declare pulls: Pull[];
  declare rules: Rules | null;
  private programs: { name: string; label: string; site: string }[] = [];

  static styles = [...HestiaElement.styles, talkStyles, css`
    .box { container-type: inline-size; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl, 24px); padding: 6px 22px; }
    .job { padding: 16px 0; border-top: 1px solid var(--border); }
    .job:first-child { border-top: 0; }
    .top { display: grid; grid-template-columns: 44px minmax(0, 1fr) minmax(0, 1.25fr); gap: 14px; align-items: start; }
    .ic { width: 44px; height: 44px; border-radius: 13px; display: grid; place-items: center; }
    .t { min-width: 0; }
    .sub { margin: 2px 0 0; font-size: 13.5px; color: var(--text-3); }
    .who { min-width: 0; display: flex; flex-direction: column; } .who .none { font-weight: 600; } .who .off { font-size: 13px; color: var(--warning); }
    .plus { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; min-height: 34px; align-self: flex-start; } .plus.last { margin: 6px 0; }
    .t b { display: block; font-size: 16px; font-weight: 600; overflow-wrap: anywhere; }
    .t span { display: block; font-size: 13.5px; color: var(--text-3); overflow-wrap: anywhere; }
    .t .off { color: var(--warning); }
    .in { margin: 14px 0 0 58px; padding: 14px; border-radius: 18px; background: var(--surface-2); display: flex; flex-direction: column; gap: 8px; }
    .m .why .link { padding: 0; font-size: inherit; }
    .step { padding: 1px 0; }
    .cand { background: var(--surface); border: 1px solid var(--border); border-radius: 13px; padding: 8px 8px 8px 14px; }
    .line { display: flex; align-items: center; gap: 10px; }
    .n { width: 24px; height: 24px; flex: none; border-radius: 50%; display: grid; place-items: center; font-size: 12.5px; font-weight: 700;
      background: var(--accent-soft); color: var(--accent); }
    .m { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .m b { font-weight: 600; font-size: 14.5px; } .m small { color: var(--text-3); font-size: 12.5px; margin-left: 6px; }
    .m .why { display: block; margin: 2px 0 0; font-size: 12.5px; color: var(--warning); }
    .acts { display: flex; flex: none; }
    .i { width: 34px; height: 34px; display: grid; place-items: center; border: 0; background: none; border-radius: 9px; color: var(--text-2); cursor: pointer; }
    .i:hover:not(:disabled) { background: var(--surface-2); color: var(--text); } .i:disabled { opacity: .3; cursor: default; }
    .i[aria-expanded=true] { color: var(--accent); background: var(--accent-soft); }
    .tune { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; margin: 8px 6px 6px 34px; padding-top: 10px; border-top: 1px solid var(--border); }
    .seg { display: inline-flex; border: 1px solid var(--border-strong); border-radius: 999px; overflow: hidden; }
    .seg button { font: inherit; font-size: 13px; border: 0; background: none; color: var(--text-2); padding: 6px 13px; cursor: pointer; }
    .seg button[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
    .chip { font: inherit; font-size: 13.5px; padding: 7px 14px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); color: var(--text); cursor: pointer; }
    .chip[aria-pressed=true] { border-color: var(--accent); color: var(--accent); font-weight: 600; }
    .chip.new { border-style: dashed; border-color: var(--border-strong); }
    .cands { display: grid; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); }
    .cand .m small { display: block; margin: 1px 0 0; }
    .find { width: 100%; border-radius: 13px; background: var(--surface); }
    .link { font: inherit; font-size: 13.5px; background: none; border: 0; padding: 4px 0; color: var(--accent); cursor: pointer; text-align: left; }
    .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; align-items: center; }
    .useline { display: flex; align-items: center; gap: 10px; padding: 7px 4px; border-top: 1px solid var(--border); font-size: 13.5px; }
    .useline:first-child { border-top: 0; }
    h2 { font-size: 17px; font-weight: 600; margin: 12px 0 0; }
    .svc { display: grid; grid-template-columns: 38px minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 11px 0; border-top: 1px solid var(--border); }
    .svc:first-child { border-top: 0; } .svc .ic { width: 38px; height: 38px; border-radius: 11px; } .svc .t b { font-size: 14.5px; }
    .pill { font-size: 13px; padding: 4px 11px; border-radius: 999px; background: var(--surface-2); color: var(--text-2); white-space: nowrap; }
    .pill.on { background: var(--success-soft); color: var(--success); } .pill.busy { background: var(--warning-soft); color: var(--warning); }
    .svc .acts { align-items: center; gap: 4px; }
    .rules { display: flex; flex-direction: column; gap: 14px; border-top: 1px solid var(--border); padding-top: 14px; }
    .lim { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; align-items: center; } .lim b, .rules > b { font-size: 14.5px; font-weight: 600; }
    .lim label { display: inline-flex; align-items: center; gap: 6px; font-size: 13.5px; color: var(--text-2); }
    .lim input { font: inherit; width: 84px; box-sizing: border-box; appearance: textfield; padding: 6px 10px; border-radius: 10px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); text-align: right; }
    .lim input::-webkit-inner-spin-button { appearance: none; margin: 0; }
    .lim input:focus-visible { outline: 3px solid var(--focus-ring); }
    .bar { grid-column: 1 / -1; position: relative; height: 7px; border-radius: 99px; background: var(--surface-3, var(--surface-2)); }
    .bar i { display: block; height: 100%; border-radius: 99px; background: var(--accent); }
    .bar u { position: absolute; top: -3px; width: 2px; height: 13px; background: var(--text); }
    .lim span { grid-column: 1 / -1; font-size: 13px; color: var(--text-3); }
    .opt { display: flex; align-items: center; gap: 10px; font-size: 14.5px; min-height: 32px; cursor: pointer; } .opt input { width: 18px; height: 18px; accent-color: var(--accent); margin: 0; }
    .form { display: flex; flex-direction: column; gap: 14px; }
    .say { font-size: 13.5px; } .say.ko { color: var(--danger); } .say.ok { color: var(--success); }
    .pick { box-sizing: border-box; text-decoration: none; display: flex; align-items: center; gap: 12px; width: 100%; font: inherit; color: var(--text); text-align: left; cursor: pointer; padding: 11px 12px;
      background: var(--surface); border: 1px solid var(--border); border-radius: 13px; }
    .pick:hover { border-color: var(--border-strong); background: var(--surface-2); }
    .pick .m small { display: block; margin: 1px 0 0; }
    .form h3 { font-size: 14px; font-weight: 600; color: var(--text-2); margin-top: 4px; }
    button:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 1px; }
    @media (pointer: coarse) { .i { width: 40px; } }
    @media (max-width: 720px) { .box { padding: 2px 14px; } }
    @container (max-width: 640px) {
      .top { grid-template-columns: 44px minmax(0, 1fr); gap: 8px 12px; }
      .top .who { grid-column: 1 / -1; }
      .in { margin-left: 0; padding: 10px; }
      .step .m small { display: block; margin: 0; }
      .tune { margin-left: 4px; }
    }
  `];

  constructor() {
    super(); this.rows = null; this.services = []; this.error = ''; this.open = ''; this.source = ''; this.find = '';
    this.all = false; this.tune = ''; this.models = {}; this.updating = ''; this.library = false; this.win = null;
    this.form = { key: '', label: '', url: '', host: '' }; this.busy = ''; this.said = null; this.found = null; this.pulls = []; this.uses = false; this.rules = null;      // empties: the page opens
  }

  connectedCallback() {
    super.connectedCallback();
    void this.load(); void this.follow();
    this.onHost('refresh', () => { if (!this.pending) void this.load(); });
  }

  // ── reading and saving ─────────────────────────────────────────────────
  private take(data: any) { this.rows = data.rows || []; this.services = data.services || []; }

  private get setup() { return (this.ctx as any)?.params?.place === 'setup'; }

  private async load() {
    const r = this.setup ? await this.host.api('POST', `${API}/models/start`) : await this.host.api('GET', `${API}/models/choice`);
    if (!r.ok) { this.error = r.error || tr('Not available right now'); return; }
    this.error = '';
    if (!this.pending) this.take(r.data);
  }

  /** Changes go one at a time, in the order they were made: only the last answer redraws the page. */
  private pending = 0;
  private queue: Promise<unknown> = Promise.resolve();
  private send(method: 'PUT' | 'POST' | 'DELETE', path: string, body?: any): Promise<boolean> {
    this.pending++;
    const job = this.queue.then(async () => {
      const r = await this.host.api(method, `${API}/models/${path}`, body ? { body } : undefined);
      this.pending--;
      if (!r.ok) { this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger'); await this.load(); return false; }
      if (!this.pending) this.take(r.data);
      return true;
    });
    this.queue = job;
    return job;
  }

  private setSteps(row: Row, steps: Step[]) {
    this.rows = this.rows!.map(r => r.id === row.id ? { ...r, steps } : r);
    void this.send('PUT', `choice/${encodeURIComponent(row.id)}`,
      { steps: steps.map(s => ({ provider: s.provider, model: s.model, thinking: s.thinking })) });
  }

  private async loadModels(provider: string, use: string) {
    const key = `${provider}|${use}`;
    if (this.models[key] || this.asking.has(key)) return;
    this.asking.add(key);
    const r = await this.host.api('GET', `${API}/models/list`, { query: { provider, use } });
    this.asking.delete(key);
    this.models = { ...this.models, [key]: r.ok ? r.data.options || [] : [] };
    if (r.ok && r.data.updating) this.readAgain(provider);
  }
  private asking = new Set<string>();
  private waiting = new Set<string>();

  private forget(provider: string) {
    this.models = Object.fromEntries(Object.entries(this.models).filter(([k]) => !k.startsWith(`${provider}|`)));
    if (this.row) this.need(this.row);
  }

  /** A newer list is on its way (a download in the background): read it again when it is here, at most 5 minutes. */
  private readAgain(provider: string, left = 15) {
    if (this.waiting.has(provider)) return;
    this.waiting.add(provider);
    window.setTimeout(async () => {
      if (!this.isConnected) { this.waiting.delete(provider); return; }
      const r = await this.host.api('GET', `${API}/models/list`, { query: { provider, use: 'chat' } });
      this.waiting.delete(provider);
      if (r.ok) this.models = { ...this.models, [`${provider}|chat`]: r.data.options || [] };
      if (r.ok && r.data.updating && left > 1) this.readAgain(provider, left - 1);
      else if (this.updating === provider) { this.updating = ''; this.host.toast(tr('List of models updated'), 'success'); }
    }, 20000);
  }

  private async updateList(provider: string) {
    this.updating = provider;
    const r = await this.host.api('POST', `${API}/models/list/refresh`, { query: { provider } });
    if (r.ok && r.data.updating) { this.readAgain(provider); return; }
    this.updating = '';
    if (!r.ok) { this.host.toast(tr('The list was not updated. {0}', r.error || ''), 'warning'); return; }
    this.forget(provider);
    this.host.toast(tr('List of models updated'), 'success');
  }

  // ── the jobs ───────────────────────────────────────────────────────────
  private get row() { return this.rows?.find(r => r.id === this.open); }
  private get ready() { return this.services.filter(s => s.ready); }

  private need(row: Row) { for (const s of this.ready) void this.loadModels(s.name, row.use); }

  private toggle(row: Row) {
    const same = this.open === row.id;
    this.open = same ? '' : row.id;
    this.source = ''; this.find = ''; this.all = false; this.tune = ''; this.library = false; this.uses = false;
    if (same) return;
    // The models of a computer change on their own: one downloaded from another job is offered here too.
    const mine = this.services.filter(s => s.type === 'ollama').map(s => `${s.name}|${row.use}`);
    this.models = Object.fromEntries(Object.entries(this.models).filter(([k]) => !mine.includes(k)));
    this.need(row);
  }

  private tone(id: string) { const [color, soft] = toneColor(TONES[id] || 'neutral'); return `color:${color};background:${soft}`; }

  /** What a model of the list cannot do now, in one sentence ('' = it answers). */
  private why(s: Step): string {
    if (s.busy) return tr('The graphics card is being used by {0}.', s.busy);
    if (s.own_limit) return tr('At the limit you set, back {0}.', when(s.exhausted_until));
    if (s.exhausted_until) return tr('Paused, back {0}.', when(s.exhausted_until));
    if (!s.available && this.setup && this.services.some(x => x.name === s.provider && x.type === 'ollama' && x.ready)) return tr('I download it when you go on.');
    return s.available ? '' : tr('Skipped: {0}', s.detail);
  }

  /** The first of the list does not answer: who does it now. */
  private now(row: Row): string {
    const s = row.steps.find(x => !this.why(x));
    return s ? tr('Now {0} answers', s.model_label) : this.why(row.steps[0]);
  }

  /** A job: what it is, its list with order and removal always in sight, and «Add a model», the only thing that opens. */
  private job(row: Row) {
    const open = this.open === row.id, first = row.steps[0];
    return html`<section class="job">
      <div class="top"><span class="ic" style=${this.tone(row.id)}><hxk-icon name=${row.icon} size="21"></hxk-icon></span>
        <div class="t"><b>${row.label}</b><span>${row.help}</span></div>
        <div class="who">
          ${first ? repeat(row.steps, s => `${s.provider}|${s.model}`, (s, i) => this.stepLine(row, s, i)) : html`<b class="none">${tr('No model')}</b>`}
          ${first && this.why(first) && row.steps.length > 1 ? html`<span class="off">${this.now(row)}</span>` : nothing}
          <button class="link plus" aria-expanded=${open} aria-label=${open ? tr('Close {0}', row.label) : tr('Add a model: {0}', row.label)}
            @click=${() => this.toggle(row)}><hxk-icon name=${open ? 'x' : 'plus'} size="16"></hxk-icon>${open ? tr('Close') : tr('Add a model')}</button></div></div>
      ${open ? html`<div class="in">${this.picker(row)}${this.setup ? nothing : this.usesPart(row)}</div>` : nothing}</section>`;
  }

  private stepLine(row: Row, s: Step, i: number) {
    const id = `${row.id}|${s.provider}|${s.model}`, open = this.tune === id, last = row.steps.length - 1, why = this.why(s);
    const move = (to: number) => { const next = [...row.steps]; next.splice(i, 1); next.splice(to, 0, s); this.setSteps(row, next); };
    const thinking = (value: string) => this.setSteps(row, row.steps.map(x => x === s ? { ...s, thinking: value } : x));
    const pull = this.pull(s);
    return html`<div class="step"><div class="line"><span class="n">${i + 1}</span>
        <div class="m"><b>${s.model_label}</b><small>${s.provider_label}</small>${pull ? html`<span class="why" role="status">${downloadLine(pull)}
          ${canRetry(pull) ? html`<button class="link" data-dense @click=${() => this.download(row, s)}>${tr('Try again')}</button>` : nothing}</span>` : why ? html`<span class="why">${why}
          ${s.busy || s.own_limit ? nothing : s.exhausted_until ? html`<button class="link" data-dense @click=${() => this.retry(s)}>${tr('Try again now')}</button>`
            : this.services.some(x => x.name === s.provider && x.type === 'ollama' && x.ready) ? html`<button class="link" data-dense @click=${() => this.download(row, s)}>${tr('Download it')}</button>` : nothing}</span>` : nothing}</div>
        <div class="acts">
          <button class="i" aria-label=${tr('Settings of {0}', s.model_label)} aria-expanded=${open} @click=${() => { this.tune = open ? '' : id; }}><hxk-icon name="settings"></hxk-icon></button>
          ${last ? html`<button class="i" aria-label=${tr('Move {0} up', s.model_label)} ?disabled=${!i} @click=${() => move(i - 1)}><hxk-icon name="chevron-up"></hxk-icon></button>
          <button class="i" aria-label=${tr('Move {0} down', s.model_label)} ?disabled=${i === last} @click=${() => move(i + 1)}><hxk-icon name="chevron-down"></hxk-icon></button>` : nothing}
          <button class="i" aria-label=${tr('Remove {0}', s.model_label)} @click=${() => this.removeStep(row, s)}><hxk-icon name="x"></hxk-icon></button></div></div>
      ${open ? html`<div class="tune">
        ${row.use === 'chat' ? html`<span>${tr('It thinks before answering')}</span>
          <span class="seg" role="group" aria-label=${tr('It thinks before answering')}>${[['', tr('Automatic')], ['true', tr('Always')], ['false', tr('Never')]].map(([v, l]) =>
            html`<button aria-pressed=${s.thinking === v} @click=${() => thinking(v)}>${l}</button>`)}</span>` : nothing}
        ${this.services.some(x => x.name === s.provider) ? html`<button class="link" @click=${() => this.show(s.provider)}>${tr('Settings of {0}', s.provider_label)}</button>` : nothing}
      </div>` : nothing}</div>`;
  }

  private removeStep(row: Row, s: Step) {
    if (row.steps.length < 2) { this.host.toast(tr('At least one model is needed: add another one first.'), 'warning'); return; }
    this.setSteps(row, row.steps.filter(x => x !== s));
  }

  private async retry(s: Step) {
    await this.host.api('POST', `${API}/models/quota/reset`, { query: { provider: s.provider, model: s.model } });
    void this.load();
  }

  /** A model of the list that is not on that computer yet. */
  private async download(row: Row, s: Step) {
    const r = await this.host.api('POST', `${API}/models/library/downloads`, { body: { model: s.model, provider: s.provider, use: row.use } });
    if (!r.ok) { this.host.toast(r.error || tr('Error'), 'danger'); return; }
    this.host.toast(tr('Download started: I use it as soon as it is here.'), 'success');
    void this.follow();
  }

  /** The downloads of the models of the lists, read again every two seconds while one is on its way. */
  private following?: ReturnType<typeof setTimeout>;
  private async follow() {
    clearTimeout(this.following);
    const r = await this.host.api('GET', `${API}/models/library/downloads`, { optional: true });
    const was = this.pulls.filter(moving).map(p => p.id);
    if (r.ok) this.pulls = r.data.downloads || [];
    if (was.some(id => this.pulls.find(p => p.id === id)?.state === 'done')) void this.load();
    if (this.isConnected && this.pulls.some(moving)) this.following = setTimeout(() => void this.follow(), 2000);
  }
  private pull(s: Step): Pull | undefined {
    const id = s.provider === 'ollama' ? `ollama:${s.model}` : `ollama@${s.provider}:${s.model}`;
    return this.pulls.find(p => p.id === id && p.state !== 'done');
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.following); }

  private picker(row: Row) {
    const words = this.find.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const from = this.ready.filter(s => !this.source || s.name === this.source);
    const loading = from.some(s => !this.models[`${s.name}|${row.use}`]);
    const lists = from.map(s => (this.models[`${s.name}|${row.use}`] || []).map(m => ({ s, m }))
      .filter(({ m }) => !row.steps.some(x => x.provider === s.name && x.model === m.value)
        && words.every(w => `${m.label} ${m.value} ${s.label}`.toLowerCase().includes(w))));
    // «All»: the first of each service in turn, so every service is seen at once.
    const cands: { s: Service; m: Model }[] = [];
    for (let i = 0; i < Math.max(0, ...lists.map(l => l.length)); i++) for (const l of lists) if (l[i]) cands.push(l[i]);
    const shown = loading ? [] : this.all || words.length ? cands : cands.slice(0, FEW);   // whole lists only: nothing moves under the finger
    const pc = this.ready.filter(s => s.type === 'ollama' && (!this.source || s.name === this.source));
    const chip = (id: string, label: string) => html`<button class="chip" aria-pressed=${this.source === id}
      @click=${() => { this.source = id; this.all = false; }}>${label}</button>`;
    return html`<div class="chips">${chip('', tr('pl::All'))}${this.ready.map(s => chip(s.name, s.label))}
        <button class="chip new" @click=${() => this.connect()}>${tr('+ Connect')}</button></div>
      ${cands.length > FEW || words.length ? html`<input class="find" type="search" .value=${this.find} placeholder=${tr('Search a model')} aria-label=${tr('Search a model')}
        @input=${(e: any) => { this.find = e.target.value; }}>` : nothing}
      <div class="cands">${repeat(shown, ({ s, m }) => `${s.name}|${m.value}`, ({ s, m }) => html`<div class="cand"><div class="line"><div class="m"><b>${m.label}</b>
          <small>${[s.label, m.note].filter(Boolean).join(' · ')}</small></div>
        <hxk-button aria-label=${tr('Add {0}', m.label)} @click=${() => this.add(row, s, m)}>${tr('Add')}</hxk-button></div></div>`)}</div>
      ${loading ? html`<span class="small muted">${tr('Reading the models…')}</span>`
        : !cands.length ? html`<span class="small muted">${words.length ? tr('No model with this name.') : tr('No other model here.')}</span>` : nothing}
      <div class="foot">
        ${shown.length < cands.length ? html`<button class="link" @click=${() => { this.all = true; }}>${tr('Show all ({0})', cands.length)}</button>` : nothing}
        ${pc.length ? html`<button class="link" aria-expanded=${this.library} @click=${() => { this.library = !this.library; }}>${this.library ? tr('Close the search') : tr('Download another model')}</button>` : nothing}</div>
      ${this.library && pc.length ? html`<hxk-models box .host=${this.host} use=${row.use} .targets=${pc.map(s => ({ provider: s.name, label: s.label }))}
        @pick=${(e: CustomEvent) => this.adopt(row.id, e.detail)} @done=${(e: CustomEvent) => { this.forget(e.detail.provider); void this.load(); }}></hxk-models>` : nothing}`;
  }

  private add(row: Row, s: Service, m: Model) {
    this.setSteps(row, [...row.steps, { provider: s.name, model: m.value, thinking: '', model_label: m.label, provider_label: s.label,
      available: true, detail: '', exhausted_until: '' }]);
  }

  /** A model chosen from the search of new ones goes at the end of the list, once. */
  private adopt(id: string, pick: { provider: string; model: string }) {
    const row = this.rows?.find(r => r.id === id), s = this.services.find(x => x.name === pick.provider);
    if (row && s && !row.steps.some(x => x.provider === pick.provider && x.model === pick.model)) this.add(row, s, { value: pick.model, label: pick.model });
  }

  /** What this list is used for; one use can have a list of its own. */
  private usesPart(row: Row) {
    if (row.own) return html`<div class="foot"><button class="link" @click=${() => this.drop(row)}>${tr('Go back to the common list')}</button></div>`;
    if (row.use === 'embedding' || row.uses.length < 2) return nothing;
    return html`<div class="foot"><button class="link" aria-expanded=${this.uses} @click=${() => { this.uses = !this.uses; }}>${
        this.uses ? tr('Hide what uses this list') : tr('What uses this list ({0})', row.uses.length)}</button></div>
      ${this.uses ? html`<div>${row.uses.map(u => html`<div class="useline"><div class="m">${u.label}</div>
        <button class="link" data-dense aria-label=${tr('A list only for {0}', u.label)} @click=${() => this.own(u)}>${tr('A list of its own')}</button></div>`)}</div>` : nothing}`;
  }

  private async own(u: Use) {
    if (!(await this.send('POST', `choice/${encodeURIComponent(u.id)}/own`))) return;
    const row = this.rows?.find(r => r.id === `use.${u.id}`);
    if (!row) return;
    this.toggle(row);
    await this.updateComplete;
    this.renderRoot.querySelector('.in')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  private async drop(row: Row) { if (await this.send('DELETE', `choice/${encodeURIComponent(row.id)}`)) this.open = ''; }

  // ── the services ───────────────────────────────────────────────────────
  /** On the page: what answers, has a key or is in a list. The rest waits in «Connect». */
  private inHome(s: Service) {
    return s.saved && (s.ready || s.key_set || !!this.rows?.some(r => r.steps.some(x => x.provider === s.name)));
  }

  private servicesPart() {
    return html`<div><h2>${tr('Connected services')}</h2><p class="sub">${tr('The models come from here: cloud services, or programs on your computers.')}</p></div>
      <div class="box">${this.services.filter(s => this.inHome(s)).map(s => html`<div class="svc">
          <span class="ic" style=${this.tone(s.ready ? 'vision' : '')}><hxk-icon name=${s.local ? 'laptop' : 'cloud'} size="18"></hxk-icon></span>
          <div class="t"><b>${s.label}</b><span class=${s.ready ? '' : 'off'}>${s.ready ? this.stateOf(s) : s.detail}</span></div>
          <div class="acts">${s.ready ? this.pill(s) : nothing}<button class="i" aria-label=${tr('Settings of {0}', s.label)} @click=${() => this.show(s.name)}><hxk-icon name="settings"></hxk-icon></button>
            <button class="i" aria-label=${tr('Remove {0}', s.label)} @click=${() => this.removeService(s)}><hxk-icon name="x"></hxk-icon></button></div></div>`)}
        <button class="link plus last" @click=${() => this.connect()}><hxk-icon name="plus" size="16"></hxk-icon>${tr('Connect another service')}</button></div>`;
  }

  private stateOf(s: Service): string {
    if (s.paused?.kind === 'busy') return tr('The graphics card is being used by {0}.', s.paused.who || '');
    if (s.paused?.kind) return s.paused.kind === 'limit' ? tr('At the limit you set, back {0}.', when(s.paused.back || '')) : tr('Finished for now, back {0}.', when(s.paused.back || ''));
    return s.local ? tr('On your computers') : s.type === 'claude_cli' ? tr('Subscription') : s.free ? tr('It has a free part') : tr('Pay as you go');
  }

  /** A service that has finished its day is a normal day: grey, never a warning. */
  private pill(s: Service) {
    const k = s.paused?.kind;
    return html`<span class="pill ${k === 'busy' ? 'busy' : k ? '' : 'on'}">${k === 'busy' ? tr('Card in use') : k ? tr('Resting') : tr('alt::Ready')}</span>`;
  }

  private async readRules(name: string) {
    const r = await this.host.api('GET', `${API}/models/services/${encodeURIComponent(name)}/rules`);
    if (r.ok && this.win?.kind === 'service' && this.win.name === name) this.rules = r.data.rules?.kind ? r.data.rules : null;
  }

  private async saveRules(name: string, body: any) {
    await this.send('PUT', `services/${encodeURIComponent(name)}/rules`, body);
    await this.readRules(name);
  }

  private used(w: Limit): string {
    if (w.used === null) return tr('Known after the first answer.');
    const n = (v: number, digits = 0) => v.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
    const what = w.unit === 'percent' ? tr('{0}% used', n(w.used)) : w.unit === 'dollars' ? tr('$ {0} so far', n(w.used, 2))
      : w.max ? tr('{0} of {1}', n(w.used), n(w.max)) : tr('{0} so far', n(w.used));
    return w.resets_at ? tr('{0}, starts again {1}', what, when(w.resets_at)) : what;
  }

  private limit(s: Service, w: Limit) {
    const top = w.max || Math.max(w.limit || 0, w.used || 0) || 1, part = (v: number) => `${Math.min(100, 100 * v / top)}%`;
    const save = (e: Event) => {
      const text = (e.target as HTMLInputElement).value.trim().replace(',', '.');
      void this.saveRules(s.name, { limits: { [w.id]: text ? Number(text) : null } });
    };
    return html`<div class="lim"><b>${w.label}</b>
      <label>${w.unit === 'dollars' ? tr('up to $') : tr('up to')}<input type="number" min="0" max=${w.unit === 'percent' ? 100 : 1000000} step=${w.unit === 'dollars' ? 'any' : 1} inputmode="decimal"
        aria-label=${tr('Limit: {0}', w.label)} placeholder=${tr('none')} .value=${w.limit === null ? '' : String(w.limit)} @change=${save}>${w.unit === 'percent' ? '%' : nothing}</label>
      ${w.max || w.limit ? html`<div class="bar"><i style="width:${part(w.used || 0)}"></i>${w.limit ? html`<u style="left:calc(${part(w.limit)} - 1px)"></u>` : nothing}</div>` : nothing}
      <span>${this.used(w)}</span></div>`;
  }

  /** The same part for every service: its limits, or what to do when its graphics card is taken. */
  private rulesPart(s: Service) {
    const r = this.rules;
    if (!s.ready || !r) return nothing;
    if (r.kind === 'local') return html`<div class="rules"><b id="busy">${tr('If another program uses the graphics card')}</b>
      <div role="radiogroup" aria-labelledby="busy">${[['next', tr('Go to the next service')], ['wait', tr('Wait until it is free')], ['force', tr('Use it anyway')]].map(([v, l]) => html`<label class="opt"><input type="radio" name="busy" .checked=${r.busy === v} @change=${() => this.saveRules(s.name, { busy: v })}>${l}</label>`)}</div>
      <div><b class="small">${tr('For the work I do on my own')}</b><div class="small muted">${tr('I always wait for the models you chose.')}</div></div>
      <span class="small muted">${r.taken_by ? tr('Now it is being used by {0}.', r.taken_by) : r.card_known ? tr('Now it is free.') : tr('I cannot see the graphics card of that computer: Atlas must be on there.')} ${r.note}</span></div>`;
    return html`<div class="rules">${r.windows.length ? r.windows.map(w => this.limit(s, w)) : html`<span class="small muted">${tr('The limits are here once one of its models is in a list.')}</span>`}
      ${r.balance ? html`<div class="lim"><b>${tr('Credit left')}</b><b>${r.balance}</b></div>` : nothing}
      <span class="small muted">${r.note}</span></div>`;
  }

  private show(name: string) {
    const s = this.services.find(x => x.name === name);
    this.form = { key: '', label: s?.saved ? s.label : '', url: s?.saved ? s.url : '', host: '' };      // empties: another window opens
    this.said = null; this.sentKey = ''; this.rules = null; this.win = { kind: 'service', name };
    if (s?.ready) void this.readRules(name);
  }

  private connect() {
    this.form = { key: '', label: '', url: '', host: '' }; this.said = null; this.sentKey = ''; this.win = { kind: 'connect' };      // empties: another window opens
    this.found = null; void this.search('');
  }

  private async search(hosts: string) {
    this.busy = 'search';
    const r = await this.host.api('GET', `${API}/models/found`, { query: hosts ? { hosts } : {} });
    this.busy = '';
    this.programs = r.ok ? r.data.programs || [] : [];
    this.found = r.ok ? r.data.found || [] : [];
    if (hosts) this.said = this.found!.some(f => f.host) ? null
      : { ok: false, text: tr('Nothing answers there. The computer must be on, and its program must accept connections from the network.') };
  }

  /** «Search again» after installing a program: one already known only has to be ready, so the window has done its job. */
  private async again() {
    await this.search('');
    const here = this.found || [];
    if (!here.length) return;
    await this.load();
    if (here.every(f => f.configured)) { this.win = null; this.host.toast(tr('{0} is ready', here.map(f => f.label).join(', ')), 'success'); }
  }

  private field(k: 'label' | 'url' | 'host', label: string, extra: { placeholder?: string; help?: string } = {}) {
    return html`<hxk-field label=${label} placeholder=${extra.placeholder || ''} help=${extra.help || ''} .value=${this.form[k]}
      @change=${(e: CustomEvent) => { this.form = { ...this.form, [k]: String(e.detail || '') }; }}></hxk-field>`;
  }

  /** The key of a service: it stays in its field whatever the answer was, with the result beside it. */
  private secret(s: Service | null, label: string) {
    const key = this.form.key.trim(), tried = !!key && key === this.sentKey;
    const result = this.busy === 'save' || this.busy === 'try' ? 'busy' : tried && this.said ? (this.said.ok ? 'ok' : 'bad') : '';
    return html`<hxk-secret label=${label} .value=${this.form.key} saved=${s ? s.key_hint || (s.key_set ? '•' : '') : ''} ?removable=${!!s?.key_set && s.needs !== 'code'}
      result=${result} note=${result === 'busy' ? tr('Trying…') : result ? this.said!.text : ''} @change=${(e: CustomEvent) => { this.form = { ...this.form, key: String(e.detail || '') }; }}
      @enter=${() => { if (s && key && !tried) void this.saveService(s, s.name); }} @remove=${() => { if (s) void this.removeKey(s); }}></hxk-secret>`;
  }
  /** The last key sent from this window: until another is typed there is nothing to save. */
  private sentKey = '';

  /** Name, address and key of a service saved together, then one try: what came out is said here. */
  private async saveService(s: Service | null, name: string, typed = this.form.key.trim()) {
    const f = this.form;
    this.busy = 'save'; this.said = null;
    const changed = !s?.saved || f.label !== s.label || f.url !== s.url;
    let ok = !changed || await this.send('PUT', `services/${encodeURIComponent(name)}`, { label: s && f.label === s.label ? '' : f.label, url: f.url });
    if (ok && !s) { await this.load(); this.win = { kind: 'service', name }; }      // it is there now: a refused key is corrected on its own window
    if (ok && typed && typed !== this.sentKey) {
      this.sentKey = typed;
      const r = await this.host.api('POST', `${API}/models/providers/${encodeURIComponent(name)}/key`, { body: { key: typed } });
      ok = r.ok;
      if (!r.ok) this.said = { ok: false, text: r.data?.detail || r.error || tr('Not saved') };
    }
    if (ok) {
      this.win = { kind: 'service', name };
      await this.tryService(name);
    }
    this.busy = '';
  }

  private async tryService(name: string) {
    this.busy = 'try';
    const r = await this.host.api('POST', `${API}/models/services/${encodeURIComponent(name)}/test`);
    this.busy = '';
    this.said = r.ok ? { ok: r.data.ok, text: r.data.ok && !r.data.limited && !r.data.empty ? tr('It answers.') : r.data.detail } : { ok: false, text: r.error || tr('Not available right now') };
    await this.load();
    if (this.said.ok) void this.readRules(name);
    this.forget(name);
  }

  private async removeKey(s: Service) {
    if (!(await this.host.confirm(tr('Remove the key?'), tr('Without it this service is skipped: the next model of each list answers.'), { label: tr('Remove the key'), danger: true }))) return;
    const r = await this.host.api('POST', `${API}/models/providers/${encodeURIComponent(s.name)}/key`, { body: { key: '' } });
    if (!r.ok) this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger');
    else { this.form = { ...this.form, key: '' }; this.sentKey = ''; }      // empties: its owner removed it
    this.said = null;
    void this.load();
  }

  private async removeService(s: Service) {
    if (!(await this.host.confirm(tr('Remove {0}?', s.label), tr('Its models leave every list.'), { label: tr('alt::Remove'), danger: true }))) return;
    if (await this.send('DELETE', `services/${encodeURIComponent(s.name)}`)) this.win = null;
  }

  private dialog() {
    const w = this.win;
    const s = w?.kind === 'service' ? this.services.find(x => x.name === w.name) : undefined;
    return html`<hxk-dialog ?open=${!!w && (w.kind === 'connect' || !!s)} heading=${w?.kind === 'connect' ? tr('Connect a service or a computer') : s?.label || ''} @close=${() => { this.win = null; }}>
      ${w?.kind === 'connect' ? this.connectForm() : s ? this.serviceForm(s) : nothing}</hxk-dialog>`;
  }

  private serviceForm(s: Service) {
    const local = s.local || s.needs === 'address';
    const key = this.form.key.trim(), typed = (!!key && key !== this.sentKey) || (s.saved && (this.form.label !== s.label || this.form.url !== s.url));
    const beside = !!key && (s.needs !== 'address' || s.type === 'openai') && (!!this.busy || key === this.sentKey);      // the result is already next to the key
    return html`<div class="form">
      ${s.needs === 'code' ? html`<div class="col" style="gap:4px">
          ${this.secret(s, tr('Code of your subscription'))}
          <span class="small muted">${tr('On a computer with Claude Code write «claude setup-token», sign in, and paste here the code it gives you.')}</span></div>`
        : s.needs === 'key' ? html`<div class="col" style="gap:4px">
          ${this.secret(s, tr('Key'))}
          ${s.key_link ? html`<a class="small" href=${s.key_link} target="_blank" rel="noopener">${tr('Where to get the key')}</a>` : nothing}</div>` : nothing}
      ${s.needs === 'address' && s.type === 'openai' ? this.secret(s, s.key_set ? tr('Key') : tr('Key (if it needs one)')) : nothing}
      ${s.saved ? this.field('label', tr('Name')) : nothing}
      ${s.saved && s.type !== 'claude_cli' && (local || s.type === 'openai') ? this.field('url', tr('Address'), { placeholder: 'http://…' }) : nothing}
      ${beside ? nothing : this.said ? html`<div class="say ${this.said.ok ? 'ok' : 'ko'}" role="status">${this.said.text}</div>`
        : this.busy ? html`<div class="say muted" role="status">${tr('Trying…')}</div>` : s.saved && !s.ready ? html`<div class="say muted">${s.detail}</div>` : nothing}
      <div class="row wrap">
        <hxk-button variant="primary" ?disabled=${!typed} ?loading=${this.busy === 'save'} @click=${() => this.saveService(s, s.name)}>${tr('Save and try')}</hxk-button>
        ${s.saved ? html`<hxk-button ?loading=${this.busy === 'try' && !typed} @click=${() => this.tryService(s.name)}>${tr('Try it')}</hxk-button>` : nothing}
        ${s.lists && s.ready ? html`<hxk-button ?disabled=${this.updating === s.name} @click=${() => this.updateList(s.name)}>${this.updating === s.name ? tr('Looking for new models…') : tr('Update the list of models')}</hxk-button>` : nothing}
      </div>
      ${this.rulesPart(s)}
      ${s.saved ? html`<div class="foot">
        <button class="link" @click=${() => this.removeService(s)}>${tr('Remove this service')}</button></div>` : nothing}
    </div>`;
  }

  private connectForm() {
    const clouds = this.services.filter(s => !s.local && !this.inHome(s)).sort((a, b) => Number(b.free) - Number(a.free));
    const off = this.services.filter(s => s.local && !this.inHome(s));
    const fresh = (this.found || []).filter(f => !f.configured);
    const pick = (icon: string, title: string, sub: string, act: () => void, free = false) => html`<button class="pick" @click=${act}><hxk-icon name=${icon} size="19"></hxk-icon>
      <span class="m"><b>${title}</b>${free ? html` <hxk-badge tone="success">${tr('alt::Free')}</hxk-badge>` : nothing}<small>${sub}</small></span><hxk-icon name="chevron-right"></hxk-icon></button>`;
    return html`<div class="form">
      ${clouds.length ? html`<h3>${tr('Cloud')}</h3>${clouds.map(s => pick('cloud', s.label, s.needs === 'code' ? tr('With your subscription, nothing more to pay') : tr('With a key'), () => this.show(s.name), s.free))}` : nothing}
      <h3>${tr('Local')}</h3>
      ${this.found === null ? html`<span class="small muted">${tr('Looking on this computer…')}</span>`
        : fresh.map(f => pick('laptop', f.label, f.locked ? tr('It wants its key') : tr('{0} models', f.models), () => { this.form = { ...this.form, label: f.label, url: f.url }; void this.saveService(null, f.name, ''); }))}
      ${this.programs.length ? html`<span class="small muted">${tr('No program for the models found. Install one, open it and search again: they are free.')}</span>
        ${this.programs.map(p => html`<a class="pick" href=${p.site} target="_blank" rel="noopener"><hxk-icon name="download" size="19"></hxk-icon>
          <span class="m"><b>${p.label}</b><small>${this.about(p.name)}</small></span><hxk-icon name="chevron-right"></hxk-icon></a>`)}
        <div><hxk-button ?loading=${this.busy === 'search'} @click=${() => this.again()}>${tr('Search again')}</hxk-button></div>` : nothing}
      ${off.filter(s => !this.programs.some(p => p.name.startsWith(s.name))).map(s => pick('laptop', s.label, s.detail, () => this.show(s.name)))}
      <div class="row" style="align-items:flex-end"><div class="grow">${this.field('host', tr('Name or address of another computer'), { placeholder: '192.168.1.20' })}</div>
        <hxk-button ?disabled=${!this.form.host.trim()} ?loading=${this.busy === 'search'} @click=${() => this.search(this.form.host.trim())}>${tr('Search')}</hxk-button></div>
      <h3>${tr('Any other service')}</h3>
      ${this.field('label', tr('Name'))}
      ${this.field('url', tr('Address'), { placeholder: 'https://…/v1', help: tr('Every service that speaks the OpenAI standard: almost all of them.') })}
      ${this.secret(null, tr('Key (if it needs one)'))}
      ${this.said && !this.said.ok ? html`<div class="say ko" role="status">${this.said.text}</div>` : nothing}
      <div><hxk-button variant="primary" ?disabled=${!this.form.label.trim() || !this.form.url.trim()} ?loading=${this.busy === 'save'}
        @click=${() => this.addOther()}>${tr('Connect')}</hxk-button></div></div>`;
  }

  /** What a program to install is like, in one line. */
  private about(name: string): string {
    return name === 'ollama' ? tr('The simplest: {assistant} downloads by {g:herself|himself} the models suited to your graphics card.')
      : name.startsWith('strata') ? tr('For big models: it shares them between the graphics card and the memory of the computer.')
      : name === 'lmstudio' ? tr('With a window to search and download the models. Then turn on the local server.')
      : tr('The models are downloaded from there.');
  }

  private addOther() {
    const name = this.form.label.trim().toLowerCase().normalize('NFD').replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '');
    if (!name) { this.said = { ok: false, text: tr('Use letters a-z or numbers in the name') }; return; }
    if (this.services.some(s => s.name === name)) { this.said = { ok: false, text: tr('This name is already used') }; return; }
    void this.saveService(null, name);
  }

  // ── the page ───────────────────────────────────────────────────────────
  private body() {
    if (this.error) return html`<hxk-state kind="error" text=${this.error} @retry=${() => this.load()}></hxk-state>`;
    if (!this.rows) return html`<hxk-state kind="loading"></hxk-state>`;
    const jobs = html`<div class="box">${this.rows.filter(r => r.job || !this.setup).map(r => this.job(r))}</div>`;
    return this.setup ? html`${this.servicesPart()}<div><h2>${tr('Which model I use for…')}</h2><p class="sub">${tr('The arrows change the order, the cross removes.')}</p></div>${jobs}${this.dialog()}`
      : html`${jobs}${this.servicesPart()}${this.dialog()}`;
  }

  render() {
    if (this.setup) return html`<div class="col" style="gap:12px">${this.body()}</div>`;
    return html`<div class="page">
      <hxk-hero kicker=${tr('Models')} heading=${tr('Who does what, for me.')} sub=${tr('The first of the list answers; if it is not there, the next one does.')}></hxk-hero>
      ${this.body()}
      <hxk-say placeholder=${tr('for the code use Opus')} .hints=${{ page: 'models' }}></hxk-say></div>`;
  }
}
