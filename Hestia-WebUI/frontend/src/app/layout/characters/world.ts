import type { Platform } from './path';

/** `text` = written words; `read` = a whole text being read (`data-perch="read"`). */
export interface Box { left: number; right: number; top: number; bottom: number; text?: true; read?: true }

/** Never a place to stand: the characters themselves, menus and dialogs, the mini chat. `data-perch="off"` adds more;
 *  `data-perch="read"` is a text being read: nobody stands, walks or waits in front of it. */
const OFF = 'hx-characters, hx-mascot-chat, hx-toast-host, hx-dialog-host, hx-voice-stage, hx-command-palette, [role=dialog], [role=menu], [data-perch=off], .hx-ctx, .hx-ctx-scrim';
/** Seen whatever their style says. */
const SOLID = new Set(['IMG', 'VIDEO']);
/** Without a box of their own the feet go on what is written or drawn in them, never on an edge nobody sees. */
const WRITTEN = new Set(['H1', 'H2', 'H3', 'BUTTON', 'A']);
const CONTROL = new Set(['BUTTON', 'A', 'INPUT', 'SELECT']);
const SKIP = new Set(['SCRIPT', 'STYLE', 'SVG', 'svg', 'TEMPLATE', 'OPTION', 'PATH', 'BR']);
const MAX_ELEMENTS = 2500;
const MAX_PLATFORMS = 140;
/** Room a character needs above an edge. */
const HEAD = 60;

interface Kept { el: Element; dx1: number; dx2: number; dy: number }

/**
 * The page as a platform game sees it (docs/work/2026-12-22-mascot-game): the visible top edges of its blocks, also
 * inside the plugin pages (shadow roots). It only reads the page, it never touches it. `scan` is the full reading
 * (after a change), a few milliseconds at a time; `follow` moves what is already known (while the page scrolls or the
 * window is resized).
 */
export class World {
  platforms: Platform[] = [];
  /** Boxes where nobody stands or walks: where the owner writes. */
  zones: Box[] = [];
  /** What can be pressed or written in: the assistant's figure never stays on top of it. */
  controls: Box[] = [];
  /** What can be read: nobody stops in front of it. */
  texts: Box[] = [];
  floor = 0;
  width = 0;
  /** The smallest block worth standing on (px); the component sets it from the size of the pet. */
  narrowest = 34;
  private ids = new WeakMap<Element, number>();
  private kept = new Map<number, Kept>();
  private seq = 10;
  private known = new WeakSet<Element>();
  private first = true;
  /** Blocks that were not there at the previous reading. */
  fresh: Element[] = [];

  /** The whole reading at once. */
  scan(height: number): void { for (const _ of this.read(height)) { /* to the end */ } }

