import { tr } from '../core/i18n';
import { Cell, Cols, MAX_H, ROW, arranged, colsOf, keep, minW, moved, place, sizeName, wish } from './board-layout';

/**
 * `<hx-board key="home">`: the one grid of the site, for the home, the widgets and the pages of the modules (plugins use the tag as it is,
 * it is a plain custom element). Its children are the blocks:
 *   `data-block="id"`          who it is (what is saved is under this name)
 *   `data-cells="4 3 2 2"`     width and height in cells on a computer (12 columns), then on a phone (4); a height of 1 = as tall as what is inside
 *   `data-fixed="all|wide"`    the height counts from the start (wide = not on a phone); otherwise a block grows with its content
 * While `editing` the owner drags a block anywhere, pulls its right or lower border or the handle in the corner; everything stays on the cells.
 * Saved by itself under `key` for each width of the screen. Attributes: `arrange` = a button of its own to start, `removable`, `configurable`
 * = the two small buttons on every block. Events (detail = id): `block-remove`, `block-configure`; `board-sizes` ({id: s|m|l|xl}), `board-done`.
 */
type Store = { get(key: string): Record<string, unknown>; set(key: string, value: Record<string, unknown> | null): void };
type Hand = { id: string; how: 'move' | 'w' | 'h' | 'wh'; x: number; y: number; dx: number; dy: number; width: number; height: number; far: boolean; pointer: number };

const CSS = `
  :host { display: grid; gap: var(--board-gap, 14px); grid-auto-rows: ${ROW}px; position: relative; }
  :host([hidden]) { display: none; }
  ::slotted(*) { min-width: 0; min-height: 0; box-sizing: border-box !important; margin: 0 !important; }
  ::slotted(:not([data-own])) { align-self: start; min-height: 100% !important; }
  ::slotted([data-measure]) { min-height: 0 !important; }
  ::slotted([data-own]) { contain: size; overflow: auto; }
  ::slotted([data-held]) { z-index: 6; opacity: .92; }
  .f { position: relative; z-index: 5; border: 2px dashed color-mix(in srgb, var(--accent) 55%, transparent); border-radius: var(--board-round, 24px); cursor: grab; touch-action: pan-y; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .f:focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; }
  .f.held { border-style: solid; background: var(--accent-soft); z-index: 4; cursor: grabbing; }
  .f i { position: absolute; touch-action: none; }
  .w { top: 24px; bottom: 30px; right: -9px; width: 20px; cursor: ew-resize; } .h { left: 24px; right: 30px; bottom: -9px; height: 20px; cursor: ns-resize; }
  .w::after, .h::after { content: ""; position: absolute; border-radius: 9px; background: var(--accent); opacity: .7; }
  .w::after { top: 50%; left: 5px; width: 5px; height: 26px; margin-top: -13px; } .h::after { left: 50%; top: 5px; height: 5px; width: 26px; margin-left: -13px; }
  .c { right: -8px; bottom: -8px; width: 40px; height: 40px; cursor: nwse-resize; }
  .c::after { content: ""; position: absolute; right: 10px; bottom: 10px; width: 16px; height: 16px; border: solid var(--accent); border-width: 0 5px 5px 0; border-radius: 0 0 14px 0; }
  .t { position: absolute; top: 6px; right: 6px; display: flex; gap: 6px; }
  button { display: grid; place-items: center; cursor: pointer; font: 600 14px var(--font-sans); color: var(--text); }
  .t button { width: 34px; height: 34px; padding: 0; border: 0; border-radius: 50%; background: var(--text); color: var(--bg); }
  svg { width: 15px; height: 15px; fill: none; stroke: currentColor; stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
  .bar { grid-column: 1 / -1; position: sticky; bottom: 8px; z-index: 7; justify-self: center; display: flex; gap: 6px; padding: 6px; border-radius: 999px; border: 1px solid var(--border); background: linear-gradient(var(--surface), var(--surface)), var(--bg); box-shadow: var(--shadow-3); }
  .bar button { min-height: 40px; padding: 0 16px; border: 0; border-radius: 999px; background: none; white-space: nowrap; } .bar button:disabled { opacity: .4; cursor: default; }
  .bar .ok { background: var(--accent); color: var(--accent-contrast); }
  .start { grid-column: 1 / -1; justify-self: end; min-height: 36px; padding: 0 14px; border: 1px solid var(--border); border-radius: 999px; background: none; color: var(--text-2); font-weight: 500; }
  .start:hover { color: var(--text); background: var(--surface-2); }`;
