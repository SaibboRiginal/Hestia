/**
 * <echo-blocks> — Voice, tab «Engines» (dossier docs/work/2026-10-20-voice-module §5): named providers (keys stay in
 * .env as ECHO_KEY_<NAME>), chains of listen or voice (order = fallback, quota state per step), every use declared by
 * a module → chain / mode. Built like Oracle's «Models». Saves through Themis (PUT /api/voice/blocks/<part>).
 */
import { HestiaElement, atTime, html, css, nothing, moduleLabel, tr } from '@hestia/webui-sdk';
import type { ServiceLimit } from '@hestia/webui-sdk';
import { API, DIRECTIONS, STATES, clone, slug } from './util';

type Opt = { value: string; label: string };
type Part = 'providers' | 'chains' | 'usecases';
const MODES: Opt[] = [{ value: 'internal', label: tr('Internal') }, { value: 'external', label: tr('External') }];

export class EchoBlocks extends HestiaElement {
  static properties = { ...HestiaElement.properties, live: { state: true }, error: { state: true }, providers: { state: true },
                        chains: { state: true }, overrides: { state: true }, dirty: { state: true }, saving: { state: true },
                        library: { state: true }, limits: { state: true } };
  declare live: any; declare error: string; declare providers: Record<string, any>; declare chains: Record<string, any>;
  declare overrides: Record<string, any>; declare dirty: Record<string, boolean>; declare saving: string;
  /** The chain whose search of new models or voices is open ('' = none). */
  declare library: string;
  /** How far each cloud service may be used (limits.py), read after the page. */
  declare limits: Record<string, { windows?: ServiceLimit[]; note?: string }>;

  static styles = [...HestiaElement.styles, css`
    .section { display: flex; flex-direction: column; gap: 12px; margin-top: 16px; }
    .section:first-child { margin-top: 0; }
    .section h2 { margin: 0; font-size: 16px; }
    .hint { font-size: 12.5px; color: var(--text-3); }
    .grid2 { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr)); }
    .state { grid-column: 2 / -1; font-size: 12px; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
    .uc { display: grid; grid-template-columns: minmax(0, 1.4fr) repeat(2, minmax(0, 1fr)); gap: 8px; align-items: end;
      padding: 8px 0; border-top: 1px solid var(--border); }
    .uc:first-of-type { border-top: 0; }
    .key { font-family: var(--font-mono, monospace); font-size: 12px; }
    .lib { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
    .limits { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 12px; }
    .actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
    @media (max-width: 560px) { .uc { grid-template-columns: 1fr 1fr; } .uc > :first-child { grid-column: 1 / -1; } }
  `];

  constructor() {
    super(); this.live = null; this.error = ''; this.providers = {}; this.chains = {}; this.overrides = {};
    this.dirty = {}; this.saving = ''; this.library = ''; this.limits = {};
  }

  connectedCallback() {
    super.connectedCallback();
    this.load();
    this.onHost('refresh', () => { if (!Object.values(this.dirty).some(Boolean)) this.load(); });
  }

  async load() {
    const [p, c, u, s] = await Promise.all([this.host.api('GET', `${API}/providers`), this.host.api('GET', `${API}/chains`),
      this.host.api('GET', `${API}/usecases`), this.host.api('GET', `${API}/standards`)]);
    if (!p.ok) { this.error = p.error || tr('Not reachable'); return; }
    this.error = '';
    this.live = { providers: p.data.items || [], chains: c.ok ? c.data.items || {} : {}, usecases: u.ok ? u.data.items || [] : [],
                  standards: s.ok ? s.data.items || [] : [] };
    const provs: Record<string, any> = {};
    for (const x of this.live.providers) provs[x.name] = { type: x.type, label: x.label, url: x.url || '', options: x.options || {} };
    // Saving one part must not lose what is still being changed in the others.
    if (!this.dirty['providers']) this.providers = provs;
    const chains: Record<string, any> = {};
    for (const [n, ch] of Object.entries<any>(this.live.chains))
      chains[n] = { label: ch.label, direction: ch.direction,
                    steps: ch.steps.map((st: any) => ({ provider: st.provider, model: st.model || '', voice: st.voice || '', options: st.options || {} })) };
    if (!this.dirty['chains']) this.chains = chains;
    const ov: Record<string, any> = {};
    for (const x of this.live.usecases) if (x.overridden) ov[x.id] = { ...(x.chain !== x.suggested_chain ? { chain: x.chain } : {}), ...(x.mode !== 'follow' ? { mode: x.mode } : {}) };
    if (!this.dirty['usecases']) this.overrides = clone(ov);
    for (const x of this.live.providers) if (x.limited) void this.readLimits(x.name);
  }

