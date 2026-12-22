/**
 * Snow crystals, computed and not drawn by hand: one arm with its side branches turned six times, as ice grows.
 * Pure functions (no Angular), tested in `tests/snow.test.mjs`.
 */
export interface Crystal { lines: string; plate: string; }
export interface Flake {
  crystal: number; size: number; left: number;
  /** Seconds: one fall; negative start, so the sky is already full. How many times it swings left and right on the way. */
  fall: number; delay: number; swings: number;
  /** Pixels of the swing, degrees of the slow turn, stroke in crystal units, 0–1 opacity. */
  drift: number; turn: number; stroke: number; opacity: number;
}

/** A side branch: where it leaves the arm, how long it is, and how many twigs it carries. */
interface Branch { at: number; len: number; twigs?: number; }
interface Shape { arm: number; branches: Branch[]; plate?: number; ring?: number; }

/** From the simplest (far away, few pixels) to the richest. Units: the crystal fits a circle of radius 48. */
const SHAPES: Shape[] = [
  { arm: 46, branches: [{ at: 26, len: 15 }] },
  { arm: 47, branches: [{ at: 18, len: 11 }, { at: 31, len: 15 }] },
  { arm: 48, branches: [{ at: 14, len: 9 }, { at: 23, len: 18, twigs: 1 }, { at: 34, len: 11 }], ring: 8 },
  { arm: 48, branches: [{ at: 24, len: 7 }, { at: 31, len: 13 }, { at: 39, len: 7 }], plate: 17 },
  { arm: 48, branches: [{ at: 12, len: 8 }, { at: 19, len: 15, twigs: 1 }, { at: 27, len: 17, twigs: 2 }, { at: 36, len: 9 }] },
];

const RAD = Math.PI / 180;
const n = (v: number) => String(Math.round(v * 10) / 10);

function build(shape: Shape): Crystal {
  const parts: string[] = [];
  const line = (x1: number, y1: number, x2: number, y2: number, turn: number) => {
    const c = Math.cos(turn * RAD), s = Math.sin(turn * RAD);
    parts.push(`M${n(x1 * c - y1 * s)} ${n(x1 * s + y1 * c)}L${n(x2 * c - y2 * s)} ${n(x2 * s + y2 * c)}`);
  };
  const hexagon = (r: number) => 'M' + Array.from({ length: 6 }, (_, i) =>
    `${n(r * Math.sin(i * 60 * RAD))} ${n(-r * Math.cos(i * 60 * RAD))}`).join('L') + 'Z';
  const dx = Math.sin(60 * RAD), dy = Math.cos(60 * RAD);
  for (let turn = 0; turn < 360; turn += 60) {
    line(0, shape.plate ? -shape.plate : 0, 0, -shape.arm, turn);
    for (const b of shape.branches) {
      for (const side of [-1, 1]) {
        line(0, -b.at, side * b.len * dx, -b.at - b.len * dy, turn);
        // Ice branches at 60°: a twig runs along the arm.
        for (let t = 1; t <= (b.twigs ?? 0); t++) {
          const p = b.len * t / ((b.twigs ?? 0) + 1);
          line(side * p * dx, -b.at - p * dy, side * p * dx, -b.at - p * dy - b.len * 0.32, turn);
        }
      }
    }
  }
  if (shape.ring) parts.push(hexagon(shape.ring));
  if (shape.plate) parts.push(hexagon(shape.plate), hexagon(shape.plate * 0.55));
  return { lines: parts.join(''), plate: shape.plate ? hexagon(shape.plate) : '' };
}

export const CRYSTALS: Crystal[] = SHAPES.map(build);

/** Far, middle and near flakes: small ones are many, slow and pale; a few near ones are large and quick. */
const DEPTHS = [
  { count: 16, size: [8, 12], fall: [17, 24], drift: [8, 18], opacity: [0.45, 0.65], crystals: [0, 1], px: 0.9 },
  { count: 9, size: [16, 24], fall: [12, 16], drift: [16, 34], opacity: [0.6, 0.75], crystals: [1, 2, 3], px: 1 },
  { count: 4, size: [32, 46], fall: [9, 11], drift: [28, 52], opacity: [0.65, 0.8], crystals: [2, 4, 3], px: 1.1 },
];

/** Always the same snowfall (small fixed pseudo-random sequence): nothing jumps when the page is drawn again. */
export function snowfall(): Flake[] {
  let seed = 20261222;
  const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  const between = ([a, b]: number[]) => a + rnd() * (b - a);
  const out: Flake[] = [];
  for (const d of DEPTHS) {
    for (let i = 0; i < d.count; i++) {
      const size = Math.round(between(d.size)), fall = Math.round(between(d.fall) * 10) / 10;
      out.push({
        size, fall, crystal: d.crystals[i % d.crystals.length],
        // One column each, with some play inside it: no heaps and no empty strips.
        left: Math.round((i + rnd()) / d.count * 1000) / 10,
        delay: -Math.round(rnd() * fall * 10) / 10, swings: Math.max(1, Math.round(fall / between([6, 9]))),
        drift: Math.round(between(d.drift)) * (rnd() < 0.5 ? -1 : 1), turn: Math.round(between([25, 80])) * (rnd() < 0.5 ? -1 : 1),
        stroke: Math.round(d.px * 100 / size * 10) / 10, opacity: Math.round(between(d.opacity) * 100) / 100,
      });
    }
  }
  return out;
}

/** Above and below the screen, so that a flake is never seen appearing. */
export const MARGIN = 56;

/** The whole way of a flake in one list of steps: falling, swinging and turning are a single animation, the cheapest one. */
export function path(f: Flake): { transform: string }[] {
  const steps = f.swings * 8;
  return Array.from({ length: steps + 1 }, (_, i) => {
    const wave = Math.sin(i / 8 * 2 * Math.PI);
    return { transform: `translate(${n(f.drift * wave)}px, calc(${n(i / steps * 100)}vh + ${n(i / steps * MARGIN * 2)}px)) rotate(${n(f.turn * wave)}deg)` };
  });
}
