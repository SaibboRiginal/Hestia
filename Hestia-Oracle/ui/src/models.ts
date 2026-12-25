/**
 * <oracle-models> — Brain tab «Models» (dossier 2026-10-19-oracle-blocks §A-C): named providers (keys stay in
 * .env as ORACLE_KEY_<NAME>), reusable chains of provider/model steps (order = fallback, quota state per step),
 * every use case declared by a module → chain / mode / thinking. Saves through Themis (PUT /api/ui/models/<part>).
 */
import { HestiaElement, html, css, nothing, locale, moduleLabel, tr } from '@hestia/webui-sdk';
import { API } from './util';

type Opt = { value: string; label: string };
/** «at 14:05» today, «on 19/11 at 09:00» another day. */
function when(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const time = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? tr('at {0}', time)
    : tr('on {0} at {1}', d.toLocaleDateString(locale(), { day: '2-digit', month: '2-digit' }), time);
}

const THINKING: Opt[] = [{ value: '', label: tr('As suggested') }, { value: 'auto', label: tr('Automatic') },
  { value: 'true', label: tr('Yes') }, { value: 'false', label: tr('No') }];

function clone<T>(v: T): T { return JSON.parse(JSON.stringify(v ?? {})); }

function slug(s: string): string {
  return s.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '');
}