  /** The reading in small pieces: whoever calls stops when the time of a frame is over; the platforms change only at the end. */
  *read(height: number): Generator<void> {
    this.width = window.innerWidth;
    const vh = window.innerHeight;
    const bar = document.querySelector('.tabbar');                     // phone: the bottom bar is the ground
    const barBox = bar?.getBoundingClientRect();
    this.floor = barBox && barBox.height > 0 ? barBox.top : vh - 2;
    const zones: Box[] = [], controls: Box[] = [], texts: Box[] = [], fresh: Element[] = [], head = Math.max(HEAD, height + 6);
    const raw: { el: Element; r: Box; edge: Box }[] = [];
    let left = MAX_ELEMENTS;
    const visit = (el: Element, next: Element[]): void => {
      if (left-- <= 0 || SKIP.has(el.tagName) || el.matches(OFF)) return;
      const r = el.getBoundingClientRect();
      const inView = r.bottom > 0 && r.top < vh && r.right > 0 && r.left < this.width;
      if (!inView && r.height > 0 && r.width > 0) return;              // its children are out as well (clipped lists)
      if (el.tagName === 'HX-CHAT-SIDE' || el.getAttribute('data-perch') === 'read') { if (inView && r.width > 0) { zones.push(r); controls.push({ left: r.left, right: r.right, top: r.top, bottom: r.bottom, ...(el.tagName !== 'HX-CHAT-SIDE' && { read: true as const }) }); } return; }   // nobody in front
      if (el.tagName === 'TEXTAREA' || (el as HTMLElement).isContentEditable) { const z = this.writingBox(el, r); zones.push(z); controls.push(z); return; }
      if (inView && r.width > 0 && CONTROL.has(el.tagName)) controls.push(r);
      if (inView && r.width > 0 && !CONTROL.has(el.tagName)) for (const n of el.childNodes) if (n.nodeType === 3 && n.nodeValue!.trim()) { const t = written(n); if (t.width > 2 && t.height > 2) texts.push({ left: t.left, right: t.right, top: t.top, bottom: t.bottom, text: true }); }
      if (inView && r.width >= this.narrowest && r.height >= 14 && r.top > head && r.top < this.floor - 14
          && !(r.width > this.width * .9 && r.height > vh * .8)) {
        const edge = this.solid(el, r) ? r : WRITTEN.has(el.tagName) ? this.inside(el) : null;
        if (edge && edge.right - edge.left >= this.narrowest && edge.top > head) raw.push({ el, r, edge });
      }
      for (const c of (el as HTMLElement).shadowRoot?.children ?? []) next.push(c);
      if (el.tagName !== 'BUTTON' && el.tagName !== 'SELECT' && !(el.tagName === 'A' && r.height < 70)) for (const c of el.children) next.push(c);
    };
    const todo: Element[] = [document.body];
    for (let i = 0; i < todo.length && left > 0; i++) { visit(todo[i], todo); if (i % 20 === 19) yield; }
    const typing = deepActive();
    if (typing && /^(INPUT|SELECT)$/.test(typing.tagName)) zones.push(typing.getBoundingClientRect());
    this.zones = zones;                                                // `cut` reads them

    raw.sort((a, b) => (b.edge.right - b.edge.left) - (a.edge.right - a.edge.left));
    const out: Platform[] = [], kept = new Map<number, Kept>();
    const add = (el: Element | null, id: number, x1: number, x2: number, y: number, top: Box | null) => {
      let part = 0;
      for (const [a, b] of this.cut(x1, x2, y, height)) {
        if (b - a < this.narrowest) continue;
        const pid = id + part++ * .1;                                   // pieces of one block keep their number
        out.push({ id: pid, x1: a, x2: b, y, el });
        if (el && top) kept.set(pid, { el, dx1: a - top.left, dx2: b - top.left, dy: y - top.top });
      }
    };
    let looked = 0;
    for (const { el, r, edge } of raw) {
      if (out.length >= MAX_PLATFORMS) break;
      // A child with the same edge as its parent is the same platform.
      if (out.some(p => Math.abs(p.y - edge.top) < 7 && p.x1 <= edge.left + 6 && p.x2 >= edge.right - 6)) continue;
      if (++looked % 6 === 0) yield;
      if (!this.onTop(el, edge)) continue;
      let id = this.ids.get(el);
      if (!id) { id = this.seq++; this.ids.set(el, id); }
      if (!this.known.has(el)) { this.known.add(el); if (!this.first) fresh.push(el); }
      add(el, id, Math.max(0, edge.left), Math.min(this.width, edge.right), edge.top, r);
    }
    add(null, 1, 0, this.width, this.floor, null);
    // The message box takes the whole ground and there is nothing else: then on its edge, never nowhere.
    if (!out.length) { const z = zones.sort((a, b) => a.top - b.top)[0]; out.push({ id: 2, x1: Math.max(0, z?.left ?? 0), x2: Math.min(this.width, z?.right ?? this.width), y: z?.top ?? this.floor, el: null }); }
    this.kept = kept;
    this.controls = controls;
    this.texts = texts;
    this.fresh = fresh;
    this.platforms = out;
    this.first = false;
  }

