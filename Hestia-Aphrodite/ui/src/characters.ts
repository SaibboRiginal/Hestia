/**
 * The characters of the page «Look» (docs/work/2026-12-22-mascot-game): a sheet played on a canvas, and the choice of
 * who lives on the site with moving previews. The site itself moves them (WebUI `layout/characters`).
 */
import type { ApiResult, HestiaHost, HttpMethod } from '@hestia/webui-sdk';
import { HestiaElement, LitElement, assistantName, css, definePlugin, html, nothing, tr } from '@hestia/webui-sdk';

export type Role = 'assistant' | 'pet';
export interface Anim { row: number; frames: number; fps: number; loop: boolean }
export interface Character {
  id: string; name: string; role: Role; builtin?: boolean; look?: string; sheet: string; frame: { w: number; h: number };
  scale: number; feet: number; animations: Record<string, Anim>;
  /** Only the owner's: the drawings of each pose (files), the poses turned the other way, what is being drawn, what failed. */
  style?: 'pixel' | 'drawn'; poses?: Record<string, string[]>; mirror?: string[]; making?: Record<string, string>; failed?: Record<string, string>;
}

export const API = '/api/appearance';
export const ANIMATION: Record<string, string> = {
  idle: tr('Still'), look: tr('Watches'), fly: tr('Flies'), think: tr('Thinks'), talk: tr('Talks'), listen: tr('Listens'), sleep: tr('Sleeps'),
  happy: tr('pose::Happy'), wave: tr('Waves'), point: tr('Points'), judge: tr('Judges'), eyeroll: tr('Rolls the eyes'), sigh: tr('Sighs'),
  facepalm: tr('Facepalm'), comfort: tr('Comforts'), held: tr('In hand'), walk: tr('Walks'), run: tr('pose::Runs'), jump: tr('Jumps'),
  fall: tr('Falls'), land: tr('Lands'), sit: tr('Sits'), play: tr('Plays'), groom: tr('Washes'),
  surprised: tr('Surprised'), dizzy: tr('Dizzy'), sulk: tr('Sulks'),
};
const STYLE: Record<string, string> = { pixel: tr('Pixel art'), drawn: tr('Drawn') };
const WHY: Record<string, string> = { not_configured: tr('The image generator is not linked yet.'), unreachable: tr('The image generator is not ready'),
  no_model: tr('ComfyUI has no model: put one in its «checkpoints» folder.') };

export async function call<T = any>(host: HestiaHost, method: HttpMethod, path: string, body?: unknown, query?: Record<string, any>): Promise<ApiResult<T>> {
  const r = await host.api<T>(method, `${API}${path}`, { body, query });
  if (!r.ok && method !== 'GET') host.toast(r.status === 0 ? tr('Not reachable, try again') : r.error || tr('Error'), 'warning');
  return r;
}

/** Asks for pictures and gives them as they are: `host.upload` makes a JPEG, that loses the transparency and the frames of a GIF. */
function pictures(many: boolean): Promise<string[]> {
  return new Promise(done => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/png,image/webp,image/gif,image/jpeg';
    input.multiple = many;
    input.onchange = async () => done(await Promise.all([...input.files ?? []].slice(0, 12).map(f => new Promise<string>(ok => {
      const r = new FileReader();
      r.onload = () => ok(String(r.result));
      r.readAsDataURL(f);
    }))));
    input.oncancel = () => done([]);
    input.click();
  });
}

/** What a preview shows by itself, one after the other. */
const SHOW: Record<Role, string[]> = {
  assistant: ['idle', 'look', 'wave', 'talk', 'think', 'judge', 'happy', 'surprised', 'listen', 'sleep'],
  pet: ['idle', 'walk', 'run', 'jump', 'sit', 'groom', 'play', 'dizzy', 'sulk', 'sleep'],
};

