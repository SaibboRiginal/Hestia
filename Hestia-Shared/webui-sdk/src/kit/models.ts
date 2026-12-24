/**
 * <hxk-models> — any local model, searched, measured and downloaded where it is chosen
 * (docs/work/2026-12-24-any-local-model; Marko 2026-12-24: «if I want to download a model, it must download it»).
 *
 * One element for the guided setup (Models, Memory, Listening, Voice), Brain → Models and Voice → Engines. It talks to
 * the module that owns the use, same doors: Oracle (`/api/ui/models/library…`) or Echo (`/api/voice/library…`): the recommended models first, then what the Ollama library and Hugging Face have for the
 * text typed. A row opens on its versions, each with its size and whether it suits the computer; «Download» starts there
 * and shows its progress, «Stop» gives it up.
 *
 * Properties: `host` (that module's host API), `use` ('chat' | 'embedding' | 'listen' | 'voice'), `targets` (the programs it can go to:
 * {provider, label, url?}), `query` (the text of the page's own search box), `box` (draw a search box here instead),
 * `chosen` ('provider|model' in use).
 * Events: `pick` (detail {provider, model}: chosen, downloading or already there), `done` (downloaded), `dropped`
 * (stopped or failed).
 */
import { LitElement, html, css, nothing } from 'lit';
import { kitStyles } from '../styles';
import { locale, tr } from '../i18n';
import type { HestiaHost } from '../types';

export interface ModelTarget { provider: string; label: string; url?: string; }
interface Found { name: string; text: string; use: string; sizes: string[]; source: string; exact?: boolean; tag?: string; }
interface Version { model: string; tag: string; size_gb: number; fit: '' | 'ok' | 'slow' | 'heavy' | 'disk'; }
interface Opened { busy?: boolean; error?: string; use?: string; all?: boolean; versions?: Version[]; }
interface Pull { id: string; what: string; state: string; size: number; done: number; eta_s?: number | null; error?: string; }

const FEW = 5;
const SOON = 450;      // ms after the last key before asking

export class HxkModels extends LitElement {
  static properties = { host: { attribute: false }, use: {}, targets: { attribute: false }, query: {}, box: { type: Boolean },
    chosen: {}, typed: { state: true }, target: { state: true }, rows: { state: true }, best: { state: true }, detail: { state: true },
    busy: { state: true }, open: { state: true }, opened: { state: true }, pulls: { state: true }, have: { state: true },
    all: { state: true }, starting: { state: true }, failed: { state: true } };
  declare host: HestiaHost; declare use: string; declare targets: ModelTarget[]; declare query: string; declare box: boolean;
  declare chosen: string; declare typed: string; declare target: number; declare rows: Found[] | null; declare best: Version[];
  declare detail: string; declare busy: boolean; declare open: string; declare opened: Record<string, Opened>;
  declare pulls: Pull[]; declare have: string[]; declare all: boolean; declare starting: string; declare failed: string;
  private wait: ReturnType<typeof setTimeout> | null = null;
  private clock: ReturnType<typeof setInterval> | null = null;
  private ask = 0;
  /** What was started from here: its end is told to the page. */
  private mine = new Map<string, { provider: string; model: string }>();

  static styles = [kitStyles, css`
    :host { display: block; }
    .box { display: flex; flex-direction: column; gap: 8px; }
    .search { width: 100%; box-sizing: border-box; padding: 9px 12px; border-radius: var(--radius-md); background: var(--surface); }
    h4 { margin: 6px 0 0; font-size: 13px; font-weight: 600; color: var(--text-2); }
    .m { border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); }
    .m.open { border-color: var(--border-strong); }
    .head { display: flex; gap: 10px; align-items: flex-start; width: 100%; padding: 11px 12px; border: 0; background: none; color: var(--text);
            text-align: left; cursor: pointer; font: inherit; }
    .head:focus-visible, .link:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); border-radius: var(--radius-md); }
    .ct { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
    .ct b { font-size: 14px; font-weight: 600; overflow-wrap: anywhere; }
    .ct small { font-size: 12px; color: var(--text-3); line-height: 1.4; overflow-wrap: anywhere; }
    .ct small.warn { color: var(--warning); }
    .ct small.err, p.err { color: var(--danger); }
    .v { display: flex; gap: 10px; align-items: center; padding: 9px 12px; border-top: 1px solid var(--border); }
    .m > .v:first-child { border-top: 0; }
    .meter { display: block; height: 4px; border-radius: var(--radius-full); background: var(--surface-3); overflow: hidden; margin-top: 4px; }
    .meter span { display: block; height: 100%; background: var(--accent); }
    p { margin: 0; font-size: 13px; color: var(--text-3); line-height: 1.45; }
    .in { padding: 0 12px 11px; }
    .link { align-self: flex-start; background: none; border: 0; padding: 4px 0; color: var(--accent); font: inherit; font-size: 13px; cursor: pointer; }
    .v .link { padding-left: 0; }
    select { width: 100%; }
    label.to { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--text-3); }
  `];

