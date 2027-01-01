/**
 * ModelChoice — the one page where the owner chooses who does what (dossiers 2026-12-24-clear-model-choice and
 * 2027-01-01-models-and-voice): one row per job with its ordered list from any service or computer, then the connected
 * services. The models (Oracle), the listening models and the voices (Echo) are this element with another address, other
 * words and, for the voice, «Listen»; the guided setup shows the same element.
 *
 * A module extends it and answers the same doors under `base`: GET `choice`, POST `start`, PUT/DELETE `choice/{row}`,
 * POST `choice/{use}/own`, PUT/DELETE `services/{name}`, POST `services/{name}/test`, GET/PUT `services/{name}/rules`,
 * GET `list`, GET `found`, POST `providers/{name}/key`, POST `quota/reset`, `library/downloads`. Every change is saved at
 * once: the answer is the page as it is after the change.
 *
 * `ctx.params`: `place` = setup → no head, the services first, and the lists nobody touched fill themselves with what gets
 * connected; `only` = one kind of work (`listen`, `voice`).
 *
 * How the windows behave (Marko 2026-12-25): what went well says so and closes; a fault stays there in plain words; while
 * it works it says for how long; what was removed can be added again.
 */
import { css, html, nothing } from 'lit';
import { repeat } from 'lit/directives/repeat.js';
import { HestiaElement } from '../base';
import { tr } from '../i18n';
import { talkStyles } from '../styles';
import { atTime as when } from './limits';
import type { ServiceLimit } from './limits';
import { canRetry, downloadLine } from './progress';
import type { DownloadState } from './progress';

export type ChoiceStep = { provider: string; model: string; thinking: string; model_label: string; provider_label: string; available: boolean; detail: string;
  exhausted_until: string; own_limit?: boolean; busy?: string; levels?: string[]; pull?: string };
type Use = { id: string; label: string; help: string };
type Advice = { provider: string; model: string; model_label: string; provider_label: string; here: boolean };
export type ChoiceRow = { id: string; label: string; help: string; icon: string; own: boolean; job: boolean; use: string; uses: Use[]; steps: ChoiceStep[]; advice?: Advice | null };
type Option = { key: string; label: string; help?: string; type?: string; unit?: string; value: unknown; options?: { value: string; label: string }[] };
export type ChoiceService = { name: string; label: string; type: string; local: boolean; saved: boolean; ready: boolean; key_set: boolean; key_hint?: string;
  /** What it must be given: '' (nothing) | 'key' | 'code' | 'address'. `uses`: the kinds of work it does (none told = all). */
  needs: string; detail: string; url: string; key_link: string; key_steps?: string[]; lists: boolean; free: boolean; uses?: string[]; note?: string; left?: string;
  options?: Option[]; paused: { kind?: 'busy' | 'limit' | 'quota'; who?: string; back?: string } };
/** How far a service may be used, and what to do when another program holds the graphics card. */
type Rules = { kind?: 'subscription' | 'free' | 'paid' | 'local'; windows: ServiceLimit[]; note: string; balance: string; busy?: string; card_known?: boolean; taken_by?: string };
type Pull = DownloadState & { id: string };
const moving = (p: Pull) => p.state === 'running' || p.state === 'queued';
export type ChoiceModel = { value: string; label: string; note?: string; tags?: string[]; best?: boolean };
type Found = { name: string; label: string; url: string; host: string; type: string; configured: boolean; locked: boolean; models: number };
/** What the window shows: a service's own settings, or the ways to connect a new one. */
type Window = { kind: 'service'; name: string } | { kind: 'connect' } | null;
type Form = { key: string; label: string; url: string; host: string; kind: string; options: Record<string, unknown> };
const EMPTY: Form = { key: '', label: '', url: '', host: '', kind: '', options: {} };      // empties: how a new window starts
const FEW = 6;

export abstract class ModelChoice extends HestiaElement {
  static properties = { ...HestiaElement.properties, rows: { state: true }, pulls: { state: true }, services: { state: true },
    error: { state: true }, open: { state: true }, swap: { state: true }, source: { state: true }, find: { state: true }, marks: { state: true }, all: { state: true },
    tune: { state: true }, models: { state: true }, updating: { state: true }, library: { state: true }, win: { state: true }, got: { state: true },
    form: { state: true }, busy: { state: true }, secs: { state: true }, said: { state: true }, found: { state: true }, uses: { state: true }, rules: { state: true }, fresh: { state: true } };
  declare rows: ChoiceRow[] | null; declare services: ChoiceService[]; declare error: string;
  /** The open job, the step its choice takes the place of ('' = added at the end), the service its candidates are taken from ('' = all),
   *  the words typed, the marks wanted (woman, calm…), every candidate shown. */
  declare open: string; declare swap: string; declare source: string; declare find: string; declare marks: string[]; declare all: boolean;
  /** The step whose settings are open, the search of new local models open, the uses listed. */
  declare tune: string; declare library: boolean; declare uses: boolean;
  declare models: Record<string, ChoiceModel[]>; declare updating: string;
  declare win: Window; declare form: Form;
  declare busy: string; declare secs: number; declare said: { ok: boolean; text: string; empty?: boolean } | null; declare found: Found[] | null; declare pulls: Pull[];
  /** The models read by «Update the list», the new ones first; the service that was just connected, marked on its row. */
  declare got: { name: string; models: ChoiceModel[]; added: string[] } | null; declare fresh: string;
  declare rules: Rules | null;
  private programs: { name: string; label: string; site: string; note?: string; configured?: boolean }[] = [];
  private levels: Record<string, string> = {};

  // ── what a module says of itself ───────────────────────────────────────
  protected abstract get base(): string;
  protected abstract get words(): { kicker: string; title: string; sub: string; example: string; services: string; setup: string; add: string; search: string; none: string; more: string };
  /** The services whose models can be searched and downloaded from here, for a kind of work. */
  protected libraryOf(_use: string): ChoiceService[] { return []; }
  /** «Listen», «Try»: beside a candidate (or a step of the list), and what came out of it. */
  protected trial(_row: ChoiceRow, _provider: string, _model: string, _label: string): unknown { return nothing; }
  protected tried(_row: ChoiceRow, _provider: string, _model: string): string { return ''; }
  /** Something of this page went on downloading and stopped: start it again. */
  protected fetchAgain(row: ChoiceRow, s: ChoiceStep): Promise<{ ok: boolean; error?: string }> {
    return this.host.api('POST', `${this.base}/library/downloads`, { body: { model: s.model, provider: s.provider, use: row.use } });
  }