/** `<aphrodite-sprite>`: plays one animation of a sheet, or shows them in turn (`play` empty). */
export class AphroditeSprite extends LitElement {
  static properties = { src: {}, char: { attribute: false }, play: {}, zoom: { type: Number } };
  declare src: string;
  declare char: Character | null;
  declare play: string;
  declare zoom: number;
  static styles = css`:host { display: inline-block; line-height: 0; } canvas { image-rendering: pixelated; } canvas.soft { image-rendering: auto; }`;
  private img: HTMLImageElement | null = null;
  private loaded = '';
  private raf = 0;
  private seen = '';
  constructor() { super(); this.src = ''; this.char = null; this.play = ''; this.zoom = 2; }
  connectedCallback() { super.connectedCallback(); this.tick(); }
  disconnectedCallback() { super.disconnectedCallback(); cancelAnimationFrame(this.raf); }
  willUpdate() {
    if (this.src === this.loaded) return;
    this.loaded = this.src;
    this.img = null;
    this.seen = '';
    const img = new Image();
    img.onload = () => { if (this.loaded === img.dataset['src']) this.img = img; };
    img.dataset['src'] = this.src;
    if (this.src) img.src = this.src;
  }
  private tick = () => {
    this.raf = requestAnimationFrame(this.tick);
    const c = this.char, canvas = this.renderRoot?.querySelector?.('canvas');
    if (!c?.frame || !this.img || !canvas) return;
    const t = performance.now() / 1000;
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset['motion'] === 'off';
    const list = SHOW[c.role].filter(n => c.animations[n]);
    const name = this.play && c.animations[this.play] ? this.play : still ? 'idle' : list[Math.floor(t / 2.2) % list.length] ?? 'idle';
    const a = c.animations[name];
    if (!a) return;
    // A one-off movement (jump, landing) starts again after a pause: here it is a preview.
    const i = still && !this.play ? 0 : a.loop ? Math.floor(t * a.fps) % a.frames : Math.min(a.frames - 1, Math.floor(t * a.fps) % (a.frames + 4));
    const key = `${name}:${i}`;
    if (key === this.seen) return;
    this.seen = key;
    const g = canvas.getContext('2d')!;
    g.clearRect(0, 0, c.frame.w, c.frame.h);
    g.drawImage(this.img, i * c.frame.w, a.row * c.frame.h, c.frame.w, c.frame.h, 0, 0, c.frame.w, c.frame.h);
  };
  updated() { this.seen = ''; }
  render() {
    const c = this.char;
    return c?.frame ? html`<canvas class=${c.scale < 1 ? 'soft' : ''} width=${c.frame.w} height=${c.frame.h} style="width:${c.frame.w * c.scale * this.zoom / 2}px;height:${c.frame.h * c.scale * this.zoom / 2}px"></canvas>` : nothing;
  }
}

const styles = css`
  .role { display: grid; gap: 10px; } .role + .role { margin-top: 18px; }
  .cast { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(116px, 1fr)); }
  .slot, .who { min-width: 0; } .who { overflow: hidden; }           /* a wide frame is mostly empty: its sides are cut, not the card */
  .who { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 6px; min-height: 150px; padding: 12px 8px 10px;
    border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface-2); color: var(--text); cursor: pointer; font: inherit; font-size: 13px; }
  .who:hover { border-color: var(--border-strong); }
  .who[aria-pressed=true] { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .who:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
  .who .none { flex: 1; display: grid; place-items: center; color: var(--text-3); }
  .slot { position: relative; display: grid; } .slot .edit { position: absolute; top: 4px; right: 4px; }
  .who.new { border-style: dashed; background: none; }
  .between { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .spin { animation: spin 1.2s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
  .sheet { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(132px, 1fr)); }
  .one { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 8px 6px 4px; border: 1px solid var(--border); border-radius: var(--radius-md); }
  .pic { height: 92px; display: grid; place-items: center; color: var(--text-3); } .pic img { max-width: 116px; max-height: 92px; } .pic .flip { transform: scaleX(-1); }
  .tools { display: flex; min-height: 28px; }
  @media (prefers-reduced-motion: reduce) { .spin { animation: none; } }
  .stage { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
  .poses { display: flex; flex-wrap: wrap; gap: 6px; flex: 1; min-width: 200px; }
  .pose { padding: 5px 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); color: var(--text-2); font: inherit; font-size: 12.5px; cursor: pointer; }
  .pose[aria-pressed=true] { border-color: var(--accent); color: var(--accent); }
  .pose:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
`;