  constructor() {
    super();
    this.use = 'chat'; this.targets = []; this.query = ''; this.box = false; this.chosen = ''; this.typed = ''; this.target = 0;
    this.rows = null; this.best = []; this.detail = ''; this.busy = false; this.open = ''; this.opened = {}; this.pulls = [];
    this.have = []; this.all = false; this.starting = ''; this.failed = '';
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    if (this.wait) clearTimeout(this.wait);
    this.stopClock();
  }

  connectedCallback() { super.connectedCallback(); if (this.host && this.rows) void this.progress(); }

  updated(changed: Map<string, unknown>) {
    if (!this.host) return;
    if (changed.has('host') || changed.has('use')) { void this.look(); if (!this.speech) void this.installed(); void this.progress(); }
    else if (changed.has('query') || changed.has('typed') || (changed.has('box') && changed.get('box') !== undefined)) this.later();
    if (changed.has('targets') && this.target >= this.targets.length) this.target = 0;
  }

  private get to(): ModelTarget { return this.targets[this.target] || { provider: 'ollama', label: 'Ollama' }; }
  private get speech(): boolean { return this.use === 'listen' || this.use === 'voice'; }
  private get api(): string { return this.speech ? '/api/voice/library' : '/api/ui/models/library'; }
  private get text(): string { const t = (this.box ? this.typed : this.query || '').trim(); return t.length > 1 ? t : ''; }
  private where() { return { provider: this.to.provider, ...(this.to.url ? { url: this.to.url } : {}) }; }

  private later() {
    if (this.wait) clearTimeout(this.wait);
    this.wait = setTimeout(() => void this.look(), SOON);
  }

  /** Ask for the text of the box; an older answer that arrives late is thrown away. */
  private async look() {
    const n = ++this.ask;
    this.busy = true;
    const r = await this.host.api('GET', this.api, { query: { q: this.text, use: this.use, ...this.where() } });
    if (n !== this.ask) return;
    this.busy = false;
    this.all = false;
    this.opened = {};
    this.rows = r.ok ? r.data.models || [] : [];
    if (r.ok && r.data.installed) this.have = r.data.installed;
    this.best = r.ok ? r.data.recommended || [] : [];
    this.detail = r.ok ? r.data.detail || '' : r.error || tr('Not available right now');
    const exact = this.rows!.find(m => m.exact);
    this.open = '';
    if (exact) void this.toggle(exact);          // a whole name was typed: its versions at once
  }

  private async installed() {
    if (this.speech) {
      const r = await this.host.api('GET', this.api, { query: { q: this.text, use: this.use } });
      if (r.ok) this.have = r.data.installed || [];
      return;
    }
    const r = await this.host.api('GET', '/api/ui/models/list', { query: { provider: this.to.provider } });
    this.have = r.ok ? r.data.models || [] : [];     // a program not linked yet: nothing known, nothing said
  }

  private async toggle(m: Found) {
    if (this.open === m.name) { this.open = ''; return; }
    this.open = m.name;
    if (this.opened[m.name]?.versions) return;
    this.opened = { ...this.opened, [m.name]: { busy: true } };
    const r = await this.host.api('GET', `${this.api}/versions`,
      { query: { name: m.tag ? `${m.name}:${m.tag}` : m.name, use: this.use, ...this.where() } });
    this.opened = { ...this.opened, [m.name]: r.ok ? { versions: r.data.versions || [], use: r.data.use }
      : { error: r.data?.detail || r.error || tr('Not available right now') } };
  }

  // ── download ──
  private async start(v: Version) {
    const to = this.to;
    this.failed = '';
    if (this.has(v.model)) { this.tell('pick', { provider: to.provider, model: v.model }); return; }
    this.starting = v.model;
    const r = await this.host.api('POST', `${this.api}/downloads`, { body: { model: v.model, use: this.use, ...this.where() } });
    this.starting = '';
    if (!r.ok) { this.failed = r.data?.detail || r.error || tr('Failed: try again.'); return; }
    const d = r.data?.download || {};
    this.tell('pick', { provider: to.provider, model: v.model });
    if (d.state === 'done') { this.tell('done', { provider: to.provider, model: v.model }); void this.installed(); return; }
    this.mine.set(d.id, { provider: to.provider, model: v.model });
    await this.progress();
  }