  static styles = [...HestiaElement.styles, talkStyles, css`
    .box { container-type: inline-size; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl, 24px); padding: 6px 22px; }
    .job { padding: 16px 0; border-top: 1px solid var(--border); }
    .job:first-child { border-top: 0; }
    .top { display: grid; grid-template-columns: 44px minmax(0, 1fr) minmax(0, 1.25fr); gap: 14px; align-items: start; }
    .ic { width: 44px; height: 44px; border-radius: 13px; display: grid; place-items: center; color: var(--accent); background: var(--accent-soft); }
    .t { min-width: 0; }
    .sub { margin: 2px 0 0; font-size: 13.5px; color: var(--text-3); }
    .who { min-width: 0; display: flex; flex-direction: column; } .who .none { font-weight: 600; } .who .off { font-size: 13px; color: var(--warning); }
    .plus { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; min-height: 34px; align-self: flex-start; } .plus.last { margin: 6px 0; }
    .t b { display: block; font-size: 16px; font-weight: 600; overflow-wrap: anywhere; }
    .t span { display: block; font-size: 13.5px; color: var(--text-3); overflow-wrap: anywhere; }
    .t .off { color: var(--warning); }
    .in { scroll-margin-top: 130px; margin: 14px 0 0 58px; padding: 14px; border-radius: 18px; background: var(--surface-2); display: flex; flex-direction: column; gap: 8px; }
    .m .why .link, .who .off .link { padding: 0; font-size: inherit; }
    .step { padding: 1px 0; }
    .cand { background: var(--surface); border: 1px solid var(--border); border-radius: 13px; padding: 8px 8px 8px 14px; }
    .line { display: flex; align-items: center; gap: 10px; }
    .n { width: 24px; height: 24px; flex: none; border-radius: 50%; display: grid; place-items: center; font-size: 12.5px; font-weight: 700;
      background: var(--accent-soft); color: var(--accent); }
    .m { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .m b { font-weight: 600; font-size: 14.5px; } .m small { color: var(--text-3); font-size: 12.5px; margin-left: 6px; }
    .name { font: inherit; text-align: left; border: 0; background: none; color: inherit; padding: 2px 0; cursor: pointer; } .name:hover b { color: var(--accent); }
    .m .why { display: block; margin: 2px 0 0; font-size: 12.5px; color: var(--warning); }
    .acts { display: flex; flex: none; }
    .i { width: 34px; height: 34px; display: grid; place-items: center; border: 0; background: none; border-radius: 9px; color: var(--text-2); cursor: pointer; }
    .i:hover:not(:disabled) { background: var(--surface-2); color: var(--text); } .i:disabled { opacity: .3; cursor: default; }
    .i[aria-expanded=true] { color: var(--accent); background: var(--accent-soft); }
    .tune { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; margin: 8px 6px 6px 34px; padding-top: 10px; border-top: 1px solid var(--border); }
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
    .svc.fresh { animation: fresh 5s ease-out; border-radius: 13px; } @keyframes fresh { 0%, 60% { background: var(--success-soft); } }
    ol.how { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 4px; font-size: 13.5px; color: var(--text-2); line-height: 1.45; }
    .go { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; font-size: 14px; color: var(--accent); }
    summary { cursor: pointer; font-size: 13.5px; color: var(--accent); min-height: 28px; }
    .got { display: flex; flex-direction: column; max-height: 260px; overflow: auto; border: 1px solid var(--border); border-radius: 13px; padding: 4px 12px; }
    .got div { display: flex; gap: 8px; align-items: center; padding: 6px 0; font-size: 14px; border-top: 1px solid var(--border); } .got div:first-child { border-top: 0; }
    .tried { display: block; font-size: 12.5px; color: var(--text-2); margin-top: 2px; }
    .rules { display: flex; flex-direction: column; gap: 14px; border-top: 1px solid var(--border); padding-top: 14px; }
    .lim { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; align-items: center; } .lim b, .rules > b { font-size: 14.5px; font-weight: 600; }
    .opt { display: flex; align-items: center; gap: 10px; font-size: 14.5px; min-height: 32px; cursor: pointer; } .opt input { width: 18px; height: 18px; accent-color: var(--accent); margin: 0; }
    .form { display: flex; flex-direction: column; gap: 14px; } .form details > * + * { margin-top: 8px; }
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
      .step .i.down { display: none; }
      .svc .acts { flex-wrap: wrap; justify-content: flex-end; max-width: 90px; }
    }
  `];

  constructor() {
    super(); this.rows = null; this.services = []; this.error = ''; this.open = ''; this.swap = ''; this.source = ''; this.find = ''; this.marks = [];
    this.all = false; this.tune = ''; this.models = {}; this.updating = ''; this.library = false; this.win = null; this.got = null; this.fresh = ''; this.secs = 0;
    this.form = { ...EMPTY }; this.busy = ''; this.said = null; this.found = null; this.pulls = []; this.uses = false; this.rules = null;      // empties: the page opens
  }

  connectedCallback() {
    super.connectedCallback();
    void this.load(); void this.follow();
    this.onHost('refresh', () => { if (!this.pending) void this.load(); });
  }

  // ── reading and saving ─────────────────────────────────────────────────
  private take(data: any) {
    const only = this.only;
    this.services = (data.services || []).filter((s: ChoiceService) => !only || !s.uses || s.uses.includes(only));
    this.levels = data.level_labels || {};
    this.rows = (data.rows || []).filter((r: ChoiceRow) => !only || r.use === only);
  }

  private get setup() { return this.ctx?.params?.place === 'setup'; }
  /** The guided setup asks one kind of work at a time. */
  private get only(): string { return this.ctx?.params?.only || ''; }