const X = '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>', DIALS = '<svg viewBox="0 0 24 24"><path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.500"/><circle cx="8" cy="17" r="2.500"/></svg>';
const esc = (s: string) => s.replace(/[&"<>]/g, c => `&#${c.charCodeAt(0)};`);

export class BoardElement extends HTMLElement {
  /** Where arrangements are kept (the owner's look, on every device); set once at the start of the site. */
  static store: Store = { get: () => ({}), set: () => undefined };
  static readonly all = new Set<BoardElement>();
  static observedAttributes = ['key', 'editing', 'arrange', 'removable', 'configurable'];

  private root = this.attachShadow({ mode: 'open' });
  private frames!: HTMLElement;
  private cells: Cell[] = [];
  private cols: Cols = 12;
  private hand: Hand | null = null;
  private wait: ReturnType<typeof setTimeout> | undefined;
  private undo: string[] = [];
  private first = '';
  private told = '';
  private sizes = new ResizeObserver(() => this.soon());
  private kids = new MutationObserver(() => this.soon());
  private asked = 0;

  constructor() {
    super();
    this.root.innerHTML = `<style>${CSS}</style><slot></slot><div style="display:contents"></div>`;
    this.frames = this.root.lastElementChild as HTMLElement;
    this.frames.addEventListener('pointerdown', e => this.take(e));
    this.frames.addEventListener('keydown', e => this.keys(e));
    this.frames.addEventListener('click', e => this.press(e));
    this.frames.addEventListener('contextmenu', e => { if (this.editing) e.preventDefault(); });
    // A finger that holds a block moves it; one that slides scrolls the page.
    this.addEventListener('touchmove', e => { if (this.hand) e.preventDefault(); }, { passive: false });
  }
  connectedCallback(): void {
    BoardElement.all.add(this);
    this.sizes.observe(this);
    this.kids.observe(this, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'data-block', 'data-cells'] });
    window.addEventListener('pointermove', this.move); window.addEventListener('pointerup', this.drop); window.addEventListener('pointercancel', this.drop);
    this.load();
  }
  disconnectedCallback(): void {
    BoardElement.all.delete(this);
    this.sizes.disconnect(); this.kids.disconnect(); clearTimeout(this.wait); this.hand = null;
    window.removeEventListener('pointermove', this.move); window.removeEventListener('pointerup', this.drop); window.removeEventListener('pointercancel', this.drop);
  }
  attributeChangedCallback(name: string, was: string | null, now: string | null): void {
    if (was === now || !this.isConnected) return;
    if (name === 'editing') { this.undo = []; this.hand = null; if (now !== null) this.first = JSON.stringify(this.kept()); }
    this.load();
  }

  get editing(): boolean { return this.hasAttribute('editing'); }
  set editing(on: boolean) { this.toggleAttribute('editing', !!on); }
  get key(): string { return this.getAttribute('key') ?? ''; }
  set key(v: string) { this.setAttribute('key', v); }
  /** Back to how it was when the arranging began. */
  restore(): void { if (this.first) { this.store(JSON.parse(this.first)); this.load(); } }

  // ── what is saved
  private kept(): Record<string, unknown> { return this.key ? BoardElement.store.get(this.key) ?? {} : {}; }
  private store(all: Record<string, unknown>): void { if (this.key) BoardElement.store.set(this.key, Object.keys(all).length ? all : null); }
  private save(): void { this.store({ ...this.kept(), [this.cols]: keep(this.cells) }); }

  private blocks(): HTMLElement[] { return ([...this.children] as HTMLElement[]).filter(n => n.dataset['block'] && !n.hidden); }
  /** Reads blocks and arrangement again, and draws. */
  load(): void {
    if (!this.isConnected || !this.clientWidth) return;
    const cols = colsOf(this.clientWidth);
    if (cols !== this.cols) { this.undo = []; this.hand = null; }
    this.cols = cols;
    if (this.hand?.far) return;
    this.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    this.cells = arranged(this.blocks().map(n => wish(n.dataset['block']!, n.dataset['cells'], n.dataset['fixed'])), this.kept()[cols], cols);
    this.measure();
    this.draw();
  }

  /** Something inside changed: once for every frame, not at each word. */
  private soon(): void { if (!this.asked) this.asked = requestAnimationFrame(() => { this.asked = 0; this.load(); }); }
  /** A block whose height nobody chose takes the cells its content needs. */
  private measure(): void {
    const by = new Map(this.blocks().map(n => [n.dataset['block']!, n])), gap = parseFloat(getComputedStyle(this).rowGap) || 0;
    const free = this.cells.filter(c => !c.own && by.has(c.id)).map(c => ({ c, n: by.get(c.id)! }));
    for (const { c, n } of free) { this.sizes.observe(n); n.removeAttribute('data-own'); n.style.gridColumn = `span ${c.w}`; n.toggleAttribute('data-measure', true); }
    for (const f of free) f.c.h = Math.min(400, Math.max(f.c.h, Math.ceil((f.n.offsetHeight + gap) / (ROW + gap) - .03)));
    for (const { n } of free) n.removeAttribute('data-measure');
  }

  private draw(): void {
    const spots = place(this.cells, this.cols), by = new Map(this.blocks().map(n => [n.dataset['block']!, n]));
    for (const s of spots) {
      const n = by.get(s.id);
      if (!n) continue;
      const area = `${s.y + 1} / ${s.x + 1} / span ${s.h} / span ${s.w}`;
      if (n.style.gridArea !== area) n.style.gridArea = area;
      n.toggleAttribute('data-own', s.own);
    }
    const sizes = Object.fromEntries(spots.map(s => [s.id, sizeName(s.w, s.h, this.cols)])), told = JSON.stringify(sizes);
    if (told !== this.told) { this.told = told; this.dispatchEvent(new CustomEvent('board-sizes', { detail: sizes })); }
    this.tools(spots, by);
    this.follow();
  }
  /** The frames with the handles, over the blocks, only while arranging. */
  private tools(spots: ReturnType<typeof place>, by: Map<string, HTMLElement>): void {
    const end = spots.reduce((m, s) => Math.max(m, s.y + s.h), 0) + 1, look = `${this.editing}|${spots.map(s => s.id).sort().join('|')}|${this.hasAttribute('arrange')}|${this.hasAttribute('removable')}|${this.hasAttribute('configurable')}`;
    if (this.frames.dataset['look'] !== look) {
      this.frames.dataset['look'] = look;
      const extra = (this.hasAttribute('configurable') ? `<button type="button" data-do="configure" aria-label="${esc(tr('Widget settings'))}">${DIALS}</button>` : '') + (this.hasAttribute('removable') ? `<button type="button" data-do="remove" aria-label="${esc(tr('alt::Remove'))}">${X}</button>` : '');
      this.frames.innerHTML = !this.editing
        ? this.hasAttribute('arrange') && spots.length > 1 ? `<button type="button" class="start" data-do="start">${esc(tr('Arrange the blocks'))}</button>` : ''
        : spots.map(s => `<div class="f" tabindex="0" role="group" data-id="${esc(s.id)}" aria-label="${esc(tr('{0}: arrows to move it, with Shift to resize it', by.get(s.id)?.dataset['name'] || s.id))}"><i class="w"></i><i class="h"></i><i class="c"></i>${extra ? `<span class="t">${extra}</span>` : ''}</div>`).join('')
          + `<div class="bar"><button type="button" data-do="undo">${esc(tr('Undo'))}</button><button type="button" data-do="reset">${esc(tr('As it was at first'))}</button><button type="button" class="ok" data-do="done">${esc(tr('Done'))}</button></div>`;
    }
    for (const f of this.frames.querySelectorAll<HTMLElement>('.f')) {
      const s = spots.find(q => q.id === f.dataset['id'])!;
      f.style.gridArea = `${s.y + 1} / ${s.x + 1} / span ${s.h} / span ${s.w}`;
      f.classList.toggle('held', !!this.hand?.far && this.hand.id === s.id);
    }
    const last = this.frames.querySelector<HTMLElement>('.bar, .start');
    if (last) last.style.gridRow = `${end}`;
    const undo = this.frames.querySelector<HTMLButtonElement>('[data-do=undo]');
    if (undo) undo.disabled = !this.undo.length;
  }

  // ── hands
  private frame(id: string): HTMLElement | null { return [...this.frames.querySelectorAll<HTMLElement>('.f')].find(f => f.dataset['id'] === id) ?? null; }
  private take(e: PointerEvent): void {
    const t = e.target as HTMLElement, f = t.closest<HTMLElement>('.f');
    if (!this.editing || !f || e.button !== 0 || t.closest('button')) return;
    const r = f.getBoundingClientRect(), how = t.classList.contains('c') ? 'wh' : t.classList.contains('w') ? 'w' : t.classList.contains('h') ? 'h' : 'move';
    const hand: Hand = { id: f.dataset['id']!, how, x: e.clientX, y: e.clientY, dx: e.clientX - r.left, dy: e.clientY - r.top, width: r.width, height: r.height, far: false, pointer: e.pointerId };
    clearTimeout(this.wait);
    if (how === 'move' && e.pointerType === 'touch') this.wait = setTimeout(() => { this.hand = hand; this.begin(hand); navigator.vibrate?.(12); }, 180);
    else { this.hand = hand; if (e.pointerType === 'mouse') e.preventDefault(); f.focus({ preventScroll: true }); }
  }
  /** From here it is a change, and it can be undone. */
  private begin(g: Hand): void {
    this.undo.push(JSON.stringify(this.kept()));
    if (this.undo.length > 40) this.undo.shift();
    g.far = true;
    this.draw();
  }
  private move = (e: PointerEvent): void => {
    const g = this.hand;
    if (!g) { if (this.wait && e.pointerType === 'touch' && (Math.abs(e.movementX) > 6 || Math.abs(e.movementY) > 6)) clearTimeout(this.wait); return; }
    if (e.pointerId !== g.pointer) return;
    if (!g.far) { if (Math.hypot(e.clientX - g.x, e.clientY - g.y) < 5) return; this.begin(g); }
    const r = this.getBoundingClientRect(), gap = parseFloat(getComputedStyle(this).columnGap) || 0, cw = (r.width + gap) / this.cols;
    if (g.how !== 'move') {
      const c = this.cells.find(q => q.id === g.id)!;
      const w = g.how === 'h' ? c.w : Math.max(minW(this.cols, r.width), Math.min(this.cols, Math.round((g.width + e.clientX - g.x + gap) / cw)));
      const h = g.how === 'w' ? c.h : Math.max(2, Math.min(MAX_H, Math.round((g.height + e.clientY - g.y + gap) / (ROW + gap))));
      if (w !== c.w || h !== c.h) this.change(this.cells.map(q => q === c ? { ...c, w, h, own: c.own || g.how !== 'w' } : q));
      this.edge(e.clientY);
      return;
    }
    g.x = e.clientX; g.y = e.clientY;
    const over = [...this.frames.querySelectorAll<HTMLElement>('.f')].find(f => { const q = f.getBoundingClientRect(); return f.dataset['id'] !== g.id && g.x > q.left && g.x < q.right && g.y > q.top && g.y < q.bottom; })?.dataset['id'];
    if (over && over !== this.over) this.change(moved(this.cells, g.id, this.cells.findIndex(c => c.id === over)));
    this.over = over;
    this.follow();
    this.edge(e.clientY);
  };
  private over: string | undefined;
  /** The block in the hand stays under it, whatever place it has now. */
  private follow(): void {
    const g = this.hand?.far && this.hand.how === 'move' ? this.hand : null;
    for (const n of this.blocks()) {
      const mine = g?.id === n.dataset['block'];
      n.toggleAttribute('data-held', mine);
      if (!mine) { if (n.style.translate) n.style.translate = ''; continue; }
      const r = this.frame(g!.id)?.getBoundingClientRect();
      if (r) n.style.translate = `${g!.x - g!.dx - r.left}px ${g!.y - g!.dy - r.top}px`;
    }
  }
  /** Near the top or the bottom of the window the page goes along. */
  private edge(y: number): void {
    const by = y < 90 ? -10 : y > innerHeight - 120 ? 10 : 0;
    if (!by) return;
    for (let n: Node | null = this; n; n = n.parentNode ?? (n as ShadowRoot).host ?? null)
      if (n instanceof HTMLElement && n.scrollHeight > n.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(n).overflowY)) { n.scrollBy(0, by); if (this.hand) this.hand.how !== 'move' && (this.hand.y -= by); return; }
  }
  /** The others slide to their new place. */
  private change(cells: Cell[]): void {
    const quiet = document.documentElement.dataset['motion'] === 'none' || matchMedia('(prefers-reduced-motion: reduce)').matches;
    const was = quiet ? null : new Map(this.blocks().map(n => [n, n.getBoundingClientRect()]));
    this.cells = cells;
    this.draw();
    was?.forEach((a, n) => {
      if (n.hasAttribute('data-held')) return;
      const b = n.getBoundingClientRect();
      if (Math.abs(a.left - b.left) + Math.abs(a.top - b.top) > 2) n.animate([{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: 'none' }], { duration: 190, easing: 'ease-out' });
    });
  }
  private drop = (): void => {
    clearTimeout(this.wait);
    const g = this.hand;
    this.hand = null; this.over = undefined;
    if (g?.far) { this.save(); this.draw(); }
  };

  private keys(e: KeyboardEvent): void {
    const id = (e.target as HTMLElement).closest<HTMLElement>('.f')?.dataset['id'], d = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, number[]>)[e.key];
    if (!id || !d || (e.target as HTMLElement).closest('button')) return;
    e.preventDefault(); e.stopPropagation();
    this.begin({ far: false } as Hand);
    const c = this.cells.find(q => q.id === id)!;
    if (e.shiftKey) this.change(this.cells.map(q => q === c ? { ...c, w: Math.max(minW(this.cols, this.clientWidth), Math.min(this.cols, c.w + d[0])), h: Math.max(2, Math.min(MAX_H, c.h + d[1])), own: c.own || !!d[1] } : q));
    else this.change(moved(this.cells, id, this.cells.indexOf(c) + d[0] + d[1]));
    this.save();
    this.draw();
  }
  private press(e: Event): void {
    const b = (e.target as HTMLElement).closest<HTMLElement>('[data-do]'), what = b?.dataset['do'];
    if (!what) return;
    const id = b!.closest<HTMLElement>('.f')?.dataset['id'];
    if (what === 'start') this.editing = true;
    else if (what === 'done') { this.editing = false; this.dispatchEvent(new CustomEvent('board-done')); }
    else if (what === 'undo') { const s = this.undo.pop(); if (s) { this.store(JSON.parse(s)); this.load(); } }
    else if (what === 'reset') { this.undo.push(JSON.stringify(this.kept())); const all = this.kept(); delete all[this.cols]; this.store({ ...all }); this.load(); }
    else this.dispatchEvent(new CustomEvent(`block-${what}`, { detail: id }));
  }
}

/** Once, before the first page: the tag exists for the site and for every plugin. */
export function startBoards(store: Store): void {
  BoardElement.store = store;
  if (!customElements.get('hx-board')) customElements.define('hx-board', BoardElement);
}