  private async stop(p: Pull) {
    const r = await this.host.api('POST', `${this.api}/downloads/cancel`, { body: { id: p.id } });
    if (!r.ok) { this.failed = r.data?.detail || r.error || tr('Failed: try again.'); return; }
    const mine = this.mine.get(p.id);
    this.mine.delete(p.id);
    if (mine) this.tell('dropped', mine);
    await this.progress();
  }

  /** Read the downloads, then again every two seconds while one is running. */
  private async progress() {
    const r = await this.host.api('GET', `${this.api}/downloads`);
    if (r.ok) this.pulls = r.data.downloads || [];
    for (const [id, what] of [...this.mine]) {
      const p = this.pulls.find(x => x.id === id);
      if (!r.ok || (p && ['queued', 'running', 'paused'].includes(p.state))) continue;
      this.mine.delete(id);
      if (p?.state === 'done') { void this.installed(); this.tell('done', what); }
      else { this.failed = p?.error || tr('The download stopped.'); this.tell('dropped', what); }
    }
    const running = this.mine.size > 0 || this.pulls.some(p => ['queued', 'running'].includes(p.state));
    if (running && !this.clock && this.isConnected) this.clock = setInterval(() => void this.progress(), 2000);
    if (!running) this.stopClock();
  }
  private stopClock() { if (this.clock) { clearInterval(this.clock); this.clock = null; } }

  private tell(name: string, detail: { provider: string; model: string }) {
    this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
  }

  // ── what a version says ──
  private has(model: string): boolean {
    const m = model.toLowerCase();
    return this.have.some(h => h.toLowerCase() === m || h.toLowerCase() === `${m}:latest`);
  }
  private pullOf(model: string): Pull | undefined {
    const id = this.speech ? `library:${model}` : this.to.provider === 'ollama' ? `ollama:${model}` : `ollama@${this.to.provider}:${model}`;
    return this.pulls.find(p => p.id === id && ['queued', 'running', 'paused'].includes(p.state));
  }
  private gb(n: number): string {
    return n < 0.1 ? `${Math.max(1, Math.round(n * 1000)).toLocaleString(locale())} MB`
      : `${n.toLocaleString(locale(), { maximumFractionDigits: n < 10 ? 1 : 0 })} GB`;
  }
  private fitText(v: Version): string {
    return v.fit === 'ok' ? tr('suits this computer') : v.fit === 'slow' ? tr('bigger than the graphics card: slower')
      : v.fit === 'heavy' ? tr('too heavy for the memory of this computer') : v.fit === 'disk' ? tr('there is not enough space on the disk') : '';
  }

  private version(v: Version, title: string, note = '') {
    const p = this.pullOf(v.model) || this.pulls.find(x => title === x.what && ['queued', 'running'].includes(x.state));
    const here = this.has(v.model);
    const on = this.chosen === `${this.to.provider}|${v.model}`;
    const pct = p?.size ? Math.round(100 * p.done / p.size) : 0;
    const warn = v.fit === 'heavy' || v.fit === 'disk';
    return html`<div class="v">
      <span class="ct"><b>${title}</b>
        ${note ? html`<small>${note}</small>` : nothing}
        ${p ? html`<small role="status">${p.state === 'running' && p.size ? tr('{0}% of {1}', pct, this.gb(p.size / 1e9)) : p.state === 'paused' ? tr('Paused') : tr('Starting…')}</small>
            <span class="meter"><span style="width:${pct}%"></span></span>`
          : here ? html`<small>${tr('Already on the computer')}</small>`
          : html`<small class=${warn ? 'warn' : ''}>${[v.size_gb ? this.gb(v.size_gb) : '', this.fitText(v)].filter(Boolean).join(' · ')}</small>`}
      </span>
      ${p ? html`<hxk-button size="sm" variant="ghost" icon="x" @click=${() => this.stop(p)}>${tr('Stop')}</hxk-button>`
        : on && here ? html`<hxk-icon name="check" size="18" tone="success" label=${tr('In use')}></hxk-icon>`
        : html`<hxk-button size="sm" variant=${warn ? 'ghost' : 'secondary'} icon=${here ? 'check' : 'download'} ?disabled=${v.fit === 'disk' && !here}
            ?loading=${this.starting === v.model} aria-label="${here ? tr('Use') : tr('Download')} ${v.model}" @click=${() => this.start(v)}>${here ? tr('Use') : tr('Download')}</hxk-button>`}
    </div>`;
  }