  private async load() {
    const r = this.setup ? await this.host.api('POST', `${this.base}/start`) : await this.host.api('GET', `${this.base}/choice`);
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
      const r = await this.host.api(method, `${this.base}/${path}`, body ? { body } : undefined);
      this.pending--;
      if (!r.ok) { this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger'); await this.load(); return false; }
      if (!this.pending) this.take(r.data);
      return true;
    });
    this.queue = job;
    return job;
  }

  private async setSteps(row: ChoiceRow, steps: ChoiceStep[]): Promise<boolean> {
    this.rows = this.rows!.map(r => r.id === row.id ? { ...r, steps } : r);
    return this.send('PUT', `choice/${encodeURIComponent(row.id)}`,
      { steps: steps.map(s => ({ provider: s.provider, model: s.model, thinking: s.thinking, model_label: s.model_label })) });
  }

  private async loadModels(provider: string, use: string) {
    const key = `${provider}|${use}`;
    if (this.models[key] || this.asking.has(key)) return;
    this.asking.add(key);
    const r = await this.host.api('GET', `${this.base}/list`, { query: { provider, use } });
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

  /** A newer list is on its way (read in the background): looked at again until it is here, at most 5 minutes. */
  private readAgain(provider: string, left = 60) {
    if (this.waiting.has(provider)) return;
    this.waiting.add(provider);
    window.setTimeout(async () => {
      this.waiting.delete(provider);
      if (!this.isConnected) return;
      const r = await this.host.api('GET', `${this.base}/list`, { query: { provider, use: 'chat' } });
      if (r.ok && !r.data.updating) this.models = { ...this.models, [`${provider}|chat`]: r.data.options || [] };
      if (r.ok && r.data.updating && left > 1) this.readAgain(provider, left - 1);
      else if (this.updating === provider) this.listHere(provider, r.ok ? r.data.options || [] : null);
    }, 5000);
  }

  private known: string[] = [];
  private async updateList(provider: string) {
    const was = await this.host.api('GET', `${this.base}/list`, { query: { provider, use: 'chat' } });
    this.known = was.ok ? (was.data.options || []).map((m: ChoiceModel) => m.value) : [];
    this.updating = provider; this.got = null; this.said = null; this.count();
    const r = await this.host.api('POST', `${this.base}/list/refresh`, { query: { provider } });
    if (r.ok && r.data.updating) { this.readAgain(provider); return; }
    if (!r.ok) { this.updating = ''; this.said = { ok: false, text: tr('The list was not updated. {0}', r.error || '') }; return; }
    this.forget(provider);
    const now = await this.host.api('GET', `${this.base}/list`, { query: { provider, use: 'chat' } });
    this.listHere(provider, now.ok ? now.data.options || [] : null);
  }
  /** The models found, in the window where they were asked for. */
  private listHere(provider: string, models: ChoiceModel[] | null) {
    this.updating = '';
    if (!models) { this.said = { ok: false, text: tr('The list was not updated. {0}', '') }; return; }
    const added = models.filter(m => !this.known.includes(m.value)).map(m => m.value);
    this.got = { name: provider, added, models: [...models].sort((a, b) => Number(added.includes(b.value)) - Number(added.includes(a.value))) };
    if (this.win?.kind !== 'service' || this.win.name !== provider) this.host.toast(added.length ? tr('{0} new models', added.length) : tr('No new model.'), 'success');
  }

  /** The seconds of what is being tried, so a slow answer does not look like a stuck window. */
  private ticking?: ReturnType<typeof setInterval>;
  private count() {
    clearInterval(this.ticking);
    this.secs = 0;
    const from = Date.now();
    this.ticking = setInterval(() => {
      this.secs = Math.round((Date.now() - from) / 1000);
      if (!this.busy && !this.updating) clearInterval(this.ticking);
    }, 1000);
  }

  // ── the jobs ───────────────────────────────────────────────────────────
  private get row() { return this.rows?.find(r => r.id === this.open); }
  private can(s: ChoiceService, use: string) { return s.ready && (!s.uses || s.uses.includes(use)); }

  private need(row: ChoiceRow) { for (const s of this.services.filter(x => this.can(x, row.use))) void this.loadModels(s.name, row.use); }

  /** Open the choice of a job: to add a model at the end, or (`step`) to put one in the place of that one. */
  private toggle(row: ChoiceRow, step = '', library = false) {
    const same = this.open === row.id && this.swap === step && !library;
    this.open = same ? '' : row.id; this.swap = same ? '' : step;
    this.source = ''; this.find = ''; this.marks = []; this.all = false; this.tune = ''; this.library = library; this.uses = false;
    if (same) return;
    // The models of a computer change on their own: one downloaded from another job is offered here too.
    const mine = this.services.filter(s => s.local).map(s => `${s.name}|${row.use}`);
    this.models = Object.fromEntries(Object.entries(this.models).filter(([k]) => !mine.includes(k)));
    this.need(row);
    void this.reveal();
  }

  /** The opened choice comes into sight when it opens below the window's edge (always, on a phone). */
  private async reveal() {
    await this.updateComplete;
    const box = this.renderRoot.querySelector('.in');
    if (box && box.getBoundingClientRect().top > innerHeight * .5) box.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }

  /** What a model of the list cannot do now, in one sentence ('' = it answers). */
  private why(s: ChoiceStep): string {
    if (s.busy) return tr('The graphics card is being used by {0}.', s.busy);
    if (s.own_limit) return tr('At the limit you set, back {0}.', when(s.exhausted_until));
    if (s.exhausted_until) return tr('Paused, back {0}.', when(s.exhausted_until));
    if (!s.available && this.setup && this.toDownload(s)) return tr('I download it when you go on.');
    if (!s.available && this.toDownload(s)) return tr('It is not on that computer yet.');
    return s.available ? '' : tr('Skipped: {0}', s.detail);
  }

  /** It is missing only because nobody downloaded it on that computer yet. */
  private toDownload(s: ChoiceStep) { return this.services.some(x => x.name === s.provider && x.type === 'ollama' && x.ready); }

  /** The first of the list does not answer: who does it now, or the way out when nobody can. */
  private now(row: ChoiceRow) {
    const s = row.steps.find(x => !this.why(x)), svc = this.services.find(x => x.name === row.steps[0].provider);
    if (s) return html`<span class="off">${tr('Now {0} answers', s.model_label)}</span>`;
    const keyless = svc && !svc.ready;
    if (row.steps.length < 2 && !keyless) return nothing;
    return html`<span class="off">${row.steps.length > 1 ? tr('None of these can answer now.') : nothing} ${keyless ? html`<button class="link" data-dense @click=${() => this.show(svc.name)}>${tr('Settings of {0}', svc.label)}</button>` : nothing}</span>`;
  }

  /** A job: what it is, its list with order and removal always in sight, and «Add a model», the only thing that opens. */
  private job(row: ChoiceRow) {
    const open = this.open === row.id, first = row.steps[0];
    return html`<section class="job">
      <div class="top"><span class="ic"><hxk-icon name=${row.icon} size="21"></hxk-icon></span>
        <div class="t"><b>${row.label}</b><span>${row.help}</span></div>
        <div class="who">
          ${first ? repeat(row.steps, s => `${s.provider}|${s.model}`, (s, i) => this.stepLine(row, s, i)) : this.emptyPart(row)}
          ${first && this.why(first) ? this.now(row) : nothing}
          <button class="link plus" aria-expanded=${open} aria-label=${open ? tr('Close {0}', row.label) : `${this.words.add}: ${row.label}`}
            @click=${() => this.toggle(row, open ? this.swap : '')}><hxk-icon name=${open ? 'x' : 'plus'} size="16"></hxk-icon>${open ? tr('Close') : this.words.add}</button></div></div>
      ${open ? html`<div class="in">${this.picker(row)}${this.setup ? nothing : this.usesPart(row)}</div>` : nothing}</section>`;
  }

  /** An empty list says why and has the button that fills it. */
  private emptyPart(row: ChoiceRow) {
    const a = row.advice;
    const act = () => {
      if (!a) { this.connect(); return; }
      const step = this.stepOf(a, { model_label: a.model_label, provider_label: a.provider_label, available: a.here });
      void this.setSteps(row, [step]).then(ok => { if (ok && !a.here) void this.download(row, step); });
    };
    return html`<b class="none">${this.words.none}</b><span class="off">${a ? a.here ? tr('Nobody does this yet.') : tr('None of the connected services has one ready.') : tr('No connected service can do this.')}</span>
      <div style="margin:8px 0 2px"><hxk-button variant="primary" icon=${a ? a.here ? 'check' : 'download' : 'plus'} @click=${act}>${!a ? tr('Connect a service') : a.here ? tr('Use {0}', a.model_label) : tr('Download {0}', a.model_label)}</hxk-button></div>`;
  }

  private stepOf(at: { provider: string; model: string }, rest: Partial<ChoiceStep>): ChoiceStep {
    return { provider: at.provider, model: at.model, thinking: '', model_label: at.model, provider_label: '', available: true, detail: '', exhausted_until: '', ...rest };
  }

  private stepLine(row: ChoiceRow, s: ChoiceStep, i: number) {
    const key = `${s.provider}|${s.model}`, id = `${row.id}|${key}`, open = this.tune === id, last = row.steps.length - 1, why = this.why(s);
    const move = (to: number) => { const next = [...row.steps]; next.splice(i, 1); next.splice(to, 0, s); void this.setSteps(row, next); };
    const thinking = (value: string) => void this.setSteps(row, row.steps.map(x => x === s ? { ...s, thinking: value } : x));
    const pull = this.pull(s), said = this.tried(row, s.provider, s.model);
    return html`<div class="step"><div class="line"><span class="n">${i + 1}</span>
        <div class="m"><button class="name" title=${tr('Change')} aria-label=${tr('Change {0}', s.model_label)} aria-expanded=${this.open === row.id && this.swap === key}
          @click=${() => this.toggle(row, key)}><b>${s.model_label}</b><small>${[s.provider_label, s.thinking ? this.levels[s.thinking] : ''].filter(Boolean).join(' · ')}</small></button>${pull ? html`<span class="why" role="status">${downloadLine(pull)}
          ${canRetry(pull) ? html`<button class="link" data-dense @click=${() => this.download(row, s)}>${tr('Try again')}</button>` : nothing}</span>` : why ? html`<span class="why">${why}
          ${s.busy || s.own_limit ? nothing : s.exhausted_until ? html`<button class="link" data-dense @click=${() => this.retry(s)}>${tr('Try again now')}</button>`
            : this.toDownload(s) ? html`<button class="link" data-dense @click=${() => this.download(row, s)}>${tr('Download it')}</button>` : nothing}</span>` : nothing}${said ? html`<span class="tried" role="status">${said}</span>` : nothing}</div>
        <div class="acts">${s.available ? this.trial(row, s.provider, s.model, s.model_label) : nothing}
          <button class="i" aria-label=${tr('Settings of {0}', s.model_label)} aria-expanded=${open} @click=${() => { this.tune = open ? '' : id; }}><hxk-icon name="settings"></hxk-icon></button>
          ${last ? html`<button class="i" aria-label=${tr('Move {0} up', s.model_label)} ?disabled=${!i} @click=${() => move(i - 1)}><hxk-icon name="chevron-up"></hxk-icon></button>
          <button class="i down" aria-label=${tr('Move {0} down', s.model_label)} ?disabled=${i === last} @click=${() => move(i + 1)}><hxk-icon name="chevron-down"></hxk-icon></button>` : nothing}
          <button class="i" aria-label=${tr('Remove {0}', s.model_label)} @click=${() => this.removeStep(row, s)}><hxk-icon name="x"></hxk-icon></button></div></div>
      ${open ? html`<div class="tune">
        ${s.levels?.length ? html`<span id="lv">${tr('How much it thinks')}</span>
          <div class="chips" style="margin:0" role="group" aria-labelledby="lv">${['', ...s.levels].map(v =>
            html`<button class="chip" aria-pressed=${s.thinking === v} @click=${() => thinking(v)}>${v ? this.levels[v] || v : tr('Automatic')}</button>`)}</div>` : nothing}
        ${this.services.some(x => x.name === s.provider) ? html`<button class="link" @click=${() => this.show(s.provider)}>${tr('Settings of {0}', s.provider_label)}</button>` : nothing}
      </div>` : nothing}</div>`;
  }

  /** Two taps on a cross remove one thing: what comes under the finger after the first is another one. */
  private cut = 0;
  private twice(): boolean { const again = performance.now() - this.cut < 600; this.cut = performance.now(); return again; }

  private removeStep(row: ChoiceRow, s: ChoiceStep) {
    if (this.twice()) return;
    if (row.steps.length < 2) { this.host.toast(tr('At least one model is needed: add another one first.'), 'warning'); return; }
    const old = row.steps;
    if (this.open === row.id) { this.open = ''; this.swap = ''; }
    void this.setSteps(row, old.filter(x => x !== s)).then(ok => { if (ok) this.host.toast(tr('{0} removed', s.model_label), 'neutral',
      { label: tr('Undo'), run: () => void this.setSteps(row, old) }); });
  }

  private async retry(s: ChoiceStep) {
    await this.host.api('POST', `${this.base}/quota/reset`, { query: { provider: s.provider, model: s.model } });
    void this.load();
  }

  /** A model of the list that is not on that computer yet. */
  private async download(row: ChoiceRow, s: ChoiceStep) {
    const r = await this.fetchAgain(row, s);
    if (!r.ok) { this.host.toast(r.error || tr('Error'), 'danger'); return; }
    this.host.toast(tr('Download started: I use it as soon as it is here.'), 'success');
    void this.follow();
  }

  /** The downloads of the models of the lists, read again every two seconds while one is on its way. */
  private following?: ReturnType<typeof setTimeout>;
  private async follow() {
    clearTimeout(this.following);
    const r = await this.host.api('GET', `${this.base}/library/downloads`, { optional: true });
    const was = this.pulls.filter(moving).map(p => p.id);
    if (r.ok) this.pulls = r.data.downloads || [];
    if (was.some(id => this.pulls.find(p => p.id === id)?.state === 'done')) void this.load();
    if (this.isConnected && this.pulls.some(moving)) this.following = setTimeout(() => void this.follow(), 2000);
  }
  private pull(s: ChoiceStep): Pull | undefined {
    const id = s.pull !== undefined ? s.pull : s.provider === 'ollama' ? `ollama:${s.model}` : `ollama@${s.provider}:${s.model}`;
    return id ? this.pulls.find(p => p.id === id && p.state !== 'done') : undefined;
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.following); clearInterval(this.ticking); }

  private picker(row: ChoiceRow) {
    const words = this.find.trim().toLowerCase().split(/\s+/).filter(Boolean), able = this.services.filter(s => this.can(s, row.use));
    const from = able.filter(s => !this.source || s.name === this.source), swap = row.steps.find(s => `${s.provider}|${s.model}` === this.swap);
    const loading = from.some(s => !this.models[`${s.name}|${row.use}`]);
    const free = from.map(s => (this.models[`${s.name}|${row.use}`] || []).map(m => ({ s, m })).filter(({ m }) => !row.steps.some(x => x.provider === s.name && x.model === m.value)));
    const at: Record<string, number> = {};      // «Woman, Man» before «Calm, Warm…», as each voice says them
    for (const { m } of free.flat()) m.tags?.forEach((t, i) => { at[t] = Math.max(at[t] ?? 0, i); });
    const marks = Object.keys(at).sort((a, b) => at[a] - at[b]);
    const lists = free.map(l => l.filter(({ s, m }) => this.marks.every(t => m.tags?.includes(t)) && words.every(w => `${m.label} ${m.value} ${m.note || ''} ${s.label}`.toLowerCase().includes(w))));
    // «All»: the first of each service in turn, so every service is seen at once.
    const cands: { s: ChoiceService; m: ChoiceModel }[] = [];
    for (let i = 0; i < Math.max(0, ...lists.map(l => l.length)); i++) for (const l of lists) if (l[i]) cands.push(l[i]);
    const asked = words.length || this.marks.length, best = cands.filter(c => c.m.best);
    const shown = loading ? [] : this.all || asked ? cands : (marks.length && best.length ? best : cands).slice(0, FEW);   // whole lists only: nothing moves under the finger
    const pc = this.libraryOf(row.use).filter(s => !this.source || s.name === this.source), left = from.filter(s => s.left);
    const chip = (id: string, label: string) => html`<button class="chip" aria-pressed=${this.source === id}
      @click=${() => { this.source = id; this.all = false; this.marks = []; }}>${label}</button>`;
    return html`${swap ? html`<b class="small">${tr('In the place of {0}', swap.model_label)}</b>` : nothing}
      <div class="chips">${chip('', tr('pl::All'))}${able.map(s => chip(s.name, s.label))}
        <button class="chip new" @click=${() => this.connect()}>${tr('+ Connect')}</button></div>
      ${marks.length > 1 ? html`<div class="chips" role="group" aria-label=${tr('What kind')}>${marks.map(t => html`<button class="chip" aria-pressed=${this.marks.includes(t)}
        @click=${() => { this.marks = this.marks.includes(t) ? this.marks.filter(x => x !== t) : [...this.marks, t]; }}>${t}</button>`)}</div>` : nothing}
      ${cands.length > FEW || words.length ? html`<input class="find" type="search" .value=${this.find} placeholder=${this.words.search} aria-label=${this.words.search}
        @input=${(e: any) => { this.find = e.target.value; }}>` : nothing}
      ${left.map(s => html`<span class="small muted">${s.label}: ${s.left}</span>`)}
      <div class="cands">${repeat(shown, ({ s, m }) => `${s.name}|${m.value}`, ({ s, m }) => { const said = this.tried(row, s.name, m.value); return html`<div class="cand"><div class="line"><div class="m"><b>${m.label}</b>
          <small>${[s.label, m.note].filter(Boolean).join(' · ')}</small>${said ? html`<span class="tried" role="status">${said}</span>` : nothing}</div>${this.trial(row, s.name, m.value, m.label)}
        <hxk-button aria-label=${swap ? tr('Use {0}', m.label) : tr('Add {0}', m.label)} @click=${() => this.takeIt(row, s, m)}>${swap ? tr('Use') : tr('Add')}</hxk-button></div></div>`; })}</div>
      ${loading ? html`<span class="small muted">${tr('Reading the models…')}</span>`
        : !cands.length ? html`<span class="small muted">${asked ? tr('Nothing like this: take away a word or a filter.') : able.length ? tr('No other model here.') : tr('No connected service can do this.')}</span>` : nothing}
      <div class="foot">
        ${shown.length < cands.length ? html`<button class="link" @click=${() => { this.all = true; }}>${tr('Show all ({0})', cands.length)}</button>` : nothing}
        ${pc.length ? html`<button class="link" aria-expanded=${this.library} @click=${() => { this.library = !this.library; }}>${this.library ? tr('Close the search') : this.words.more}</button>` : nothing}</div>
      ${this.library && pc.length ? html`<hxk-models box .host=${this.host} use=${row.use} .targets=${pc.map(s => ({ provider: s.name, label: s.label }))}
        @pick=${(e: CustomEvent) => this.adopt(row.id, e.detail)}></hxk-models>` : nothing}`;
  }

  /** The model chosen goes at the end of the list, or in the place of the one tapped; the choice closes. */
  private async takeIt(row: ChoiceRow, s: ChoiceService, m: ChoiceModel, here = true) {
    const step = this.stepOf({ provider: s.name, model: m.value }, { model_label: m.label, provider_label: s.label, available: here });
    const at = row.steps.findIndex(x => `${x.provider}|${x.model}` === this.swap);
    this.open = ''; this.swap = '';
    const ok = await this.setSteps(row, at < 0 ? [...row.steps, step] : row.steps.map((x, i) => i === at ? step : x));
    if (ok) this.host.toast(at < 0 ? tr('{0} added', m.label) : tr('{0} is in its place', m.label), 'success');
    void this.follow();
  }

  /** A model chosen from the search of new ones: it arrives on its row, where its download is followed. */
  private adopt(id: string, pick: { provider: string; model: string }) {
    const row = this.rows?.find(r => r.id === id), s = this.services.find(x => x.name === pick.provider);
    if (!row || !s) return;
    if (row.steps.some(x => x.provider === pick.provider && x.model === pick.model)) { this.open = ''; this.swap = ''; void this.follow(); return; }
    void this.takeIt(row, s, { value: pick.model, label: pick.model }, false);
  }

  /** What this list is used for; one use can have a list of its own. */
  private usesPart(row: ChoiceRow) {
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
  }

  private async drop(row: ChoiceRow) { if (this.twice()) return; if (await this.send('DELETE', `choice/${encodeURIComponent(row.id)}`)) this.open = ''; }

  // ── the services ───────────────────────────────────────────────────────
  /** On the page: what answers, has a key or is in a list. The rest waits in «Connect». */
  private inHome(s: ChoiceService) {
    return s.saved && (s.ready || s.key_set || !!this.rows?.some(r => r.steps.some(x => x.provider === s.name)));
  }

  private servicesPart() {
    return html`<div><h2>${tr('Connected services')}</h2><p class="sub">${this.words.services}</p></div>
      <div class="box">${this.services.filter(s => this.inHome(s)).map(s => html`<div class="svc ${this.fresh === s.name ? 'fresh' : ''}">
          <span class="ic"><hxk-icon name=${s.local ? 'laptop' : 'cloud'} size="18"></hxk-icon></span>
          <div class="t"><b>${s.label}</b><span class=${s.ready ? '' : 'off'}>${s.ready ? [this.stateOf(s), s.left].filter(Boolean).join(' · ') : s.detail}</span></div>
          <div class="acts">${s.ready ? this.pill(s) : nothing}<button class="i" aria-label=${tr('Settings of {0}', s.label)} @click=${() => this.show(s.name)}><hxk-icon name="settings"></hxk-icon></button>
            <button class="i" aria-label=${tr('Remove {0}', s.label)} @click=${() => this.removeService(s)}><hxk-icon name="x"></hxk-icon></button></div></div>`)}
        <button class="link plus last" @click=${() => this.connect()}><hxk-icon name="plus" size="16"></hxk-icon>${tr('Connect another service')}</button></div>`;
  }

  private stateOf(s: ChoiceService): string {
    if (s.paused?.kind === 'busy') return tr('The graphics card is being used by {0}.', s.paused.who || '');
    if (s.paused?.kind) return s.paused.kind === 'limit' ? tr('At the limit you set, back {0}.', when(s.paused.back || '')) : tr('Finished for now, back {0}.', when(s.paused.back || ''));
    return s.needs === '' ? tr('On this computer') : s.local ? tr('On your computers') : s.type === 'claude_cli' ? tr('Subscription') : s.free ? tr('It has a free part') : tr('Pay as you go');
  }

  /** A service that has finished its day is a normal day: grey, never a warning. */
  private pill(s: ChoiceService) {
    const k = s.paused?.kind;
    return html`<span class="pill ${k === 'busy' ? 'busy' : k ? '' : 'on'}">${k === 'busy' ? tr('Card in use') : k ? tr('Resting') : tr('alt::Ready')}</span>`;
  }

  private async readRules(name: string) {
    const r = await this.host.api('GET', `${this.base}/services/${encodeURIComponent(name)}/rules`);
    if (r.ok && this.win?.kind === 'service' && this.win.name === name) this.rules = r.data.rules?.kind ? r.data.rules : null;
  }

  private async saveRules(name: string, body: any) {
    await this.send('PUT', `services/${encodeURIComponent(name)}/rules`, body);
    await this.readRules(name);
  }

  /** The same part for every service: its limits, or what to do when its graphics card is taken. */
  private rulesPart(s: ChoiceService) {
    const r = this.rules;
    if (!s.ready || !r) return nothing;
    if (r.kind === 'local') return html`<div class="rules"><b id="busy">${tr('If another program uses the graphics card')}</b>
      <div role="radiogroup" aria-labelledby="busy">${[['next', tr('Go to the next service')], ['wait', tr('Wait until it is free')], ['force', tr('Use it anyway')]].map(([v, l]) => html`<label class="opt"><input type="radio" name="busy" .checked=${r.busy === v} @change=${() => this.saveRules(s.name, { busy: v })}>${l}</label>`)}</div>
      <div><b class="small">${tr('For the work I do on my own')}</b><div class="small muted">${tr('I always wait for the models you chose.')}</div></div>
      <span class="small muted">${r.taken_by ? tr('Now it is being used by {0}.', r.taken_by) : r.card_known ? tr('Now it is free.') : tr('I cannot see the graphics card of that computer: Atlas must be on there.')} ${r.note}</span></div>`;
    return html`<div class="rules">${r.windows.length ? html`<hxk-limits .windows=${r.windows} @limit-change=${(e: CustomEvent) => this.saveRules(s.name, { limits: e.detail })}></hxk-limits>` : html`<span class="small muted">${tr('The limits are here once one of its models is in a list.')}</span>`}
      ${r.balance ? html`<div class="lim"><b>${tr('Credit left')}</b><b>${r.balance}</b></div>` : nothing}
      <span class="small muted">${r.note}</span></div>`;
  }

  private blank() { this.form = { ...EMPTY }; this.said = null; this.sentKey = ''; this.rules = null; this.got = null; }      // empties: another window opens

  private show(name: string) {
    const s = this.services.find(x => x.name === name);
    this.blank();
    this.form = { ...EMPTY, label: s?.saved ? s.label : '', url: s?.saved ? s.url : '', options: Object.fromEntries((s?.options || []).map(o => [o.key, o.value])) };
    this.win = { kind: 'service', name };
    if (s?.ready) void this.readRules(name);
  }

  private connect() {
    this.blank();
    this.win = { kind: 'connect' };
    this.found = null; void this.search('');
  }

  private async search(hosts: string) {
    this.busy = 'search'; this.count();
    const r = await this.host.api('GET', `${this.base}/found`, { query: hosts ? { hosts } : {} });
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
  private secret(s: ChoiceService | null, label: string) {
    const key = this.form.key.trim(), tried = !!key && key === this.sentKey;
    const result = this.busy === 'save' || this.busy === 'try' ? 'busy' : tried && this.said ? (this.said.ok ? 'ok' : 'bad') : '';
    return html`<hxk-secret label=${label} .value=${this.form.key} saved=${s ? s.key_hint || (s.key_set ? '•' : '') : ''} ?removable=${!!s?.key_set && s.needs !== 'code'}
      result=${result} note=${result === 'busy' ? this.trying() : result ? this.said!.text : ''} @change=${(e: CustomEvent) => { this.form = { ...this.form, key: String(e.detail || '') }; }}
      @enter=${() => { if (s && key && !tried) void this.saveService(s, s.name); }} @remove=${() => { if (s) void this.removeKey(s); }}></hxk-secret>`;
  }
  private trying(): string { return this.busy === 'save' ? tr('Saving…') : this.secs > 2 ? tr('Trying, {0} seconds…', this.secs) : tr('Trying…'); }
  /** The last key sent from this window: until another is typed there is nothing to save. */
  private sentKey = '';

  private changedOptions(s: ChoiceService | null): Record<string, unknown> | null {
    const diff = (s?.options || []).filter(o => this.form.options[o.key] !== o.value && this.form.options[o.key] !== null);
    return diff.length ? Object.fromEntries(diff.map(o => [o.key, this.form.options[o.key]])) : null;
  }

  /** Name, address, settings and key of a service saved together, then one try: if it works the window has done its job. */
  private async saveService(s: ChoiceService | null, name: string, typed = this.form.key.trim()) {
    const f = this.form, options = this.changedOptions(s);
    this.busy = 'save'; this.said = null; this.got = null; this.count();
    const changed = !s?.saved || f.label !== s.label || f.url !== s.url || !!options;
    let ok = !changed || await this.send('PUT', `services/${encodeURIComponent(name)}`, { label: s && f.label === s.label ? '' : f.label, url: f.url, type: f.kind, ...(options ? { options } : {}) });
    if (ok && !s) { await this.load(); this.win = { kind: 'service', name }; }      // it is there now: a refused key is corrected on its own window
    if (ok && typed && typed !== this.sentKey) {
      this.sentKey = typed;
      const r = await this.host.api('POST', `${this.base}/providers/${encodeURIComponent(name)}/key`, { body: { key: typed } });
      ok = r.ok;
      if (!r.ok) this.said = { ok: false, text: r.data?.detail || r.error || tr('Not saved') };
    }
    if (ok) {
      if (this.win) this.win = { kind: 'service', name };
      await this.tryService(name, true);
    }
    this.busy = '';
  }

  /** One try of a service. `saved`: it follows a save, so a good answer closes the window and marks the row. */
  private async tryService(name: string, saved = false) {
    this.busy = 'try'; this.said = null; this.got = null; this.count();
    const r = await this.host.api('POST', `${this.base}/services/${encodeURIComponent(name)}/test`), took = this.secs;
    const ok = r.ok && !!r.data.ok, plain = ok && !r.data.limited && !r.data.empty;
    await this.load();
    this.forget(name);
    this.busy = '';
    this.said = { ok, empty: ok && !!r.data.empty, text: !r.ok ? r.error || tr('Not available right now') : !plain ? r.data.detail : took > 2 ? tr('It answers, in {0} seconds.', took) : tr('It answers.') };
    if (!ok) { if (!this.win) this.host.toast(this.said.text, 'danger'); return; }
    if (!saved || this.said.empty) { void this.readRules(name); return; }
    this.host.toast(plain ? tr('{0}: saved, and it works', this.services.find(s => s.name === name)?.label || name) : r.data.detail, plain ? 'success' : 'info');
    this.win = null; this.fresh = name;
    window.setTimeout(() => { if (this.fresh === name) this.fresh = ''; }, 5000);
  }

  private async removeKey(s: ChoiceService) {
    if (!(await this.host.confirm(tr('Remove the key?'), tr('Without it this service is skipped: the next model of each list answers.'), { label: tr('Remove the key'), danger: true }))) return;
    const r = await this.host.api('POST', `${this.base}/providers/${encodeURIComponent(s.name)}/key`, { body: { key: '' } });
    if (!r.ok) this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger');
    else { this.form = { ...this.form, key: '' }; this.sentKey = ''; }      // empties: its owner removed it
    this.said = null;
    void this.load();
  }

  private async removeService(s: ChoiceService) {
    if (this.twice() || !(await this.host.confirm(tr('Remove {0}?', s.label), tr('Its models leave every list. You can connect it again when you want.'), { label: tr('alt::Remove'), danger: true }))) return;
    if (!(await this.send('DELETE', `services/${encodeURIComponent(s.name)}`))) return;
    this.win = null;
    this.host.toast(tr('{0} removed', s.label), 'success');
  }

  /** A program that has no model yet: straight to the search of the ones to download. */
  private firstModel() {
    const row = this.rows?.find(r => !r.steps.some(s => s.available) && this.libraryOf(r.use).length) || this.rows?.find(r => this.libraryOf(r.use).length);
    this.win = null;
    if (row) { this.open = ''; this.toggle(row, '', true); }
  }

  private dialog() {
    const w = this.win;
    const s = w?.kind === 'service' ? this.services.find(x => x.name === w.name) : undefined;
    return html`<hxk-dialog ?open=${!!w && (w.kind === 'connect' || !!s)} heading=${w?.kind === 'connect' ? tr('Connect a service or a computer') : s?.label || ''} @close=${() => { this.win = null; }}>
      ${w?.kind === 'connect' ? this.connectForm() : s ? this.serviceForm(s) : nothing}</hxk-dialog>`;
  }

  /** Where the key is made and what to choose there: open until there is a key. */
  private keyHelp(s: ChoiceService) {
    const link = s.key_link ? html`<a class="small" href=${s.key_link} target="_blank" rel="noopener">${tr('Open the page of the keys')}</a>` : nothing;
    return s.key_steps?.length ? html`<details ?open=${!s.key_set}><summary>${tr('How to get the key')}</summary>
      ${s.key_link ? html`<a class="go" href=${s.key_link} target="_blank" rel="noopener">${tr('Open the page of the keys')} <hxk-icon name="external" size="14"></hxk-icon></a>` : nothing}
      <ol class="how">${s.key_steps.map(t => html`<li>${t}</li>`)}</ol></details>` : link;
  }

  /** What «Update the list» found, the new ones first. */
  private gotPart(g: { models: ChoiceModel[]; added: string[] }) {
    return html`<div class="col" style="gap:6px"><span class="say ok" role="status">${g.added.length ? tr('{0} models, {1} new.', g.models.length, g.added.length) : tr('{0} models, no new one.', g.models.length)}</span>
      <div class="got">${g.models.map(m => html`<div><span class="m">${m.label}</span>${g.added.length && g.added.includes(m.value) ? html`<hxk-badge tone="success">${tr('New')}</hxk-badge>` : nothing}</div>`)}</div></div>`;
  }

  private serviceForm(s: ChoiceService) {
    const local = s.local || s.needs === 'address';
    const key = this.form.key.trim(), typed = (!!key && key !== this.sentKey) || !!this.changedOptions(s) || (s.saved && (this.form.label !== s.label || this.form.url !== s.url));
    const beside = !!key && (s.needs !== 'address' || s.type === 'openai') && (!!this.busy || key === this.sentKey);      // the result is already next to the key
    return html`<div class="form">
      ${s.needs === 'code' ? html`<div class="col" style="gap:4px">
          ${this.secret(s, tr('Code of your subscription'))}
          <span class="small muted">${tr('On a computer with Claude Code write «claude setup-token», sign in, and paste here the code it gives you.')}</span></div>`
        : s.needs === 'key' ? html`<div class="col" style="gap:4px">
          ${this.secret(s, tr('Key'))}
          ${this.keyHelp(s)}</div>` : nothing}
      ${s.needs === 'address' && s.type === 'openai' ? this.secret(s, s.key_set ? tr('Key') : tr('Key (if it needs one)')) : nothing}
      ${s.saved ? this.field('label', tr('Name')) : nothing}
      ${s.saved && s.type !== 'claude_cli' && (local || s.type === 'openai') ? this.field('url', tr('Address'), { placeholder: 'http://…' }) : nothing}
      ${s.saved && s.options?.length ? html`<details><summary>${tr('Finer settings')}</summary>${s.options.map(o => html`<hxk-field label=${o.label} type=${o.type || 'text'} unit=${o.unit || ''} help=${o.help || ''} .options=${o.options || []} .value=${this.form.options[o.key] as any}
        @change=${(e: CustomEvent) => { this.form = { ...this.form, options: { ...this.form.options, [o.key]: e.detail } }; }}></hxk-field>`)}</details>` : nothing}
      ${s.note ? html`<span class="small muted">${s.note}</span>` : nothing}
      ${beside && !this.said?.empty ? nothing : this.said ? html`<div class="say ${this.said.ok ? 'ok' : 'ko'}" role="status">${this.said.text}</div>
          ${this.said.empty ? html`<div><hxk-button variant="primary" icon="download" @click=${() => this.firstModel()}>${tr('Choose a model to download')}</hxk-button></div>` : nothing}`
        : this.busy ? html`<div class="say muted" role="status">${this.trying()}</div>` : s.saved && !s.ready ? html`<div class="say muted">${s.detail}</div>` : nothing}
      <div class="row wrap">
        <hxk-button variant="primary" ?disabled=${!typed} ?loading=${this.busy === 'save'} @click=${() => this.saveService(s, s.name)}>${tr('Save and try')}</hxk-button>
        ${s.saved ? html`<hxk-button ?disabled=${!!this.busy} ?loading=${this.busy === 'try' && !typed} @click=${() => this.tryService(s.name)}>${tr('Try it')}</hxk-button>` : nothing}
        ${s.lists && s.ready ? html`<hxk-button ?disabled=${this.updating === s.name} @click=${() => this.updateList(s.name)}>${this.updating === s.name ? tr('Looking for new models, {0} seconds…', this.secs) : tr('Update the list of models')}</hxk-button>` : nothing}
      </div>
      ${this.got?.name === s.name ? this.gotPart(this.got) : nothing}
      ${this.rulesPart(s)}
      ${s.saved ? html`<div class="foot">
        <button class="link" @click=${() => this.removeService(s)}>${tr('Remove this service')}</button></div>` : nothing}
    </div>`;
  }

  private connectForm() {
    const clouds = this.services.filter(s => !s.local && !this.inHome(s)).sort((a, b) => Number(b.free) - Number(a.free));
    const off = this.services.filter(s => s.local && !this.inHome(s) && s.needs === ''), rest = this.programs.filter(p => !p.configured);
    const fresh = (this.found || []).filter(f => !f.configured);
    const pick = (icon: string, title: string, sub: string, act: () => void, free = false) => html`<button class="pick" @click=${act}><hxk-icon name=${icon} size="19"></hxk-icon>
      <span class="m"><b>${title}</b>${free ? html` <hxk-badge tone="success">${tr('alt::Free')}</hxk-badge>` : nothing}<small>${sub}</small></span><hxk-icon name="chevron-right"></hxk-icon></button>`;
    return html`<div class="form">
      ${clouds.length ? html`<h3>${tr('Cloud')}</h3>${clouds.map(s => pick('cloud', s.label, s.needs === 'code' ? tr('With your subscription, nothing more to pay') : tr('With a key'), () => this.show(s.name), s.free))}` : nothing}
      <h3>${tr('Local')}</h3>
      ${this.found === null ? html`<span class="small muted">${tr('Looking on this computer…')}</span>`
        : fresh.map(f => pick('laptop', f.label, f.locked ? tr('It wants its key') : tr('{0} models', f.models), () => { this.form = { ...this.form, label: f.label, url: f.url, kind: f.type }; void this.saveService(null, f.name, ''); }))}
      ${off.map(s => pick('laptop', s.label, s.note || s.detail, () => { this.form = { ...EMPTY, label: s.label }; void this.saveService(s, s.name, ''); }))}
      ${this.found !== null && rest.length ? html`<span class="small muted">${fresh.length ? tr('To install, free. Then open it and search again:') : tr('None found on this computer. Install one, open it and search again: they are free.')}</span>
        ${rest.map(p => html`<a class="pick" href=${p.site} target="_blank" rel="noopener"><hxk-icon name="download" size="19"></hxk-icon>
          <span class="m"><b>${p.label}</b><small>${p.note || this.about(p.name)}</small></span><hxk-icon name="external"></hxk-icon></a>`)}
        <div><hxk-button ?loading=${this.busy === 'search'} @click=${() => this.again()}>${tr('Search again')}</hxk-button></div>` : nothing}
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
    if (this.form.url.trim().startsWith('tcp://')) this.form = { ...this.form, kind: 'wyoming' };
    void this.saveService(null, name);
  }

  // ── the page ───────────────────────────────────────────────────────────
  protected body() {
    if (this.error) return html`<hxk-state kind="error" text=${this.error} @retry=${() => this.load()}></hxk-state>`;
    if (!this.rows) return html`<hxk-state kind="loading"></hxk-state>`;
    const jobs = html`<div class="box">${this.rows.filter(r => this.only ? r.id === this.only : r.job || !this.setup).map(r => this.job(r))}</div>`;
    return this.setup ? html`${this.servicesPart()}<div><h2>${this.words.setup}</h2><p class="sub">${tr('The arrows change the order, the cross removes.')}</p></div>${jobs}${this.dialog()}`
      : html`${jobs}${this.servicesPart()}${this.dialog()}`;
  }

  render() {
    if (this.setup) return html`<div class="col" style="gap:12px">${this.body()}</div>`;
    return html`<div class="page">
      <hxk-hero kicker=${this.words.kicker} heading=${this.words.title} sub=${this.words.sub}></hxk-hero>
      ${this.body()}
      <hxk-say placeholder=${this.words.example} .hints=${{ page: this.ctx?.id || '' }}></hxk-say></div>`;
  }
}