export class OracleModels extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true }, error: { state: true }, providers: { state: true },
                        chains: { state: true }, overrides: { state: true }, dirty: { state: true }, saving: { state: true },
                        models: { state: true }, advanced: { state: true }, library: { state: true }, updating: { state: true } };
  declare data: any; declare error: string; declare providers: Record<string, any>; declare chains: Record<string, any>;
  declare overrides: Record<string, any>; declare dirty: Record<string, boolean>; declare saving: string;
  declare models: Record<string, Opt[]>; declare advanced: boolean;
  /** The chain whose search of new local models is open ('' = none). */
  declare library: string; declare updating: string;

  static styles = [...HestiaElement.styles, css`
    .section { display: flex; flex-direction: column; gap: 12px; margin-top: 16px; }
    .section h2 { margin: 0; font-size: 16px; }
    .hint { font-size: 12.5px; color: var(--text-3); }
    .grid2 { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr)); }
    .uc { display: grid; grid-template-columns: minmax(0, 1.3fr) repeat(var(--cols, 1), minmax(0, 1fr)); gap: 8px; align-items: end;
      padding: 8px 0; border-top: 1px solid var(--border); }
    .uc:first-of-type { border-top: 0; }
    .state { font-size: 12px; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
    .key { font-family: var(--font-mono, monospace); font-size: 12px; }
    .lib { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
    .actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
    @media (max-width: 560px) { .uc { grid-template-columns: 1fr 1fr; } }
  `];

  constructor() {
    super(); this.data = null; this.error = ''; this.providers = {}; this.chains = {}; this.overrides = {};
    this.dirty = {}; this.saving = ''; this.models = {}; this.advanced = false; this.library = ''; this.updating = '';
  }

  connectedCallback() {
    super.connectedCallback();
    this.load();
    this.onHost('refresh', () => { if (!Object.values(this.dirty).some(Boolean)) this.load(); });
  }

  async load() {
    const r = await this.host.api('GET', `${API}/models`);
    if (!r.ok) { this.error = r.error || tr('Not available right now'); return; }
    this.error = '';
    this.data = r.data;
    const provs: Record<string, any> = {};
    for (const p of r.data.providers || []) provs[p.name] = { type: p.type, label: p.label || '', url: p.url || '' };
    this.providers = provs;
    const chains: Record<string, any> = {};
    for (const [name, c] of Object.entries<any>(r.data.chains || {}))
      chains[name] = { label: c.label, steps: c.steps.map((s: any) => ({ provider: s.provider, model: s.model, ...(s.thinking ? { thinking: s.thinking } : {}) })) };
    this.chains = chains;
    this.overrides = clone(r.data.overrides || {});
    this.dirty = {};
  }

  private touch(part: string) { this.dirty = { ...this.dirty, [part]: true }; this.requestUpdate(); }

  private async save(part: 'providers' | 'chains' | 'usecases') {
    const value = part === 'providers' ? this.providers : part === 'chains' ? this.chains : this.overrides;
    this.saving = part;
    const r = await this.host.api('PUT', `${API}/models/${part}`, { body: { value } });
    this.saving = '';
    if (!r.ok) { this.host.toast(r.error || tr('Not saved'), 'danger'); return; }
    this.host.toast(tr('Saved'), 'success');
    this.dirty = { ...this.dirty, [part]: false };
    window.setTimeout(() => this.load(), 800);   // Themis pushes the new value back to Oracle
  }

  /** Models of *provider* that fit *use* (chat | embedding): the chain editor shows only those. */
  private async loadModels(provider: string, use: string) {
    const key = `${provider}|${use}`;
    if (!provider || this.models[key]) return;
    if (this.asking.has(key)) return;
    this.asking.add(key);                                   // no second request while this one runs
    const r = await this.host.api('GET', `${API}/models/list`, { query: { provider, use } });
    this.asking.delete(key);
    this.models = { ...this.models, [key]: r.ok ? r.data.options || [] : [] };
    if (r.ok && r.data.updating) this.readAgain(provider);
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
    if (!r.ok) { this.host.toast(tr('I could not update the list. Try again in a moment.'), 'warning'); return; }
    const next = { ...this.models }; delete next[`${provider}|chat`]; this.models = next;
    await this.loadModels(provider, 'chat');
    this.host.toast(tr('List of models updated'), 'success');
  }

  private waiting = new Set<string>();

  private asking = new Set<string>();

  private useOf(chain: string): string { return this.data?.chains?.[chain]?.use || 'chat'; }

  /** {provider: options} of the models listed for this chain's use; undefined = not loaded yet. */
  private choicesFor(chain: string): Record<string, { value: string; label: string }[] | undefined> {
    const use = this.useOf(chain);
    const out: Record<string, any> = {};
    for (const p of Object.keys(this.providers)) {
      const list = this.models[`${p}|${use}`];
      if (list) out[p] = list;
    }
    return out;
  }

  /** One sentence per step that is not usable now (or «available again at …»). */
  private statesFor(chain: string) {
    const live = this.data?.chains?.[chain]?.steps || [];
    return (this.chains[chain]?.steps || []).map((s: any) => {
      const l = live.find((x: any) => x.provider === s.provider && x.model === s.model);
      if (!l) return null;
      if (l.exhausted_until) return { tone: 'warning', text: tr('Limit reached: available again {0}', when(l.exhausted_until)), retry: true };
      if (!l.available) return { tone: 'neutral', text: tr('Skipped: {0}', l.detail) };
      return null;
    });
  }

  private async retry(provider: string, model: string) {
    await this.host.api('POST', `${API}/models/quota/reset`, { query: { provider, model } });
    this.load();
  }

  /** The key typed on a provider's card: saved at once, never shown again. */
  private async saveKey(name: string, key: string) {
    if (!key && !(await this.host.confirm(tr('Remove the key?'), tr('Without its key this provider is skipped.'),
                                          { label: tr('Remove the key'), danger: true }))) return;
    this.saving = `key:${name}`;
    const r = await this.host.api('POST', `${API}/models/providers/${name}/key`, { body: { key } });
    this.saving = '';
    if (!r.ok) { this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger'); return; }
    this.keys = { ...this.keys, [name]: '' };
    this.host.toast(key ? tr('Key saved') : tr('Key removed'), 'success');
    if (!Object.values(this.dirty).some(Boolean)) void this.load();
  }

  private keyRow(name: string, live: any, isSet: boolean) {
    return html`<div class="state">
      <hxk-field type="password" label=${isSet ? tr('Key (saved: type a new one to change it)') : tr('Key')} .value=${this.keys[name] || ''}
        @change=${(e: CustomEvent) => { this.keys = { ...this.keys, [name]: String(e.detail || '') }; this.requestUpdate(); }}></hxk-field>
      <hxk-button size="sm" icon="check" ?disabled=${!this.keys[name]} ?loading=${this.saving === `key:${name}`}
        @click=${() => this.saveKey(name, this.keys[name])}>${tr('Save the key')}</hxk-button>
      ${isSet ? html`<hxk-button size="sm" variant="ghost" icon="trash" @click=${() => this.saveKey(name, '')}>${tr('Remove the key')}</hxk-button>` : nothing}
    </div>`;
  }
  private keys: Record<string, string> = {};

  // ── providers ──────────────────────────────────────────────────────────
  private providerCard(name: string) {
    const p = this.providers[name];
    const live = (this.data?.providers || []).find((x: any) => x.name === name) || {};
    const set = (k: string, v: any) => { this.providers = { ...this.providers, [name]: { ...p, [k]: v } }; this.touch('providers'); };
    return html`<hxk-card heading=${tr(p.label || name)}>
      <hxk-button slot="actions" variant="ghost" icon="trash" @click=${() => this.removeProvider(name)}>${tr("alt::Remove")}</hxk-button>
      <div class="grid2">
        <hxk-field label=${tr("Visible name")} .value=${p.label} @change=${(e: CustomEvent) => set('label', e.detail)}></hxk-field>
        <hxk-field type="enum" label=${tr("Standard")} .options=${this.data?.types || []} .value=${p.type}
          @change=${(e: CustomEvent) => set('type', e.detail)}></hxk-field>
        <hxk-field label=${tr("Address")} .value=${p.url} placeholder=${p.type === 'ollama' ? tr('from OLLAMA_URL') : tr('default')}
          @change=${(e: CustomEvent) => set('url', e.detail)}></hxk-field>
      </div>
      <div class="state" style="margin-top:8px">
        <hxk-badge tone=${live.available ? 'success' : 'warning'}>${live.available ? tr('m::ready') : tr('not ready')}</hxk-badge>
        ${!live.available && live.detail ? html`<span class="muted">${live.detail}</span>` : nothing}
      </div>
      ${live.name && p.type === 'claude_cli' ? html`<div class="actions"><hxk-button variant="ghost" icon="refresh" ?disabled=${this.updating === name}
        @click=${() => this.updateList(name)}>${this.updating === name ? tr('Looking for new models…') : tr('Update the list of models')}</hxk-button></div>` : nothing}
      ${live.name && !['ollama', 'claude_cli'].includes(p.type) ? this.keyRow(name, live, !!live.key_set) : nothing}
    </hxk-card>`;
  }

  /** Why a typed name was not taken (nothing said when the owner left the box empty). */
  private refuse(raw: string | null, name: string) {
    if (raw?.trim()) this.host.toast(name ? tr('This name is already used') : tr('Use letters a-z or numbers in the name'), 'warning');
  }

  private async addProvider() {
    const raw = window.prompt(tr('Name of the new provider (e.g. openrouter). Save it, then type its key on its card.'));
    const name = slug(raw || '');
    if (!name || this.providers[name]) { this.refuse(raw, name); return; }
    this.providers = { ...this.providers, [name]: { type: 'openai', label: raw!.trim(), url: '' } };
    this.touch('providers');
  }

  private async removeProvider(name: string) {
    const used = Object.entries<any>(this.chains).filter(([, c]) => c.steps.some((s: any) => s.provider === name)).map(([n]) => n);
    const text = used.length ? tr("It's used by the chains {0}: those steps will be skipped.", used.join(', ')) : tr('It\'s not used by any chain.');
    if (!(await this.host.confirm(tr("Remove {0}?", name), text, { label: tr('alt::Remove'), danger: true }))) return;
    const next = { ...this.providers }; delete next[name];
    this.providers = next; this.touch('providers');
  }

  // ── chains ─────────────────────────────────────────────────────────────
  private setSteps(chain: string, steps: any[]) {
    this.chains = { ...this.chains, [chain]: { ...this.chains[chain], steps } };
    this.touch('chains');
  }

  private chainCard(name: string) {
    const c = this.chains[name];
    const provOpts = Object.entries<any>(this.providers).map(([n, p]) => ({ value: n, label: tr(p.label || n) }));
    const embedding = this.useOf(name) === 'embedding';
    return html`<hxk-card heading=${c.label || name} subtitle=${embedding ? tr('For the memory: finding notes and documents again') : ''}>
      <hxk-button slot="actions" variant="ghost" icon="trash" @click=${() => this.removeChain(name)}>${tr("Delete")}</hxk-button>
      <hxk-chain .steps=${c.steps} .providers=${provOpts} .choices=${this.choicesFor(name)} .states=${this.statesFor(name)}
        @need-choices=${(e: CustomEvent) => this.loadModels(e.detail, this.useOf(name))}
        @steps-change=${(e: CustomEvent) => this.setSteps(name, e.detail)}
        @retry=${(e: CustomEvent) => this.retry(e.detail.step.provider, e.detail.step.model)}></hxk-chain>
      ${this.librarySection(name, embedding)}
      ${this.advanced ? html`<hxk-field label=${tr("Visible name")} .value=${c.label}
        @change=${(e: CustomEvent) => { this.chains = { ...this.chains, [name]: { ...c, label: e.detail } }; this.touch('chains'); }}></hxk-field>` : nothing}
    </hxk-card>`;
  }

  /** The Ollama programs among the providers: where a searched model can be downloaded. */
  private get ollamas() {
    return Object.entries<any>(this.providers).filter(([n, p]) => p.type === 'ollama' && (this.data?.providers || []).some((x: any) => x.name === n))
      .map(([n, p]) => ({ provider: n, label: tr(p.label || n) }));
  }

  /** A model chosen from the search goes at the end of the list (the order is changed there), once. */
  private adopt(chain: string, pick: { provider: string; model: string }) {
    const steps = this.chains[chain]?.steps || [];
    if (!steps.some((s: any) => s.provider === pick.provider && s.model === pick.model)) this.setSteps(chain, [...steps, { ...pick }]);
  }

  /** Downloaded: the lists of its provider are read again. */
  private arrived(provider: string) {
    this.models = Object.fromEntries(Object.entries(this.models).filter(([k]) => !k.startsWith(`${provider}|`)));
    for (const use of ['chat', 'embedding']) void this.loadModels(provider, use);
  }

  private librarySection(name: string, embedding: boolean) {
    if (!this.ollamas.length) return nothing;
    if (this.library !== name) return html`<div class="actions" style="justify-content:flex-start"><hxk-button variant="ghost" icon="download"
      @click=${() => { this.library = name; }}>${tr('Download another model')}</hxk-button></div>`;
    return html`<div class="lib"><hxk-models box .host=${this.host} use=${embedding ? 'embedding' : 'chat'} .targets=${this.ollamas}
        @pick=${(e: CustomEvent) => this.adopt(name, e.detail)} @done=${(e: CustomEvent) => this.arrived(e.detail.provider)}></hxk-models>
      <div class="actions"><hxk-button variant="ghost" icon="x" @click=${() => { this.library = ''; }}>${tr('Close')}</hxk-button></div></div>`;
  }

  private addChain() {
    const raw = window.prompt(tr('Name of the new chain (e.g. cheap)'));
    const name = slug(raw || '');
    if (!name || this.chains[name]) { this.refuse(raw, name); return; }
    this.chains = { ...this.chains, [name]: { label: raw!.trim(), steps: [] } };
    this.touch('chains');
  }

  private async removeChain(name: string) {
    const users = (this.data?.usecases || []).filter((u: any) => u.effective_chain === name).map((u: any) => u.label);
    const text = users.length ? tr("Used by: {0}. They'll go back to the «General use» chain.", users.join(', ')) : tr('No use picks it.');
    if (!(await this.host.confirm(tr("Delete the chain {0}?", name), text, { label: tr('Delete'), danger: true }))) return;
    const next = { ...this.chains }; delete next[name];
    this.chains = next; this.touch('chains');
  }

  // ── use cases ──────────────────────────────────────────────────────────
  private ucRow(u: any) {
    const o = this.overrides[u.id] || {};
    const chainOpts: Opt[] = [{ value: '', label: tr("Suggested ({0})", this.chains[u.chain || 'general']?.label || u.chain || 'general') },
      ...Object.entries<any>(this.chains).map(([n, c]) => ({ value: n, label: c.label || n }))];
    const modeOpts: Opt[] = [{ value: '', label: tr("Suggested ({0})", (this.data?.modes || []).find((m: Opt) => m.value === (u.mode || 'follow'))?.label || u.mode || 'follow') }, ...(this.data?.modes || [])];
    const set = (k: string, v: string) => {
      const next = { ...o, [k]: v }; if (!v) delete next[k];
      const all: Record<string, any> = { ...this.overrides, [u.id]: next }; if (!Object.keys(next).length) delete all[u.id];
      this.overrides = all; this.touch('usecases');
    };
    return html`<div class="uc" style=${this.advanced ? '--cols:3' : '--cols:1'}>
      <div><div class="truncate"><b>${u.label}</b>${u.undeclared ? html` <hxk-badge tone="warning">${tr("not declared")}</hxk-badge>` : nothing}</div>
        <div class="small muted truncate" title=${u.help || ''}>${u.help || (this.advanced ? u.id : '')}</div></div>
      <hxk-field type="enum" label=${tr("Chain")} .options=${chainOpts} .value=${o.chain || ''} @change=${(e: CustomEvent) => set('chain', e.detail)}></hxk-field>
      ${this.advanced ? html`<hxk-field type="enum" label=${tr("alt::Mode")} .options=${modeOpts} .value=${o.mode || ''} @change=${(e: CustomEvent) => set('mode', e.detail)}></hxk-field>
      <hxk-field type="enum" label=${tr("Reasoning")} .options=${THINKING} .value=${o.thinking || ''} @change=${(e: CustomEvent) => set('thinking', e.detail)}></hxk-field>` : nothing}
    </div>`;
  }

  private usecases() {
    const groups: Record<string, any[]> = {};
    for (const u of this.data?.usecases || []) (groups[u.module || ''] ||= []).push(u);
    return Object.entries(groups).map(([mod, rows]) => html`<hxk-card heading=${mod ? moduleLabel(mod) : tr('Other')}>${rows.map(u => this.ucRow(u))}</hxk-card>`);
  }

  private saveBar(part: 'providers' | 'chains' | 'usecases') {
    if (!this.dirty[part]) return nothing;
    return html`<div class="actions"><hxk-button variant="ghost" @click=${() => this.load()}>${tr("Cancel")}</hxk-button>
      <hxk-button variant="primary" icon="check" ?loading=${this.saving === part} @click=${() => this.save(part)}>${tr("Save")}</hxk-button></div>`;
  }

  render() {
    if (this.error) return html`<hxk-state kind="error" text=${this.error} @retry=${() => this.load()}></hxk-state>`;
    if (!this.data) return html`<hxk-state kind="loading"></hxk-state>`;
    return html`
      <div class="actions"><hxk-field type="bool" label=${tr("Show the advanced settings")} .value=${this.advanced}
        @change=${(e: CustomEvent) => { this.advanced = !!e.detail; }}></hxk-field></div>
      <div class="section"><h2>${tr("What each function uses")}</h2>
        <div class="hint">${tr("Each function has a suggested list of models; change it only if you want another one.")}</div>
        ${this.usecases()}${this.saveBar('usecases')}</div>
      <div class="section"><h2>${tr("Model chains")}</h2>
        <div class="hint">${tr("The first model of a list is used; when it is not available (or its limit is reached) the next one answers.")}</div>
        ${Object.keys(this.chains).map(n => this.chainCard(n))}
        <div class="actions"><hxk-button variant="ghost" icon="plus" @click=${() => this.addChain()}>${tr("New chain")}</hxk-button></div>
        ${this.saveBar('chains')}</div>
      <div class="section"><h2>${tr("Providers")}</h2>
        <div class="hint">${tr("Where the models are. The key is typed on each card and never shown again.")}</div>
        ${Object.keys(this.providers).map(n => this.providerCard(n))}
        <div class="actions"><hxk-button variant="ghost" icon="plus" @click=${() => this.addProvider()}>${tr("New provider")}</hxk-button></div>
        ${this.saveBar('providers')}</div>`;
  }
}
