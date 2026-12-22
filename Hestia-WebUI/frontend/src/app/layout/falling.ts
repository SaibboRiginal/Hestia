/**
 * What falls on Today and Home on special days: snowflakes, leaves, petals, pumpkins, confetti, hearts, stars. The shapes are
 * computed or built from half an outline and its mirror. Pure functions (no Angular), tested in `tests/falling.test.mjs`.
 */
export type Kind = 'snow' | 'leaves' | 'petals' | 'pumpkins' | 'confetti' | 'hearts' | 'stars';
/** One layer of a shape. A number is a colour of the piece's tint, a string is that colour; `width` empty = the piece's own thin line. */
export interface Part { d: string; fill?: number | string; line?: number | string; width?: number; opacity?: number; }
export interface Piece {
  parts: Part[]; tint: string[]; size: number; left: number; opacity: number; stroke: number;
  /** Seconds: one fall; negative start, so the sky is already full. How many times it swings left and right on the way. */
  fall: number; delay: number; swings: number;
  /** Pixels of the swing, degrees of the turn that goes with it, whole tumbles seen from the side. */
  drift: number; turn: number; tumbles: number;
}
interface Depth { count: number; size: number[]; fall: number[]; drift: number[]; opacity: number[]; shapes: number[]; px?: number; }
interface Effect { shapes: Part[][]; tints: string[][]; depths: Depth[]; turn: number[]; swing: number[]; tumble?: number[]; }

const RAD = Math.PI / 180;
const n = (v: number) => String(Math.round(v * 10) / 10 || 0);

// ── outlines ────────────────────────────────────────────────────────────────

type P = [number, number];
/** A closed symmetric outline from its right half: a start on the axis, then curves [control, control, point] or lines [point]. */
function mirrored(start: P, half: P[][]): string {
  const p = ([x, y]: P) => `${n(x)} ${n(y)}`, m = ([x, y]: P): P => [-x, y];
  const seg = (s: P[]) => (s.length === 3 ? 'C' : 'L') + s.map(p).join(' ');
  const back = half.map((s, i) => {
    const from = i ? half[i - 1][half[i - 1].length - 1] : start;
    return s.length === 3 ? [m(s[1]), m(s[0]), m(from)] : [m(from)];
  }).reverse();
  return `M${p(start)}${half.map(seg).join('')}${back.map(seg).join('')}Z`;
}
/** The same outline smaller, moved and turned. */
function place(d: string, scale: number, dx: number, dy: number, turn = 0): string {
  const c = Math.cos(turn * RAD) * scale, s = Math.sin(turn * RAD) * scale;
  return d.replace(/(-?[\d.]+) (-?[\d.]+)/g, (_, x, y) => `${n(x * c - y * s + dx)} ${n(x * s + y * c + dy)}`);
}
function ellipse(cx: number, cy: number, rx: number, ry: number): string {
  const kx = rx * 0.5523, ky = ry * 0.5523;
  return place(mirrored([0, -ry], [[[kx, -ry], [rx, -ky], [rx, 0]], [[rx, ky], [kx, ry], [0, ry]]]), 1, cx, cy);
}
const polygon = (points: P[]) => 'M' + points.map(([x, y]) => `${n(x)} ${n(y)}`).join('L') + 'Z';
const both = (d: string) => d + d.replace(/(-?[\d.]+) (-?[\d.]+)/g, (_, x, y) => `${n(-x)} ${y}`);

// ── snow: one arm with its side branches turned six times, as ice grows ─────

