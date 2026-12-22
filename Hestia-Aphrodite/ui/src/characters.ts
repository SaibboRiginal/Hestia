/**
 * The characters of the page «Look» (docs/work/2026-12-22-mascot-game): a sheet played on a canvas, and the choice of
 * who lives on the site with moving previews. The site itself moves them (WebUI `layout/characters`).
 */
import { HestiaElement, LitElement, assistantName, css, definePlugin, html, nothing, tr } from '@hestia/webui-sdk';

export type Role = 'assistant' | 'pet';
export interface Anim { row: number; frames: number; fps: number; loop: boolean }
export interface Character {
  id: string; name: string; role: Role; builtin?: boolean; look?: string; sheet: string; frame: { w: number; h: number };
  scale: number; feet: number; animations: Record<string, Anim>;
}

export const API = '/api/appearance';
export const ANIMATION: Record<string, string> = {
  idle: tr('Still'), look: tr('Watches'), fly: tr('Flies'), think: tr('Thinks'), talk: tr('Talks'), listen: tr('Listens'), sleep: tr('Sleeps'),
  happy: tr('pose::Happy'), wave: tr('Waves'), point: tr('Points'), judge: tr('Judges'), eyeroll: tr('Rolls the eyes'), sigh: tr('Sighs'),
  facepalm: tr('Facepalm'), comfort: tr('Comforts'), held: tr('In hand'), walk: tr('Walks'), run: tr('pose::Runs'), jump: tr('Jumps'),
  fall: tr('Falls'), land: tr('Lands'), sit: tr('Sits'), play: tr('Plays'), groom: tr('Washes'),
};
/** What a preview shows by itself, one after the other. */
const SHOW: Record<Role, string[]> = {
  assistant: ['idle', 'look', 'wave', 'talk', 'think', 'judge', 'happy', 'listen', 'sleep'],
  pet: ['idle', 'walk', 'run', 'jump', 'sit', 'groom', 'play', 'sleep'],
};

/** `<aphrodite-sprite>`: plays one animation of a sheet, or shows them in turn (`play` empty). */
export class AphroditeSprite extends LitElement {
  static properties = { src: {}, char: { attribute: false }, play: {}, zoom: { type: Number } };
  declare src: string;
  declare char: Character | null;
  declare play: string;
  declare zoom: number;
  static styles = css`:host { display: inline-block; line-height: 0; } canvas { image-rendering: pixelated; }`;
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
    if (!c || !this.img || !canvas) return;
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
    return c ? html`<canvas width=${c.frame.w} height=${c.frame.h} style="width:${c.frame.w * this.zoom}px;height:${c.frame.h * this.zoom}px"></canvas>` : nothing;
  }
}

const styles = css`
  .role { display: grid; gap: 10px; } .role + .role { margin-top: 18px; }
  .cast { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(116px, 1fr)); }
  .who { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 6px; min-height: 150px; padding: 12px 8px 10px;
    border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface-2); color: var(--text); cursor: pointer; font: inherit; font-size: 13px; }
  .who:hover { border-color: var(--border-strong); }
  .who[aria-pressed=true] { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .who:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
  .who .none { flex: 1; display: grid; place-items: center; color: var(--text-3); }
  .stage { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
  .poses { display: flex; flex-wrap: wrap; gap: 6px; flex: 1; min-width: 200px; }
  .pose { padding: 5px 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); color: var(--text-2); font: inherit; font-size: 12.5px; cursor: pointer; }
  .pose[aria-pressed=true] { border-color: var(--accent); color: var(--accent); }
  .pose:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
`;

/** `<aphrodite-cast>`: the two choices, each with its previews; `now` = what the site shows. Event `choose` {role: id}. */
export class AphroditeCast extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { attribute: false }, now: { attribute: false }, pose: { state: true } };
  declare items: Character[];
  declare now: Record<Role, Character | null>;
  declare pose: Record<Role, string>;
  static styles = [...HestiaElement.styles, styles];
  constructor() { super(); this.items = []; this.now = { assistant: null, pet: null }; this.pose = { assistant: '', pet: '' }; }
  private src(c: Character) { return this.host.image(`${API}/image/${encodeURIComponent(c.sheet)}`); }
  private choose(role: Role, id: string) { this.dispatchEvent(new CustomEvent('choose', { detail: { [role]: id } })); }
  private part(role: Role, title: string, about: string) {
    const on = this.now[role], rows = this.items.filter(c => c.role === role);
    return html`<div class="role"><div><b>${title}</b><div class="small muted">${about}</div></div>
      <div class="cast">
        ${rows.map(c => html`<button class="who" aria-pressed=${on?.id === c.id} @click=${() => this.choose(role, c.id)}>
          <aphrodite-sprite .char=${c} .src=${this.src(c)} .zoom=${role === 'pet' ? 2 : 1.5}></aphrodite-sprite><span>${c.name}</span></button>`)}
        <button class="who" aria-pressed=${!on} @click=${() => this.choose(role, 'none')}><span class="none"><hxk-icon name="x" size="22"></hxk-icon></span><span>${tr('Nobody')}</span></button>
      </div>
      ${on ? html`<div class="stage"><aphrodite-sprite .char=${on} .src=${this.src(on)} .play=${this.pose[role] || 'idle'} .zoom=${role === 'pet' ? 3 : 2}></aphrodite-sprite>
        <div class="poses">${Object.keys(on.animations).map(n => html`<button class="pose" aria-pressed=${(this.pose[role] || 'idle') === n}
          @click=${() => { this.pose = { ...this.pose, [role]: n }; }}>${ANIMATION[n] ?? n}</button>`)}</div></div>` : nothing}
    </div>`;
  }
  render() {
    return html`<div class="col">${this.part('assistant', assistantName(), tr('Stays where you put it: it watches, thinks, talks, listens and has an opinion on what the pet does.'))}
      ${this.part('pet', tr('Pet'), tr('Lives on the blocks of the page: it explores, plays, follows the pointer, sleeps when it is tired.'))}</div>`;
  }
}

definePlugin({ 'aphrodite-sprite': AphroditeSprite, 'aphrodite-cast': AphroditeCast });
