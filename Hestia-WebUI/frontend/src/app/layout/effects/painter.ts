import { Falling, Ledge, STEP } from './engine';
import { FLORA } from './flora';
import { ART, Kind } from './shapes';

/** Draws what the engine moves. Every piece is painted once on a small canvas and then only copied. */
type Art = HTMLCanvasElement;
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
const sheet = (size: number): [Art, CanvasRenderingContext2D] => { const c = document.createElement('canvas'); c.width = c.height = size; return [c, c.getContext('2d')!]; };

/** A soft round flake: a core and a halo that fades out. On a light page it is seen by the shadow under it. */
function soft(core: number, dark: boolean): Art {
  const [c, g] = sheet(64), spot = (x: number, y: number, r: number, middle: number, colour: string, a: number) => {
    const f = g.createRadialGradient(x, y, 0, x, y, r), stop = (at: number, v: number) => f.addColorStop(at, `rgba(${colour},${v * a})`);
    stop(0, 1); stop(middle, .85); stop(middle + (1 - middle) * .45, .28); stop(1, 0);
    g.fillStyle = f; g.fillRect(0, 0, 64, 64);
  };
  if (!dark) spot(35, 37, 27, .3, '96,132,158', .3);
  spot(30, 29, 28, core, dark ? '232,243,255' : '255,255,255', 1);
  return c;
}
/** Leaves and petals come from `flora.ts`; a heart, a star: its layers, then light from the upper left and shade below, so that it has a body. */
function solids(kind: Exclude<Kind, 'snow'>): Art[] {
  if (kind === 'leaves' || kind === 'petals') return FLORA[kind].map(paint => { const [c, g] = sheet(112); g.translate(56, 56); g.lineCap = g.lineJoin = 'round'; paint(g); return c; });
  const { shapes, tints } = ART[kind], n = Math.max(shapes.length * 2, tints.length);
  return Array.from({ length: n }, (_, i) => {
    const [c, g] = sheet(112), tint = tints[i % tints.length], colour = (v: number | string) => typeof v === 'number' ? tint[v] : v;
    g.translate(56, 56);
    g.lineCap = g.lineJoin = 'round';
    for (const p of shapes[i % shapes.length]) {
      const d = new Path2D(p.d);
      g.globalAlpha = p.opacity ?? 1;
      if (p.fill !== undefined) { g.fillStyle = colour(p.fill); g.fill(d); }
      if (p.line !== undefined) { g.strokeStyle = colour(p.line); g.lineWidth = p.width ?? 2; g.stroke(d); }
    }
    g.globalAlpha = 1;
    g.globalCompositeOperation = 'source-atop';
    const light = g.createLinearGradient(-34, -44, 34, 44);
    light.addColorStop(0, 'rgba(255,255,255,.34)'); light.addColorStop(.45, 'rgba(255,255,255,0)'); light.addColorStop(1, 'rgba(40,10,20,.26)');
    g.fillStyle = light; g.fillRect(-56, -56, 112, 112);
    return c;
  });
}

/** Room above the edge of a block for what lies there, and how far down the corners the heap follows it. */
export const OVER = 22, UNDER = 12;

export class Painter {
  private art: Art[];
  constructor(kind: Kind, private dark: boolean) {
    this.art = kind === 'snow' ? [soft(.1, dark), soft(.34, dark), soft(.56, dark)] : solids(kind);
  }
  get arts(): number { return this.art.length; }

  /** What is in the air; `k` = pixels of the canvas for one of the page. */
  air(g: CanvasRenderingContext2D, f: Falling, k: number): void {
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, g.canvas.width, g.canvas.height);
    for (const b of f.pieces) {
      if (f.snow) {
        g.globalAlpha = (b.z > .6 ? .68 : .96) * (.6 + .4 * Math.sin(b.turn * 3) ** 4);              // ice glitters
        this.put(g, this.art[b.art], b.x, b.y, b.r * 1.1, k);
      } else { g.globalAlpha = .6 + b.z * .4; this.put(g, this.art[b.art], b.x, b.y, b.r, k, b.turn, .4 + .6 * Math.abs(Math.cos(b.swing * 1.3))); }
    }
    for (const p of f.puffs) { g.globalAlpha = clamp(p.life * 1.4, 0, 1); this.put(g, this.art[p.art], p.x, p.y, p.r, k, p.turn); }
    g.globalAlpha = 1;
  }
  /** `flat` < 1: turned towards us by its side. */
  private put(g: CanvasRenderingContext2D, a: Art, x: number, y: number, r: number, k: number, turn = 0, flat = 1): void {
    const c = Math.cos(turn) * k, s = Math.sin(turn) * k;
    g.setTransform(c * flat, s * flat, -s, c, x * k, y * k);
    g.drawImage(a, -r, -r, r * 2, r * 2);
  }

  /** What lies on one block, on the block's own canvas: it scrolls with it and is drawn only when it changes. */
  ledge(canvas: HTMLCanvasElement, f: Falling, l: Ledge, k: number): void {
    const w = Math.round((l.right - l.left) * k), h = (OVER + UNDER) * k, g = canvas.getContext('2d')!;
    if (canvas.width !== w || canvas.height !== Math.round(h)) { canvas.width = w; canvas.height = Math.round(h); }
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, canvas.width, canvas.height);
    const x0 = f.from(l) - l.left, wide = l.right - l.left, n = l.up.length;
    /** The edge itself, which goes down at the two round corners. */
    const edge = (x: number) => { const in_ = Math.max(0, l.round - Math.min(x, wide - x)); return OVER + l.round - Math.sqrt(Math.max(0, l.round ** 2 - in_ ** 2)); };
    if (!f.snow) {
      for (const b of l.bits) { const x = clamp(x0 + b.x, b.r, wide - b.r); g.setTransform(k, 0, 0, k * .55, x * k, (edge(x) - b.r * .28) * k); g.rotate(b.turn); g.drawImage(this.art[b.art], -b.r, -b.r, b.r * 2, b.r * 2); }
      return;
    }
    if (!l.up.some(v => v > .4)) return;
    g.setTransform(k, 0, 0, k, 0, 0);
    const up = (i: number) => l.up[i] * Math.sin(clamp(Math.min(i, n - 1 - i) / 6, 0, 1) * Math.PI / 2);
    const heap = (lift: number) => {
      g.beginPath(); g.moveTo(x0, edge(x0) + 1);
      for (let i = 0; i < n; i++) {
        const x = x0 + i * STEP, y = edge(x) + .5 - lift - up(i), nx = Math.min(x + STEP, wide - x0), ny = edge(nx) + .5 - lift - up(Math.min(n - 1, i + 1));
        g.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2);
      }
      for (let i = n; i >= 0; i--) { const x = Math.min(x0 + i * STEP, wide - x0); g.lineTo(x, edge(x) + 1.5); }
      g.closePath();
    };
    if (!this.dark) { g.fillStyle = 'rgba(92,130,158,.24)'; heap(1.4); g.fill(); }
    const c = g.createLinearGradient(0, OVER - 14, 0, OVER + 6);
    c.addColorStop(0, this.dark ? '#f2f8ff' : '#ffffff'); c.addColorStop(1, this.dark ? '#a9c4dc' : '#d3e4ee');
    g.fillStyle = c; heap(0); g.fill();
  }
}