/** A side branch: where it leaves the arm, how long it is, and how many twigs it carries. */
interface Branch { at: number; len: number; twigs?: number; }
interface Ice { arm: number; branches: Branch[]; plate?: number; ring?: number; }
const ICE: Ice[] = [
  { arm: 46, branches: [{ at: 26, len: 15 }] },
  { arm: 47, branches: [{ at: 18, len: 11 }, { at: 31, len: 15 }] },
  { arm: 48, branches: [{ at: 14, len: 9 }, { at: 23, len: 18, twigs: 1 }, { at: 34, len: 11 }], ring: 8 },
  { arm: 48, branches: [{ at: 24, len: 7 }, { at: 31, len: 13 }, { at: 39, len: 7 }], plate: 17 },
  { arm: 48, branches: [{ at: 12, len: 8 }, { at: 19, len: 15, twigs: 1 }, { at: 27, len: 17, twigs: 2 }, { at: 36, len: 9 }] },
];
function crystal(ice: Ice): Part[] {
  const hexagon = (r: number) => polygon(Array.from({ length: 6 }, (_, i): P => [r * Math.sin(i * 60 * RAD), -r * Math.cos(i * 60 * RAD)]));
  const dx = Math.sin(60 * RAD), dy = Math.cos(60 * RAD);
  let arm = `M0 ${n(-(ice.plate ?? 0))}L0 ${n(-ice.arm)}`;
  for (const b of ice.branches) {
    let side = `M0 ${-b.at}L${n(b.len * dx)} ${n(-b.at - b.len * dy)}`;
    // Ice branches at 60°: a twig runs along the arm.
    for (let t = 1; t <= (b.twigs ?? 0); t++) {
      const p = b.len * t / ((b.twigs ?? 0) + 1);
      side += `M${n(p * dx)} ${n(-b.at - p * dy)}L${n(p * dx)} ${n(-b.at - p * dy - b.len * 0.32)}`;
    }
    arm += both(side);
  }
  let lines = [0, 60, 120, 180, 240, 300].map(turn => place(arm, 1, 0, 0, turn)).join('');
  if (ice.ring) lines += hexagon(ice.ring);
  if (ice.plate) lines += hexagon(ice.plate) + hexagon(ice.plate * 0.55);
  const parts: Part[] = [{ d: lines, line: 0 }];
  return ice.plate ? [{ d: hexagon(ice.plate), fill: 0, opacity: 0.18 }, ...parts] : parts;
}

// ── the other shapes; tint = [body, shade, light] ───────────────────────────

const LEAVES: Part[][] = [
  // birch: small teeth do not show at this size, the veins do
  [{ d: mirrored([0, -46], [[[22, -32], [30, 2], [0, 28]]]), fill: 0 }, { d: 'M0 -46C-22 -32 -30 2 0 28Z', fill: 2, opacity: 0.35 },
    { d: 'M0 -38L0 47' + both('M0 14L15 0M0 0L17 -14M0 -14L13 -27'), line: 1, width: 2.4 }],
  // oak
  [{ d: mirrored([0, -47], [[[11, -47], [14, -37], [8, -32]], [[20, -36], [25, -22], [12, -17]], [[28, -20], [30, -2], [14, -1]],
    [[25, 1], [22, 16], [8, 14]], [[5, 20], [3, 25], [0, 29]]]), fill: 0 },
    { d: 'M0 -38L0 47' + both('M0 9L14 6M0 -5L19 -10M0 -20L15 -26'), line: 1, width: 2.4 }],
  // maple
  [{ d: mirrored([0, -48], [[[6, -35]], [[14, -38]], [[11, -17]], [[23, -29]], [[26, -22]], [[41, -25]], [[36, -13]], [[44, -7]], [[23, 10]], [[26, 17]], [[3, 14]], [[0, 15]]]),
    fill: 0, line: 0, width: 3 }, { d: 'M0 -36L0 47' + both('M0 12L31 -15M0 12L18 11M0 -8L9 -24'), line: 1, width: 2.2 }],
];

