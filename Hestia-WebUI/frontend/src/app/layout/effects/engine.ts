import { Kind } from './shapes';

/**
 * One engine for everything that falls: pieces fall all the time, lie down on the edges of the blocks, wind and fingers move
 * them, who walks there leaves a trail. Only positions (no canvas, no Angular): drawn by `painter.ts`, tested in
 * `tests/effects.test.mjs`. Lengths are pixels of the window, times seconds.
 */
export interface How {
  /** Pieces on a phone screen; a bigger one has more. */
  many: number; size: [number, number]; fall: [number, number]; sway: number; wind: number; gust: number;
  /** Snow: how much a flake adds to the heap and how high the heap grows. */
  gather?: number; top?: number;
  /** Anything else: how many pieces stay on a block of 190 px. */
  keep?: number;
}
/* The snow he chose on 2027-01-01: the small flakes of «ice dust», heaped up like the soft snow. */
export const HOW: Record<Kind, How> = {
  snow: { many: 120, size: [2.5, 7], fall: [14, 40], sway: 10, wind: 4, gust: .3, gather: 1.5, top: 15 },
  leaves: { many: 18, size: [13, 26], fall: [34, 66], sway: 42, wind: 14, gust: .6, keep: 4 },
  petals: { many: 26, size: [8, 16], fall: [28, 56], sway: 34, wind: 12, gust: .4, keep: 6 },
  pumpkins: { many: 12, size: [11, 24], fall: [34, 60], sway: 12, wind: 5, gust: .2, keep: 2 },
  confetti: { many: 34, size: [6, 13], fall: [46, 96], sway: 22, wind: 8, gust: .3, keep: 6 },
  hearts: { many: 20, size: [7, 18], fall: [26, 50], sway: 18, wind: 6, gust: .2, keep: 3 },
  stars: { many: 22, size: [6, 16], fall: [24, 46], sway: 16, wind: 5, gust: .2, keep: 3 },
};
/** Every year a little different, the same the whole year: how many, how big, how much wind and from which side. */
export function howOf(kind: Kind, year: number): How {
  const o = HOW[kind], turn = (i: number) => Math.sin(year * 12.9898 + i * 78.233) * 43758.5453 % 1;
  const by = (i: number, much: number) => 1 + turn(i) * much;
  const size = by(1, .12);
  return { ...o, many: Math.round(o.many * by(2, .15)), size: [o.size[0] * size, o.size[1] * size], sway: o.sway * by(3, .25),
           wind: o.wind * by(4, .5) * (turn(5) < 0 ? -1 : 1), gust: o.gust * by(6, .4) };
}

export interface Piece {
  x: number; y: number; r: number; vx: number; vy: number; turn: number; spin: number; art: number;
  /** 0 far .. 1 near; its own speed; where it is in its swing and how fast it swings; can it lie down. */
  z: number; v: number; swing: number; pace: number; lands: boolean;
}
export interface Puff { x: number; y: number; r: number; vx: number; vy: number; turn: number; spin: number; art: number; life: number; }
export interface Lying { x: number; r: number; turn: number; art: number; }
/** The upper edge of a block and what lies there: a height every STEP px, or single pieces. */
export interface Ledge { left: number; right: number; top: number; round: number; seed: number; on: boolean; up: Float32Array; bits: Lying[]; changed: boolean; }

export const STEP = 5;
const rnd = (a: number, b: number) => a + Math.random() * (b - a);
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
const REACH = 105, PUFFS = 220;

export class Falling {
  how: How;
  pieces: Piece[] = [];
  puffs: Puff[] = [];
  readonly ledges = new Set<Ledge>();
  private hands: { x: number; y: number; vx: number; vy: number; t: number }[] = [];
  private t = 0;
  private blow = 0;
  /** `arts` = how many different drawings a solid piece can have. */
  constructor(readonly kind: Kind, private w: number, private h: number, year: number, private arts = 3) { this.how = howOf(kind, year); this.size(w, h); }

  get snow(): boolean { return this.kind === 'snow'; }
  /** Something is being moved by hand or flies off: it needs every frame. */
  get lively(): boolean { return this.hands.length > 0 || this.puffs.length > 0; }

