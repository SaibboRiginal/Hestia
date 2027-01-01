/**
 * The shapes of what falls on special days: leaves, petals, pumpkins, confetti, hearts, stars, computed or built from half an
 * outline and its mirror (snow needs none: soft round flakes). Pure functions (no Angular), tested in `tests/effects.test.mjs`.
 */
export type Kind = 'snow' | 'leaves' | 'petals' | 'pumpkins' | 'confetti' | 'hearts' | 'stars';
export type Solid = Exclude<Kind, 'snow'>;
/** One layer of a shape. A number is a colour of the piece's tint, a string is that colour. */
export interface Part { d: string; fill?: number | string; line?: number | string; width?: number; opacity?: number; }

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

// ── the shapes; tint = [body, shade, light] ───────────────────────────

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

/** Shapes and colours of every kind. */
export const ART: Record<Solid, { shapes: Part[][]; tints: string[][] }> = {
  leaves: { shapes: LEAVES, tints: [['#c2410c', '#7c2d12', '#fb923c'], ['#d97706', '#92400e', '#fcd34d'], ['#a3201d', '#641313', '#f87171'], ['#a16207', '#5f3a08', '#facc15'], ['#7c7a1c', '#48470f', '#d3d15a']] },
  petals: { shapes: PETALS, tints: [['#f9a8d4', '#ec4899', '#fdf2f8'], ['#fbcfe8', '#f472b6', '#ffffff'], ['#fda4af', '#e11d48', '#fff1f2'], ['#f5d0fe', '#d946ef', '#ffffff']] },
  pumpkins: { shapes: PUMPKINS, tints: [['#f97316', '#c2410c', '#fb923c'], ['#ea7a12', '#b0480b', '#fba042'], ['#f59e0b', '#c2670a', '#fbbf24']] },
  confetti: { shapes: CONFETTI, tints: [['#ef4444', '#991b1b', '#fecaca'], ['#f59e0b', '#b45309', '#fef3c7'], ['#22c55e', '#15803d', '#dcfce7'], ['#3b82f6', '#1d4ed8', '#dbeafe'], ['#a855f7', '#7e22ce', '#f3e8ff'], ['#ec4899', '#be185d', '#fce7f3']] },
  hearts: { shapes: HEARTS, tints: [['#e11d48', '#9f1239', '#ffe4e6'], ['#ec4899', '#be185d', '#fce7f3'], ['#fb7185', '#e11d48', '#fff1f2']] },
  stars: { shapes: STARS, tints: [['#f59e0b', '#b45309', '#fef3c7'], ['#eab308', '#a16207', '#fef9c3'], ['#fbbf24', '#d97706', '#fffbeb']] },
};

export const KINDS: Kind[] = ['snow', ...Object.keys(ART) as Solid[]];
export const falls = (effect: string): effect is Kind => (KINDS as string[]).includes(effect);