  private card(m: Found) {
    const on = this.open === m.name;
    const o = this.opened[m.name] || {};
    const list = o.versions || [];
    const shown = o.all ? list : list.slice(0, FEW);
    const wrong = o.use && o.use !== this.use;
    return html`<div class="m ${on ? 'open' : ''}">
      <button class="head" aria-expanded=${on} @click=${() => this.toggle(m)}>
        <span class="ct"><b>${m.name.replace(/^hf\.co\//, '')}</b>
          ${m.text ? html`<small>${m.text}</small>` : nothing}
          <small>${[m.source === 'huggingface' ? 'Hugging Face' : 'Ollama', ...m.sizes].join(' · ')}</small></span>
        <hxk-icon name=${on ? 'chevron-up' : 'chevron-down'} size="16" tone="muted"></hxk-icon>
      </button>
      ${!on ? nothing : o.busy ? html`<div class="in"><hxk-state kind="loading"></hxk-state></div>` : o.error ? html`<p class="in err">${o.error}</p>`
        : wrong ? html`<p class="in">${this.use === 'embedding' ? tr('This model chats: it cannot be used for the memory.') : tr('This model is for the memory: it does not chat.')}</p>`
        : html`${shown.map(v => this.version(v, v.tag))}
          ${list.length > shown.length ? html`<div class="v"><button class="link" @click=${() => { this.opened = { ...this.opened, [m.name]: { ...o, all: true } }; }}>${tr('Show all ({0})', list.length)}</button></div>` : nothing}`}
    </div>`;
  }

  render() {
    const rows = this.rows || [];
    const shown = this.all ? rows : rows.slice(0, FEW);
    // a running download whose row is not on screen (another search, the page opened again) stays in sight on top
    const seen = new Set([...this.best, ...(this.opened[this.open]?.versions || [])].map(v => v.model));
    // of this search only: the engines of the voice download other files too
    const running = this.pulls.filter(p => ['queued', 'running'].includes(p.state) && (!this.speech || p.id.startsWith('library:'))
      && !seen.has(p.what) && !seen.has(p.id.slice(8)) && (!this.speech || this.use === 'voice' === p.id.endsWith('.onnx')));
    return html`<div class="box">
      ${this.box ? html`<input class="search" type="search" autocomplete="off" spellcheck="false" aria-label=${tr('Search any model')} placeholder=${this.use === 'voice' ? tr('Search any voice') : tr('Search any model or paste its name')}
        .value=${this.typed} @input=${(e: Event) => { this.typed = (e.target as HTMLInputElement).value; }} />` : nothing}
      ${this.targets.length > 1 ? html`<label class="to">${tr('Download on')}
        <select @change=${(e: Event) => { this.target = Number((e.target as HTMLSelectElement).value); this.have = []; void this.installed(); void this.look(); }}>
          ${this.targets.map((t, i) => html`<option value=${i} ?selected=${i === this.target}>${t.label}</option>`)}</select></label>` : nothing}
      ${this.failed ? html`<p class="err" role="alert">${this.failed}</p>` : nothing}
      ${running.length ? html`<div class="m">${running.map(p => this.version({ model: this.speech ? p.id.slice(8) : p.what, tag: '', size_gb: 0, fit: '' }, p.what))}</div>` : nothing}
      ${!this.rows ? html`<hxk-state kind="loading"></hxk-state>` : html`
        ${this.best.length ? html`<h4>${tr('pl::Recommended')}</h4><div class="m">${this.best.map(v => this.version(v, v.model, (v as any).text))}</div>` : nothing}
        ${rows.length ? html`<h4>${this.text ? tr('To download, from the internet') : this.use === 'voice' ? tr('Other voices, from the internet') : tr('The most used, to download')}</h4>` : nothing}
        ${shown.map(m => this.card(m))}
        ${rows.length > shown.length ? html`<button class="link" @click=${() => { this.all = true; }}>${tr('Show all ({0})', rows.length)}</button>` : nothing}
        ${this.busy ? html`<p role="status">${tr('Searching…')}</p>` : this.detail ? html`<p>${this.detail}</p>` : nothing}`}
    </div>`;
  }
}