  private touch(part: Part) { this.dirty = { ...this.dirty, [part]: true }; this.requestUpdate(); }

  private async save(part: Part) {
    const value = part === 'providers' ? this.providers : part === 'chains' ? this.chains : this.overrides;
    this.saving = part;
    const r = await this.host.api('PUT', `${API}/blocks/${part}`, { body: { value } });
    this.saving = '';
    if (!r.ok) { this.host.toast(r.error || tr('Not saved'), 'danger'); return; }
    this.host.toast(tr('Saved'), 'success');
    this.dirty = { ...this.dirty, [part]: false };
    window.setTimeout(() => this.load(), 800);
  }

  private async readLimits(name: string) {
    const r = await this.host.api('GET', `${API}/providers/${encodeURIComponent(name)}/limits`);
    if (r.ok) this.limits = { ...this.limits, [name]: r.data.limits || {} };
  }

  private async saveLimits(name: string, limits: Record<string, number | null>) {
    const r = await this.host.api('PUT', `${API}/providers/${encodeURIComponent(name)}/limits`, { body: { limits } });
    if (r.ok) { this.limits = { ...this.limits, [name]: r.data.limits || {} }; this.host.toast(tr('Saved'), 'success'); }
    else { this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger'); await this.readLimits(name); }
  }

  /** When a service is back, if it is resting: out of its own quota, or at the limit the owner set. */
  private resting(live: any): { text: string; quota: boolean } | null {
    const back = Object.values<string>(live.quota || {}).sort()[0];
    if (back) return { text: tr('Finished for now, back {0}.', atTime(back)), quota: true };
    const w = (this.limits[live.name]?.windows || []).filter(x => x.limit && x.used !== null && x.used >= x.limit).sort((a, b) => a.resets_at.localeCompare(b.resets_at))[0];
    return w ? { text: tr('At the limit you set, back {0}.', atTime(w.resets_at)), quota: false } : null;
  }

  private limitsPart(name: string, live: any) {
    const l = this.limits[name];
    if (!live.limited || !l?.note) return nothing;
    return html`<div class="limits">${l.windows?.length ? html`<hxk-limits .windows=${l.windows} @limit-change=${(e: CustomEvent) => this.saveLimits(name, e.detail)}></hxk-limits>`
        : html`<span class="hint">${tr('The limits are here once one of its models is in a list.')}</span>`}
      <span class="hint">${l.note}</span></div>`;
  }

  private std(type: string) { return (this.live?.standards || []).find((s: any) => s.id === type) || {}; }
  private liveProvider(name: string) { return (this.live?.providers || []).find((x: any) => x.name === name) || {}; }

  /** The key typed on a provider's card: saved at once; it stays in its field as dots, saved or refused. */
  private async saveKey(name: string, key: string) {
    if (!key && !(await this.host.confirm(tr('Remove the key?'), tr('Without its key this provider is skipped.'),
                                          { label: tr('Remove the key'), danger: true }))) return;
    this.saving = `key:${name}`;
    const r = await this.host.api('POST', `${API}/providers/${name}/key`, { body: { key } });
    this.saving = '';
    if (!r.ok) { if (key) this.wrong = { ...this.wrong, [name]: r.data?.detail || r.error || tr('Not saved') }; else this.host.toast(r.data?.detail || r.error || tr('Not saved'), 'danger'); this.requestUpdate(); return; }
    if (!key) this.keys = { ...this.keys, [name]: '' };      // empties: its owner removed it
    this.sent = { ...this.sent, [name]: key };
    if (key) await this.tryKey(name);
    if (!key) this.host.toast(tr('Key removed'), 'success');
    this.requestUpdate();
    if (!Object.values(this.dirty).some(Boolean)) void this.load();
  }

  private keyRow(name: string, live: any) {
    const key = this.keys[name] || '', busy = this.saving === `key:${name}`, fresh = !!key.trim() && key !== this.sent[name];
    return html`<div class="state"><hxk-secret style="flex:1" label=${tr('Key')} .value=${key} saved=${live.key_hint || (live.key ? '•' : '')} removable
        result=${busy ? 'busy' : this.wrong[name] ? 'bad' : key && !fresh ? 'ok' : ''} note=${this.wrong[name] || (busy ? tr('Saving…') : key && !fresh ? tr('It answers.') : '')}
        @change=${(e: CustomEvent) => { this.keys = { ...this.keys, [name]: String(e.detail || '') }; this.wrong = { ...this.wrong, [name]: '' }; this.requestUpdate(); }}
        @enter=${() => { if (fresh) void this.saveKey(name, key); }} @remove=${() => this.dropKey(name, live)}>
      <hxk-button size="sm" icon="check" ?disabled=${!fresh} ?loading=${busy} @click=${() => this.saveKey(name, key)}>${tr('Save the key')}</hxk-button></hxk-secret>
    </div>`;
  }
  /** A key just saved is tried at once (its list is read, nothing spent): a wrong one is not told as «saved» and no more. */
  private async tryKey(name: string) {
    this.saving = `key:${name}`; this.requestUpdate();
    const r = await this.host.api('POST', `${API}/setup/test`, { body: { provider: name } });
    this.saving = '';
    this.wrong = { ...this.wrong, [name]: r.ok && r.data?.ok ? '' : r.data?.detail || r.error || tr('Not available right now') };
  }
  /** «Remove»: a key only typed leaves its field, a saved one is removed after the question. */
  private dropKey(name: string, live: any) {
    if (live.key || this.sent[name]) { void this.saveKey(name, ''); return; }
    this.keys = { ...this.keys, [name]: '' };      // empties: its owner removed it
    this.wrong = { ...this.wrong, [name]: '' }; this.requestUpdate();
  }
  /** Per provider: the last key saved from here, and why one was refused. */
  private sent: Record<string, string> = {};
  private wrong: Record<string, string> = {};
  private keys: Record<string, string> = {};

  // ── providers ──────────────────────────────────────────────────────────
  private providerCard(name: string) {
    const p = this.providers[name];
    const live = this.liveProvider(name);
    const std = this.std(p.type);
    const set = (k: string, v: any) => { this.providers = { ...this.providers, [name]: { ...p, [k]: v } }; this.touch('providers'); };
    const setOpt = (k: string, v: any) => set('options', { ...p.options, [k]: v });
    const st = STATES[live.state] || { label: live.state || '–', tone: 'neutral' };
    const rest = live.state === 'ready' ? this.resting(live) : null;
    const types: Opt[] = (this.live?.standards || []).map((s: any) => ({ value: s.id, label: s.label }));
    return html`<hxk-card heading=${p.label || name} subtitle=${`${name} · ${(std.directions || []).map((d: string) => d === 'voice' ? tr('voice') : tr('listening')).join(' · ')}`}>
      <hxk-button slot="actions" variant="ghost" icon="trash" @click=${() => this.removeProvider(name)}>${tr("alt::Remove")}</hxk-button>
      <div class="grid2">
        <hxk-field label=${tr("Visible name")} .value=${p.label} @change=${(e: CustomEvent) => set('label', e.detail)}></hxk-field>
        <hxk-field type="enum" label=${tr("Standard")} .options=${types} .value=${p.type} @change=${(e: CustomEvent) => set('type', e.detail)}></hxk-field>
        ${std.needs_url || std.default_url ? html`<hxk-field label=${tr("Address")} .value=${p.url} placeholder=${std.default_url || ''}
          @change=${(e: CustomEvent) => set('url', e.detail)}></hxk-field>` : nothing}
        ${(std.options || []).map((o: any) => html`<hxk-field type=${o.type === 'string' ? 'text' : o.type} label=${o.label}
          .options=${o.options || []} help=${o.help || ''} .value=${p.options?.[o.key] ?? o.default}
          @change=${(e: CustomEvent) => setOpt(o.key, e.detail)}></hxk-field>`)}
      </div>
      <div class="state" style="margin-top:8px">
        ${rest ? html`<hxk-badge>${tr('Resting')}</hxk-badge><span>${rest.text}</span>
          ${rest.quota ? html`<hxk-button variant="ghost" @click=${() => this.retry(name)}>${tr("Try again now")}</hxk-button>` : nothing}`
        : html`<hxk-badge tone=${st.tone}>${st.label}</hxk-badge>`}
      </div>
      ${live.name && (live.needs_key || live.key || std.needs_url || std.default_url) ? this.keyRow(name, live) : nothing}
      ${this.limitsPart(name, live)}
    </hxk-card>`;
  }

  private async retry(name: string) {
    await this.host.api('POST', `${API}/providers/${name}/retry`);
    this.load();
  }

  private addProvider() {
    const raw = window.prompt(tr('Name of the new provider (e.g. deepgram). Save it, then type its key on its card.'));
    const name = slug(raw || '');
    if (!name || this.providers[name]) return;
    this.providers = { ...this.providers, [name]: { type: 'openai', label: raw!.trim(), url: '', options: {} } };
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
  /** The engines (and their models or voices) that fit this chain's direction, for the one chain editor. */
  private chainProps(chain: string) {
    const c = this.chains[chain];
    const speaking = c.direction === 'voice';
    const providers = Object.entries<any>(this.providers)
      .filter(([, p]) => (this.std(p.type).directions || []).includes(c.direction))
      .map(([n, p]) => ({ value: n, label: p.label || n }));
    const choices: Record<string, any> = {};
    for (const { value } of providers) {
      const lp = this.liveProvider(value);
      choices[value] = ((speaking ? lp.voices : lp.models) || []).map((m: any) => ({ value: m.id, label: m.label || m.id }));
    }
    const live = this.live?.chains?.[chain]?.steps || [];
    const states = c.steps.map((_: any, i: number) => {
      const l = live[i];
      const st = l ? STATES[l.state] : null;
      if (!l || l.state === 'ready' || !st) return null;
      return { tone: st.tone, text: `${st.label}${l.until ? `, ${tr('back {0}', atTime(l.until))}` : ''}`, retry: l.state === 'quota' };
    });
    return { providers, choices, states, field: speaking ? 'voice' : 'model' };
  }

  private setSteps(chain: string, steps: any[]) {
    this.chains = { ...this.chains, [chain]: { ...this.chains[chain], steps } };
    this.touch('chains');
  }

  private chainCard(name: string) {
    const c = this.chains[name];
    const cp = this.chainProps(name);
    return html`<hxk-card heading=${c.label || name} subtitle=${`${name} · ${c.direction === 'voice' ? tr('voice') : tr('listening')}`}>
      <hxk-button slot="actions" variant="ghost" icon="trash" @click=${() => this.removeChain(name)}>${tr("Delete")}</hxk-button>
      <hxk-field label=${tr("Visible name")} .value=${c.label}
        @change=${(e: CustomEvent) => { this.chains = { ...this.chains, [name]: { ...c, label: e.detail } }; this.touch('chains'); }}></hxk-field>
      <hxk-chain .steps=${c.steps} .providers=${cp.providers} .choices=${cp.choices} .states=${cp.states} field=${cp.field}
        pick-label=${cp.field === 'voice' ? tr('Voice') : tr('Model')} add-label=${tr('Add a step')}
        @steps-change=${(e: CustomEvent) => this.setSteps(name, e.detail.map((st: any) => ({ model: '', voice: '', options: {}, ...st })))}
        @retry=${(e: CustomEvent) => this.retry(e.detail.step.provider)}></hxk-chain>
      ${this.librarySection(name, c.direction)}
    </hxk-card>`;
  }

  /** The search of any other model or voice, the same element of Brain → Models: what is chosen goes at the end of the
   * chain, on Echo's own engine. */
  private librarySection(name: string, direction: string) {
    const type = direction === 'voice' ? 'piper' : 'whisper_local';
    const own = Object.entries<any>(this.providers).find(([n, p]) => p.type === type && this.liveProvider(n).state !== 'not_installed');
    if (!own) return nothing;
    if (this.library !== name) return html`<div class="actions" style="justify-content:flex-start"><hxk-button variant="ghost" icon="download"
      @click=${() => { this.library = name; }}>${direction === 'voice' ? tr('Download another voice') : tr('Download another model')}</hxk-button></div>`;
    return html`<div class="lib"><hxk-models box .host=${this.host} use=${direction === 'voice' ? 'voice' : 'listen'}
        .targets=${[{ provider: own[0], label: own[1].label || own[0] }]}
        @pick=${(e: CustomEvent) => this.adopt(name, e.detail)} @done=${() => this.load()}></hxk-models>
      <div class="actions"><hxk-button variant="ghost" icon="x" @click=${() => { this.library = ''; }}>${tr('Close')}</hxk-button></div></div>`;
  }

  private adopt(chain: string, pick: { provider: string; model: string }) {
    const c = this.chains[chain], key = c.direction === 'voice' ? 'voice' : 'model';
    if (!c.steps.some((s: any) => s.provider === pick.provider && s[key] === pick.model))
      this.setSteps(chain, [...c.steps, { provider: pick.provider, model: '', voice: '', options: {}, [key]: pick.model }]);
  }

  private addChain() {
    const raw = window.prompt(tr('Name of the new chain (e.g. warm-voice)'));
    const name = slug(raw || '');
    if (!name || this.chains[name]) return;
    const voice = window.confirm(tr('Is it a voice chain (text → voice)? Cancel = listening.'));
    this.chains = { ...this.chains, [name]: { label: raw!.trim(), direction: voice ? 'voice' : 'listen', steps: [] } };
    this.touch('chains');
  }

  private async removeChain(name: string) {
    const users = (this.live?.usecases || []).filter((u: any) => u.chain === name).map((u: any) => u.label);
    const text = users.length ? tr("Used by: {0}. They'll go back to the default chain.", users.join(', ')) : tr('No use picks it.');
    if (!(await this.host.confirm(tr("Delete the chain {0}?", name), text, { label: tr('Delete'), danger: true }))) return;
    const next = { ...this.chains }; delete next[name];
    this.chains = next; this.touch('chains');
  }

  // ── use cases ──────────────────────────────────────────────────────────
  private ucRow(u: any) {
    const o = this.overrides[u.id] || {};
    const chainOpts: Opt[] = [{ value: '', label: tr("Suggested ({0})", u.suggested_chain || u.direction) },
      ...Object.entries<any>(this.chains).filter(([, c]) => c.direction === u.direction).map(([n, c]) => ({ value: n, label: c.label || n }))];
    const modeOpts: Opt[] = [{ value: '', label: tr('Like the whole item') }, ...MODES];
    const set = (k: string, v: string) => {
      const next = { ...o, [k]: v }; if (!v) delete next[k];
      const all: Record<string, any> = { ...this.overrides, [u.id]: next }; if (!Object.keys(next).length) delete all[u.id];
      this.overrides = all; this.touch('usecases');
    };
    return html`<div class="uc">
      <div><div class="truncate"><b>${u.label}</b>${u.undeclared ? html` <hxk-badge tone="warning">${tr("not declared")}</hxk-badge>` : nothing}</div>
        <div class="small muted truncate" title=${u.help || ''}>${u.direction === 'voice' ? tr('voice') : tr('listening')} · ${u.id}${u.help ? ` · ${u.help}` : ''}</div></div>
      <hxk-field type="enum" label=${tr("Chain")} .options=${chainOpts} .value=${o.chain || ''} @change=${(e: CustomEvent) => set('chain', e.detail)}></hxk-field>
      <hxk-field type="enum" label=${tr("alt::Mode")} .options=${modeOpts} .value=${o.mode && o.mode !== 'follow' ? o.mode : ''}
        @change=${(e: CustomEvent) => set('mode', e.detail)}></hxk-field>
    </div>`;
  }

  private usecases() {
    const groups: Record<string, any[]> = {};
    for (const u of this.live?.usecases || []) (groups[u.module || ''] ||= []).push(u);
    return Object.entries(groups).map(([mod, rows]) => html`<hxk-card heading=${mod ? moduleLabel(mod) : tr('Other')}>${rows.map(u => this.ucRow(u))}</hxk-card>`);
  }

  private saveBar(part: Part) {
    if (!this.dirty[part]) return nothing;
    return html`<div class="actions"><hxk-button variant="ghost" @click=${() => { this.dirty = { ...this.dirty, [part]: false }; this.load(); }}>${tr("Cancel")}</hxk-button>
      <hxk-button variant="primary" icon="check" ?loading=${this.saving === part} @click=${() => this.save(part)}>${tr("Save")}</hxk-button></div>`;
  }

  render() {
    if (this.error) return html`<hxk-state kind="error" text=${this.error} @retry=${() => this.load()}></hxk-state>`;
    if (!this.live) return html`<hxk-state kind="loading"></hxk-state>`;
    const byDir = (d: string) => Object.keys(this.chains).filter(n => this.chains[n].direction === d);
    return html`
      <div class="section"><h2>${tr("Module uses")}</h2>
        <div class="hint">${tr("Each module declares where it listens or speaks; here you choose the chain and the mode (Internal = chains of this page, External = the engine chosen in Settings does everything). Empty = the suggested choice.")}</div>
        ${this.usecases()}${this.saveBar('usecases')}</div>
      ${DIRECTIONS.map(d => html`<div class="section"><h2>${d.value === 'voice' ? tr('Voice chains') : tr('Listening chains')}</h2>
        <div class="hint">${d.label}${tr(". The first ready step is used; if an engine fails or its quota ends I move to the next.")}</div>
        ${byDir(d.value).map(n => this.chainCard(n))}</div>`)}
      <div class="actions"><hxk-button variant="ghost" icon="plus" @click=${() => this.addChain()}>${tr("New chain")}</hxk-button></div>
      ${this.saveBar('chains')}
      <div class="section"><h2>${tr("Providers")}</h2>
        <div class="hint">${tr("Where the voice engines are. The key is typed on each card and never shown again.")}</div>
        ${Object.keys(this.providers).map(n => this.providerCard(n))}
        <div class="actions"><hxk-button variant="ghost" icon="plus" @click=${() => this.addProvider()}>${tr("New provider")}</hxk-button></div>
        ${this.saveBar('providers')}</div>`;
  }
}