  size(w: number, h: number): void {
    this.w = w; this.h = h;
    const n = Math.round(this.how.many * clamp(Math.sqrt(w * h / (412 * 800)), 1, 1.9));
    while (this.pieces.length < n) this.pieces.push(this.born(true));
    this.pieces.length = n;
  }
  private born(anywhere = false): Piece {
    const { size, fall } = this.how, z = Math.random() ** 1.7;                    // few are close to the eye
    return { z, r: size[0] + (size[1] - size[0]) * z, v: fall[0] + (fall[1] - fall[0]) * (z * .8 + Math.random() * .2), x: rnd(-60, this.w + 60), y: anywhere ? rnd(-20, this.h) : rnd(-60, -20), vx: 0, vy: 0,
      swing: rnd(0, 7), pace: rnd(.4, 1.1), turn: rnd(0, 7), spin: rnd(-1.4, 1.4), art: this.snow ? (z > .55 ? 0 : z > .2 ? 1 : 2) : Math.floor(Math.random() * this.arts), lands: Math.random() < (this.snow ? .75 : .5) };
  }

  // ── what lies on the blocks
  /** A new edge has something on it already: nobody waits a minute to see it. */
  add(l: Ledge): void {
    this.ledges.add(l);
    l.bits = [];
    this.fit(l);
    if (this.snow) for (let i = 0; i < l.up.length; i++) l.up[i] = this.most(l, i) * .45;
    else for (let i = Math.floor(this.room(l) * .6); i > 0; i--) l.bits.push({ x: Math.random() * l.up.length * STEP, r: rnd(...this.how.size) * .8, art: Math.floor(Math.random() * this.arts), turn: rnd(0, 7) });
    l.changed = true;
  }
  from(l: Ledge): number { return l.left + l.round * .45; }
  /** The block changed width: the heap is stretched with it. */
  fit(l: Ledge): void {
    const n = Math.max(4, Math.round((l.right - l.left - l.round * .9) / STEP)), old = l.up;
    if (old.length === n) return;
    l.up = new Float32Array(n);
    for (let i = 0; i < n && old.length; i++) l.up[i] = old[Math.floor(i / n * old.length)];
    l.bits = l.bits.filter(b => b.x < n * STEP);
    l.changed = true;
  }
  private room(l: Ledge): number { return (this.how.keep ?? 0) * (l.right - l.left) / 190; }
  /** How high the heap may grow at a point: hills, never a straight shelf. */
  private most(l: Ledge, i: number): number { return (this.how.top ?? 0) * (.62 + .38 * Math.sin(i * .17 + l.seed) * Math.sin(i * .061 + l.seed * 2)); }

  puff(x: number, y: number, vx: number, vy: number, r: number): void {
    if (this.puffs.length < PUFFS) this.puffs.push({ x, y, vx, vy, r: clamp(r, 1.2, 5) * 2, life: rnd(.7, 1.5), art: 2, turn: 0, spin: 0 });
  }
  private loose(l: Ledge, b: Lying): void {
    if (this.puffs.length < PUFFS) this.puffs.push({ x: this.from(l) + b.x, y: l.top - 4, vx: rnd(-60, 60), vy: rnd(-90, -20), r: b.r, life: 2.4, art: b.art, turn: b.turn, spin: rnd(-4, 4) });
  }
  /** Something passes at (x, y): it clears what lies there. Says how much it moved. */
  wipe(x: number, y: number, reach: number, vx = 0, vy = 0): number {
    let moved = 0;
    for (const l of this.ledges) {
      if (!l.on || y < l.top - 34 || y > l.top + 16 || x < l.left - reach || x > l.right + reach) continue;
      const at = this.from(l), mid = (x - at) / STEP, far = reach / STEP;
      for (let i = Math.max(0, Math.ceil(mid - far)); i <= Math.min(l.up.length - 1, mid + far); i++) {
        const take = l.up[i] * .8 * (1 - ((i - mid) / far) ** 2);
        if (take < .25) continue;
        l.up[i] -= take; moved += take; l.changed = true;
        if (Math.random() < .5) this.puff(at + i * STEP, l.top - l.up[i], clamp(vx * .35, -190, 190) + rnd(-30, 30), clamp(vy * .25, -120, 60) - rnd(20, 90), take * .4 + .6);
      }
      l.bits = l.bits.filter(b => {
        if (Math.abs(at + b.x - x) > reach) return true;
        this.loose(l, b); moved += 4; l.changed = true;
        return false;
      });
    }
    return moved;
  }
  /** The pointer, a finger or somebody who flies: what falls is pushed aside. */
  hand(x: number, y: number, vx: number, vy: number): number {
    this.hands.push({ x, y, vx, vy, t: this.t });
    if (this.hands.length > 6) this.hands.shift();
    return this.wipe(x, y, 24, vx, vy);
  }