  /** The window has another size: the ground at once, the blocks where they are now. */
  resize(): void {
    const bar = document.querySelector('.tabbar')?.getBoundingClientRect(), old = this.width;
    this.width = window.innerWidth;
    this.floor = bar && bar.height > 0 ? bar.top : window.innerHeight - 2;
    this.follow();
    for (const p of this.platforms) {
      if (p.id < 2) { p.y = this.floor; if (p.x2 >= old - 1) p.x2 = this.width; }
      p.x1 = Math.max(0, p.x1);
      p.x2 = Math.min(this.width, p.x2);
    }
  }

  /** While the page scrolls: the same blocks at their new place. */
  follow(): void {
    for (const p of this.platforms) {
      const k = this.kept.get(p.id);
      if (!k) continue;
      const r = k.el.getBoundingClientRect();
      if (!k.el.isConnected || r.height === 0 || r.top < 20 || r.top > this.floor) { p.y = -9999; continue; }   // gone: whoever is on it falls
      p.x1 = r.left + k.dx1; p.x2 = Math.min(r.right, r.left + k.dx2); p.y = r.top + k.dy;
    }
  }

  byId(id: number): Platform | null { return this.platforms.find(p => p.id === id && p.y > -9000) ?? null; }

  /** The visible element an order names: `nav:<page>` (menu), `block:<text>`, `notifications`, `chat`. */
  find(where: string): Element | null {
    const [kind, ...rest] = where.split(':');
    const text = norm(rest.join(':'));
    const hit = this.search(kind, text);
    return hit ?? (kind === 'nav' ? this.search('block', text) : kind === 'block' ? this.search('nav', text) : null);
  }

  private search(kind: string, text: string): Element | null {
    if (kind === 'chat') return document.querySelector('hx-mascot-chat section, .composer, textarea');
    if (kind === 'notifications') return visible(document.querySelectorAll('a[href*="notifications"], a[href*="hermes"]')) ?? document.querySelector('.count, .dot');
    if (kind === 'nav') {
      const links = [...document.querySelectorAll('.rail a, .rail button, .panel a, .tabbar a, .tabbar button')];
      return visible(links.filter(a => says(a, text) || (text && norm(a.getAttribute('href') ?? '').includes(text))));
    }
    if (kind !== 'block' || !text) return null;
    const hit = this.platforms.filter(p => p.el && says(p.el, text)).sort((a, b) => (a.x2 - a.x1) - (b.x2 - b.x1))[0];
    return hit?.el ?? null;
  }

  /** Names of what is on screen, for the scene told to the assistant. */
  labels(max = 14): string[] {
    const out = new Set<string>();
    for (const p of this.platforms) {
      const t = p.el && (p.el.getAttribute('aria-label') || p.el.getAttribute('heading') || p.el.querySelector('h1,h2,h3,b')?.textContent || (p.el.children.length < 3 ? p.el.textContent : ''));
      const clean = (t || '').replace(/\s+/g, ' ').trim();
      if (clean.length > 2 && clean.length < 40) out.add(clean);
      if (out.size >= max) break;
    }
    return [...out];
  }

