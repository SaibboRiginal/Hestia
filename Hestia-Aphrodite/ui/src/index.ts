/**
 * Aphrodite («Look») WebUI plugin (plugin contract docs/work/2026-10-17-client-plugins/SPEC.md §4; dossier
 * docs/work/2026-10-24-whole-cindy-brainstorm W7). Page declared in Hestia-Aphrodite/app/main.py. The WebUI itself
 * draws the look (palette, effect, characters) from GET /api/appearance/now.
 */
import { HestiaElement, css, definePlugin, html, nothing, tr } from '@hestia/webui-sdk';
import { API, call } from './characters';
import type { Character, Role } from './characters';

const EFFECT: Record<string, string> = { none: tr('None'), snow: tr('Snow'), leaves: tr('Leaves'), petals: tr('Petals'), sun: tr('alt::Sun'),
  hearts: tr('Hearts'), confetti: tr('Confetti'), pumpkins: tr('Pumpkins'), stars: tr('Stars'), fireworks: tr('Fireworks') };

const ddmm = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

const styles = css`
  .between { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .sw { width: 22px; height: 22px; border-radius: 50%; border: 1px solid var(--border-strong); display: inline-block; }
  .bg { width: 100%; max-height: 180px; object-fit: cover; border-radius: var(--radius-lg); }
  .prof { display: flex; gap: 10px; align-items: center; padding: 8px 2px; border-bottom: 1px solid var(--border); }
  .prof:last-child { border-bottom: 0; }
  .form { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); }
`;