  // ── a step
  step(dt: number): void {
    const o = this.how;
    this.t += dt;
    const gust = Math.max(0, Math.sin(this.t * .33) * Math.sin(this.t * .13 + 1)) * o.gust;
    this.blow += (o.wind * (.4 + 1.9 * gust) - this.blow) * Math.min(1, dt * .8);
    this.hands = this.hands.filter(h => this.t - h.t < .25);
    for (let i = 0; i < this.pieces.length; i++) if (this.move(this.pieces[i], dt)) this.pieces[i] = this.born();
    if (this.snow) for (const l of this.ledges) if (l.on) this.settle(l, dt);
    this.puffs = this.puffs.filter(p => {
      p.life -= dt; p.vy += (this.snow ? 210 : 120) * dt; p.vx *= 1 - dt * 1.3; p.x += p.vx * dt; p.y += p.vy * dt; p.turn += p.spin * dt;
      return p.life > 0 && p.y < this.h + 20;
    });
  }
  /** True = it has ended its way, below the window or on a block. */
  private move(b: Piece, dt: number): boolean {
    const o = this.how;
    b.swing += dt * b.pace;
    for (const h of this.hands) {
      const dx = b.x - h.x, dy = b.y - h.y, d = Math.hypot(dx, dy);
      if (d > REACH) continue;
      const f = (1 - d / REACH) ** 2 * dt * 5;
      b.vx += (h.vx * .5 + dx / (d + 8) * 230) * f; b.vy += (h.vy * .5 + dy / (d + 8) * 190) * f;
    }
    const slow = 1 - Math.min(1, dt * 1.6);
    b.vx = clamp(b.vx * slow, -420, 420); b.vy = clamp(b.vy * slow, -420, 420);
    const was = b.y;
    b.x += (Math.cos(b.swing) * o.sway * (.5 + b.z * .5) + this.blow * (.45 + b.z * .8) + b.vx) * dt;
    b.y += (b.v * (1 + .12 * Math.sin(b.swing * 1.7)) + b.vy) * dt;
    b.turn += b.spin * dt * (1 + Math.abs(b.vx) * .01);
    if (b.x < -70) b.x += this.w + 140; else if (b.x > this.w + 70) b.x -= this.w + 140;
    if (b.y > this.h + 40) return true;
    if (!b.lands || b.y <= was) return false;
    for (const l of this.ledges) {
      if (!l.on || was > l.top || b.y < l.top - 2 || b.x < l.left + l.round * .5 || b.x > l.right - l.round * .5) continue;
      const x = b.x - this.from(l);
      if (!this.snow) {
        if (l.bits.length >= this.room(l)) { b.lands = false; return false; }
        l.bits.push({ x, r: b.r, art: b.art, turn: b.turn });
      } else {
        const mid = x / STEP, wide = 2.2 + b.r * .5;
        for (let i = Math.max(0, Math.floor(mid - wide * 2)); i < Math.min(l.up.length, mid + wide * 2); i++) l.up[i] += (o.gather ?? 0) * b.r * .13 * Math.exp(-(((i - mid) / wide) ** 2));
      }
      l.changed = true;
      return true;
    }
    return false;
  }
  /** A heap too steep slides, one too high sinks, one at the corner falls down. */
  private settle(l: Ledge, dt: number): void {
    const n = l.up.length;
    for (let i = 0; i < n; i++) {
      const a = l.up[i - 1] ?? l.up[i], b = l.up[i + 1] ?? l.up[i], top = this.most(l, i);
      l.up[i] += ((a + b) / 2 - l.up[i]) * Math.min(.5, dt * (Math.abs(a - b) > 5 ? 9 : .5));
      if (l.up[i] > top) l.up[i] -= (l.up[i] - top) * dt * .8;
    }
    const end = Math.random() < .5 ? 0 : n - 1, side = end ? 1 : -1;
    if (l.up[end] < (this.how.top ?? 0) * .7 || Math.random() > dt * .6) return;
    for (let i = 0; i < Math.min(9, n); i++) { this.puff(end ? l.right - 4 : l.left + 4, l.top + i, rnd(-8, 8) + side * 12, rnd(0, 40), 2); l.up[end - side * i] *= .55; }
    l.changed = true;
  }
}