const PETAL = mirrored([0, -31], [[[4, -37], [8, -43], [14, -42]], [[36, -24], [30, 22], [0, 44]]]);
const PETALS: Part[][] = [
  [{ d: PETAL, fill: 0 }, { d: mirrored([0, 0], [[[13, 6], [10, 30], [0, 44]]]), fill: 1, opacity: 0.55 },
    { d: 'M0 34L0 -18' + both('M0 34C7 14 11 0 12 -20'), line: 2, width: 1.6, opacity: 0.8 }],
  // seen from the side, curled
  [{ d: 'M-6 -44C30 -30 32 18 2 44C-6 18 -20 -8 -6 -44Z', fill: 0 }, { d: 'M-6 -44C8 -20 12 14 2 44C-6 18 -20 -8 -6 -44Z', fill: 1, opacity: 0.6 }],
  // a whole blossom, now and then
  [{ d: [0, 72, 144, 216, 288].map(a => place(PETAL, 0.52, 25 * Math.sin(a * RAD), -25 * Math.cos(a * RAD), a)).join(''), fill: 0, line: 1, width: 1.2 },
    { d: ellipse(0, 0, 8, 8), fill: 1 },
    { d: [36, 108, 180, 252, 324].map(a => place('M0 -6L0 -15', 1, 0, 0, a)).join(''), line: '#eab308', width: 2.6 }],
];

const RIBS: Part[] = [
  { d: 'M-3 -24C-4 -34 -2 -40 6 -46L13 -42C7 -37 6 -32 7 -24Z', fill: '#4d7c0f' },
  { d: both(ellipse(27, 9, 20, 28)), fill: 1 }, { d: both(ellipse(14, 9, 19, 32)), fill: 0 }, { d: ellipse(0, 9, 13, 34), fill: 2 },
];
const DARK = '#431407', GLOW = '#fde047';
const face = (d: string): Part[] => [{ d, fill: DARK, line: DARK, width: 3 }, { d, fill: GLOW }];
const PUMPKINS: Part[][] = [
  RIBS,
  [...RIBS, ...face(both('M9 2L25 3L16 -11Z') + 'M0 6L4 13L-4 13Z' + 'M-27 18L-15 22L-10 18L-5 24L5 24L10 18L15 22L27 18C20 36 -20 36 -27 18Z')],
  [...RIBS, ...face(ellipse(-16, -2, 6, 7) + ellipse(16, -2, 6, 7) + 'M-22 17C-10 25 10 25 22 17C15 34 -15 34 -22 17Z')],
];

const CONFETTI: Part[][] = [
  [{ d: 'M-17 -34L17 -34L17 34L-17 34Z', fill: 0 }, { d: 'M-17 -34L17 -34L-17 34Z', fill: 2, opacity: 0.4 }],
  [{ d: ellipse(0, 0, 24, 24), fill: 0 }],
  // a curled streamer
  [{ d: 'M-6 -46C22 -38 22 -26 0 -22C-22 -18 -22 -6 0 -2C22 2 22 14 0 18C-22 22 -20 36 4 46', line: 0, width: 9 },
    { d: 'M0 -22C-22 -18 -22 -6 0 -2M0 18C-22 22 -20 36 4 46', line: 1, width: 9, opacity: 0.5 }],
  [{ d: 'M0 -30L28 22L-28 22Z', fill: 0, line: 0, width: 4 }],
];

const HEART = mirrored([0, -20], [[[8, -46], [46, -42], [42, -10]], [[39, 12], [14, 28], [0, 43]]]);
const HEARTS: Part[][] = [
  [{ d: HEART, fill: 0 }, { d: 'M0 43C14 28 39 12 42 -10C36 12 6 22 0 30Z', fill: 1, opacity: 0.5 }, { d: 'M-31 -10C-32 -22 -24 -29 -16 -28', line: 2, width: 5 }],
];
const star = (r: number, inner: number, points: number) => polygon(Array.from({ length: points * 2 }, (_, i): P => {
  const q = i % 2 ? inner : r, a = i * 180 / points * RAD;
  return [q * Math.sin(a), -q * Math.cos(a)];
}));
const STARS: Part[][] = [
  [{ d: star(42, 20, 5), fill: 0, line: 0, width: 8 },
    { d: [0, 72, 144, 216, 288].map(a => place('M0 0L0 -42L11.8 -16.2Z', 1, 0, 0, a)).join(''), fill: 2, opacity: 0.35 }],
  // a far twinkle
  [{ d: star(46, 10, 4), fill: 0 }],
];