  /** Something you can see the edge of: a picture, or a box with a border, a colour or a shadow. */
  private solid(el: Element, r: Box): boolean {
    if (SOLID.has(el.tagName)) return true;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || +s.opacity < .2) return false;
    if (parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== 'none' && alpha(s.borderTopColor) > .05) return true;
    if (r.bottom - r.top > window.innerHeight * .92) return false;      // side columns: their top is the window's
    return alpha(s.backgroundColor) > .08 || s.backgroundImage !== 'none' || s.boxShadow !== 'none';
  }

  /** The first line of what is written or drawn in a block without a box: from the top of its letters or of its icon. */
  private inside(el: Element): Box | null {
    const range = document.createRange();
    range.selectNodeContents(el);
    const all = [...range.getClientRects()].filter(q => q.width > 1 && q.height > 1);
    if (!all.length) return null;
    const up = all.reduce((a, b) => (b.top < a.top ? b : a)), line = all.filter(q => q.top < up.bottom - up.height * .4);
    const icon = el.querySelector('svg, img, hx-icon, hxk-icon')?.getBoundingClientRect();
    const letters = up.top + parseFloat(getComputedStyle(el).fontSize) * .22;            // the line starts above its capitals
    const top = icon && icon.height && Math.abs(icon.top - up.top) < up.height ? Math.min(icon.top, letters) : letters;
    return { left: Math.min(...line.map(q => q.left)), right: Math.max(...line.map(q => q.right)), top, bottom: up.bottom };
  }

  /** The edge is really in view: not scrolled under a header, not covered by a dialog. */
  private onTop(el: Element, r: Box): boolean {
    const y = r.top + Math.min(4, (r.bottom - r.top) / 2), w = r.right - r.left;
    let ok = 0;
    for (const x of [r.left + w * .2, r.left + w * .5, r.left + w * .8]) {
      const hit = deepHit(x, y);
      if (hit && (contains(el, hit) || contains(hit, el))) ok++;
    }
    return ok >= 1;
  }

  /** The whole message box, not only its text field. */
  private writingBox(el: Element, r: Box): Box {
    let box = r;
    for (let p = el.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) {
      const q = p.getBoundingClientRect();
      if (q.height > 200 || q.width > (r.right - r.left) + 260) break;
      box = q;
    }
    return { left: box.left - 6, right: box.right + 6, top: box.top - 4, bottom: box.bottom + 4 };
  }

  /** An edge without the parts where a body of this height would stand on (or cover) the message box. */
  private cut(x1: number, x2: number, y: number, height: number): [number, number][] {
    let parts: [number, number][] = [[x1, x2]];
    for (const z of this.zones) {
      if (y < z.top || y - height > z.bottom) continue;
      parts = parts.flatMap(([a, b]): [number, number][] => b <= z.left || a >= z.right ? [[a, b]] : [[a, Math.min(b, z.left - 16)], [Math.max(a, z.right + 16), b]]);
    }
    return parts;
  }
}

const alpha = (c: string): number => {
  if (c === 'transparent') return 0;
  const m = /rgba?\([^)]*?(?:[,/]\s*([\d.]+)%?)?\)$/.exec(c);
  if (!c.startsWith('rgba') && !c.includes('/')) return 1;
  return m?.[1] !== undefined ? +m[1] : 1;
};
/** Where the letters are, not the whole line of their block. */
const written = (n: Node): DOMRect => { const r = document.createRange(); r.selectNodeContents(n); return r.getBoundingClientRect(); };
const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim();
const says = (el: Element, text: string) => !!text && norm(`${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''} ${el.getAttribute('heading') ?? ''} ${el.textContent ?? ''}`).includes(text);
const visible = (els: Iterable<Element>): Element | null => {
  for (const e of els) { const r = e.getBoundingClientRect(); if (r.width > 0 && r.bottom > 0 && r.top < window.innerHeight) return e; }
  return null;
};

export function deepActive(): Element | null {
  let a = document.activeElement;
  while (a?.shadowRoot?.activeElement) a = a.shadowRoot.activeElement;
  return a;
}

export function deepHit(x: number, y: number): Element | null {
  let root: DocumentOrShadowRoot = document, hit: Element | null = null;
  for (let i = 0; i < 8; i++) {
    const e: Element | undefined = root.elementsFromPoint(x, y).find(n => !n.closest('hx-characters'));
    if (!e || e === hit) return hit;
    hit = e;
    if (!e.shadowRoot) return hit;
    root = e.shadowRoot;
  }
  return hit;
}

/** `a` contains `b`, across shadow roots. */
function contains(a: Element, b: Element): boolean {
  for (let n: Node | null = b; n; n = n.parentNode ?? (n as ShadowRoot).host ?? null) if (n === a) return true;
  return false;
}