/** `<aphrodite-cast>`: the two choices, each with its previews; `now` = what the site shows. Events: `choose` {role: id},
 *  `changed` (a character was made, changed or deleted). */
export class AphroditeCast extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { attribute: false }, drawable: { attribute: false }, now: { attribute: false },
                        pose: { state: true }, open: { state: true }, draft: { state: true }, busy: { state: true } };
  declare items: Character[];
  declare drawable: Record<Role, string[]>;
  declare now: Record<Role, Character | null>;
  declare pose: Record<Role, string>;
  /** The character being changed. */
  declare open: string;
  declare draft: { role: Role; name: string; look: string; style: 'pixel' | 'drawn' } | null;
  declare busy: boolean;
  static styles = [...HestiaElement.styles, styles];
  constructor() {
    super();
    this.items = []; this.drawable = { assistant: [], pet: [] }; this.now = { assistant: null, pet: null };
    this.pose = { assistant: '', pet: '' }; this.open = ''; this.draft = null; this.busy = false;
  }
  private src(c: Character) { return this.host.image(`${API}/image/${encodeURIComponent(c.sheet)}`); }
  private choose(role: Role, id: string) { this.dispatchEvent(new CustomEvent('choose', { detail: { [role]: id } })); }
  private async send(method: HttpMethod, path: string, body?: unknown) {
    this.busy = true;
    const r = await call<Character>(this.host, method, `/characters${path}`, body);
    this.busy = false;
    if (r.ok) this.dispatchEvent(new CustomEvent('changed'));
    return r;
  }
  private async make(files: string[] = []) {
    const d = this.draft!;
    if (!d.name.trim()) { this.host.toast(tr('Give it a name'), 'warning'); return; }
    if (!files.length && !d.look.trim()) { this.host.toast(tr('Describe how it looks'), 'warning'); return; }
    const r = await this.send('POST', '', { ...d, ...(files.length ? { pictures: files } : {}) });
    if (r.ok) { this.open = r.data.id; this.draft = null; }
  }
  private async own(cid: string, pose: string) {
    const files = await pictures(true);
    if (files.length) await this.send('PUT', `/${cid}/poses/${pose}`, { pictures: files });
  }
  private why(c: Character) {
    const w = Object.values(c.failed ?? {})[0];
    return w ? html`<div class="row wrap small"><hxk-icon name="alert" size="16"></hxk-icon><span>${WHY[w] || w}</span>
      ${WHY[w] ? html`<hxk-button size="sm" icon="link" @click=${() => this.host.openConnection('apollo.comfyui')}>${tr('Link ComfyUI')}</hxk-button>` : nothing}</div>` : nothing;
  }
  private creator(d: NonNullable<AphroditeCast['draft']>) {
    const set = (k: string) => (e: any) => { this.draft = { ...this.draft!, [k]: e.detail ?? e.target.value }; };
    return html`<div class="card col"><b>${d.role === 'pet' ? tr('New pet') : tr('New figure for {assistant}')}</b>
      <div class="row wrap"><hxk-field label=${tr('Name')} .value=${d.name} @change=${set('name')}></hxk-field>
        <hxk-field label=${tr('Style')} type="enum" .options=${Object.entries(STYLE).map(([value, label]) => ({ value, label }))} .value=${d.style} @change=${set('style')}></hxk-field></div>
      <hxk-field label=${tr('How it looks')} type="textarea" .value=${d.look} @change=${set('look')}
        placeholder=${d.role === 'pet' ? tr('A small blue dragon with a yellow scarf') : tr('Long silver hair, violet eyes, a white and gold dress')}></hxk-field>
      <div class="small muted">${tr('ComfyUI draws it in some poses, it takes a few minutes. Or start from a drawing of yours on a plain or transparent background: it moves with that one alone.')}</div>
      <div class="row wrap"><hxk-button variant="primary" icon="sparkle" ?loading=${this.busy} @click=${() => this.make()}>${tr('Draw it')}</hxk-button>
        <hxk-button icon="upload" ?disabled=${this.busy} @click=${async () => { const f = await pictures(true); if (f.length) await this.make(f); }}>${tr('Use a drawing of mine')}</hxk-button>
        <hxk-button variant="ghost" @click=${() => { this.draft = null; }}>${tr('Cancel')}</hxk-button></div></div>`;
  }
  /** Every pose with its drawing, to change one by one; the animations without a drawing use the nearest pose. */
  private editor(c: Character) {
    const drawn = c.poses ?? {}, making = c.making ?? {}, failed = c.failed ?? {}, can = this.drawable[c.role] ?? [];
    const names = [...new Set(['idle', ...can, ...Object.keys(drawn)])];
    const more = Object.keys(c.animations ?? {}).filter(n => !names.includes(n));
    const mirror = (n: string) => this.send('PUT', `/${c.id}`, { mirror: c.mirror?.includes(n) ? c.mirror.filter(x => x !== n) : [...c.mirror ?? [], n] });
    return html`<div class="card col">
      <div class="between"><b>${c.name}</b><hxk-button size="sm" variant="ghost" icon="x" title=${tr('Close')} @click=${() => { this.open = ''; }}></hxk-button></div>
      <div class="row wrap"><hxk-field label=${tr('Name')} .value=${c.name} @change=${(e: any) => this.send('PUT', `/${c.id}`, { name: e.detail })}></hxk-field>
        ${c.poses ? html`<hxk-field label=${tr('Style')} type="enum" .options=${Object.entries(STYLE).map(([value, label]) => ({ value, label }))} .value=${c.style || 'pixel'}
          @change=${(e: any) => this.send('PUT', `/${c.id}`, { style: e.detail })}></hxk-field>` : nothing}</div>
      <hxk-field label=${tr('How it looks')} type="textarea" .value=${c.look || ''} @change=${(e: any) => this.send('PUT', `/${c.id}`, { look: e.detail })}></hxk-field>
      ${this.why(c)}
      ${c.poses ? html`<div class="sheet">${names.map(n => html`<div class="one"><div class="pic">
          ${making[n] ? html`<hxk-icon class="spin" name="refresh" size="22"></hxk-icon>`
            : drawn[n] ? html`<img class=${c.mirror?.includes(n) ? 'flip' : ''} loading="lazy" src=${this.host.image(`${API}/image/${drawn[n][0]}`)} alt="">`
            : html`<hxk-icon name=${failed[n] ? 'alert' : 'camera'} size="22"></hxk-icon>`}</div>
          <div class="small">${ANIMATION[n] ?? n}${drawn[n]?.length > 1 ? html` <span class="muted">×${drawn[n].length}</span>` : nothing}</div>
          <div class="tools">
            ${can.includes(n) && c.look && (n === 'idle' || drawn['idle']) ? html`<hxk-button size="sm" variant="ghost" icon="refresh" title=${tr('Draw it again')} aria-label=${tr('Draw it again')} ?disabled=${this.busy}
              @click=${() => this.send('POST', `/${c.id}/draw`, { poses: [n] })}></hxk-button>` : nothing}
            <hxk-button size="sm" variant="ghost" icon="upload" title=${tr('Use a drawing of mine')} aria-label=${tr('Use a drawing of mine')} @click=${() => this.own(c.id, n)}></hxk-button>
            ${drawn[n] ? html`<hxk-button size="sm" variant="ghost" icon="repeat" title=${tr('Turn it the other way')} aria-label=${tr('Turn it the other way')} @click=${() => mirror(n)}></hxk-button>` : nothing}
            ${drawn[n] && n !== 'idle' ? html`<hxk-button size="sm" variant="ghost" icon="trash" title=${tr('Delete the drawing')} aria-label=${tr('Delete the drawing')}
              @click=${() => this.send('DELETE', `/${c.id}/poses/${n}`)}></hxk-button>` : nothing}</div></div>`)}</div>
        <div class="small muted">${tr('They look to the right. Several pictures or an animated GIF = the frames of that pose. A pose without a drawing moves with the nearest one.')}</div>
        ${more.length && drawn['idle'] ? html`<div class="row wrap"><span class="small muted">${tr('Add a drawing for:')}</span>
          ${more.map(n => html`<button class="pose" @click=${() => this.own(c.id, n)}>${ANIMATION[n] ?? n}</button>`)}</div>` : nothing}` : nothing}
      <div class="row wrap">${c.look && c.poses ? html`<hxk-button icon="sparkle" ?disabled=${this.busy || !!Object.keys(making).length} @click=${() => this.send('POST', `/${c.id}/draw`, {})}>${tr('Draw everything again')}</hxk-button>` : nothing}
        <hxk-button variant="ghost" icon="trash" @click=${async () => {
          if (await this.host.confirm(tr('Delete «{0}»?', c.name), tr('Its drawings are deleted too.'), { label: tr('Delete'), danger: true })) { this.open = ''; await this.send('DELETE', `/${c.id}`); }
        }}>${tr('Delete')}</hxk-button></div></div>`;
  }
  private choices(role: Role, title: string, about: string) {
    const on = this.now[role], rows = this.items.filter(c => c.role === role), open = rows.find(c => c.id === this.open);
    return html`<div class="role"><div><b>${title}</b><div class="small muted">${about}</div></div>
      <div class="cast">
        ${rows.map(c => html`<div class="slot"><button class="who" aria-pressed=${on?.id === c.id} @click=${() => { if (c.sheet) this.choose(role, c.id); else this.open = c.id; }}>
          ${c.sheet ? html`<aphrodite-sprite .char=${c} .src=${this.src(c)} .zoom=${role === 'pet' ? 2 : 1.5}></aphrodite-sprite>`
            : html`<span class="none"><hxk-icon class=${Object.keys(c.making ?? {}).length ? 'spin' : ''} name=${Object.keys(c.making ?? {}).length ? 'refresh' : 'alert'} size="22"></hxk-icon></span>`}
          <span>${c.name}</span></button>
          ${c.builtin ? nothing : html`<hxk-button class="edit" size="sm" variant="ghost" icon="edit" title=${tr('Change')} aria-label=${tr('Change')} @click=${() => { this.open = this.open === c.id ? '' : c.id; }}></hxk-button>`}</div>`)}
        <button class="who" aria-pressed=${!on} @click=${() => this.choose(role, 'none')}><span class="none"><hxk-icon name="x" size="22"></hxk-icon></span><span>${tr('Nobody')}</span></button>
        <button class="who new" @click=${() => { this.draft = { role, name: '', look: '', style: 'pixel' }; }}><span class="none"><hxk-icon name="plus" size="22"></hxk-icon></span><span>${tr('New')}</span></button>
      </div>
      ${this.draft?.role === role ? this.creator(this.draft) : nothing}
      ${open ? this.editor(open) : nothing}
      ${on ? html`<div class="stage"><aphrodite-sprite .char=${on} .src=${this.src(on)} .play=${this.pose[role] || 'idle'} .zoom=${role === 'pet' ? 3 : 2}></aphrodite-sprite>
        <div class="poses">${Object.keys(on.animations).map(n => html`<button class="pose" aria-pressed=${(this.pose[role] || 'idle') === n}
          @click=${() => { this.pose = { ...this.pose, [role]: n }; }}>${ANIMATION[n] ?? n}</button>`)}</div></div>` : nothing}
    </div>`;
  }
  render() {
    return html`<div class="col">${this.choices('assistant', assistantName(), tr('Stays where you put it: it watches, thinks, talks, listens and has an opinion on what the pet does.'))}
      ${this.choices('pet', tr('Pet'), tr("Lives on the blocks of the page: it explores, plays, sleeps when it is tired. Click it to play, stroke it with the pointer or leave it in {assistant}'s arms."))}</div>`;
  }
}

definePlugin({ 'aphrodite-sprite': AphroditeSprite, 'aphrodite-cast': AphroditeCast });