const EFFECTS: Record<Kind, Effect> = {
  snow: {
    shapes: ICE.map(crystal), tints: [['light-dark(#6a9dcc, #fff)']], turn: [25, 80], swing: [6, 9],
    depths: [
      { count: 16, size: [8, 12], fall: [17, 24], drift: [8, 18], opacity: [0.45, 0.65], shapes: [0, 1], px: 0.9 },
      { count: 9, size: [16, 24], fall: [12, 16], drift: [16, 34], opacity: [0.6, 0.75], shapes: [1, 2, 3], px: 1 },
      { count: 4, size: [32, 46], fall: [9, 11], drift: [28, 52], opacity: [0.65, 0.8], shapes: [2, 4, 3], px: 1.1 },
    ],
  },
  leaves: {
    shapes: LEAVES, turn: [50, 120], swing: [4, 6], tumble: [0, 1],
    tints: [['#c2410c', '#7c2d12', '#fb923c'], ['#d97706', '#92400e', '#fcd34d'], ['#a3201d', '#641313', '#f87171'], ['#a16207', '#5f3a08', '#facc15'], ['#7c7a1c', '#48470f', '#d3d15a']],
    depths: [
      { count: 9, size: [13, 18], fall: [15, 20], drift: [18, 34], opacity: [0.5, 0.65], shapes: [0, 1] },
      { count: 8, size: [22, 30], fall: [12, 15], drift: [34, 60], opacity: [0.7, 0.85], shapes: [2, 1, 0] },
      { count: 4, size: [36, 48], fall: [9, 12], drift: [50, 84], opacity: [0.8, 0.9], shapes: [2, 1, 2] },
    ],
  },
  petals: {
    shapes: PETALS, turn: [60, 140], swing: [3.5, 5.5], tumble: [0, 2],
    tints: [['#f9a8d4', '#ec4899', '#fdf2f8'], ['#fbcfe8', '#f472b6', '#ffffff'], ['#fda4af', '#e11d48', '#fff1f2'], ['#f5d0fe', '#d946ef', '#ffffff']],
    depths: [
      { count: 11, size: [12, 16], fall: [15, 21], drift: [20, 40], opacity: [0.55, 0.7], shapes: [0, 1] },
      { count: 9, size: [19, 26], fall: [12, 15], drift: [34, 64], opacity: [0.75, 0.9], shapes: [0, 1, 0, 2] },
      { count: 3, size: [32, 40], fall: [10, 12], drift: [44, 76], opacity: [0.8, 0.9], shapes: [0, 2, 1] },
    ],
  },
  pumpkins: {
    shapes: PUMPKINS, turn: [10, 26], swing: [5, 8],
    tints: [['#f97316', '#c2410c', '#fb923c'], ['#ea7a12', '#b0480b', '#fba042'], ['#f59e0b', '#c2670a', '#fbbf24']],
    depths: [
      { count: 7, size: [15, 20], fall: [15, 20], drift: [6, 14], opacity: [0.55, 0.7], shapes: [0, 1] },
      { count: 5, size: [26, 34], fall: [12, 15], drift: [10, 22], opacity: [0.75, 0.88], shapes: [1, 0, 2] },
      { count: 3, size: [42, 52], fall: [10, 12], drift: [16, 30], opacity: [0.85, 0.92], shapes: [1, 2, 1] },
    ],
  },
  confetti: {
    shapes: CONFETTI, turn: [60, 200], swing: [2.5, 4], tumble: [3, 7],
    tints: [['#ef4444', '#991b1b', '#fecaca'], ['#f59e0b', '#b45309', '#fef3c7'], ['#22c55e', '#15803d', '#dcfce7'], ['#3b82f6', '#1d4ed8', '#dbeafe'], ['#a855f7', '#7e22ce', '#f3e8ff'], ['#ec4899', '#be185d', '#fce7f3']],
    depths: [
      { count: 11, size: [12, 16], fall: [10, 14], drift: [10, 24], opacity: [0.6, 0.75], shapes: [0, 1, 3] },
      { count: 13, size: [19, 25], fall: [8, 11], drift: [18, 40], opacity: [0.8, 0.9], shapes: [0, 2, 1, 3] },
      { count: 6, size: [30, 40], fall: [7, 9], drift: [24, 48], opacity: [0.85, 0.95], shapes: [2, 0] },
    ],
  },
  hearts: {
    shapes: HEARTS, turn: [12, 32], swing: [5, 8],
    tints: [['#e11d48', '#9f1239', '#ffe4e6'], ['#ec4899', '#be185d', '#fce7f3'], ['#fb7185', '#e11d48', '#fff1f2']],
    depths: [
      { count: 9, size: [9, 13], fall: [15, 21], drift: [10, 22], opacity: [0.45, 0.6], shapes: [0] },
      { count: 7, size: [17, 24], fall: [12, 15], drift: [18, 36], opacity: [0.65, 0.8], shapes: [0] },
      { count: 3, size: [32, 42], fall: [10, 12], drift: [26, 46], opacity: [0.75, 0.85], shapes: [0] },
    ],
  },
  stars: {
    shapes: STARS, turn: [30, 90], swing: [5, 8],
    tints: [['#f59e0b', '#b45309', '#fef3c7'], ['#eab308', '#a16207', '#fef9c3'], ['#fbbf24', '#d97706', '#fffbeb']],
    depths: [
      { count: 12, size: [9, 13], fall: [16, 22], drift: [8, 18], opacity: [0.55, 0.7], shapes: [1, 0] },
      { count: 7, size: [17, 24], fall: [12, 16], drift: [16, 34], opacity: [0.7, 0.85], shapes: [0, 1] },
      { count: 3, size: [30, 40], fall: [10, 12], drift: [24, 44], opacity: [0.8, 0.9], shapes: [0] },
    ],
  },
};

