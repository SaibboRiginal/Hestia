/**
 * How the pet gets from one block to another (docs/work/2026-12-22-mascot-game): the visible top edges are one-way
 * platforms (you jump up through them and land from above), and the way is the cheapest chain of walks, jumps and drops
 * (A*). Only the first step is used: after every landing the way is planned again, so a page that changes under its
 * feet never leaves it with an old plan. Pure functions: no DOM, tested in `Hestia-WebUI/frontend/tests`.
 */
export interface Platform { id: number; x1: number; x2: number; y: number; el?: Element | null; label?: string }

export interface Spot { platform: number; x: number }

export type Step =
  | { kind: 'walk'; x: number }
  | { kind: 'jump'; from: number; to: Spot }
  | { kind: 'drop'; from: number; to: Spot; through: boolean };

export const GRAVITY = 1900;
/** What the legs can do, in px. */
export const REACH = { up: 340, across: 330, margin: 10,
  /** The sides of the window for the middle of the body: no step is planned beyond them, or it would push against the glass for ever. */
  x1: -Infinity, x2: Infinity };

const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
/** The part of a platform where the feet can stand. */
export const inner = (p: Platform): [number, number] => {
  const m = Math.min(REACH.margin, (p.x2 - p.x1) / 2);
  const a = Math.max(p.x1 + m, REACH.x1), b = Math.min(p.x2 - m, REACH.x2);
  return a <= b ? [a, b] : a > p.x2 - m ? [a, a] : [b, b];
};

/** Speed of a jump that starts here and lands `dx` px further and `up` px higher (negative = lower). */
export function jumpSpeed(dx: number, up: number): { vx: number; vy: number } {
  const apex = Math.max(up + 26, 34);
  const vy = -Math.sqrt(2 * GRAVITY * apex);
  const time = -vy / GRAVITY + Math.sqrt((2 * (apex - up)) / GRAVITY);
  return { vx: dx / time, vy };
}

/** The one move from `a` (standing at `x`) to `b`, null when `b` is out of reach. */
export function move(a: Platform, b: Platform, x: number): { step: Exclude<Step, { kind: 'walk' }>; cost: number } | null {
  const [a1, a2] = inner(a), [b1, b2] = inner(b);
  const up = a.y - b.y;
  if (up > REACH.up) return null;
  // Closest pair of points, the nearest to where it is now when they overlap.
  const lo = Math.max(a1, b1), hi = Math.min(a2, b2);
  const from = lo <= hi ? clamp(x, lo, hi) : a2 < b1 ? a2 : a1;
  const landing = lo <= hi ? from : a2 < b1 ? b1 + Math.min(16, (b2 - b1) / 2) : b2 - Math.min(16, (b2 - b1) / 2);
  const gap = Math.abs(landing - from);
  if (up > 6) {
    if (gap > REACH.across - up * .4) return null;
    return { step: { kind: 'jump', from, to: { platform: b.id, x: landing } }, cost: Math.abs(x - from) + (gap + up) * 1.5 + 60 + Math.max(0, up - 180) * 2 };
  }
  const down = -up;
  // Down: step off an edge when the other block is right below it.
  for (const edge of [a.x1, a.x2].sort((p, q) => Math.abs(p - x) - Math.abs(q - x))) {
    const out = edge === a.x1 ? edge - 14 : edge + 14;
    if (down > 6 && out > b.x1 && out < b.x2 && out >= REACH.x1 && out <= REACH.x2) {
      return { step: { kind: 'drop', from: out, to: { platform: b.id, x: out }, through: false }, cost: Math.abs(x - edge) + down * .4 + 20 };
    }
  }
  if (gap > 0) {
    if (gap > REACH.across + Math.min(200, down) * .5) return null;
    return { step: { kind: 'jump', from, to: { platform: b.id, x: landing } }, cost: Math.abs(x - from) + gap * 1.5 + down * .4 + 50 };
  }
  // The block above covers the one below completely: it lets itself down through the edge.
  return { step: { kind: 'drop', from, to: { platform: b.id, x: from }, through: true }, cost: Math.abs(x - from) + down * .4 + 140 };
}

/** First step towards a spot, null when there is no way. */
export function firstStep(platforms: Platform[], start: Spot, goal: Spot): Step | null {
  if (start.platform === goal.platform) return { kind: 'walk', x: goal.x };
  const by = new Map(platforms.map(p => [p.id, p]));
  const target = by.get(goal.platform);
  if (!by.has(start.platform) || !target) return null;
  const away = (p: Platform, x: number) => Math.hypot(Math.max(target.x1 - x, 0, x - target.x2), (p.y - target.y) * .4);
  interface Node { id: number; x: number; cost: number; first: Step | null; done: boolean }
  const nodes = new Map<number, Node>([[start.platform, { id: start.platform, x: start.x, cost: 0, first: null, done: false }]]);
  for (;;) {
    let cur: Node | null = null, best = Infinity;
    for (const n of nodes.values()) {
      if (n.done) continue;
      const f = n.cost + away(by.get(n.id)!, n.x);
      if (f < best) { best = f; cur = n; }
    }
    if (!cur) return null;
    if (cur.id === goal.platform) return cur.first;
    cur.done = true;
    const here = by.get(cur.id)!;
    for (const p of platforms) {
      const seen = nodes.get(p.id);
      if (p.id === cur.id || seen?.done) continue;
      const m = move(here, p, cur.x);
      if (!m) continue;
      const cost = cur.cost + m.cost;
      if (seen && seen.cost <= cost) continue;
      nodes.set(p.id, { id: p.id, x: m.step.to.x, cost, first: cur.first ?? m.step, done: false });
    }
  }
}