export class AphroditeLook extends HestiaElement {
  static properties = { ...HestiaElement.properties, now: { state: true }, characters: { state: true }, drawable: { state: true }, profiles: { state: true },
                        soon: { state: true }, edit: { state: true } };
  declare now: any;
  declare characters: Character[];
  declare drawable: Record<Role, string[]>;
  private timer = 0;
  declare profiles: any[];
  declare soon: any[];
  declare edit: any;
  static styles = [...HestiaElement.styles, styles];
  constructor() { super(); this.now = undefined; this.characters = []; this.drawable = { assistant: [], pet: [] }; this.profiles = []; this.soon = []; this.edit = null; }
  connectedCallback() { super.connectedCallback(); this.load(); this.onHost('refresh', () => this.load()); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); }
  async load() {
    const [n, p, pr, u] = await Promise.all([call(this.host, 'GET', '/now', undefined, { client: 'webui' }), call(this.host, 'GET', '/characters'),
      call(this.host, 'GET', '/profiles'), call(this.host, 'GET', '/upcoming', undefined, { days: 90 })]);
    this.now = n.ok ? n.data : null;
    this.characters = p.ok ? p.data.items : [];
    this.profiles = pr.ok ? pr.data.items : [];
    if (p.ok && p.data.drawable) this.drawable = p.data.drawable;
    this.soon = u.ok ? u.data.items.slice(1, 8) : [];
    this.wait();
  }
  /** While something is being drawn the page looks at it again; what is on the site changes with every drawing. */
  private wait() {
    clearTimeout(this.timer);
    if (this.isConnected && this.characters.some(c => Object.keys(c.making ?? {}).length)) this.timer = window.setTimeout(() => this.cast(), 5000);
  }
  private async cast() {
    const p = await call(this.host, 'GET', '/characters');
    if (p.ok) {
      const on = (cs: Character[]) => [this.now?.assistant?.id, this.now?.pet?.id].map(id => cs.find(c => c.id === id)?.sheet).join();
      const before = on(this.characters);
      this.characters = p.data.items;
      if (before !== on(this.characters)) {
        const n = await call(this.host, 'GET', '/now', undefined, { client: 'webui' });
        if (n.ok) this.now = n.data;
        this.host.event?.('changed');
      }
    }
    this.wait();
  }
  private async choose(body: any) {
    const r = await call(this.host, 'PUT', '/choice/webui', body);
    if (r.ok) { this.host.toast(tr('Done'), 'success'); this.load(); }
  }
  private async regenerate(profile: string) {
    const r = await call(this.host, 'POST', '/tools/generate', { profile });
    if (r.ok) this.host.toast(r.data.jobs?.some((j: any) => j.status === 'failed') ? tr('The image generator is not ready') : tr('Requests: they arrive when ready'), 'info');
  }
  private async saveProfile() {
    const e = this.edit;
    const body = { name: e.name, effect: e.effect, prompt: e.prompt || '', palette: { accent: e.accent || undefined, accent2: e.accent2 || undefined },
      when: e.from || e.to ? { from: e.from || '', to: e.to || '' } : null };
    const r = e.id ? await call(this.host, 'PUT', `/profiles/${e.id}`, body) : await call(this.host, 'POST', '/profiles', body);
    if (r.ok) { this.edit = null; this.load(); }
  }
  private profileEditor() {
    const e = this.edit;
    const set = (k: string) => (ev: any) => { this.edit = { ...this.edit, [k]: ev.detail ?? ev.target.value }; };
    return html`<div class="card col"><div class="form">
        <hxk-field label=${tr("Name")} .value=${e.name || ''} @change=${set('name')}></hxk-field>
        <hxk-field label=${tr("Effect")} type="enum" .options=${Object.entries(EFFECT).map(([value, label]) => ({ value, label }))} .value=${e.effect || 'none'} @change=${set('effect')}></hxk-field>
        <label class="col small">${tr("Colour")}<input type="color" .value=${e.accent || '#7C3AED'} @input=${set('accent')}></label>
        <label class="col small">${tr("Second colour")}<input type="color" .value=${e.accent2 || '#DB2777'} @input=${set('accent2')}></label>
        <hxk-field label=${tr("From (MM-DD)")} placeholder="12-08" .value=${e.from || ''} @change=${set('from')}></hxk-field>
        <hxk-field label=${tr("To (MM-DD)")} placeholder="01-06" .value=${e.to || ''} @change=${set('to')}></hxk-field></div>
      <hxk-field label=${tr("Background (description for the generator, in English)")} type="textarea" .value=${e.prompt || ''} @change=${set('prompt')}></hxk-field>
      <div class="row"><hxk-button variant="primary" @click=${() => this.saveProfile()}>${tr("Save")}</hxk-button><hxk-button variant="ghost" @click=${() => { this.edit = null; }}>${tr("Cancel")}</hxk-button></div></div>`;
  }
  render() {
    const n = this.now;
    if (n === undefined) return html`<hxk-state kind="loading"></hxk-state>`;
    if (n === null) return html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`;
    const p = n.profile;
    return html`<div class="page">
      <hxk-page-head heading=${tr("Look")} sub=${tr("Colours and effects by season and by occasion, and who lives on the site")} ask=${tr("Look")}></hxk-page-head>
      <div class="card col">
        <div class="between"><div><h3>${p.name}</h3><div class="small muted">${n.why}</div></div>
          <hxk-field type="bool" label=${tr("Automatic themes")} .value=${n.auto} @change=${(e: any) => this.choose({ auto: e.detail })}></hxk-field></div>
        <div class="row">${p.palette.accent ? html`<span class="sw" style="background:${p.palette.accent}"></span>` : nothing}
          ${p.palette.accent2 ? html`<span class="sw" style="background:${p.palette.accent2}"></span>` : nothing}
          <span class="small muted">${tr("Effect:")} ${EFFECT[p.effect] || p.effect}</span></div>
        ${p.background ? html`<img class="bg" src=${this.host.image(`${API}/image/${p.background}`)} alt="">` : nothing}
        ${this.soon.length ? html`<div class="small muted">${tr("Next:")} ${this.soon.map(s => `${ddmm(s.date)} ${s.why}`).join(' · ')}</div>` : nothing}
      </div>
      <div class="card col">
        <div><h3>${tr("Characters")}</h3><div class="small muted">${tr("They live on the site: drag them where you like, tap {assistant} to chat, hold to talk.")}</div></div>
        <aphrodite-cast .host=${this.host} .items=${this.characters} .drawable=${this.drawable} .now=${{ assistant: n.assistant, pet: n.pet }} @choose=${(e: any) => this.choose(e.detail)}
          @changed=${() => this.load()}></aphrodite-cast>
      </div>
      <div class="card col">
        <div class="between"><h3>${tr("Profiles")}</h3><hxk-button size="sm" icon="plus" @click=${() => { this.edit = { effect: 'none', accent: '#7C3AED', accent2: '#DB2777' }; }}>${tr("New")}</hxk-button></div>
        <div class="small muted">${tr("They turn on by themselves: one of your special days, then the holidays, then the season. A profile with dates applies on those days.")}</div>
        ${this.edit ? this.profileEditor() : nothing}
        ${this.profiles.filter(x => x.id !== 'standard').map(x => html`<div class="prof">
          ${x.palette?.accent ? html`<span class="sw" style="background:${x.palette.accent}"></span>` : html`<span class="sw"></span>`}
          <div class="grow"><div>${x.name}${x.id === p.key ? html` <hxk-badge tone="accent">${tr("now")}</hxk-badge>` : nothing}</div>
            <div class="small muted">${EFFECT[x.effect] || x.effect}${x.when ? tr(" · from {0} to {1}", x.when.from, x.when.to) : ''}${x.background ? tr(' · with background') : ''}</div></div>
          ${x.prompt ? html`<hxk-button size="sm" variant="ghost" icon="refresh" title=${tr("Regenerate the background")} @click=${() => this.regenerate(x.id)}></hxk-button>` : nothing}
          <hxk-button size="sm" variant="ghost" icon="edit" @click=${() => { this.edit = { ...x, accent: x.palette?.accent, accent2: x.palette?.accent2, from: x.when?.from, to: x.when?.to }; }}></hxk-button></div>`)}
      </div>
    </div>`;
  }
}

definePlugin({ 'aphrodite-look': AphroditeLook });