export const KINDS = Object.keys(EFFECTS) as Kind[];
export const falls = (effect: string): effect is Kind => effect in EFFECTS;

/** Always the same fall for an effect (small fixed pseudo-random sequence): nothing jumps when the page is drawn again. */
export function pieces(kind: Kind): Piece[] {
  const e = EFFECTS[kind];
  let seed = 20261222;
  const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  const between = ([a, b]: number[]) => a + rnd() * (b - a);
  const side = () => (rnd() < 0.5 ? -1 : 1);
  const out: Piece[] = [];
  for (const d of e.depths) {
    for (let i = 0; i < d.count; i++) {
      const size = Math.round(between(d.size)), fall = Math.round(between(d.fall) * 10) / 10;
      out.push({
        parts: e.shapes[d.shapes[i % d.shapes.length]], tint: e.tints[out.length % e.tints.length], size, fall,
        // One column each, with some play inside it: no heaps and no empty strips.
        left: Math.round((i + rnd()) / d.count * 1000) / 10,
        delay: -Math.round(rnd() * fall * 10) / 10, swings: Math.max(1, Math.round(fall / between(e.swing))),
        drift: Math.round(between(d.drift)) * side(), turn: Math.round(between(e.turn)) * side(),
        tumbles: e.tumble ? Math.round(between(e.tumble)) : 0,
        stroke: Math.round((d.px ?? 1) * 100 / size * 10) / 10, opacity: Math.round(between(d.opacity) * 100) / 100,
      });
    }
  }
  return out;
}

/** Above and below the screen, so that a piece is never seen appearing. */
export const MARGIN = 64;

/** The whole way of a piece in one list of steps: falling, swinging, turning and tumbling are a single animation, the cheapest one. */
export function path(f: Piece): { transform: string }[] {
  const steps = f.swings * 8;
  return Array.from({ length: steps + 1 }, (_, i) => {
    const wave = Math.sin(i / 8 * 2 * Math.PI);
    return { transform: `translate(${n(f.drift * wave)}px, calc(${n(i / steps * 100)}vh + ${n(i / steps * MARGIN * 2)}px)) rotate(${n(f.turn * wave)}deg)`
      + (f.tumbles ? ` rotateX(${n(f.tumbles * 360 * i / steps)}deg)` : '') };
  });
}
